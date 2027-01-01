package chat.derek.app;

import android.content.Context;
import android.os.Build;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** The Python side, see bridge.py. */
final class Core {
    /** Most things happen one after another. Jobs are slow or urgent, and run beside each other. */
    private static final ExecutorService TURNS = Executors.newSingleThreadExecutor(), JOBS = Executors.newFixedThreadPool(4);
    private static PyObject bridge;

    interface Answer {
        void give(String json);
    }

    static synchronized PyObject bridge(Context context) {
        if (bridge == null) {
            Context app = context.getApplicationContext();
            if (!Python.isStarted()) Python.start(new AndroidPlatform(app));
            PyObject made = Python.getInstance().getModule("bridge");
            String maker = Build.MANUFACTURER, model = Build.MODEL;
            if (!model.toLowerCase(Locale.ROOT).startsWith(maker.toLowerCase(Locale.ROOT))) model = maker.substring(0, 1).toUpperCase(Locale.ROOT) + maker.substring(1) + " " + model;
            made.callAttr("start", app.getFilesDir().getPath(), model.replace("(", "").replace(")", "") + " (Android " + Build.VERSION.RELEASE + ")");
            bridge = made;
        }
        return bridge;
    }

    static void run(Context context, String name, String arguments, Answer answer) {
        // Whether it's a job is only known once Python runs, which takes a moment the first time
        JOBS.execute(() -> {
            Runnable work = () -> answer.give(bridge(context).callAttr("call_function", name, arguments).toString());
            if (bridge(context).callAttr("is_job", name).toBoolean()) work.run();
            else TURNS.execute(work);
        });
    }

    /** The same, but waits for it. For when the app is closed. */
    static String runNow(Context context, String name, String arguments) {
        return bridge(context).callAttr("call_function", name, arguments).toString();
    }

    /** What's at /media/path, or null. */
    static byte[] media(Context context, String path) {
        PyObject found = bridge(context).callAttr("get_media", path);
        return found == null ? null : found.toJava(byte[].class);
    }

    static String addUpload(Context context, String name, byte[] data) {
        return bridge(context).callAttr("add_upload", name, data).toString();
    }

    static void inBackground(Runnable work) {
        JOBS.execute(work);
    }
}
