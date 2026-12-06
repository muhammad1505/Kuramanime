package id.local.kuramadl.work

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.ForegroundInfo
import androidx.work.WorkerParameters
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.notify.Notifications
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * Menjalankan satu pekerjaan unduhan di foreground (`dataSync`) supaya
 * tetap hidup saat layar mati atau aplikasi ditinggalkan.
 *
 * Pembatalan WorkManager diteruskan ke engine lewat `onStopped()`, karena
 * pemanggilan Python yang sedang berjalan tidak bisa di-interrupt.
 */
class DownloadWorker(
    context: Context,
    params: WorkerParameters,
) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val request = inputData.getString(KEY_REQUEST)
            ?: return Result.failure()
        val bridge = EngineBridge.get(applicationContext)
        Notifications.ensure(applicationContext)

        setForeground(
            ForegroundInfo(
                Notifications.ID_PROGRESS,
                Notifications.progress(
                    applicationContext,
                    "Kurama DL",
                    "Menyiapkan unduhan…",
                    null,
                ),
            )
        )

        var lastUpdate = 0L
        val handler: (String) -> Unit = { json ->
            val event = runCatching { JSONObject(json) }.getOrNull()
            when (event?.optString("type")) {
                "progress" -> {
                    val now = System.currentTimeMillis()
                    if (now - lastUpdate >= 1500) {
                        lastUpdate = now
                        val label = event.optString("label").ifBlank { "Mengunduh…" }
                        val percent = if (event.has("percent") && !event.isNull("percent")) {
                            event.optInt("percent")
                        } else {
                            null
                        }
                        Notifications.updateProgress(
                            applicationContext,
                            "Kurama DL",
                            label,
                            percent,
                        )
                    }
                }

                "notification" -> Notifications.post(
                    applicationContext,
                    event.optString("title").ifBlank { "Kurama DL" },
                    event.optString("message"),
                )
            }
        }

        bridge.addListener(handler)
        return try {
            val response = withContext(Dispatchers.IO) { bridge.runDownload(request) }
            val payload = runCatching { JSONObject(response) }.getOrNull()

            if (payload == null || !payload.optBoolean("ok")) {
                val message = payload?.optString("error").orEmpty().ifBlank {
                    "Unduhan gagal dijalankan."
                }
                Notifications.post(applicationContext, "Unduhan gagal", message)
                Result.failure()
            } else {
                val data = payload.optJSONObject("data")
                val done = data?.optInt("done") ?: 0
                val failed = data?.optInt("failed") ?: 0
                val cancelled = data?.optBoolean("cancelled") ?: false
                val title = when {
                    cancelled -> "Unduhan dibatalkan"
                    failed > 0 -> "Selesai dengan $failed gagal"
                    else -> "Unduhan selesai"
                }
                Notifications.post(
                    applicationContext,
                    title,
                    "$done episode tersimpan." +
                        if (failed > 0) " $failed gagal, cek antrean." else "",
                )
                Result.success()
            }
        } catch (error: Throwable) {
            Notifications.post(
                applicationContext,
                "Unduhan gagal",
                error.message ?: error.javaClass.simpleName,
            )
            Result.failure()
        } finally {
            bridge.removeListener(handler)
        }
    }

    override fun onStopped() {
        EngineBridge.get(applicationContext).stop()
        super.onStopped()
    }

    companion object {
        const val KEY_REQUEST = "request"
    }
}
