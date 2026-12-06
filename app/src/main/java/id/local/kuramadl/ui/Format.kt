package id.local.kuramadl.ui

import java.util.Locale

fun formatBytes(bytes: Long?): String {
    if (bytes == null || bytes < 0) return "—"
    if (bytes < 1024) return "$bytes B"
    val units = arrayOf("KB", "MB", "GB", "TB")
    var value = bytes.toDouble()
    var unit = -1
    while (value >= 1024 && unit < units.lastIndex) {
        value /= 1024
        unit += 1
    }
    return String.format(Locale.US, "%.1f %s", value, units[unit])
}

fun formatSpeed(bytesPerSecond: Long?): String {
    if (bytesPerSecond == null || bytesPerSecond <= 0) return "—"
    return formatBytes(bytesPerSecond) + "/s"
}

fun formatPercent(percent: Float?): String {
    if (percent == null) return "—"
    return String.format(Locale.US, "%.1f%%", percent)
}

fun formatEta(seconds: Long?): String {
    if (seconds == null || seconds <= 0) return "—"
    val hours = seconds / 3600
    val minutes = (seconds % 3600) / 60
    val rest = seconds % 60
    return when {
        hours > 0 -> "${hours}j ${minutes}m"
        minutes > 0 -> "${minutes}m ${rest}s"
        else -> "${rest}s"
    }
}

fun modeLabel(mode: String): String = when (mode) {
    "auto" -> "Auto unduh"
    "notify" -> "Notifikasi saja"
    "off" -> "Nonaktif"
    else -> mode
}
