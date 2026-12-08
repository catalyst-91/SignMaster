plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Release signing comes from the environment so the key never lives in the repository:
//   SIGNMASTER_KEYSTORE           path to the upload keystore (.jks or .p12)
//   SIGNMASTER_KEYSTORE_PASSWORD  keystore password
//   SIGNMASTER_KEY_ALIAS          key alias (default: signmaster-upload)
//   SIGNMASTER_KEY_PASSWORD       key password (default: the keystore password)
// Without them, release builds are left unsigned. SIGNMASTER_VERSION_CODE sets the version code
// (Google Play needs a higher one for every upload; CI uses the run number).
val keystorePath: String? = System.getenv("SIGNMASTER_KEYSTORE")?.takeIf { it.isNotBlank() }
val ksPassword: String? = System.getenv("SIGNMASTER_KEYSTORE_PASSWORD")

android {
    namespace = "io.signmaster.player"
    compileSdk = 35
    defaultConfig {
        applicationId = "io.signmaster.player"
        minSdk = 24          // Android 7.0: covers most signage boxes and Android TV devices
        targetSdk = 35
        versionCode = System.getenv("SIGNMASTER_VERSION_CODE")?.toIntOrNull() ?: 1
        versionName = System.getenv("SIGNMASTER_VERSION_NAME") ?: "0.1.0"
    }
    signingConfigs {
        if (keystorePath != null) {
            create("release") {
                storeFile = file(keystorePath)
                storePassword = ksPassword
                keyAlias = System.getenv("SIGNMASTER_KEY_ALIAS") ?: "signmaster-upload"
                keyPassword = System.getenv("SIGNMASTER_KEY_PASSWORD")?.takeIf { it.isNotBlank() } ?: ksPassword
            }
        }
    }
    buildFeatures { buildConfig = true }
    // "direct": the APK on the Releases page, which updates itself from the Signmaster server.
    // "play": the Google Play bundle; Play updates it, and it has no permission to install packages.
    flavorDimensions += "store"
    productFlavors {
        create("direct") {
            dimension = "store"
            buildConfigField("boolean", "SELF_UPDATE", "true")
        }
        create("play") {
            dimension = "store"
            buildConfigField("boolean", "SELF_UPDATE", "false")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            if (keystorePath != null) signingConfig = signingConfigs.getByName("release")
        }
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("androidx.core:core-ktx:1.15.0")
}
