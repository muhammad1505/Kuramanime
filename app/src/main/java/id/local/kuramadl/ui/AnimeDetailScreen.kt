package id.local.kuramadl.ui

import android.graphics.BitmapFactory
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import id.local.kuramadl.R
import id.local.kuramadl.download.DownloadCenter
import id.local.kuramadl.engine.AnimeInfo
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.engine.EngineModels
import id.local.kuramadl.engine.EngineOptions
import id.local.kuramadl.engine.EpisodeEntry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AnimeDetailScreen(
    bridge: EngineBridge,
    animeUrl: String,
    onBack: () -> Unit,
    onStartedDownload: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var info by remember { mutableStateOf<AnimeInfo?>(null) }
    var options by remember { mutableStateOf<EngineOptions?>(null) }
    var downloadedKeys by remember { mutableStateOf<Set<String>>(emptySet()) }
    var selected by remember { mutableStateOf<Set<Int>>(emptySet()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var reload by remember { mutableStateOf(0) }
    var showDownload by remember { mutableStateOf(false) }
    var showSubscribe by remember { mutableStateOf(false) }
    var showRange by remember { mutableStateOf(false) }

    BackHandler(onBack = onBack)

    LaunchedEffect(animeUrl, reload) {
        loading = true
        error = null
        status = ""
        val result = withContext(Dispatchers.IO) {
            val infoJson = bridge.animeInfo(animeUrl)
            val historyJson = bridge.history()
            val optionsJson = bridge.options()
            Triple(infoJson, historyJson, optionsJson)
        }
        loading = false
        EngineModels.parseAnimeInfo(result.first).fold(
            onSuccess = { anime ->
                info = anime
                selected = emptySet()
            },
            onFailure = { failure ->
                error = failure.message ?: "Info anime gagal diambil."
            },
        )
        EngineModels.parseHistory(result.second).onSuccess { history ->
            downloadedKeys = history
                .map { EngineModels.historyKey(it.url) }
                .filter { it.isNotBlank() }
                .toSet()
        }
        EngineModels.parseOptions(result.third).onSuccess { options = it }
    }

    fun episodeDownloaded(episode: EpisodeEntry): Boolean =
        downloadedKeys.contains(EngineModels.historyKey(episode.url))

    fun toggle(number: Int) {
        selected = if (selected.contains(number)) {
            selected - number
        } else {
            selected + number
        }
    }

    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = {
                    Text(
                        info?.title?.ifBlank { "Detail anime" } ?: "Detail anime",
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(
                            painter = painterResource(R.drawable.ic_arrow_back_24),
                            contentDescription = "Kembali",
                        )
                    }
                },
            )
        },
    ) { padding ->
        Column(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            when {
                loading -> {
                    CircularProgressIndicator()
                    Text("Mengambil daftar episode…")
                }

                error != null -> {
                    Text(error.orEmpty(), color = MaterialTheme.colorScheme.error)
                    Button(onClick = { reload += 1 }) { Text("Coba lagi") }
                }

                info != null -> {
                    val anime = info!!
                    val downloadedCount = anime.episodes.count { episodeDownloaded(it) }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        AnimeCover(
                            url = anime.cover,
                            modifier = Modifier
                                .width(96.dp)
                                .height(136.dp),
                        )
                        Column(
                            modifier = Modifier.weight(1f),
                            verticalArrangement = Arrangement.spacedBy(7.dp),
                        ) {
                            Text(
                                anime.title,
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.SemiBold,
                                maxLines = 4,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Row(
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                StatusPill(
                                    "${anime.episodes.size} episode",
                                    tone = PillTone.ACCENT,
                                )
                                StatusPill(
                                    "$downloadedCount terunduh",
                                    tone = if (downloadedCount > 0) {
                                        PillTone.SUCCESS
                                    } else {
                                        PillTone.NEUTRAL
                                    },
                                )
                            }
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        OutlinedButton(
                            onClick = {
                                val all = anime.episodes.map { it.number }.toSet()
                                selected = if (selected.size == all.size) {
                                    emptySet()
                                } else {
                                    all
                                }
                            },
                        ) {
                            Text(
                                if (selected.size == anime.episodes.size) {
                                    "Kosongkan"
                                } else {
                                    "Pilih semua"
                                }
                            )
                        }
                        OutlinedButton(onClick = { showRange = true }) {
                            Text("Rentang")
                        }
                    }

                    if (anime.episodes.isEmpty()) {
                        EmptyState(
                            icon = R.drawable.ic_play_24,
                            title = "Episode belum tersedia",
                            body = "Halaman anime ini belum memuat daftar episode. " +
                                "Coba muat ulang beberapa saat lagi.",
                        )
                    } else {
                        LazyColumn(
                            modifier = Modifier.weight(1f),
                            verticalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            items(anime.episodes, key = { it.number }) { episode ->
                                val isDownloaded = episodeDownloaded(episode)
                                Card(
                                    colors = CardDefaults.cardColors(
                                        containerColor = MaterialTheme.colorScheme.surfaceContainerLow,
                                    ),
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .clickable { toggle(episode.number) },
                                ) {
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .padding(horizontal = 8.dp, vertical = 4.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Checkbox(
                                            checked = selected.contains(episode.number),
                                            onCheckedChange = { toggle(episode.number) },
                                        )
                                        Text(
                                            "Episode ${episode.number}",
                                            style = MaterialTheme.typography.bodyMedium,
                                            fontWeight = FontWeight.Medium,
                                            modifier = Modifier.weight(1f),
                                        )
                                        if (isDownloaded) {
                                            StatusPill(
                                                "Sudah ada",
                                                tone = PillTone.SUCCESS,
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }

                    if (status.isNotBlank()) {
                        Text(
                            status,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }

                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(
                            onClick = { showDownload = true },
                            enabled = selected.isNotEmpty(),
                        ) {
                            Text("Unduh (${selected.size})")
                        }
                        OutlinedButton(onClick = { showSubscribe = true }) {
                            Text("Langganan")
                        }
                    }
                    Text(
                        "MEGA dibatasi maksimal 6 koneksi oleh engine. " +
                            "Kualitas/sumber kosong berarti memakai pengaturan bawaan.",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }

    val anime = info
    if (showDownload && anime != null) {
        DownloadEpisodesDialog(
            anime = anime,
            selected = selected,
            options = options,
            onDismiss = { showDownload = false },
            onConfirm = { quality, source ->
                val episodes = anime.episodes
                    .filter { selected.contains(it.number) }
                    .sortedBy { it.number }
                val array = JSONArray()
                episodes.forEach { episode ->
                    array.put(
                        JSONObject().apply {
                            put("episode", episode.number)
                            put("url", episode.url)
                        }
                    )
                }
                val request = JSONObject().apply {
                    put("title", anime.title)
                    put("skip_existing", true)
                    put("quality", quality)
                    put("source", source)
                    put("episodes", array)
                }.toString()
                val message = DownloadCenter.get(context).start(context, request)
                if (message == null) {
                    showDownload = false
                    onStartedDownload()
                } else {
                    status = message
                }
            },
        )
    }

    if (showSubscribe && anime != null) {
        SubscribeDialog(
            anime = anime,
            options = options,
            onDismiss = { showSubscribe = false },
            onConfirm = { requestJson ->
                scope.launch {
                    val json = withContext(Dispatchers.IO) {
                        bridge.subscriptionAdd(requestJson)
                    }
                    EngineModels.parseSubscriptionResult(json).fold(
                        onSuccess = { result ->
                            showSubscribe = false
                            status = when {
                                result.existing -> "Sudah berlangganan anime ini."
                                result.added -> "Langganan ditambahkan."
                                else -> "Langganan tidak berubah."
                            }
                        },
                        onFailure = { failure ->
                            status = failure.message ?: "Gagal menambah langganan."
                        },
                    )
                }
            },
        )
    }

    if (showRange && anime != null) {
        RangeDialog(
            episodes = anime.episodes,
            onDismiss = { showRange = false },
            onSelect = { from, to ->
                selected = anime.episodes
                    .map { it.number }
                    .filter { it in from..to }
                    .toSet()
                showRange = false
            },
        )
    }
}

@Composable
private fun DownloadEpisodesDialog(
    anime: AnimeInfo,
    selected: Set<Int>,
    options: EngineOptions?,
    onDismiss: () -> Unit,
    onConfirm: (quality: String, source: String) -> Unit,
) {
    val qualities = options?.qualities.orEmpty()
    val sources = options?.sources.orEmpty()
    var quality by remember {
        mutableStateOf(options?.defaultQuality.orEmpty())
    }
    var source by remember {
        mutableStateOf(options?.defaultSource.orEmpty())
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Unduh episode") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("${selected.size} episode dipilih dari ${anime.title}.")
                if (qualities.isNotEmpty()) {
                    OptionDropdown(
                        label = "Kualitas",
                        options = qualities,
                        selected = quality,
                        onSelect = { quality = it },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                if (sources.isNotEmpty()) {
                    OptionDropdown(
                        label = "Sumber",
                        options = sources,
                        selected = source,
                        onSelect = { source = it },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                Text(
                    "Episode yang sudah ada di riwayat akan dilewati.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
        confirmButton = {
            TextButton(onClick = { onConfirm(quality, source) }) {
                Text("Mulai unduh")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Batal") }
        },
    )
}

@Composable
private fun SubscribeDialog(
    anime: AnimeInfo,
    options: EngineOptions?,
    onDismiss: () -> Unit,
    onConfirm: (String) -> Unit,
) {
    val latest = anime.episodes.maxOfOrNull { it.number } ?: 0
    var lastEpisode by remember { mutableStateOf(latest.toString()) }
    var maxEpisodes by remember {
        mutableStateOf((options?.defaultMaxEpisodes ?: 0).toString())
    }
    var quality by remember {
        mutableStateOf(options?.defaultQuality.orEmpty())
    }
    var source by remember {
        mutableStateOf(options?.defaultSource.orEmpty())
    }
    var mode by remember {
        mutableStateOf(options?.defaultMode ?: "auto")
    }
    var error by remember { mutableStateOf<String?>(null) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Langganan") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "Pantau episode baru setelah episode tertentu. Mode " +
                        "auto mengunduh; notify hanya memberi notifikasi.",
                    style = MaterialTheme.typography.bodySmall,
                )
                OutlinedTextField(
                    value = lastEpisode,
                    onValueChange = { lastEpisode = it.filter(Char::isDigit) },
                    label = { Text("Episode terakhir yang sudah ditonton") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = maxEpisodes,
                    onValueChange = { maxEpisodes = it.filter(Char::isDigit) },
                    label = { Text("Batas episode per cek (0 = semua)") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                FieldLabel("Mode")
                ModeChips(selected = mode, onSelect = { mode = it })
                if (options != null) {
                    OptionDropdown(
                        label = "Kualitas",
                        options = options.qualities,
                        selected = quality,
                        onSelect = { quality = it },
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OptionDropdown(
                        label = "Sumber",
                        options = options.sources,
                        selected = source,
                        onSelect = { source = it },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                error?.let {
                    Text(it, color = MaterialTheme.colorScheme.error)
                }
            }
        },
        confirmButton = {
            TextButton(
                onClick = {
                    val last = lastEpisode.toIntOrNull()
                    if (last == null) {
                        error = "Episode terakhir harus berupa angka."
                        return@TextButton
                    }
                    val request = JSONObject().apply {
                        put("url", anime.url)
                        put("anime_id", anime.animeId)
                        put("title", anime.title)
                        put("latest_episode", latest)
                        put("last_episode", last.coerceIn(0, latest))
                        put("max_episodes", maxEpisodes.toIntOrNull() ?: 0)
                        put("quality", quality)
                        put("source", source)
                        put("mode", mode)
                    }.toString()
                    onConfirm(request)
                },
            ) {
                Text("Simpan langganan")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Batal") }
        },
    )
}

@Composable
private fun AnimeCover(url: String, modifier: Modifier = Modifier) {
    var bitmap by remember(url) { mutableStateOf<ImageBitmap?>(null) }
    var failed by remember(url) { mutableStateOf(false) }

    LaunchedEffect(url) {
        if (url.isBlank()) {
            failed = true
            return@LaunchedEffect
        }
        bitmap = withContext(Dispatchers.IO) { loadCover(url) }
        failed = bitmap == null
    }

    Box(
        modifier = modifier
            .clip(RoundedCornerShape(14.dp))
            .background(MaterialTheme.colorScheme.surfaceContainerHigh),
        contentAlignment = Alignment.Center,
    ) {
        val image = bitmap
        when {
            image != null -> Image(
                bitmap = image,
                contentDescription = "Cover anime",
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )

            failed -> Icon(
                painter = painterResource(R.drawable.ic_play_24),
                contentDescription = null,
                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.size(26.dp),
            )

            else -> CircularProgressIndicator(
                modifier = Modifier.size(22.dp),
                strokeWidth = 2.dp,
            )
        }
    }
}

private fun loadCover(url: String): ImageBitmap? {
    var connection: java.net.HttpURLConnection? = null
    return try {
        val conn = (java.net.URL(url).openConnection()
            as java.net.HttpURLConnection).apply {
            connectTimeout = 10_000
            readTimeout = 20_000
            instanceFollowRedirects = true
            setRequestProperty(
                "User-Agent",
                "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 " +
                    "Chrome/120.0 Mobile Safari/537.36",
            )
        }
        connection = conn
        if (conn.responseCode !in 200..299) return null
        conn.inputStream.use { stream ->
            BitmapFactory.decodeStream(stream)?.asImageBitmap()
        }
    } catch (_: Exception) {
        null
    } finally {
        runCatching { connection?.disconnect() }
    }
}

@Composable
private fun RangeDialog(
    episodes: List<EpisodeEntry>,
    onDismiss: () -> Unit,
    onSelect: (Int, Int) -> Unit,
) {
    val first = episodes.minOfOrNull { it.number } ?: 1
    val last = episodes.maxOfOrNull { it.number } ?: first
    var from by remember { mutableStateOf(first.toString()) }
    var to by remember { mutableStateOf(last.toString()) }
    var error by remember { mutableStateOf<String?>(null) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Pilih rentang episode") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = from,
                    onValueChange = { from = it.filter(Char::isDigit) },
                    label = { Text("Dari episode") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    singleLine = true,
                )
                OutlinedTextField(
                    value = to,
                    onValueChange = { to = it.filter(Char::isDigit) },
                    label = { Text("Sampai episode") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    singleLine = true,
                )
                if (error != null) {
                    Text(error.orEmpty(), color = MaterialTheme.colorScheme.error)
                }
            }
        },
        confirmButton = {
            TextButton(
                onClick = {
                    val start = from.toIntOrNull()
                    val end = to.toIntOrNull()
                    if (start == null || end == null || start > end) {
                        error = "Rentang tidak valid."
                    } else {
                        onSelect(start, end)
                    }
                },
            ) {
                Text("Pilih")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Batal") }
        },
    )
}
