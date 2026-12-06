package id.local.kuramadl.notify

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import androidx.core.app.NotificationCompat

/** Kanal notifikasi unduhan. Ikon memakai bawaan sistem agar tanpa aset. */
object Notifications {

    const val CHANNEL_PROGRESS = "download-progress"
    const val CHANNEL_RESULT = "download-result"

    /** ID tetap supaya progres menimpa notifikasi foreground yang sama. */
    const val ID_PROGRESS = 1001

    private var nextResultId = 2000

    fun ensure(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_PROGRESS,
                "Progres unduhan",
                NotificationManager.IMPORTANCE_LOW,
            )
        )
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_RESULT,
                "Hasil unduhan",
                NotificationManager.IMPORTANCE_DEFAULT,
            )
        )
    }

    fun progress(
        context: Context,
        title: String,
        text: String,
        percent: Int?,
    ): Notification =
        NotificationCompat.Builder(context, CHANNEL_PROGRESS)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setProgress(100, percent ?: 0, percent == null)
            .build()

    fun updateProgress(context: Context, title: String, text: String, percent: Int?) {
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        runCatching { manager.notify(ID_PROGRESS, progress(context, title, text, percent)) }
    }

    /** Notifikasi hasil (selesai/gagal) dari event engine maupun worker. */
    fun post(context: Context, title: String, text: String) {
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        val notification = NotificationCompat.Builder(context, CHANNEL_RESULT)
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setAutoCancel(true)
            .build()
        runCatching { manager.notify(nextResultId++, notification) }
    }
}
