package id.local.kuramadl.engine

import android.content.Context
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList

/**
 * Satu-satunya pintu masuk ke mesin Python.
 *
 * Pemanggilan tidak diserialkan di sisi Kotlin: `stop()` dan pembacaan
 * riwayat/log harus tetap jalan saat unduhan panjang berlangsung. Pekerjaan
 * panjang diserialkan di Python oleh `api._JOB_LOCK`; GIL menjaga state
 * global tetap aman. Pemanggil tetap wajib berada di thread latar
 * (Dispatchers.IO) karena pemanggilan pertama menyalakan interpreter.
 */
class EngineBridge private constructor(context: Context) {

    /** Objek ini yang dipanggil Python lewat callAttr("onEvent", json). */
    class Callback(private val sink: (String) -> Unit) {
        fun onEvent(json: String) = sink(json)
    }

    private val appContext = context.applicationContext

    /**
     * Penerima kejadian (log, progres, notifikasi, file) dalam bentuk JSON.
     * Bisa lebih dari satu: activity dan worker berjalan bersamaan.
     */
    private val listeners = CopyOnWriteArrayList<(String) -> Unit>()

    fun addListener(listener: (String) -> Unit) {
        listeners.addIfAbsent(listener)
    }

    fun removeListener(listener: (String) -> Unit) {
        listeners.remove(listener)
    }

    private val callback = Callback { payload ->
        for (listener in listeners) {
            runCatching { listener(payload) }
        }
    }

    private val api: PyObject by lazy {
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(appContext))
        }
        val module = Python.getInstance().getModule("engine.api")
        module.callAttr(
            "configure",
            configDir().absolutePath,
            workDir().absolutePath,
            PyObject.fromJava(callback),
        )
        module
    }

    /** Data langganan/riwayat/antrean (JSON), ikut aturan allowBackup=false. */
    fun configDir(): File = File(appContext.filesDir, "engine").apply { mkdirs() }

    /** Folder kerja unduhan; hasil akhir dipindah ke SAF pada Tahap 3. */
    fun workDir(): File = File(appContext.filesDir, "downloads").apply { mkdirs() }

    fun version(): String = call("version")

    fun search(query: String, page: Int = 1): String = call("search", query, page)

    fun animeInfo(url: String): String = call("anime_info", url)

    fun episodeLinks(url: String): String = call("episode_links", url)

    fun logs(since: Int = 0): String = call("logs", since)

    /** Tahap 5: data untuk layar UI. */
    fun subscriptions(): String = call("subscriptions")

    fun subscriptionAdd(requestJson: String): String =
        call("subscription_add", requestJson)

    fun subscriptionUpdate(requestJson: String): String =
        call("subscription_update", requestJson)

    fun subscriptionRemove(key: String): String =
        call("subscription_remove", key)

    fun history(): String = call("history")

    fun historyExport(): String = call("history_export")

    fun historyRemove(key: String): String = call("history_remove", key)

    fun historyClear(): String = call("history_clear")

    fun failedQueue(): String = call("failed_queue")

    fun failedRemove(key: String): String = call("failed_remove", key)

    fun failedClear(): String = call("failed_clear")

    fun retryFailed(): String = call("retry_failed")

    fun logTail(limit: Int = 500): String = call("log_tail", limit)

    fun logExport(): String = call("log_export")

    /** Catat error sisi Kotlin (mis. worker berhenti) ke log engine. */
    fun logClient(message: String): String = call("log_client", message)

    /** Long polling Telegram; hanya chat ID pemilik yang dilayani. */
    fun telegramPoll(timeoutSeconds: Int = 20): String =
        call("telegram_poll", timeoutSeconds)

    /** Kirim status/kesalahan aksi bot ke pemilik. */
    fun telegramNotify(message: String): String =
        call("telegram_notify", message)

    /** Validasi token + chat ID dengan pesan uji. */
    fun telegramTest(): String = call("telegram_test")

    /** Tahap 6: pengaturan, token (tanpa plaintext), dan backup/restore. */
    fun settings(): String = call("settings")

    fun saveSettings(requestJson: String): String =
        call("settings_save", requestJson)

    fun createBackup(requestJson: String = "{}"): String =
        call("backup_create", requestJson)

    fun restoreBackup(requestJson: String): String =
        call("backup_restore", requestJson)

    fun options(): String = call("options")

    /** Tahap 4: satu pekerjaan unduhan (blocking, jalankan di thread IO). */
    fun runDownload(requestJson: String): String = call("run_download", requestJson)

    /** Tahap 4: pengganti `--watch`, dipanggil WatchWorker. */
    fun watchSubscriptions(): String = call("watch_subscriptions")

    fun stop(): String = call("stop")

    fun clearStop(): String = call("clear_stop")

    private fun call(name: String, vararg args: Any?): String =
        api.callAttr(name, *args).toString()

    companion object {
        @Volatile
        private var shared: EngineBridge? = null

        fun get(context: Context): EngineBridge =
            shared ?: synchronized(this) {
                shared ?: EngineBridge(context.applicationContext).also { shared = it }
            }
    }
}
