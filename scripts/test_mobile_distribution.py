"""FP-DST distribution controls that the repository can enforce before any store build (Phase 8).

These checks read the committed build configuration. They do not build an Android App Bundle or an iOS archive;
those runs belong to the release checklist in docs/operations/releases.
"""

from pathlib import Path
import plistlib
import re
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
MOBILE = ROOT / "apps" / "mobile"
GRADLE = MOBILE / "android" / "app" / "build.gradle.kts"
IOS = MOBILE / "ios"
RELEASES = ROOT / "docs" / "operations" / "releases"
DST_ROWS = [f"DST-R-{n:03d}" for n in [*range(1, 22), *range(30, 35), 36]]


class AndroidReleaseConfigTests(unittest.TestCase):
    def setUp(self):
        self.gradle = GRADLE.read_text(encoding="utf-8")

    def test_target_sdk_is_pinned_to_play_minimum(self):
        self.assertRegex(self.gradle, r"val minimumPlayTargetSdk = 36\b")
        self.assertIn("targetSdk = pinnedTargetSdk", self.gradle)
        self.assertNotIn("flutter.targetSdkVersion", self.gradle)
        self.assertRegex(self.gradle, r"if \(pinnedTargetSdk < minimumPlayTargetSdk\) \{\s*throw GradleException")

    def test_compile_sdk_is_not_below_target(self):
        self.assertIn("compileSdk = maxOf(flutter.compileSdkVersion, pinnedTargetSdk)", self.gradle)

    def test_release_never_uses_debug_signing(self):
        self.assertNotRegex(self.gradle, r'signingConfigs\.getByName\("debug"\)')
        self.assertIn('signingConfig = if (uploadKeyConfigured) signingConfigs.getByName("upload") else null', self.gradle)

    def test_upload_key_comes_from_secrets_or_ignored_file_only(self):
        for variable in (
            "KOLOVIBE_ANDROID_UPLOAD_KEYSTORE",
            "KOLOVIBE_ANDROID_UPLOAD_KEYSTORE_PASSWORD",
            "KOLOVIBE_ANDROID_UPLOAD_KEY_ALIAS",
            "KOLOVIBE_ANDROID_UPLOAD_KEY_PASSWORD",
        ):
            self.assertIn(f'"{variable}"', self.gradle)
        self.assertIn('rootProject.file("key.properties")', self.gradle)
        # No literal password or keystore path may be committed in the build file.
        self.assertNotRegex(self.gradle, r'(?i)(store|key)Password\s*=\s*"')
        self.assertNotRegex(self.gradle, r'storeFile\s*=\s*file\("')

    def test_release_packaging_fails_closed_without_upload_key(self):
        self.assertIn('Regex("^(assemble|bundle|package|sign)Release.*")', self.gradle)
        self.assertRegex(
            self.gradle,
            r"doFirst \{\s*if \(!uploadKeyConfigured\) \{\s*throw GradleException\(\s*\"Release signing is not configured",
        )
        for task in ("assembleRelease", "bundleRelease", "packageRelease", "signReleaseBundle"):
            self.assertRegex(task, r"^(assemble|bundle|package|sign)Release.*")
        for task in ("assembleDebug", "bundleDebug", "compileReleaseKotlin"):
            self.assertNotRegex(task, r"^(assemble|bundle|package|sign)Release.*")

    def test_upload_key_is_complete_and_existing(self):
        self.assertIn(
            'uploadKey.values.all { it.isNotEmpty() } && file(uploadKey.getValue("storeFile")).isFile', self.gradle
        )

    def test_version_comes_from_pubspec(self):
        self.assertIn("versionCode = flutter.versionCode", self.gradle)
        self.assertIn("versionName = flutter.versionName", self.gradle)
        pubspec = (MOBILE / "pubspec.yaml").read_text(encoding="utf-8")
        self.assertRegex(pubspec, r"(?m)^version: \d+\.\d+\.\d+\+\d+$")


class SigningMaterialTests(unittest.TestCase):
    def test_no_signing_material_or_production_firebase_file_is_tracked(self):
        tracked = subprocess.run(
            ["git", "ls-files", "apps/mobile"], cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout.splitlines()
        forbidden = re.compile(
            r"(\.jks|\.keystore|\.p8|\.p12|\.mobileprovision|\.cer|/key\.properties|/google-services\.json"
            r"|/GoogleService-Info\.plist)$"
        )
        self.assertEqual([path for path in tracked if forbidden.search(path)], [])

    def test_ignore_rules_cover_signing_material(self):
        android = (MOBILE / "android" / ".gitignore").read_text(encoding="utf-8").splitlines()
        ios = (IOS / ".gitignore").read_text(encoding="utf-8").splitlines()
        for rule in ("key.properties", "**/*.keystore", "**/*.jks", "google-services.json"):
            self.assertIn(rule, android)
        for rule in ("GoogleService-Info.plist", "*.p8", "*.p12", "*.mobileprovision"):
            self.assertIn(rule, ios)


class IosPrivacyManifestTests(unittest.TestCase):
    def setUp(self):
        with (IOS / "Runner" / "PrivacyInfo.xcprivacy").open("rb") as handle:
            self.manifest = plistlib.load(handle)

    def test_manifest_declares_no_tracking(self):
        self.assertIs(self.manifest["NSPrivacyTracking"], False)
        self.assertEqual(self.manifest["NSPrivacyTrackingDomains"], [])
        for entry in self.manifest["NSPrivacyCollectedDataTypes"]:
            self.assertIs(entry["NSPrivacyCollectedDataTypeTracking"], False)
            self.assertIs(entry["NSPrivacyCollectedDataTypeLinked"], True)
            self.assertTrue(entry["NSPrivacyCollectedDataTypePurposes"])

    def test_manifest_matches_disclosure_worksheet(self):
        declared = {e["NSPrivacyCollectedDataType"] for e in self.manifest["NSPrivacyCollectedDataTypes"]}
        self.assertEqual(
            declared,
            {
                "NSPrivacyCollectedDataTypeEmailAddress",
                "NSPrivacyCollectedDataTypeName",
                "NSPrivacyCollectedDataTypeUserID",
                "NSPrivacyCollectedDataTypePhotosorVideos",
                "NSPrivacyCollectedDataTypeOtherUserContent",
                "NSPrivacyCollectedDataTypeProductInteraction",
            },
        )
        worksheet = (RELEASES / "store_disclosure_worksheet.md").read_text(encoding="utf-8")
        for label in ("Email Address", "Name", "User ID", "Photos or Videos", "Other User Content", "Product Interaction"):
            self.assertIn(f"| {label} |", worksheet)

    def test_manifest_is_bundled_in_runner_resources(self):
        project = (IOS / "Runner.xcodeproj" / "project.pbxproj").read_text(encoding="utf-8")
        resources = re.search(
            r"97C146EC1CF9000F007C117D /\* Resources \*/ = \{.*?files = \((.*?)\);", project, re.S
        ).group(1)
        self.assertIn("PrivacyInfo.xcprivacy in Resources", resources)
        self.assertIn("path = PrivacyInfo.xcprivacy;", project)

    def test_usage_strings_cover_only_library_access_and_ticket_scanning(self):
        with (IOS / "Runner" / "Info.plist").open("rb") as handle:
            info = plistlib.load(handle)
        self.assertTrue(info["NSPhotoLibraryUsageDescription"])
        # The camera is used only to scan Events ticket QR codes at check-in (M-174, audit MB-02/MB-16); no video or
        # audio capture or tracking exists, so no microphone or tracking prompt may be declared.
        self.assertIn("ticket", info["NSCameraUsageDescription"])
        for key in ("NSMicrophoneUsageDescription", "NSUserTrackingUsageDescription"):
            self.assertNotIn(key, info)
        self.assertEqual(info["CFBundleShortVersionString"], "$(FLUTTER_BUILD_NAME)")
        self.assertEqual(info["CFBundleVersion"], "$(FLUTTER_BUILD_NUMBER)")


class ReleaseChecklistTests(unittest.TestCase):
    def test_template_lists_every_dst_row_as_not_passed(self):
        template = (RELEASES / "RELEASE_CHECKLIST_TEMPLATE.md").read_text(encoding="utf-8")
        for row in DST_ROWS:
            self.assertRegex(template, rf"(?m)^\| {row} \| [^|]+ \| NOT RUN \|")
        self.assertNotIn("| PASS |", template)


if __name__ == "__main__":
    unittest.main()
