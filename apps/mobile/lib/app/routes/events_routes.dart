import 'package:flutter/widgets.dart';

import '../../features/events/event_checkout_screens.dart';
import '../../features/events/event_discovery_screens.dart';
import '../../features/events/event_screens.dart';
import '../../features/events/event_ticket_screens.dart';
import 'route_context.dart';

/// Events attendee screens (M-145 to M-154), from the approved Phase 2 Figma baseline (DEC-P2-16). While the Events
/// flag is closed ([EventsFeature]) or no gateway is configured, every Events number shows only an unavailable notice
/// and sends no request.
Widget? eventsRoute(RouteContext context) {
  final route = context.route;
  if (!route.isEvents) return null;
  final repository = context.dependencies.liveEvents;
  final catalog = context.catalog;
  final id = route.entityId;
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
    // A screen about one event, hold or order opened without its id goes back to discovery.
    _ => EventDiscoverScreen(repository: repository, catalog: catalog),
  };
}
