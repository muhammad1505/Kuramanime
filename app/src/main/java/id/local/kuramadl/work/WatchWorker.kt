package id.local.kuramadl.work

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import id.local.kuramadl.download.DownloadCenter
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.notify.Notifications
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * Pengganti `--watch`: memeriksa langganan tiap 15 menit dan mengunduh
 * episode baru lewat engine yang sama.
 */
class WatchWorker(
    context: Context,
    params: WorkerParameters,
) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val bridge = EngineBridge.get(applicationContext)
        Notifications.ensure(applicationContext)

        val handler: (String) -> Unit = { json ->
            val event = runCatching { JSONObject(json) }.getOrNull()
            when (event?.optString("type")) {
                "progress" -> Notifications.updateProgress(
                    applicationContext,
                    "Cek langganan",
                    event.optString("label").ifBlank { "Memeriksa…" },
                    if (event.has("percent") && !event.isNull("percent")) {
                        event.optInt("percent")
                    } else {
                        null
                    },
                )

                "notification" -> Notifications.post(
                    applicationContext,
                    event.optString("title").ifBlank { "Langganan" },
                    event.optString("message"),
                )
            }
        }

        bridge.addListener(handler)
        return try {
            val response = withContext(Dispatchers.IO) { bridge.watchSubscriptions() }
            val payload = runCatching { JSONObject(response) }.getOrNull()
            if (payload == null || !payload.optBoolean("ok")) {
                // Gagal jaringan bukan alasan menghapus jadwal berkala.
                Result.retry()
            } else {
                Result.success()
            }
        } catch (error: Throwable) {
            runCatching {
                bridge.logClient(
                    "WatchWorker ${error.javaClass.name}: " +
                        (error.message ?: "tanpa pesan")
                )
            }
            // `CoroutineWorker.onStopped()` bersifat final. Saat worker
            // dihentikan, minta engine berhenti hanya jika tidak ada
            // unduhan manual yang sedang berjalan.
            if (isStopped || error is CancellationException) {
                val state = DownloadCenter.get(applicationContext).state.value.state
                if (state != DownloadCenter.State.QUEUED &&
                    state != DownloadCenter.State.RUNNING
                ) {
                    runCatching { bridge.stop() }
                }
            }
            Result.retry()
        } finally {
            bridge.removeListener(handler)
        }
    }
}
