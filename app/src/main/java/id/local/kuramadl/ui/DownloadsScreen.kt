package id.local.kuramadl.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import id.local.kuramadl.R
import id.local.kuramadl.download.DownloadCenter
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.engine.EngineModels
import id.local.kuramadl.engine.FailedEntry
import id.local.kuramadl.engine.HistoryEntry
import id.local.kuramadl.storage.StorageCoordinator
import id.local.kuramadl.work.Jobs
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Pusat unduhan: progres aktif, antrean gagal, lalu riwayat dalam satu
 * gulungan. Tidak ada tab "Gagal"/"Riwayat" terpisah supaya pengguna tidak
 * mencari status unduhan di tempat lain.
 */
@Composable
fun DownloadsScreen(
    bridge: EngineBridge,
    storage: StorageCoordinator,
    onGoSearch: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val center = DownloadCenter.get(context)
    val snapshot by center.state.collectAsState()

    var history by remember { mutableStateOf<List<HistoryEntry>>(emptyList()) }
    var failed by remember { mutableStateOf<List<FailedEntry>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var query by rememberSaveable { mutableStateOf("") }
    var reload by remember { mutableStateOf(0) }
    var busy by remember { mutableStateOf(false) }
    var exportText by remember { mutableStateOf<String?>(null) }
    var pendingHistoryDelete by remember { mutableStateOf<HistoryEntry?>(null) }
    var pendingFailedDelete by remember { mutableStateOf<FailedEntry?>(null) }
    var confirmHistoryClear by remember { mutableStateOf(false) }
    var confirmFailedClear by remember { mutableStateOf(false) }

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
        val result = withContext(Dispatchers.IO) {
            bridge.history() to bridge.failedQueue()
        }
        loading = false
        EngineModels.parseHistory(result.first).fold(
            onSuccess = { history = it },
            onFailure = { error = it.message ?: "Riwayat tidak bisa dibaca." },
        )
        EngineModels.parseFailed(result.second).fold(
            onSuccess = { failed = it },
            onFailure = {
                error = it.message ?: "Antrean gagal tidak bisa dibaca."
            },
        )
    }

    // Setelah worker selesai, engine menulis riwayat/antrean. Beri jeda
    // singkat agar file sudah tersimpan sebelum layar memuat ulang.
    LaunchedEffect(
        snapshot.state,
        snapshot.session,
        snapshot.doneEpisodes,
        snapshot.failedEpisodes,
    ) {
        if (snapshot.state == DownloadCenter.State.COMPLETED ||
            snapshot.state == DownloadCenter.State.FAILED ||
            snapshot.state == DownloadCenter.State.CANCELLED
        ) {
            delay(450)
            reload += 1
        }
    }

    val active = snapshot.state == DownloadCenter.State.QUEUED ||
        snapshot.state == DownloadCenter.State.RUNNING ||
        snapshot.state == DownloadCenter.State.PAUSED
    val filteredHistory = history.filter { item ->
        query.isBlank() ||
            item.title.contains(query, ignoreCase = true) ||
            item.url.contains(query, ignoreCase = true)
    }

    fun removeHistory(item: HistoryEntry) {
        if (busy) return
        busy = true
        scope.launch {
            val json = withContext(Dispatchers.IO) { bridge.historyRemove(item.key) }
            busy = false
            EngineModels.parseRemoved(json).fold(
                onSuccess = {
                    status = "Entri riwayat dihapus."
                    reload += 1
                },
                onFailure = { error = it.message ?: "Gagal menghapus riwayat." },
            )
        }
    }

    fun clearHistory() {
        if (busy) return
        busy = true
        scope.launch {
            val json = withContext(Dispatchers.IO) { bridge.historyClear() }
            busy = false
            EngineModels.parseCleared(json).fold(
                onSuccess = { total ->
                    status = "$total entri riwayat dibersihkan."
                    reload += 1
                },
                onFailure = { error = it.message ?: "Gagal membersihkan riwayat." },
            )
        }
    }

    fun removeFailed(item: FailedEntry) {
        if (busy) return
        busy = true
        scope.launch {
            val json = withContext(Dispatchers.IO) { bridge.failedRemove(item.key) }
            busy = false
            EngineModels.parseRemoved(json).fold(
                onSuccess = {
                    status = "Item dihapus dari antrean."
                    reload += 1
                },
                onFailure = { error = it.message ?: "Gagal menghapus item." },
            )
        }
    }

    fun clearFailed() {
        if (busy) return
        busy = true
        scope.launch {
            val json = withContext(Dispatchers.IO) { bridge.failedClear() }
            busy = false
            EngineModels.parseCleared(json).fold(
                onSuccess = { total ->
                    status = "$total item dihapus dari antrean."
                    reload += 1
                },
                onFailure = { error = it.message ?: "Gagal membersihkan antrean." },
            )
        }
    }

    fun exportHistory() {
        if (busy) return
        busy = true
        error = null
        scope.launch {
            val json = withContext(Dispatchers.IO) { bridge.historyExport() }
            busy = false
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
    }

    LazyColumn(
        modifier = modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item {
            StorageRow(storage)
        }

        error?.let { message ->
            item { NoticeBanner(message, isError = true) }
        }
        if (status.isNotBlank()) {
            item { NoticeBanner(status) }
        }

        item {
            if (snapshot.state == DownloadCenter.State.IDLE &&
                snapshot.requestJson.isNullOrBlank()
            ) {
                EmptyState(
                    icon = R.drawable.ic_download_24,
                    title = "Belum ada unduhan aktif",
                    body = "Cari anime di tab Cari, atau tempel URL episode/link " +
                        "langsung. Progres, kegagalan, dan riwayat tampil di " +
                        "layar ini.",
                    action = {
                        Button(onClick = onGoSearch) { Text("Cari anime") }
                    },
                )
            } else {
                ActiveDownloadCard(
                    snapshot = snapshot,
                    onPause = { center.pause(context) },
                    onResume = { center.resume(context) },
                    onCancel = { center.cancel(context) },
                    onGoSearch = onGoSearch,
                )
            }
        }

        item {
            SectionHeading(
                title = "Antrean gagal",
                trailing = {
                    StatusPill(
                        "${failed.size} item",
                        tone = if (failed.isEmpty()) {
                            PillTone.NEUTRAL
                        } else {
                            PillTone.ERROR
                        },
                    )
                },
            )
        }

        if (failed.isEmpty()) {
            item {
                EmptyText(
                    "Tidak ada unduhan gagal. Item yang gagal akan muncul di " +
                        "sini beserta alasannya, tanpa pindah layar."
                )
            }
        } else {
            item {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Button(
                        onClick = {
                            Jobs.enqueueRetry(context)
                            status = "Coba ulang dijalankan di latar belakang. " +
                                "Notifikasi muncul setelah selesai."
                            error = null
                        },
                        enabled = !active && !busy,
                    ) {
                        Text("Coba lagi semua")
                    }
                    OutlinedButton(
                        onClick = { confirmFailedClear = true },
                        enabled = !busy,
                    ) {
                        Text("Bersihkan")
                    }
                }
            }
            item {
                Text(
                    if (active) {
                        "Tunggu unduhan aktif selesai sebelum mencoba ulang " +
                            "antrean."
                    } else {
                        "Coba lagi memproses semua item tanpa backoff. Setelah " +
                            "selesai, tekan Muat ulang. Item yang masih gagal " +
                            "tetap di sini beserta alasannya."
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            items(failed, key = { "failed-${it.key}" }) { item ->
                FailedCard(
                    item = item,
                    onDelete = { pendingFailedDelete = item },
                )
            }
        }

        item {
            HorizontalDivider(
                modifier = Modifier.padding(vertical = 4.dp),
                color = MaterialTheme.colorScheme.outlineVariant,
            )
            SectionHeading(
                title = "Riwayat",
                trailing = {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        TextButton(
                            onClick = { reload += 1 },
                            enabled = !busy,
                        ) {
                            Text("Muat ulang")
                        }
                        TextButton(
                            onClick = { exportHistory() },
                            enabled = history.isNotEmpty() && !busy,
                        ) {
                            Text("Ekspor")
                        }
                        TextButton(
                            onClick = { confirmHistoryClear = true },
                            enabled = history.isNotEmpty() && !busy,
                        ) {
                            Text("Bersihkan")
                        }
                    }
                },
            )
        }

        item {
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { Text("Cari judul atau URL di riwayat") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
        }

        when {
            loading -> item {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    CircularProgressIndicator(modifier = Modifier.size(18.dp))
                    Text("Membaca riwayat…")
                }
            }

            filteredHistory.isEmpty() -> item {
                EmptyText(
                    if (history.isEmpty()) {
                        "Riwayat unduhan yang selesai akan tercatat di sini " +
                            "dan tetap tersimpan setelah aplikasi ditutup."
                    } else {
                        "Tidak ada riwayat yang cocok dengan pencarian."
                    }
                )
            }

            else -> items(
                filteredHistory,
                key = { "history-${it.key}" },
            ) { item ->
                HistoryCard(
                    item = item,
                    onDelete = { pendingHistoryDelete = item },
                )
            }
        }

        item {
            Text(
                "File diunduh dulu ke folder privat aplikasi, lalu disalin ke " +
                    "Download/KuramaDL atau folder pilihan setelah selesai. " +
                    "Menghapus riwayat tidak menghapus file video.",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }

    pendingHistoryDelete?.let { item ->
        AlertDialog(
            onDismissRequest = { pendingHistoryDelete = null },
            title = { Text("Hapus entri riwayat?") },
            text = {
                Text(
                    "Catatan untuk \"${item.title.ifBlank { item.url }}\" " +
                        "dihapus. File video yang sudah ada tidak disentuh."
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        pendingHistoryDelete = null
                        removeHistory(item)
                    },
                ) { Text("Hapus") }
            },
            dismissButton = {
                TextButton(onClick = { pendingHistoryDelete = null }) {
                    Text("Batal")
                }
            },
        )
    }

    pendingFailedDelete?.let { item ->
        AlertDialog(
            onDismissRequest = { pendingFailedDelete = null },
            title = { Text("Hapus dari antrean gagal?") },
            text = {
                Text(
                    "Item \"${item.title.ifBlank { item.url }}\" dihapus dan " +
                        "tidak dicoba lagi. Riwayat dan file video tidak disentuh."
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        pendingFailedDelete = null
                        removeFailed(item)
                    },
                ) { Text("Hapus") }
            },
            dismissButton = {
                TextButton(onClick = { pendingFailedDelete = null }) {
                    Text("Batal")
                }
            },
        )
    }

    if (confirmHistoryClear) {
        AlertDialog(
            onDismissRequest = { confirmHistoryClear = false },
            title = { Text("Bersihkan seluruh riwayat?") },
            text = {
                Text(
                    "Semua catatan unduhan dihapus. File video dan antrean " +
                        "gagal tidak ikut dihapus."
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmHistoryClear = false
                        clearHistory()
                    },
                ) { Text("Bersihkan") }
            },
            dismissButton = {
                TextButton(onClick = { confirmHistoryClear = false }) {
                    Text("Batal")
                }
            },
        )
    }

    if (confirmFailedClear) {
        AlertDialog(
            onDismissRequest = { confirmFailedClear = false },
            title = { Text("Bersihkan antrean gagal?") },
            text = {
                Text(
                    "Semua item dihapus dari antrean dan tidak dicoba lagi. " +
                        "Riwayat dan file video tidak disentuh."
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmFailedClear = false
                        clearFailed()
                    },
                ) { Text("Bersihkan") }
            },
            dismissButton = {
                TextButton(onClick = { confirmFailedClear = false }) {
                    Text("Batal")
                }
            },
        )
    }
}

@Composable
private fun ActiveDownloadCard(
    snapshot: DownloadCenter.Snapshot,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onCancel: () -> Unit,
    onGoSearch: () -> Unit,
) {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceContainerLow,
        ),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(9.dp),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Surface(
                    shape = CircleShape,
                    color = MaterialTheme.colorScheme.primaryContainer,
                    contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                ) {
                    Box(
                        modifier = Modifier.size(40.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            painter = painterResource(R.drawable.ic_download_24),
                            contentDescription = null,
                            modifier = Modifier.size(20.dp),
                        )
                    }
                }
                Column(
                    modifier = Modifier.weight(1f),
                    verticalArrangement = Arrangement.spacedBy(1.dp),
                ) {
                    Text(
                        snapshot.title.ifBlank { "Unduhan" },
                        style = MaterialTheme.typography.titleSmall,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Text(
                        stateLabel(snapshot.state),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                StatusPill(
                    stateLabel(snapshot.state),
                    tone = stateTone(snapshot.state),
                )
            }

            val progress = snapshot.percent
            if (snapshot.state == DownloadCenter.State.RUNNING ||
                snapshot.state == DownloadCenter.State.QUEUED
            ) {
                if (progress != null) {
                    LinearProgressIndicator(
                        progress = { (progress / 100f).coerceIn(0f, 1f) },
                        modifier = Modifier.fillMaxWidth(),
                    )
                } else {
                    LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                }
            }

            if (snapshot.episode != null) {
                val index = snapshot.episodeIndex
                val total = snapshot.totalEpisodes
                Text(
                    "Episode ${snapshot.episode}" +
                        if (index != null && total > 0) " · $index/$total" else "",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }

            snapshot.label.takeIf { it.isNotBlank() }?.let {
                Text(it, style = MaterialTheme.typography.bodySmall)
            }

            val done = snapshot.bytesDone
            val total = snapshot.bytesTotal
            if (done != null || total != null) {
                Text(
                    "${formatBytes(done)} / ${formatBytes(total)}" +
                        snapshot.percent?.let { " · ${formatPercent(it)}" }.orEmpty(),
                    style = MaterialTheme.typography.bodySmall,
                )
            }

            if (snapshot.speedBps != null || snapshot.etaSeconds != null) {
                Text(
                    "Kecepatan ${formatSpeed(snapshot.speedBps)} · " +
                        "ETA ${formatEta(snapshot.etaSeconds)}",
                    style = MaterialTheme.typography.bodySmall,
                )
            }

            snapshot.mirror?.takeIf { it.isNotBlank() }?.let {
                Text(
                    "Mirror: $it",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            if (snapshot.totalEpisodes > 1) {
                Text(
                    "Episode: ${snapshot.doneEpisodes} selesai, " +
                        "${snapshot.failedEpisodes} gagal",
                    style = MaterialTheme.typography.bodySmall,
                )
            }

            snapshot.message?.takeIf { it.isNotBlank() }?.let {
                Text(
                    it,
                    style = MaterialTheme.typography.bodySmall,
                    color = if (snapshot.state == DownloadCenter.State.FAILED) {
                        MaterialTheme.colorScheme.error
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    },
                )
            }

            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                when (snapshot.state) {
                    DownloadCenter.State.QUEUED,
                    DownloadCenter.State.RUNNING -> {
                        OutlinedButton(onClick = onPause) { Text("Jeda") }
                        OutlinedButton(onClick = onCancel) { Text("Batal") }
                    }

                    DownloadCenter.State.PAUSED -> {
                        Button(
                            onClick = onResume,
                            enabled = !snapshot.requestJson.isNullOrBlank(),
                        ) {
                            Text("Lanjutkan")
                        }
                        OutlinedButton(onClick = onCancel) { Text("Batal") }
                    }

                    DownloadCenter.State.FAILED -> {
                        Button(onClick = onGoSearch) { Text("Unduh lagi") }
                    }

                    DownloadCenter.State.CANCELLED -> {
                        Button(onClick = onGoSearch) { Text("Unduh lagi") }
                    }

                    DownloadCenter.State.COMPLETED -> {
                        OutlinedButton(onClick = onGoSearch) {
                            Text("Unduh anime lain")
                        }
                    }

                    DownloadCenter.State.IDLE -> Unit
                }
            }
        }
    }
}

@Composable
private fun HistoryCard(
    item: HistoryEntry,
    onDelete: (() -> Unit)? = null,
) {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceContainerLow,
        ),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    item.title.ifBlank { item.url },
                    fontWeight = FontWeight.Medium,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                onDelete?.let {
                    TextButton(onClick = it) { Text("Hapus") }
                }
            }
            Text(
                listOf(item.quality, item.source)
                    .filter { it.isNotBlank() }
                    .joinToString(" · "),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.primary,
            )
            Text(item.time, style = MaterialTheme.typography.labelSmall)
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

@Composable
private fun FailedCard(item: FailedEntry, onDelete: () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceContainerLow,
        ),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    item.title.ifBlank { item.url },
                    style = MaterialTheme.typography.titleSmall,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                if (item.episode > 0) {
                    StatusPill("Ep ${item.episode}")
                }
                TextButton(onClick = onDelete) { Text("Hapus") }
            }
            Text(
                item.reason.ifBlank { "Alasan tidak tercatat" },
                style = MaterialTheme.typography.bodySmall,
                color = if (item.reason.isBlank()) {
                    MaterialTheme.colorScheme.onSurfaceVariant
                } else {
                    MaterialTheme.colorScheme.error
                },
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                StatusPill(
                    "${item.attempts} percobaan",
                    tone = PillTone.ACCENT,
                )
                if (item.time.isNotBlank()) {
                    Text(
                        item.time,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

private fun stateTone(state: DownloadCenter.State): PillTone = when (state) {
    DownloadCenter.State.COMPLETED -> PillTone.SUCCESS
    DownloadCenter.State.FAILED -> PillTone.ERROR
    DownloadCenter.State.QUEUED,
    DownloadCenter.State.RUNNING,
    DownloadCenter.State.PAUSED -> PillTone.ACCENT
    else -> PillTone.NEUTRAL
}

private fun stateLabel(state: DownloadCenter.State): String = when (state) {
    DownloadCenter.State.IDLE -> "Siap"
    DownloadCenter.State.QUEUED -> "Menunggu antrean"
    DownloadCenter.State.RUNNING -> "Mengunduh"
    DownloadCenter.State.PAUSED -> "Dijeda"
    DownloadCenter.State.COMPLETED -> "Selesai"
    DownloadCenter.State.FAILED -> "Gagal"
    DownloadCenter.State.CANCELLED -> "Dibatalkan"
}
