package id.local.kuramadl.download

import android.content.Context
import android.os.SystemClock
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.work.Jobs
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import org.json.JSONObject

/**
 * State unduhan yang dipakai bersama oleh DownloadWorker dan layar Compose.
 *
 * WorkManager tetap pemilik pekerjaan; kelas ini hanya menyimpan permintaan
 * terakhir supaya "Jeda" bisa dilanjutkan (file .part/.state tetap dipakai
 * engine) dan meneruskan event progres ke UI.
 */
class DownloadCenter private constructor(context: Context) {

    enum class State {
        IDLE,
        QUEUED,
        RUNNING,
        PAUSED,
        COMPLETED,
        FAILED,
        CANCELLED,
    }

    data class Snapshot(
        val state: State = State.IDLE,
        val title: String = "",
        val requestJson: String? = null,
        /** Nomor sesi; event dari worker lama diabaikan. */
        val session: Long = 0L,
        val totalEpisodes: Int = 0,
        val doneEpisodes: Int = 0,
        val failedEpisodes: Int = 0,
        val episode: Int? = null,
        val episodeIndex: Int? = null,
        val label: String = "",
        val bytesDone: Long? = null,
        val bytesTotal: Long? = null,
        val percent: Float? = null,
        val speedBps: Long? = null,
        val etaSeconds: Long? = null,
        val mirror: String? = null,
        val message: String? = null,
    )

    private val appContext = context.applicationContext
    private val prefs = appContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private val _state = MutableStateFlow(load())
    val state: StateFlow<Snapshot> = _state

    private var sampleBytes = -1L
    private var sampleAt = 0L
    private var smoothSpeed = 0.0

    /**
     * Minta engine berhenti di antara chunk. WorkManager saja tidak cukup:
     * pemanggilan Python yang sedang berjalan tidak bisa di-interrupt dari
     * Kotlin, sedangkan stop event membuat unduhan berhenti cepat dan
     * menyisakan `.part` untuk dilanjutkan.
     */
    private fun requestEngineStop() {
        Thread {
            runCatching { EngineBridge.get(appContext).stop() }
        }.apply { isDaemon = true }.start()
    }

    /** Null berarti pekerjaan diterima; selain itu pesan untuk layar. */
    @Synchronized
    fun start(context: Context, requestJson: String): String? {
        val current = _state.value
        if (current.state == State.QUEUED || current.state == State.RUNNING ||
            current.state == State.PAUSED
        ) {
            return "Masih ada unduhan aktif atau dijeda. Selesaikan atau " +
                "batalkan dulu."
        }
        val request = runCatching { JSONObject(requestJson) }.getOrNull()
            ?: return "Permintaan unduhan tidak valid."
        val direct = request.has("direct") || request.has("direct_url")
        val title = request.optString("title").ifBlank {
            if (direct) "Unduhan langsung" else "Unduhan anime"
        }
        val total = request.optJSONArray("episodes")?.length()
            ?: if (direct) 1 else 0

        resetSamples()
        val session = nextSession()
        val next = Snapshot(
            state = State.QUEUED,
            title = title,
            requestJson = requestJson,
            session = session,
            totalEpisodes = total,
            message = "Menunggu antrean…",
        )
        update(next)
        Jobs.enqueueDownload(context, requestJson, session)
        return null
    }

    @Synchronized
    fun pause(context: Context) {
        val current = _state.value
        if (current.state != State.QUEUED && current.state != State.RUNNING) return
        // State diubah dulu supaya event yang masih datang tidak menimpa
        // status "dijeda" saat WorkManager membatalkan worker.
        update(
            current.copy(
                state = State.PAUSED,
                speedBps = null,
                etaSeconds = null,
                message = "Dijeda. Tekan Lanjutkan untuk meneruskan.",
            )
        )
        Jobs.cancelDownload(context)
        requestEngineStop()
    }

    @Synchronized
    fun resume(context: Context) {
        val current = _state.value
        val request = prefs.getString(KEY_REQUEST, null)
        if (request.isNullOrBlank()) {
            update(current.copy(message = "Tidak ada unduhan yang bisa dilanjutkan."))
            return
        }
        resetSamples()
        val session = nextSession()
        update(
            current.copy(
                state = State.QUEUED,
                requestJson = request,
                session = session,
                speedBps = null,
                etaSeconds = null,
                message = "Melanjutkan unduhan…",
            )
        )
        Jobs.enqueueDownload(context, request, session)
    }

    @Synchronized
    fun cancel(context: Context) {
        val current = _state.value
        Jobs.cancelDownload(context)
        requestEngineStop()
        prefs.edit().remove(KEY_REQUEST).apply()
        resetSamples()
        update(
            current.copy(
                state = State.CANCELLED,
                requestJson = null,
                speedBps = null,
                etaSeconds = null,
                message = "Unduhan dibatalkan. Sisa .part tetap bisa dilanjutkan " +
                    "dengan memulai ulang dari menu Cari.",
            )
        )
    }

    /** Dipanggil DownloadWorker untuk setiap event JSON dari engine. */
    @Synchronized
    fun onEvent(json: String, session: Long) {
        val current = _state.value
        if (session != current.session) return
        if (current.state != State.QUEUED && current.state != State.RUNNING) return
        val event = runCatching { JSONObject(json) }.getOrNull() ?: return

        when (event.optString("type")) {
            "progress" -> onProgress(current, event)
            "log" -> onLog(current, event.optString("message"))
        }
    }

    @Synchronized
    fun finish(responseJson: String, session: Long) {
        val current = _state.value
        if (session != current.session) return
        if (current.state == State.PAUSED || current.state == State.CANCELLED) return

        val payload = runCatching { JSONObject(responseJson) }.getOrNull()
        if (payload == null || !payload.optBoolean("ok")) {
            val message = payload?.optString("error").orEmpty().ifBlank {
                "Unduhan gagal dijalankan."
            }
            update(
                current.copy(
                    state = State.FAILED,
                    speedBps = null,
                    etaSeconds = null,
                    message = message,
                )
            )
            return
        }

        val data = payload.optJSONObject("data")
        val done = data?.optInt("done") ?: 0
        val failed = data?.optInt("failed") ?: 0
        val cancelled = data?.optBoolean("cancelled") ?: false
        val reason = data?.optString("reason").orEmpty()

        val next = current.copy(
            state = when {
                cancelled -> State.CANCELLED
                done == 0 && failed > 0 -> State.FAILED
                else -> State.COMPLETED
            },
            doneEpisodes = done,
            failedEpisodes = failed,
            speedBps = null,
            etaSeconds = null,
            percent = when {
                cancelled -> current.percent
                done == 0 && failed > 0 -> null
                else -> 100f
            },
            message = when {
                cancelled -> "Dibatalkan" +
                    reason.takeIf { it.isNotBlank() }?.let { ": $it" }.orEmpty()
                failed > 0 -> "$done selesai, $failed gagal. Cek Antrean gagal."
                current.totalEpisodes > 1 -> "$done episode selesai."
                else -> "Unduhan selesai."
            },
        )
        update(next)
    }

    /** True kalau worker ini masih mewakili sesi yang tampil di layar. */
    @Synchronized
    fun isCurrentSession(session: Long): Boolean = _state.value.session == session

    /** Worker berhenti karena sistem, bukan karena tombol Jeda. */
    @Synchronized
    fun onStoppedBySystem(session: Long) {
        val current = _state.value
        if (session != current.session) return
        if (current.state != State.QUEUED && current.state != State.RUNNING) return
        update(
            current.copy(
                state = State.PAUSED,
                speedBps = null,
                etaSeconds = null,
                message = "Dihentikan sistem. Tekan Lanjutkan untuk meneruskan.",
            )
        )
    }

    private fun onProgress(current: Snapshot, event: JSONObject) {
        val done = event.longOrNull("done")
        val total = event.longOrNull("total")
        val now = SystemClock.elapsedRealtime()

        if (done != null && done >= 0) {
            if (sampleAt > 0 && done >= sampleBytes) {
                val delta = done - sampleBytes
                val seconds = (now - sampleAt) / 1000.0
                if (seconds >= 0.2 && delta > 0) {
                    val instant = delta / seconds
                    smoothSpeed = if (smoothSpeed <= 0) {
                        instant
                    } else {
                        smoothSpeed * 0.65 + instant * 0.35
                    }
                    sampleBytes = done
                    sampleAt = now
                }
            } else {
                sampleBytes = done
                sampleAt = now
                smoothSpeed = 0.0
            }
        }

        val speed = smoothSpeed.takeIf { it > 0 }?.toLong()
        val eta = if (speed != null && speed > 0 && total != null && total > (done ?: 0)) {
            ((total - (done ?: 0)) / speed).coerceAtLeast(1)
        } else {
            null
        }
        val percent = event.floatOrNull("percent")
            ?: if (done != null && total != null && total > 0) {
                (done * 100.0 / total).toFloat()
            } else {
                null
            }

        update(
            current.copy(
                state = State.RUNNING,
                label = event.optString("label").ifBlank { current.label },
                bytesDone = done ?: current.bytesDone,
                bytesTotal = total ?: current.bytesTotal,
                percent = percent,
                speedBps = speed ?: current.speedBps,
                etaSeconds = eta,
            )
        )
    }

    private fun onLog(current: Snapshot, message: String) {
        if (message.isBlank()) return
        var next = current

        episodeRegex.find(message)?.let { match ->
            next = next.copy(
                episode = match.groupValues[1].toIntOrNull(),
                episodeIndex = match.groupValues[2].toIntOrNull(),
                totalEpisodes = match.groupValues[3].toIntOrNull()
                    ?: next.totalEpisodes,
                bytesDone = null,
                bytesTotal = null,
                percent = null,
                speedBps = null,
                etaSeconds = null,
                mirror = null,
            )
        }
        mirrorRegex.find(message)?.let { match ->
            val quality = match.groupValues[2].trim()
            next = next.copy(
                mirror = listOf(match.groupValues[1], quality)
                    .filter { it.isNotBlank() }
                    .joinToString(" · "),
            )
        }
        sourceRegex.find(message)?.let { match ->
            if (next.mirror.isNullOrBlank()) {
                next = next.copy(mirror = match.groupValues[1].trim())
            }
        }
        summaryRegex.find(message)?.let { match ->
            next = next.copy(
                doneEpisodes = match.groupValues[1].toIntOrNull()
                    ?: next.doneEpisodes,
                failedEpisodes = match.groupValues[2].toIntOrNull()
                    ?: next.failedEpisodes,
            )
        }
        if (next != current) update(next)
    }

    private fun resetSamples() {
        sampleBytes = -1L
        sampleAt = 0L
        smoothSpeed = 0.0
    }

    private fun nextSession(): Long = prefs.getLong(KEY_SESSION, 0L) + 1

    private fun update(next: Snapshot) {
        _state.value = next
        prefs.edit()
            .putString(KEY_STATE, next.state.name)
            .putString(KEY_TITLE, next.title)
            .putString(KEY_REQUEST, next.requestJson)
            .putLong(KEY_SESSION, next.session)
            .putInt(KEY_TOTAL, next.totalEpisodes)
            .putInt(KEY_DONE, next.doneEpisodes)
            .putInt(KEY_FAILED, next.failedEpisodes)
            .putString(KEY_MESSAGE, next.message)
            .apply()
    }

    private fun load(): Snapshot {
        val request = prefs.getString(KEY_REQUEST, null)
        var state = runCatching {
            State.valueOf(prefs.getString(KEY_STATE, null) ?: State.IDLE.name)
        }.getOrDefault(State.IDLE)
        if (request.isNullOrBlank() &&
            (state == State.QUEUED || state == State.RUNNING || state == State.PAUSED)
        ) {
            state = State.IDLE
        }
        val title = prefs.getString(KEY_TITLE, null).orEmpty()
        val message = prefs.getString(KEY_MESSAGE, null)
        return Snapshot(
            state = state,
            title = title,
            requestJson = request,
            session = prefs.getLong(KEY_SESSION, 0L),
            totalEpisodes = prefs.getInt(KEY_TOTAL, 0),
            doneEpisodes = prefs.getInt(KEY_DONE, 0),
            failedEpisodes = prefs.getInt(KEY_FAILED, 0),
            message = message,
        )
    }

    companion object {
        private const val PREFS = "download_center"
        private const val KEY_STATE = "state"
        private const val KEY_TITLE = "title"
        private const val KEY_REQUEST = "request"
        private const val KEY_SESSION = "session"
        private const val KEY_TOTAL = "total"
        private const val KEY_DONE = "done"
        private const val KEY_FAILED = "failed"
        private const val KEY_MESSAGE = "message"

        private val episodeRegex = Regex(
            """Episode\s+(\d+)\s+\((\d+)/(\d+)\)""",
            RegexOption.IGNORE_CASE,
        )
        private val mirrorRegex = Regex(
            """Mirror\s+\d+/\d+:\s*\[([^\]]+)]\s*(.*)""",
            RegexOption.IGNORE_CASE,
        )
        private val sourceRegex = Regex(
            """Sumber\s*:\s*(.+)$""",
            RegexOption.IGNORE_CASE,
        )
        private val summaryRegex = Regex(
            """Selesai:\s*(\d+)\s*berhasil,\s*(\d+)\s*gagal""",
            RegexOption.IGNORE_CASE,
        )

        @Volatile
        private var shared: DownloadCenter? = null

        fun get(context: Context): DownloadCenter =
            shared ?: synchronized(this) {
                shared ?: DownloadCenter(context.applicationContext)
                    .also { shared = it }
            }
    }
}

private fun JSONObject.longOrNull(key: String): Long? =
    if (has(key) && !isNull(key)) optLong(key) else null

private fun JSONObject.floatOrNull(key: String): Float? =
    if (has(key) && !isNull(key)) optDouble(key).toFloat() else null
