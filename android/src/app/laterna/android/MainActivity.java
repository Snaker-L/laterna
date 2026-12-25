package app.laterna.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.PendingIntent;
import android.app.UiModeManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Laterna for Android. On TVs (Android TV, Google TV, Fire TV) it shows the 10-foot TV interface bundled in assets/tv,
 * on phones and tablets the normal Laterna web interface of the server.
 */
public class MainActivity extends Activity {
    static final String ASSET_HOST = "appassets.laterna";
    static final long UPDATE_INTERVAL = 6 * 3600 * 1000L;

    WebView web;
    FrameLayout root;
    View fullscreenView;
    WebChromeClient.CustomViewCallback fullscreenCallback;
    ValueCallback<Uri[]> fileCallback;  // <input type="file"> der Seite (Profilbild, Poster, Hochladen) wartet auf die Auswahl
    static final int PICK_FILE = 4711;
    SharedPreferences prefs;
    String server;
    boolean tv;
    boolean offlineMode;  // showing the downloads because the server cannot be reached
    boolean webLocked;   // Bildschirmsperre of the web player: the back button must not leave the player
    OfflineStore store;
    final Handler handler = new Handler(Looper.getMainLooper());
    final Runnable reportLater = () -> new Thread(() -> store.reportInventory()).start();
    final Runnable periodicUpdate = new Runnable() {
        public void run() { checkUpdate(false); handler.postDelayed(this, UPDATE_INTERVAL); }
    };

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("laterna", MODE_PRIVATE);
        server = prefs.getString("server", Version.DEFAULT_SERVER);
        tv = isTv();

        root = new FrameLayout(this);
        root.setBackgroundColor(Color.rgb(0x16, 0x19, 0x1c));
        web = new WebView(this);
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);
        if (tv) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            immersive();
        }

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW); // the server may be plain http in the home network
        s.setUserAgentString(s.getUserAgentString() + " LaternaAndroid/" + Version.NAME + (tv ? " LaternaTV" : ""));
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);
        web.setBackgroundColor(Color.rgb(0x16, 0x19, 0x1c));
        web.setFocusable(true);
        web.setFocusableInTouchMode(true);
        web.addJavascriptInterface(new Bridge(), "LaternaAndroid");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());

        current = new java.lang.ref.WeakReference<>(this);
        store = OfflineStore.get(this);
        store.server = server;
        store.userAgent = s.getUserAgentString();
        if (server == null || server.isEmpty()) askServer(false);
        else { load(); store.startPolling(); store.syncProgress(); }
        watchNetwork();  // also after a first-time server choice (askServer)
        handler.postDelayed(periodicUpdate, 8000);
        lastResumeCheck = System.currentTimeMillis();  // the start check above covers the first onResume
    }

    boolean isTv() {
        UiModeManager ui = (UiModeManager) getSystemService(Context.UI_MODE_SERVICE);
        PackageManager pm = getPackageManager();
        return (ui != null && ui.getCurrentModeType() == Configuration.UI_MODE_TYPE_TELEVISION)
                || pm.hasSystemFeature("android.software.leanback") || pm.hasSystemFeature("amazon.hardware.fire_tv");
    }

    void immersive() {
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    void load() {
        offlineMode = false;
        web.loadUrl(tv ? "https://" + ASSET_HOST + "/index.html" : server + "/");
        web.requestFocus();
    }

    static String origin(String url) {
        try {
            Uri u = Uri.parse(url);
            return u.getScheme() + "://" + u.getAuthority();
        } catch (Exception e) {
            return "";
        }
    }

    // ------------------------------------------------------------------ server selection

    /** Eingabe bereinigen: Leerzeichen weg, Punkt/Schrägstrich am Ende weg. Ohne http/https erst https, dann http. */
    static java.util.List<String> candidates(String raw) {
        java.util.List<String> out = new java.util.ArrayList<>();
        String s = raw == null ? "" : raw.replaceAll("\\s+", "");
        while (s.endsWith(".") || s.endsWith("/")) s = s.substring(0, s.length() - 1);
        if (s.isEmpty()) return out;
        String[] tries = s.matches("(?i)^https?://.*") ? new String[]{s} : new String[]{"https://" + s, "http://" + s};
        for (String t : tries) {
            try {
                Uri u = Uri.parse(t);
                String host = u.getHost();
                if (host == null || host.isEmpty()) continue;
                host = host.replaceAll("\\.+$", "").toLowerCase(java.util.Locale.ROOT);  // "laterna.example.org." aus der Autokorrektur
                String o = u.getScheme().toLowerCase(java.util.Locale.ROOT) + "://" + (host.contains(":") ? "[" + host + "]" : host) + (u.getPort() > 0 ? ":" + u.getPort() : "");
                if (!out.contains(o)) out.add(o);
            } catch (Exception ignored) { }
        }
        return out;
    }

    // Ergebnis der Prüfung, je höher desto weiter kam die Verbindung (für die verständlichste Meldung)
    static final int P_OK = 0, P_NOHOST = 1, P_NOANSWER = 2, P_SSL = 3, P_NOTLATERNA = 4;

    static final class Probe {
        final int code; final String url;
        Probe(int code, String url) { this.code = code; this.url = url; }
    }

    /** Antwortet unter base wirklich ein Laterna-Server? /api/health liefert {"app":"laterna"}; ältere Server: /api/apps.
     * Folgt Weiterleitungen (z. B. http → https) bis zu dreimal. Ohne Anmeldedaten: es wird nichts mitgeschickt. */
    static Probe probe(String base) {
        String start = base;
        for (int hop = 0; hop < 3; hop++) {
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(base + "/api/health").openConnection();
                c.setInstanceFollowRedirects(false);
                c.setConnectTimeout(6000);
                c.setReadTimeout(6000);
                int rc = c.getResponseCode();
                if (rc >= 300 && rc < 400) {
                    String loc = c.getHeaderField("Location");
                    c.disconnect();
                    String next = loc == null ? "" : origin(new URL(new URL(base + "/api/health"), loc).toString());
                    if (next.isEmpty() || next.equals(base)) return new Probe(P_NOTLATERNA, start);
                    base = next;
                    continue;
                }
                if (rc == 200) {
                    JSONObject j = new JSONObject(new String(readAll(c.getInputStream()), "UTF-8"));
                    c.disconnect();
                    return "laterna".equals(j.optString("app")) ? new Probe(P_OK, base) : new Probe(P_NOTLATERNA, start);
                }
                c.disconnect();
                if (rc == 404) {  // Server vor /api/health
                    HttpURLConnection a = (HttpURLConnection) new URL(base + "/api/apps").openConnection();
                    a.setConnectTimeout(6000);
                    a.setReadTimeout(6000);
                    boolean ok = a.getResponseCode() == 200 && new JSONObject(new String(readAll(a.getInputStream()), "UTF-8")).has("android");
                    a.disconnect();
                    return new Probe(ok ? P_OK : P_NOTLATERNA, ok ? base : start);
                }
                return new Probe(P_NOTLATERNA, start);
            } catch (java.net.UnknownHostException e) {
                return new Probe(P_NOHOST, start);
            } catch (javax.net.ssl.SSLException e) {
                return new Probe(P_SSL, start);
            } catch (org.json.JSONException e) {
                return new Probe(P_NOTLATERNA, start);
            } catch (Exception e) {  // Zeitüberschreitung, Verbindung abgelehnt, kein Netz
                return new Probe(P_NOANSWER, start);
            }
        }
        return new Probe(P_NOTLATERNA, start);
    }

    static String probeMessage(int code) {
        switch (code) {
            case P_NOHOST: return "Diese Adresse wurde nicht gefunden. Bitte auf Tippfehler prüfen.";
            case P_SSL: return "Zertifikatsfehler: Die sichere Verbindung (https) wurde abgelehnt. Versuche die Adresse mit http:// oder richte ein gültiges Zertifikat ein.";
            case P_NOTLATERNA: return "Unter dieser Adresse antwortet kein Laterna-Server. Stimmen Adresse und Port (z. B. :8096)?";
            default: return "Keine Antwort von dieser Adresse. Ist der Server eingeschaltet und im selben Netz, und stimmt der Port (z. B. :8096)?";
        }
    }

    /** Serveradresse eingeben und vor dem Speichern prüfen. Scheitert die Prüfung, bleibt das Fenster offen (mit Grund und
     * „Trotzdem speichern“). „Abbrechen“ lässt die bisherige Adresse unverändert. */
    void askServer(final boolean cancelable) {
        android.widget.LinearLayout box = new android.widget.LinearLayout(this);
        box.setOrientation(android.widget.LinearLayout.VERTICAL);
        box.setPadding(dp(20), dp(4), dp(20), 0);
        final EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setSingleLine(true);
        input.setHint("z. B. https://laterna.example.org");
        input.setText(server != null ? server : "");
        box.addView(input);
        final android.widget.TextView status = new android.widget.TextView(this);
        status.setPadding(0, dp(8), 0, 0);
        status.setVisibility(View.GONE);
        box.addView(status);
        AlertDialog.Builder b = new AlertDialog.Builder(this)
                .setTitle("Laterna-Server")
                .setMessage("Die Adresse, die du auch im Browser für Laterna verwendest.")
                .setView(box)
                .setCancelable(cancelable)
                .setPositiveButton("Verbinden", null)        // eigene Klick-Behandlung: das Fenster bleibt bei einem Fehler offen
                .setNeutralButton("Trotzdem speichern", null);
        if (cancelable) b.setNegativeButton("Abbrechen", null);
        final AlertDialog d = b.create();
        final String[] fallback = {null};
        d.setOnShowListener(x -> {
            final android.widget.Button ok = d.getButton(AlertDialog.BUTTON_POSITIVE), force = d.getButton(AlertDialog.BUTTON_NEUTRAL);
            force.setVisibility(View.GONE);
            input.setOnEditorActionListener((v, a, e) -> { ok.performClick(); return true; });
            ok.setOnClickListener(v -> {
                final java.util.List<String> cands = candidates(input.getText().toString());
                status.setVisibility(View.VISIBLE);
                if (cands.isEmpty()) { status.setTextColor(Color.rgb(0xe0, 0x56, 0x4a)); status.setText("Bitte die Adresse eingeben."); return; }
                ok.setEnabled(false);
                input.setEnabled(false);
                force.setVisibility(View.GONE);
                status.setTextColor(Color.rgb(0x9e, 0xa2, 0xa8));
                status.setText("Verbinde …");
                new Thread(() -> {
                    Probe best = null;
                    for (String c : cands) {
                        Probe p = probe(c);
                        if (p.code == P_OK) { best = p; break; }
                        if (best == null || p.code > best.code) best = p;
                    }
                    final Probe r = best;
                    runOnUiThread(() -> {
                        if (!d.isShowing()) return;
                        ok.setEnabled(true);
                        input.setEnabled(true);
                        if (r.code == P_OK) { d.dismiss(); applyServer(r.url); return; }
                        status.setTextColor(Color.rgb(0xe0, 0x56, 0x4a));
                        status.setText(probeMessage(r.code) + "\n" + r.url);
                        fallback[0] = r.url;
                        force.setVisibility(View.VISIBLE);  // falls der Server gerade nur aus ist
                        input.requestFocus();
                    });
                }).start();
            });
            force.setOnClickListener(v -> { if (fallback[0] != null) { d.dismiss(); applyServer(fallback[0]); } });
        });
        d.show();
    }

    /** Neue Adresse übernehmen: Offline-Modus und Wiederverbinden beenden, neu laden, Abgleich starten wie nach backOnline().
     * Die Downloads bleiben (sie liegen auf dem Gerät). Anmeldedaten gehen nicht an die neue Adresse: die Cookies gelten je
     * Adresse, und die TV-Oberfläche vergisst ihren Kopplungs-Schlüssel, wenn sich die Adresse ändert. */
    void applyServer(String url) {
        boolean changed = !url.equals(server);
        if (changed && tv) android.webkit.WebStorage.getInstance().deleteOrigin("https://" + ASSET_HOST);
        if (changed) prefs.edit().remove("offline_profile").apply();  // Profilnummer des alten Servers
        server = url;
        store.server = url;
        prefs.edit().putString("server", url).apply();
        offlineMode = false;
        handler.removeCallbacks(reconnectCheck);
        load();
        store.startPolling();
        store.syncProgress();
        checkUpdate(false);
    }

    /** No connection to the server: the downloads in the normal Laterna look, with the "Du bist offline" notice. */
    void openOffline(boolean announce) {
        if (tv) return;
        boolean was = offlineMode;
        offlineMode = true;
        // the normal interface from the saved copy (only downloaded titles); without a copy the downloads page
        web.loadUrl(store.hasShell() ? server + "/?tab=home" : "https://" + ASSET_HOST + "/downloads.html?offline=1");
        if (announce && !was) Toast.makeText(this, "Keine Verbindung – deine Downloads kannst du weiter schauen", Toast.LENGTH_LONG).show();
        scheduleReconnect();
    }

    final Runnable reconnectCheck = new Runnable() {
        public void run() { if (offlineMode) checkServer(ok -> { if (ok) backOnline(); else scheduleReconnect(); }); }
    };

    void scheduleReconnect() {
        handler.removeCallbacks(reconnectCheck);
        handler.postDelayed(reconnectCheck, 20000);
    }

    interface Result { void done(boolean ok); }

    /** Is the Laterna server reachable? Runs in a thread, answers on the UI thread. */
    void checkServer(final Result r) {
        if (server == null || server.isEmpty()) return;
        new Thread(() -> {
            boolean ok;
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(server + "/api/apps").openConnection();
                c.setConnectTimeout(5000);
                c.setReadTimeout(5000);
                ok = c.getResponseCode() < 500;
                c.disconnect();
            } catch (Exception e) {
                ok = false;
            }
            final boolean res = ok;
            runOnUiThread(() -> r.done(res));
        }).start();
    }

    void backOnline() {
        if (!offlineMode) return;
        offlineMode = false;
        handler.removeCallbacks(reconnectCheck);
        final int pick = prefs.getInt("offline_profile", 0);
        if (pick > 0) {  // a profile was chosen offline: switch the server session to it first
            prefs.edit().remove("offline_profile").apply();
            new Thread(() -> {
                boolean ok = switchProfile(pick);
                runOnUiThread(() -> {
                    if (ok) store.refreshShell(true);
                    load();
                    Toast.makeText(this, "Wieder online – alle Filme und Serien sind wieder da", Toast.LENGTH_LONG).show();
                    store.startPolling();
                    store.syncProgress();
                });
            }).start();
            return;
        }
        load();
        Toast.makeText(this, "Wieder online – alle Filme und Serien sind wieder da", Toast.LENGTH_LONG).show();
        store.startPolling();
        store.syncProgress();
    }

    /** POST /api/home/switch with the app's session; the new session cookie goes into the WebView's cookie store. */
    boolean switchProfile(int userId) {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(server + "/api/home/switch").openConnection();
            c.setConnectTimeout(8000);
            c.setReadTimeout(8000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            String cookie = CookieManager.getInstance().getCookie(server);
            if (cookie != null) c.setRequestProperty("Cookie", cookie);
            try (OutputStream o = c.getOutputStream()) { o.write(("{\"user_id\":" + userId + "}").getBytes("UTF-8")); }
            if (c.getResponseCode() != 200) return false;
            java.util.List<String> set = c.getHeaderFields().get("Set-Cookie");
            if (set == null) set = c.getHeaderFields().get("set-cookie");
            if (set != null) for (String h : set) CookieManager.getInstance().setCookie(server, h);
            CookieManager.getInstance().flush();
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    /** Network gone or back: switch between the normal interface and the offline downloads by itself. */
    void watchNetwork() {
        if (tv) return;
        try {
            android.net.ConnectivityManager cm = (android.net.ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
            cm.registerNetworkCallback(new android.net.NetworkRequest.Builder()
                    .addCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET).build(),
                    new android.net.ConnectivityManager.NetworkCallback() {
                        @Override public void onAvailable(android.net.Network n) {
                            handler.postDelayed(() -> { if (offlineMode) checkServer(ok -> { if (ok) backOnline(); }); }, 1500);
                        }
                        @Override public void onLost(android.net.Network n) {
                            // another network may take over (WLAN -> mobile): only switch when the server is really gone
                            handler.postDelayed(() -> {
                                if (offlineMode || fullscreenView != null) return;
                                checkServer(ok -> { if (!ok && !offlineMode) openOffline(true); });
                            }, 4000);
                        }
                    });
        } catch (Exception ignored) { }
    }

    void showOffline(String error) {
        String html = "<html><head><meta name='viewport' content='width=device-width,initial-scale=1'><style>"
                + "body{background:#16191c;color:#e9e6ff;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;text-align:center}"
                + "button{font-size:1.1em;padding:.7em 1.3em;margin:.4em;border:0;border-radius:10px;background:#6c5ce7;color:#fff}"
                + "button.s{background:#2a2938}button:focus{outline:3px solid #fff}p{color:#a9a6c0;max-width:34em;padding:0 1em}</style></head><body><div>"
                + "<h2>Server nicht erreichbar</h2><p>" + escape(server) + " antwortet nicht (" + escape(error) + ").</p>"
                + (store != null && store.hasReady() ? "<button onclick='LaternaAndroid.openDownloads()'>Downloads ansehen</button>" : "")
                + "<button id='r' class='" + (store != null && store.hasReady() ? "s" : "") + "' onclick='LaternaAndroid.retry()' autofocus>Erneut versuchen</button>"
                + "<button class='s' onclick='LaternaAndroid.changeServer()'>Server ändern</button>"
                + "<script>document.getElementById('r').focus()</script></div></body></html>";
        web.loadDataWithBaseURL("https://" + ASSET_HOST + "/offline", html, "text/html", "utf-8", null);
    }

    static String escape(String s) {
        return s == null ? "" : s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;");
    }

    // ------------------------------------------------------------------ WebView

    class Client extends WebViewClient {
        @Override
        public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) { webLocked = false; }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (!offlineMode && !tv && server != null && origin(url).equals(server) && !url.contains("/login")) store.refreshShell(false);
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
            String url = req.getUrl().toString();
            if (url.startsWith("https://" + ASSET_HOST + "/")) return false;
            if (server != null && origin(url).equals(server)) return false;
            try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (Exception ignored) { }
            return true;
        }

        // The TV interface comes from the APK itself, under a fixed https origin (localStorage works, the server allows CORS)
        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
            Uri u = req.getUrl();
            if (offlineMode && server != null && origin(u.toString()).equals(server)) return offlineResponse(u);
            // "/offline" = the page of showOffline (loadDataWithBaseURL); NOT "/offline-api.js" (that excluded the offline script up to 1.0.51)
            if (!ASSET_HOST.equals(u.getHost()) || u.getPath() == null || u.getPath().equals("/offline")) return null;
            String path = u.getPath().replaceFirst("^/+", "");
            if (path.startsWith("dlposter/")) {  // poster of an offline download (downloads page)
                try {
                    java.io.File f = store.posterFile(Integer.parseInt(path.substring(9).replaceAll("\\D", "")));
                    if (f.exists()) return new WebResourceResponse("image/jpeg", null, new java.io.FileInputStream(f));
                } catch (Exception ignored) { }
                return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", null, new ByteArrayInputStream(new byte[0]));
            }
            if (path.isEmpty()) path = "index.html";
            try (InputStream in = getAssets().open("tv/" + path)) {
                byte[] data = readAll(in);
                String mime = path.endsWith(".html") ? "text/html" : path.endsWith(".js") ? "application/javascript"
                        : path.endsWith(".css") ? "text/css" : path.endsWith(".svg") ? "image/svg+xml" : path.endsWith(".png") ? "image/png" : "application/octet-stream";
                if (path.equals("index.html")) data = new String(data, "UTF-8").replace("@@SERVER@@", server).getBytes("UTF-8");
                return new WebResourceResponse(mime, "utf-8", new ByteArrayInputStream(data));
            } catch (Exception e) {
                return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", null, new ByteArrayInputStream(new byte[0]));
            }
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest req, android.webkit.WebResourceError err) {
            if (req.isForMainFrame() && !tv) openOffline(false);
        }
    }

    static final java.util.Map<String, String> CORS = java.util.Collections.singletonMap("Access-Control-Allow-Origin", "*");

    static String mime(String p) {
        p = p.toLowerCase(java.util.Locale.ROOT);
        return p.endsWith(".css") ? "text/css" : p.endsWith(".js") ? "application/javascript" : p.endsWith(".svg") ? "image/svg+xml"
                : p.endsWith(".png") ? "image/png" : p.endsWith(".mp3") ? "audio/mpeg" : p.endsWith(".woff2") ? "font/woff2" : p.endsWith(".json") ? "application/json" : "application/octet-stream";
    }

    WebResourceResponse fileResponse(java.io.File f, String type) {
        try {
            if (f.exists()) return new WebResourceResponse(type, null, 200, "OK", CORS, new java.io.FileInputStream(f));
        } catch (Exception ignored) { }
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", CORS, new ByteArrayInputStream(new byte[0]));
    }

    /** Offline: the server's addresses are answered from the saved copy - pages, styles, scripts, pictures.
     * The data calls (/api/...) are answered in the page by offline-api.js; what still arrives here gets an empty answer. */
    WebResourceResponse offlineResponse(Uri u) {
        String path = u.getPath() == null ? "/" : u.getPath();
        java.io.File web = store.webDir();
        if (path.startsWith("/static/")) return fileResponse(new java.io.File(web, path.substring(1)), mime(path));
        if (path.matches("/api/items/\\d+/image/.*") || path.matches("/api/users/\\d+/avatar")) return fileResponse(store.imageFile(path), "image/jpeg");
        if (path.startsWith("/api/")) return new WebResourceResponse("application/json", "utf-8", 200, "OK", CORS, new ByteArrayInputStream("{}".getBytes()));
        if (path.equals("/manifest.webmanifest") || path.equals("/favicon.ico")) return fileResponse(new java.io.File(web, "none"), "text/plain");
        try {
            String html = new String(readAll(new java.io.FileInputStream(new java.io.File(web, "shell.html"))), "UTF-8");
            String page = "home", id = "null";
            java.util.regex.Matcher m;
            if ((m = java.util.regex.Pattern.compile("^/(item|library)/(\\d+)").matcher(path)).find()) { page = m.group(1); id = m.group(2); }
            else if (path.startsWith("/search")) page = "search";
            else if (path.startsWith("/watchlist")) page = "watchlist";
            else if (path.startsWith("/downloads")) page = "downloads";
            else if (path.startsWith("/genre")) page = "genre";
            html = html.replaceFirst("page: \"[^\"]*\", pageId: [^;]*?\\};", "page: \"" + page + "\", pageId: " + id + "};")
                    .replaceFirst("class=\"page-[a-z]*", "class=\"page-" + page)
                    .replaceFirst("<head>", "<head><script src=\"https://" + ASSET_HOST + "/offline-api.js\"></script>");
            return new WebResourceResponse("text/html", "utf-8", new ByteArrayInputStream(html.getBytes("UTF-8")));
        } catch (Exception e) {
            return fileResponse(new java.io.File(web, "none"), "text/plain");
        }
    }

    // Fullscreen video of the web player (phones/tablets)
    class Chrome extends WebChromeClient {
        @Override
        public void onShowCustomView(View view, CustomViewCallback cb) {
            if (fullscreenView != null) { cb.onCustomViewHidden(); return; }
            fullscreenView = view;
            fullscreenCallback = cb;
            root.addView(view, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            immersive();
        }

        @Override
        public void onHideCustomView() {
            if (fullscreenView == null) return;
            root.removeView(fullscreenView);
            fullscreenView = null;
            if (fullscreenCallback != null) fullscreenCallback.onCustomViewHidden();
            fullscreenCallback = null;
            if (!tv) getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_VISIBLE);
        }

        /** Datei-Auswahl für die Seite: ohne das passiert in einer App-WebView bei „Datei auswählen“ gar nichts. */
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb, FileChooserParams params) {
            if (fileCallback != null) fileCallback.onReceiveValue(null);  // eine offene Auswahl abschließen
            fileCallback = cb;
            Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
            pick.addCategory(Intent.CATEGORY_OPENABLE);
            String[] types = params.getAcceptTypes();
            String type = types != null && types.length == 1 && types[0] != null && types[0].contains("/") ? types[0] : "*/*";
            pick.setType(type);
            if (type.equals("*/*") && types != null) {
                java.util.List<String> mimes = new java.util.ArrayList<>();
                for (String t : types) if (t != null && t.contains("/")) mimes.add(t);
                if (!mimes.isEmpty()) pick.putExtra(Intent.EXTRA_MIME_TYPES, mimes.toArray(new String[0]));
            }
            if (params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
            try {
                startActivityForResult(Intent.createChooser(pick, "Datei auswählen"), PICK_FILE);
                return true;
            } catch (Exception e) {
                fileCallback = null;
                Toast.makeText(MainActivity.this, "Keine App zur Dateiauswahl gefunden", Toast.LENGTH_LONG).show();
                return false;
            }
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode != PICK_FILE) { super.onActivityResult(requestCode, resultCode, data); return; }
        if (fileCallback == null) return;
        Uri[] res = null;
        if (resultCode == RESULT_OK && data != null) {
            if (data.getClipData() != null) {
                res = new Uri[data.getClipData().getItemCount()];
                for (int i = 0; i < res.length; i++) res[i] = data.getClipData().getItemAt(i).getUri();
            } else if (data.getData() != null) res = new Uri[]{data.getData()};
        }
        fileCallback.onReceiveValue(res);  // null = abgebrochen: die Seite darf danach wieder auswählen
        fileCallback = null;
    }

    /** Called from JavaScript (TV interface and offline page). */
    class Bridge {
        @JavascriptInterface public void exit() { runOnUiThread(MainActivity.this::finish); }
        @JavascriptInterface public String deviceName() { return (Build.MANUFACTURER + " " + Build.MODEL).trim(); }
        @JavascriptInterface public String version() { return Version.NAME; }
        @JavascriptInterface public String getLocalIp() {
            try {
                for (java.util.Enumeration<java.net.NetworkInterface> en = java.net.NetworkInterface.getNetworkInterfaces(); en.hasMoreElements();) {
                    java.net.NetworkInterface ni = en.nextElement();
                    if (ni.isLoopback() || !ni.isUp()) continue;
                    for (java.util.Enumeration<java.net.InetAddress> ea = ni.getInetAddresses(); ea.hasMoreElements();) {
                        java.net.InetAddress a = ea.nextElement();
                        if (!a.isLoopbackAddress() && a instanceof java.net.Inet4Address) return a.getHostAddress();
                    }
                }
            } catch (Exception e) {}
            return null;
        }
        @JavascriptInterface public void retry() { runOnUiThread(MainActivity.this::load); }
        @JavascriptInterface public void changeServer() { runOnUiThread(() -> askServer(true)); }
        /** Gespeicherte Serveradresse (Offline-Seite zeigt sie, damit man einen Tippfehler sieht). */
        @JavascriptInterface public String serverUrl() { return server == null ? "" : server; }
        @JavascriptInterface public void checkUpdate() { runOnUiThread(() -> MainActivity.this.checkUpdate(true, true)); }
        // ---- Offline verfügbar (phones/tablets)
        @JavascriptInterface public void offlineAdd(String id, String quality) {
            store.server = server;
            store.add(Integer.parseInt(id), quality == null ? "720" : quality,
                    () -> runOnUiThread(() -> Toast.makeText(MainActivity.this, "Offline-Download konnte nicht gestartet werden (Server nicht erreichbar?)", Toast.LENGTH_LONG).show()));
        }
        @JavascriptInterface public void openDownloads() {
            runOnUiThread(() -> {
                // the downloads page of the normal interface (with the menu); offline only when a copy of it is saved
                boolean inShell = !tv && server != null && !server.isEmpty() && (!offlineMode || store.hasShell());
                if (inShell && offlineMode) web.loadUrl(server + "/downloads");
                else if (inShell) { offlineMode = false; web.loadUrl(server + "/downloads"); }
                else web.loadUrl("https://" + ASSET_HOST + "/downloads.html" + (offlineMode ? "?offline=1" : ""));
                web.requestFocus();
            });
        }
        @JavascriptInterface public String offlineList() { return store.listJson(); }
        @JavascriptInterface public String offlineData() { return store.webData(); }
        /** Profile chosen offline (0 = the signed-in one): back online, Laterna switches to it. */
        @JavascriptInterface public void setOfflineProfile(int id) { prefs.edit().putInt("offline_profile", id).apply(); }
        @JavascriptInterface public boolean isOffline() { return offlineMode; }
        @JavascriptInterface public void offlinePlay(String id) {
            runOnUiThread(() -> startActivity(new Intent(MainActivity.this, PlayerActivity.class).putExtra("id", Integer.parseInt(id))));
        }
        @JavascriptInterface public void claimUnowned(int uid) { store.currentUid = uid; if (!offlineMode) store.claimUnowned(uid); }
        /** Delete for one profile only (downloads per profile); the file goes when no profile has it any more. */
        @JavascriptInterface public void offlineDeleteFor(String id, int uid) {
            store.deleteFor(Integer.parseInt(id), uid);
            handler.removeCallbacks(reportLater);
            handler.postDelayed(reportLater, 3000);
        }
        @JavascriptInterface public void offlineDelete(String id) {
            store.delete(Integer.parseInt(id));
            handler.removeCallbacks(reportLater);
            handler.postDelayed(reportLater, 3000);  // several deletes in a row: report once
        }
        @JavascriptInterface public void offlineRetry(String id) { store.server = server; store.retry(Integer.parseInt(id)); }
        /** Qualität fertiger Downloads tauschen ("720"/"1080"), ids durch Komma getrennt; gibt zurück, wie viele getauscht werden. */
        @JavascriptInterface public int offlineSwitch(String ids, String quality) {
            store.server = server;
            java.util.List<Integer> l = new java.util.ArrayList<>();
            for (String s : ids.split(",")) { try { l.add(Integer.parseInt(s.trim())); } catch (NumberFormatException ignored) { } }
            return store.switchQuality(l, quality);
        }
        @JavascriptInterface public void offlineSwitchCancel(String id) { store.cancelSwap(Integer.parseInt(id)); }
        @JavascriptInterface public void setWifiOnly(boolean on) { store.setWifiOnly(on); }
        /** "Gesehene Downloads automatisch löschen" on the downloads page. */
        @JavascriptInterface public void setAutoDelete(boolean on) { store.setAutoDelete(on); }
        /** „Alte Downloads entfernen“: Downloads aus einer früheren Datenbank (keinem Titel oder Profil mehr zugeordnet). */
        @JavascriptInterface public String orphanInfo() { return store.orphanInfo(); }
        @JavascriptInterface public long removeOrphans() { return store.removeOrphans(); }
        @JavascriptInterface public void openLibrary() {
            runOnUiThread(() -> {
                if (!offlineMode) { load(); return; }
                // offline with a saved interface: back to it right away (from the downloads page), meanwhile try the server
                if (store.hasShell()) { web.loadUrl(server + "/?tab=home"); web.requestFocus(); }
                checkServer(ok -> { if (ok) backOnline(); else if (!store.hasShell()) Toast.makeText(MainActivity.this, "Server noch nicht erreichbar", Toast.LENGTH_SHORT).show(); });
            });
        }
        @JavascriptInterface public void setLocked(boolean on) { webLocked = on; }
    }

    // ------------------------------------------------------------------ keys

    @Override
    public boolean dispatchKeyEvent(KeyEvent ev) {
        if (tv) {
            int code = tizenCode(ev.getKeyCode());
            if (code != 0) {
                if (ev.getAction() == KeyEvent.ACTION_DOWN) web.evaluateJavascript("window.laternaKey&&window.laternaKey(" + code + ")", null);
                return true;
            }
            if (ev.getKeyCode() == KeyEvent.KEYCODE_MENU && ev.getAction() == KeyEvent.ACTION_UP) { askServer(true); return true; }
        }
        return super.dispatchKeyEvent(ev);
    }

    /** Android keys -> the Tizen key codes the TV interface understands. */
    static int tizenCode(int k) {
        switch (k) {
            case KeyEvent.KEYCODE_BACK: return 10009;
            case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE: return 10252;
            case KeyEvent.KEYCODE_MEDIA_PLAY: return 415;
            case KeyEvent.KEYCODE_MEDIA_PAUSE: return 19;
            case KeyEvent.KEYCODE_MEDIA_STOP: return 413;
            case KeyEvent.KEYCODE_MEDIA_FAST_FORWARD: return 417;
            case KeyEvent.KEYCODE_MEDIA_REWIND: return 412;
            case KeyEvent.KEYCODE_CHANNEL_UP: return 427;
            case KeyEvent.KEYCODE_CHANNEL_DOWN: return 428;
            default: return 0;
        }
    }

    @Override
    public void onBackPressed() {
        if (updateView != null) return;  // the update finishes by itself
        if (webLocked) { Toast.makeText(this, "Gesperrt – zweimal tippen und zum Entsperren schieben", Toast.LENGTH_SHORT).show(); return; }
        if (fullscreenView != null) { new Chrome().onHideCustomView(); return; }
        if (web.canGoBack()) { web.goBack(); return; }
        super.onBackPressed();
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus && tv) immersive();
    }

    long lastResumeCheck = 0;


    @Override
    protected void onResume() {
        super.onResume();
        if (store != null && server != null && !server.isEmpty()) { store.startPolling(); store.syncProgress(); }
        if (System.currentTimeMillis() - lastResumeCheck > 30 * 60 * 1000L) {
            lastResumeCheck = System.currentTimeMillis();
            handler.postDelayed(() -> checkUpdate(false), 3000);
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        CookieManager.getInstance().flush();
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        super.onDestroy();
    }

    // ------------------------------------------------------------------ self-update

    static byte[] readAll(InputStream in) throws java.io.IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        return out.toByteArray();
    }

    static boolean newer(String a, String b) {
        String[] pa = a.split("\\."), pb = b.split("\\.");
        for (int i = 0; i < 3; i++) {
            int x = i < pa.length ? parse(pa[i]) : 0, y = i < pb.length ? parse(pb[i]) : 0;
            if (x != y) return x > y;
        }
        return false;
    }

    static int parse(String s) {
        try { return Integer.parseInt(s.replaceAll("\\D", "")); } catch (Exception e) { return 0; }
    }

    void checkUpdate(final boolean manual) { checkUpdate(manual, false); }

    /** direct: the user pressed "Jetzt aktualisieren", install without asking again (Android still confirms the install itself). */
    void checkUpdate(final boolean manual, final boolean direct) {
        if (server == null || server.isEmpty()) return;
        new Thread(() -> {
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(server + "/api/apps").openConnection();
                c.setConnectTimeout(8000);
                c.setReadTimeout(8000);
                JSONObject j = new JSONObject(new String(readAll(c.getInputStream()), "UTF-8"));
                final String latest = j.optString("android", ""), url = j.optString("android_url", "");
                if (latest.isEmpty() || url.isEmpty() || !newer(latest, Version.NAME)) {
                    if (manual) runOnUiThread(() -> Toast.makeText(this, "Laterna " + Version.NAME + " ist aktuell", Toast.LENGTH_SHORT).show());
                    return;
                }
                if (direct) { runOnUiThread(() -> install(server + url, latest)); return; }
                runOnUiThread(() -> new AlertDialog.Builder(this)
                        .setTitle("Laterna " + latest + " ist verfügbar")
                        .setMessage("Installiert ist " + Version.NAME + ". „Jetzt aktualisieren“ lädt das Update und installiert es.")
                        .setPositiveButton("Jetzt aktualisieren", (d, w) -> install(server + url, latest))
                        .setNegativeButton("Später", null)
                        .show());
            } catch (Exception ignored) { }
        }).start();
    }

    // ------------------------------------------------------------------ update screen

    static java.lang.ref.WeakReference<MainActivity> current = new java.lang.ref.WeakReference<>(null);
    FrameLayout updateView;
    android.widget.ProgressBar updateBar;
    android.widget.TextView updateStatus;

    int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    /** Full-screen "Laterna wird aktualisiert" with progress; it blocks the interface until Android restarts the app. */
    void showUpdateScreen(String latest) {
        if (updateView != null) return;
        FrameLayout f = new FrameLayout(this);
        android.graphics.drawable.GradientDrawable bg = new android.graphics.drawable.GradientDrawable(
                android.graphics.drawable.GradientDrawable.Orientation.TL_BR, new int[]{Color.rgb(0x1b, 0x1a, 0x2a), Color.rgb(0x0c, 0x0c, 0x10)});
        f.setBackground(bg);
        f.setClickable(true);   // nothing behind it reacts to taps
        f.setFocusable(true);
        android.widget.LinearLayout col = new android.widget.LinearLayout(this);
        col.setOrientation(android.widget.LinearLayout.VERTICAL);
        col.setGravity(android.view.Gravity.CENTER_HORIZONTAL);
        col.setPadding(dp(28), dp(24), dp(28), dp(24));
        android.widget.ImageView icon = new android.widget.ImageView(this);
        icon.setImageDrawable(getApplicationInfo().loadIcon(getPackageManager()));
        col.addView(icon, new android.widget.LinearLayout.LayoutParams(dp(84), dp(84)));
        android.widget.TextView title = new android.widget.TextView(this);
        title.setText("Laterna wird aktualisiert");
        title.setTextColor(Color.WHITE);
        title.setTextSize(24);
        title.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        title.setGravity(android.view.Gravity.CENTER);
        title.setPadding(0, dp(18), 0, dp(4));
        col.addView(title);
        android.widget.TextView ver = new android.widget.TextView(this);
        ver.setText("Version " + Version.NAME + "  →  " + latest);
        ver.setTextColor(Color.rgb(0xb9, 0xb6, 0xcf));
        ver.setTextSize(15);
        ver.setGravity(android.view.Gravity.CENTER);
        col.addView(ver);
        updateBar = new android.widget.ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        updateBar.setMax(100);
        updateBar.setIndeterminate(true);
        updateBar.setProgressTintList(android.content.res.ColorStateList.valueOf(Color.rgb(0x6c, 0x5c, 0xe7)));
        updateBar.setIndeterminateTintList(android.content.res.ColorStateList.valueOf(Color.rgb(0x6c, 0x5c, 0xe7)));
        updateBar.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(Color.rgb(0x3a, 0x39, 0x4a)));
        android.widget.LinearLayout.LayoutParams bp = new android.widget.LinearLayout.LayoutParams(dp(300), dp(10));
        bp.topMargin = dp(26);
        col.addView(updateBar, bp);
        updateStatus = new android.widget.TextView(this);
        updateStatus.setText("Update wird geladen …");
        updateStatus.setTextColor(Color.rgb(0xe9, 0xe6, 0xff));
        updateStatus.setTextSize(15);
        updateStatus.setGravity(android.view.Gravity.CENTER);
        updateStatus.setPadding(0, dp(12), 0, 0);
        col.addView(updateStatus);
        android.widget.TextView hint = new android.widget.TextView(this);
        hint.setText("Bitte die App nicht schließen. Nach dem Update Laterna bitte wieder öffnen.");
        hint.setTextColor(Color.rgb(0x8f, 0x8c, 0xa6));
        hint.setTextSize(13);
        hint.setGravity(android.view.Gravity.CENTER);
        hint.setPadding(0, dp(6), 0, 0);
        col.addView(hint);
        android.widget.ScrollView sv = new android.widget.ScrollView(this);
        sv.setFillViewport(true);
        FrameLayout inner = new FrameLayout(this);
        inner.addView(col, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, android.view.Gravity.CENTER));
        sv.addView(inner, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        f.addView(sv, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        updateView = f;
        root.addView(f, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        f.requestFocus();
    }

    void updateProgress(int pct, String text) {
        if (updateView == null) return;
        if (pct >= 0) { updateBar.setIndeterminate(false); updateBar.setProgress(pct); } else updateBar.setIndeterminate(true);
        if (text != null) updateStatus.setText(text);
    }

    void hideUpdateScreen(String error) {
        if (updateView != null) { root.removeView(updateView); updateView = null; }
        if (error != null) Toast.makeText(this, error, Toast.LENGTH_LONG).show();
        web.requestFocus();
    }

    /** From InstallReceiver: what Android did with the update. */
    static void installStatus(int status, String msg) {
        MainActivity a = current.get();
        if (a == null) return;
        a.runOnUiThread(() -> {
            if (status == android.content.pm.PackageInstaller.STATUS_PENDING_USER_ACTION) a.updateProgress(100, "Bitte die Installation bestätigen …");
            else if (status == android.content.pm.PackageInstaller.STATUS_SUCCESS) a.updateProgress(100, "Fertig – Laterna bitte wieder öffnen");
            else if (status == android.content.pm.PackageInstaller.STATUS_FAILURE_ABORTED) a.hideUpdateScreen("Update abgebrochen");
            else a.hideUpdateScreen("Update fehlgeschlagen" + (msg != null ? ": " + msg : ""));
        });
    }

    void install(final String url) { install(url, null); }

    void install(final String url, String latest) {
        if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
            Toast.makeText(this, "Bitte „Unbekannte Apps installieren“ für Laterna erlauben und dann erneut aktualisieren.", Toast.LENGTH_LONG).show();
            startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName())));
            return;
        }
        if (updateView != null) return;  // already running
        if (latest == null) latest = url.replaceAll(".*Laterna-([0-9.]+)\\.apk.*", "$1");
        showUpdateScreen(latest);
        new Thread(() -> {
            try {
                PackageInstaller pi = getPackageManager().getPackageInstaller();
                PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                // Android 12+: no confirmation when Laterna itself installed the version before (installer of record)
                if (Build.VERSION.SDK_INT >= 31) params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
                int id = pi.createSession(params);
                try (PackageInstaller.Session session = pi.openSession(id)) {
                    HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
                    c.setConnectTimeout(10000);
                    c.setReadTimeout(60000);
                    final int total = c.getContentLength();
                    try (InputStream in = c.getInputStream(); OutputStream out = session.openWrite("laterna.apk", 0, total > 0 ? total : -1)) {
                        byte[] buf = new byte[65536];
                        int n, done = 0, shown = -1;
                        while ((n = in.read(buf)) > 0) {
                            out.write(buf, 0, n);
                            done += n;
                            final int pct = total > 0 ? (int) (done * 100L / total) : -1;
                            if (pct != shown) { shown = pct; runOnUiThread(() -> updateProgress(pct, pct >= 0 ? "Update wird geladen … " + pct + " %" : null)); }
                        }
                        session.fsync(out);
                    }
                    runOnUiThread(() -> updateProgress(100, "Wird installiert …"));
                    int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
                    PendingIntent done = PendingIntent.getBroadcast(this, id, new Intent(this, InstallReceiver.class), flags);
                    session.commit(done.getIntentSender());
                }
            } catch (final Exception e) {
                runOnUiThread(() -> hideUpdateScreen("Update fehlgeschlagen: " + e.getMessage()));
            }
        }).start();
    }
}
