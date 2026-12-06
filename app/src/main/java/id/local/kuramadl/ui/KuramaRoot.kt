package id.local.kuramadl.ui

import androidx.annotation.DrawableRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import id.local.kuramadl.R
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.storage.StorageCoordinator

private data class TabSpec(
    val label: String,
    val title: String,
    @DrawableRes val icon: Int,
)

private val tabs = listOf(
    TabSpec("Cari", "Pencarian", R.drawable.ic_search_24),
    TabSpec("Unduhan", "Unduhan", R.drawable.ic_download_24),
    TabSpec("Langganan", "Langganan", R.drawable.ic_star_24),
    TabSpec("Gagal", "Antrean gagal", R.drawable.ic_warning_24),
    TabSpec("Riwayat", "Riwayat & log", R.drawable.ic_history_24),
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

    val current = tabs[tab.coerceIn(0, tabs.lastIndex)]

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                    titleContentColor = MaterialTheme.colorScheme.onSurface,
                ),
                title = {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        BrandMark()
                        Column {
                            Text("Kurama DL", style = MaterialTheme.typography.titleMedium)
                            Text(
                                current.title,
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                },
                actions = {
                    IconButton(onClick = { settingsOpen = true }) {
                        Icon(
                            painter = painterResource(R.drawable.ic_settings_24),
                            contentDescription = "Pengaturan",
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                },
            )
        },
        bottomBar = {
            Column {
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f))
                NavigationBar(
                    containerColor = MaterialTheme.colorScheme.surfaceContainerLow,
                    tonalElevation = 0.dp,
                ) {
                    tabs.forEachIndexed { index, spec ->
                        NavigationBarItem(
                            selected = tab == index,
                            onClick = { tab = index },
                            icon = {
                                Icon(
                                    painter = painterResource(spec.icon),
                                    contentDescription = null,
                                    modifier = Modifier.padding(1.dp),
                                )
                            },
                            label = {
                                Text(
                                    spec.label,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    style = MaterialTheme.typography.labelSmall,
                                )
                            },
                            colors = NavigationBarItemDefaults.colors(
                                selectedIconColor = MaterialTheme.colorScheme.onPrimaryContainer,
                                selectedTextColor = MaterialTheme.colorScheme.onSurface,
                                indicatorColor = MaterialTheme.colorScheme.primaryContainer,
                                unselectedIconColor = MaterialTheme.colorScheme.onSurfaceVariant,
                                unselectedTextColor = MaterialTheme.colorScheme.onSurfaceVariant,
                            ),
                        )
                    }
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
