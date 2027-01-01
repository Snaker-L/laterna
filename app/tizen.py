"""Samsung TV (Tizen) support: install Laterna's TV app from the web UI.

Pieces (Python port of TizenSdb.Core / Apps2Samsung, both MIT licensed, see tizen_ca/NOTICE.txt):
  * SDB client   - the TV's developer bridge on TCP 26101 (ADB-like frames): shell, push, capability.
  * Certificates - Samsung developer certificates bound to the TVs' DUIDs, fetched from Samsung's
                   signing service with the user's Samsung account token (author + distributor).
  * Signing      - W3C widget signatures (author-signature.xml, signature1.xml), RSA-SHA512, exc-C14N.
  * Install      - push the signed .wgt and call vd_appinstall; older TVs (Tizen <= 4.0) also need the
                   device profile pushed first.
The TV must be in developer mode with this server's IP as "Host PC IP"."""
import base64
import hashlib
import io
import json
import logging
import os
import re
import secrets
import socket
import struct
import threading
import time
import zipfile
from pathlib import Path

from . import config, db, events

log = logging.getLogger("laterna.tizen")
DIR = config.CONFIG_DIR / "tizen"
CA_DIR = Path(__file__).parent / "tizen_ca"
SDB_PORT = 26101

# Samsung account login + signing service (same values as Samsung's Certificate Manager)
SIGNIN_GATE = "https://account.samsung.com/accounts/be1dce529476c1a6d407c4c7578c31bd/signInGate"
CLIENT_ID = "v285zxnl3h"
OAUTH_STATE = "accountcheckdogeneratedstatetext"
CALLBACK = "http://localhost:4794/signin/callback"
AUTHOR_URL = "https://svdca.samsungqbe.com/apis/v3/authors"
DISTRIBUTOR_V1 = "https://svdca.samsungqbe.com/apis/v1/distributors"
DISTRIBUTOR_V3 = "https://svdca.samsungqbe.com/apis/v3/distributors"


def _dir(*parts) -> Path:
    p = DIR.joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(DIR, 0o700)
    except OSError:
        pass
    return p


# ================================================================ SDB client

CNXN, AUTH, OPEN, OKAY, WRTE, CLSE = (struct.unpack("<I", n)[0] for n in (b"CNXN", b"AUTH", b"OPEN", b"OKAY", b"WRTE", b"CLSE"))
NAMES = {CNXN: "CNXN", AUTH: "AUTH", OPEN: "OPEN", OKAY: "OKAY", WRTE: "WRTE", CLSE: "CLSE"}


class SdbError(Exception):
    pass


def _sdb_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    p = _dir() / "sdbkey.pem"
    if p.exists():
        return serialization.load_pem_private_key(p.read_bytes(), password=None)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    p.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    os.chmod(p, 0o600)
    return key


def _android_pubkey(key) -> bytes:
    """RSA public key in Android's 'RSAPublicKey' struct (what sdbd expects for AUTH_PUBLICKEY)."""
    nums = key.public_key().public_numbers()
    n, e, words = nums.n, nums.e, 64
    n0inv = (-pow(n % 2**32, -1, 2**32)) % 2**32
    rr = pow(2**2048, 2, n)
    return struct.pack("<II", words, n0inv) + n.to_bytes(256, "little") + rr.to_bytes(256, "little") + struct.pack("<I", e)


class Sdb:
    """Minimal synchronous SDB client: one TCP connection, sequential streams."""

    def __init__(self, ip: str, port: int = SDB_PORT, timeout: float = 15, relay: "RelaySock | None" = None):
        self.ip, self.port, self.timeout = ip, port, timeout
        self.relay = relay  # set when the TV is reached through the helper on the user's PC
        self.sock = None
        self.max_data = 4096
        self.local_id = 0x61
        self.banner = ""

    # -- framing
    def _send(self, cmd: int, a0: int, a1: int, data: bytes = b"") -> None:
        hdr = struct.pack("<6I", cmd, a0, a1, len(data), sum(data) & 0xFFFFFFFF, cmd ^ 0xFFFFFFFF)
        self.sock.sendall(hdr + data)

    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise SdbError("Verbindung vom Fernseher geschlossen")
            buf += chunk
        return buf

    def _recv(self) -> tuple[int, int, int, bytes]:
        cmd, a0, a1, length, _chk, magic = struct.unpack("<6I", self._recv_exact(24))
        if magic != cmd ^ 0xFFFFFFFF:
            raise SdbError("Ungültige SDB-Antwort")
        return cmd, a0, a1, self._recv_exact(length) if length else b""

    # -- connection
    def connect(self) -> "Sdb":
        last = None
        for attempt in range(1 if self.relay else 3):  # a relayed connection cannot be reopened from here
            try:
                self._connect_once()
                return self
            except (OSError, SdbError) as e:
                last = e
                self.close()
                time.sleep(0.5)
        raise SdbError(f"Keine Verbindung zu {self.ip}:{self.port} ({last}). Ist der Entwicklermodus mit dieser Server-IP aktiv?")

    def _connect_once(self) -> None:
        self.sock = self.relay or socket.create_connection((self.ip, self.port), timeout=self.timeout)
        self._send(CNXN, 0x01000000, self.max_data, b"host::laterna\0")
        key, signed = None, False
        while True:
            cmd, a0, a1, data = self._recv()
            if cmd == CNXN:
                self.max_data = min(self.max_data, a1 or self.max_data)
                self.banner = data.decode(errors="replace").strip("\0")
                return
            if cmd != AUTH:
                raise SdbError(f"Unerwartete Antwort {NAMES.get(cmd, cmd)}")
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import padding
            key = key or _sdb_key()
            if a0 == 1 and not signed:  # token -> signature
                signed = True
                self._send(AUTH, 2, 0, key.sign(data, padding.PKCS1v15(), hashes.SHA1()))
            elif a0 in (1, 3):  # signature not known yet / public key requested -> offer our key (TV may ask to allow it)
                self._send(AUTH, 3, 0, base64.b64encode(_android_pubkey(key)) + b" laterna@laterna\0")
            else:
                raise SdbError(f"Unbekannter AUTH-Typ {a0}")

    def close(self) -> None:
        try:
            if self.sock:
                self.sock.close()
        except OSError:
            pass
        self.sock = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, *a):
        self.close()

    # -- streams
    def _open(self, service: str) -> tuple[int, int]:
        lid = self.local_id
        self.local_id += 1
        self._send(OPEN, lid, 0, service.encode() + b"\0")
        while True:
            cmd, a0, a1, data = self._recv()
            if cmd == OKAY and a1 == lid:
                return lid, a0
            if cmd == CLSE and a1 == lid:
                raise SdbError(f"Fernseher lehnt '{service.split(':')[0]}' ab")

    def _write(self, lid: int, rid: int, data: bytes) -> None:
        for i in range(0, len(data), self.max_data):
            self._send(WRTE, lid, rid, data[i:i + self.max_data])
            while True:
                cmd, a0, a1, _ = self._recv()
                if cmd == OKAY and a1 == lid:
                    break
                if cmd == CLSE and a1 == lid:
                    raise SdbError("Stream vom Fernseher geschlossen")

    def _read_all(self, lid: int, rid: int, until_close: bool = True, limit_seconds: float = 300) -> bytes:
        out = b""
        end = time.time() + limit_seconds
        while time.time() < end:
            cmd, a0, a1, data = self._recv()
            if a1 != lid:
                continue
            if cmd == WRTE:
                out += data
                self._send(OKAY, lid, a0)
            elif cmd == CLSE:
                self._send(CLSE, lid, a0)
                return out
        return out

    def shell(self, command: str, timeout: float = 300) -> str:
        old = self.sock.gettimeout()
        self.sock.settimeout(timeout)
        try:
            lid, rid = self._open(f"shell:{command}")
            return self._read_all(lid, rid, limit_seconds=timeout).decode(errors="replace")
        finally:
            self.sock.settimeout(old)

    def capability(self) -> dict:
        lid, rid = self._open("capability:")
        raw = self._read_all(lid, rid)[2:].decode(errors="replace")
        return {k.strip(): v.strip() for k, _, v in (l.partition(":") for l in raw.split("\n")) if k.strip()}

    def push(self, data: bytes, remote: str) -> None:
        lid, rid = self._open("sync:")
        path = remote.encode()  # like TizenSdb: plain path, sdbd applies its default mode
        payload = b"SEND" + struct.pack("<I", len(path)) + path
        for i in range(0, len(data), 64 * 1024):
            chunk = data[i:i + 64 * 1024]
            payload += b"DATA" + struct.pack("<I", len(chunk)) + chunk
            if len(payload) >= 256 * 1024:
                self._write(lid, rid, payload)
                payload = b""
        payload += b"DONE" + struct.pack("<I", int(time.time()))
        self._write(lid, rid, payload)
        buf = b""
        end = time.time() + 120
        while time.time() < end and len(buf) < 8:
            cmd, a0, a1, d = self._recv()
            if a1 != lid:
                continue
            if cmd == WRTE:
                buf += d
                self._send(OKAY, lid, a0)
            elif cmd == CLSE:
                break
        try:
            self._send(CLSE, lid, rid)
        except OSError:
            pass
        if buf[:4] == b"FAIL":
            n = struct.unpack("<I", buf[4:8])[0] if len(buf) >= 8 else 0
            raise SdbError("Upload fehlgeschlagen: " + buf[8:8 + n].decode(errors="replace"))
        if buf[:4] != b"OKAY":
            raise SdbError("Upload: keine Bestätigung vom Fernseher")


def probe_port(ip: str, port: int = SDB_PORT, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def tv_info(ip: str) -> dict:
    """Connect via SDB and read DUID, Tizen version and paths."""
    with Sdb(ip) as s:
        return read_info(s, ip)


def read_info(s: "Sdb", ip: str) -> dict:
    """DUID, Tizen version and paths over an open connection."""
    caps = s.capability()
    duid = ""
    for _ in range(3):
        duid = s.shell("0 getduid", timeout=20).strip().splitlines()[0].strip() if True else ""
        if re.fullmatch(r"[A-Za-z0-9]{10,64}", duid or ""):
            break
        time.sleep(0.5)
    if not re.fullmatch(r"[A-Za-z0-9]{10,64}", duid or ""):
        raise SdbError(f"Geräte-ID (DUID) nicht lesbar: {duid[:80]!r}")
    return {"ip": ip, "duid": duid, "platform_version": caps.get("platform_version", ""), "sdk_toolpath": caps.get("sdk_toolpath") or "/opt/usr/apps/tmp",
            "model": caps.get("model_name") or caps.get("device_name") or "", "banner": s.banner, "capabilities": caps}


# ================================================================ discovery (SSDP)

def discover(timeout: float = 3.0) -> list[dict]:
    """Samsung TVs answer M-SEARCH for their remote-control / DIAL services."""
    import httpx
    targets = ["urn:samsung.com:device:RemoteControlReceiver:1", "urn:dial-multiscreen-org:service:dial:1", "urn:schemas-upnp-org:device:MediaRenderer:1"]
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    s.settimeout(0.5)
    for st in targets:
        msg = f'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\nST: {st}\r\n\r\n'
        s.sendto(msg.encode(), ("239.255.255.250", 1900))
    found: dict[str, dict] = {}
    end = time.time() + timeout
    while time.time() < end:
        try:
            data, addr = s.recvfrom(4096)
        except socket.timeout:
            continue
        text = data.decode(errors="replace")
        h = {k.strip().upper(): v.strip() for k, _, v in (l.partition(":") for l in text.split("\r\n")[1:]) if k}
        server = h.get("SERVER", "")
        if "samsung" not in (server + text).lower() and "tizen" not in server.lower():
            continue
        found.setdefault(addr[0], {"ip": addr[0], "server": server, "location": h.get("LOCATION")})
    s.close()
    for d in found.values():
        d["name"], d["model"] = d["ip"], ""
        if d.get("location"):
            try:
                x = httpx.get(d["location"], timeout=2).text
                m = re.search(r"<friendlyName>([^<]+)", x)
                mm = re.search(r"<modelName>([^<]+)", x)
                d["name"] = (m.group(1) if m else d["ip"]).replace("&amp;", "&")
                d["model"] = mm.group(1) if mm else ""
            except Exception:  # noqa: BLE001
                pass
        d["developer_mode"] = probe_port(d["ip"])
    return sorted(found.values(), key=lambda d: d["ip"])


# ================================================================ TVs (stored in settings)

# A "space" owns TVs and its own Samsung certificate: "home" = the household (Laterna Home members and admins),
# "u<id>" = a user outside the household, who only ever sees and signs for their own TVs.
def user_space(user: dict) -> str:
    from . import auth
    hh = auth.household(user)  # profiles of an outside account share that account's TVs
    return "home" if hh == "main" else hh


def tv_space(tv: dict) -> str:
    if tv.get("space"):
        return tv["space"]
    if tv.get("added_by"):  # entries from before spaces existed
        u = db.q("SELECT id, is_admin, home, is_guest, home_owner FROM users WHERE id = ?", (tv["added_by"],))
        if u:
            return user_space(u[0])
    return "home"


def tvs() -> list[dict]:
    try:
        return json.loads(db.get_setting("tizen_tvs") or "[]")
    except ValueError:
        return []


def save_tvs(items: list[dict]) -> None:
    db.set_setting("tizen_tvs", json.dumps(items))


def add_tv(ip: str, user: dict) -> dict:
    info = tv_info(ip)
    old = next((t for t in tvs() if t["ip"] == ip or t["duid"] == info["duid"]), None)
    space = user_space(user)
    if old and tv_space(old) != space:
        raise SdbError("Dieser Fernseher ist schon bei einem anderen Benutzer eingerichtet.")
    info["added_by"] = (old or {}).get("added_by") or user["id"]
    info["space"] = space
    if old and old.get("label"):
        info["label"] = old["label"]
    if old and old.get("apps"):
        info["apps"] = old["apps"]
    info.pop("capabilities", None)
    items = [t for t in tvs() if t["ip"] != ip and t["duid"] != info["duid"]]
    info["added"] = int(time.time())
    items.append(info)
    save_tvs(items)
    events.record("server", f"Samsung-TV {ip} verbunden (Tizen {info['platform_version']})")
    return info


# ================================================================ Samsung login (ticket-based, via helper on the user's PC)

_tickets: dict[str, dict] = {}


def login_url() -> str:
    from urllib.parse import quote
    return f"{SIGNIN_GATE}?locale=&clientId={CLIENT_ID}&redirect_uri={quote(CALLBACK, safe='')}&state={OAUTH_STATE}&tokenType=TOKEN"


def new_ticket(space: str = "home", user_id: int | None = None) -> str:
    t = secrets.token_urlsafe(18)
    _tickets[t] = {"created": time.time(), "status": "waiting", "message": "Warte auf Samsung-Anmeldung…", "space": space, "user_id": user_id}
    for k in [k for k, v in _tickets.items() if time.time() - v["created"] > 3600]:
        _tickets.pop(k, None)
    return t


def ticket_status(t: str) -> dict | None:
    st = _tickets.get(t)
    return {k: v for k, v in st.items() if k not in ("space", "user_id")} if st else None


def parse_callback(body: str) -> dict:
    """Body of Samsung's POST to the loopback callback: state=...&code=<url-encoded JSON>."""
    from urllib.parse import parse_qs, unquote
    body = body.strip()
    if body.startswith("{"):
        auth = json.loads(body)
    else:
        q = parse_qs(body, keep_blank_values=True)
        if (q.get("state") or [""])[0] != OAUTH_STATE:
            raise ValueError("Antwort gehört nicht zur Samsung-Anmeldung (state)")
        code = (q.get("code") or [""])[0]
        if not code:
            raise ValueError("Antwort enthält kein Token (code)")
        try:
            auth = json.loads(code)
        except ValueError:
            auth = json.loads(unquote(code))
    if not auth.get("access_token") or not auth.get("userId"):
        raise ValueError("Antwort enthält kein Zugriffstoken")
    return auth


def receive_login(ticket: str, body: str) -> None:
    st = _tickets.get(ticket)
    if not st or time.time() - st["created"] > 3600:
        raise ValueError("Anmeldung abgelaufen, bitte in Laterna neu starten")
    auth = parse_callback(body)
    st.update({"status": "working", "message": "Anmeldung erhalten, Zertifikat wird bei Samsung beantragt…"})
    threading.Thread(target=_make_certificate, args=(ticket, auth), daemon=True, name="laterna-tizen-cert").start()


def _make_certificate(ticket: str, auth: dict) -> None:
    st = _tickets[ticket]
    try:
        space = st.get("space", "home")
        duids = sorted({t["duid"] for t in tvs() if tv_space(t) == space})
        if not duids:
            raise ValueError("Zuerst mindestens einen Fernseher verbinden")
        email = auth.get("inputEmailID") or ""
        if not email:
            raise ValueError("Samsung hat keine E-Mail-Adresse geliefert, bitte erneut anmelden")
        create_certificates(auth["access_token"], auth["userId"], email, duids, space)
        st.update({"status": "done", "message": f"Zertifikat für {len(duids)} Fernseher erstellt"})
        events.record("server", f"Samsung-Entwicklerzertifikat für {len(duids)} Fernseher erstellt")
    except Exception as e:  # noqa: BLE001
        log.exception("Zertifikat fehlgeschlagen")
        st.update({"status": "error", "message": str(e)[:400]})


# ================================================================ certificates

def cert_dir(space: str = "home") -> Path:
    if not re.fullmatch(r"home|u\d+", space):
        raise ValueError("ungültiger Bereich")
    return _dir("signing") if space == "home" else _dir("signing-" + space)


def cert_info(space: str = "home") -> dict | None:
    p = cert_dir(space) / "meta.json"
    if not p.exists():
        return None
    meta = json.loads(p.read_text())
    try:
        from cryptography import x509
        c = x509.load_pem_x509_certificate((cert_dir(space) / "distributor.pem").read_bytes())
        meta["valid_from"] = int(c.not_valid_before_utc.timestamp())
        meta["valid_until"] = int(c.not_valid_after_utc.timestamp())
    except Exception:  # noqa: BLE001
        pass
    return meta


def _load_cert(data: bytes):
    from cryptography import x509
    data = data.strip()
    if data.startswith(b"-----"):
        return x509.load_pem_x509_certificate(data)
    if data[:1] == b"{":  # JSON wrapper
        j = json.loads(data)
        for v in j.values():
            if isinstance(v, str) and "BEGIN CERTIFICATE" in v:
                return x509.load_pem_x509_certificate(v.encode())
        raise ValueError(f"Unerwartete Antwort von Samsung: {data[:200]!r}")
    try:
        return x509.load_der_x509_certificate(data)
    except ValueError:
        return x509.load_der_x509_certificate(base64.b64decode(data))


def _samsung_error(what: str, r) -> RuntimeError:
    try:
        desc = (r.json().get("error") or {}).get("description") or r.text[:200]
    except ValueError:
        desc = r.text[:200]
    if r.status_code in (401, 403):
        return RuntimeError(f"Samsung lehnt die Anmeldung ab ({desc}). Bitte die Samsung-Anmeldung neu starten, das Token gilt nur kurz.")
    return RuntimeError(f"Samsung lehnt {what} ab ({r.status_code}): {desc}")


def create_certificates(access_token: str, user_id: str, email: str, duids: list[str], space: str = "home") -> None:
    import httpx
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    d = cert_dir(space)
    keyfile = d / "key.pem"
    if keyfile.exists():  # keep the author identity stable: TVs refuse updates signed by a different author
        key = serialization.load_pem_private_key(keyfile.read_bytes(), password=None)
    else:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        keyfile.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        os.chmod(keyfile, 0o600)
    pem = serialization.Encoding.PEM
    author_csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Laterna")])) \
        .sign(key, hashes.SHA256()).public_bytes(pem)
    san = [x509.UniformResourceIdentifier("URN:tizen:packageid=")] + [x509.UniformResourceIdentifier(f"URN:tizen:deviceid={u}") for u in duids]
    dist_csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "TizenSDK"), x509.NameAttribute(NameOID.EMAIL_ADDRESS, email)])) \
        .add_extension(x509.SubjectAlternativeName(san), critical=False).sign(key, hashes.SHA256()).public_bytes(pem)
    common = {"access_token": access_token, "user_id": user_id, "platform": "VD"}
    with httpx.Client(timeout=40) as c:
        author_file = d / "author.pem"
        if not author_file.exists() or not keyfile.exists():
            r = c.post(AUTHOR_URL, data=common, files={"csr": ("author.csr", author_csr)})
            if r.status_code >= 400:
                raise _samsung_error("das Autoren-Zertifikat", r)
            author_file.write_bytes(_load_cert(r.content).public_bytes(pem))
        dist = {**common, "privilege_level": "public", "developer_type": "Individual"}
        r1 = c.post(DISTRIBUTOR_V1, data=dist, files={"csr": ("distributor.csr", dist_csr)})
        if r1.status_code >= 400:
            raise _samsung_error("das Geräteprofil", r1)
        (d / "device-profile.xml").write_bytes(r1.content)
        r3 = c.post(DISTRIBUTOR_V3, data=dist, files={"csr": ("distributor.csr", dist_csr)})
        if r3.status_code >= 400:
            raise _samsung_error("das Verteiler-Zertifikat", r3)
        (d / "distributor.pem").write_bytes(_load_cert(r3.content).public_bytes(pem))
    (d / "meta.json").write_text(json.dumps({"email": email, "duids": duids, "created": int(time.time())}))


def certs_cover(duid: str, space: str = "home") -> bool:
    info = cert_info(space)
    return bool(info and duid in info.get("duids", []))


# ================================================================ widget signing (W3C widgets digsig profile, Tizen flavour)

DSIG = "http://www.w3.org/2000/09/xmldsig#"
DSP = "http://www.w3.org/2009/xmldsig-properties"


def _chain(leaf_pem: Path, ca_name: str) -> list[bytes]:
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    leaf = x509.load_pem_x509_certificate(leaf_pem.read_bytes())
    out = [leaf.public_bytes(serialization.Encoding.DER)]
    for f in [CA_DIR / ca_name] + sorted(CA_DIR.glob("*.c*")):
        ca = x509.load_pem_x509_certificate(f.read_bytes())
        if ca.subject == leaf.issuer and ca.subject != ca.issuer:
            out.append(ca.public_bytes(serialization.Encoding.DER))
            break
    else:
        raise RuntimeError(f"Kein passendes Samsung-Zwischenzertifikat für {leaf.issuer.rfc4514_string()}")
    return out


def _signature_xml(sig_id: str, files: list[tuple[str, bytes]], key, chain: list[bytes]) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from lxml import etree
    role = "author" if sig_id == "AuthorSignature" else "distributor"
    q = lambda tag: f"{{{DSIG}}}{tag}"  # noqa: E731
    sig = etree.Element(q("Signature"), nsmap={None: DSIG})
    sig.set("Id", sig_id)
    si = etree.SubElement(sig, q("SignedInfo"))
    etree.SubElement(si, q("CanonicalizationMethod")).set("Algorithm", "http://www.w3.org/2001/10/xml-exc-c14n#")
    etree.SubElement(si, q("SignatureMethod")).set("Algorithm", "http://www.w3.org/2001/04/xmldsig-more#rsa-sha512")
    for name, data in files:
        r = etree.SubElement(si, q("Reference"))
        r.set("URI", name)
        etree.SubElement(r, q("DigestMethod")).set("Algorithm", "http://www.w3.org/2001/04/xmlenc#sha512")
        etree.SubElement(r, q("DigestValue")).text = base64.b64encode(hashlib.sha512(data).digest()).decode()
    # <Object Id="prop"> with the widget signature properties
    obj = etree.Element(q("Object"), nsmap={None: DSIG})
    obj.set("Id", "prop")
    props = etree.SubElement(obj, q("SignatureProperties"), nsmap={"dsp": DSP})
    for pid, child, uri in (("profile", "Profile", "http://www.w3.org/ns/widgets-digsig#profile"),
                            ("role", "Role", f"http://www.w3.org/ns/widgets-digsig#role-{role}"),
                            ("identifier", "Identifier", None)):
        sp = etree.SubElement(props, q("SignatureProperty"))
        sp.set("Id", pid)
        sp.set("Target", "#" + sig_id)
        c = etree.SubElement(sp, f"{{{DSP}}}{child}")
        if uri:
            c.set("URI", uri)
        c.text = ""
    prop_c14n = etree.tostring(obj, method="c14n")  # C14N 1.0 == 1.1 for this subtree
    r = etree.SubElement(si, q("Reference"))
    r.set("URI", "#prop")
    tr = etree.SubElement(etree.SubElement(r, q("Transforms")), q("Transform"))
    tr.set("Algorithm", "http://www.w3.org/2006/12/xml-c14n11")
    etree.SubElement(r, q("DigestMethod")).set("Algorithm", "http://www.w3.org/2001/04/xmlenc#sha512")
    etree.SubElement(r, q("DigestValue")).text = base64.b64encode(hashlib.sha512(prop_c14n).digest()).decode()
    si_c14n = etree.tostring(si, method="c14n", exclusive=True)
    sv = etree.SubElement(sig, q("SignatureValue"))
    sv.text = base64.b64encode(key.sign(si_c14n, padding.PKCS1v15(), hashes.SHA512())).decode()
    x509data = etree.SubElement(etree.SubElement(sig, q("KeyInfo")), q("X509Data"))
    for der in chain:
        b64 = base64.b64encode(der).decode()
        etree.SubElement(x509data, q("X509Certificate")).text = "\n" + "\n".join(b64[i:i + 76] for i in range(0, len(b64), 76)) + "\n"
    sig.append(obj)
    return etree.tostring(sig, encoding="utf-8", xml_declaration=False)


def sign_wgt(files: list[tuple[str, bytes]], space: str = "home") -> bytes:
    """Build a signed .wgt from (path, data) entries."""
    from cryptography.hazmat.primitives import serialization
    d = cert_dir(space)
    if not (d / "distributor.pem").exists():
        raise RuntimeError("Noch kein Samsung-Zertifikat vorhanden")
    key = serialization.load_pem_private_key((d / "key.pem").read_bytes(), password=None)
    files = [(n, b) for n, b in files if n not in ("author-signature.xml", "signature1.xml") and not n.endswith("/")]
    author = _signature_xml("AuthorSignature", files, key, _chain(d / "author.pem", "vd_tizen_dev_author_ca.cer"))
    dist = _signature_xml("DistributorSignature", [("author-signature.xml", author)] + files, key, _chain(d / "distributor.pem", "vd_tizen_dev_public2.crt"))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("author-signature.xml", author)
        z.writestr("signature1.xml", dist)
        for n, b in files:
            z.writestr(n, b)
    return out.getvalue()


# ================================================================ apps & install

APPS_DIR = Path(__file__).parent / "tvapp"
APPS = {
    "laterna": {"name": "Laterna", "package": "LaternaApp", "app": "LaternaApp.Laterna", "dir": "laterna",
                "description": "Die Laterna-App: Profile, Startseite, Mediatheken, Serien und Wiedergabe mit dem Samsung-Player."},
    "test": {"name": "Laterna Test", "package": "LaternaTst", "app": "LaternaTst.Test", "dir": "test",
             "description": "Kleine Test-App: prüft Verbindung und Fernbedienung."},
}


# Version of the TV app itself, independent of the server: raise it only when tvapp/ changes,
# so TVs are not updated after every server release.
TVAPP_VERSION = "1.57.16"
# Version of the installed shell (config.xml, index.html loader, icons, fallback copy). Since 1.46 a Samsung TV loads app.js and
# style.css from the server at every start (GET /tv/app/...), so UI updates need no reinstall. Raise TVSHELL_VERSION only when
# something that lives ONLY in the package changes (config.xml, privileges, icon, index.html, loader): then TVs reinstall as before.
TVSHELL_VERSION = "2"


def build_app(app_key: str, server_url: str, space: str = "home") -> tuple[bytes, dict]:
    __version__ = TVAPP_VERSION
    meta = APPS[app_key]
    # Tizen rejects packages whose id is not exactly 10 alphanumeric characters (install failed[118])
    if not re.fullmatch(r"[A-Za-z0-9]{10}", meta["package"]) or not meta["app"].startswith(meta["package"] + "."):
        raise RuntimeError(f"Ungültige Paket-ID {meta['package']!r}: Tizen verlangt genau 10 Buchstaben/Ziffern")
    cfg = (APPS_DIR / meta["dir"] / "config.xml").read_text()
    if f'package="{meta["package"]}"' not in cfg or f'id="{meta["app"]}"' not in cfg:
        raise RuntimeError("config.xml passt nicht zur App-Definition (Paket-ID)")
    src = APPS_DIR / meta["dir"]
    files = []
    for p in sorted(src.rglob("*")):
        if p.is_file():
            data = p.read_bytes()
            rel = p.relative_to(src).as_posix()
            if rel in ("config.xml", "index.html", "app.js", "style.css"):
                data = data.decode().replace("@@SERVER@@", server_url.rstrip("/")).replace("@@VERSION@@", __version__).replace("@@SHELL@@", TVSHELL_VERSION).encode()
            files.append((rel, data))
    return sign_wgt(files, space), meta


_jobs: dict[str, dict] = {}


def running_job(ip: str) -> str | None:
    return next((k for k, j in _jobs.items() if j["ip"] == ip and j["status"] == "running"), None)


def job(job_id: str) -> dict | None:
    return _jobs.get(job_id)


def start_install(ip: str, app_key: str, server_url: str, auto: bool = False, launch: bool = True, delay: float = 0.0) -> str:
    """launch=False: the app asked for the update while closing; install quietly and leave the TV where it is.
    delay: seconds to wait first, so the closing app is really gone before the installer replaces it."""
    jid = secrets.token_hex(6)
    _jobs[jid] = {"status": "running", "log": [], "ip": ip, "app": app_key, "started": time.time(), "auto": auto, "launch": launch}
    threading.Thread(target=_install, args=(jid, ip, app_key, server_url, launch, delay), daemon=True, name="laterna-tizen-install").start()
    return jid


def _install_session(s: "Sdb", tv: dict, app_key: str, wgt: bytes, meta: dict, say, launch: bool = True) -> None:
    """Install over an open SDB connection (direct, or through the helper on the user's PC)."""
    space = tv_space(tv)
    caps = s.capability()
    ver = caps.get("platform_version", "")
    tool = caps.get("sdk_toolpath") or "/opt/usr/apps/tmp"
    say(f"Tizen {ver or '?'}, Ablage {tool}")
    try:
        major_minor = tuple(int(x) for x in ver.split(".")[:2])
    except ValueError:
        major_minor = (9, 0)
    if major_minor <= (4, 0):  # older TVs: authorize the device with the profile from Samsung
        target = "/home/developer" if major_minor < (3, 0) else tool
        say("Geräteprofil wird übertragen…")
        s.push((cert_dir(space) / "device-profile.xml").read_bytes(), f"{target}/device-profile.xml")
    remote = f"{tool}/{meta['package']}.wgt"
    say(f"Lade {len(wgt) // 1024} KB auf den Fernseher…")
    s.push(wgt, remote)
    say("Installiere…")
    out = s.shell(f"0 vd_appinstall {meta['app']} {remote}", timeout=180)
    for line in out.splitlines():
        if line.strip():
            say("TV: " + line.strip()[:200])
    if "install failed[" in out.lower() or "val[fail]" in out.lower():
        hint = ""
        if "install failed[118]" in out:
            hint = (" (Auf dem Fernseher ist noch eine Laterna-App mit einem anderen Zertifikat installiert. Bitte am Fernseher unter "
                    "Apps › Laterna › Löschen entfernen und dann hier erneut installieren.)")
        elif "118, -4" in out or "118,-4" in out:
            hint = " (Der Fernseher lehnt das Paket ab: Tizen-Version oder Berechtigungen passen nicht.)"
        elif "-22" in out or "118022" in out:
            hint = " (Signatur oder Zertifikat passt nicht zu diesem Fernseher.)"
        elif "already" in out.lower() or "certificate" in out.lower():
            hint = " (Eine ältere Version mit anderem Zertifikat ist installiert: am TV unter Apps löschen und erneut versuchen.)"
        raise RuntimeError("Installation fehlgeschlagen" + hint)
    if launch:
        say("Starte die App…")
        s2 = s.shell(f"0 was_execute {meta['app']}", timeout=30).strip()
        if s2:
            say("TV: " + s2[:200])
    else:
        say("Installiert; die App wird nicht gestartet (Update im Hintergrund).")
    items = tvs()
    for t in items:
        if t["duid"] == tv["duid"]:
            t.setdefault("apps", {})[app_key] = {"installed": int(time.time()), "version": TVAPP_VERSION, "shell": TVSHELL_VERSION}
    save_tvs(items)


def _install(jid: str, ip: str, app_key: str, server_url: str, launch: bool = True, delay: float = 0.0) -> None:
    j = _jobs[jid]
    say = lambda m: (j["log"].append(m), log.info("TV %s: %s", ip, m))  # noqa: E731
    if delay:
        time.sleep(delay)
    try:
        tv = next((t for t in tvs() if t["ip"] == ip and not t.get("remote")), None)
        if not tv:
            raise RuntimeError("Fernseher ist nicht verbunden")
        space = tv_space(tv)
        if not certs_cover(tv["duid"], space):
            raise RuntimeError("Das Zertifikat deckt diesen Fernseher noch nicht ab, bitte (erneut) bei Samsung anmelden")
        say("App wird gebaut und signiert…")
        wgt, meta = build_app(app_key, server_url, space)
        say(f"Verbinde mit {ip}…")
        with Sdb(ip) as s:
            _install_session(s, tv, app_key, wgt, meta, say, launch)
        j["status"] = "done"
        say("Fertig.")
        _note_result(ip, None, j.get("auto"))
        events.record("server", f"{meta['name']} auf Samsung-TV {ip} installiert")
    except Exception as e:  # noqa: BLE001
        j["status"] = "error"
        say(f"Fehler: {e}")
        # a TV that is simply off or unreachable (e.g. switched off right after the app closed) is no reason to give up on this version
        unreachable = isinstance(e, SdbError) and "Keine Verbindung" in str(e)
        _note_result(ip, str(e), bool(j.get("auto")) and not unreachable)


def _note_result(ip: str, error: str | None, auto: bool) -> None:
    """Remember the last install result on the TV entry. A failed automatic update is not retried for this version
    (otherwise the TV app would be closed for a new attempt on every start)."""
    items = tvs()
    for t in items:
        if t["ip"] == ip and not t.get("remote"):
            t["last_error"] = error
            if error and auto:
                t["auto_failed"] = TVAPP_VERSION
            elif not error:
                t.pop("auto_failed", None)
    save_tvs(items)


def uninstall(ip: str, app_key: str) -> str:
    meta = APPS[app_key]
    with Sdb(ip) as s:
        out = s.shell(f"0 vd_appuninstall {meta['app']}", timeout=60)
    items = tvs()
    for t in items:
        if t["ip"] == ip:
            t.get("apps", {}).pop(app_key, None)
    save_tvs(items)
    return out.strip()


# ================================================================ remote install (TV outside the server's network)
# The user runs a small helper on a PC in the TV's network. It opens the TCP connection to the TV (port 26101) and
# forwards the bytes over HTTPS to Laterna, so the normal SDB client above runs unchanged on the server side.

class RelaySock:
    """Socket-like pipe; the helper polls it: bytes from the TV go "up", bytes for the TV come "down"."""

    def __init__(self):
        self.up, self.down = bytearray(), bytearray()
        self.cv = threading.Condition()
        self.closed = False      # TV side closed (or the SDB client is done)
        self.finished = False    # server side done, helper may disconnect
        self.timeout = 40.0
        self.last_poll = time.time()

    # -- used by Sdb
    def settimeout(self, t):
        self.timeout = t or 40.0

    def gettimeout(self):
        return self.timeout

    def sendall(self, data: bytes) -> None:
        with self.cv:
            self.down += data
            self.cv.notify_all()

    def recv(self, n: int) -> bytes:
        end = time.time() + self.timeout
        with self.cv:
            while not self.up and not self.closed:
                if time.time() - self.last_poll > 25:
                    raise OSError("Der Helfer auf dem PC antwortet nicht mehr")
                left = end - time.time()
                if left <= 0:
                    raise socket.timeout("Zeitüberschreitung: der Fernseher antwortet nicht")
                self.cv.wait(min(left, 1.0))
            if not self.up:
                return b""
            out = bytes(self.up[:n])
            del self.up[:n]
            return out

    def close(self) -> None:
        with self.cv:
            self.closed = True
            self.cv.notify_all()

    # -- used by the helper's poll request
    def finish(self) -> None:
        with self.cv:
            self.finished = True
            self.cv.notify_all()

    def exchange(self, up: bytes, tv_closed: bool, wait: float = 1.5) -> tuple[bytes, bool]:
        with self.cv:
            self.last_poll = time.time()
            if up:
                self.up += up
            if tv_closed:
                self.closed = True
            self.cv.notify_all()
            end = time.time() + wait
            while not self.down and not self.finished and time.time() < end:
                self.cv.wait(max(0.05, end - time.time()))
            down = bytes(self.down)
            self.down.clear()
            return down, self.finished and not self.down


_remote: dict[str, dict] = {}


def remote_session(ticket: str) -> dict | None:
    return _remote.get(ticket)


def remote_begin(ticket: str, tv_ip: str, server_url: str) -> None:
    st = _tickets.get(ticket)
    if not st or time.time() - st["created"] > 3600 or not st.get("user_id"):
        raise ValueError("Ticket abgelaufen: in Laterna unter Einstellungen › Samsung TV neu starten")
    old = _remote.get(ticket)
    if old and old["status"] == "running":
        raise ValueError("Es läuft schon eine Installation")
    sess = {"relay": RelaySock(), "log": [], "status": "running", "started": time.time()}
    _remote[ticket] = sess
    threading.Thread(target=_remote_job, args=(sess, tv_ip, st["space"], st["user_id"], server_url), daemon=True, name="laterna-tizen-remote").start()


def _register_remote(info: dict, space: str, user_id: int) -> dict:
    items = tvs()
    old = next((t for t in items if t["duid"] == info["duid"]), None)
    if old and tv_space(old) != space:
        raise SdbError("Dieser Fernseher ist schon bei einem anderen Benutzer eingerichtet.")
    tv = {k: v for k, v in info.items() if k != "capabilities"}
    tv.update({"space": space, "remote": True, "added_by": (old or {}).get("added_by") or user_id, "added": int(time.time())})
    for k in ("apps", "label"):
        if old and old.get(k):
            tv[k] = old[k]
    save_tvs([t for t in items if t["duid"] != info["duid"]] + [tv])
    return tv


def _remote_job(sess: dict, tv_ip: str, space: str, user_id: int, server_url: str) -> None:
    say = lambda m: (sess["log"].append(m), log.info("Remote-TV %s: %s", tv_ip, m))  # noqa: E731
    relay = sess["relay"]
    try:
        with Sdb(tv_ip, relay=relay, timeout=40) as s:
            say("Verbunden mit dem Fernseher.")
            tv = _register_remote(read_info(s, tv_ip), space, user_id)
            say(f"{tv.get('model') or tv.get('banner') or 'Samsung TV'} · Tizen {tv.get('platform_version') or '?'}")
            if not certs_cover(tv["duid"], space):
                sess["status"] = "need_login"
                say("Für diesen Fernseher gibt es noch kein Samsung-Zertifikat: jetzt folgt die Samsung-Anmeldung.")
                return
            say("App wird gebaut und signiert…")
            wgt, meta = build_app("laterna", server_url, space)
            _install_session(s, tv, "laterna", wgt, meta, say)
        sess["status"] = "done"
        say("Fertig. Laterna ist auf dem Fernseher installiert.")
        events.record("server", f"Laterna über den Helfer auf Samsung-TV {tv_ip} installiert (Bereich {space})")
    except Exception as e:  # noqa: BLE001
        sess["status"] = "error"
        say(f"Fehler: {e}")
    finally:
        relay.close()
        relay.finish()


def hosted_file(name: str) -> bytes:
    """app.js / style.css of the current TV app, loaded by the installed shell at every start (since 1.46)."""
    if name not in ("app.js", "style.css"):
        raise FileNotFoundError(name)
    data = (APPS_DIR / APPS["laterna"]["dir"] / name).read_bytes()
    if name == "app.js":  # the running code reports the server's version, not the one of the installed fallback copy
        data = (f'if (!window.LATERNA_STARTED) {{ window.LATERNA_VERSION = "{TVAPP_VERSION}"; window.LATERNA_SOURCE = "server"; '
                f'window.LATERNA_CODE = "{code_version()}"; }}\n').encode() + data
    return data


_code_cache: tuple = (None, "")


def code_version() -> str:
    """Identifies the exact TV code the server hands out (version + content hash). Every change to app.js/style.css changes it,
    so running TV apps notice a new version even when TVAPP_VERSION was not raised."""
    global _code_cache
    import hashlib
    d = APPS_DIR / APPS["laterna"]["dir"]
    key = tuple((d / n).stat().st_mtime_ns for n in ("app.js", "style.css"))
    if _code_cache[0] != key:
        h = hashlib.sha1((d / "app.js").read_bytes() + (d / "style.css").read_bytes()).hexdigest()[:10]
        _code_cache = (key, f"{TVAPP_VERSION}+{h}")
    return _code_cache[1]


def install_current(inst: dict | None) -> bool:
    """The installed app needs no reinstall: same version, or (since 1.46) the same shell, which loads the rest from the server."""
    return bool(inst) and (inst.get("version") == TVAPP_VERSION or inst.get("shell") == TVSHELL_VERSION)
