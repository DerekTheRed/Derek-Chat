package chat.derek.app;

import android.content.Context;
import android.util.Log;

import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.concurrent.TimeUnit;

/** Looks for new messages while the app is closed, and shows notifications about them. The server wakes it up for that, see
 *  Push. It also runs every 15 minutes, in case the server can't. */
public class Checker extends Worker {
    public Checker(Context context, WorkerParameters details) {
        super(context, details);
    }

    static void schedule(Context context) {
        PeriodicWorkRequest often = new PeriodicWorkRequest.Builder(Checker.class, 15, TimeUnit.MINUTES)
                .setConstraints(new Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build();
        WorkManager.getInstance(context).enqueueUniquePeriodicWork("check", ExistingPeriodicWorkPolicy.KEEP, often);
    }

    @Override
    public Result doWork() {
        check(getApplicationContext());
        return Result.success();
    }

    /** Takes a few seconds, so not on the main thread. */
    static void check(Context context) {
        if (MainActivity.busy) return;  // it's open, so it already knows
        try {
            JSONObject answer = new JSONObject(Core.runNow(context, "check", "[]")).optJSONObject("ok");
            if (answer == null || MainActivity.busy) return;
            if (answer.optBoolean("over")) Notifications.forget(context, "call");
            JSONArray news = answer.getJSONArray("news");
            for (int i = 0; i < news.length(); i++) Notifications.show(context, news.getJSONObject(i), false);
            if (!answer.isNull("call")) Notifications.show(context, answer.getJSONObject("call"), true);
        } catch (JSONException | RuntimeException error) {
            Log.w("DerekChat", "Couldn't check for messages: " + error);
        }
    }
}
