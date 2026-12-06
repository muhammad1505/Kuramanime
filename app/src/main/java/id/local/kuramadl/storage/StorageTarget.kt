package id.local.kuramadl.storage

import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import androidx.documentfile.provider.DocumentFile
import java.io.File
import java.io.OutputStream

/**
 * Tujuan penulisan berkas. Dua mode saja, keduanya tanpa MANAGE_EXTERNAL_STORAGE:
 * folder privat aplikasi, atau folder SAF yang dipilih pengguna.
 */
sealed class StorageTarget {

    abstract val describe: String

    abstract fun openOutput(segments: List<String>, name: String, mime: String): OutputStream?

    abstract fun exists(segments: List<String>, name: String): Boolean

    class Private(private val root: File) : StorageTarget() {

        override val describe: String
            get() = root.absolutePath

        private fun folder(segments: List<String>): File =
            File(root, segments.joinToString(File.separator))

        override fun openOutput(segments: List<String>, name: String, mime: String): OutputStream {
            val folder = folder(segments).apply { mkdirs() }
            return File(folder, name).outputStream()
        }

        override fun exists(segments: List<String>, name: String): Boolean =
            File(folder(segments), name).exists()
    }

    class Saf(
        private val context: Context,
        private val treeUri: Uri,
    ) : StorageTarget() {

        private val resolver: ContentResolver = context.contentResolver

        override val describe: String
            get() = treeUri.toString()

        private fun folder(segments: List<String>, create: Boolean): DocumentFile? {
            var current = DocumentFile.fromTreeUri(context, treeUri) ?: return null
            for (segment in segments) {
                val found = current.findFile(segment)
                current = when {
                    found?.isDirectory == true -> found
                    create -> current.createDirectory(segment) ?: return null
                    else -> return null
                }
            }
            return current
        }

        override fun openOutput(segments: List<String>, name: String, mime: String): OutputStream? {
            val parent = folder(segments, create = true) ?: return null
            val existing = parent.findFile(name)?.takeIf { it.isFile }
                ?: parent.createFile(mime, name)
                ?: return null
            return resolver.openOutputStream(existing.uri, "wt")
        }

        override fun exists(segments: List<String>, name: String): Boolean =
            folder(segments, create = false)?.findFile(name)?.isFile == true
    }
}
