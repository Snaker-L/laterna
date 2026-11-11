/* Laterna test app for Samsung TVs. ES5 only: Tizen 2.3/2.4 browsers (2015-2016 TVs) have no fetch, no arrow functions. */
(function () {
  var SERVER = "@@SERVER@@";
  function $(id) { return document.getElementById(id); }
  function set(id, text, cls) { var e = $(id); e.textContent = text; e.className = cls || ""; }

  // 1) reach the Laterna server
  function check() {
    var x = new XMLHttpRequest(), t0 = Date.now();
    x.open("GET", SERVER + "/api/health", true);
    x.timeout = 8000;
    x.onload = function () {
      if (x.status === 200) set("conn", "OK, Antwort in " + (Date.now() - t0) + " ms", "ok");
      else set("conn", "Server antwortet mit " + x.status, "bad");
    };
    x.onerror = x.ontimeout = function () { set("conn", "nicht erreichbar – Netzwerk oder Fernzugriff prüfen", "bad"); };
    x.send();
  }

  // 2) a little about the TV
  try {
    var parts = [];
    if (window.webapis && webapis.productinfo) {
      try { parts.push(webapis.productinfo.getRealModel()); } catch (e) {}
      try { parts.push("Firmware " + webapis.productinfo.getFirmware()); } catch (e) {}
    }
    if (window.tizen && tizen.systeminfo) {
      try { parts.push("Tizen " + tizen.systeminfo.getCapability("http://tizen.org/feature/platform.version")); } catch (e) {}
    }
    set("dev", parts.join(" · ") || navigator.userAgent.slice(0, 90), "");
  } catch (e) { set("dev", navigator.userAgent.slice(0, 90), "muted"); }

  // 3) remote control keys
  var extra = ["MediaPlayPause", "MediaPlay", "MediaPause", "MediaStop", "MediaFastForward", "MediaRewind", "ColorF0Red", "ColorF1Green", "ColorF2Yellow", "ColorF3Blue", "ChannelUp", "ChannelDown"];
  if (window.tizen && tizen.tvinputdevice) {
    for (var i = 0; i < extra.length; i++) { try { tizen.tvinputdevice.registerKey(extra[i]); } catch (e) {} }
  }
  var names = {37: "Links", 38: "Hoch", 39: "Rechts", 40: "Runter", 13: "OK", 10009: "Zurück", 415: "Play", 19: "Pause", 10252: "Play/Pause", 413: "Stop",
               417: "Vorspulen", 412: "Zurückspulen", 403: "Rot", 404: "Grün", 405: "Gelb", 406: "Blau", 427: "Kanal +", 428: "Kanal −"};
  var shown = [];
  document.addEventListener("keydown", function (ev) {
    if (ev.keyCode === 10009) {  // Return: leave the app
      try { tizen.application.getCurrentApplication().exit(); } catch (e) { window.history.back(); }
      return;
    }
    shown.push(names[ev.keyCode] || ("Taste " + ev.keyCode));
    if (shown.length > 12) shown.shift();
    var html = "";
    for (var j = 0; j < shown.length; j++) html += '<span class="key">' + shown[j] + "</span>";
    $("keys").innerHTML = html;
  });

  check();
  setInterval(check, 15000);
})();
