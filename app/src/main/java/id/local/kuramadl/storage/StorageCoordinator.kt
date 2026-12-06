package id.local.kuramadl.storage

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Environment
import androidx.core.content.ContextCompat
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
        if (!source.isFile) return

        runCatching {
            val target = resolveTarget() ?: return
            val segments = relativeSegments(source)
            val name = FileMover.uniqueName(source.name) { candidate ->
                target.exists(segments, candidate)
            }
            val copied = FileMover.copy(source, target, segments, name)
            _status.value = "Tersimpan di ${prefs.label}: $name " +
                "(${copied / 1024} KB)"
        }.onFailure { error ->
            _status.value = "Gagal menyimpan ${source.name}: ${error.message}"
        }
    }

    /**
     * Tujuan aktif. Pada Android 8-9, penulisan ke Download publik baru
     * dicoba setelah pengguna memberi izin lewat dialog sistem. Jika izin
     * belum ada, berkas tetap di folder privat dan pengguna diberi tahu.
     */
    private fun resolveTarget(): StorageTarget? {
        prefs.treeUri?.let { uri ->
            return StorageTarget.Saf(appContext, uri)
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            return StorageTarget.PublicMediaStore(appContext)
        }

        val granted = ContextCompat.checkSelfPermission(
            appContext,
            Manifest.permission.WRITE_EXTERNAL_STORAGE,
        ) == PackageManager.PERMISSION_GRANTED
        if (!granted) {
            _status.value = "Izin penyimpanan belum diberikan. Tekan " +
                "\"Default\" di Pengaturan atau layar Unduhan, lalu izinkan."
            return null
        }

        val downloads = Environment.getExternalStoragePublicDirectory(
            Environment.DIRECTORY_DOWNLOADS
        )
        return StorageTarget.PublicLegacy(File(downloads, "KuramaDL"))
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
