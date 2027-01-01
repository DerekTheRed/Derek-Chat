import groovy.json.JsonSlurper
import java.awt.Color
import java.awt.Image
import java.awt.image.BufferedImage
import javax.imageio.ImageIO
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// The app uses the desktop app's own code and assets, so there's only one copy of each to change. They're copied from
// client/ every time it builds
val client = rootDir.parentFile.resolve("client")
val shared = projectDir.resolve("shared")
shared.deleteRecursively()
for (folder in listOf("backend", "utils")) {
    client.resolve(folder).walkTopDown().filter { it.extension == "py" }.forEach { it.copyTo(shared.resolve("python/${it.relativeTo(client)}")) }
}
client.resolve("ui/about.py").copyTo(shared.resolve("python/ui/about.py"))
for (folder in listOf("utils", "ui")) shared.resolve("python/$folder/__init__.py").writeText("")
if (client.resolve("assets").isDirectory) client.resolve("assets").copyRecursively(shared.resolve("assets/desktop"))
else logger.warn("There's no client/assets folder, so the app won't have its fonts, sounds, icon or animation")
// ---------- the app's icon ----------
// Android icons are a background and a picture on top, which phones cut into a shape that you choose. Both are 108 units
// wide, and only the middle 72 are ever seen
val icon: BufferedImage = ImageIO.read(client.resolve("assets/icon.png").takeIf { it.exists() } ?: projectDir.resolve("default/logo.png"))

fun solid(x: Int, y: Int) = icon.getRGB(x, y) ushr 24 > 200
val corners = listOf(0 to 0, icon.width - 1 to 0, 0 to icon.height - 1, icon.width - 1 to icon.height - 1)
val filled = corners.all { (x, y) -> solid(x, y) }  // it has a background of its own, so that gets extended to the edges
val behind = if (filled) Color(icon.getRGB(0, 0)) else Color.BLACK

fun iconPicture(size: Int, seen: Double, back: Color?, color: ((Int) -> Int)? = null): BufferedImage {
    val made = BufferedImage(size, size, BufferedImage.TYPE_INT_ARGB)
    val pen = made.createGraphics()
    if (back != null) { pen.color = back; pen.fillRect(0, 0, size, size) }
    val scale = size * seen / max(icon.width, icon.height)
    val source = BufferedImage(icon.width, icon.height, BufferedImage.TYPE_INT_ARGB)
    for (y in 0 until icon.height) for (x in 0 until icon.width) source.setRGB(x, y, icon.getRGB(x, y).let { color?.invoke(it) ?: it })
    val width = (icon.width * scale).roundToInt(); val height = (icon.height * scale).roundToInt()
    pen.drawImage(source.getScaledInstance(width, height, Image.SCALE_AREA_AVERAGING), (size - width) / 2, (size - height) / 2, null)
    pen.dispose()
    return made
}

fun save(picture: BufferedImage, folder: String, name: String) =
    shared.resolve("res/$folder").apply { mkdirs() }.resolve("$name.png").let { ImageIO.write(picture, "png", it) }

/** For themed icons, which only use the shape. Without transparency, that's whatever differs from the background. */
fun shape(pixel: Int): Int {
    val c = Color(pixel, true)
    val apart = abs(c.red - behind.red) + abs(c.green - behind.green) + abs(c.blue - behind.blue)
    return (if (filled) min(255, apart) else c.alpha) shl 24 or 0xffffff
}

for ((density, scale) in mapOf("mdpi" to 1.0, "hdpi" to 1.5, "xhdpi" to 2.0, "xxhdpi" to 3.0, "xxxhdpi" to 4.0)) {
    val inside = if (filled) 72 / 108.0 else 50 / 108.0
    save(iconPicture((108 * scale).toInt(), inside, null), "mipmap-$density", "ic_launcher_foreground")
    save(iconPicture((108 * scale).toInt(), inside, null, ::shape), "mipmap-$density", "ic_launcher_monochrome")
    val plain = iconPicture((48 * scale).toInt(), if (filled) 1.0 else 0.72, behind)  // for anything that doesn't know about shapes
    save(plain, "mipmap-$density", "ic_launcher")
    save(plain, "mipmap-$density", "ic_launcher_round")
}
var texts = "<color name=\"ic_launcher_background\">#%06x</color>\n".format(behind.rgb and 0xffffff)

// ---------- notifications that arrive right away ----------
// With the file from your own Firebase project, see README.md. Without it, the app checks every 15 minutes or so
val firebase = projectDir.resolve("google-services.json")
if (firebase.exists()) {
    @Suppress("UNCHECKED_CAST")
    val found = JsonSlurper().parse(firebase) as Map<String, Any>
    val project = found["project_info"] as Map<*, *>
    val phone = (found["client"] as List<Map<*, *>>).firstOrNull {
        ((it["client_info"] as Map<*, *>)["android_client_info"] as Map<*, *>?)?.get("package_name") == "chat.derek.app"
    } ?: error("google-services.json isn't for this app. In Firebase, the Android package name has to be chat.derek.app")
    for ((name, value) in mapOf("google_app_id" to (phone["client_info"] as Map<*, *>)["mobilesdk_app_id"], "gcm_defaultSenderId" to project["project_number"],
        "project_id" to project["project_id"], "google_api_key" to ((phone["api_key"] as List<*>)[0] as Map<*, *>)["current_key"]))
        texts += "<string name=\"$name\" translatable=\"false\">$value</string>\n"
} else logger.warn("There's no google-services.json, so notifications can take 15 minutes or more. See README.md")
shared.resolve("res/values").mkdirs()
shared.resolve("res/values/made.xml").writeText("<resources>\n$texts</resources>\n")

val appVersion = Regex("^VERSION = \"([0-9.]+)\"", RegexOption.MULTILINE).find(client.resolve("backend/state.py").readText())!!.groupValues[1]

android {
    namespace = "chat.derek.app"
    compileSdk = 36
    defaultConfig {
        applicationId = "chat.derek.app"
        minSdk = 26
        targetSdk = 35
        versionName = appVersion
        versionCode = appVersion.split(".").map { it.toInt() }.let { it[0] * 10000 + it.getOrElse(1) { 0 } * 100 + it.getOrElse(2) { 0 } }
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }  // phones, and the emulator
    }
    signingConfigs {
        // Updates have to be signed with the same key, or phones refuse to install them
        create("own") {
            storeFile = file("signing.jks")
            storePassword = "derek-chat"
            keyAlias = "derek-chat"
            keyPassword = "derek-chat"
        }
    }
    buildTypes {
        getByName("debug") { signingConfig = signingConfigs.getByName("own") }
        getByName("release") {
            signingConfig = signingConfigs.getByName("own")
            isMinifyEnabled = false
        }
    }
    sourceSets.getByName("main") {
        assets.srcDir("shared/assets")
        res.srcDir("shared/res")
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    lint { checkReleaseBuilds = false }
}

chaquopy {
    defaultConfig {
        version = "3.13"  // this computer needs the same one to build it
        pip {
            install("cryptography==42.0.8")  // the newest one there is for Android
            install("pygments")  // colors for more kinds of code
        }
    }
    sourceSets.getByName("main") { srcDir("shared/python") }
}

dependencies {
    implementation("androidx.activity:activity:1.10.1")
    implementation("androidx.core:core:1.16.0")
    implementation("androidx.work:work-runtime:2.10.0")  // checks for messages now and then
    implementation("com.google.firebase:firebase-messaging:24.1.0")  // lets the server wake the app up
    implementation("com.google.zxing:core:3.5.3")  // reads QR codes
}
