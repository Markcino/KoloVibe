import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Audit MB-09 (MASVS-STORAGE): every secure-storage use in the app pins its platform options instead of relying on
/// the plugin defaults, so a plugin upgrade cannot silently weaken them.
///
/// iOS: items are readable after the first unlock following a restart (so a background refresh still works) and are
/// bound to this device: they are never restored to another device from a backup or migrated through iCloud
/// Keychain. Android: the plugin's KeyStore-wrapped AES-GCM storage, stated explicitly, with no backup migration
/// (the manifest also disables backup) and reset on a decryption error, so a damaged entry means signing in again,
/// never a crash.
const kolovibeIosStorageOptions = IOSOptions(
  accessibility: KeychainAccessibility.first_unlock_this_device,
  synchronizable: false,
);

const kolovibeAndroidStorageOptions = AndroidOptions(
  resetOnError: true,
  migrateOnAlgorithmChange: true,
  migrateWithBackup: false,
  enforceBiometrics: false,
  keyCipherAlgorithm: KeyCipherAlgorithm.RSA_ECB_OAEPwithSHA_256andMGF1Padding,
  storageCipherAlgorithm: StorageCipherAlgorithm.AES_GCM_NoPadding,
);

/// The one secure-storage configuration the app uses.
const kolovibeSecureStorage = FlutterSecureStorage(
  iOptions: kolovibeIosStorageOptions,
  aOptions: kolovibeAndroidStorageOptions,
);
