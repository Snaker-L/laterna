package app.laterna.android;

import android.app.DownloadManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.net.Uri;
import android.os.Environment;
import android.os.StatFs;
import android.webkit.CookieManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/**
 * "Offline verfügbar": list of offline copies (files/offline.json), the server side preparation (polling
 * /api/offline/status) and the download into the app's own storage with Android's DownloadManager.
 * Entry fields: id, title, subtitle, show, kind, duration, quality, state (preparing|downloading|done|error),
 * progress, error, dm (DownloadManager id), file, size, pos, watched, dirty (position not yet sent to the server).
 */
final class OfflineStore {
    private static OfflineStore instance;
    private final Context ctx;
    private final File listFile, posterDir, webDir;
    private long lastShell = 0;
    private final SharedPreferences prefs;
    private JSONArray items;
    private Thread poller;
    String server;
    String userAgent = "Laterna";

    static synchronized OfflineStore get(Context c) {
        if (instance == null) instance = new OfflineStore(c.getApplicationContext());
        return instance;
    }

    private OfflineStore(Context c) {
        ctx = c;
        listFile = new File(c.getFilesDir(), "offline.json");
        posterDir = new File(c.getFilesDir(), "offline-posters");
        posterDir.mkdirs();
        webDir = new File(c.getFilesDir(), "offline-web");
        new File(webDir, "static").mkdirs();
        new File(webDir, "meta").mkdirs();
        new File(webDir, "lists").mkdirs();
        new File(webDir, "img").mkdirs();
        prefs = c.getSharedPreferences("laterna", Context.MODE_PRIVATE);
        try {
            items = listFile.exists() ? new JSONArray(new String(MainActivity.readAll(new java.io.FileInputStream(listFile)), StandardCharsets.UTF_8)) : new JSONArray();
        } catch (Exception e) {
            items = new JSONArray();
        }
    }

    boolean wifiOnly() { return prefs.getBoolean("offline_wifi_only", true); }
    void setWifiOnly(boolean on) { prefs.edit().putBoolean("offline_wifi_only", on).apply(); }

    /** "Gesehene Downloads automatisch löschen" (like Netflix): a download watched to the end leaves the device. Off by default. */
    boolean autoDelete() { return prefs.getBoolean("offline_auto_delete", false); }
    void setAutoDelete(boolean on) { prefs.edit().putBoolean("offline_auto_delete", on).apply(); }

    /** The profile the app shows right now (set by the page, see MainActivity.claimUnowned); 0 = unknown. */
    volatile int currentUid = 0;

    /**
     * Playback reached the end: with "automatisch löschen" on, the download leaves the device for this profile
     * (the file stays while another profile still has it). A position not yet sent to the server is kept in
     * "offline_pending", so "gesehen" still reaches the server later. Returns the bytes freed (0 = nothing deleted).
     */
    long autoDeleteWatched(int id, int uid) {
        if (!autoDelete()) return 0;
        long freed;
        synchronized (this) {
            JSONObject e = find(id);
            if (e == null || !e.optBoolean("watched")) return 0;
            JSONArray o = e.optJSONArray("owners");
            int owners = o == null ? 0 : o.length();
            if (uid <= 0 && owners > 1) return 0;  // whose download is it? Better keep it
            boolean others = false;
            if (o != null && uid > 0) for (int i = 0; i < o.length(); i++) if (o.optInt(i) != uid) others = true;
            freed = others ? 0 : e.optLong("size", 0);
            if (!others && e.optBoolean("dirty")) {
                try {
                    JSONArray p = new JSONArray(prefs.getString("offline_pending", "[]"));
                    if (trusted(e)) p.put(new JSONObject().put("id", id).put("pos", e.optDouble("pos", 0)).put("duration", e.optDouble("duration", 0)).put("watched", true)
                            .put("db", e.optString("db")));
                    prefs.edit().putString("offline_pending", p.toString()).apply();
                } catch (Exception ignored) { }
            }
            deleteFor(id, uid);
        }
        syncProgress();  // also tells the server (admin overview) and sends "gesehen"
        return freed > 0 ? freed : 1;
    }

    private synchronized void save() {
        try (OutputStream out = new FileOutputStream(listFile)) {
            out.write(items.toString().getBytes(StandardCharsets.UTF_8));
        } catch (Exception ignored) { }
    }

    synchronized JSONObject find(int id) {
        for (int i = 0; i < items.length(); i++) {
            JSONObject o = items.optJSONObject(i);
            if (o != null && o.optInt("id") == id) return o;
        }
        return null;
    }

    synchronized boolean hasReady() {
        for (int i = 0; i < items.length(); i++) if ("done".equals(items.optJSONObject(i).optString("state"))) return true;
        return false;
    }

    File posterFile(int id) { return new File(posterDir, id + ".jpg"); }

    // ------------------------------------------------------------------ server

    private HttpURLConnection open(String path, String method) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(server + path).openConnection();
        c.setConnectTimeout(10000);
        c.setReadTimeout(30000);
        c.setRequestMethod(method);
        String cookie = CookieManager.getInstance().getCookie(server);
        if (cookie != null) c.setRequestProperty("Cookie", cookie);
        c.setRequestProperty("User-Agent", userAgent);
        return c;
    }

    private JSONObject call(String path, String method, JSONObject body) throws Exception {
        HttpURLConnection c = open(path, method);
        if (body != null) {
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            try (OutputStream o = c.getOutputStream()) { o.write(body.toString().getBytes(StandardCharsets.UTF_8)); }
        }
        int code = c.getResponseCode();
        InputStream in = code < 400 ? c.getInputStream() : c.getErrorStream();
        String txt = in == null ? "" : new String(MainActivity.readAll(in), StandardCharsets.UTF_8);
        if (code >= 400) {
            String msg = txt;
            try { msg = new JSONObject(txt).optString("detail", txt); } catch (Exception ignored) { }
            throw new Exception(code == 401 ? "Nicht angemeldet" : msg);
        }
        return new JSONObject(txt);
    }

    // ------------------------------------------------------------------ database id (Neuaufbau der Datenbank)
    // Titel- und Profilnummern gelten nur in der Datenbank, aus der sie stammen. Jeder Download trägt deren Kennung ("db")
    // und feste Merkmale ("fp"); der Server prüft sie bei jeder Meldung (reportInventory) und sagt, welche Nummer jetzt gilt.

    /** Kennung der Datenbank des Servers, zuletzt von ihm gemeldet; leer = älterer Server ohne Kennung (keine Prüfung). */
    String serverDb() { return prefs.getString("server_db", ""); }

    /** Darf mit der Nummer dieses Downloads am Server gearbeitet werden (Status, Detaildaten, Fortschritt)? */
    private boolean trusted(JSONObject e) {
        if (e == null || e.optBoolean("unassigned")) return false;
        String sdb = serverDb();
        return sdb.isEmpty() || sdb.equals(e.optString("db"));
    }

    /** Merkmale eines Downloads von vor 1.0.80 aus dem, was die App schon gespeichert hat (Titel, Serie, SxxEyy, Jahr). */
    private static JSONObject legacyFp(JSONObject e) {
        try {
            JSONObject fp = new JSONObject().put("type", e.optString("kind", "movie")).put("title", e.optString("title"));
            if (e.has("year") && !e.isNull("year")) fp.put("year", e.opt("year"));
            if ("episode".equals(e.optString("kind"))) {
                fp.put("show", e.optString("show"));
                java.util.regex.Matcher m = java.util.regex.Pattern.compile("S(\\d+)E(\\d+)").matcher(e.optString("subtitle"));
                if (m.find()) fp.put("season", Integer.parseInt(m.group(1))).put("episode", Integer.parseInt(m.group(2)));
            }
            return fp;
        } catch (Exception ex) {
            return new JSONObject();
        }
    }

    private static String displayTitle(JSONObject e) {
        String sub = e.optString("subtitle");
        return sub.isEmpty() ? e.optString("title") : sub + " – " + e.optString("title");
    }

    /** Antwort des Servers auf die Meldung: neue Nummern übernehmen, ungültige Besitzer streichen, Unpassendes markieren.
     * Dateien werden dabei nie gelöscht. */
    private void reconcile(JSONObject res) {
        String sdb = res.optString("db", "");
        JSONArray list = res.optJSONArray("items");
        if (sdb.isEmpty() || list == null) return;  // älterer Server: alles wie bisher
        prefs.edit().putString("server_db", sdb).apply();
        boolean changed = false;
        synchronized (this) {
            for (int i = 0; i < list.length(); i++) {
                JSONObject r = list.optJSONObject(i);
                if (r == null) continue;
                JSONObject e = find(r.optInt("id"));
                if (e == null) continue;
                try {
                    int old = e.optInt("id");
                    boolean ok = r.optBoolean("ok");
                    int nid = r.isNull("new_id") ? 0 : r.optInt("new_id", 0);
                    if (ok && nid > 0 && nid != old && find(nid) != null) ok = false;  // die neue Nummer hat schon ein anderer Download
                    boolean hadOwners = e.optJSONArray("owners") != null && e.optJSONArray("owners").length() > 0;
                    if (!ok) {
                        if (!e.optBoolean("unassigned")) changed = true;
                        if (old > 0) {  // eigene negative Nummer: kollidiert nie mit einem Titel, der jetzt diese Nummer hat
                            int neg = -old;
                            File p = posterFile(old), q = posterFile(neg);
                            if (p.exists() && !q.exists()) p.renameTo(q);
                            new File(webDir, "meta/" + old + ".json").delete();
                            if (find(neg) == null) e.put("id", neg);
                        }
                        e.put("unassigned", true);
                        e.put("orphan", true);
                        e.put("owners", new JSONArray());
                        e.put("dirty", false);  // alte Wiedergabestände nie auf einen anderen Titel übertragen
                    } else {
                        if (nid > 0 && nid != old) {  // derselbe Titel hat jetzt eine andere Nummer
                            File p = posterFile(old), q = posterFile(nid);
                            if (p.exists() && !q.exists()) p.renameTo(q);
                            new File(webDir, "meta/" + old + ".json").delete();  // Detaildaten der alten Nummer gehören zu einem anderen Titel
                            e.put("id", nid);
                            e.remove("segments");
                        }
                        JSONArray own = r.optJSONArray("owners");
                        if (own == null) own = new JSONArray();
                        if (!own.toString().equals(String.valueOf(e.optJSONArray("owners")))) changed = true;
                        e.put("owners", own);
                        if (own.length() == 0 && hadOwners) e.put("orphan", true);  // Profile von damals: „ohne Besitzer“
                        e.remove("unassigned");
                        if (nid != old) changed = true;
                    }
                    if (!sdb.equals(e.optString("db"))) { e.put("db", sdb); changed = true; }
                } catch (Exception ignored) { }
            }
            if (changed) save();
        }
    }

    /** Alte Downloads (nach einem Neuaufbau der Datenbank keinem Titel oder Profil mehr zugeordnet): Anzahl und Größe. */
    synchronized String orphanInfo() {
        int n = 0;
        long size = 0;
        for (int i = 0; i < items.length(); i++) {
            JSONObject e = items.optJSONObject(i);
            if (e != null && (e.optBoolean("orphan") || e.optBoolean("unassigned"))) { n++; size += e.optLong("size", 0); }
        }
        return "{\"count\":" + n + ",\"size\":" + size + "}";
    }

    /** „Alte Downloads entfernen“ (nach Rückfrage auf der Seite): löscht nur diese, gibt die frei gewordenen Bytes zurück. */
    long removeOrphans() {
        long freed = 0;
        synchronized (this) {
            java.util.List<Integer> ids = new java.util.ArrayList<>();
            for (int i = 0; i < items.length(); i++) {
                JSONObject e = items.optJSONObject(i);
                if (e != null && (e.optBoolean("orphan") || e.optBoolean("unassigned"))) { ids.add(e.optInt("id")); freed += e.optLong("size", 0); }
            }
            for (int id : ids) delete(id);
        }
        new Thread(this::reportInventory).start();
        return freed;
    }

    /** Profilnummern, die es auf dem Server gibt (gespeicherte Haushaltsliste); null = unbekannt. */
    private java.util.Set<Integer> knownUsers() {
        try {
            File f = new File(webDir, "users.json");
            if (!f.exists()) return null;
            JSONArray a = new JSONArray(read(f));
            java.util.Set<Integer> s = new java.util.HashSet<>();
            for (int i = 0; i < a.length(); i++) s.add(a.getJSONObject(i).optInt("id"));
            return s.isEmpty() ? null : s;
        } catch (Exception e) {
            return null;
        }
    }

    /** "Offline verfügbar" pressed: ask the server to prepare film / episode / season / show. Runs in a thread. */
    void add(final int itemId, final String quality, final Runnable onError) { add(itemId, quality, onError, null); }

    /** fp: bei „Nochmal“ die Merkmale des Downloads - der Server lehnt ab, wenn die Nummer inzwischen ein anderer Titel ist. */
    void add(final int itemId, final String quality, final Runnable onError, final JSONObject fp) {
        new Thread(() -> {
            try {
                JSONObject body = new JSONObject().put("item_id", itemId).put("quality", quality);
                if (fp != null) body.put("fp", fp);
                JSONObject r = call("/api/offline/request", "POST", body);
                JSONArray list = r.getJSONArray("items");
                final int uid = r.optInt("user_id", 0);  // the profile that downloads it (downloads are per profile)
                final String dbId = r.optString("db", "");
                if (!dbId.isEmpty()) prefs.edit().putString("server_db", dbId).apply();
                java.util.List<Object[]> posters = new java.util.ArrayList<>();
                synchronized (this) {
                    for (int i = 0; i < list.length(); i++) {
                        JSONObject x = list.getJSONObject(i);
                        JSONObject e = find(x.getInt("id"));
                        // already on the device (another profile, or an old download "ohne Besitzer" of the same title): this
                        // profile gets it too without downloading again - the server has just checked that it may see it
                        if (e != null && ("done".equals(e.optString("state")) || "downloading".equals(e.optString("state")))) {
                            addOwner(e, uid);
                            e.remove("orphan");
                            if (x.has("fp")) e.put("fp", x.get("fp"));
                            if (!dbId.isEmpty()) e.put("db", dbId);
                            continue;
                        }
                        if (e == null) { e = new JSONObject(); items.put(e); }
                        addOwner(e, uid);
                        e.remove("orphan");
                        if (x.has("fp")) e.put("fp", x.get("fp"));
                        if (!dbId.isEmpty()) e.put("db", dbId);
                        for (String k : new String[]{"id", "title", "subtitle", "show", "kind", "duration", "year", "show_id", "segments"}) if (x.has(k)) e.put(k, x.get(k));
                        e.put("quality", quality.replace("p", ""));
                        e.put("state", "preparing");
                        e.put("progress", x.optDouble("progress", 0));
                        e.put("server_state", x.optString("state"));
                        e.put("added", System.currentTimeMillis());
                        e.remove("error");
                        final String poster = x.optString("poster", "");
                        final int id = x.getInt("id");
                        if (!poster.isEmpty() && poster.startsWith("/") && !posterFile(id).exists()) posters.add(new Object[]{id, poster});
                    }
                    save();
                }
                startPolling();
                reportInventory();  // the admin overview shows the device right away ("· lädt"), not only at the next app start
                java.util.List<Integer> ids = new java.util.ArrayList<>();
                for (int i = 0; i < list.length(); i++) ids.add(list.getJSONObject(i).getInt("id"));
                captureMeta(ids);
                java.util.Set<String> seen = new java.util.HashSet<>();
                for (Object[] p : posters) {  // episodes of one season share the poster: fetch it once, copy it
                    File f = posterFile((Integer) p[0]);
                    String src = (String) p[1];
                    if (seen.add(src)) fetchPoster((Integer) p[0], src);
                    else for (Object[] q : posters) if (q[1].equals(src) && posterFile((Integer) q[0]).exists()) { copy(posterFile((Integer) q[0]), f); break; }
                }
            } catch (Exception e) {
                if (onError != null) onError.run();
            }
        }).start();
    }

    private static void copy(File a, File b) {
        try (InputStream in = new java.io.FileInputStream(a); OutputStream o = new FileOutputStream(b)) { o.write(MainActivity.readAll(in)); } catch (Exception ignored) { }
    }

    private void fetchPoster(int id, String path) {
        try {
            HttpURLConnection c = open(path, "GET");
            if (c.getResponseCode() == 200) {
                try (InputStream in = c.getInputStream(); OutputStream o = new FileOutputStream(posterFile(id))) {
                    o.write(MainActivity.readAll(in));
                }
            }
        } catch (Exception ignored) { }
    }

    synchronized void startPolling() {
        if (poller != null && poller.isAlive()) return;
        poller = new Thread(() -> {
            while (true) {
                try {
                    if (!pollOnce()) return;
                    Thread.sleep(15000);
                } catch (InterruptedException e) {
                    return;
                } catch (Exception e) {
                    try { Thread.sleep(60000); } catch (InterruptedException ie) { return; }
                }
            }
        }, "laterna-offline");
        poller.start();
    }

    /** One status round for everything the server is still preparing. Returns false when nothing is left to wait for. */
    private boolean pollOnce() throws Exception {
        if (server == null || server.isEmpty()) return false;
        StringBuilder ids720 = new StringBuilder(), ids1080 = new StringBuilder();
        synchronized (this) {
            for (int i = 0; i < items.length(); i++) {
                JSONObject e = items.getJSONObject(i);
                JSONObject nx = e.optJSONObject("next");  // Qualität tauschen: die neue Version wird vorbereitet
                boolean swap = nx != null && "preparing".equals(nx.optString("state"));
                if ((!"preparing".equals(e.optString("state")) && !swap) || !trusted(e)) continue;  // nie eine Nummer abfragen, die ein anderer Titel sein kann
                StringBuilder b = "1080".equals(swap ? nx.optString("quality") : e.optString("quality")) ? ids1080 : ids720;
                if (b.length() > 0) b.append(',');
                b.append(e.getInt("id"));
            }
        }
        if (ids720.length() == 0 && ids1080.length() == 0) return false;
        for (String q : new String[]{"720", "1080"}) {
            StringBuilder ids = q.equals("720") ? ids720 : ids1080;
            if (ids.length() == 0) continue;
            JSONArray st = call("/api/offline/status?quality=" + q + "&ids=" + ids, "GET", null).getJSONArray("items");
            for (int i = 0; i < st.length(); i++) {
                JSONObject s = st.getJSONObject(i);
                synchronized (this) {
                    JSONObject e = find(s.getInt("id"));
                    if (e == null) continue;
                    JSONObject nx = e.optJSONObject("next");
                    if (nx != null && "preparing".equals(nx.optString("state")) && q.equals(nx.optString("quality"))) {
                        String state = s.optString("state");
                        nx.put("server_state", state);
                        nx.put("progress", s.optDouble("progress", 0));
                        if ("done".equals(state)) startDownload(e, nx, q);
                        else if ("error".equals(state) || "none".equals(state)) { nx.put("state", "error"); nx.put("error", "Neue Version konnte am Server nicht erstellt werden"); }
                        continue;
                    }
                    if (!"preparing".equals(e.optString("state"))) continue;
                    String state = s.optString("state");
                    e.put("server_state", state);
                    e.put("progress", s.optDouble("progress", 0));
                    if ("done".equals(state)) startDownload(e);
                    else if ("error".equals(state)) { e.put("state", "error"); e.put("error", "Vorbereitung fehlgeschlagen: " + s.optString("error", "")); }
                    else if ("none".equals(state)) { e.put("state", "error"); e.put("error", "Auf dem Server nicht mehr vorhanden – bitte erneut versuchen"); }
                }
            }
            synchronized (this) { save(); }
        }
        return true;
    }

    private void startDownload(JSONObject e) throws Exception { startDownload(e, e, e.optString("quality", "720")); }

    /** target: der Download selbst oder beim Qualitätstausch seine neue Version (e.next) - die bisherige Datei bleibt bis dahin. */
    private void startDownload(JSONObject e, JSONObject target, String q) throws Exception {
        int id = e.getInt("id");
        String name = "laterna-" + id + "-" + q + ".mp4";
        File dir = ctx.getExternalFilesDir(Environment.DIRECTORY_MOVIES);
        if (dir != null) new File(dir, name).delete();
        DownloadManager.Request r = new DownloadManager.Request(Uri.parse(server + "/api/offline/file/" + id + "?quality=" + q));
        String cookie = CookieManager.getInstance().getCookie(server);
        if (cookie != null) r.addRequestHeader("Cookie", cookie);
        r.addRequestHeader("User-Agent", userAgent);
        r.setTitle(e.optString("subtitle").isEmpty() ? e.optString("title") : e.optString("subtitle") + " – " + e.optString("title"));
        r.setDescription("Laterna – offline verfügbar");
        r.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE);
        r.setDestinationInExternalFilesDir(ctx, Environment.DIRECTORY_MOVIES, name);
        r.setAllowedOverMetered(!wifiOnly());
        r.setAllowedOverRoaming(false);
        long dm = ((DownloadManager) ctx.getSystemService(Context.DOWNLOAD_SERVICE)).enqueue(r);
        target.put("dm", dm);
        target.put("file", dir != null ? new File(dir, name).getAbsolutePath() : "");
        target.put("state", "downloading");
        target.put("progress", 0);
    }

    // ------------------------------------------------------------------ list for the downloads page

    /** Current list with live download progress (asks DownloadManager). */
    synchronized String listJson() {
        if (updateDownloads()) new Thread(this::reportInventory).start();  // finished/failed: admin overview up to date
        try {
            JSONObject out = new JSONObject();
            out.put("items", items);
            out.put("wifi_only", wifiOnly());
            out.put("auto_delete", autoDelete());
            File dir = ctx.getExternalFilesDir(Environment.DIRECTORY_MOVIES);
            if (dir != null) out.put("free", new StatFs(dir.getAbsolutePath()).getAvailableBytes());
            return out.toString();
        } catch (Exception e) {
            return "{\"items\":[]}";
        }
    }

    /** Asks DownloadManager about every running download, saves a finished/failed one. Returns true when something changed. */
    synchronized boolean updateDownloads() {
        DownloadManager dmgr = (DownloadManager) ctx.getSystemService(Context.DOWNLOAD_SERVICE);
        boolean changed = false;
        for (int i = 0; i < items.length(); i++) {
            JSONObject e = items.optJSONObject(i);
            if (e != null && e.optJSONObject("next") != null && "downloading".equals(e.optJSONObject("next").optString("state")))
                changed |= updateSwap(dmgr, e, e.optJSONObject("next"));
            if (e == null || !"downloading".equals(e.optString("state"))) continue;
            try (Cursor c = dmgr.query(new DownloadManager.Query().setFilterById(e.optLong("dm")))) {
                if (c == null || !c.moveToFirst()) { e.put("state", "error"); e.put("error", "Download abgebrochen"); changed = true; continue; }
                int status = c.getInt(c.getColumnIndex(DownloadManager.COLUMN_STATUS));
                long got = c.getLong(c.getColumnIndex(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR));
                long total = c.getLong(c.getColumnIndex(DownloadManager.COLUMN_TOTAL_SIZE_BYTES));
                e.put("got", got);
                if (total > 0) { e.put("size", total); e.put("progress", got * 100.0 / total); }
                if (status == DownloadManager.STATUS_SUCCESSFUL) {
                    e.put("state", "done"); e.put("progress", 100);
                    File f = new File(e.optString("file"));
                    if (f.exists()) e.put("size", f.length());
                    changed = true;
                } else if (status == DownloadManager.STATUS_FAILED) {
                    int why = c.getInt(c.getColumnIndex(DownloadManager.COLUMN_REASON));
                    String txt = failReason(why);
                    e.put("state", "error"); e.put("error", "Download fehlgeschlagen (Fehler " + why + (txt != null ? " – " + txt : "") + ")");
                    changed = true;
                } else if (status == DownloadManager.STATUS_PAUSED) {
                    e.put("paused", c.getInt(c.getColumnIndex(DownloadManager.COLUMN_REASON)) == DownloadManager.PAUSED_QUEUED_FOR_WIFI ? "wlan" : "netz");
                } else e.remove("paused");
            } catch (Exception ignored) { }
        }
        if (changed) save();
        return changed;
    }

    /** Neue Version beim Qualitätstausch: fertig geladen -> ersetzt die bisherige Datei (die erst jetzt gelöscht wird). */
    private boolean updateSwap(DownloadManager dmgr, JSONObject e, JSONObject nx) {
        try (Cursor c = dmgr.query(new DownloadManager.Query().setFilterById(nx.optLong("dm")))) {
            if (c == null || !c.moveToFirst()) { nx.put("state", "error"); nx.put("error", "Download abgebrochen"); return true; }
            int status = c.getInt(c.getColumnIndex(DownloadManager.COLUMN_STATUS));
            long got = c.getLong(c.getColumnIndex(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR));
            long total = c.getLong(c.getColumnIndex(DownloadManager.COLUMN_TOTAL_SIZE_BYTES));
            if (total > 0) { nx.put("size", total); nx.put("progress", got * 100.0 / total); }
            if (status == DownloadManager.STATUS_SUCCESSFUL) {
                String old = e.optString("file", ""), neu = nx.optString("file", "");
                File f = new File(neu);
                if (!f.exists() || f.length() == 0) { nx.put("state", "error"); nx.put("error", "Neue Version unvollständig"); return true; }
                if (!old.isEmpty() && !old.equals(neu)) new File(old).delete();
                e.put("file", neu);
                e.put("size", f.length());
                e.put("dm", nx.optLong("dm"));
                e.put("quality", nx.optString("quality"));
                e.remove("next");
                return true;
            } else if (status == DownloadManager.STATUS_FAILED) {
                int why = c.getInt(c.getColumnIndex(DownloadManager.COLUMN_REASON));
                String txt = failReason(why);
                nx.put("state", "error"); nx.put("error", "Download fehlgeschlagen (Fehler " + why + (txt != null ? " – " + txt : "") + ")");
                return true;
            } else if (status == DownloadManager.STATUS_PAUSED) {
                nx.put("paused", c.getInt(c.getColumnIndex(DownloadManager.COLUMN_REASON)) == DownloadManager.PAUSED_QUEUED_FOR_WIFI ? "wlan" : "netz");
            } else nx.remove("paused");
        } catch (Exception ignored) { }
        return false;
    }

    /**
     * Qualität fertiger Downloads tauschen (z. B. 1080p -> 720p, um Platz zu sparen): die neue Version wird angefordert
     * und geladen, die bisherige bleibt abspielbar und wird erst gelöscht, wenn die neue vollständig da ist.
     * Gibt die Zahl der Downloads zurück, die getauscht werden. Läuft der Server nicht, passiert nichts.
     */
    int switchQuality(java.util.List<Integer> ids, String quality) {
        final String q = quality.replace("p", "");
        final java.util.List<Object[]> todo = new java.util.ArrayList<>();
        synchronized (this) {
            for (int id : ids) {
                JSONObject e = find(id);
                if (e == null || id <= 0 || !"done".equals(e.optString("state")) || !trusted(e) || e.optBoolean("orphan")) continue;
                if (q.equals(e.optString("quality", "720"))) { cancelSwap(e); continue; }  // zurück zur vorhandenen Qualität
                JSONObject nx = e.optJSONObject("next");
                if (nx != null && q.equals(nx.optString("quality")) && !"error".equals(nx.optString("state"))) continue;  // läuft schon
                cancelSwap(e);
                try { e.put("next", new JSONObject().put("quality", q).put("state", "preparing").put("progress", 0)); } catch (Exception ignored) { }
                todo.add(new Object[]{id, e.optJSONObject("fp") != null ? e.optJSONObject("fp") : legacyFp(e)});
            }
            save();
        }
        if (todo.isEmpty()) return 0;
        new Thread(() -> {
            for (Object[] t : todo) {
                int id = (Integer) t[0];
                String err = null;
                try {
                    JSONObject body = new JSONObject().put("item_id", id).put("quality", q);
                    if (t[1] != null) body.put("fp", t[1]);
                    JSONObject r = call("/api/offline/request", "POST", body);
                    JSONArray list = r.getJSONArray("items");
                    JSONObject x = list.length() > 0 ? list.getJSONObject(0) : null;
                    synchronized (this) {
                        JSONObject e = find(id), nx = e != null ? e.optJSONObject("next") : null;
                        if (nx != null && x != null) { nx.put("server_state", x.optString("state")); nx.put("progress", x.optDouble("progress", 0)); }
                        else if (nx != null) err = "Neue Version nicht verfügbar";
                    }
                } catch (Exception ex) {
                    err = "Konnte nicht angefordert werden (Server nicht erreichbar oder Titel nicht mehr vorhanden)";
                }
                if (err != null) synchronized (this) {
                    JSONObject e = find(id), nx = e != null ? e.optJSONObject("next") : null;
                    try { if (nx != null) { nx.put("state", "error"); nx.put("error", err); } } catch (Exception ignored) { }
                }
            }
            synchronized (this) { save(); }
            startPolling();
        }).start();
        return todo.size();
    }

    /** Laufenden Qualitätstausch abbrechen: die neue, halbe Datei weg, die bisherige bleibt. */
    synchronized void cancelSwap(JSONObject e) {
        JSONObject nx = e.optJSONObject("next");
        if (nx == null) return;
        if (nx.has("dm")) try { ((DownloadManager) ctx.getSystemService(Context.DOWNLOAD_SERVICE)).remove(nx.optLong("dm")); } catch (Exception ignored) { }
        String f = nx.optString("file", "");
        if (!f.isEmpty() && !f.equals(e.optString("file"))) new File(f).delete();
        e.remove("next");
    }

    synchronized void cancelSwap(int id) {
        JSONObject e = find(id);
        if (e != null) { cancelSwap(e); save(); }
    }

    /** Lesbarer Grund zu den Fehlernummern des Android-Download-Managers (null = keiner bekannt). */
    static String failReason(int code) {
        switch (code) {
            case DownloadManager.ERROR_INSUFFICIENT_SPACE: return "Zu wenig Speicherplatz";            // 1006
            case DownloadManager.ERROR_DEVICE_NOT_FOUND: return "Speicher nicht verfügbar";            // 1007
            case DownloadManager.ERROR_FILE_ERROR: return "Datei konnte nicht gespeichert werden";     // 1001
            case DownloadManager.ERROR_FILE_ALREADY_EXISTS: return "Datei ist schon vorhanden";        // 1009
            case DownloadManager.ERROR_HTTP_DATA_ERROR: return "Verbindung unterbrochen";              // 1004
            case DownloadManager.ERROR_CANNOT_RESUME: return "Download konnte nicht fortgesetzt werden"; // 1008
            case DownloadManager.ERROR_TOO_MANY_REDIRECTS: return "Server nicht erreichbar";           // 1005
            case 401: case 403: return "Keine Berechtigung – bitte neu anmelden";
            case 404: return "Auf dem Server nicht mehr vorhanden";
            default: return code >= 500 && code < 600 ? "Fehler am Server" : null;
        }
    }

    /** Server address for work without the app window (download finished in the background, process restarted). */
    void ensureServer() {
        if (server == null || server.isEmpty()) server = prefs.getString("server", Version.DEFAULT_SERVER);
    }

    private static void addOwner(JSONObject e, int uid) {
        if (uid <= 0) return;
        try {
            JSONArray o = e.optJSONArray("owners");
            if (o == null) { o = new JSONArray(); e.put("owners", o); }
            for (int i = 0; i < o.length(); i++) if (o.optInt(i) == uid) return;
            o.put(uid);
        } catch (Exception ignored) { }
    }

    /** Downloads from before per-profile downloads (no owner) belong to the profile that opens the app first. */
    synchronized void claimUnowned(int uid) {
        if (uid <= 0) return;
        boolean changed = false;
        for (int i = 0; i < items.length(); i++) {
            JSONObject e = items.optJSONObject(i);
            if (e == null) continue;
            JSONArray o = e.optJSONArray("owners");
            // nicht für alte Downloads „ohne Besitzer“ (frühere Datenbank): sonst bekäme sie jedes Profil, auch ein Kinderprofil.
            // Wer sie haben will, speichert den Titel wieder offline - dann prüft der Server die Freigabe.
            if (e.optBoolean("orphan") || e.optBoolean("unassigned")) continue;
            if (o == null || o.length() == 0) { addOwner(e, uid); changed = true; }
        }
        if (changed) { save(); new Thread(this::reportInventory).start(); }
    }

    /** A profile deletes "its" download: the file stays while another profile still has it. */
    synchronized void deleteFor(int id, int uid) {
        JSONObject e = find(id);
        if (e == null) return;
        JSONArray o = e.optJSONArray("owners");
        if (o != null && uid > 0 && !e.optBoolean("orphan") && !e.optBoolean("unassigned")) {
            // Besitzer, die es auf dem Server nicht (mehr) gibt (z. B. nach einem Neuaufbau der Datenbank), halten die Datei nicht fest
            java.util.Set<Integer> known = knownUsers();
            JSONArray keep = new JSONArray();
            for (int i = 0; i < o.length(); i++) if (o.optInt(i) != uid && (known == null || known.contains(o.optInt(i)))) keep.put(o.optInt(i));
            if (keep.length() > 0) {
                try { e.put("owners", keep); } catch (Exception ignored) { }
                save();
                return;
            }
        }
        delete(id);
    }

    synchronized void delete(int id) {
        JSONObject e = find(id);
        if (e == null) return;
        cancelSwap(e);
        if (e.has("dm")) {
            try { ((DownloadManager) ctx.getSystemService(Context.DOWNLOAD_SERVICE)).remove(e.optLong("dm")); } catch (Exception ignored) { }
        }
        String f = e.optString("file", "");
        if (!f.isEmpty()) new File(f).delete();
        posterFile(id).delete();
        new File(webDir, "meta/" + id + ".json").delete();
        JSONArray keep = new JSONArray();
        for (int i = 0; i < items.length(); i++) if (items.optJSONObject(i).optInt("id") != id) keep.put(items.optJSONObject(i));
        items = keep;
        save();
    }

    void retry(int id) {
        String q;
        final JSONObject fp;
        synchronized (this) {
            JSONObject e = find(id);
            if (e == null || e.optBoolean("unassigned") || id <= 0) return;  // keinem Titel mehr zugeordnet: nur noch löschen
            q = e.optString("quality", "720");
            fp = e.optJSONObject("fp") != null ? e.optJSONObject("fp") : legacyFp(e);
            if (e.has("dm")) {
                try { ((DownloadManager) ctx.getSystemService(Context.DOWNLOAD_SERVICE)).remove(e.optLong("dm")); } catch (Exception ignored) { }
                e.remove("dm");
            }
            try { e.put("state", "preparing"); e.remove("error"); } catch (Exception ignored) { }
            save();
        }
        // mit den Merkmalen: gehört die Nummer inzwischen einem anderen Titel, lehnt der Server ab, statt ihn zu laden
        add(id, q, () -> {
            synchronized (this) {
                JSONObject e = find(id);
                try { if (e != null && "preparing".equals(e.optString("state"))) { e.put("state", "error"); e.put("error", "Konnte nicht neu angefordert werden (Server nicht erreichbar oder Titel nicht mehr vorhanden)"); save(); } } catch (Exception ignored) { }
            }
        }, fp);
    }

    // ------------------------------------------------------------------ playback position

    synchronized void savePosition(int id, long posMs, long durMs) {
        JSONObject e = find(id);
        if (e == null) return;
        try {
            e.put("pos", posMs / 1000.0);
            if (durMs > 0 && posMs >= durMs * 0.92) e.put("watched", true);
            e.put("dirty", true);
        } catch (Exception ignored) { }
        save();
    }

    // ------------------------------------------------------------------ offline copy of the normal interface

    File webDir() { return webDir; }
    boolean hasShell() { return new File(webDir, "shell.html").exists(); }

    private static String sha(String s) {
        try {
            byte[] d = java.security.MessageDigest.getInstance("SHA-1").digest(s.getBytes(StandardCharsets.UTF_8));
            StringBuilder b = new StringBuilder();
            for (byte x : d) b.append(String.format("%02x", x));
            return b.toString();
        } catch (Exception e) { return String.valueOf(s.hashCode()); }
    }

    /** Local file for an image path like /api/items/12/image/poster?v=3 (query ignored). */
    File imageFile(String path) { return new File(webDir, "img/" + sha(path.split("\\?")[0])); }

    private boolean fetchTo(String path, File f) {
        try {
            HttpURLConnection c = open(path, "GET");
            if (c.getResponseCode() != 200) return false;
            File tmp = new File(f.getPath() + ".part");
            try (InputStream in = c.getInputStream(); OutputStream o = new FileOutputStream(tmp)) { o.write(MainActivity.readAll(in)); }
            return tmp.renameTo(f);
        } catch (Exception e) { return false; }
    }

    private String getText(String path) throws Exception {
        HttpURLConnection c = open(path, "GET");
        if (c.getResponseCode() != 200) throw new Exception("HTTP " + c.getResponseCode());
        return new String(MainActivity.readAll(c.getInputStream()), StandardCharsets.UTF_8);
    }

    /** Keep a copy of the interface (page frame, styles, scripts, libraries) for offline use. Online, at most every 30 min. */
    void refreshShell(boolean force) {
        if (server == null || server.isEmpty() || (!force && System.currentTimeMillis() - lastShell < 30 * 60 * 1000L)) return;
        lastShell = System.currentTimeMillis();
        new Thread(() -> {
            try {
                String html = getText("/?tab=home");
                // not logged in (login/setup pages carry the body class authbody): keep the old copy. Only the <body> tag
                // counts - the start-screen script of every page mentions "authbody" too (that blocked every copy up to 1.0.45)
                if (!html.contains("window.LATERNA") || java.util.regex.Pattern.compile("<body[^>]*authbody").matcher(html).find()) { lastShell = 0; return; }
                java.util.Set<String> assets = new java.util.LinkedHashSet<>();
                java.util.regex.Matcher m = java.util.regex.Pattern.compile("/static/[A-Za-z0-9._/-]+").matcher(html);
                while (m.find()) assets.add(m.group());
                assets.add("/static/intro.mp3");
                for (String a : new java.util.ArrayList<>(assets)) {
                    File f = new File(webDir, a.substring(1));
                    f.getParentFile().mkdirs();
                    if (fetchTo(a, f) && a.endsWith(".css")) {  // images/fonts referenced by the stylesheet
                        String css = new String(MainActivity.readAll(new java.io.FileInputStream(f)), StandardCharsets.UTF_8);
                        java.util.regex.Matcher cm = java.util.regex.Pattern.compile("/static/[A-Za-z0-9._/-]+").matcher(css);
                        while (cm.find()) { File cf = new File(webDir, cm.group().substring(1)); cf.getParentFile().mkdirs(); fetchTo(cm.group(), cf); }
                    }
                }
                try (OutputStream o = new FileOutputStream(new File(webDir, "libraries.json"))) { o.write(getText("/api/libraries").getBytes(StandardCharsets.UTF_8)); }
                // profile pictures (own one in the page data, the others from the household list) - always fetched fresh
                java.util.Set<String> avatars = new java.util.LinkedHashSet<>();
                java.util.regex.Pattern ap = java.util.regex.Pattern.compile("/api/users/\\d+/avatar");
                java.util.regex.Matcher am = ap.matcher(html);
                while (am.find()) avatars.add(am.group());
                try {
                    String users = getText("/api/home/users");
                    try (OutputStream o = new FileOutputStream(new File(webDir, "users.json"))) { o.write(users.getBytes(StandardCharsets.UTF_8)); }
                    am = ap.matcher(users);
                    while (am.find()) avatars.add(am.group());
                } catch (Exception ignored) { }
                for (String a : avatars) { File f = imageFile(a); f.getParentFile().mkdirs(); fetchTo(a, f); }
                try (OutputStream o = new FileOutputStream(new File(webDir, "shell.html"))) { o.write(html.getBytes(StandardCharsets.UTF_8)); }
            } catch (Exception e) {
                lastShell = 0;  // failed: try again on the next page instead of waiting 30 min
            }
        }).start();
    }

    private void saveJson(File f, String txt) {
        try (OutputStream o = new FileOutputStream(f)) { o.write(txt.getBytes(StandardCharsets.UTF_8)); } catch (Exception ignored) { }
    }

    private void grabImages(JSONObject o) {
        for (String k : new String[]{"poster_url", "backdrop_url", "thumb_url"}) {
            String u = o.optString(k, "");
            if (u.startsWith("/api/") && !imageFile(u).exists()) fetchTo(u, imageFile(u));
        }
    }

    /** Detail data and pictures of downloaded titles (and their season/show) so the interface can show them offline. */
    void captureMeta(java.util.List<Integer> ids) {
        java.util.Set<Integer> done = new java.util.HashSet<>();
        for (int id : ids) {
            try {
                JSONObject it = new JSONObject(getText("/api/items/" + id));
                saveJson(new File(webDir, "meta/" + id + ".json"), it.toString());
                grabImages(it);
                if ("episode".equals(it.optString("type"))) {
                    int season = it.optInt("parent_id"), show = it.optJSONObject("show") != null ? it.optJSONObject("show").optInt("id") : 0;
                    for (int x : new int[]{season, show}) {
                        if (x == 0 || !done.add(x)) continue;
                        JSONObject p = new JSONObject(getText("/api/items/" + x));
                        saveJson(new File(webDir, "meta/" + x + ".json"), p.toString());
                        grabImages(p);
                        JSONArray ch = p.optJSONArray("children");
                        if (ch != null) for (int i = 0; i < ch.length(); i++) grabImages(ch.getJSONObject(i));
                    }
                    if (season != 0 && done.add(-season)) saveJson(new File(webDir, "lists/" + season + ".json"), getText("/api/items?parent_id=" + season + "&sort=episode"));
                }
            } catch (Exception ignored) { }
        }
    }

    /** Everything the offline interface needs, in one JSON string (offline-api.js). */
    synchronized String webData() {
        try {
            JSONObject out = new JSONObject();
            File lib = new File(webDir, "libraries.json");
            JSONArray libs = new JSONArray();
            try { if (lib.exists()) libs = new JSONArray(read(lib)); } catch (Exception ignored) { }  // damaged copy: libraries come from the titles
            out.put("libraries", libs);
            JSONArray users = new JSONArray();  // profiles of the household (offline "Wer schaut gerade?")
            try { File uf = new File(webDir, "users.json"); if (uf.exists()) users = new JSONArray(read(uf)); } catch (Exception ignored) { }
            out.put("users", users);
            JSONObject meta = new JSONObject(), lists = new JSONObject();
            File[] mf = new File(webDir, "meta").listFiles();
            if (mf != null) for (File f : mf) try { meta.put(f.getName().replace(".json", ""), new JSONObject(read(f))); } catch (Exception ignored) { }
            File[] lf = new File(webDir, "lists").listFiles();
            if (lf != null) for (File f : lf) try { lists.put(f.getName().replace(".json", ""), new JSONArray(read(f))); } catch (Exception ignored) { }
            out.put("meta", meta);
            out.put("lists", lists);
            out.put("downloads", items);
            return out.toString();
        } catch (Exception e) {
            return "{}";
        }
    }

    private static String read(File f) throws Exception { return new String(MainActivity.readAll(new java.io.FileInputStream(f)), StandardCharsets.UTF_8); }

    /** Downloads from before the skip marks existed: fetch intro/credits marks once (online only). */
    private void fetchMissingSegments() {
        StringBuilder ids = new StringBuilder();
        synchronized (this) {
            for (int i = 0; i < items.length(); i++) {
                JSONObject e = items.optJSONObject(i);
                if (e == null || e.has("segments") || !trusted(e)) continue;
                if (ids.length() > 0) ids.append(',');
                ids.append(e.optInt("id"));
            }
        }
        if (ids.length() == 0) return;
        try {
            JSONArray st = call("/api/offline/status?meta=1&ids=" + ids, "GET", null).getJSONArray("items");
            synchronized (this) {
                for (int i = 0; i < st.length(); i++) {
                    JSONObject s = st.getJSONObject(i), e = find(s.getInt("id"));
                    if (e != null && s.has("segments")) e.put("segments", s.get("segments"));
                }
                save();
            }
        } catch (Exception ignored) { }
    }

    /** The next downloaded episode of the same show (for "Nächste Folge" and autoplay), or 0. */
    synchronized int nextEpisode(int id) {
        JSONObject cur = find(id);
        if (cur == null || !"episode".equals(cur.optString("kind"))) return 0;
        String show = cur.optString("show"), key = cur.optString("subtitle");
        int best = 0;
        String bestKey = null;
        for (int i = 0; i < items.length(); i++) {
            JSONObject e = items.optJSONObject(i);
            if (e == null || e.optInt("id") == id || !"done".equals(e.optString("state")) || !show.equals(e.optString("show"))) continue;
            String k = e.optString("subtitle");
            if (k.compareTo(key) > 0 && (bestKey == null || k.compareTo(bestKey) < 0)) { best = e.optInt("id"); bestKey = k; }
        }
        return best;
    }

    /** This device's id for the admin overview "Downloads auf Geräten" (random, kept for the life of the installation). */
    private String deviceId() {
        String id = prefs.getString("device_id", null);
        if (id == null) { id = java.util.UUID.randomUUID().toString(); prefs.edit().putString("device_id", id).apply(); }
        return id;
    }

    /** Tell the server what is on this device (admin overview). Silent when offline. Call from a background thread. */
    void reportInventory() {
        if (server == null || server.isEmpty()) return;
        try {
            JSONArray list = new JSONArray();
            synchronized (this) {
                for (int i = 0; i < items.length(); i++) {
                    JSONObject e = items.optJSONObject(i);
                    if (e == null) continue;
                    JSONObject o = new JSONObject().put("id", e.optInt("id")).put("state", e.optString("state")).put("quality", e.optString("quality"))
                            .put("watched", e.optBoolean("watched"));
                    if (e.has("size")) o.put("size", e.optLong("size"));
                    if (e.has("pos")) o.put("pos", e.optDouble("pos", 0));
                    if (e.has("owners")) o.put("owners", e.optJSONArray("owners"));
                    // Kennung der Datenbank und feste Merkmale: der Server prüft damit, ob die Nummer noch zu diesem Titel gehört
                    if (!e.optString("db").isEmpty()) o.put("db", e.optString("db"));
                    o.put("fp", e.optJSONObject("fp") != null ? e.optJSONObject("fp") : legacyFp(e));
                    o.put("title", displayTitle(e));
                    list.put(o);
                }
            }
            JSONObject res = call("/api/offline/inventory", "POST", new JSONObject().put("device_id", deviceId())
                    .put("device_name", (android.os.Build.MANUFACTURER + " " + android.os.Build.MODEL).trim()).put("app_version", Version.NAME).put("items", list));
            reconcile(res);
        } catch (Exception ignored) { }
    }

    /** Positions watched offline -> server (Weiterschauen on every device). Runs in a thread, silently when offline. */
    void syncProgress() {
        if (server == null || server.isEmpty()) return;
        new Thread(() -> {
            reportInventory();  // zuerst: der Server bestätigt die Nummern (nach einem Neuaufbau der Datenbank neue Nummern)
            fetchMissingSegments();
            java.util.List<Integer> need = new java.util.ArrayList<>();
            synchronized (this) {
                for (int i = 0; i < items.length(); i++) {
                    JSONObject e = items.optJSONObject(i);
                    int id = e.optInt("id");
                    if (id > 0 && trusted(e) && !new File(webDir, "meta/" + id + ".json").exists()) need.add(id);
                }
            }
            if (!need.isEmpty()) captureMeta(need);
            // "gesehen" of downloads that were deleted automatically before the server heard of it
            try {
                JSONArray pending;
                synchronized (this) { pending = new JSONArray(prefs.getString("offline_pending", "[]")); }
                String sdb = serverDb();
                for (int i = 0; i < pending.length(); i++) {
                    JSONObject p = pending.getJSONObject(i);
                    // aus einer anderen Datenbank (oder ohne Kennung, wenn der Server eine hat): verwerfen statt auf einen
                    // womöglich anderen Titel zu schreiben
                    if (sdb.isEmpty() || sdb.equals(p.optString("db")))
                        call("/api/items/" + p.getInt("id") + "/progress", "POST",
                                new JSONObject().put("position", p.optDouble("pos", 0)).put("duration", p.optDouble("duration", 0)).put("watched", true));
                    synchronized (this) {
                        JSONArray now = new JSONArray(prefs.getString("offline_pending", "[]")), keep = new JSONArray();
                        for (int j = 0; j < now.length(); j++) if (now.getJSONObject(j).optInt("id") != p.getInt("id")) keep.put(now.get(j));
                        prefs.edit().putString("offline_pending", keep.toString()).apply();
                    }
                }
            } catch (Exception ex) {
                return;  // offline or not logged in: try again next time
            }
            JSONArray copy;
            synchronized (this) { copy = items; }
            for (int i = 0; i < copy.length(); i++) {
                JSONObject e = copy.optJSONObject(i);
                if (e == null || !e.optBoolean("dirty") || !trusted(e)) continue;
                try {
                    JSONObject b = new JSONObject().put("position", e.optDouble("pos", 0)).put("duration", e.optDouble("duration", 0));
                    if (e.optBoolean("watched")) b.put("watched", true);
                    call("/api/items/" + e.getInt("id") + "/progress", "POST", b);
                    synchronized (this) { e.put("dirty", false); save(); }
                } catch (Exception ex) {
                    return;  // offline or not logged in: try again next time
                }
            }
        }).start();
    }
}
