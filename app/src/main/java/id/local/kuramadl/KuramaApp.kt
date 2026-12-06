package id.local.kuramadl

import android.app.Application
import id.local.kuramadl.engine.EngineBridge
import id.local.kuramadl.notify.Notifications
import id.local.kuramadl.storage.StorageCoordinator
import id.local.kuramadl.work.Jobs

class KuramaApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Notifications.ensure(this)
        // Didaftarkan di Application, bukan Activity: unduhan WorkManager
        // bisa selesai saat aplikasi tertutup dan tetap harus disalin ke SAF.
        val bridge = EngineBridge.get(this)
        val storage = StorageCoordinator.get(this)
        bridge.addListener(storage::onEvent)
        // Pengganti `--watch`: jalan tiap 15 menit, juga tanpa membuka app.
        Jobs.scheduleWatch(this)
        // Worker akan berhenti sendiri bila kendali bot dimatikan.
        Jobs.scheduleTelegram(this)
    }
}
