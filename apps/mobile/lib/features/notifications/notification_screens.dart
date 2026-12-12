/// Route numbers for the Notifications screens. They use the screen ids of the approved Phase 2 Figma baseline
/// (DEC-P2-16; docs/design/PHASE-02_Figma_Frame_Register.csv, M-420 to M-425).
///
/// M-421 (empty and offline inbox) is a state of the inbox, so it opens the inbox. M-422 (notification preferences)
/// is the redesign of M-086, so while the flag is open M-086 opens the same screen. M-423 and M-424 (enable push and
/// permission denied) register the phone for push (DEC-P2-27 O10) in builds that carry the Firebase values
/// ([PushConfig]); other builds show a notice only.
class NotificationScreens {
  const NotificationScreens._();
  static const first = 420;
  static const last = 425;

  static const inbox = 420;
  static const emptyInbox = 421;
  static const preferences = 422;
  static const enablePush = 423;
  static const pushDenied = 424;
  static const quietHours = 425;

  /// The Profile settings screen M-086 that M-422 redesigns.
  static const settingsPreferences = 86;

  static bool contains(int screen) => screen >= first && screen <= last;
}

/// The closed-by-default Notifications feature flag for the app.
///
/// The Gateway's `notifications` capability is closed by default on the server, and the app keeps its inbox and
/// preference screens closed as well: they open only when a build sets
/// `--dart-define=KOLOVIBE_NOTIFICATIONS_ENABLED=true`. With the flag closed no notifications request is ever sent,
/// Home shows no Notifications entry, M-086 keeps its earlier email and push switches, and a Notifications route shows
/// only an unavailable notice.
class NotificationsFeature {
  const NotificationsFeature._();
  static const enabled = bool.fromEnvironment('KOLOVIBE_NOTIFICATIONS_ENABLED');
}
