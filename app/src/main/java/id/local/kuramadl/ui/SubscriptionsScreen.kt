package id.local.kuramadl.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import id.local.kuramadl.R
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.engine.EngineModels
import id.local.kuramadl.engine.EngineOptions
import id.local.kuramadl.engine.SubscriptionEntry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

@Composable
fun SubscriptionsScreen(
    bridge: EngineBridge,
    modifier: Modifier = Modifier,
) {
    val scope = rememberCoroutineScope()
    var items by remember { mutableStateOf<List<SubscriptionEntry>>(emptyList()) }
    var options by remember { mutableStateOf<EngineOptions?>(null) }
    var loading by remember { mutableStateOf(true) }
    var checking by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var reload by remember { mutableStateOf(0) }
    var showAdd by remember { mutableStateOf(false) }
    var adding by remember { mutableStateOf(false) }
    var editItem by remember { mutableStateOf<SubscriptionEntry?>(null) }
    var deleteItem by remember { mutableStateOf<SubscriptionEntry?>(null) }

    LaunchedEffect(reload) {
        loading = true
        error = null
        val result = withContext(Dispatchers.IO) {
            bridge.subscriptions() to bridge.options()
        }
        loading = false
        EngineModels.parseSubscriptions(result.first).fold(
            onSuccess = { items = it },
            onFailure = { error = it.message ?: "Daftar langganan gagal dibaca." },
        )
        EngineModels.parseOptions(result.second).onSuccess { options = it }
    }

    fun checkNow() {
        if (checking || adding) return
        checking = true
        error = null
        status = "Memeriksa langganan dan mengunduh episode baru…"
        scope.launch {
            val json = withContext(Dispatchers.IO) { bridge.watchSubscriptions() }
            checking = false
            val payload = runCatching { JSONObject(json) }.getOrNull()
            if (payload == null || !payload.optBoolean("ok")) {
                error = payload?.optString("error").orEmpty().ifBlank {
                    "Pemeriksaan langganan gagal."
                }
                status = ""
            } else {
                status = "Pemeriksaan selesai. Daftar diperbarui."
                reload += 1
            }
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Button(
                enabled = !checking && !adding,
                onClick = {
                    error = null
                    status = ""
                    showAdd = true
                },
            ) {
                Text("Tambah")
            }
            OutlinedButton(
                onClick = { checkNow() },
                enabled = !checking && !adding,
            ) {
                Text(if (checking) "Memeriksa…" else "Cek sekarang")
            }
            Spacer(Modifier.weight(1f))
            TextButton(onClick = { reload += 1 }) { Text("Muat ulang") }
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            StatusPill(
                text = "${items.size} langganan",
                tone = if (items.isEmpty()) PillTone.NEUTRAL else PillTone.ACCENT,
            )
            Text(
                "Cek otomatis tiap 15 menit. Mode notify hanya memberi " +
                    "notifikasi; mode off melewati anime.",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.weight(1f),
            )
        }

        if (checking) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                CircularProgressIndicator()
                Text("Proses bisa memakan waktu…")
            }
        }
        error?.let { NoticeBanner(it, isError = true) }
        if (status.isNotBlank()) {
            Text(status, style = MaterialTheme.typography.bodySmall)
        }

        if (loading) {
            CircularProgressIndicator()
        } else if (items.isEmpty()) {
            EmptyState(
                icon = R.drawable.ic_star_24,
                title = "Belum ada langganan",
                body = "Tambahkan dari URL anime di tab Cari atau dari halaman " +
                    "detail anime. Episode baru akan dicek otomatis.",
            )
        } else {
            LazyColumn(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                items(items, key = { it.key }) { item ->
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
                                    item.title,
                                    style = MaterialTheme.typography.titleSmall,
                                    maxLines = 2,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f),
                                )
                                StatusPill(
                                    modeLabel(item.mode),
                                    tone = when (item.mode) {
                                        "auto" -> PillTone.SUCCESS
                                        "notify" -> PillTone.ACCENT
                                        else -> PillTone.NEUTRAL
                                    },
                                )
                            }
                            Text(
                                listOf(item.quality, item.source)
                                    .filter { it.isNotBlank() }
                                    .joinToString(" · ")
                                    .ifBlank { "Kualitas dan sumber bawaan" },
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.primary,
                            )
                            Text(
                                "Episode ${item.lastEpisode} dari ${item.latestEpisode}" +
                                    if (item.maxEpisodes > 0) {
                                        " · batas ${item.maxEpisodes}/cek"
                                    } else {
                                        ""
                                    },
                                style = MaterialTheme.typography.bodySmall,
                            )
                            if (item.lastChecked.isNotBlank()) {
                                Text(
                                    "Terakhir dicek: ${item.lastChecked}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                OutlinedButton(onClick = { editItem = item }) {
                                    Text("Ubah")
                                }
                                TextButton(onClick = { deleteItem = item }) {
                                    Text("Hapus")
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (showAdd) {
        AddSubscriptionDialog(
            busy = adding,
            message = error,
            onDismiss = {
                if (!adding) {
                    showAdd = false
                    error = null
                }
            },
            onConfirm = { url ->
                if (!adding) {
                    adding = true
                    error = null
                    scope.launch {
                        try {
                            val request = JSONObject().put("url", url).toString()
                            val json = withContext(Dispatchers.IO) {
                                bridge.subscriptionAdd(request)
                            }
                            EngineModels.parseSubscriptionResult(json).fold(
                                onSuccess = { result ->
                                    showAdd = false
                                    error = null
                                    status = when {
                                        result.existing ->
                                            "Sudah berlangganan anime ini."
                                        result.added -> "Langganan ditambahkan."
                                        else -> "Langganan tidak berubah."
                                    }
                                    reload += 1
                                },
                                onFailure = {
                                    error = it.message
                                        ?: "Gagal menambah langganan."
                                },
                            )
                        } finally {
                            adding = false
                        }
                    }
                }
            },
        )
    }

    editItem?.let { item ->
        EditSubscriptionDialog(
            item = item,
            options = options,
            onDismiss = { editItem = null },
            onConfirm = { requestJson ->
                scope.launch {
                    val json = withContext(Dispatchers.IO) {
                        bridge.subscriptionUpdate(requestJson)
                    }
                    val payload = runCatching { JSONObject(json) }.getOrNull()
                    if (payload == null || !payload.optBoolean("ok")) {
                        error = payload?.optString("error").orEmpty().ifBlank {
                            "Gagal mengubah langganan."
                        }
                    } else {
                        editItem = null
                        error = null
                        status = "Langganan diperbarui."
                        reload += 1
                    }
                }
            },
        )
    }

    deleteItem?.let { item ->
        AlertDialog(
            onDismissRequest = { deleteItem = null },
            title = { Text("Hapus langganan?") },
            text = { Text("${item.title} tidak akan dipantau lagi.") },
            confirmButton = {
                TextButton(
                    onClick = {
                        scope.launch {
                            val json = withContext(Dispatchers.IO) {
                                bridge.subscriptionRemove(item.key)
                            }
                            EngineModels.parseRemoved(json).fold(
                                onSuccess = { removed ->
                                    deleteItem = null
                                    error = null
                                    status = if (removed) {
                                        "Langganan dihapus."
                                    } else {
                                        "Langganan tidak ditemukan."
                                    }
                                    reload += 1
                                },
                                onFailure = {
                                    error = it.message ?: "Gagal menghapus langganan."
                                },
                            )
                        }
                    },
                ) {
                    Text("Hapus")
                }
            },
            dismissButton = {
                TextButton(onClick = { deleteItem = null }) { Text("Batal") }
            },
        )
    }
}

@Composable
private fun AddSubscriptionDialog(
    busy: Boolean,
    message: String?,
    onDismiss: () -> Unit,
    onConfirm: (String) -> Unit,
) {
    var url by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }

    AlertDialog(
        onDismissRequest = { if (!busy) onDismiss() },
        title = { Text("Tambah langganan") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "Tempel URL halaman anime. Engine akan mengambil judul dan " +
                        "daftar episode terbaru.",
                    style = MaterialTheme.typography.bodySmall,
                )
                OutlinedTextField(
                    value = url,
                    onValueChange = {
                        url = it
                        error = null
                    },
                    label = { Text("URL anime") },
                    singleLine = true,
                    enabled = !busy,
                    modifier = Modifier.fillMaxWidth(),
                )
                if (busy) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        CircularProgressIndicator()
                        Text("Mengambil info anime…")
                    }
                }
                (error ?: message)?.let {
                    Text(it, color = MaterialTheme.colorScheme.error)
                }
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy,
                onClick = {
                    val text = url.trim()
                    if (!text.startsWith("http://") &&
                        !text.startsWith("https://")
                    ) {
                        error = "URL harus diawali http:// atau https://."
                    } else {
                        onConfirm(text)
                    }
                },
            ) {
                Text(if (busy) "Menambah…" else "Tambah")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss, enabled = !busy) {
                Text("Batal")
            }
        },
    )
}

@Composable
private fun EditSubscriptionDialog(
    item: SubscriptionEntry,
    options: EngineOptions?,
    onDismiss: () -> Unit,
    onConfirm: (String) -> Unit,
) {
    var mode by remember { mutableStateOf(item.mode) }
    var maxEpisodes by remember { mutableStateOf(item.maxEpisodes.toString()) }
    var quality by remember { mutableStateOf(item.quality) }
    var source by remember { mutableStateOf(item.source) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(item.title) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                FieldLabel("Mode")
                ModeChips(selected = mode, onSelect = { mode = it })
                OutlinedTextField(
                    value = maxEpisodes,
                    onValueChange = { maxEpisodes = it.filter(Char::isDigit) },
                    label = { Text("Batas episode per cek (0 = semua)") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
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
            }
        },
        confirmButton = {
            TextButton(
                onClick = {
                    val request = JSONObject().apply {
                        put("key", item.key)
                        put("url", item.url)
                        put("mode", mode)
                        put("max_episodes", maxEpisodes.toIntOrNull() ?: 0)
                        put("quality", quality)
                        put("source", source)
                    }.toString()
                    onConfirm(request)
                },
            ) {
                Text("Simpan")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Batal") }
        },
    )
}
