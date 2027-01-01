package chat.derek.app;

import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.util.Log;

/** Keeps a call going while you use another app. It only exists during calls, because Android only lets an app use the
 *  microphone from behind another one while it shows a notification. */
public class Running extends Service {
    private static final int ID = 1;
    private static Running now;
    private static boolean camera;
    private PowerManager.WakeLock awake;

    static void update(Context context, boolean inCall, boolean withCamera) {
        camera = withCamera;
        try {
            if (!inCall) context.stopService(new Intent(context, Running.class));
            else if (now != null) now.show();
            else context.startForegroundService(new Intent(context, Running.class));
        } catch (RuntimeException error) {  // Android doesn't allow starting it from the background
            Log.w("DerekChat", "Couldn't keep the call going: " + error);
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        now = this;
        awake = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "DerekChat:call");
        awake.setReferenceCounted(false);
        awake.acquire(12 * 60 * 60 * 1000L);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int id) {
        show();
        return START_NOT_STICKY;  // it's no use without the app itself
    }

    private void show() {
        if (Build.VERSION.SDK_INT < 30) {
            startForeground(ID, Notifications.inCall(this));
            return;
        }
        int microphone = ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
        try {
            startForeground(ID, Notifications.inCall(this), camera ? microphone | ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA : microphone);
        } catch (RuntimeException error) {  // it isn't allowed to use one of them right now
            Log.w("DerekChat", "Couldn't use the camera in the background: " + error);
            try {
                startForeground(ID, Notifications.inCall(this), microphone);
            } catch (RuntimeException again) {
                stopSelf();
            }
        }
    }

    @Override
    public void onDestroy() {
        now = null;
        awake.release();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
