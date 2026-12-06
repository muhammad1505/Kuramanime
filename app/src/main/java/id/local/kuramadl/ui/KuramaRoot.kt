package id.local.kuramadl.ui

import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.storage.StorageCoordinator

private val tabs = listOf(
    "Cari" to "⌕",
    "Unduhan" to "↓",
    "Langganan" to "★",
    "Gagal" to "!",
    "Riwayat" to "≡",
)

private val titles = listOf(
    "Kurama DL",
    "Unduhan",
    "Langganan",
    "Antrean gagal",
    "Riwayat & Log",
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun KuramaRoot(
    bridge: EngineBridge,
    storage: StorageCoordinator,
) {
    var tab by rememberSaveable { mutableStateOf(0) }
    var animeUrl by rememberSaveable { mutableStateOf<String?>(null) }
    var settingsOpen by rememberSaveable { mutableStateOf(false) }

    val detailUrl = animeUrl
    if (detailUrl != null) {
        AnimeDetailScreen(
            bridge = bridge,
            animeUrl = detailUrl,
            onBack = { animeUrl = null },
            onStartedDownload = {
                animeUrl = null
                tab = 1
            },
        )
        return
    }

    if (settingsOpen) {
        SettingsScreen(
            bridge = bridge,
            storage = storage,
            onBack = { settingsOpen = false },
        )
        return
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(titles[tab.coerceIn(0, titles.lastIndex)]) },
                actions = {
                    TextButton(onClick = { settingsOpen = true }) {
                        Text("Atur")
                    }
                },
            )
        },
        bottomBar = {
            NavigationBar {
                tabs.forEachIndexed { index, (label, marker) ->
                    NavigationBarItem(
                        selected = tab == index,
                        onClick = { tab = index },
                        icon = { Text(marker) },
                        label = { Text(label) },
                    )
                }
            }
        },
    ) { padding ->
        val contentModifier = Modifier.padding(padding)
        when (tab) {
            0 -> SearchScreen(
                bridge = bridge,
                onOpenAnime = { animeUrl = it },
                onStartedDownload = { tab = 1 },
                modifier = contentModifier,
            )

            1 -> DownloadsScreen(
                storage = storage,
                onGoSearch = { tab = 0 },
                onOpenFailed = { tab = 3 },
                modifier = contentModifier,
            )

            2 -> SubscriptionsScreen(
                bridge = bridge,
                modifier = contentModifier,
            )

            3 -> FailedScreen(
                bridge = bridge,
                modifier = contentModifier,
            )

            else -> HistoryLogScreen(
                bridge = bridge,
                modifier = contentModifier,
            )
        }
    }
}
