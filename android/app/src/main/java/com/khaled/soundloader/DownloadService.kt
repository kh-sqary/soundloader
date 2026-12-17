package com.khaled.soundloader

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import org.json.JSONObject

/** خدمة في المقدمة عشان التنزيل يكمّل لو قفلت الشاشة أو خرجت من التطبيق، ومعاها إشعار بالتقدم. */
class DownloadService : Service() {
    private val CH = "downloads"
    private val ID = 42
    private var total = 0
    private var finished = 0
    private var currentPct = 0
    private var lastUpdate = 0L

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CH, getString(R.string.channel_name), NotificationManager.IMPORTANCE_LOW))
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val n = build("بيجهّز التنزيل…", 0, 0, true)
        if (Build.VERSION.SDK_INT >= 29) startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        else startForeground(ID, n)
        total = Backend.dlTotal
        Backend.listener = { e -> onEvent(e) }
        if (Backend.busy != "download") stopSelf()
        return START_NOT_STICKY
    }

    private fun onEvent(e: JSONObject) {
        val nm = getSystemService(NotificationManager::class.java)
        when (e.optString("type")) {
            "dl_start" -> { total = e.optInt("total"); finished = 0; update(nm, true) }
            "progress" -> { currentPct = e.optInt("pct"); update(nm, false) }
            "track_state" -> {
                if (e.optString("state") in setOf("done", "failed", "skipped", "cancelled")) { finished++; currentPct = 0; update(nm, true) }
            }
            "all_done" -> {
                Backend.listener = null
                val done = e.optInt("done") + e.optInt("skipped")
                val failed = e.optInt("failed")
                stopForeground(STOP_FOREGROUND_DETACH)
                val msg = if (failed > 0) "اتنزّل $done تراك — $failed فشل" else "تم تنزيل $done تراك 🎉"
                nm.notify(ID + 1, build(msg, 0, 0, false, ongoing = false, text = "في فولدر Music/SoundLoader"))
                nm.cancel(ID)
                stopSelf()
            }
        }
    }

    private fun update(nm: NotificationManager, force: Boolean) {
        val now = System.currentTimeMillis()
        if (!force && now - lastUpdate < 700) return
        lastUpdate = now
        val overall = if (total > 0) ((finished * 100 + currentPct) / total).coerceIn(0, 100) else 0
        nm.notify(ID, build("بينزّل… $finished من $total", overall, 100, total == 0))
    }

    private fun build(title: String, progress: Int, max: Int, indeterminate: Boolean,
                      ongoing: Boolean = true, text: String? = null): Notification {
        val pi = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE)
        val b = Notification.Builder(this, CH)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle(title)
            .setContentIntent(pi)
            .setOngoing(ongoing)
            .setOnlyAlertOnce(true)
        if (text != null) b.setContentText(text)
        if (ongoing) b.setProgress(max, progress, indeterminate)
        else b.setSmallIcon(android.R.drawable.stat_sys_download_done).setAutoCancel(true)
        return b.build()
    }

    override fun onDestroy() {
        if (Backend.listener != null && Backend.busy != "download") Backend.listener = null
        super.onDestroy()
    }
}
