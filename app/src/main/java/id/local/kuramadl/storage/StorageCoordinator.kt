package id.local.kuramadl.storage

import android.content.Context
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.File

/**
 * Menerima kejadian `{"type":"file"}` dari engine lalu menyalin berkasnya
 * (streaming) ke folder tujuan. Berkas asli tetap milik engine karena masih
 * dipakai riwayat/antrean; penghapusan sumber diurus Tahap 4.
 */
class StorageCoordinator private constructor(context: Context) {

    val prefs = StoragePrefs(context)
    val status: StateFlow<String?>

    private val appContext = context.applicationContext
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val _status = MutableStateFlow<String?>(null)
    private val workDir = File(appContext.filesDir, "downloads")

    init {
        status = _status
    }

    fun onEvent(json: String) {
        val event = runCatching { JSONObject(json) }.getOrNull() ?: return
        if (event.optString("type") != "file") return
        val path = event.optString("path")
        if (path.isBlank()) return
        scope.launch { deliver(File(path)) }
    }

    private fun deliver(source: File) {
        // Mode privat: berkas sudah berada di tempat yang benar.
        val uri = prefs.treeUri ?: return
        if (!source.isFile) return

        runCatching {
            val target = StorageTarget.Saf(appContext.contentResolver, uri)
            val segments = relativeSegments(source)
            val name = FileMover.uniqueName(source.name) { candidate ->
                target.exists(segments, candidate)
            }
            val copied = FileMover.copy(source, target, segments, name)
            _status.value = "Tersimpan: $name (${copied / 1024} KB)"
        }.onFailure { error ->
            _status.value = "Gagal menyimpan ${source.name}: ${error.message}"
        }
    }

    /** Pertahankan struktur subfolder (mis. nama anime) di folder tujuan. */
    private fun relativeSegments(source: File): List<String> {
        val rootPath = workDir.absolutePath
        val parent = source.parentFile?.absolutePath ?: return emptyList()
        if (!parent.startsWith(rootPath)) return emptyList()
        val relative = parent.removePrefix(rootPath).trim(File.separatorChar)
        if (relative.isEmpty()) return emptyList()
        return relative.split(File.separatorChar).filter { it.isNotBlank() }
    }

    companion object {
        @Volatile
        private var shared: StorageCoordinator? = null

        fun get(context: Context): StorageCoordinator =
            shared ?: synchronized(this) {
                shared ?: StorageCoordinator(context.applicationContext)
                    .also { shared = it }
            }
    }
}
