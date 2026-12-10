package io.signmaster.player

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Starts the player after the device boots (unless launch on startup was turned off), and always
 *  again after it has updated itself. */
class BootReceiver : BroadcastReceiver() {
    companion object {
        const val PREFS = "signmaster"
        const val KEY_AUTOSTART = "autostart"
    }

    override fun onReceive(context: Context, intent: Intent) {
        val boot = intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == "android.intent.action.LOCKED_BOOT_COMPLETED"
        if (boot && !context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(KEY_AUTOSTART, true)) return
        context.startActivity(Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}

/** Device admin receiver: lets the player turn the screen off, and reboot when set as device owner. */
class AdminReceiver : android.app.admin.DeviceAdminReceiver()
