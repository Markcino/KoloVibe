# Audit MB-08: app-specific R8 rules for the release build (android/app/build.gradle.kts).
# The Flutter Gradle plugin adds its own Flutter embedding rules, and each plugin ships its consumer rules, so the
# app needs no keep rule of its own today. Add one here only for a class reached by reflection or from native code,
# with a comment naming why.
