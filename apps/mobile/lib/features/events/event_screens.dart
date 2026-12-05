/// Route numbers for the Events attendee screens. They follow the Business screens (M-109 to M-144) and use the
/// screen ids of the approved Phase 2 Figma baseline (DEC-P2-16; docs/design/PHASE-02_Figma_Frame_Register.csv).
///
/// The ticket detail shows supported owner-only information only. QR credentials, refunds, disputes, organizer and
/// check-in screens are not built in this slice.
class EventScreens {
  const EventScreens._();
  static const first = 145;
  static const last = 154;

  static const discover = 145;
  static const filters = 146;
  static const detail = 147;
  static const ticketTypes = 148;
  static const reserve = 149;
  static const reservation = 150;
  static const myOrders = 151;
  static const order = 152;
  static const myTickets = 153;
  static const ticket = 154;

  static bool contains(int screen) => screen >= first && screen <= last;
}

/// The closed-by-default Events feature flag for the app.
///
/// The Gateway's `event_discovery` and `event_checkout` capabilities are closed by default on the server, and the app
/// keeps its own Events screens and entry points closed as well: they open only when a build sets
/// `--dart-define=KOLOVIBE_EVENTS_ENABLED=true`. With the flag closed no Events request is ever sent, Home shows no
/// Events entry, and an Events route shows only an unavailable notice.
class EventsFeature {
  const EventsFeature._();
  static const enabled = bool.fromEnvironment('KOLOVIBE_EVENTS_ENABLED');
}
