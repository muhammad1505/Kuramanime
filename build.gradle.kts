// Versi plugin sengaja dipatok supaya dapat dibangun ulang.
// Chaquopy 17.2.0 mendukung AGP 7.3 - 9.5 (lihat AGENTS.md Tahap 2).
plugins {
    id("com.android.application") version "8.9.2" apply false
    id("org.jetbrains.kotlin.android") version "2.1.10" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.1.10" apply false
    id("com.chaquo.python") version "17.2.0" apply false
}
