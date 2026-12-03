plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("kotlin-parcelize")
    id("com.google.devtools.ksp")
}

android {
    namespace = "com.elizeu.gabarito"
    compileSdk = 34

    defaultConfig {
        // Mantido .v3 para instalar por cima da versão já distribuída.
        applicationId = "com.elizeu.gabarito.v3"
        minSdk = 21
        targetSdk = 34
        // O GitHub Actions informa a versão a partir da tag (ex.: v4.1 -> 4.1); sem tag usa o padrão.
        versionCode = (System.getenv("CPA_VERSION_CODE") ?: "7").toInt()
        versionName = System.getenv("CPA_VERSION_NAME") ?: "4.0-CPA"
        ndk {
            abiFilters += listOf("arm64-v8a", "armeabi-v7a")
        }
    }

    // Assinatura do APK de release: a chave NUNCA fica no repositório.
    // No GitHub Actions ela vem dos Secrets (CPA_KEYSTORE_BASE64, CPA_KEYSTORE_PASSWORD, CPA_KEY_ALIAS, CPA_KEY_PASSWORD).
    // No computador: defina as mesmas variáveis de ambiente e CPA_KEYSTORE_PATH.
    val keystorePath = System.getenv("CPA_KEYSTORE_PATH")
    val hasReleaseKey = keystorePath != null && file(keystorePath).exists()
    signingConfigs {
        if (hasReleaseKey) {
            create("release") {
                storeFile = file(keystorePath!!)
                storePassword = System.getenv("CPA_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("CPA_KEY_ALIAS")
                keyPassword = System.getenv("CPA_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = if (hasReleaseKey) signingConfigs.getByName("release")
                            else signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        viewBinding = true
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.constraintlayout:constraintlayout:2.1.4")
    implementation("androidx.fragment:fragment-ktx:1.8.2")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.7.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3")
    implementation("com.google.mlkit:text-recognition:16.0.1")

    // CPA: QR Code do cartão, câmera nativa e banco local
    implementation("com.google.mlkit:barcode-scanning:17.3.0")
    val camerax = "1.3.4"
    implementation("androidx.camera:camera-core:$camerax")
    implementation("androidx.camera:camera-camera2:$camerax")
    implementation("androidx.camera:camera-lifecycle:$camerax")
    implementation("androidx.camera:camera-view:$camerax")
    val room = "2.6.1"
    implementation("androidx.room:room-runtime:$room")
    implementation("androidx.room:room-ktx:$room")
    ksp("androidx.room:room-compiler:$room")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
