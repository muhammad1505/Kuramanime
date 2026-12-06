package id.local.kuramadl.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import id.local.kuramadl.R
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

        if (snapshot.state == DownloadCenter.State.IDLE) {
            EmptyState(
                icon = R.drawable.ic_download_24,
                title = "Belum ada unduhan",
                body = "Cari anime di tab Cari, atau tempel URL episode/link " +
                    "langsung. File diunduh ke folder privat aplikasi, lalu " +
                    "disalin ke folder tujuan.",
                action = {
                    Button(onClick = onGoSearch) { Text("Cari anime") }
                },
            )
            return@Column
        }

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

        Text(
            "File diunduh ke folder privat aplikasi. Jika folder tujuan " +
                "dipilih, salinannya dikirim ke sana setelah selesai.",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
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
