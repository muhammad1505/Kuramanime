plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

android {
    namespace = "id.local.kuramadl"
    compileSdk = 35

    defaultConfig {
        applicationId = "id.local.kuramadl"
        // Chaquopy 17.2.0 minimal API 24; SAF + MediaStore aman di 26.
        minSdk = 26
        targetSdk = 35
        versionCode = 3
        versionName = "1.0.2"

        ndk {
            // Hanya arm64-v8a: perangkat pemakaian pribadi dan mayoritas
            // Android modern. x86_64 (emulator) dihapus untuk memangkas
            // sekitar setengah ukuran APK.
            abiFilters += listOf("arm64-v8a")
        }
    }

    buildTypes {
        release {
            // R8 baru diaktifkan setelah aturan keep Chaquopy terverifikasi.
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

chaquopy {
    defaultConfig {
        // Python 3.11 dipilih karena wheel Android untuk cryptography
        // (42.0.8) hanya tersedia untuk cp311/cp312, dan 3.11 masih
        // mendukung armeabi-v7a bila nanti diperlukan.
        version = "3.11"
        pip {
            install("requests")
            install("beautifulsoup4")
            install("cryptography==42.0.8")
        }
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2025.02.00"))
    implementation("androidx.core:core-ktx:1.15.0")
    // SAF: DocumentFile untuk menulis ke folder pilihan pengguna.
    implementation("androidx.documentfile:documentfile:1.0.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    // Tahap 4: worker foreground + pemeriksaan langganan berkala.
    implementation("androidx.work:work-runtime-ktx:2.10.0")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    debugImplementation("androidx.compose.ui:ui-tooling")
}
