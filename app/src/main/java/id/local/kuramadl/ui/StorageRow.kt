package id.local.kuramadl.ui

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import id.local.kuramadl.storage.StorageCoordinator
import id.local.kuramadl.storage.StoragePrefs

/**
 * Pemilih penyimpanan. Bawaan mengikuti SamehadakuDL: `Download/KuramaDL`
 * lewat MediaStore pada Android 10+, tanpa izin tambahan. Android 8-9 baru
 * meminta izin WRITE_EXTERNAL_STORAGE setelah pengguna menekan tombol, dan
 * folder SAF tetap dipilih manual lewat dialog sistem.
 */
@Composable
fun StorageRow(coordinator: StorageCoordinator) {
    val context = LocalContext.current
    val legacy = Build.VERSION.SDK_INT < Build.VERSION_CODES.Q

    fun storageGranted(): Boolean = !legacy || ContextCompat.checkSelfPermission(
        context,
        Manifest.permission.WRITE_EXTERNAL_STORAGE,
    ) == PackageManager.PERMISSION_GRANTED

    var label by remember { mutableStateOf(coordinator.prefs.label) }
    var status by remember { mutableStateOf<String?>(null) }
    var granted by remember { mutableStateOf(storageGranted()) }
    var denied by remember { mutableStateOf(false) }
    var permanentlyDenied by remember { mutableStateOf(false) }
    val coordinatorStatus by coordinator.status.collectAsState()

    val permission = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { allowed ->
        granted = allowed
        denied = !allowed
        permanentlyDenied = !allowed &&
            (context as? Activity)?.let { activity ->
                !ActivityCompat.shouldShowRequestPermissionRationale(
                    activity,
                    Manifest.permission.WRITE_EXTERNAL_STORAGE,
                )
            } == true
        if (allowed) {
            coordinator.prefs.mode = StoragePrefs.Mode.PUBLIC
            label = coordinator.prefs.label
            status = "Izin penyimpanan diberikan. File baru disimpan ke " +
                "Download/KuramaDL."
        } else {
            status = "Izin ditolak. File baru tetap di folder privat aplikasi; " +
                "pilih folder tujuan lewat SAF jika ingin menyalinnya."
        }
    }

    val picker = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocumentTree()
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or
                        Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                )
            }
            coordinator.prefs.treeUri = uri
            label = coordinator.prefs.label
            status = "Folder tujuan disimpan. File baru disalin ke folder ini."
        }
    }

    fun useDefault() {
        // Baca ulang izin, mis. setelah pengguna kembali dari pengaturan aplikasi.
        granted = storageGranted()
        if (legacy && !granted) {
            denied = false
            status = null
            permission.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
        } else {
            coordinator.prefs.mode = StoragePrefs.Mode.PUBLIC
            label = coordinator.prefs.label
            status = "File baru disimpan ke Download/KuramaDL."
        }
    }

    Column(
        modifier = Modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Text("Penyimpanan", style = MaterialTheme.typography.labelMedium)
        Text(label, style = MaterialTheme.typography.bodySmall)
        Text(
            if (legacy) {
                "Android 8–9 meminta izin akses penyimpanan hanya setelah Anda " +
                    "menekan Default. Tanpa izin, file tetap aman di folder privat."
            } else {
                "Android 10+ menyimpan ke Download/KuramaDL lewat MediaStore " +
                    "tanpa izin tambahan. Folder lain bisa dipilih manual."
            },
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            TextButton(onClick = { useDefault() }) {
                Text("Default")
            }
            TextButton(onClick = { picker.launch(null) }) {
                Text(
                    if (coordinator.prefs.mode == StoragePrefs.Mode.SAF) {
                        "Ganti folder"
                    } else {
                        "Pilih folder"
                    }
                )
            }
        }
        if (legacy && !granted) {
            Text(
                when {
                    permanentlyDenied ->
                        "Izin diblokir. Buka pengaturan aplikasi, pilih Izin, lalu " +
                            "izinkan akses penyimpanan."
                    denied ->
                        "Izin ditolak. Anda bisa memberikannya lagi lewat tombol " +
                            "di bawah atau pengaturan aplikasi."
                    else ->
                        "Izin akses penyimpanan belum diberikan."
                },
                style = MaterialTheme.typography.labelSmall,
                color = if (denied) {
                    MaterialTheme.colorScheme.error
                } else {
                    MaterialTheme.colorScheme.onSurfaceVariant
                },
            )
            TextButton(onClick = {
                if (permanentlyDenied) {
                    runCatching {
                        context.startActivity(
                            Intent(
                                Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                Uri.fromParts("package", context.packageName, null),
                            )
                        )
                    }
                } else {
                    denied = false
                    permission.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                }
            }) {
                Text(
                    if (permanentlyDenied) {
                        "Buka pengaturan aplikasi"
                    } else {
                        "Izinkan akses penyimpanan"
                    }
                )
            }
        }
        (status ?: coordinatorStatus)?.let {
            Text(it, style = MaterialTheme.typography.bodySmall)
        }
        HorizontalDivider()
    }
}
