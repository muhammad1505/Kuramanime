package id.local.kuramadl

import android.app.Application
import id.local.kuramadl.notify.Notifications
import id.local.kuramadl.work.Jobs

class KuramaApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Notifications.ensure(this)
        // Pengganti `--watch`: jalan tiap 15 menit, juga tanpa membuka app.
        Jobs.scheduleWatch(this)
    }
}
