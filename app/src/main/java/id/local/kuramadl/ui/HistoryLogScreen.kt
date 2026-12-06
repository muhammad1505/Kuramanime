package id.local.kuramadl.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import id.local.kuramadl.R
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.engine.EngineModels
import id.local.kuramadl.engine.HistoryEntry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun HistoryLogScreen(
    bridge: EngineBridge,
    modifier: Modifier = Modifier,
) {
    var tab by rememberSaveable { mutableStateOf(0) }

    Column(modifier = modifier.fillMaxSize()) {
        TabRow(selectedTabIndex = tab) {
            Tab(
                selected = tab == 0,
                onClick = { tab = 0 },
                text = { Text("Riwayat") },
            )
            Tab(
                selected = tab == 1,
                onClick = { tab = 1 },
                text = { Text("Log") },
            )
        }
        when (tab) {
            0 -> HistoryTab(bridge, Modifier.weight(1f))
            else -> LogTab(bridge, Modifier.weight(1f))
        }
    }
}

@Composable
private fun HistoryTab(bridge: EngineBridge, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var items by remember { mutableStateOf<List<HistoryEntry>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var reload by remember { mutableStateOf(0) }
    var exportText by remember { mutableStateOf<String?>(null) }

    val createDocument = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument("application/json")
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
                status = "Riwayat diekspor."
            }.onFailure {
                error = it.message ?: "Ekspor riwayat gagal."
            }
            exportText = null
        }
    }

    LaunchedEffect(reload) {
        loading = true
        error = null
        val json = withContext(Dispatchers.IO) { bridge.history() }
        loading = false
        EngineModels.parseHistory(json).fold(
            onSuccess = { items = it },
            onFailure = { error = it.message ?: "Riwayat tidak bisa dibaca." },
        )
    }

    val filtered = items.filter { item ->
        query.isBlank() ||
            item.title.contains(query, ignoreCase = true) ||
            item.url.contains(query, ignoreCase = true)
    }

    Column(
        modifier = modifier.padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { Text("Cari judul/URL") },
                singleLine = true,
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = { reload += 1 }) { Text("Muat ulang") }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = {
                    scope.launch {
                        val json = withContext(Dispatchers.IO) {
                            bridge.historyExport()
                        }
                        EngineModels.parseText(json).fold(
                            onSuccess = { text ->
                                exportText = text
                                createDocument.launch("kurama-riwayat.json")
                            },
                            onFailure = {
                                error = it.message ?: "Riwayat tidak bisa diekspor."
                            },
                        )
                    }
                },
                enabled = items.isNotEmpty(),
            ) {
                Text("Ekspor JSON")
            }
            StatusPill(
                "${filtered.size}/${items.size} entri",
                tone = PillTone.ACCENT,
            )
        }

        error?.let { NoticeBanner(it, isError = true) }
        if (status.isNotBlank()) {
            Text(status, style = MaterialTheme.typography.bodySmall)
        }

        when {
            loading -> CircularProgressIndicator()
            filtered.isEmpty() -> EmptyState(
                icon = R.drawable.ic_history_24,
                title = if (items.isEmpty()) {
                    "Belum ada riwayat"
                } else {
                    "Tidak ada yang cocok"
                },
                body = if (items.isEmpty()) {
                    "Riwayat unduhan yang selesai akan tercatat di sini."
                } else {
                    "Coba kata kunci judul atau URL yang lain."
                },
            )
            else -> LazyColumn(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                items(filtered, key = { it.key }) { item ->
                    Card(
                        colors = CardDefaults.cardColors(
                            containerColor = MaterialTheme.colorScheme.surfaceContainerLow,
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(
                            modifier = Modifier.padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(2.dp),
                        ) {
                            Text(
                                item.title.ifBlank { item.url },
                                fontWeight = FontWeight.Medium,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                listOf(item.quality, item.source)
                                    .filter { it.isNotBlank() }
                                    .joinToString(" · "),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.primary,
                            )
                            Text(
                                item.time,
                                style = MaterialTheme.typography.labelSmall,
                            )
                            if (item.folder.isNotBlank()) {
                                Text(
                                    item.folder,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun LogTab(bridge: EngineBridge, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var lines by remember { mutableStateOf<List<String>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var reload by remember { mutableStateOf(0) }
    var follow by remember { mutableStateOf(true) }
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
        val json = withContext(Dispatchers.IO) { bridge.logTail(500) }
        loading = false
        EngineModels.parseLogTail(json).fold(
            onSuccess = { lines = it },
            onFailure = { error = it.message ?: "Log tidak bisa dibaca." },
        )
    }

    LaunchedEffect(follow) {
        while (follow) {
            delay(3000)
            val json = withContext(Dispatchers.IO) { bridge.logTail(500) }
            EngineModels.parseLogTail(json).onSuccess { lines = it }
        }
    }

    val filtered = lines.filter { line ->
        query.isBlank() || line.contains(query, ignoreCase = true)
    }

    LaunchedEffect(filtered.size, filtered.lastOrNull(), follow) {
        if (follow && filtered.isNotEmpty()) {
            listState.animateScrollToItem(filtered.lastIndex)
        }
    }

    Column(
        modifier = modifier.padding(horizontal = 16.dp),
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
        Text(
            "${filtered.size}/${lines.size} baris",
            style = MaterialTheme.typography.labelMedium,
        )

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
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }
    }
}
