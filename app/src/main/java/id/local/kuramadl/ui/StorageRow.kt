package id.local.kuramadl.ui

import android.content.Intent
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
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
import id.local.kuramadl.storage.StorageCoordinator
import id.local.kuramadl.storage.StoragePrefs

/**
 * Pemilih folder tujuan. Memakai SAF (OpenDocumentTree) sehingga tidak perlu
 * izin storage apa pun; izin akses folder disimpan agar tetap berlaku setelah
 * aplikasi ditutup.
 */
@Composable
fun StorageRow(coordinator: StorageCoordinator) {
    val context = LocalContext.current
    var label by remember { mutableStateOf(coordinator.prefs.label) }
    val status by coordinator.status.collectAsState()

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
        }
    }

    Column(modifier = Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text("Folder tujuan", style = MaterialTheme.typography.labelMedium)
                Text(label, style = MaterialTheme.typography.bodySmall)
            }
            TextButton(onClick = { picker.launch(null) }) {
                Text(if (coordinator.prefs.treeUri == null) "Pilih" else "Ganti")
            }
            if (coordinator.prefs.treeUri != null) {
                TextButton(onClick = {
                    coordinator.prefs.mode = StoragePrefs.Mode.PRIVATE
                    label = coordinator.prefs.label
                }) {
                    Text("Reset")
                }
            }
        }
        status?.let {
            Text(it, style = MaterialTheme.typography.bodySmall)
        }
        HorizontalDivider()
    }
}
