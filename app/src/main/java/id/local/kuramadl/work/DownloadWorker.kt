package id.local.kuramadl.work

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.ForegroundInfo
import androidx.work.WorkerParameters
import id.local.kuramadl.download.DownloadCenter
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.notify.Notifications
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * Menjalankan satu pekerjaan unduhan di foreground (`dataSync`) supaya
 * tetap hidup saat layar mati atau aplikasi ditinggalkan.
 *
 * Mode retry memakai worker yang sama untuk mencoba ulang antrean gagal.
 * `CoroutineWorker.onStopped()` bersifat final, jadi pembatalan ditangani
 * di blok `catch`: pemanggilan Python yang sedang berjalan tidak bisa
 * di-interrupt dari Kotlin, sehingga engine diminta berhenti lewat stop
 * event yang diperiksa di setiap chunk.
 */
class DownloadWorker(
    context: Context,
    params: WorkerParameters,
) : CoroutineWorker(context, params) {

    private val mode = params.inputData.getString(KEY_MODE) ?: MODE_DOWNLOAD
    private val session = params.inputData.getLong(KEY_SESSION, 0L)

    override suspend fun doWork(): Result {
        val request = inputData.getString(KEY_REQUEST)
        if (mode == MODE_DOWNLOAD && request == null) return Result.failure()

        val bridge = EngineBridge.get(applicationContext)
        val center = DownloadCenter.get(applicationContext)
        Notifications.ensure(applicationContext)

        setForeground(
            ForegroundInfo(
                Notifications.ID_PROGRESS,
                Notifications.progress(
                    applicationContext,
                    "Kurama DL",
                    if (mode == MODE_RETRY) {
                        "Mencoba ulang antrean…"
                    } else {
                        "Menyiapkan unduhan…"
                    },
                    null,
                ),
            )
        )

        var lastUpdate = 0L
        val handler: (String) -> Unit = { json ->
            if (mode == MODE_DOWNLOAD) center.onEvent(json, session)
            val event = runCatching { JSONObject(json) }.getOrNull()
            when (event?.optString("type")) {
                "progress" -> {
                    val now = System.currentTimeMillis()
                    if (now - lastUpdate >= 1500) {
                        lastUpdate = now
                        val label = event.optString("label").ifBlank {
                            if (mode == MODE_RETRY) "Mencoba ulang…" else "Mengunduh…"
                        }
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
            val response = withContext(Dispatchers.IO) {
                if (mode == MODE_RETRY) {
                    bridge.retryFailed()
                } else {
                    bridge.runDownload(request!!)
                }
            }
            val payload = runCatching { JSONObject(response) }.getOrNull()
            val errorText = payload?.optString("error").orEmpty()
            // Jeda -> Lanjutkan bisa membuat worker baru start sebelum worker
            // lama benar-benar berhenti. Engine menolak dengan pesan ini;
            // biarkan WorkManager mencoba lagi, jangan tandai gagal.
            val busy = payload != null && !payload.optBoolean("ok") &&
                errorText.contains("Pekerjaan lain masih berjalan", ignoreCase = true)
            if (busy) return Result.retry()

            if (mode == MODE_DOWNLOAD) center.finish(response, session)

            if (payload == null || !payload.optBoolean("ok")) {
                val message = payload?.optString("error").orEmpty().ifBlank {
                    if (mode == MODE_RETRY) {
                        "Antrean gagal dicoba ulang."
                    } else {
                        "Unduhan gagal dijalankan."
                    }
                }
                Notifications.post(
                    applicationContext,
                    if (mode == MODE_RETRY) "Coba ulang gagal" else "Unduhan gagal",
                    message,
                )
                Result.failure()
            } else {
                val data = payload.optJSONObject("data")
                if (mode == MODE_RETRY) {
                    val success = data?.optInt("success") ?: 0
                    val failed = data?.optInt("failed") ?: 0
                    Notifications.post(
                        applicationContext,
                        "Antrean selesai",
                        "$success berhasil, $failed masih gagal.",
                    )
                } else {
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
                }
                Result.success()
            }
        } catch (error: Throwable) {
            if (isStopped || error is CancellationException) {
                if (mode == MODE_DOWNLOAD) {
                    // Worker lama bisa berhenti setelah Jeda -> Lanjutkan
                    // membuat sesi baru. Jangan kirim stop untuk sesi yang
                    // sudah diganti, kalau tidak unduhan baru ikut berhenti.
                    if (center.isCurrentSession(session)) {
                        runCatching { bridge.stop() }
                    }
                    center.onStoppedBySystem(session)
                }
                return Result.failure()
            }
            val detail = buildString {
                append(error.javaClass.name)
                append(": ")
                append(error.message ?: "tanpa pesan")
                error.stackTrace.firstOrNull()?.let {
                    append(" @ ")
                    append(it)
                }
            }
            runCatching { bridge.logClient(detail) }
            Notifications.post(
                applicationContext,
                if (mode == MODE_RETRY) "Coba ulang gagal" else "Unduhan gagal",
                error.message ?: error.javaClass.simpleName,
            )
            if (mode == MODE_DOWNLOAD) {
                center.finish(
                    JSONObject()
                        .put("ok", false)
                        .put("error", detail)
                        .toString(),
                    session,
                )
            }
            Result.failure()
        } finally {
            bridge.removeListener(handler)
        }
    }

    companion object {
        const val KEY_REQUEST = "request"
        const val KEY_MODE = "mode"
        const val KEY_SESSION = "session"
        const val MODE_DOWNLOAD = "download"
        const val MODE_RETRY = "retry"
    }
}
