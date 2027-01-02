plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "tech.codeair.wirelessgpu"
    compileSdk = 34

    defaultConfig {
        applicationId = "tech.codeair.wirelessgpu"
        minSdk = 26
        targetSdk = 34
        versionCode = (System.getenv("VERSION_CODE") ?: "106").toInt()
        versionName = System.getenv("VERSION_NAME") ?: "1.1.2"
    }

    // next flavor: purane debug key wale install ke saath bina uninstall
    // lagne wala package. Dono flavor ek hi permanent key se sign hote hain.
    flavorDimensions += "channel"
    productFlavors {
        create("standard") {
            dimension = "channel"
        }
        create("next") {
            dimension = "channel"
            applicationId = "tech.codeair.cardswitch"
        }
    }

    signingConfigs {
        create("release") {
            val ksPath = System.getenv("CARDSWITCH_KEYSTORE_PATH")
            if (!ksPath.isNullOrBlank()) {
                storeFile = file(ksPath)
                storePassword = System.getenv("CARDSWITCH_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("CARDSWITCH_KEY_ALIAS")
                keyPassword = System.getenv("CARDSWITCH_KEY_PASSWORD")
                storeType = "PKCS12"
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
        debug {
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
}
