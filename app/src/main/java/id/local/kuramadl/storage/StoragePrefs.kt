package id.local.kuramadl.storage

import android.content.Context
import android.net.Uri

/**
 * Pilihan penyimpanan: folder privat aplikasi (bawaan) atau folder pilihan
 * pengguna lewat SAF. Tidak ada izin storage yang diminta.
 */
class StoragePrefs(context: Context) {

    enum class Mode { PRIVATE, SAF }

    private val prefs =
        context.applicationContext.getSharedPreferences("storage", Context.MODE_PRIVATE)

    /** Mode ditentukan oleh ada/tidaknya tree URI yang tersimpan. */
    var mode: Mode
        get() = if (treeUri != null) Mode.SAF else Mode.PRIVATE
        set(value) {
            if (value == Mode.PRIVATE) {
                prefs.edit().remove(KEY_TREE).apply()
            }
        }

    var treeUri: Uri?
        get() = prefs.getString(KEY_TREE, null)?.let { value -> Uri.parse(value) }
        set(value) {
            prefs.edit().apply {
                if (value == null) remove(KEY_TREE) else putString(KEY_TREE, value.toString())
            }.apply()
        }

    val label: String
        get() = when (mode) {
            Mode.PRIVATE -> "Folder privat aplikasi"
            Mode.SAF -> treeUri
                ?.lastPathSegment
                ?.substringAfterLast(':')
                ?.ifBlank { null }
                ?: "Folder pilihan"
        }

    companion object {
        private const val KEY_TREE = "tree_uri"
    }
}
