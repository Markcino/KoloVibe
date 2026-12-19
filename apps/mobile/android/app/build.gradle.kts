import java.util.Properties

plugins {
    id("com.android.application")
    id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

// FP-DST DST-R-001: Google Play requires API level 36 for new apps and updates. The target is pinned here rather
// than left to the Flutter default, and a release can raise it with -Pkolovibe.targetSdk=<level> but never lower it.
val minimumPlayTargetSdk = 36
val pinnedTargetSdk = (project.findProperty("kolovibe.targetSdk") as String?)?.toIntOrNull() ?: minimumPlayTargetSdk
if (pinnedTargetSdk < minimumPlayTargetSdk) {
    throw GradleException("kolovibe.targetSdk must be at least $minimumPlayTargetSdk (FP-DST DST-R-001)")
}

// FP-DST DST-R-003: a release is signed only with the upload key, which never lives in Git. CI supplies it through
// environment secrets; a developer machine can use the ignored android/key.properties. Nothing falls back to the
// debug key: without a complete upload-key configuration every release packaging task fails.
val uploadKey: Map<String, String> = run {
    val names = mapOf(
        "storeFile" to "KOLOVIBE_ANDROID_UPLOAD_KEYSTORE",
        "storePassword" to "KOLOVIBE_ANDROID_UPLOAD_KEYSTORE_PASSWORD",
        "keyAlias" to "KOLOVIBE_ANDROID_UPLOAD_KEY_ALIAS",
        "keyPassword" to "KOLOVIBE_ANDROID_UPLOAD_KEY_PASSWORD",
    )
    val fromEnvironment = names.mapValues { (_, variable) -> System.getenv(variable).orEmpty() }
    if (fromEnvironment.values.all { it.isNotEmpty() }) {
        fromEnvironment
    } else {
        val file = rootProject.file("key.properties")
        val properties = Properties()
        if (file.isFile) file.inputStream().use { properties.load(it) }
        names.keys.associateWith { properties.getProperty(it).orEmpty() }
    }
}
val uploadKeyConfigured = uploadKey.values.all { it.isNotEmpty() } && file(uploadKey.getValue("storeFile")).isFile

android {
    namespace = "com.kolovibe.kolovibe"
    compileSdk = maxOf(flutter.compileSdkVersion, pinnedTargetSdk)
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_11.toString()
    }

    defaultConfig {
        // Approved store identity (FP-DST): Android application id com.kolovibe.kolovibe. Changing it creates a new
        // Play listing, so it changes only by owner decision.
        applicationId = "com.kolovibe.kolovibe"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = flutter.minSdkVersion
        targetSdk = pinnedTargetSdk
        versionCode = flutter.versionCode
        versionName = flutter.versionName
        // Owner decision SIM-02: shared video links (https://<host>/open/videos/<id>) open this app.
        // <host> is the Gateway's KOLOVIBE_APP_LINK_ORIGIN host, passed as -Pkolovibe.appLinkHost=<host>.
        // The default is a reserved name that never verifies, so no real domain is claimed by accident.
        val appLinkHost = (project.findProperty("kolovibe.appLinkHost") as String?) ?: "app-links.invalid"
        if (!Regex("^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
                .matches(appLinkHost)) {
            throw GradleException("Invalid kolovibe.appLinkHost")
        }
        manifestPlaceholders["appLinkHost"] = appLinkHost
    }

    signingConfigs {
        if (uploadKeyConfigured) {
            create("upload") {
                storeFile = file(uploadKey.getValue("storeFile"))
                storePassword = uploadKey.getValue("storePassword")
                keyAlias = uploadKey.getValue("keyAlias")
                keyPassword = uploadKey.getValue("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            // Never distribute a release signed with development keys. Play App Signing holds the app signing key;
            // this build signs only with the upload key (FP-DST DST-R-003).
            signingConfig = if (uploadKeyConfigured) signingConfigs.getByName("upload") else null
            // Audit MB-08 (MASVS-RESILIENCE): R8 code shrinking, obfuscation and resource shrinking are stated here
            // rather than left to the Flutter Gradle plugin's default. Dart code is obfuscated separately by
            // `flutter build ... --obfuscate --split-debug-info=<dir>` (docs/operations/releases/README.md).
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
}

// Fail closed: an unsigned or debug-signed release must never be produced by accident. The check runs when a release
// packaging task executes, so debug builds, tests and analysis need no key.
tasks.matching { task ->
    Regex("^(assemble|bundle|package|sign)Release.*").matches(task.name)
}.configureEach {
    doFirst {
        if (!uploadKeyConfigured) {
            throw GradleException(
                "Release signing is not configured. Supply the upload key through the KOLOVIBE_ANDROID_UPLOAD_* " +
                    "environment secrets or the ignored android/key.properties (see docs/operations/releases/README.md)."
            )
        }
    }
}

flutter {
    source = "../.."
}
