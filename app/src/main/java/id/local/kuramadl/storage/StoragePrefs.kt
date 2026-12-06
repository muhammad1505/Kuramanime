package id.local.kuramadl.storage

import android.content.Context
import android.net.Uri

/**
 * Pilihan penyimpanan: `Download/KuramaDL` (bawaan, MediaStore) atau folder
 * pilihan pengguna lewat SAF. Tidak ada MANAGE_EXTERNAL_STORAGE; Android 8-9
 * meminta izin WRITE_EXTERNAL_STORAGE secara manual saat pengguna memilih
 * penyimpanan default.
 */
class StoragePrefs(context: Context) {

    enum class Mode { PUBLIC, SAF }

    private val prefs =
        context.applicationContext.getSharedPreferences("storage", Context.MODE_PRIVATE)

    /** Mode ditentukan oleh ada/tidaknya tree URI yang tersimpan. */
    var mode: Mode
        get() = if (treeUri != null) Mode.SAF else Mode.PUBLIC
        set(value) {
            if (value == Mode.PUBLIC) {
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
            Mode.PUBLIC -> "Download/KuramaDL"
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
