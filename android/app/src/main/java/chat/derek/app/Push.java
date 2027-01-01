package chat.derek.app;

import android.content.Context;

import com.google.firebase.FirebaseApp;
import com.google.firebase.messaging.FirebaseMessaging;
import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;

import org.json.JSONArray;

import java.util.function.Consumer;

/** Google wakes the app through this when the server says there's something new. It isn't told what. This only works if the
 *  app was built with your own Firebase project, see README.md. */
public class Push extends FirebaseMessagingService {
    /** Gives how the server can wake this phone up, or null. */
    static void token(Context context, Consumer<String> then) {
        if (FirebaseApp.getApps(context).isEmpty()) then.accept(null);
        else FirebaseMessaging.getInstance().getToken().addOnCompleteListener(task -> then.accept(task.isSuccessful() ? task.getResult() : null));
    }

    @Override
    public void onNewToken(String token) {
        Core.runNow(this, "set_push", new JSONArray().put(token).toString());
    }

    @Override
    public void onMessageReceived(RemoteMessage message) {
        Checker.check(this);
    }
}
