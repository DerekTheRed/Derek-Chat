package chat.derek.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.ImageDecoder;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PersistableBundle;
import android.provider.OpenableColumns;
import android.util.Base64;
import android.util.Log;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.activity.ComponentActivity;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.PickVisualMediaRequest;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.DecodeHintType;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Queue;

/** The app's only window. Its screens are the web page in assets/web, which never leaves the phone, and this gives them
 *  what a page can't do by itself. */
public class MainActivity extends ComponentActivity {
    private static final String HOST = "appassets.androidplatform.net", HOME = "https://" + HOST + "/";  // reserved for apps, so it isn't a real site
    private static final int MOST = 300_000_000;  // bytes of a file that are read before giving up. Servers allow far less

    static volatile boolean busy;  // while it's open or in a call, so it notices new messages by itself
    private boolean visible, inCall;
    private WebView web;
    private FrameLayout frame;
    private boolean full;
    private String toOpen;  // the chat of a notification that was tapped before the page was ready
    private boolean ready;
    private int picking, saving;  // what the page called those
    private String toSave;
    private final Queue<Integer> permissions = new ArrayDeque<>();

    private ActivityResultLauncher<PickVisualMediaRequest> photos, onePhoto;
    private ActivityResultLauncher<String[]> files;
    private ActivityResultLauncher<Intent> saver;
    private ActivityResultLauncher<String> permission;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(null);  // nothing is kept in there
        Notifications.setUp(this);
        Checker.schedule(this);
        // These have to exist before the window is shown
        photos = registerForActivityResult(new ActivityResultContracts.PickMultipleVisualMedia(20), this::picked);
        onePhoto = registerForActivityResult(new ActivityResultContracts.PickVisualMedia(), uri -> picked(one(uri)));
        files = registerForActivityResult(new ActivityResultContracts.OpenMultipleDocuments(), this::picked);
        saver = registerForActivityResult(new ActivityResultContracts.StartActivityForResult(), result -> save(result.getData() == null ? null : result.getData().getData()));
        permission = registerForActivityResult(new ActivityResultContracts.RequestPermission(), allowed -> {
            Integer id = permissions.poll();
            if (id != null) done(id, String.valueOf(allowed));
        });

        frame = new FrameLayout(this);
        frame.setBackgroundColor(Color.rgb(11, 11, 11));
        setContentView(frame);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        // Keeps the page clear of the status bar, the keyboard and the navigation bar
        ViewCompat.setOnApplyWindowInsetsListener(frame, (view, insets) -> {
            Insets edges = full ? Insets.NONE : insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            view.setPadding(edges.left, edges.top, edges.right, edges.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (!ready) moveTaskToBack(true);
                else web.evaluateJavascript("hostBack()", went -> { if (!"true".equals(went)) moveTaskToBack(true); });
            }
        });
        toOpen = getIntent().getStringExtra("chat");
        openPage();
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void openPage() {
        ready = false;
        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        web.setOverScrollMode(WebView.OVER_SCROLL_NEVER);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMediaPlaybackRequiresUserGesture(false);  // for ringing
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);  // only for servers without HTTPS
        settings.setTextZoom(100);
        settings.setSupportZoom(false);
        web.addJavascriptInterface(new Phone(), "Android");
        web.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false);  // it still has work to do in the background
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !HOME.equals(request.getUrl().toString());  // nothing else ever gets opened in here
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                String scheme = request.getUrl().getScheme();
                if (!"https".equals(scheme) && !"http".equals(scheme)) return null;  // like blob:, which is already in the page
                return answer(request.getUrl());
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                frame.removeView(web);  // it ran out of memory or crashed, so start the page again
                web.destroy();
                openPage();
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                List<String> granted = new ArrayList<>();
                for (String wanted : request.getResources()) {
                    if (wanted.equals(PermissionRequest.RESOURCE_AUDIO_CAPTURE) && has(Manifest.permission.RECORD_AUDIO)
                            || wanted.equals(PermissionRequest.RESOURCE_VIDEO_CAPTURE) && has(Manifest.permission.CAMERA)) granted.add(wanted);
                }
                if (HOST.equals(request.getOrigin().getHost()) && !granted.isEmpty()) request.grant(granted.toArray(new String[0]));
                else request.deny();
            }
        });
        frame.addView(web, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        web.loadUrl(HOME);
    }

    // What the page can load. All of it is on the phone

    private WebResourceResponse answer(Uri address) {
        String path = address.getPath();
        if (!HOST.equals(address.getHost()) || path == null || path.contains("..")) return missing();
        try {
            if (path.startsWith("/media/")) {
                byte[] data = Core.media(this, path.substring(7));
                return data == null ? missing() : found(kindOf(data), new ByteArrayInputStream(data), data.length);
            }
            if (path.startsWith("/list/")) {
                byte[] list = names("desktop/" + path.substring(6)).getBytes("UTF-8");
                return found("application/json", new ByteArrayInputStream(list), list.length);
            }
            String file = path.startsWith("/assets/") ? "desktop/" + path.substring(8) : "web" + (path.equals("/") ? "/index.html" : path);
            return found(typeOf(file), getAssets().open(file), -1);
        } catch (IOException | RuntimeException error) {
            return missing();
        }
    }

    private static WebResourceResponse found(String type, InputStream data, long size) {
        WebResourceResponse made = new WebResourceResponse(type, type.startsWith("text/") || type.endsWith("json") ? "utf-8" : null, data);
        Map<String, String> headers = new java.util.HashMap<>();
        headers.put("Cache-Control", "no-store");  // photos only ever stay in memory
        headers.put("X-Content-Type-Options", "nosniff");
        if (size >= 0) headers.put("Content-Length", String.valueOf(size));
        made.setResponseHeaders(headers);
        return made;
    }

    private static WebResourceResponse missing() {
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
    }

    private static String typeOf(String file) {
        switch (file.substring(file.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT)) {
            case "html": return "text/html";
            case "js": return "text/javascript";
            case "css": return "text/css";
            case "json": return "application/json";
            case "ans": return "text/plain";
            case "png": return "image/png";
            case "ttf": return "font/ttf";
            case "wav": return "audio/wav";
            default: return "application/octet-stream";
        }
    }

    private static String kindOf(byte[] data) {
        if (data.length > 3 && data[0] == (byte) 0x89 && data[1] == 'P') return "image/png";
        if (data.length > 3 && data[0] == (byte) 0xff && data[1] == (byte) 0xd8) return "image/jpeg";
        if (data.length > 12 && data[0] == 'R' && data[8] == 'W' && data[9] == 'E') return "image/webp";
        if (data.length > 3 && data[0] == 'B' && data[1] == 'M') return "image/bmp";
        return "application/octet-stream";
    }

    private String names(String folder) throws IOException {
        String[] found = getAssets().list(folder);
        return new JSONArray(Arrays.asList(found == null ? new String[0] : found)).toString();
    }

    /** Gives the page the answer to something it asked for. */
    private void done(int id, String json) {
        runOnUiThread(() -> web.evaluateJavascript("hostDone(" + id + "," + json + ")", null));
    }

    private boolean has(String name) {
        return checkSelfPermission(name) == PackageManager.PERMISSION_GRANTED;
    }

    // Picking and saving files

    private static List<Uri> one(Uri uri) {
        return uri == null ? Collections.emptyList() : Collections.singletonList(uri);
    }

    private void picked(List<Uri> chosen) {
        int id = picking;
        Core.inBackground(() -> {
            JSONArray answer = new JSONArray();
            for (Uri uri : chosen) {
                JSONObject entry = new JSONObject();
                try {
                    String name = nameOf(uri);
                    byte[] data = read(uri);
                    String type = getContentResolver().getType(uri);
                    // What some phones save photos as. Nothing else can show it, so it becomes a JPEG
                    if (Build.VERSION.SDK_INT >= 28 && (name.toLowerCase(Locale.ROOT).matches(".*\\.hei[cf]") || "image/heic".equals(type) || "image/heif".equals(type))) {
                        ByteArrayOutputStream jpeg = new ByteArrayOutputStream();
                        ImageDecoder.decodeBitmap(ImageDecoder.createSource(java.nio.ByteBuffer.wrap(data)), (decoder, info, source) ->
                                decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE)).compress(Bitmap.CompressFormat.JPEG, 95, jpeg);
                        data = jpeg.toByteArray();
                        name = name.replaceAll("\\.[^.]*$", "") + ".jpg";
                    }
                    entry.put("token", Core.addUpload(this, name, data)).put("name", name);
                } catch (IOException | RuntimeException | JSONException | OutOfMemoryError error) {
                    Log.w("DerekChat", "Couldn't read a file: " + error);
                    try {
                        entry.put("error", error instanceof TooBig ? "That file is too large" : "Couldn't open that file");
                    } catch (JSONException impossible) {
                        continue;
                    }
                }
                answer.put(entry);
            }
            done(id, answer.toString());
        });
    }

    private static class TooBig extends IOException {
    }

    private byte[] read(Uri uri) throws IOException {
        try (InputStream from = getContentResolver().openInputStream(uri)) {
            if (from == null) throw new IOException("Nothing there");
            ByteArrayOutputStream all = new ByteArrayOutputStream();
            byte[] piece = new byte[65536];
            for (int size; (size = from.read(piece)) > 0; ) {
                all.write(piece, 0, size);
                if (all.size() > MOST) throw new TooBig();
            }
            return all.toByteArray();
        }
    }

    private String nameOf(Uri uri) {
        if ("content".equals(uri.getScheme())) {
            try (Cursor row = getContentResolver().query(uri, new String[] {OpenableColumns.DISPLAY_NAME}, null, null, null)) {
                if (row != null && row.moveToFirst() && row.getString(0) != null) return row.getString(0);
            } catch (RuntimeException error) {
                Log.w("DerekChat", "No name: " + error);
            }
        }
        String last = uri.getLastPathSegment();
        return last == null ? "file" : last;
    }

    private void save(Uri place) {
        int id = saving;
        String path = toSave;
        if (place == null) {  // changed your mind
            done(id, "\"\"");
            return;
        }
        Core.inBackground(() -> {
            byte[] data = Core.media(this, path);
            try (OutputStream to = getContentResolver().openOutputStream(place, "wt")) {
                if (data == null || to == null) throw new IOException("Nothing to save");
                to.write(data);
                done(id, "null");
            } catch (IOException | RuntimeException error) {
                Log.w("DerekChat", "Couldn't save: " + error);
                done(id, "\"Couldn't save it to that location\"");
            }
        });
    }

    // What the page can ask for, see host.js. These run in a thread of the page's own

    private class Phone {
        @JavascriptInterface
        public void run(int id, String name, String arguments) {
            Core.run(MainActivity.this, name, arguments, json -> done(id, json));
        }

        @JavascriptInterface
        public void pick(int id, String kind) {
            runOnUiThread(() -> {
                picking = id;
                try {
                    if (kind.equals("files")) files.launch(new String[] {"*/*"});
                    else if (kind.equals("one photo")) onePhoto.launch(new PickVisualMediaRequest.Builder().setMediaType(ActivityResultContracts.PickVisualMedia.ImageOnly.INSTANCE).build());
                    else photos.launch(new PickVisualMediaRequest.Builder().setMediaType(ActivityResultContracts.PickVisualMedia.ImageAndVideo.INSTANCE).build());
                } catch (RuntimeException error) {  // there's no app for it
                    Log.w("DerekChat", "Couldn't pick: " + error);
                    done(id, "[{\"error\": \"There's no app on this phone for that\"}]");
                }
            });
        }

        @JavascriptInterface
        public void save(int id, String path, String name) {
            runOnUiThread(() -> {
                saving = id;
                toSave = path;
                String ending = name.substring(name.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT), type = android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(ending);
                try {
                    saver.launch(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(type == null ? "application/octet-stream" : type).putExtra(Intent.EXTRA_TITLE, name));
                } catch (RuntimeException error) {
                    done(id, "\"There's no app on this phone for that\"");
                }
            });
        }

        /** Answers with whether it's allowed, after asking you if it has to. */
        @JavascriptInterface
        public void permission(int id, String kind) {
            String name = kind.equals("camera") ? Manifest.permission.CAMERA : kind.equals("microphone") ? Manifest.permission.RECORD_AUDIO : "android.permission.POST_NOTIFICATIONS";
            runOnUiThread(() -> {
                if (has(name) || kind.equals("notifications") && Build.VERSION.SDK_INT < 33) {
                    done(id, "true");
                    return;
                }
                permissions.add(id);
                permission.launch(name);
            });
        }

        @JavascriptInterface
        public void notify(String json) {
            Core.inBackground(() -> {
                try {
                    JSONObject news = new JSONObject(json);
                    Notifications.show(MainActivity.this, news, news.optBoolean("call"));
                } catch (JSONException | RuntimeException error) {
                    Log.w("DerekChat", "Couldn't notify: " + error);
                }
            });
        }

        @JavascriptInterface
        public void forget(String chat) {
            Notifications.forget(MainActivity.this, chat);
        }

        @JavascriptInterface
        public void copy(String text, boolean secret) {
            ClipData clip = ClipData.newPlainText("Derek Chat", text);
            if (secret) {  // so Android doesn't show it on the screen
                PersistableBundle extras = new PersistableBundle();
                extras.putBoolean("android.content.extra.IS_SENSITIVE", true);
                clip.getDescription().setExtras(extras);
            }
            runOnUiThread(() -> getSystemService(ClipboardManager.class).setPrimaryClip(clip));
        }

        /** What a QR code says, or "". pixels has the brightness of each one. */
        @JavascriptInterface
        public String readCode(String pixels, int width, int height) {
            try {
                byte[] data = Base64.decode(pixels, Base64.DEFAULT);
                PlanarYUVLuminanceSource picture = new PlanarYUVLuminanceSource(data, width, height, 0, 0, width, height, false);
                return new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(picture)), Collections.singletonMap(DecodeHintType.TRY_HARDER, true)).getText();
            } catch (ReaderException | RuntimeException error) {
                return "";
            }
        }

        @JavascriptInterface
        public void forgetAll() {
            Notifications.forgetAll(MainActivity.this);
        }

        /** Answers with how the server can wake this phone up, or null. */
        @JavascriptInterface
        public void pushToken(int id) {
            Push.token(MainActivity.this, token -> done(id, token == null ? "null" : JSONObject.quote(token)));
        }

        /** Keeps a call going while you use another app. */
        @JavascriptInterface
        public void inCall(boolean on, boolean camera) {
            runOnUiThread(() -> {
                inCall = on;
                busy = visible || inCall;
                Running.update(MainActivity.this, on, camera);
            });
        }

        /** Keeps screenshots and the list of recent apps from showing a key. */
        @JavascriptInterface
        public void secret(boolean on) {
            runOnUiThread(() -> {
                if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
                else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
            });
        }

        @JavascriptInterface
        public void fullScreen(boolean on) {
            runOnUiThread(() -> {
                full = on;
                WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(getWindow(), frame);
                bars.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                if (on) {
                    bars.hide(WindowInsetsCompat.Type.systemBars());
                    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                } else {
                    bars.show(WindowInsetsCompat.Type.systemBars());
                    getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                }
                ViewCompat.requestApplyInsets(frame);
            });
        }

        @JavascriptInterface
        public String assets() {
            try {
                return names("desktop");
            } catch (IOException error) {
                return "[]";
            }
        }

        /** The page has started. */
        @JavascriptInterface
        public void ready() {
            runOnUiThread(() -> {
                ready = true;
                openChat();
            });
        }

        @JavascriptInterface
        public void quit() {
            runOnUiThread(() -> {
                Running.update(MainActivity.this, false, false);
                finishAndRemoveTask();
            });
        }
    }

    // Coming and going

    private void openChat() {
        if (ready && toOpen != null) {
            web.evaluateJavascript("hostOpen(" + JSONObject.quote(toOpen) + ")", null);
            toOpen = null;
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (intent.getStringExtra("chat") != null) toOpen = intent.getStringExtra("chat");
        openChat();
    }

    @Override
    protected void onStart() {
        super.onStart();
        busy = visible = true;
        if (ready) web.evaluateJavascript("hostVisible(true)", null);
    }

    @Override
    protected void onStop() {
        visible = false;
        busy = inCall;
        if (ready) web.evaluateJavascript("hostVisible(false)", null);
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        busy = false;
        Running.update(this, false, false);
        frame.removeView(web);
        web.destroy();
        super.onDestroy();
    }
}
