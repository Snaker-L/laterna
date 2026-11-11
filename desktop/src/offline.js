(() => {
  const $ = id => document.getElementById(id);
  const q = new URLSearchParams(location.search);
  $("txt").textContent = `${q.get("server") || "Der Server"} antwortet nicht (${q.get("error") || "Fehler"}). Läuft der Server, und bist du im richtigen Netzwerk?`;
  $("retry").onclick = () => window.laterna.retry();
  $("change").onclick = () => { location.href = "setup.html?change=1&current=" + encodeURIComponent(q.get("server") || ""); };
  let n = 30;
  const t = setInterval(() => { n--; $("auto").textContent = `Neuer Versuch in ${n} s`; if (n <= 0) { clearInterval(t); window.laterna.retry(); } }, 1000);
})();
