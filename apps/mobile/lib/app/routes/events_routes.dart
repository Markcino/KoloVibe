import 'package:flutter/widgets.dart';

import '../../features/events/event_checkout_screens.dart';
import '../../features/events/event_discovery_screens.dart';
import '../../features/events/event_organizer_screens.dart';
import '../../features/events/event_refund_screens.dart';
import '../../features/events/event_screens.dart';
import '../../features/events/event_ticket_screens.dart';
import 'route_context.dart';

/// Implemented Events screens from the approved Phase 2 Figma baseline (DEC-P2-16). While the Events
/// flag is closed ([EventsFeature]) or no gateway is configured, every Events number shows only an unavailable notice
/// and sends no request.
Widget? eventsRoute(RouteContext context) {
  final route = context.route;
  if (!route.isEvents) return null;
  final repository = context.dependencies.liveEvents;
  final catalog = context.catalog;
  final id = route.entityId;
  final managedTarget = ManagedEventTarget.decode(id);
  if (repository == null) {
    return EventsUnavailableScreen(route: route, catalog: catalog);
  }
  return switch (route.screen) {
    EventScreens.discover => EventDiscoverScreen(
        repository: repository, catalog: catalog, encodedFilters: id),
    EventScreens.filters =>
      EventFiltersScreen(catalog: catalog, encodedFilters: id),
    EventScreens.detail when id != null =>
      EventDetailScreen(repository: repository, catalog: catalog, eventId: id),
    EventScreens.ticketTypes when id != null => EventTicketTypesScreen(
        repository: repository, catalog: catalog, eventId: id),
    EventScreens.reserve when id != null =>
      EventReserveScreen(repository: repository, catalog: catalog, eventId: id),
    EventScreens.reservation when id != null => EventReservationScreen(
        repository: repository, catalog: catalog, reservationId: id),
    EventScreens.myOrders =>
      EventMyOrdersScreen(repository: repository, catalog: catalog),
    EventScreens.order when id != null =>
      EventOrderScreen(repository: repository, catalog: catalog, orderId: id),
    EventScreens.myTickets =>
      EventMyTicketsScreen(repository: repository, catalog: catalog),
    EventScreens.ticket when id != null => EventOwnedTicketScreen(
        repository: repository, catalog: catalog, ticketId: id),
    EventScreens.refundRequest when id != null => EventRefundRequestScreen(
        repository: repository, catalog: catalog, orderId: id),
    EventScreens.refundStatus when id != null => EventRefundStatusScreen(
        repository: repository, catalog: catalog, refundId: id),
    EventScreens.myOrganizers =>
      EventMyOrganizersScreen(repository: repository, catalog: catalog),
    EventScreens.registerOrganizer =>
      EventRegisterOrganizerScreen(repository: repository, catalog: catalog),
    EventScreens.joinOrganizer =>
      EventJoinOrganizerScreen(repository: repository, catalog: catalog),
    EventScreens.organizerDashboard when id != null =>
      EventOrganizerDashboardScreen(
          repository: repository, catalog: catalog, organizerId: id),
    EventScreens.organizerVerification when id != null =>
      EventOrganizerVerificationScreen(
          repository: repository, catalog: catalog, organizerId: id),
    EventScreens.organizerTeam when id != null => EventOrganizerTeamScreen(
        repository: repository, catalog: catalog, organizerId: id),
    EventScreens.organizerVenues when id != null => EventOrganizerVenuesScreen(
        repository: repository, catalog: catalog, organizerId: id),
    EventScreens.organizerEvents when id != null => EventOrganizerEventsScreen(
        repository: repository, catalog: catalog, organizerId: id),
    EventScreens.managedEvent when managedTarget != null =>
      EventManagedEventScreen(
          repository: repository, catalog: catalog, target: managedTarget),
    EventScreens.ticketInventory when managedTarget != null =>
      EventTicketInventoryScreen(
          repository: repository, catalog: catalog, target: managedTarget),
    EventScreens.eventOrders when managedTarget != null =>
      EventOrganizerOrdersScreen(
          repository: repository, catalog: catalog, target: managedTarget),
    // A screen opened without the identifier its API needs goes back to discovery.
    _ => EventDiscoverScreen(repository: repository, catalog: catalog),
  };
}
