package id.local.kuramadl.storage

import android.content.ContentResolver
import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.annotation.RequiresApi
import androidx.documentfile.provider.DocumentFile
import java.io.File
import java.io.OutputStream

/**
 * Tujuan penulisan berkas. Tiga jalur, semuanya tanpa MANAGE_EXTERNAL_STORAGE:
 * MediaStore `Download/KuramaDL` (Android 10+), folder Download publik untuk
 * Android 8-9 setelah izin diberikan pengguna, atau folder SAF pilihan.
 */
sealed class StorageTarget {

    /**
     * Stream plus langkah penyelesaian. MediaStore perlu menurunkan
     * `IS_PENDING` setelah byte terakhir ditulis; target lain tidak.
     */
    class TargetOutput(
        val stream: OutputStream,
        private val onCommit: () -> Unit = {},
        private val onAbort: () -> Unit = {},
    ) {
        fun commit() = onCommit()
        fun abort() = onAbort()
    }

    abstract val describe: String

    abstract fun openOutput(
        segments: List<String>,
        name: String,
        mime: String,
    ): TargetOutput?

    abstract fun exists(segments: List<String>, name: String): Boolean

    class Private(private val root: File) : StorageTarget() {

        override val describe: String
            get() = root.absolutePath

        private fun folder(segments: List<String>): File =
            File(root, segments.joinToString(File.separator))

        override fun openOutput(
            segments: List<String>,
            name: String,
            mime: String,
        ): TargetOutput {
            val folder = folder(segments).apply { mkdirs() }
            return TargetOutput(File(folder, name).outputStream())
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

        override fun openOutput(
            segments: List<String>,
            name: String,
            mime: String,
        ): TargetOutput? {
            val parent = folder(segments, create = true) ?: return null
            val existing = parent.findFile(name)?.takeIf { it.isFile }
                ?: parent.createFile(mime, name)
                ?: return null
            val stream = resolver.openOutputStream(existing.uri, "wt") ?: return null
            return TargetOutput(stream)
        }

        override fun exists(segments: List<String>, name: String): Boolean =
            folder(segments, create = false)?.findFile(name)?.isFile == true
    }

    /**
     * Android 10+: file muncul di `Download/KuramaDL/<anime>/` tanpa izin
     * storage. Baris MediaStore ditandai pending sampai penulisan selesai
     * agar file setengah jadi tidak terlihat oleh aplikasi lain.
     */
    @RequiresApi(Build.VERSION_CODES.Q)
    class PublicMediaStore(private val context: Context) : StorageTarget() {

        private val resolver: ContentResolver = context.contentResolver

        override val describe: String
            get() = "Download/KuramaDL"

        private fun relativePath(segments: List<String>): String {
            val tail = segments
                .filter { it.isNotBlank() }
                .joinToString("/")
            val base = "${Environment.DIRECTORY_DOWNLOADS}/KuramaDL"
            return if (tail.isBlank()) "$base/" else "$base/$tail/"
        }

        override fun openOutput(
            segments: List<String>,
            name: String,
            mime: String,
        ): TargetOutput? {
            val relative = relativePath(segments)
            deleteExisting(relative, name)

            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, name)
                put(MediaStore.Downloads.MIME_TYPE, mime)
                put(MediaStore.Downloads.RELATIVE_PATH, relative)
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            val uri = resolver.insert(
                MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                values,
            ) ?: return null

            val stream = runCatching {
                resolver.openOutputStream(uri, "w")
            }.getOrNull()
            if (stream == null) {
                runCatching { resolver.delete(uri, null, null) }
                return null
            }

            return TargetOutput(
                stream = stream,
                onCommit = {
                    val done = ContentValues().apply {
                        put(MediaStore.Downloads.IS_PENDING, 0)
                    }
                    val updated = resolver.update(uri, done, null, null)
                    if (updated <= 0) {
                        throw IllegalStateException(
                            "Gagal menyelesaikan file di Download/KuramaDL."
                        )
                    }
                },
                onAbort = {
                    runCatching { resolver.delete(uri, null, null) }
                },
            )
        }

        override fun exists(segments: List<String>, name: String): Boolean {
            val relative = relativePath(segments)
            val projection = arrayOf(MediaStore.MediaColumns._ID)
            val selection =
                "${MediaStore.MediaColumns.DISPLAY_NAME}=? AND " +
                    "${MediaStore.MediaColumns.RELATIVE_PATH}=? AND " +
                    "${MediaStore.MediaColumns.IS_PENDING}=0"
            return runCatching {
                resolver.query(
                    MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                    projection,
                    selection,
                    arrayOf(name, relative),
                    null,
                )?.use { it.moveToFirst() } ?: false
            }.getOrDefault(false)
        }

        private fun deleteExisting(relative: String, name: String) {
            runCatching {
                resolver.delete(
                    MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                    "${MediaStore.MediaColumns.DISPLAY_NAME}=? AND " +
                        "${MediaStore.MediaColumns.RELATIVE_PATH}=?",
                    arrayOf(name, relative),
                )
            }
        }
    }

    /**
     * Android 8-9: Download publik lewat File API. Hanya dipakai setelah
     * pengguna memberi izin WRITE_EXTERNAL_STORAGE lewat dialog sistem.
     */
    class PublicLegacy(root: File) : StorageTarget() {

        private val base = root

        override val describe: String
            get() = "Download/KuramaDL"

        private fun folder(segments: List<String>): File =
            File(base, segments.joinToString(File.separator)).apply { mkdirs() }

        override fun openOutput(
            segments: List<String>,
            name: String,
            mime: String,
        ): TargetOutput {
            val folder = folder(segments)
            return TargetOutput(File(folder, name).outputStream())
        }

        override fun exists(segments: List<String>, name: String): Boolean =
            File(folder(segments), name).exists()
    }
}
