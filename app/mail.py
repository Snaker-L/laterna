"""Outgoing e-mail for user invitations.

Two modes (setting mail_mode):
  smtp   - relay through an external SMTP account (host/port/user/password)
  direct - built-in mail server: look up the recipient's MX records and deliver on port 25 ourselves,
           optionally DKIM-signed. Works without any mail account, but needs outbound port 25 and
           proper DNS (SPF/DKIM) for the sender domain or big providers will reject/spam-folder it.
"""
import base64
import logging
import smtplib
import socket
import ssl
import subprocess
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path
from urllib.parse import urlparse

from . import config, db

log = logging.getLogger("laterna.mail")
KEYS = ("mail_mode", "smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from", "smtp_security", "public_url",
        "mail_hostname", "dkim_enabled", "dkim_selector")
DKIM_DIR = config.CONFIG_DIR / "mail"
DKIM_KEY = DKIM_DIR / "dkim.key"


def settings() -> dict:
    s = {k: db.get_setting(k) for k in KEYS}
    s["mail_mode"] = s["mail_mode"] or "smtp"
    s["smtp_port"] = int(s["smtp_port"] or 0) or None
    s["smtp_security"] = s["smtp_security"] or "starttls"  # starttls | ssl | none
    s["dkim_enabled"] = (s["dkim_enabled"] or "0") == "1"
    s["dkim_selector"] = s["dkim_selector"] or "laterna"
    return s


def configured() -> bool:
    s = settings()
    if not s["smtp_from"]:
        return False
    return True if s["mail_mode"] == "direct" else bool(s["smtp_host"])


def sender_domain(s: dict | None = None) -> str:
    s = s or settings()
    return (s["smtp_from"] or "").rsplit("@", 1)[-1].strip().lower()


def helo_name(s: dict | None = None) -> str:
    s = s or settings()
    if s["mail_hostname"]:
        return s["mail_hostname"].strip()
    host = urlparse(s["public_url"] or "").hostname
    return host or socket.getfqdn()


# ------------------------------------------------------------------ DKIM

def dkim_ready() -> bool:
    return DKIM_KEY.exists()


def dkim_generate() -> None:
    """Create a 2048-bit RSA key for DKIM signing (openssl from the image)."""
    DKIM_DIR.mkdir(parents=True, exist_ok=True)
    try:
        DKIM_DIR.chmod(0o700)
    except OSError:
        pass
    r = subprocess.run(["openssl", "genrsa", "-out", str(DKIM_KEY), "2048"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError("DKIM-Schlüssel konnte nicht erzeugt werden: " + (r.stderr.strip() or "openssl fehlt"))
    DKIM_KEY.chmod(0o600)


def dkim_dns_record(s: dict | None = None) -> dict | None:
    """The TXT record the user has to publish: <selector>._domainkey.<domain>."""
    s = s or settings()
    if not DKIM_KEY.exists():
        return None
    r = subprocess.run(["openssl", "rsa", "-in", str(DKIM_KEY), "-pubout", "-outform", "DER"], capture_output=True, timeout=30)
    if r.returncode != 0:
        return None
    pub = base64.b64encode(r.stdout).decode()
    return {"name": f"{s['dkim_selector']}._domainkey.{sender_domain(s)}", "type": "TXT", "value": f"v=DKIM1; k=rsa; p={pub}"}


def _dkim_sign(raw: bytes, s: dict) -> bytes:
    import dkim  # dkimpy
    sig = dkim.sign(raw, s["dkim_selector"].encode(), sender_domain(s).encode(), DKIM_KEY.read_bytes(),
                    include_headers=[b"from", b"to", b"subject", b"date", b"message-id"])
    return sig + raw


# ------------------------------------------------------------------ delivery

def _message(to: str, subject: str, body: str, s: dict) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((db.get_setting("server_name") or "Laterna", s["smtp_from"]))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender_domain(s) or None)
    msg.set_content(body)
    return msg


def mx_hosts(domain: str) -> list[str]:
    """MX hosts by preference; the domain itself when it has no MX record (RFC 5321)."""
    import dns.resolver
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=10)
        hosts = sorted((r.preference, str(r.exchange).rstrip(".")) for r in answers)
        return [h for _, h in hosts if h] or [domain]
    except (dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        return [domain]
    except dns.resolver.NXDOMAIN:
        raise RuntimeError(f"Domain {domain} existiert nicht")
    except Exception as e:  # noqa: BLE001  (timeouts etc.)
        raise RuntimeError(f"MX-Abfrage für {domain} fehlgeschlagen: {e}")


def _send_direct(msg: EmailMessage, to: str, s: dict) -> str:
    domain = to.rsplit("@", 1)[-1].strip().lower()
    if not domain or "@" not in to:
        raise RuntimeError("Ungültige Empfängeradresse")
    hosts = mx_hosts(domain)
    raw = msg.as_bytes()
    if s["dkim_enabled"] and DKIM_KEY.exists():
        raw = _dkim_sign(raw, s)
    tls = ssl.create_default_context()
    tls.check_hostname = False
    tls.verify_mode = ssl.CERT_NONE  # opportunistic TLS like every MTA: encrypt if offered, don't fail on odd certs
    errors = []
    for host in hosts:
        try:
            with smtplib.SMTP(host, 25, local_hostname=helo_name(s), timeout=30) as c:
                c.ehlo()
                if c.has_extn("starttls"):
                    c.starttls(context=tls)
                    c.ehlo()
                c.sendmail(s["smtp_from"], [to], raw)
            return host
        except smtplib.SMTPRecipientsRefused as e:
            code, text = next(iter(e.recipients.values()))
            raise RuntimeError(f"{host} lehnt den Empfänger ab: {code} {text.decode(errors='replace') if isinstance(text, bytes) else text}")
        except smtplib.SMTPResponseException as e:
            text = e.smtp_error.decode(errors="replace") if isinstance(e.smtp_error, bytes) else str(e.smtp_error)
            if 500 <= e.smtp_code < 600:
                raise RuntimeError(f"{host} lehnt die Mail ab: {e.smtp_code} {text}")
            errors.append(f"{host}: {e.smtp_code} {text}")
        except (OSError, smtplib.SMTPException) as e:
            errors.append(f"{host}: {e}")
    hint = " – ausgehender Port 25 vom Internetanschluss gesperrt?" if any("timed out" in x or "Connection refused" in x or "Network is unreachable" in x for x in errors) else ""
    raise RuntimeError(f"Kein Mailserver von {domain} erreichbar: " + "; ".join(errors) + hint)


def _send_smtp(msg: EmailMessage, to: str, s: dict) -> str:
    if not s["smtp_host"]:
        raise RuntimeError("SMTP nicht konfiguriert (Server fehlt)")
    port = s["smtp_port"] or (465 if s["smtp_security"] == "ssl" else 587)
    if s["smtp_security"] == "ssl":
        client = smtplib.SMTP_SSL(s["smtp_host"], port, timeout=20, context=ssl.create_default_context())
    else:
        client = smtplib.SMTP(s["smtp_host"], port, timeout=20)
    with client:
        client.ehlo()
        if s["smtp_security"] == "starttls":
            client.starttls(context=ssl.create_default_context())
            client.ehlo()
        if s["smtp_user"]:
            client.login(s["smtp_user"], s["smtp_password"] or "")
        client.send_message(msg)
    return s["smtp_host"]


def send(to: str, subject: str, body: str) -> str:
    """Send a plain-text mail; returns the server used or raises RuntimeError with a readable reason."""
    s = settings()
    if not s["smtp_from"]:
        raise RuntimeError("Absenderadresse fehlt (Einstellungen › E-Mail)")
    msg = _message(to.strip(), subject, body, s)
    try:
        via = _send_direct(msg, to.strip(), s) if s["mail_mode"] == "direct" else _send_smtp(msg, to.strip(), s)
    except RuntimeError:
        raise
    except (smtplib.SMTPException, OSError) as e:
        raise RuntimeError(f"Mailversand fehlgeschlagen: {e}") from e
    log.info("Mail an %s über %s gesendet: %s", to, via, subject)
    return via


# ------------------------------------------------------------------ diagnostics for the settings page

def _port_open(host: str, port: int, timeout: float = 6) -> tuple[bool, str]:
    """TCP check, IPv4 first (IPv6 is often unrouted in containers and would mask the real error)."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        return False, f"DNS: {e}"
    infos.sort(key=lambda i: i[0] != socket.AF_INET)
    last = "keine Adresse"
    for family, _, _, _, addr in infos:
        try:
            with socket.create_connection(addr[:2], timeout=timeout) as sock:
                sock.settimeout(timeout)
                banner = sock.recv(200).decode(errors="replace").strip()
            return True, banner[:120]
        except OSError as e:
            last = f"{addr[0]}: {e}"
            if family == socket.AF_INET and "timed out" in str(e):
                break  # IPv4 timeout = filtered; no point trying IPv6
    return False, last


def public_ip() -> str | None:
    try:
        import httpx
        r = httpx.get("https://api.ipify.org", timeout=8)
        return r.text.strip() if r.status_code == 200 else None
    except Exception:  # noqa: BLE001
        return None


def diagnose(test_domain: str | None = None) -> dict:
    """Everything the user needs to see for direct delivery: MX reachability, DKIM record, SPF suggestion."""
    s = settings()
    out = {"mode": s["mail_mode"], "from": s["smtp_from"], "domain": sender_domain(s), "helo": helo_name(s), "problems": [], "mx": []}
    if not s["smtp_from"] or "@" not in s["smtp_from"]:
        out["problems"].append("Absenderadresse fehlt oder ungültig")
    domain = (test_domain or "").strip().lower() or "gmail.com"
    out["test_domain"] = domain
    try:
        for host in mx_hosts(domain)[:3]:
            ok, info = _port_open(host, 25)
            out["mx"].append({"host": host, "port25": ok, "info": info})
        if out["mx"] and not any(m["port25"] for m in out["mx"]):
            out["problems"].append("Port 25 ausgehend ist blockiert (typisch bei Privatanschlüssen). Direktversand kann so nicht funktionieren; "
                                   "alternativ Modus „Externer SMTP-Server“ mit einem Mailkonto verwenden.")
    except RuntimeError as e:
        out["problems"].append(str(e))
    ip = public_ip()
    out["public_ip"] = ip
    if out["domain"]:
        out["spf"] = {"name": out["domain"], "type": "TXT", "value": f"v=spf1 {'ip4:' + ip + ' ' if ip else ''}~all"}
    out["dkim"] = dkim_dns_record(s) if s["dkim_enabled"] else None
    out["dkim_key"] = DKIM_KEY.exists()
    if s["dkim_enabled"] and not DKIM_KEY.exists():
        out["problems"].append("DKIM aktiviert, aber noch kein Schlüssel erzeugt")
    if out["domain"] and out["domain"].endswith((".local", ".lan", ".home", ".internal", "localhost")):
        out["problems"].append(f"Absenderdomain {out['domain']} ist nicht öffentlich erreichbar; große Anbieter nehmen Mails davon nicht an. "
                               "Eine eigene Domain mit DNS-Zugriff ist für den Direktversand nötig.")
    return out


def invitation(username: str, password: str, url: str, server_name: str, new_user: bool = True) -> tuple[str, str]:
    subject = f"Dein Zugang zu {server_name}" if new_user else f"Neues Passwort für {server_name}"
    body = (f"Hallo {username},\n\n"
            + (f"für dich wurde ein Zugang zu {server_name} angelegt.\n\n" if new_user else f"dein Passwort für {server_name} wurde neu gesetzt.\n\n")
            + f"Adresse:      {url}\nBenutzername: {username}\nPasswort:     {password}\n\n"
            "Beim ersten Anmelden wirst du aufgefordert, ein eigenes Passwort zu wählen.\n\n"
            f"Viel Spaß,\n{server_name}\n")
    return subject, body
