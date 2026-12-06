package id.local.kuramadl.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.engine.EngineModels
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private enum class LogFilter(val label: String) {
    ALL("Semua"),
    ERROR("Error"),
    DOWNLOAD("Unduhan"),
    SUBSCRIPTION("Langganan"),
}

/**
 * Log aktivitas lengkap. Semua keluaran engine dan error dari sisi Kotlin
 * ikut dicatat, sehingga pengguna bisa mengekspor konteks yang cukup saat
 * melaporkan masalah.
 */
@Composable
fun LogScreen(
    bridge: EngineBridge,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var lines by remember { mutableStateOf<List<String>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var query by rememberSaveable { mutableStateOf("") }
    var filter by rememberSaveable { mutableStateOf(LogFilter.ALL) }
    var reload by remember { mutableStateOf(0) }
    var follow by rememberSaveable { mutableStateOf(true) }
    var exportText by remember { mutableStateOf<String?>(null) }
    val listState = rememberLazyListState()

    val createDocument = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument("text/plain")
    ) { uri ->
        val text = exportText
        if (uri == null || text == null) return@rememberLauncherForActivityResult
        scope.launch {
            runCatching {
                withContext(Dispatchers.IO) {
                    context.contentResolver.openOutputStream(uri)?.use { output ->
                        output.write(text.toByteArray(Charsets.UTF_8))
                    } ?: error("Tujuan ekspor tidak bisa dibuka.")
                }
            }.onSuccess {
                status = "Log diekspor."
            }.onFailure {
                error = it.message ?: "Ekspor log gagal."
            }
            exportText = null
        }
    }

    LaunchedEffect(reload) {
        loading = true
        error = null
        val json = withContext(Dispatchers.IO) { bridge.logTail(1000) }
        loading = false
        EngineModels.parseLogTail(json).fold(
            onSuccess = { lines = it },
            onFailure = { error = it.message ?: "Log tidak bisa dibaca." },
        )
    }

    LaunchedEffect(follow) {
        while (follow) {
            delay(3000)
            val json = withContext(Dispatchers.IO) { bridge.logTail(1000) }
            EngineModels.parseLogTail(json).onSuccess { lines = it }
        }
    }

    val filtered = lines.filter { line ->
        val matchesQuery = query.isBlank() ||
            line.contains(query, ignoreCase = true)
        if (!matchesQuery) return@filter false
        when (filter) {
            LogFilter.ALL -> true
            LogFilter.ERROR -> isErrorLine(line)
            LogFilter.DOWNLOAD -> {
                line.contains("[DOWNLOAD]", true) ||
                    line.contains("[MIRROR]", true) ||
                    line.contains("Download", true) ||
                    line.contains("Mengunduh", true)
            }
            LogFilter.SUBSCRIPTION -> {
                line.contains("[SUBSCRIPTION]", true) ||
                    line.contains("Langganan", true) ||
                    line.contains("[FAILED]", true)
            }
        }
    }

    LaunchedEffect(filtered.size, filtered.lastOrNull(), follow) {
        if (follow && filtered.isNotEmpty()) {
            listState.animateScrollToItem(filtered.lastIndex)
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        OutlinedTextField(
            value = query,
            onValueChange = { query = it },
            placeholder = { Text("Cari di log") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            LogFilter.entries.forEach { option ->
                FilterChip(
                    selected = filter == option,
                    onClick = { filter = option },
                    label = { Text(option.label) },
                )
            }
        }
        Row(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Button(
                onClick = {
                    scope.launch {
                        val json = withContext(Dispatchers.IO) { bridge.logExport() }
                        EngineModels.parseText(json).fold(
                            onSuccess = { text ->
                                exportText = text
                                createDocument.launch("kurama-log.txt")
                            },
                            onFailure = {
                                error = it.message ?: "Log tidak bisa diekspor."
                            },
                        )
                    }
                },
                enabled = lines.isNotEmpty(),
            ) {
                Text("Ekspor log")
            }
            TextButton(onClick = { reload += 1 }) { Text("Muat ulang") }
            Text("Ikuti", style = MaterialTheme.typography.labelMedium)
            Switch(checked = follow, onCheckedChange = { follow = it })
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                "${filtered.size}/${lines.size} baris",
                style = MaterialTheme.typography.labelMedium,
            )
            Text(
                "  ·  error dan konteks engine ikut tercatat",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        error?.let { NoticeBanner(it, isError = true) }
        if (status.isNotBlank()) {
            Text(status, style = MaterialTheme.typography.bodySmall)
        }

        when {
            loading -> CircularProgressIndicator()
            filtered.isEmpty() -> EmptyText(
                if (lines.isEmpty()) "Belum ada log." else "Tidak ada baris yang cocok."
            )
            else -> LazyColumn(
                state = listState,
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                itemsIndexed(filtered) { _, line ->
                    Text(
                        line,
                        style = MaterialTheme.typography.bodySmall,
                        fontFamily = FontFamily.Monospace,
                        color = logColor(line),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }
    }
}

private fun isErrorLine(line: String): Boolean {
    val lower = line.lowercase()
    return line.contains("[ERROR]", true) ||
        line.contains("[!]", true) ||
        line.contains("[ANDROID]", true) ||
        lower.contains("traceback") ||
        lower.contains("exception") ||
        lower.contains("gagal") ||
        lower.contains("error")
}

@Composable
private fun logColor(line: String): Color {
    val lower = line.lowercase()
    return when {
        isErrorLine(line) -> MaterialTheme.colorScheme.error
        lower.contains("[✓]") || lower.contains("selesai") ->
            MaterialTheme.colorScheme.tertiary
        line.contains("[i]", true) ->
            MaterialTheme.colorScheme.onSurfaceVariant
        else -> MaterialTheme.colorScheme.onSurface
    }
}
