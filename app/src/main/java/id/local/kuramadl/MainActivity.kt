package id.local.kuramadl

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.ui.KuramaTheme
import id.local.kuramadl.ui.SearchScreen

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Interpret Python baru dinyalakan saat pemanggilan pertama
        // (di thread IO), jadi aman dipanggil dari onCreate.
        val bridge = EngineBridge.get(this)
        setContent {
            KuramaTheme {
                SearchScreen(bridge)
            }
        }
    }
}
