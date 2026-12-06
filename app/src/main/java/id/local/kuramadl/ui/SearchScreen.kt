package id.local.kuramadl.ui

import android.net.Uri
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import id.local.kuramadl.download.DownloadCenter
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.engine.EngineModels
import id.local.kuramadl.engine.MirrorLink
import id.local.kuramadl.engine.SearchItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

private val animePath = Regex("""/anime/\d+""", RegexOption.IGNORE_CASE)
private val episodePath = Regex("""/(episode|batch)/""", RegexOption.IGNORE_CASE)
private val episodeNumber = Regex("""/(episode|batch)/(\d+)""", RegexOption.IGNORE_CASE)

private val typeFilters = listOf("Semua", "TV", "Movie", "ONA", "OVA", "Special")
private val statusFilters = listOf("Semua", "SELESAI", "ONGOING")

@Composable
fun SearchScreen(
    bridge: EngineBridge,
    onOpenAnime: (String) -> Unit,
    onStartedDownload: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var query by remember { mutableStateOf("") }
    var results by remember { mutableStateOf<List<SearchItem>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var statusText by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var typeFilter by remember { mutableStateOf("Semua") }
    var statusFilter by remember { mutableStateOf("Semua") }
    var episodeUrl by remember { mutableStateOf<String?>(null) }
    var directUrl by remember { mutableStateOf<String?>(null) }

    val isUrl = query.trim().startsWith("http://") || query.trim().startsWith("https://")
    val filtered = results.filter { item ->
        val typeOk = typeFilter == "Semua" ||
            item.type.equals(typeFilter, ignoreCase = true)
        val statusOk = statusFilter == "Semua" ||
            item.status.contains(statusFilter, ignoreCase = true)
        typeOk && statusOk
    }

    fun fail(message: String) {
        error = message
        statusText = ""
    }

    fun runSearch() {
        val text = query.trim()
        if (text.isEmpty() || loading) return
        loading = true
        error = null
        statusText = "Mencari…"
        scope.launch {
            val json = withContext(Dispatchers.IO) { bridge.search(text) }
            loading = false
            EngineModels.parseSearch(json).fold(
                onSuccess = { result ->
                    results = result
                    statusText = if (result.isEmpty()) {
                        "Tidak ada hasil. Coba kata kunci lain."
                    } else {
                        "${result.size} hasil"
                    }
                },
                onFailure = { failure ->
                    results = emptyList()
                    fail(failure.message ?: "Pencarian gagal.")
                },
            )
        }
    }

    fun openInput() {
        val text = query.trim()
        if (text.isEmpty() || loading) return
        if (!text.startsWith("http://") && !text.startsWith("https://")) {
            runSearch()
            return
        }
        val path = runCatching { Uri.parse(text).path }.getOrNull().orEmpty()
        when {
            // Episode dulu: path-nya juga mengandung /anime/<id>.
            episodePath.containsMatchIn(path) -> episodeUrl = text
            animePath.containsMatchIn(path) -> onOpenAnime(text)
            else -> directUrl = text
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        OutlinedTextField(
            value = query,
            onValueChange = { query = it },
            placeholder = { Text("Cari anime atau tempel URL") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = { openInput() },
                enabled = !loading && query.isNotBlank(),
            ) {
                Text(
                    when {
                        loading -> "Mencari…"
                        isUrl -> "Buka URL"
                        else -> "Cari"
                    }
                )
            }
            if (query.isNotBlank() && !loading) {
                TextButton(onClick = {
                    query = ""
                    results = emptyList()
                    statusText = ""
                    error = null
                }) {
                    Text("Bersihkan")
                }
            }
        }

        FilterRow(
            label = "Tipe",
            options = typeFilters,
            selected = typeFilter,
            onSelect = { typeFilter = it },
        )
        FilterRow(
            label = "Status",
            options = statusFilters,
            selected = statusFilter,
            onSelect = { statusFilter = it },
        )

        if (loading) {
            CircularProgressIndicator()
        }
        error?.let {
            Text(it, color = MaterialTheme.colorScheme.error)
        }
        if (statusText.isNotEmpty()) {
            Text(
                statusText + if (results.isNotEmpty()) {
                    " · ${filtered.size} tampil"
                } else {
                    ""
                },
                style = MaterialTheme.typography.labelLarge,
            )
        }

        if (filtered.isEmpty()) {
            EmptyText(
                if (results.isEmpty()) {
                    "Hasil pencarian muncul di sini. URL anime membuka detail " +
                        "episode; URL episode/link langsung bisa diunduh."
                } else {
                    "Tidak ada hasil yang cocok dengan filter."
                }
            )
        } else {
            LazyColumn(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(filtered, key = { it.url }) { item ->
                    Card(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { onOpenAnime(item.url) },
                    ) {
                        Column(Modifier.padding(12.dp)) {
                            Text(
                                text = item.title,
                                fontWeight = FontWeight.SemiBold,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            if (item.meta.isNotEmpty()) {
                                Text(
                                    text = item.meta,
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                            val tags = listOf(item.type, item.status)
                                .filter { it.isNotBlank() }
                                .joinToString(" · ")
                            if (tags.isNotEmpty()) {
                                Text(
                                    text = tags,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.primary,
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    episodeUrl?.let { url ->
        EpisodeLinkDialog(
            bridge = bridge,
            episodeUrl = url,
            onDismiss = { episodeUrl = null },
            onDownload = { request ->
                val message = DownloadCenter.get(context).start(context, request)
                if (message == null) {
                    episodeUrl = null
                    onStartedDownload()
                } else {
                    episodeUrl = null
                    fail(message)
                }
            },
        )
    }

    directUrl?.let { url ->
        DirectLinkDialog(
            url = url,
            onDismiss = { directUrl = null },
            onDownload = { request ->
                val message = DownloadCenter.get(context).start(context, request)
                if (message == null) {
                    directUrl = null
                    onStartedDownload()
                } else {
                    directUrl = null
                    fail(message)
                }
            },
        )
    }
}

@Composable
private fun FilterRow(
    label: String,
    options: List<String>,
    selected: String,
    onSelect: (String) -> Unit,
) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(
            label,
            style = MaterialTheme.typography.labelMedium,
            modifier = Modifier.padding(top = 10.dp),
        )
        Row(
            modifier = Modifier.horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            options.forEach { option ->
                FilterChip(
                    selected = selected == option,
                    onClick = { onSelect(option) },
                    label = { Text(option) },
                )
            }
        }
    }
}

@Composable
private fun EpisodeLinkDialog(
    bridge: EngineBridge,
    episodeUrl: String,
    onDismiss: () -> Unit,
    onDownload: (String) -> Unit,
) {
    var links by remember { mutableStateOf<List<MirrorLink>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(episodeUrl) {
        loading = true
        error = null
        val json = withContext(Dispatchers.IO) { bridge.episodeLinks(episodeUrl) }
        loading = false
        EngineModels.parseEpisodeLinks(json).fold(
            onSuccess = { links = it },
            onFailure = { error = it.message ?: "Link episode gagal diambil." },
        )
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Link episode") },
        text = {
            Column(
                modifier = Modifier
                    .heightIn(max = 360.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                when {
                    loading -> {
                        CircularProgressIndicator()
                        Text("Mengambil daftar mirror…")
                    }

                    error != null -> Text(
                        error.orEmpty(),
                        color = MaterialTheme.colorScheme.error,
                    )

                    links.isEmpty() -> Text(
                        "Tidak ada mirror yang terbaca. Episode baru kadang " +
                            "butuh beberapa menit sebelum link tersedia."
                    )

                    else -> {
                        Text(
                            "${links.size} mirror terbaca. Engine memilih " +
                                "mirror terbaik secara otomatis.",
                            style = MaterialTheme.typography.bodySmall,
                        )
                        links.forEach { link ->
                            Text(
                                "${link.label} · ${link.quality}",
                                style = MaterialTheme.typography.bodyMedium,
                            )
                            if (link.url.isNotBlank()) {
                                Text(
                                    link.url,
                                    style = MaterialTheme.typography.labelSmall,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(
                onClick = {
                    val number = episodeNumber.find(episodeUrl)
                        ?.groupValues?.getOrNull(2)?.toIntOrNull() ?: 1
                    val request = JSONObject().apply {
                        put("title", "")
                        put("skip_existing", true)
                        put(
                            "episodes",
                            JSONArray().put(
                                JSONObject().apply {
                                    put("episode", number)
                                    put("url", episodeUrl)
                                }
                            ),
                        )
                    }.toString()
                    onDownload(request)
                },
                enabled = !loading && links.isNotEmpty(),
            ) {
                Text("Unduh episode ini")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Batal") }
        },
    )
}

@Composable
private fun DirectLinkDialog(
    url: String,
    onDismiss: () -> Unit,
    onDownload: (String) -> Unit,
) {
    var title by remember { mutableStateOf("") }
    var filename by remember { mutableStateOf("") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Unduh link langsung") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    url,
                    style = MaterialTheme.typography.bodySmall,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it },
                    label = { Text("Judul/folder (opsional)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = filename,
                    onValueChange = { filename = it },
                    label = { Text("Nama file (opsional)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        },
        confirmButton = {
            TextButton(
                onClick = {
                    val request = JSONObject().apply {
                        put("title", title.trim())
                        put("filename", filename.trim())
                        put("skip_existing", true)
                        put(
                            "direct",
                            JSONObject().apply {
                                put("url", url)
                                put("name", filename.trim())
                            },
                        )
                    }.toString()
                    onDownload(request)
                },
            ) {
                Text("Unduh")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Batal") }
        },
    )
}
