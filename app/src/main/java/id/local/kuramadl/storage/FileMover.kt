package id.local.kuramadl.storage

import android.webkit.MimeTypeMap
import java.io.File

/** Pemindahan berkas dari folder kerja ke folder tujuan, byte demi byte. */
object FileMover {

    private const val BUFFER = 256 * 1024

    /** Cari nama yang belum dipakai, mis. "episode (1).mkv". */
    fun uniqueName(name: String, exists: (String) -> Boolean): String {
        if (!exists(name)) return name
        val dot = name.lastIndexOf('.')
        val base = if (dot > 0) name.substring(0, dot) else name
        val ext = if (dot > 0) name.substring(dot) else ""
        var index = 1
        while (true) {
            val candidate = "$base ($index)$ext"
            if (!exists(candidate)) return candidate
            index += 1
        }
    }

    fun mimeFor(name: String): String {
        val ext = name.substringAfterLast('.', "").lowercase()
        return MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext)
            ?: "application/octet-stream"
    }

    /**
     * Salin isi berkas secara streaming (bukan dibaca penuh ke memori).
     * Mengembalikan jumlah byte yang disalin.
     */
    fun copy(
        source: File,
        target: StorageTarget,
        segments: List<String>,
        name: String,
    ): Long {
        val output = target.openOutput(segments, name, mimeFor(name))
            ?: throw IllegalStateException("Tujuan tidak bisa dibuka: ${target.describe}")

        var total = 0L
        return try {
            source.inputStream().use { input ->
                output.stream.use { out ->
                    val buffer = ByteArray(BUFFER)
                    while (true) {
                        val read = input.read(buffer)
                        if (read <= 0) break
                        out.write(buffer, 0, read)
                        total += read
                    }
                    out.flush()
                }
            }
            output.commit()
            total
        } catch (error: Throwable) {
            runCatching { output.abort() }
            throw error
        }
    }
}
