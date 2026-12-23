package app.laterna.android;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * A download finished (or failed) while the app was in the background: note it in the list and tell the server,
 * so Einstellungen › Offline & Downloads shows the device without the app having to be opened first.
 */
public class DownloadDoneReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context ctx, Intent intent) {
        final PendingResult done = goAsync();
        new Thread(() -> {
            try {
                OfflineStore store = OfflineStore.get(ctx);
                store.ensureServer();
                if (store.updateDownloads()) store.reportInventory();
            } catch (Exception ignored) {
            } finally {
                done.finish();
            }
        }, "laterna-dl-done").start();
    }
}
