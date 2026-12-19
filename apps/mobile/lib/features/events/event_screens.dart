/// Route numbers for the implemented Events screens. They follow the Business screens (M-109 to M-144) and use the
/// screen ids of the approved Phase 2 Figma baseline (DEC-P2-16; docs/design/PHASE-02_Figma_Frame_Register.csv).
///
/// QR display, disputes and check-in remain closed: this set includes attendee and organizer reads (plus invitation and
/// registration operations), the buyer's credential reissue on M-154 and the buyer refund request and status (M-155 and
/// M-156, issue 319).
class EventScreens {
  const EventScreens._();
  static const first = 145;
  static const last = 171;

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
  static const refundRequest = 155;
  static const refundStatus = 156;
  static const myOrganizers = 158;
  static const registerOrganizer = 159;
  static const organizerVerification = 160;
  static const organizerTeam = 161;
  static const joinOrganizer = 162;
  static const organizerDashboard = 163;
  static const organizerVenues = 164;
  static const organizerEvents = 165;
  static const managedEvent = 167;
  static const ticketInventory = 170;
  static const eventOrders = 171;

  static bool contains(int screen) => {
        discover,
        filters,
        detail,
        ticketTypes,
        reserve,
        reservation,
        myOrders,
        order,
        myTickets,
        ticket,
        refundRequest,
        refundStatus,
        myOrganizers,
        registerOrganizer,
        organizerVerification,
        organizerTeam,
        joinOrganizer,
        organizerDashboard,
        organizerVenues,
        organizerEvents,
        managedEvent,
        ticketInventory,
        eventOrders,
      }.contains(screen);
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
