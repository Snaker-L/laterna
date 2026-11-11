"""Helper scripts for installing the Samsung TV app on a TV outside the server's network.

The user runs one of them on a PC in the TV's network. The helper finds the TV, opens the developer connection
(port 26101) and forwards it over HTTPS to Laterna, which installs as usual. If the user has no Samsung certificate
for that TV yet, the helper also handles the Samsung login (callback on localhost:4794) and then installs.
"""
import re


def _check(base: str, ticket: str, login: str) -> None:
    # all three end up inside a script
    if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+", base) or not re.fullmatch(r"[A-Za-z0-9_\-]+", ticket) or "'" in login or '"' in login:
        raise ValueError("ungültige Werte für den Helfer")


def remote_py(base: str, ticket: str, login: str) -> str:
    _check(base, ticket, login)
    return PY.replace("%%BASE%%", base).replace("%%TICKET%%", ticket).replace("%%LOGIN%%", login)


def remote_ps1(base: str, ticket: str, login: str) -> str:
    _check(base, ticket, login)
    return PS1.replace("%%BASE%%", base).replace("%%TICKET%%", ticket).replace("%%LOGIN%%", login)


PY = r'''# Laterna: Helfer, der die Laterna-App auf einen Samsung-Fernseher in DIESEM Netzwerk spielt.
# Er verbindet sich mit dem Fernseher (Entwicklermodus, Port 26101) und reicht die Verbindung an Laterna weiter.
import base64, http.server, json, socket, sys, threading, time, urllib.request, webbrowser
LATERNA, TICKET, LOGIN = "%%BASE%%", "%%TICKET%%", "%%LOGIN%%"
PORT = 26101


def api(path, body=None, timeout=40):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(LATERNA + path, data=data, method="POST" if data else "GET", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get("detail")
        except Exception:
            msg = str(e)
        sys.exit("Fehler von Laterna: %s" % msg)


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # no packet is sent, only picks the LAN interface
        return s.getsockname()[0]
    finally:
        s.close()


def port_open(ip):
    try:
        socket.create_connection((ip, PORT), 1.5).close()
        return True
    except OSError:
        return False


def find_tvs():
    found = set()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.settimeout(0.5)
    for st in ["urn:samsung.com:device:RemoteControlReceiver:1", "urn:dial-multiscreen-org:service:dial:1"]:
        msg = "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\nST: %s\r\n\r\n" % st
        try:
            s.sendto(msg.encode(), ("239.255.255.250", 1900))
        except OSError:
            pass
    end = time.time() + 3
    while time.time() < end:
        try:
            data, addr = s.recvfrom(4096)
            if b"samsung" in data.lower() or b"tizen" in data.lower():
                found.add(addr[0])
        except socket.timeout:
            pass
        except OSError:
            break
    return sorted(found)


def relay(ip):
    api("/api/tizen/remote/%s/begin" % TICKET, {"ip": ip})
    sock = socket.create_connection((ip, PORT), 10)
    sock.setblocking(False)
    log_from, closed = 0, False
    while True:
        up = b""
        while not closed:
            try:
                d = sock.recv(65536)
            except BlockingIOError:
                break
            except OSError:
                closed = True
                break
            if not d:
                closed = True
                break
            up += d
        r = api("/api/tizen/remote/%s/poll" % TICKET, {"up": base64.b64encode(up).decode(), "closed": closed, "log_from": log_from}, timeout=60)
        for line in r["log"]:
            print("   " + line)
        log_from += len(r["log"])
        if r["down"] and not closed:
            sock.setblocking(True)
            sock.sendall(base64.b64decode(r["down"]))
            sock.setblocking(False)
        if r["finished"]:
            sock.close()
            return r["status"]


def samsung_login():
    done = threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                req = urllib.request.Request(LATERNA + "/api/tizen/login/callback?ticket=" + TICKET, data=body, headers={"Content-Type": "text/plain"})
                urllib.request.urlopen(req, timeout=30).read()
                msg = "Anmeldung an Laterna übergeben. Du kannst dieses Fenster schließen."
                done.set()
            except Exception as e:
                msg = "Fehler beim Weiterreichen an Laterna: %s" % e
            html = ("<html><head><meta charset='utf-8'></head><body style='font-family:sans-serif;background:#1f2326;color:#eee;padding:3em'><h2>%s</h2></body></html>" % msg).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

    try:
        srv = http.server.HTTPServer(("127.0.0.1", 4794), H)
    except OSError:
        sys.exit("Port 4794 ist belegt. Läuft der Helfer schon in einem anderen Fenster?")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("\n Samsung-Anmeldung: Der Browser öffnet sich, bitte dort mit deinem Samsung-Konto anmelden.")
    print(" Falls sich nichts öffnet, diese Adresse aufrufen:\n " + LOGIN)
    try:
        webbrowser.open(LOGIN)
    except Exception:
        pass
    if not done.wait(15 * 60):
        sys.exit("Keine Samsung-Anmeldung erhalten.")
    srv.shutdown()
    print(" Zertifikat wird bei Samsung beantragt …")
    while True:
        time.sleep(2)
        st = api("/api/tizen/remote/%s/login" % TICKET)
        if st["status"] == "done":
            print(" " + st["message"])
            return
        if st["status"] == "error":
            sys.exit("Fehler: " + st["message"])


def main():
    print("\n Laterna für Samsung-Fernseher\n")
    pc = local_ip()
    if len(sys.argv) > 1:
        ip = sys.argv[1]
    else:
        ip = None
        while not ip:
            print(" Suche Samsung-Fernseher in diesem Netzwerk …")
            tvs = find_tvs()
            ready = [t for t in tvs if port_open(t)]
            if len(ready) == 1:
                ip = ready[0]
            elif len(ready) > 1:
                for i, t in enumerate(ready, 1):
                    print("   %d) %s" % (i, t))
                n = input(" Welcher Fernseher? Nummer: ").strip()
                ip = ready[int(n) - 1] if n.isdigit() and 0 < int(n) <= len(ready) else None
            else:
                if tvs:
                    print(" Gefunden, aber ohne Entwicklermodus: " + ", ".join(tvs))
                print("\n Am Fernseher den Entwicklermodus einschalten:")
                print("   1. Apps öffnen, auf der Fernbedienung 1 2 3 4 5 drücken")
                print("   2. Developer mode: On, Host PC IP: %s" % pc)
                print("   3. Fernseher ganz aus- und wieder einschalten (Ein/Aus-Taste lange drücken)\n")
                v = input(" Danach Enter drücken (oder die IP-Adresse des Fernsehers eingeben): ").strip()
                if v:
                    ip = v if port_open(v) else None
                    if not ip:
                        print(" %s antwortet nicht. Ist der Entwicklermodus mit der Host PC IP %s aktiv?" % (v, pc))
    print(" Fernseher: %s\n" % ip)
    for _ in range(2):
        status = relay(ip)
        if status == "need_login":
            samsung_login()
            print("\n Installiere jetzt …")
            continue
        break
    if status == "done":
        print("\n Fertig! Laterna ist auf dem Fernseher. Beim ersten Start zeigt er einen Code: %s/link öffnen und eingeben." % LATERNA)
    else:
        print("\n Die Installation hat nicht geklappt. Die Meldungen oben zeigen, woran es lag.")


main()
'''


PS1 = r'''# Laterna: Helfer, der die Laterna-App auf einen Samsung-Fernseher in DIESEM Netzwerk spielt.
# Er verbindet sich mit dem Fernseher (Entwicklermodus, Port 26101) und reicht die Verbindung an Laterna weiter.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$laterna = '%%BASE%%'; $ticket = '%%TICKET%%'; $login = '%%LOGIN%%'; $port = 26101

function Api($path, $body) {
  try {
    if ($null -eq $body) { return Invoke-RestMethod -Uri ($laterna + $path) -TimeoutSec 60 }
    return Invoke-RestMethod -Method Post -Uri ($laterna + $path) -ContentType 'application/json' -Body ($body | ConvertTo-Json -Compress) -TimeoutSec 60
  } catch {
    $msg = $_.Exception.Message; try { $msg = ($_.ErrorDetails.Message | ConvertFrom-Json).detail } catch { }
    Write-Host ('Fehler von Laterna: ' + $msg) -ForegroundColor Red; throw 'abbruch'
  }
}
function LocalIp {
  $u = New-Object System.Net.Sockets.UdpClient; $u.Connect('192.0.2.1', 9)
  $ip = $u.Client.LocalEndPoint.Address.ToString(); $u.Close(); return $ip
}
function PortOpen($ip) {
  $c = New-Object System.Net.Sockets.TcpClient
  try { $ok = $c.ConnectAsync($ip, $port).Wait(1500) -and $c.Connected } catch { $ok = $false }
  $c.Close(); return $ok
}
function FindTvs {
  $found = @{}; $u = New-Object System.Net.Sockets.UdpClient; $u.Client.ReceiveTimeout = 500
  $ep = New-Object System.Net.IPEndPoint ([System.Net.IPAddress]::Parse('239.255.255.250')), 1900
  foreach ($st in 'urn:samsung.com:device:RemoteControlReceiver:1', 'urn:dial-multiscreen-org:service:dial:1') {
    $m = [Text.Encoding]::ASCII.GetBytes("M-SEARCH * HTTP/1.1`r`nHOST: 239.255.255.250:1900`r`nMAN: `"ssdp:discover`"`r`nMX: 2`r`nST: $st`r`n`r`n")
    try { [void]$u.Send($m, $m.Length, $ep) } catch { }
  }
  $end = (Get-Date).AddSeconds(3)
  while ((Get-Date) -lt $end) {
    try { $from = New-Object System.Net.IPEndPoint ([System.Net.IPAddress]::Any), 0; $d = $u.Receive([ref]$from)
          $t = [Text.Encoding]::ASCII.GetString($d).ToLower(); if ($t.Contains('samsung') -or $t.Contains('tizen')) { $found[$from.Address.ToString()] = 1 } } catch { }
  }
  $u.Close(); return @($found.Keys | Sort-Object)
}
function Relay($ip) {
  [void](Api "/api/tizen/remote/$ticket/begin" @{ ip = $ip })
  $tcp = New-Object System.Net.Sockets.TcpClient; $tcp.Connect($ip, $port); $s = $tcp.GetStream()
  $logFrom = 0; $closed = $false; $buf = New-Object byte[] 65536
  while ($true) {
    $ms = New-Object System.IO.MemoryStream
    while (-not $closed -and $s.DataAvailable) { $n = $s.Read($buf, 0, $buf.Length); if ($n -le 0) { $closed = $true } else { $ms.Write($buf, 0, $n) } }
    if (-not $closed -and $tcp.Client.Poll(0, [System.Net.Sockets.SelectMode]::SelectRead) -and $tcp.Client.Available -eq 0) { $closed = $true }
    $r = Api "/api/tizen/remote/$ticket/poll" @{ up = [Convert]::ToBase64String($ms.ToArray()); closed = $closed; log_from = $logFrom }
    foreach ($line in $r.log) { Write-Host ('   ' + $line) }
    $logFrom += @($r.log).Count
    if ($r.down -and -not $closed) { $b = [Convert]::FromBase64String($r.down); $s.Write($b, 0, $b.Length); $s.Flush() }
    if ($r.finished) { $tcp.Close(); return $r.status }
  }
}
function SamsungLogin {
  $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 4794)
  try { $listener.Start() } catch { Write-Host 'Port 4794 ist belegt (laeuft der Helfer schon?).' -ForegroundColor Red; throw 'abbruch' }
  Write-Host ''; Write-Host ' Samsung-Anmeldung: Der Browser oeffnet sich, bitte dort mit deinem Samsung-Konto anmelden.' -ForegroundColor Cyan
  Write-Host ' Falls sich nichts oeffnet, diese Adresse aufrufen:'; Write-Host (' ' + $login)
  try { Start-Process $login } catch { }
  $deadline = (Get-Date).AddMinutes(15); $ok = $false
  while (-not $ok -and (Get-Date) -lt $deadline) {
    if (-not $listener.Pending()) { Start-Sleep -Milliseconds 200; continue }
    $client = $listener.AcceptTcpClient(); $stream = $client.GetStream()
    $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::ASCII)
    $first = $reader.ReadLine(); $len = 0
    while (($h = $reader.ReadLine()) -ne '') { if ($h -match '^Content-Length:\s*(\d+)') { $len = [int]$matches[1] } }
    $cb = New-Object char[] $len; $read = 0
    while ($read -lt $len) { $n = $reader.Read($cb, $read, $len - $read); if ($n -le 0) { break }; $read += $n }
    $msg = 'nicht gefunden'
    if ($first -like 'POST /signin/callback*') {
      try { Invoke-RestMethod -Method Post -Uri "$laterna/api/tizen/login/callback?ticket=$ticket" -ContentType 'text/plain' -Body (-join $cb) | Out-Null
            $msg = 'Anmeldung an Laterna uebergeben. Du kannst dieses Fenster schliessen.'; $ok = $true }
      catch { $msg = 'Fehler beim Weiterreichen an Laterna: ' + $_.Exception.Message }
    }
    $html = [Text.Encoding]::UTF8.GetBytes("<html><head><meta charset='utf-8'></head><body style='font-family:sans-serif;background:#1f2326;color:#eee;padding:3em'><h2>$msg</h2></body></html>")
    $head = [Text.Encoding]::ASCII.GetBytes("HTTP/1.1 200 OK`r`nContent-Type: text/html; charset=utf-8`r`nContent-Length: $($html.Length)`r`nConnection: close`r`n`r`n")
    $stream.Write($head, 0, $head.Length); $stream.Write($html, 0, $html.Length); $stream.Flush(); $client.Close()
  }
  $listener.Stop()
  if (-not $ok) { Write-Host 'Keine Samsung-Anmeldung erhalten.' -ForegroundColor Red; throw 'abbruch' }
  Write-Host ' Zertifikat wird bei Samsung beantragt ...'
  while ($true) {
    Start-Sleep -Seconds 2; $st = Api "/api/tizen/remote/$ticket/login" $null
    if ($st.status -eq 'done') { Write-Host (' ' + $st.message) -ForegroundColor Green; return }
    if ($st.status -eq 'error') { Write-Host (' Fehler: ' + $st.message) -ForegroundColor Red; throw 'abbruch' }
  }
}

try {
  Write-Host ''; Write-Host ' Laterna fuer Samsung-Fernseher' -ForegroundColor Cyan; Write-Host ''
  $pc = LocalIp; $ip = $null
  while (-not $ip) {
    Write-Host ' Suche Samsung-Fernseher in diesem Netzwerk ...'
    $tvs = FindTvs; $ready = @($tvs | Where-Object { PortOpen $_ })
    if ($ready.Count -eq 1) { $ip = $ready[0] }
    elseif ($ready.Count -gt 1) {
      for ($i = 0; $i -lt $ready.Count; $i++) { Write-Host ('   ' + ($i + 1) + ') ' + $ready[$i]) }
      $n = Read-Host ' Welcher Fernseher? Nummer'; if ($n -match '^\d+$' -and [int]$n -ge 1 -and [int]$n -le $ready.Count) { $ip = $ready[[int]$n - 1] }
    } else {
      if ($tvs.Count) { Write-Host (' Gefunden, aber ohne Entwicklermodus: ' + ($tvs -join ', ')) }
      Write-Host ''; Write-Host ' Am Fernseher den Entwicklermodus einschalten:' -ForegroundColor Yellow
      Write-Host '   1. Apps oeffnen, auf der Fernbedienung 1 2 3 4 5 druecken'
      Write-Host "   2. Developer mode: On, Host PC IP: $pc"
      Write-Host '   3. Fernseher ganz aus- und wieder einschalten (Ein/Aus-Taste lange druecken)'; Write-Host ''
      $v = Read-Host ' Danach Enter druecken (oder die IP-Adresse des Fernsehers eingeben)'
      if ($v) { if (PortOpen $v) { $ip = $v } else { Write-Host " $v antwortet nicht. Ist der Entwicklermodus mit der Host PC IP $pc aktiv?" -ForegroundColor Red } }
    }
  }
  Write-Host " Fernseher: $ip"; Write-Host ''
  $status = Relay $ip
  if ($status -eq 'need_login') { SamsungLogin; Write-Host ''; Write-Host ' Installiere jetzt ...'; $status = Relay $ip }
  Write-Host ''
  if ($status -eq 'done') { Write-Host " Fertig! Laterna ist auf dem Fernseher. Beim ersten Start zeigt er einen Code: $laterna/link oeffnen und eingeben." -ForegroundColor Green }
  else { Write-Host ' Die Installation hat nicht geklappt. Die Meldungen oben zeigen, woran es lag.' -ForegroundColor Red }
} catch { if ("$_" -ne 'abbruch') { Write-Host ('Fehler: ' + $_) -ForegroundColor Red } }
'''
