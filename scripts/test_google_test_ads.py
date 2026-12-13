"""FP-GA / issue #323: no build can carry a Google Mobile Ads id other than Google's published test ids.

Owner decision DEC-P2-27 O6: Google Mobile Ads is built with Google's public sample app id and demo ad units only;
there is no AdMob account and no live unit. This check scans the Android and iOS configuration, the Dart sources and
the CI workflows. Every `ca-app-pub-` id found must be one of the ids below, which are copied from Google's pages
(read 13 December 2026):

- https://developers.google.com/admob/android/quick-start (Android sample app id)
- https://developers.google.com/admob/ios/quick-start (iOS sample app id)
- https://developers.google.com/admob/android/test-ads (Android demo native unit)
- https://developers.google.com/admob/ios/test-ads (iOS demo native unit)

Anything else fails closed. It runs in the CI `python -m unittest discover -s scripts` step.
"""

from pathlib import Path
import plistlib
import re
import unittest

from defusedxml import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
MOBILE = ROOT / "apps" / "mobile"
MANIFEST = MOBILE / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
INFO_PLIST = MOBILE / "ios" / "Runner" / "Info.plist"
CONFIG = MOBILE / "lib" / "features" / "ads" / "google_test_ads_config.dart"
ADAPTER = MOBILE / "lib" / "features" / "ads" / "google_mobile_ads_platform.dart"
ANDROID = "{http://schemas.android.com/apk/res/android}"
TOOLS = "{http://schemas.android.com/tools}"

ANDROID_APP = "ca-app-pub-3940256099942544~3347511713"
IOS_APP = "ca-app-pub-3940256099942544~1458002511"
ANDROID_NATIVE = "ca-app-pub-3940256099942544/2247696110"
IOS_NATIVE = "ca-app-pub-3940256099942544/3986624511"
ALLOWED = {ANDROID_APP, IOS_APP, ANDROID_NATIVE, IOS_NATIVE}

# Any AdMob-style app or unit id, so a live id cannot hide behind a different number.
AD_ID = re.compile(r"ca-app-pub-\d{16}(?:[~/]\d{10})?")
SCANNED_SUFFIXES = {".dart", ".xml", ".plist", ".kts", ".gradle", ".properties", ".xcconfig", ".json", ".yaml", ".yml",
                    ".pbxproj", ".swift", ".kt", ".java", ".m", ".h"}
SKIPPED_PARTS = {"build", ".dart_tool", "Pods", ".gradle", ".symlinks", "ephemeral"}


def scanned_files():
    roots = [MOBILE / "android", MOBILE / "ios", MOBILE / "lib", MOBILE / "assets", ROOT / ".github"]
    for root in roots:
        for path in root.rglob("*"):
            if path.is_file() and path.suffix in SCANNED_SUFFIXES and not SKIPPED_PARTS & set(path.parts):
                yield path
    yield MOBILE / "pubspec.yaml"


def ad_ids(text):
    return set(AD_ID.findall(text))


class OnlyGoogleTestIdsTests(unittest.TestCase):
    def test_every_id_in_app_config_sources_and_workflows_is_a_published_test_id(self):
        found = {}
        for path in scanned_files():
            for value in ad_ids(path.read_text(encoding="utf-8", errors="ignore")):
                found.setdefault(value, []).append(str(path.relative_to(ROOT)))
        unexpected = {value: paths for value, paths in found.items() if value not in ALLOWED}
        self.assertEqual(unexpected, {}, "only Google's published test ids may appear (O6)")
        self.assertIn(ANDROID_APP, found)
        self.assertIn(IOS_APP, found)

    def test_dart_allowlist_matches_this_guard(self):
        text = CONFIG.read_text(encoding="utf-8")
        self.assertEqual(ad_ids(text), ALLOWED)
        for name, value in (("androidApp", ANDROID_APP), ("iosApp", IOS_APP),
                            ("androidNative", ANDROID_NATIVE), ("iosNative", IOS_NATIVE)):
            self.assertIn(f"static const {name} = '{value}';", text)

    def test_ids_are_not_configurable_at_build_time(self):
        for path in (MOBILE / "lib" / "features" / "ads").glob("*.dart"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("String.fromEnvironment", text, path.name)
        config = CONFIG.read_text(encoding="utf-8")
        self.assertIn("bool.fromEnvironment('KOLOVIBE_GOOGLE_TEST_ADS_ENABLED')", config)
        self.assertNotRegex(config, r"KOLOVIBE_GOOGLE_TEST_ADS_ENABLED'\s*,\s*defaultValue:\s*true")

    def test_guard_rejects_a_live_style_id(self):
        sample = "android:value=\"ca-app-pub-1234567890123456~1234567890\" unit ca-app-pub-1234567890123456/0987654321"
        self.assertTrue(ad_ids(sample) - ALLOWED)


class PlatformConfigTests(unittest.TestCase):
    def test_android_uses_the_sample_app_id_and_drops_the_advertising_id(self):
        root = ET.parse(MANIFEST).getroot()
        app = root.find("application")
        values = [m.get(ANDROID + "value") for m in app.findall("meta-data")
                  if m.get(ANDROID + "name") == "com.google.android.gms.ads.APPLICATION_ID"]
        self.assertEqual(values, [ANDROID_APP])
        removed = [p for p in root.findall("uses-permission")
                   if p.get(ANDROID + "name") == "com.google.android.gms.permission.AD_ID"]
        self.assertEqual(len(removed), 1)
        self.assertEqual(removed[0].get(TOOLS + "node"), "remove")

    def test_ios_uses_the_sample_app_id_and_never_asks_to_track(self):
        with INFO_PLIST.open("rb") as handle:
            info = plistlib.load(handle)
        self.assertEqual(info["GADApplicationIdentifier"], IOS_APP)
        self.assertNotIn("NSUserTrackingUsageDescription", info)


class FormatAndAdapterTests(unittest.TestCase):
    FORBIDDEN = re.compile(r"\b(InterstitialAd|RewardedAd|RewardedInterstitialAd|AppOpenAd|BannerAd|"
                           r"AppTrackingTransparency|requestTrackingAuthorization)\b")

    def test_only_native_ads_and_only_one_file_touches_the_plugin(self):
        for path in (MOBILE / "lib").rglob("*.dart"):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(self.FORBIDDEN.search(text), path.name)
            if "package:google_mobile_ads/" in text:
                self.assertEqual(path, ADAPTER)

    def test_requests_are_non_personalised(self):
        self.assertIn("AdRequest(nonPersonalizedAds: true)", ADAPTER.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
