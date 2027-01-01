package chat.derek.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Rect;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.service.notification.StatusBarNotification;

import androidx.core.app.NotificationCompat;
import androidx.core.app.Person;
import androidx.core.content.pm.ShortcutInfoCompat;
import androidx.core.content.pm.ShortcutManagerCompat;
import androidx.core.graphics.drawable.IconCompat;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Everything about notifications. Each chat is a "conversation", which is what makes Android show its photo on the left
 *  where the app's icon would be. */
final class Notifications {
    private static final String MESSAGES = "messages", RINGING = "ringing", IN_CALL = "in-call";
    private static final int ID = 2, MOST = 6;  // messages from one chat in its notification

    static void setUp(Context context) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        manager.deleteNotificationChannel("running");  // from older versions
        manager.deleteNotificationChannel("calls");
        manager.createNotificationChannel(new NotificationChannel(MESSAGES, "Messages", NotificationManager.IMPORTANCE_HIGH));
        NotificationChannel ringing = new NotificationChannel(RINGING, "Incoming calls", NotificationManager.IMPORTANCE_HIGH);
        ringing.setVibrationPattern(new long[] {0, 600, 400, 600, 400, 600});
        ringing.enableVibration(true);
        ringing.setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE), new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE).build());
        manager.createNotificationChannel(ringing);
        NotificationChannel inCall = new NotificationChannel(IN_CALL, "During calls", NotificationManager.IMPORTANCE_LOW);
        inCall.setShowBadge(false);
        manager.createNotificationChannel(inCall);
    }

    private static Intent opens(Context context, String chat) {
        return new Intent(context, MainActivity.class).setAction(Intent.ACTION_MAIN).putExtra("chat", chat).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
    }

    private static PendingIntent open(Context context, String chat) {
        return PendingIntent.getActivity(context, chat == null ? 0 : chat.hashCode(), opens(context, chat), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static Notification inCall(Context context) {
        return new NotificationCompat.Builder(context, IN_CALL).setSmallIcon(R.drawable.notification).setContentTitle("In a call")
                .setContentIntent(open(context, null)).setOngoing(true).setShowWhen(false).setColor(0xff3b82f6).build();
    }

    /** news comes from news_entry() in bridge.py: "chat", "title", "group", "picture", and "lines" of [who or null, text]. */
    static void show(Context context, JSONObject news, boolean call) throws JSONException {
        setUp(context);  // the app might not have been open since it was installed or updated
        String chat = news.getString("chat"), title = news.getString("title"), tag = call ? "call" : chat;
        boolean group = news.optBoolean("group");
        IconCompat photo = IconCompat.createWithBitmap(picture(news.isNull("picture") ? null : Core.media(context, news.getString("picture")), group));
        Person person = new Person.Builder().setName(title).setKey(chat).setIcon(photo).build();

        // Android only shows a chat's photo if it knows the chat as a shortcut
        ShortcutManagerCompat.pushDynamicShortcut(context, new ShortcutInfoCompat.Builder(context, chat).setShortLabel(title).setLongLived(true)
                .setPerson(person).setIcon(photo).setIntent(opens(context, chat)).build());

        NotificationManager manager = context.getSystemService(NotificationManager.class);
        NotificationCompat.MessagingStyle style = null;
        if (!call) for (StatusBarNotification shown : manager.getActiveNotifications())  // adds to the one that's already there
            if (tag.equals(shown.getTag())) style = NotificationCompat.MessagingStyle.extractMessagingStyleFromNotification(shown.getNotification());
        if (style == null) style = new NotificationCompat.MessagingStyle(new Person.Builder().setName("You").build());
        style.setGroupConversation(group);
        if (group) style.setConversationTitle(title);
        JSONArray lines = news.getJSONArray("lines");
        long time = System.currentTimeMillis();
        for (int i = 0; i < lines.length(); i++) {
            JSONArray line = lines.getJSONArray(i);
            Person from = group && !line.isNull(0) ? new Person.Builder().setName(line.getString(0)).build() : person;
            style.addMessage(line.getString(1), time + i, from);
        }
        while (style.getMessages().size() > MOST) style.getMessages().remove(0);

        NotificationCompat.Builder made = new NotificationCompat.Builder(context, call ? RINGING : MESSAGES).setSmallIcon(R.drawable.notification).setColor(0xff3b82f6)
                .setStyle(style).setShortcutId(chat).setCategory(call ? NotificationCompat.CATEGORY_CALL : NotificationCompat.CATEGORY_MESSAGE)
                .setVisibility(NotificationCompat.VISIBILITY_PRIVATE).setContentIntent(open(context, chat)).setAutoCancel(true);
        if (call) made.setTimeoutAfter(30_000);  // as long as it rings
        Notification done = made.build();
        if (call) done.flags |= Notification.FLAG_INSISTENT;  // keeps ringing until you look
        manager.notify(tag, ID, done);
    }

    /** Takes a chat's notification away, or the one about a call. */
    static void forget(Context context, String tag) {
        context.getSystemService(NotificationManager.class).cancel(tag, ID);
    }

    /** For logging out. */
    static void forgetAll(Context context) {
        context.getSystemService(NotificationManager.class).cancelAll();
        ShortcutManagerCompat.removeAllDynamicShortcuts(context);
    }

    /** The same round pictures as in the app. photo is a PNG, or null for a silhouette. */
    private static Bitmap picture(byte[] photo, boolean group) {
        Bitmap made = Bitmap.createBitmap(192, 192, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(made);
        canvas.scale(2, 2);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        Path circle = new Path();
        circle.addCircle(48, 48, 48, Path.Direction.CW);
        canvas.clipPath(circle);
        Bitmap found = photo == null ? null : BitmapFactory.decodeByteArray(photo, 0, photo.length);
        if (found != null) {
            canvas.drawBitmap(found, null, new Rect(0, 0, 96, 96), paint);
            return made;
        }
        canvas.drawColor(0xff262626);
        if (group) {
            oval(canvas, paint, 0xff525252, 52, 22, 26, 26);
            oval(canvas, paint, 0xff525252, 42, 54, 48, 60);
            oval(canvas, paint, 0xff737373, 21, 28, 30, 30);
            oval(canvas, paint, 0xff737373, 6, 64, 60, 60);
        } else {
            oval(canvas, paint, 0xff737373, 31, 18, 34, 34);
            oval(canvas, paint, 0xff737373, 14, 60, 68, 64);
        }
        return made;
    }

    private static void oval(Canvas canvas, Paint paint, int color, int x, int y, int width, int height) {
        paint.setColor(color);
        canvas.drawOval(x, y, x + width, y + height, paint);
    }
}
