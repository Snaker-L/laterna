package app.laterna.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.VideoView;

import org.json.JSONObject;

import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Offline player for downloaded films/episodes: play/pause, ±10 s, seek bar, audio track choice, resume position,
 * Bildschirmsperre (lock button; double tap shows a slider, slide it to the right to unlock).
 */
public class PlayerActivity extends Activity {
    VideoView video;
    MediaPlayer mp;
    FrameLayout root, lockLayer, unlockBar;
    LinearLayout top, bottom;
    TextView timeCur, timeDur, timeEnd, lockHint, knob, skipBtn;
    JSONObject segs;
    int nextId;
    String skipKind = "";
    IconView playIcon;
    View fill;
    SeekBar seek;
    int itemId;
    int uid;              // profile that plays it (for "Gesehene Downloads automatisch löschen")
    boolean endedHere;    // watched to the end in this session (not: was already watched before)
    boolean locked, dragging;
    long startPos;
    final Handler h = new Handler(Looper.getMainLooper());
    // preview while dragging the seek bar: a frame of the downloaded file at that spot (works offline)
    LinearLayout prevBox;
    ImageView prevImg;
    TextView prevTime;
    android.media.MediaMetadataRetriever retriever;
    final java.util.concurrent.ExecutorService prevExec = java.util.concurrent.Executors.newSingleThreadExecutor();
    volatile long prevWant = -1;
    long prevShown = -2;
    String file;
    final Runnable hideControls = () -> setControls(false);
    final Runnable hideUnlock = () -> unlockBar.setVisibility(View.GONE);
    final Runnable hideHint = () -> lockHint.setVisibility(View.GONE);
    final Runnable tick = new Runnable() {
        int n = 0;
        public void run() {
            if (video.isPlaying() && !dragging) {
                int d = video.getDuration(), p = video.getCurrentPosition();
                if (d > 0) seek.setProgress((int) (p * 1000L / d));
                timeCur.setText(fmt(p));
                updateSkip(p / 1000.0);
                updateEnd(d, p);
                if (++n % 20 == 0) savePos();
            }
            h.postDelayed(this, 500);
        }
    };

    int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    static String fmt(long ms) {
        long s = Math.max(0, ms / 1000), hh = s / 3600, mm = s % 3600 / 60, ss = s % 60;
        return hh > 0 ? String.format(Locale.ROOT, "%d:%02d:%02d", hh, mm, ss) : String.format(Locale.ROOT, "%d:%02d", mm, ss);
    }

    TextView button(String text, View.OnClickListener l) {
        TextView b = new TextView(this);
        b.setText(text);
        b.setTextColor(Color.WHITE);
        b.setTextSize(20);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(14), dp(8), dp(14), dp(8));
        b.setOnClickListener(l);
        return b;
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON | WindowManager.LayoutParams.FLAG_FULLSCREEN);
        itemId = getIntent().getIntExtra("id", 0);
        uid = getIntent().getIntExtra("uid", OfflineStore.get(this).currentUid);
        JSONObject e = OfflineStore.get(this).find(itemId);
        if (e == null || !new File(e.optString("file")).exists()) { finish(); return; }

        root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        video = new VideoView(this);
        FrameLayout.LayoutParams vp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT, Gravity.CENTER);
        root.addView(video, vp);

        // ---- controls
        // ---- controls in the Laterna look: gradients, round icon buttons, purple progress bar
        top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{0xD0000000, 0x00000000}));
        top.setPadding(dp(14), dp(12), dp(14), dp(28));
        top.addView(icon(Icon.BACK, 44, false, v -> finish()));
        LinearLayout titles = new LinearLayout(this);
        titles.setOrientation(LinearLayout.VERTICAL);
        titles.setPadding(dp(12), 0, dp(12), 0);
        TextView title = new TextView(this);
        title.setText(e.optString("title"));
        title.setTextColor(Color.WHITE);
        title.setTextSize(17);
        title.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        title.setSingleLine(true);
        title.setEllipsize(android.text.TextUtils.TruncateAt.END);
        titles.addView(title);
        String sub = e.optString("subtitle");
        if (!sub.isEmpty()) {
            TextView st = new TextView(this);
            st.setText(sub);
            st.setTextColor(0xFF9EA2A8);
            st.setTextSize(13);
            st.setSingleLine(true);
            titles.addView(st);
        }
        top.addView(titles, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        top.addView(icon(Icon.AUDIO, 44, false, v -> chooseAudio()));
        View gap = new View(this);
        top.addView(gap, new LinearLayout.LayoutParams(dp(10), 1));
        top.addView(icon(Icon.LOCK, 44, false, v -> setLocked(true)));
        root.addView(top, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP));

        bottom = new LinearLayout(this);
        bottom.setOrientation(LinearLayout.VERTICAL);
        bottom.setBackground(new GradientDrawable(GradientDrawable.Orientation.BOTTOM_TOP, new int[]{0xE0000000, 0x00000000}));
        bottom.setPadding(dp(18), dp(36), dp(18), dp(14));
        LinearLayout seekRow = new LinearLayout(this);
        seekRow.setGravity(Gravity.CENTER_VERTICAL);
        timeCur = timeText(); timeDur = timeText();
        seek = new SeekBar(this);
        seek.setMax(1000);
        android.content.res.ColorStateList accent = android.content.res.ColorStateList.valueOf(0xFF6C5CE7);
        seek.setProgressTintList(accent);
        seek.setThumbTintList(android.content.res.ColorStateList.valueOf(Color.WHITE));
        seek.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(0x55FFFFFF));
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onProgressChanged(SeekBar s, int p, boolean user) { if (user) { long t = (long) video.getDuration() * p / 1000; timeCur.setText(fmt(t)); timeDur.setText("-" + fmt(video.getDuration() - t)); showPreview(p, t); } }
            public void onStartTrackingTouch(SeekBar s) { dragging = true; h.removeCallbacks(hideControls); }
            public void onStopTrackingTouch(SeekBar s) { dragging = false; prevBox.setVisibility(View.GONE); video.seekTo((int) ((long) video.getDuration() * s.getProgress() / 1000)); wake(); }
        });
        seekRow.addView(timeCur);
        seekRow.addView(seek, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        seekRow.addView(timeDur);
        timeEnd = timeText();
        timeEnd.setText("");
        timeEnd.setTextColor(0xFFB9B6CF);
        timeEnd.setPadding(dp(12), 0, dp(4), 0);
        seekRow.addView(timeEnd);
        bottom.addView(seekRow);
        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setGravity(Gravity.CENTER);
        btnRow.setPadding(0, dp(6), 0, 0);
        btnRow.addView(icon(Icon.BACK10, 54, false, v -> { video.seekTo(Math.max(0, video.getCurrentPosition() - 10000)); wake(); }));
        View g1 = new View(this); btnRow.addView(g1, new LinearLayout.LayoutParams(dp(28), 1));
        playIcon = icon(Icon.PAUSE, 68, true, v -> togglePlay());
        btnRow.addView(playIcon);
        View g2 = new View(this); btnRow.addView(g2, new LinearLayout.LayoutParams(dp(28), 1));
        btnRow.addView(icon(Icon.FWD10, 54, false, v -> { video.seekTo(Math.min(video.getDuration(), video.getCurrentPosition() + 10000)); wake(); }));
        bottom.addView(btnRow);
        root.addView(bottom, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM));
        prevBox = new LinearLayout(this);
        prevBox.setOrientation(LinearLayout.VERTICAL);
        prevBox.setGravity(Gravity.CENTER_HORIZONTAL);
        prevBox.setPadding(dp(2), dp(2), dp(2), dp(4));
        prevBox.setBackground(round(0xEE000000, dp(8)));
        prevBox.setElevation(dp(8));
        prevImg = new ImageView(this);
        prevImg.setScaleType(ImageView.ScaleType.CENTER_CROP);
        prevImg.setBackgroundColor(0xFF111111);
        prevBox.addView(prevImg, new LinearLayout.LayoutParams(dp(176), dp(99)));
        prevTime = timeText();
        prevTime.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        prevBox.addView(prevTime);
        prevBox.setVisibility(View.GONE);
        root.addView(prevBox, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP | Gravity.START));

        // ---- "Intro überspringen" / "Abspann überspringen" / "Nächste Folge" (like the web player)
        segs = e.optJSONObject("segments");
        nextId = OfflineStore.get(this).nextEpisode(itemId);
        skipBtn = new TextView(this);
        skipBtn.setTextColor(Color.WHITE);
        skipBtn.setTextSize(16);
        skipBtn.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        skipBtn.setPadding(dp(22), dp(12), dp(22), dp(12));
        GradientDrawable sb = new GradientDrawable(GradientDrawable.Orientation.TL_BR, new int[]{0xFF4F8CFF, 0xFF6C5CE7});
        sb.setCornerRadius(dp(24));
        skipBtn.setBackground(sb);
        skipBtn.setElevation(dp(6));
        skipBtn.setVisibility(View.GONE);
        skipBtn.setOnClickListener(v -> doSkip());
        FrameLayout.LayoutParams sp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM | Gravity.END);
        sp.rightMargin = dp(24);
        sp.bottomMargin = dp(150);
        root.addView(skipBtn, sp);

        // ---- lock layer: swallows every touch; double tap shows the unlock slider
        lockLayer = new FrameLayout(this);
        lockLayer.setVisibility(View.GONE);
        lockHint = new TextView(this);
        lockHint.setText("Gesperrt – zweimal tippen zum Entsperren");
        lockHint.setTextColor(Color.WHITE);
        lockHint.setPadding(dp(16), dp(8), dp(16), dp(8));
        lockHint.setBackground(round(0xBB000000, dp(20)));
        FrameLayout.LayoutParams hp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        hp.topMargin = dp(20);
        lockLayer.addView(lockHint, hp);
        buildUnlockBar();
        final GestureDetector gd = new GestureDetector(this, new GestureDetector.SimpleOnGestureListener() {
            @Override public boolean onDown(MotionEvent ev) { return true; }
            @Override public boolean onDoubleTap(MotionEvent ev) { showUnlock(); return true; }
            @Override public boolean onSingleTapConfirmed(MotionEvent ev) { if (unlockBar.getVisibility() != View.VISIBLE) showHint(); return true; }
        });
        lockLayer.setOnTouchListener((v, ev) -> { gd.onTouchEvent(ev); return true; });
        root.addView(lockLayer, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        // tap on the picture: show/hide controls; two quick taps: play/pause (like the web player on phones and tablets)
        final GestureDetector tap = new GestureDetector(this, new GestureDetector.SimpleOnGestureListener() {
            @Override public boolean onDown(MotionEvent ev) { return true; }
            @Override public boolean onSingleTapConfirmed(MotionEvent ev) { setControls(top.getVisibility() != View.VISIBLE); return true; }
            @Override public boolean onDoubleTap(MotionEvent ev) { togglePlay(); return true; }
        });
        video.setOnTouchListener((v, ev) -> { tap.onTouchEvent(ev); return true; });

        setContentView(root);
        immersive();

        startPos = e.optBoolean("watched") ? 0 : (long) (e.optDouble("pos", 0) * 1000);
        if (startPos < 30000) startPos = 0;
        video.setOnPreparedListener(p -> {
            mp = p;
            timeDur.setText("-" + fmt(video.getDuration() - startPos));
            if (startPos > 0) video.seekTo((int) startPos);
            video.start();
            updatePlay();
            wake();
        });
        video.setOnCompletionListener(p -> { OfflineStore.get(this).savePosition(itemId, video.getDuration(), video.getDuration()); endedHere = true; playNextOrFinish(); });
        video.setOnErrorListener((p, what, extra) -> {
            new AlertDialog.Builder(this).setTitle("Wiedergabe nicht möglich")
                    .setMessage("Die Datei lässt sich auf diesem Gerät nicht abspielen (Fehler " + what + "/" + extra + ").")
                    .setPositiveButton("OK", (d, w) -> finish()).show();
            return true;
        });
        file = e.optString("file");
        video.setVideoURI(Uri.fromFile(new File(file)));
        h.post(tick);
    }

    /** Restzeit (läuft herunter) und "Endet um 17:42" wie in der TV-App und im Web-Player. */
    void updateEnd(int dur, int pos) {
        if (dur <= 0) return;
        timeDur.setText("-" + fmt(dur - pos));
        java.util.Calendar c = java.util.Calendar.getInstance();
        c.add(java.util.Calendar.MILLISECOND, Math.max(0, dur - pos));
        timeEnd.setText(String.format(Locale.ROOT, "Endet um %d:%02d", c.get(java.util.Calendar.HOUR_OF_DAY), c.get(java.util.Calendar.MINUTE)));
    }

    JSONObject seg(String kind) { return segs == null ? null : segs.optJSONObject(kind); }

    void updateSkip(double t) {
        String kind = "";
        String label = null;
        JSONObject in = seg("intro"), re = seg("recap"), cr = seg("credits");
        if (in != null && t >= in.optDouble("start") && t < in.optDouble("end") - 1) { kind = "intro"; label = "Intro überspringen"; }
        else if (re != null && t >= re.optDouble("start") && t < re.optDouble("end") - 1) { kind = "recap"; label = "Rückblick überspringen"; }
        else if (cr != null && t >= cr.optDouble("start") - 0.5 && t < video.getDuration() / 1000.0 - 1) { kind = "credits"; label = nextId != 0 ? "Nächste Folge  ›" : "Abspann überspringen"; }
        if (kind.equals(skipKind)) return;
        skipKind = kind;
        if (label == null || locked) { skipBtn.setVisibility(View.GONE); return; }
        skipBtn.setText(label);
        skipBtn.setVisibility(View.VISIBLE);
    }

    void doSkip() {
        if ("credits".equals(skipKind)) {
            OfflineStore.get(this).savePosition(itemId, video.getDuration(), video.getDuration());
            endedHere = true;
            playNextOrFinish();
            return;
        }
        JSONObject s = seg(skipKind);
        if (s != null) video.seekTo((int) (s.optDouble("end") * 1000));
        skipKind = "";
        skipBtn.setVisibility(View.GONE);
    }

    void playNextOrFinish() {
        int next = OfflineStore.get(this).nextEpisode(itemId);
        finishedItem();  // this episode is finished: do not save its position again in onDestroy
        if (next != 0) startActivity(new android.content.Intent(this, PlayerActivity.class).putExtra("id", next).putExtra("uid", uid));
        finish();
    }

    /** Leaves the current title; watched to the end here and "automatisch löschen" on: off the device (like Netflix). */
    void finishedItem() {
        if (itemId == 0) return;
        int id = itemId;
        itemId = 0;
        if (!endedHere) return;
        long freed = OfflineStore.get(this).autoDeleteWatched(id, uid);
        if (freed > 1) appToast("Gesehen – vom Gerät gelöscht, " + (freed >= 1e9 ? String.format(Locale.GERMAN, "%.1f GB", freed / 1e9) : Math.round(freed / 1e6) + " MB") + " frei");
        else if (freed == 1) appToast("Gesehen – aus deinen Downloads entfernt");
    }

    static GradientDrawable round(int color, float r) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(r);
        return g;
    }

    void buildUnlockBar() {
        final int w = dp(320), hgt = dp(58), k = dp(50);
        unlockBar = new FrameLayout(this);
        unlockBar.setBackground(round(0xAA000000, hgt / 2f));
        unlockBar.setVisibility(View.GONE);
        fill = new View(this);
        fill.setBackground(round(0x996C5CE7, hgt / 2f));
        unlockBar.addView(fill, new FrameLayout.LayoutParams(hgt, hgt));
        TextView t = new TextView(this);
        t.setText("Zum Entsperren nach rechts schieben");
        t.setTextColor(0xDDFFFFFF);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(40), 0, 0, 0);
        unlockBar.addView(t, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        knob = new TextView(this);
        knob.setText("›");
        knob.setTextSize(26);
        knob.setTextColor(0xFF6C5CE7);
        knob.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        knob.setGravity(Gravity.CENTER);
        knob.setBackground(round(Color.WHITE, k / 2f));
        FrameLayout.LayoutParams kp = new FrameLayout.LayoutParams(k, k);
        kp.leftMargin = dp(4);
        kp.topMargin = dp(4);
        unlockBar.addView(knob, kp);
        knob.setOnTouchListener(new View.OnTouchListener() {
            float startX;
            @Override public boolean onTouch(View v, MotionEvent ev) {
                int max = unlockBar.getWidth() - knob.getWidth() - dp(8);
                switch (ev.getActionMasked()) {
                    case MotionEvent.ACTION_DOWN:
                        startX = ev.getRawX(); h.removeCallbacks(hideUnlock); return true;
                    case MotionEvent.ACTION_MOVE:
                        float x = Math.max(0, Math.min(max, ev.getRawX() - startX));
                        setKnob(x);
                        if (x >= max) setLocked(false);
                        return true;
                    default:
                        setKnob(0); h.postDelayed(hideUnlock, 3000); return true;
                }
            }
        });
        FrameLayout.LayoutParams bp = new FrameLayout.LayoutParams(w, hgt, Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        bp.bottomMargin = dp(60);
        lockLayer.addView(unlockBar, bp);
    }

    void setKnob(float x) {
        knob.setTranslationX(x);
        ViewGroup.LayoutParams lp = fill.getLayoutParams();
        lp.width = (int) x + knob.getWidth() + dp(8);
        fill.setLayoutParams(lp);
    }

    void showUnlock() {
        setKnob(0);
        unlockBar.setVisibility(View.VISIBLE);
        lockHint.setVisibility(View.GONE);
        h.removeCallbacks(hideUnlock);
        h.postDelayed(hideUnlock, 5000);
    }

    void showHint() {
        lockHint.setVisibility(View.VISIBLE);
        h.removeCallbacks(hideHint);
        h.postDelayed(hideHint, 2500);
    }

    void setLocked(boolean on) {
        locked = on;
        lockLayer.setVisibility(on ? View.VISIBLE : View.GONE);
        unlockBar.setVisibility(View.GONE);
        if (on) { setControls(false); showHint(); skipBtn.setVisibility(View.GONE); } else wake();
        skipKind = "";  // show the skip button again after unlocking
    }

    void setControls(boolean show) {
        if (show && video != null && video.getDuration() > 0) updateEnd(video.getDuration(), video.getCurrentPosition());
        int v = show && !locked ? View.VISIBLE : View.GONE;
        top.setVisibility(v);
        bottom.setVisibility(v);
        if (v == View.VISIBLE) { h.removeCallbacks(hideControls); h.postDelayed(hideControls, 3500); }
        immersive();
    }

    void wake() { setControls(true); }

    void togglePlay() { if (video.isPlaying()) { video.pause(); savePos(); } else video.start(); updatePlay(); wake(); }

    // frame for the spot under the finger, in 10 s steps; the newest wish wins, older ones are skipped
    void showPreview(int p, long t) {
        prevTime.setText(fmt(t));
        if (prevBox.getVisibility() != View.VISIBLE) { prevBox.setVisibility(View.VISIBLE); prevBox.measure(0, 0); }
        int[] sl = new int[2], rl = new int[2];
        seek.getLocationInWindow(sl);
        root.getLocationInWindow(rl);
        int w = prevBox.getWidth() > 0 ? prevBox.getWidth() : prevBox.getMeasuredWidth(), hh = prevBox.getHeight() > 0 ? prevBox.getHeight() : prevBox.getMeasuredHeight();
        int track = seek.getWidth() - seek.getPaddingLeft() - seek.getPaddingRight();
        float x = sl[0] - rl[0] + seek.getPaddingLeft() + track * p / 1000f - w / 2f;
        prevBox.setX(Math.max(dp(8), Math.min(root.getWidth() - w - dp(8), x)));
        prevBox.setY(sl[1] - rl[1] - hh - dp(10));
        long step = Math.round(t / 10000.0) * 10000;
        if (step == prevShown) return;
        prevShown = step;
        prevWant = step;
        prevExec.execute(() -> {
            long want = prevWant;
            if (want < 0 || want != step) return;  // a newer spot is already waiting
            try {
                if (retriever == null) { retriever = new android.media.MediaMetadataRetriever(); retriever.setDataSource(file); }
                android.graphics.Bitmap b = android.os.Build.VERSION.SDK_INT >= 27
                        ? retriever.getScaledFrameAtTime(want * 1000, android.media.MediaMetadataRetriever.OPTION_CLOSEST_SYNC, dp(176), dp(99))
                        : retriever.getFrameAtTime(want * 1000, android.media.MediaMetadataRetriever.OPTION_CLOSEST_SYNC);
                if (b != null && prevWant == want) h.post(() -> { if (prevWant == want) prevImg.setImageBitmap(b); });
            } catch (RuntimeException ignored) { }
        });
    }

    void updatePlay() { playIcon.set(video.isPlaying() ? Icon.PAUSE : Icon.PLAY); }

    TextView timeText() {
        TextView t = new TextView(this);
        t.setTextColor(0xFFEEEEEE);
        t.setTextSize(13);
        t.setText("0:00");
        t.setPadding(dp(4), 0, dp(4), 0);
        return t;
    }

    enum Icon { BACK, AUDIO, LOCK, UNLOCK, PLAY, PAUSE, BACK10, FWD10 }

    IconView icon(Icon i, int sizeDp, boolean primary, View.OnClickListener l) {
        IconView v = new IconView(this, i, primary);
        v.setOnClickListener(l);
        v.setLayoutParams(new LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp)));
        return v;
    }

    /** Round button with a drawn icon (no emoji, no system styles - same look on every device). */
    static class IconView extends View {
        Icon icon;
        final boolean primary;
        final android.graphics.Paint p = new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);
        IconView(android.content.Context c, Icon i, boolean primary) { super(c); icon = i; this.primary = primary; setClickable(true); }
        void set(Icon i) { icon = i; invalidate(); }
        @Override protected void onDraw(android.graphics.Canvas c) {
            float w = getWidth(), hh = getHeight(), r = Math.min(w, hh) / 2f, cx = w / 2f, cy = hh / 2f, u = r / 10f;
            p.setStyle(android.graphics.Paint.Style.FILL);
            if (primary) p.setShader(new android.graphics.LinearGradient(0, 0, w, hh, 0xFF4F8CFF, 0xFF6C5CE7, android.graphics.Shader.TileMode.CLAMP));
            else p.setColor(isPressed() ? 0x55FFFFFF : 0x33FFFFFF);
            c.drawCircle(cx, cy, r, p);
            p.setShader(null);
            p.setColor(Color.WHITE);
            p.setStrokeWidth(u * 1.3f);
            p.setStrokeCap(android.graphics.Paint.Cap.ROUND);
            p.setStrokeJoin(android.graphics.Paint.Join.ROUND);
            android.graphics.Path path = new android.graphics.Path();
            switch (icon) {
                case PLAY:
                    path.moveTo(cx - u * 2.6f, cy - u * 4); path.lineTo(cx + u * 4.2f, cy); path.lineTo(cx - u * 2.6f, cy + u * 4); path.close();
                    c.drawPath(path, p); break;
                case PAUSE:
                    c.drawRoundRect(new android.graphics.RectF(cx - u * 3.4f, cy - u * 3.8f, cx - u * 0.9f, cy + u * 3.8f), u, u, p);
                    c.drawRoundRect(new android.graphics.RectF(cx + u * 0.9f, cy - u * 3.8f, cx + u * 3.4f, cy + u * 3.8f), u, u, p); break;
                case BACK:
                    p.setStyle(android.graphics.Paint.Style.STROKE); p.setStrokeWidth(u * 1.6f);
                    path.moveTo(cx + u * 1.4f, cy - u * 3.6f); path.lineTo(cx - u * 2.2f, cy); path.lineTo(cx + u * 1.4f, cy + u * 3.6f);
                    c.drawPath(path, p); break;
                case LOCK: case UNLOCK:
                    p.setStyle(android.graphics.Paint.Style.STROKE); p.setStrokeWidth(u * 1.2f);
                    c.drawRoundRect(new android.graphics.RectF(cx - u * 3.6f, cy - u * 0.6f, cx + u * 3.6f, cy + u * 4.4f), u, u, p);
                    android.graphics.RectF arc = new android.graphics.RectF(cx - u * 2.3f, cy - u * 5f, cx + u * 2.3f, cy + u * 0.2f);
                    if (icon == Icon.LOCK) { c.drawArc(arc, 180, 180, false, p); c.drawLine(cx - u * 2.3f, cy - u * 2.4f, cx - u * 2.3f, cy - u * 0.6f, p); c.drawLine(cx + u * 2.3f, cy - u * 2.4f, cx + u * 2.3f, cy - u * 0.6f, p); }
                    else { arc.offset(u * 3.2f, -u * 0.6f); c.drawArc(arc, 180, 180, false, p); c.drawLine(cx + u * 0.9f, cy - u * 3f, cx + u * 0.9f, cy - u * 0.6f, p); }
                    p.setStyle(android.graphics.Paint.Style.FILL); c.drawCircle(cx, cy + u * 1.9f, u * 0.8f, p); break;
                case AUDIO:
                    path.moveTo(cx - u * 4.4f, cy - u * 1.5f); path.lineTo(cx - u * 2.4f, cy - u * 1.5f); path.lineTo(cx + u * 0.4f, cy - u * 4f);
                    path.lineTo(cx + u * 0.4f, cy + u * 4f); path.lineTo(cx - u * 2.4f, cy + u * 1.5f); path.lineTo(cx - u * 4.4f, cy + u * 1.5f); path.close();
                    c.drawPath(path, p);
                    p.setStyle(android.graphics.Paint.Style.STROKE); p.setStrokeWidth(u * 1.1f);
                    c.drawArc(new android.graphics.RectF(cx - u * 1.2f, cy - u * 2.4f, cx + u * 3.4f, cy + u * 2.4f), -55, 110, false, p);
                    c.drawArc(new android.graphics.RectF(cx - u * 1.4f, cy - u * 4.2f, cx + u * 5.2f, cy + u * 4.2f), -55, 110, false, p); break;
                case BACK10: case FWD10:
                    boolean fwd = icon == Icon.FWD10;
                    p.setStyle(android.graphics.Paint.Style.STROKE); p.setStrokeWidth(u * 1.1f);
                    android.graphics.RectF o = new android.graphics.RectF(cx - u * 5f, cy - u * 5f, cx + u * 5f, cy + u * 5f);
                    c.drawArc(o, fwd ? -60 : -120, fwd ? 290 : -290, false, p);
                    float ax = fwd ? cx + u * 2.5f : cx - u * 2.5f, ay = cy - u * 4.33f, d = fwd ? 1 : -1;
                    path.moveTo(ax - d * u * 2.2f, ay - u * 1.6f); path.lineTo(ax, ay); path.lineTo(ax - d * u * 2.4f, ay + u * 1.5f);
                    c.drawPath(path, p);
                    p.setStyle(android.graphics.Paint.Style.FILL); p.setTextSize(u * 4.6f); p.setTextAlign(android.graphics.Paint.Align.CENTER);
                    p.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
                    c.drawText("10", cx, cy + u * 1.7f, p); break;
            }
        }
        @Override public void setPressed(boolean pr) { super.setPressed(pr); invalidate(); }
    }

    void chooseAudio() {
        if (mp == null) return;
        final List<Integer> idx = new ArrayList<>();
        final List<String> names = new ArrayList<>();
        try {
            MediaPlayer.TrackInfo[] tr = mp.getTrackInfo();
            for (int i = 0; i < tr.length; i++) {
                if (tr[i].getTrackType() != MediaPlayer.TrackInfo.MEDIA_TRACK_TYPE_AUDIO) continue;
                String l = tr[i].getLanguage();
                String name = l == null || l.isEmpty() || "und".equals(l) ? "Tonspur " + (idx.size() + 1) : langName(l);
                idx.add(i);
                names.add(name);
            }
        } catch (Exception ignored) { }
        if (idx.size() < 2) { showToast("Nur eine Tonspur vorhanden"); return; }
        new AlertDialog.Builder(this).setTitle("Tonspur").setItems(names.toArray(new String[0]), (d, w) -> {
            try {
                int pos = video.getCurrentPosition();
                mp.selectTrack(idx.get(w));
                video.seekTo(pos);  // some devices only switch the track at the next seek
            } catch (Exception ex) { showToast("Tonspur nicht umschaltbar"); }
        }).show();
    }

    static String langName(String l) {
        String[][] b = {{"ger", "de"}, {"eng", "en"}, {"fre", "fr"}, {"spa", "es"}, {"ita", "it"}, {"jpn", "ja"}, {"dut", "nl"}, {"chi", "zh"}, {"cze", "cs"}, {"pol", "pl"}, {"rus", "ru"}, {"tur", "tr"}, {"por", "pt"}};
        for (String[] x : b) if (x[0].equalsIgnoreCase(l)) { l = x[1]; break; }
        String n = new Locale(l).getDisplayLanguage(Locale.GERMAN);
        return n == null || n.isEmpty() ? l : n;
    }

    void showToast(String t) { android.widget.Toast.makeText(this, t, android.widget.Toast.LENGTH_SHORT).show(); }
    void appToast(String t) { android.widget.Toast.makeText(getApplicationContext(), t, android.widget.Toast.LENGTH_LONG).show(); }  // still shows after finish()

    void immersive() {
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }

    void savePos() {
        if (video == null || itemId == 0 || video.getDuration() <= 0) return;
        OfflineStore.get(this).savePosition(itemId, video.getCurrentPosition(), video.getDuration());
        if (video.getCurrentPosition() >= video.getDuration() * 0.92) endedHere = true;  // same mark as "gesehen" in savePosition
    }

    @Override
    public void onBackPressed() {
        if (locked) { showHint(); return; }  // locked: the back button does nothing either
        super.onBackPressed();
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) immersive();
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (video != null && video.isPlaying()) { savePos(); video.pause(); updatePlay(); }
    }

    @Override
    protected void onDestroy() {
        h.removeCallbacksAndMessages(null);
        prevWant = -1;  // waiting previews are skipped, then the file is let go
        prevExec.execute(() -> { try { if (retriever != null) retriever.release(); } catch (Exception ignored) { } });
        prevExec.shutdown();
        if (video != null) savePos();
        finishedItem();  // left during the credits: counts as watched to the end
        super.onDestroy();
    }
}
