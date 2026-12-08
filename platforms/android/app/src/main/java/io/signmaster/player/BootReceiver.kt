package io.signmaster.player

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Starts the player after the device boots, and again after it has updated itself. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        context.startActivity(Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}

/** Device admin receiver: lets the player turn the screen off, and reboot when set as device owner. */
class AdminReceiver : android.app.admin.DeviceAdminReceiver()
