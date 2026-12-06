package id.local.kuramadl.work

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import id.local.kuramadl.download.DownloadCenter
import id.local.kuramadl.engine.EngineBridge
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

/**
 * Long polling bot Telegram.
 *
 * Satu worker berjalan beberapa menit (long poll ~20 detik per putaran),
 * lalu meneruskan rantai dengan satu worker baru. Ini menghindari ribuan
 * work record dan wake-up kalau setiap poll menjadi work terpisah. Worker
 * berhenti total saat pengguna mematikan kendali bot.
 */
class TelegramWorker(
    context: Context,
    params: WorkerParameters,
) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val bridge = EngineBridge.get(applicationContext)
        val deadline = System.currentTimeMillis() + RUN_MINUTES * 60_000L

        while (!isStopped && System.currentTimeMillis() < deadline) {
            if (!pollOnce(bridge)) return Result.success()
        }

        if (!isStopped) {
            Jobs.continueTelegram(applicationContext)
        }
        return Result.success()
    }

    /** False berarti kendali bot dimatikan; true berarti lanjut polling. */
    private suspend fun pollOnce(bridge: EngineBridge): Boolean {
        val response = try {
            withContext(Dispatchers.IO) { bridge.telegramPoll(20) }
        } catch (error: Throwable) {
            runCatching {
                bridge.logClient(
                    "TelegramWorker ${error.javaClass.name}: " +
                        (error.message ?: "tanpa pesan")
                )
            }
            delay(ERROR_DELAY_MS)
            return true
        }

        val payload = runCatching { JSONObject(response) }.getOrNull()
        if (payload == null || !payload.optBoolean("ok")) {
            val message = payload?.optString("error").orEmpty()
                .ifBlank { "respons Telegram tidak valid" }
            runCatching { bridge.logClient("TelegramWorker: $message") }
            // Token salah atau Telegram menolak: jangan hammer API.
            delay(ERROR_DELAY_MS)
            return true
        }

        val data = payload.optJSONObject("data") ?: JSONObject()
        if (!data.optBoolean("enabled")) {
            return false
        }

        val actions = data.optJSONArray("actions") ?: JSONArray()
        for (index in 0 until actions.length()) {
            val action = actions.optJSONObject(index) ?: continue
            when (action.optString("type")) {
                "download" -> startDownload(bridge, action)
                "retry" -> Jobs.enqueueRetry(applicationContext)
                "cancel" -> {
                    DownloadCenter.get(applicationContext)
                        .cancel(applicationContext)
                    runCatching { bridge.stop() }
                }
                "check" -> Jobs.enqueueWatchNow(applicationContext)
            }
        }
        return true
    }

    private suspend fun startDownload(bridge: EngineBridge, action: JSONObject) {
        val request = action.optJSONObject("request")?.toString()
        if (request.isNullOrBlank()) {
            notifyOwner(bridge, "Permintaan unduhan dari bot tidak valid.")
            return
        }
        val center = DownloadCenter.get(applicationContext)
        val error = center.start(applicationContext, request)
        if (error != null) {
            notifyOwner(bridge, "Unduhan bot tidak dimulai: $error")
            return
        }
        runCatching {
            bridge.logClient("Telegram: unduhan dimulai dari bot.")
        }
    }

    private suspend fun notifyOwner(bridge: EngineBridge, message: String) {
        runCatching {
            withContext(Dispatchers.IO) { bridge.telegramNotify(message) }
        }
    }

    private companion object {
        // Sisakan ruang untuk long poll dan jeda error sebelum batas 10 menit.
        const val RUN_MINUTES = 6L
        const val ERROR_DELAY_MS = 120_000L
    }
}
