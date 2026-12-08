package io.signmaster.player

import android.app.Activity
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Self-update for the sideloaded ("direct") APK. The server sends update_app with a URL on the
 * server and the APK's SHA-256 from the release's SHA256SUMS.txt. The APK is downloaded, checked,
 * and handed to PackageInstaller. Android also checks that it is signed with the same key as the
 * installed app. When the player is the device owner the install is silent; otherwise Android asks
 * once on screen ("Allow installs from this app" and then "Update"). The Play build leaves updates
 * to Google Play and does not include this permission.
 */
object AppUpdater {
    const val ACTION = "io.signmaster.player.UPDATE_STATUS"

    fun supported(): Boolean = BuildConfig.SELF_UPDATE

    /** Runs on a background thread; returns a JSON result for the command acknowledgement. */
    fun apply(activity: Activity, url: String, sha256: String, version: String): JSONObject {
        if (!supported()) return JSONObject().put("error", "this build is updated by Google Play")
        if (!Regex("^[0-9a-fA-F]{64}$").matches(sha256)) return JSONObject().put("error", "no valid checksum supplied")
        if (!(url.startsWith("http://") || url.startsWith("https://"))) return JSONObject().put("error", "bad update URL")
        val apk = File(activity.cacheDir, "update.apk")
        try {
            val digest = MessageDigest.getInstance("SHA-256")
            val conn = URL(url).openConnection() as HttpURLConnection
            conn.connectTimeout = 30_000
            conn.readTimeout = 120_000
            try {
                if (conn.responseCode != 200) return JSONObject().put("error", "download failed: HTTP ${conn.responseCode}")
                conn.inputStream.use { input ->
                    apk.outputStream().use { out ->
                        val buf = ByteArray(64 * 1024)
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            digest.update(buf, 0, n)
                            out.write(buf, 0, n)
                        }
                    }
                }
            } finally { conn.disconnect() }
            val got = digest.digest().joinToString("") { "%02x".format(it) }
            if (!got.equals(sha256, ignoreCase = true)) {
                apk.delete()
                return JSONObject().put("error", "checksum mismatch; update discarded")
            }
            install(activity, apk)
            return JSONObject().put("installing", version).put("method", "apk")
        } catch (e: Exception) {
            apk.delete()
            return JSONObject().put("error", e.message ?: e.toString())
        }
    }

    private fun install(activity: Activity, apk: File) {
        val installer = activity.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
        params.setAppPackageName(activity.packageName)
        if (Build.VERSION.SDK_INT >= 31) params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
        val id = installer.createSession(params)
        installer.openSession(id).use { session ->
            apk.inputStream().use { input ->
                session.openWrite("signmaster-player.apk", 0, apk.length()).use { out ->
                    input.copyTo(out)
                    session.fsync(out)
                }
            }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            val intent = Intent(activity, UpdateStatusReceiver::class.java).setAction(ACTION)
            val pending = PendingIntent.getBroadcast(activity, id, intent, flags)
            session.commit(pending.intentSender)
        }
        apk.delete()
    }
}

/** Shows Android's confirmation screen when it is needed (not device owner). */
class UpdateStatusReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT) ?: return
                confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                context.startActivity(confirm)
            }
            else -> { /* success restarts the app (MY_PACKAGE_REPLACED); failures are reported by the next heartbeat's version */ }
        }
    }
}
