// Bridge for the app's own pages (setup, offline); server pages only get laternaDesktop below.
const { contextBridge, ipcRenderer } = require("electron");
if (location.protocol === "file:") {
  contextBridge.exposeInMainWorld("laterna", {
    discover: () => ipcRenderer.invoke("laterna:discover"),
    probe: url => ipcRenderer.invoke("laterna:probe", url),
    connect: url => ipcRenderer.invoke("laterna:connect", url),
    retry: () => ipcRenderer.invoke("laterna:retry"),
    info: () => ipcRenderer.invoke("laterna:info"),
  });
}

// Server pages may only start the update check (main checks that the request comes from the configured server)
contextBridge.exposeInMainWorld("laternaDesktop", {
  updateNow: () => ipcRenderer.invoke("laterna:update-now"),
  localIp: (() => { try { return ipcRenderer.sendSync("laterna:local-ip"); } catch (e) { return null; } })(),
});
