package io.signmaster.player

import android.app.Activity
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.media.AudioManager
import android.net.wifi.WifiManager
import android.os.Build
import android.os.PowerManager
import android.os.StatFs
import android.provider.Settings
import android.util.Base64
import android.webkit.JavascriptInterface
import android.webkit.WebView
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.SocketTimeoutException
import kotlin.concurrent.thread

/**
 * Methods called from JavaScript. Long-running calls take a callback id and answer through
 * window.__smResolve(id, json). Capabilities are reported honestly: reboot and screen-off need the app
 * to be device owner or device admin (see docs/install/android.md).
 */
class SignmasterBridge(private val activity: Activity, private val web: WebView) {
    private val dpm = activity.getSystemService(Context.DEVICE_POLICY_SERVICE) as DevicePolicyManager
    private val admin = ComponentName(activity, AdminReceiver::class.java)
    private val audio = activity.getSystemService(Context.AUDIO_SERVICE) as AudioManager

    private fun resolve(id: String, json: String) {
        activity.runOnUiThread { web.evaluateJavascript("window.__smResolve(${JSONObject.quote(id)}, $json)", null) }
    }

    @JavascriptInterface fun deviceInfo(): String = JSONObject()
        .put("uid", Settings.Secure.getString(activity.contentResolver, Settings.Secure.ANDROID_ID))
        .put("model", "${Build.MANUFACTURER} ${Build.MODEL}")
        .put("os_version", "Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})")
        .toString()

    @JavascriptInterface fun capabilities(): String = JSONObject()
        .put("native_wrapper", "android")
        .put("device_owner", dpm.isDeviceOwnerApp(activity.packageName))
        .put("device_admin", dpm.isAdminActive(admin))
        .put("reboot", Build.VERSION.SDK_INT >= 24 && dpm.isDeviceOwnerApp(activity.packageName))
        .put("display_power_control", dpm.isAdminActive(admin))
        .put("screenshot", true)
        .put("audio_output_control", "mute-only")
        .put("shell_version", BuildConfig.VERSION_NAME)
        .put("arch", Build.SUPPORTED_ABIS.firstOrNull() ?: "")
        .put("updater", if (AppUpdater.supported()) "apk" else JSONObject.NULL)
        .toString()

    /** Downloads, verifies and installs a new APK (direct build only); see AppUpdater. */
    @JavascriptInterface fun updateApp(id: String, url: String, sha256: String, version: String) {
        thread { resolve(id, AppUpdater.apply(activity, url, sha256, version).toString()) }
    }

    @JavascriptInterface fun storage(): String {
        val s = StatFs(activity.filesDir.absolutePath)
        return JSONObject().put("total", s.totalBytes).put("free", s.availableBytes).toString()
    }

    @JavascriptInterface fun displayResolution(): String {
        val m = activity.resources.displayMetrics
        return JSONObject().put("width", m.widthPixels).put("height", m.heightPixels).toString()
    }

    /** Off: lock the screen (device admin). On: wake it with a short wake lock. */
    @JavascriptInterface fun setDisplayPower(on: Boolean): String {
        if (!on) {
            if (!dpm.isAdminActive(admin)) return "unsupported"
            dpm.lockNow(); return "requested"
        }
        val pm = activity.getSystemService(Context.POWER_SERVICE) as PowerManager
        @Suppress("DEPRECATION")
        pm.newWakeLock(PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP, "signmaster:wake").acquire(3000)
        return "requested"
    }

    /** "true"/"false" changes launch-on-boot, "" reads it. BootReceiver checks the same preference. */
    @JavascriptInterface fun setAutostart(on: String): String {
        val prefs = activity.getSharedPreferences(BootReceiver.PREFS, Context.MODE_PRIVATE)
        if (on == "true" || on == "false") prefs.edit().putBoolean(BootReceiver.KEY_AUTOSTART, on == "true").apply()
        val v = prefs.getBoolean(BootReceiver.KEY_AUTOSTART, true)
        return JSONObject().put("requested", v).put("applied", v).put("method", "boot-receiver").toString()
    }

    @JavascriptInterface fun reboot(): Boolean {
        if (Build.VERSION.SDK_INT >= 24 && dpm.isDeviceOwnerApp(activity.packageName)) { dpm.reboot(admin); return true }
        return false
    }

    /** Captures the WebView. Hardware video layers may appear black on some devices. */
    @JavascriptInterface fun screenshot(id: String) {
        activity.runOnUiThread {
            try {
                val w = web.width.coerceAtLeast(1); val h = web.height.coerceAtLeast(1)
                val scale = 960f / w
                val bmp = Bitmap.createBitmap((w * scale).toInt(), (h * scale).toInt(), Bitmap.Config.RGB_565)
                val c = Canvas(bmp); c.scale(scale, scale); web.draw(c)
                val out = ByteArrayOutputStream(); bmp.compress(Bitmap.CompressFormat.JPEG, 70, out)
                resolve(id, JSONObject.quote("data:image/jpeg;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)))
            } catch (e: Exception) { resolve(id, "null") }
        }
    }

    /** Android routes media to the active output (usually HDMI on boxes); apps can only mute or unmute it. */
    @JavascriptInterface fun setAudioOutput(output: String): String {
        val mute = output == "none"
        audio.adjustStreamVolume(AudioManager.STREAM_MUSIC, if (mute) AudioManager.ADJUST_MUTE else AudioManager.ADJUST_UNMUTE, 0)
        return if (output == "none" || output == "auto") output else "false"
    }

    @JavascriptInterface fun setVolume(v: Double) {
        val max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, (v.coerceIn(0.0, 1.0) * max).toInt(), 0)
    }

    /** Broadcasts SIGNMASTER_DISCOVER on UDP 8089 and returns server replies. */
    @JavascriptInterface fun discover(id: String, timeoutMs: Int) {
        thread {
            val wifi = activity.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
            val lock = wifi.createMulticastLock("signmaster-discovery").apply { acquire() }
            val found = JSONArray()
            try {
                DatagramSocket().use { sock ->
                    sock.broadcast = true
                    sock.soTimeout = 300
                    val msg = "SIGNMASTER_DISCOVER".toByteArray()
                    sock.send(DatagramPacket(msg, msg.size, InetAddress.getByName("255.255.255.255"), 8089))
                    val until = System.currentTimeMillis() + timeoutMs.coerceIn(500, 10000)
                    val buf = ByteArray(2048)
                    while (System.currentTimeMillis() < until) {
                        try {
                            val p = DatagramPacket(buf, buf.size); sock.receive(p)
                            val d = JSONObject(String(p.data, 0, p.length))
                            found.put(JSONObject().put("host", p.address.hostAddress).put("port", d.optInt("port", 8080)).put("scheme", d.optString("scheme", "http")))
                        } catch (_: SocketTimeoutException) { /* keep listening */ } catch (_: Exception) { /* not ours */ }
                    }
                }
            } catch (_: Exception) { /* no network */ } finally { lock.release() }
            resolve(id, found.toString())
        }
    }
}
