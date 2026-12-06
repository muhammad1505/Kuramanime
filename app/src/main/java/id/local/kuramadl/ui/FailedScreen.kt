package id.local.kuramadl.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import id.local.kuramadl.download.DownloadCenter
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.engine.EngineModels
import id.local.kuramadl.engine.FailedEntry
import id.local.kuramadl.work.Jobs
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
fun FailedScreen(
    bridge: EngineBridge,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val download by DownloadCenter.get(context).state.collectAsState()
    var items by remember { mutableStateOf<List<FailedEntry>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var reload by remember { mutableStateOf(0) }

    val downloadActive = download.state == DownloadCenter.State.QUEUED ||
        download.state == DownloadCenter.State.RUNNING ||
        download.state == DownloadCenter.State.PAUSED

    LaunchedEffect(reload) {
        loading = true
        error = null
        val json = withContext(Dispatchers.IO) { bridge.failedQueue() }
        loading = false
        EngineModels.parseFailed(json).fold(
            onSuccess = { items = it },
            onFailure = { error = it.message ?: "Antrean gagal tidak bisa dibaca." },
        )
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = {
                    Jobs.enqueueRetry(context)
                    status = "Coba ulang dijalankan di latar belakang. " +
                        "Notifikasi muncul setelah selesai."
                    error = null
                },
                enabled = !downloadActive,
            ) {
                Text("Coba lagi semua")
            }
            TextButton(onClick = { reload += 1 }) { Text("Muat ulang") }
        }
        Text(
            if (downloadActive) {
                "Tunggu unduhan aktif selesai sebelum mencoba ulang antrean."
            } else {
                "Coba lagi manual selalu memproses semua item, tanpa backoff."
            },
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        error?.let {
            Text(it, color = MaterialTheme.colorScheme.error)
        }
        if (status.isNotBlank()) {
            Text(status, style = MaterialTheme.typography.bodySmall)
        }

        when {
            loading -> CircularProgressIndicator()
            items.isEmpty() -> EmptyText("Antrean gagal kosong.")
            else -> LazyColumn(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(items, key = { it.key }) { item ->
                    Card(modifier = Modifier.fillMaxWidth()) {
                        Column(
                            modifier = Modifier.padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            Text(
                                item.title.ifBlank { item.url },
                                fontWeight = FontWeight.SemiBold,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            if (item.episode > 0) {
                                Text(
                                    "Episode ${item.episode}",
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                            Text(
                                item.reason.ifBlank { "Alasan tidak tercatat" },
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.error,
                            )
                            Text(
                                "Percobaan: ${item.attempts}" +
                                    if (item.time.isNotBlank()) " · ${item.time}" else "",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }
        }
    }
}
