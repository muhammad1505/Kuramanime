package id.local.kuramadl

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.storage.StorageCoordinator
import id.local.kuramadl.ui.KuramaRoot
import id.local.kuramadl.ui.KuramaTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        // Interpret Python baru dinyalakan saat pemanggilan pertama
        // (di thread IO), jadi aman dipanggil dari onCreate.
        val bridge = EngineBridge.get(this)
        // Penyimpanan sudah mendengar kejadian {"type":"file"} dari
        // KuramaApp; di sini hanya untuk akses cepat dari layar.
        val storage = StorageCoordinator.get(this)

        setContent {
            KuramaTheme {
                NotificationPermission()
                KuramaRoot(bridge, storage)
            }
        }
    }
}

/** Minta izin POST_NOTIFICATIONS sekali (Android 13+). */
@Composable
private fun NotificationPermission() {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return

    val context = LocalContext.current
    val prefs = remember {
        context.getSharedPreferences("notifications", Context.MODE_PRIVATE)
    }
    val launcher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { }

    LaunchedEffect(Unit) {
        if (prefs.getBoolean("asked", false)) return@LaunchedEffect
        val granted = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.POST_NOTIFICATIONS,
        ) == PackageManager.PERMISSION_GRANTED
        if (!granted) {
            prefs.edit().putBoolean("asked", true).apply()
            launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
}
