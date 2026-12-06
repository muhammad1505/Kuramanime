package id.local.kuramadl.ui

import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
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
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import id.local.kuramadl.R
import id.local.kuramadl.engine.BackupResult
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.engine.EngineModels
import id.local.kuramadl.engine.SettingsData
import id.local.kuramadl.storage.StorageCoordinator
import id.local.kuramadl.work.Jobs
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File

/**
 * Tahap 6: pengaturan engine, token notifikasi (tanpa menampilkan nilai
 * tersimpan), dan backup/restore. Token hanya hidup di config.json privat
 * aplikasi; backup bawaan membuang token agar tidak ikut terbagikan.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    bridge: EngineBridge,
    storage: StorageCoordinator,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
) {
    BackHandler(onBack = onBack)
    var tab by rememberSaveable { mutableStateOf(0) }

    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = { Text("Pengaturan") },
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
                .fillMaxSize(),
        ) {
            TabRow(selectedTabIndex = tab) {
                Tab(
                    selected = tab == 0,
                    onClick = { tab = 0 },
                    text = { Text("Pengaturan") },
                )
                Tab(
                    selected = tab == 1,
                    onClick = { tab = 1 },
                    text = { Text("Backup") },
                )
            }
            when (tab) {
                0 -> SettingsTab(bridge, storage, Modifier.weight(1f))
                else -> BackupTab(bridge, Modifier.weight(1f))
            }
        }
    }
}

@Composable
private fun SettingsTab(
    bridge: EngineBridge,
    storage: StorageCoordinator,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var form by remember { mutableStateOf<SettingsForm?>(null) }
    var tokenSet by remember { mutableStateOf(false) }
    var webhookSet by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(true) }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var reload by remember { mutableStateOf(0) }

    LaunchedEffect(reload) {
        loading = true
        error = null
        val json = withContext(Dispatchers.IO) { bridge.settings() }
        loading = false
        EngineModels.parseSettings(json).fold(
            onSuccess = { data ->
                form = settingsForm(data)
                tokenSet = data.telegramTokenSet
                webhookSet = data.webhookSet
            },
            onFailure = {
                error = it.message ?: "Pengaturan tidak bisa dibaca."
            },
        )
    }

    fun save() {
        val f = form ?: return
        if (saving) return

        val threads = f.threads.toIntOrNull()
        if (threads == null || threads !in 1..16) {
            error = "Jumlah koneksi harus angka 1 sampai 16."
            return
        }
        val numeric = listOf(
            "Riwayat hari" to f.historyDays,
            "Ruang minimum" to f.minFreeMb,
            "Batas kecepatan" to f.speedLimitKb,
            "Umur .part" to f.partMaxAgeDays,
            "Batas episode langganan" to f.defaultSubMaxEpisodes,
            "Percobaan ulang" to f.retryMaxAttempts,
            "Jeda percobaan ulang" to f.retryBackoffMinutes,
        )
        val invalid = numeric.firstOrNull { (_, text) ->
            val value = text.toIntOrNull()
            value == null || value < 0
        }
        if (invalid != null) {
            error = "${invalid.first} harus angka 0 atau lebih."
            return
        }

        val site = f.siteUrl.trim()
        if (site.isNotEmpty() &&
            !site.startsWith("http://") &&
            !site.startsWith("https://")
        ) {
            error = "URL situs harus diawali http:// atau https://."
            return
        }

        if (f.telegramControl) {
            if (f.telegramChat.isBlank()) {
                error = "Isi Chat ID Telegram sebelum mengaktifkan kendali bot."
                return
            }
            if (f.clearTelegramToken ||
                (!tokenSet && f.telegramToken.isBlank())
            ) {
                error = "Kendali bot memerlukan token bot Telegram."
                return
            }
        }

        saving = true
        error = null
        status = "Menyimpan pengaturan…"
        scope.launch {
            val request = JSONObject().apply {
                put("quality", f.quality)
                put("source", f.source)
                put("parallel", f.parallel)
                put("threads", threads)
                put("history_days", f.historyDays.toInt())
                put("site_url", site)
                put("min_free_mb", f.minFreeMb.toInt())
                put("speed_limit_kb", f.speedLimitKb.toInt())
                put("part_max_age_days", f.partMaxAgeDays.toInt())
                put("file_template", f.fileTemplate)
                put("folder_template", f.folderTemplate)
                put("notify_enabled", f.notifyEnabled)
                put("notify_downloads", f.notifyDownloads)
                put("verify_media", f.verifyMedia)
                put("telegram_control", f.telegramControl)
                put("telegram_chat", f.telegramChat)
                put("default_sub_mode", f.defaultSubMode)
                put(
                    "default_sub_max_episodes",
                    f.defaultSubMaxEpisodes.toInt(),
                )
                put("retry_max_attempts", f.retryMaxAttempts.toInt())
                put(
                    "retry_backoff_minutes",
                    f.retryBackoffMinutes.toInt(),
                )
                put("clear_telegram_token", f.clearTelegramToken)
                put("clear_webhook", f.clearWebhook)
                if (f.telegramToken.isNotBlank()) {
                    put("telegram_token", f.telegramToken.trim())
                }
                if (f.webhook.isNotBlank()) {
                    put("webhook", f.webhook.trim())
                }
            }.toString()

            val json = withContext(Dispatchers.IO) {
                bridge.saveSettings(request)
            }
            saving = false
            EngineModels.parseSettings(json).fold(
                onSuccess = { data ->
                    form = settingsForm(data)
                    tokenSet = data.telegramTokenSet
                    webhookSet = data.webhookSet
                    if (data.telegramControl) {
                        Jobs.scheduleTelegram(context)
                    } else {
                        Jobs.cancelTelegram(context)
                    }
                    status = "Pengaturan disimpan."
                },
                onFailure = {
                    status = ""
                    error = it.message ?: "Pengaturan gagal disimpan."
                },
            )
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        when {
            loading -> {
                CircularProgressIndicator()
                Text("Membaca pengaturan…")
            }

            form == null -> {
                Text(
                    error ?: "Pengaturan tidak tersedia.",
                    color = MaterialTheme.colorScheme.error,
                )
                Button(onClick = { reload += 1 }) { Text("Coba lagi") }
            }

            else -> {
                val f = form!!
                Text(
                    "Perubahan berlaku untuk unduhan dan pemeriksaan berikutnya. " +
                        "Versi engine ${f.version}.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                StorageRow(storage)

                SectionCard("Unduhan") {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OptionDropdown(
                            label = "Kualitas bawaan",
                            options = f.qualities,
                            selected = f.quality,
                            onSelect = { form = f.copy(quality = it) },
                            modifier = Modifier.weight(1f),
                        )
                        OptionDropdown(
                            label = "Sumber bawaan",
                            options = f.sources,
                            selected = f.source,
                            onSelect = { form = f.copy(source = it) },
                            modifier = Modifier.weight(1f),
                        )
                    }
                    NumberField(
                        label = "Koneksi paralel (1-16)",
                        value = f.threads,
                        onValueChange = { form = f.copy(threads = it) },
                    )
                    SwitchRow(
                        title = "Unduhan paralel",
                        subtitle = "Matikan untuk single-stream yang lebih hemat koneksi.",
                        checked = f.parallel,
                        onCheckedChange = { form = f.copy(parallel = it) },
                    )
                    NumberField(
                        label = "Batas kecepatan KB/s (0 = tanpa batas)",
                        value = f.speedLimitKb,
                        onValueChange = { form = f.copy(speedLimitKb = it) },
                    )
                    NumberField(
                        label = "Sisa ruang minimum MB",
                        value = f.minFreeMb,
                        onValueChange = { form = f.copy(minFreeMb = it) },
                    )
                    NumberField(
                        label = "Hapus .part lebih lama dari (hari, 0 = nonaktif)",
                        value = f.partMaxAgeDays,
                        onValueChange = {
                            form = f.copy(partMaxAgeDays = it)
                        },
                    )
                    SwitchRow(
                        title = "Verifikasi file media",
                        subtitle = "Periksa hasil unduhan sebelum ditandai selesai. " +
                            "Sedikit lebih lambat, tetapi lebih aman.",
                        checked = f.verifyMedia,
                        onCheckedChange = {
                            form = f.copy(verifyMedia = it)
                        },
                    )
                }

                SectionCard("Nama file") {
                    OutlinedTextField(
                        value = f.folderTemplate,
                        onValueChange = {
                            form = f.copy(folderTemplate = it)
                        },
                        label = { Text("Template folder") },
                        supportingText = {
                            Text("Contoh: {anime}/{quality}. Kosong = {anime}.")
                        },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = f.fileTemplate,
                        onValueChange = { form = f.copy(fileTemplate = it) },
                        label = { Text("Template nama file (kosong = nama server)") },
                        supportingText = {
                            Text(
                                "Contoh: {anime} - {episode} [{quality}]. " +
                                    "Placeholder: {anime}, {episode}, {quality}, " +
                                    "{source}, {season}, {ext}."
                            )
                        },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                SectionCard("Situs") {
                    OutlinedTextField(
                        value = f.siteUrl,
                        onValueChange = { form = f.copy(siteUrl = it) },
                        label = { Text("URL situs (kosong = deteksi otomatis)") },
                        supportingText = {
                            Text(
                                "Biarkan kosong agar engine mencari domain aktif. " +
                                    "Isi hanya jika ingin memakai domain tertentu."
                            )
                        },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                SectionCard("Langganan") {
                    FieldLabel("Mode bawaan langganan baru")
                    ModeChips(
                        selected = f.defaultSubMode,
                        onSelect = { form = f.copy(defaultSubMode = it) },
                    )
                    NumberField(
                        label = "Batas episode per pemeriksaan (0 = semua)",
                        value = f.defaultSubMaxEpisodes,
                        onValueChange = {
                            form = f.copy(defaultSubMaxEpisodes = it)
                        },
                    )
                }

                SectionCard("Riwayat & antrean gagal") {
                    NumberField(
                        label = "Hapus riwayat lebih lama dari (hari, 0 = nonaktif)",
                        value = f.historyDays,
                        onValueChange = { form = f.copy(historyDays = it) },
                    )
                    NumberField(
                        label = "Percobaan ulang otomatis (0 = tanpa batas)",
                        value = f.retryMaxAttempts,
                        onValueChange = {
                            form = f.copy(retryMaxAttempts = it)
                        },
                    )
                    NumberField(
                        label = "Jeda antar percobaan (menit)",
                        value = f.retryBackoffMinutes,
                        onValueChange = {
                            form = f.copy(retryBackoffMinutes = it)
                        },
                    )
                }

                SectionCard("Notifikasi") {
                    SwitchRow(
                        title = "Aktifkan notifikasi",
                        subtitle = "Notifikasi Android tetap memerlukan izin sistem.",
                        checked = f.notifyEnabled,
                        onCheckedChange = {
                            form = f.copy(notifyEnabled = it)
                        },
                    )
                    SwitchRow(
                        title = "Beri tahu saat unduhan selesai",
                        checked = f.notifyDownloads,
                        onCheckedChange = {
                            form = f.copy(notifyDownloads = it)
                        },
                    )
                    SwitchRow(
                        title = "Kendali bot Telegram",
                        subtitle = "Cari anime, mulai unduh, cek status, atur " +
                            "langganan, dan coba ulang antrean lewat chat. " +
                            "Hanya Chat ID pemilik yang dilayani.",
                        checked = f.telegramControl,
                        onCheckedChange = {
                            form = f.copy(telegramControl = it)
                        },
                    )
                    Text(
                        "Polling bot berjalan di latar belakang lewat " +
                            "WorkManager. Android dapat menundanya saat hemat " +
                            "baterai; perintah akan diproses saat jaringan dan " +
                            "kuota eksekusi tersedia.",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    OutlinedButton(
                        onClick = {
                            scope.launch {
                                status = "Mengirim pesan uji…"
                                error = null
                                val json = withContext(Dispatchers.IO) {
                                    bridge.telegramTest()
                                }
                                val payload = runCatching {
                                    JSONObject(json)
                                }.getOrNull()
                                if (payload != null &&
                                    payload.optBoolean("ok")
                                ) {
                                    status = "Pesan uji terkirim ke chat Telegram."
                                } else {
                                    status = ""
                                    error = payload?.optString("error")
                                        .orEmpty()
                                        .ifBlank {
                                            "Pesan uji gagal dikirim."
                                        }
                                }
                            }
                        },
                        enabled = !saving,
                    ) {
                        Text("Kirim pesan uji")
                    }
                    OutlinedTextField(
                        value = f.telegramChat,
                        onValueChange = { form = f.copy(telegramChat = it) },
                        label = { Text("Chat ID Telegram") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = f.telegramToken,
                        onValueChange = {
                            form = f.copy(
                                telegramToken = it,
                                clearTelegramToken = false,
                            )
                        },
                        label = { Text("Token bot Telegram") },
                        placeholder = {
                            Text(
                                if (tokenSet) {
                                    "Tersimpan; kosongkan untuk mempertahankan"
                                } else {
                                    "Belum ada token"
                                }
                            )
                        },
                        visualTransformation = PasswordVisualTransformation(),
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            when {
                                f.clearTelegramToken ->
                                    "Token akan dihapus saat disimpan."
                                tokenSet ->
                                    "Token tersimpan di penyimpanan privat aplikasi."
                                else -> "Belum ada token tersimpan."
                            },
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.weight(1f),
                        )
                        TextButton(
                            onClick = {
                                form = f.copy(
                                    telegramToken = "",
                                    clearTelegramToken = !f.clearTelegramToken,
                                )
                            },
                        ) {
                            Text(
                                if (f.clearTelegramToken) {
                                    "Batal hapus"
                                } else {
                                    "Hapus token"
                                }
                            )
                        }
                    }
                    OutlinedTextField(
                        value = f.webhook,
                        onValueChange = {
                            form = f.copy(
                                webhook = it,
                                clearWebhook = false,
                            )
                        },
                        label = { Text("URL webhook") },
                        placeholder = {
                            Text(
                                if (webhookSet) {
                                    "Tersimpan; kosongkan untuk mempertahankan"
                                } else {
                                    "Belum ada webhook"
                                }
                            )
                        },
                        visualTransformation = PasswordVisualTransformation(),
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            when {
                                f.clearWebhook ->
                                    "Webhook akan dihapus saat disimpan."
                                webhookSet ->
                                    "Webhook tersimpan di penyimpanan privat aplikasi."
                                else -> "Belum ada webhook tersimpan."
                            },
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.weight(1f),
                        )
                        TextButton(
                            onClick = {
                                form = f.copy(
                                    webhook = "",
                                    clearWebhook = !f.clearWebhook,
                                )
                            },
                        ) {
                            Text(
                                if (f.clearWebhook) {
                                    "Batal hapus"
                                } else {
                                    "Hapus webhook"
                                }
                            )
                        }
                    }
                }

                error?.let {
                    Text(it, color = MaterialTheme.colorScheme.error)
                }
                if (status.isNotBlank()) {
                    Text(status, style = MaterialTheme.typography.bodySmall)
                }
                Row(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Button(onClick = { save() }, enabled = !saving) {
                        Text(if (saving) "Menyimpan…" else "Simpan")
                    }
                    OutlinedButton(
                        onClick = { reload += 1 },
                        enabled = !saving,
                    ) {
                        Text("Muat ulang")
                    }
                }
                Text(
                    "Token tidak pernah ditampilkan kembali setelah disimpan. " +
                        "File konfigurasi dilindungi penyimpanan privat " +
                        "aplikasi dan allowBackup=false.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun BackupTab(
    bridge: EngineBridge,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var includeSecrets by remember { mutableStateOf(false) }
    var lastBackup by remember { mutableStateOf<BackupResult?>(null) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var status by remember { mutableStateOf("") }
    var restoreUri by remember { mutableStateOf<Uri?>(null) }

    val createDocument = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument("application/zip")
    ) { uri ->
        val backup = lastBackup
        if (uri == null) {
            if (backup != null) {
                status = "Backup dibuat di folder privat; ekspor dibatalkan."
            }
            return@rememberLauncherForActivityResult
        }
        if (backup == null) return@rememberLauncherForActivityResult

        busy = true
        error = null
        scope.launch {
            runCatching {
                withContext(Dispatchers.IO) {
                    context.contentResolver.openOutputStream(uri)?.use { output ->
                        File(backup.path).inputStream().use { input ->
                            input.copyTo(output)
                        }
                    } ?: throw IllegalStateException(
                        "Tujuan ekspor tidak bisa dibuka."
                    )
                }
            }.onSuccess {
                status = "Backup diekspor (${formatBytes(backup.size)})."
            }.onFailure {
                error = it.message ?: "Ekspor backup gagal."
            }
            busy = false
        }
    }

    val openDocument = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument()
    ) { uri: Uri? ->
        if (uri != null) {
            restoreUri = uri
            error = null
            status = ""
        }
    }

    fun createBackup() {
        if (busy) return
        busy = true
        error = null
        status = "Membuat backup…"
        scope.launch {
            val request = JSONObject()
                .put("include_secrets", includeSecrets)
                .toString()
            val json = withContext(Dispatchers.IO) {
                bridge.createBackup(request)
            }
            busy = false
            EngineModels.parseBackup(json).fold(
                onSuccess = { result ->
                    lastBackup = result
                    status = "Backup dibuat. Pilih lokasi ekspor."
                    createDocument.launch(result.name)
                },
                onFailure = {
                    status = ""
                    error = it.message ?: "Backup gagal dibuat."
                },
            )
        }
    }

    fun restore(uri: Uri) {
        if (busy) return
        busy = true
        error = null
        status = "Memulihkan backup…"
        scope.launch {
            val target = File(
                bridge.configDir(),
                "backups/restore-upload-${System.currentTimeMillis()}.zip",
            )
            val result = runCatching {
                withContext(Dispatchers.IO) {
                    target.parentFile?.mkdirs()
                    context.contentResolver.openInputStream(uri)?.use { input ->
                        target.outputStream().use { output ->
                            input.copyTo(output)
                        }
                    } ?: throw IllegalStateException(
                        "File backup tidak bisa dibaca."
                    )
                }
                val json = withContext(Dispatchers.IO) {
                    bridge.restoreBackup(
                        JSONObject().put("path", target.path).toString()
                    )
                }
                EngineModels.parseRestore(json).getOrThrow()
            }
            busy = false
            result.onSuccess {
                restoreUri = null
                status = "Backup dipulihkan. Tutup Pengaturan agar layar " +
                    "lain memuat data baru."
            }.onFailure {
                target.delete()
                status = ""
                error = it.message ?: "Restore backup gagal."
            }
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        SectionCard("Buat backup") {
            Text(
                "Backup berisi pengaturan, langganan, riwayat unduhan, dan " +
                    "antrean gagal dalam satu file ZIP. Pilihan folder tujuan " +
                    "(SAF) tidak ikut karena disimpan oleh Android.",
                style = MaterialTheme.typography.bodySmall,
            )
            SwitchRow(
                title = "Sertakan token notifikasi",
                subtitle = "Bawaan mati agar file backup tidak membocorkan token.",
                checked = includeSecrets,
                onCheckedChange = { includeSecrets = it },
            )
            if (includeSecrets) {
                Text(
                    "Peringatan: backup akan memuat token Telegram/webhook " +
                        "dalam bentuk teks biasa. Simpan hanya di tempat aman.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                )
            }
            Button(onClick = { createBackup() }, enabled = !busy) {
                Text(if (busy) "Memproses…" else "Buat & ekspor backup")
            }
            lastBackup?.let { backup ->
                Text(
                    "Terakhir dibuat: ${backup.name} (${formatBytes(backup.size)})",
                    style = MaterialTheme.typography.labelSmall,
                )
                if (backup.includesSecrets) {
                    Text(
                        "File backup ini memuat token. Ekspor hanya ke " +
                            "lokasi yang aman.",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.error,
                    )
                }
                OutlinedButton(
                    onClick = { createDocument.launch(backup.name) },
                    enabled = !busy,
                ) {
                    Text("Ekspor lagi")
                }
            }
        }

        SectionCard("Pulihkan backup") {
            Text(
                "Pilih file ZIP hasil ekspor aplikasi ini. Data saat ini " +
                    "diamankan otomatis ke folder backups sebelum ditimpa.",
                style = MaterialTheme.typography.bodySmall,
            )
            Text(
                "Token Telegram/webhook yang sedang tersimpan tetap " +
                    "dipertahankan bila file backup tidak memuatnya.",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            OutlinedButton(
                onClick = {
                    openDocument.launch(
                        arrayOf(
                            "application/zip",
                            "application/octet-stream",
                            "application/x-zip-compressed",
                        )
                    )
                },
                enabled = !busy,
            ) {
                Text("Pilih file backup")
            }
        }

        if (busy) {
            Row(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                CircularProgressIndicator()
                Text("Bekerja…")
            }
        }
        error?.let {
            Text(it, color = MaterialTheme.colorScheme.error)
        }
        if (status.isNotBlank()) {
            Text(status, style = MaterialTheme.typography.bodySmall)
        }
        Text(
            "Restore tidak mengubah file video yang sudah ada. Setelah " +
                "restore, tutup Pengaturan agar layar lain memuat data baru.",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }

    restoreUri?.let { uri ->
        AlertDialog(
            onDismissRequest = { if (!busy) restoreUri = null },
            title = { Text("Pulihkan backup?") },
            text = {
                Text(
                    "Pengaturan, langganan, riwayat, dan antrean gagal saat " +
                        "ini akan ditimpa. Engine membuat cadangan pengaman " +
                        "data lama lebih dulu."
                )
            },
            confirmButton = {
                TextButton(
                    enabled = !busy,
                    onClick = {
                        restoreUri = null
                        restore(uri)
                    },
                ) {
                    Text("Pulihkan")
                }
            },
            dismissButton = {
                TextButton(
                    enabled = !busy,
                    onClick = { restoreUri = null },
                ) {
                    Text("Batal")
                }
            },
        )
    }
}

@Composable
private fun SectionCard(
    title: String,
    content: @Composable ColumnScope.() -> Unit,
) {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceContainerLow,
        ),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text(title, style = MaterialTheme.typography.titleSmall)
            content()
        }
    }
}

@Composable
private fun SwitchRow(
    title: String,
    subtitle: String? = null,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(title)
            if (subtitle != null) {
                Text(
                    subtitle,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        Switch(checked = checked, onCheckedChange = onCheckedChange)
    }
}

@Composable
private fun NumberField(
    label: String,
    value: String,
    onValueChange: (String) -> Unit,
) {
    OutlinedTextField(
        value = value,
        onValueChange = { onValueChange(it.filter(Char::isDigit)) },
        label = { Text(label) },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        singleLine = true,
        modifier = Modifier.fillMaxWidth(),
    )
}

private data class SettingsForm(
    val version: String = "",
    val qualities: List<String> = emptyList(),
    val sources: List<String> = emptyList(),
    val quality: String = "",
    val source: String = "",
    val parallel: Boolean = true,
    val threads: String = "8",
    val historyDays: String = "0",
    val siteUrl: String = "",
    val minFreeMb: String = "200",
    val speedLimitKb: String = "0",
    val partMaxAgeDays: String = "0",
    val verifyMedia: Boolean = false,
    val fileTemplate: String = "",
    val folderTemplate: String = "{anime}",
    val notifyEnabled: Boolean = false,
    val notifyDownloads: Boolean = true,
    val telegramControl: Boolean = false,
    val telegramChat: String = "",
    val telegramToken: String = "",
    val webhook: String = "",
    val defaultSubMode: String = "auto",
    val defaultSubMaxEpisodes: String = "0",
    val retryMaxAttempts: String = "5",
    val retryBackoffMinutes: String = "30",
    val clearTelegramToken: Boolean = false,
    val clearWebhook: Boolean = false,
)

private fun settingsForm(data: SettingsData) = SettingsForm(
    version = data.version,
    qualities = data.qualities,
    sources = data.sources,
    quality = data.quality,
    source = data.source,
    parallel = data.parallel,
    threads = data.threads.toString(),
    historyDays = data.historyDays.toString(),
    siteUrl = data.siteUrl,
    minFreeMb = data.minFreeMb.toString(),
    speedLimitKb = data.speedLimitKb.toString(),
    partMaxAgeDays = data.partMaxAgeDays.toString(),
    verifyMedia = data.verifyMedia,
    fileTemplate = data.fileTemplate,
    folderTemplate = data.folderTemplate,
    notifyEnabled = data.notifyEnabled,
    notifyDownloads = data.notifyDownloads,
    telegramControl = data.telegramControl,
    telegramChat = data.telegramChat,
    telegramToken = "",
    webhook = "",
    defaultSubMode = data.defaultSubMode,
    defaultSubMaxEpisodes = data.defaultSubMaxEpisodes.toString(),
    retryMaxAttempts = data.retryMaxAttempts.toString(),
    retryBackoffMinutes = data.retryBackoffMinutes.toString(),
)
