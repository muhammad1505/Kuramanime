package id.local.kuramadl.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import id.local.kuramadl.download.DownloadCenter
import id.local.kuramadl.storage.StorageCoordinator

@Composable
fun DownloadsScreen(
    storage: StorageCoordinator,
    onGoSearch: () -> Unit,
    onOpenFailed: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val center = DownloadCenter.get(context)
    val snapshot by center.state.collectAsState()

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        StorageRow(storage)

        Text(
            "File diunduh ke folder privat aplikasi. Jika folder tujuan " +
                "dipilih, salinannya dikirim ke sana setelah selesai.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        if (snapshot.state == DownloadCenter.State.IDLE) {
            EmptyText(
                "Belum ada unduhan. Cari anime di tab Cari, atau tempel URL " +
                    "episode/link langsung di sana."
            )
            Button(onClick = onGoSearch) { Text("Cari anime") }
            return@Column
        }

        Card(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier.padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    snapshot.title.ifBlank { "Unduhan" },
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                Text(
                    stateLabel(snapshot.state),
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.primary,
                )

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
                            snapshot.percent?.let {
                                " · ${formatPercent(it)}"
                            }.orEmpty(),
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
                            OutlinedButton(onClick = { center.pause(context) }) {
                                Text("Jeda")
                            }
                            OutlinedButton(onClick = { center.cancel(context) }) {
                                Text("Batal")
                            }
                        }

                        DownloadCenter.State.PAUSED -> {
                            Button(
                                onClick = {
                                    center.resume(context)
                                },
                                enabled = !snapshot.requestJson.isNullOrBlank(),
                            ) {
                                Text("Lanjutkan")
                            }
                            OutlinedButton(onClick = { center.cancel(context) }) {
                                Text("Batal")
                            }
                        }

                        DownloadCenter.State.FAILED -> {
                            if (snapshot.failedEpisodes > 0) {
                                OutlinedButton(onClick = onOpenFailed) {
                                    Text("Antrean gagal")
                                }
                            }
                            Button(onClick = onGoSearch) { Text("Unduh lagi") }
                        }

                        DownloadCenter.State.CANCELLED -> {
                            Button(onClick = onGoSearch) { Text("Unduh lagi") }
                        }

                        DownloadCenter.State.COMPLETED -> {
                            if (snapshot.failedEpisodes > 0) {
                                OutlinedButton(onClick = onOpenFailed) {
                                    Text("Antrean gagal")
                                }
                            }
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
