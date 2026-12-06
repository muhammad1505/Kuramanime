package id.local.kuramadl.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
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
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.storage.StorageCoordinator
import id.local.kuramadl.work.Jobs
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

data class SearchItem(
    val title: String,
    val url: String,
    val meta: String,
    val type: String,
    val status: String,
)

/**
 * Contoh pemakaian jembatan: panggil engine.api.search() di thread latar,
 * tampilkan hasilnya. Layar lengkap menyusul pada Tahap 5.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SearchScreen(bridge: EngineBridge, storage: StorageCoordinator) {
    var query by remember { mutableStateOf("") }
    var items by remember { mutableStateOf<List<SearchItem>>(emptyList()) }
    var statusText by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var detail by remember { mutableStateOf<AnimeDetail?>(null) }
    var detailLoading by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val context = LocalContext.current

    fun runSearch() {
        val text = query.trim()
        if (text.isEmpty() || loading) return
        loading = true
        error = null
        statusText = "Mencari…"
        scope.launch {
            val json = withContext(Dispatchers.IO) { bridge.search(text) }
            loading = false
            parseSearch(json).fold(
                onSuccess = { result ->
                    items = result
                    statusText = if (result.isEmpty()) {
                        "Tidak ada hasil."
                    } else {
                        "${result.size} hasil"
                    }
                },
                onFailure = { failure ->
                    items = emptyList()
                    error = failure.message
                    statusText = ""
                },
            )
        }
    }

    Scaffold(
        topBar = { TopAppBar(title = { Text("Kurama DL") }) },
    ) { padding ->
        Column(
            modifier = Modifier
                .padding(padding)
                .fillMaxSize()
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            StorageRow(storage)

            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { Text("Cari anime atau tempel URL") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Button(
                onClick = { runSearch() },
                enabled = !loading && query.isNotBlank(),
            ) {
                Text(if (loading) "Mencari…" else "Cari")
            }

            if (loading) {
                CircularProgressIndicator()
            }
            error?.let {
                Text(it, color = MaterialTheme.colorScheme.error)
            }
            if (statusText.isNotEmpty()) {
                Text(statusText, style = MaterialTheme.typography.labelLarge)
            }

            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(items, key = { it.url }) { item ->
                    Card(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable {
                                detailLoading = true
                                error = null
                                scope.launch {
                                    val json = withContext(Dispatchers.IO) {
                                        bridge.animeInfo(item.url)
                                    }
                                    detailLoading = false
                                    parseAnime(json).fold(
                                        onSuccess = { detail = it },
                                        onFailure = { error = it.message },
                                    )
                                }
                            },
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
                        }
                    }
                }
            }

            if (detailLoading) {
                Text(
                    "Mengambil daftar episode…",
                    style = MaterialTheme.typography.bodySmall,
                )
            }

            detail?.let { info ->
                AlertDialog(
                    onDismissRequest = { detail = null },
                    title = { Text(info.title.ifBlank { "Anime" }) },
                    text = {
                        Text(
                            if (info.episodes.isEmpty()) {
                                "Tidak ada episode yang terbaca."
                            } else {
                                "${info.episodes.size} episode siap diunduh."
                            }
                        )
                    },
                    confirmButton = {
                        TextButton(
                            enabled = info.episodes.isNotEmpty(),
                            onClick = {
                                Jobs.enqueueDownload(context, info.toRequestJson())
                                detail = null
                                statusText = "Unduhan berjalan di latar belakang."
                            },
                        ) { Text("Unduh semua") }
                    },
                    dismissButton = {
                        TextButton(onClick = { detail = null }) { Text("Batal") }
                    },
                )
            }
        }
    }
}

private data class AnimeDetail(
    val title: String,
    val episodes: List<Pair<Int, String>>,
) {
    fun toRequestJson(): String = JSONObject().apply {
        put("title", title)
        put("skip_existing", true)
        put(
            "episodes",
            JSONArray().apply {
                episodes.forEach { (number, url) ->
                    put(
                        JSONObject().apply {
                            put("episode", number)
                            put("url", url)
                        }
                    )
                }
            },
        )
    }.toString()
}

private fun parseAnime(json: String): Result<AnimeDetail> = runCatching {
    val root = JSONObject(json)
    if (!root.optBoolean("ok")) {
        throw IllegalStateException(
            root.optString("error").ifBlank { "Info anime gagal diambil." }
        )
    }
    val data = root.getJSONObject("data")
    val episodes = data.optJSONArray("episodes") ?: JSONArray()
    AnimeDetail(
        title = data.optString("title"),
        episodes = (0 until episodes.length()).map { index ->
            val item = episodes.getJSONObject(index)
            item.optInt("episode") to item.optString("url")
        },
    )
}

private fun parseSearch(json: String): Result<List<SearchItem>> = runCatching {
    val root = JSONObject(json)
    if (!root.optBoolean("ok")) {
        throw IllegalStateException(
            root.optString("error").ifBlank { "Pencarian gagal." }
        )
    }
    val results = root.getJSONObject("data").optJSONArray("results") ?: JSONArray()
    (0 until results.length()).map { index ->
        val item = results.getJSONObject(index)
        SearchItem(
            title = item.optString("title"),
            url = item.optString("url"),
            meta = item.optString("meta"),
            type = item.optString("type"),
            status = item.optString("status"),
        )
    }
}
