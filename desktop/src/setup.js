(async () => {
  const $ = id => document.getElementById(id);
  const q = new URLSearchParams(location.search);
  const info = await window.laterna.info();
  $("foot").textContent = "Laterna Desktop " + info.version;
  if (q.get("change")) { $("intro").textContent = "Mit einem anderen Laterna-Server verbinden."; $("url").value = q.get("current") || ""; }
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  async function connect(url) {
    $("go").disabled = true; $("msg").className = "msg"; $("msg").innerHTML = '<span class="spin"></span>Verbinde …';
    const r = await window.laterna.connect(url);
    if (!r.ok) { $("go").disabled = false; $("msg").className = "msg bad"; $("msg").textContent = "Keine Verbindung: " + (r.error || "unbekannter Fehler"); }
  }
  $("f").onsubmit = e => { e.preventDefault(); connect($("url").value); };
  async function scan() {
    $("rescan").disabled = true;
    $("list").innerHTML = '<div class="muted"><span class="spin"></span>Suche Laterna-Server im Netzwerk …</div>';
    const list = await window.laterna.discover();
    $("rescan").disabled = false;
    if (!list.length) {
      $("list").innerHTML = '<div class="muted">Kein Server gefunden. Gib die Adresse ein, die du auch im Browser für Laterna verwendest (z. B. 192.168.1.10:8096). Außerhalb des Heimnetzes funktioniert nur die externe Adresse.</div>';
      return;
    }
    $("list").innerHTML = list.map((s, i) => `<button class="srv" data-i="${i}"><img src="logo.svg" width="34" height="34" alt=""><div><b>${esc(s.name || "Laterna")}</b><span>${esc(s.server)}${s.version ? " · Version " + esc(s.version) : ""}</span></div></button>`).join("");
    document.querySelectorAll(".srv").forEach(b => b.onclick = () => connect(list[+b.dataset.i].server));
    if (!q.get("change")) document.querySelector(".srv").focus();
  }
  $("rescan").onclick = scan;
  scan();
})();
