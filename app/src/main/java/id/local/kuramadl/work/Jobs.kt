package id.local.kuramadl.work

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.workDataOf
import java.util.concurrent.TimeUnit

/**
 * Penjadwal pekerjaan. Nama unik menggantikan lock file `fcntl` di CLI:
 * satu unduhan dan satu pemeriksaan langganan pada satu waktu.
 */
object Jobs {

    const val DOWNLOAD = "download-episodes"
    const val RETRY = "retry-failed-queue"
    const val WATCH = "watch-subscriptions"
    const val WATCH_NOW = "watch-subscriptions-now"
    const val TELEGRAM = "telegram-poll"

    private val networkOnly = Constraints.Builder()
        .setRequiredNetworkType(NetworkType.CONNECTED)
        .build()

    fun enqueueDownload(context: Context, requestJson: String, session: Long) {
        val request = OneTimeWorkRequestBuilder<DownloadWorker>()
            .setInputData(
                workDataOf(
                    DownloadWorker.KEY_REQUEST to requestJson,
                    DownloadWorker.KEY_SESSION to session,
                )
            )
            .setConstraints(networkOnly)
            .addTag(DOWNLOAD)
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(
            DOWNLOAD,
            ExistingWorkPolicy.REPLACE,
            request,
        )
    }

    /** Coba ulang semua item antrean gagal (manual, tanpa backoff). */
    fun enqueueRetry(context: Context) {
        val request = OneTimeWorkRequestBuilder<DownloadWorker>()
            .setInputData(
                workDataOf(DownloadWorker.KEY_MODE to DownloadWorker.MODE_RETRY)
            )
            .setConstraints(networkOnly)
            .addTag(RETRY)
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(
            RETRY,
            ExistingWorkPolicy.REPLACE,
            request,
        )
    }

    /** Pengganti `--watch`: pemeriksaan berkala, minimal 15 menit. */
    fun scheduleWatch(context: Context) {
        val request = PeriodicWorkRequestBuilder<WatchWorker>(15, TimeUnit.MINUTES)
            .setConstraints(networkOnly)
            .build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(
            WATCH,
            ExistingPeriodicWorkPolicy.KEEP,
            request,
        )
    }

    /** Pemeriksaan langganan sekali jalan, dipicu bot atau pengguna. */
    fun enqueueWatchNow(context: Context) {
        val request = OneTimeWorkRequestBuilder<WatchWorker>()
            .setConstraints(networkOnly)
            .addTag(WATCH_NOW)
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(
            WATCH_NOW,
            ExistingWorkPolicy.KEEP,
            request,
        )
    }

    /**
     * Mulai polling bot. `KEEP` mencegah rantai ganda saat aplikasi dibuka
     * berulang kali; worker meneruskan rantainya sendiri setelah selesai.
     */
    fun scheduleTelegram(context: Context) {
        val request = OneTimeWorkRequestBuilder<TelegramWorker>()
            .setConstraints(networkOnly)
            .addTag(TELEGRAM)
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(
            TELEGRAM,
            ExistingWorkPolicy.KEEP,
            request,
        )
    }

    /** Lanjutkan polling dari dalam worker (append agar tidak memotong diri). */
    fun continueTelegram(context: Context, delaySeconds: Long = 0L) {
        val builder = OneTimeWorkRequestBuilder<TelegramWorker>()
            .setConstraints(networkOnly)
            .addTag(TELEGRAM)
        if (delaySeconds > 0) {
            builder.setInitialDelay(delaySeconds, TimeUnit.SECONDS)
        }
        WorkManager.getInstance(context).enqueueUniqueWork(
            TELEGRAM,
            ExistingWorkPolicy.APPEND_OR_REPLACE,
            builder.build(),
        )
    }

    fun cancelTelegram(context: Context) {
        WorkManager.getInstance(context).cancelUniqueWork(TELEGRAM)
    }

    fun cancelDownload(context: Context) {
        WorkManager.getInstance(context).cancelUniqueWork(DOWNLOAD)
    }
}
