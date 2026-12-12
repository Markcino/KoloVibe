import 'package:http/http.dart' as http;

import '../core/presentation/feature_repository.dart';
import 'service_repositories.dart';
import '../core/network/api_client.dart';
import '../core/platform/device_bridge.dart';
import '../core/security/credential_store.dart';
import '../features/account/live_account_repository.dart';
import '../features/discovery/live_video_repository.dart';
import '../features/discovery/search_history.dart';
import '../features/creators/live_creator_repository.dart';
import '../features/points/live_points_repository.dart';
import '../features/content/live_content_repository.dart';
import '../features/advertising/advertising_screens.dart';
import '../features/advertising/live_advertising_repository.dart';
import '../features/business/business_context.dart';
import '../features/business/live_business_repository.dart';
import '../features/events/event_screens.dart';
import '../features/events/live_events_repository.dart';
import '../features/comments/comment_screens.dart';
import '../features/comments/live_comments_repository.dart';
import '../features/notifications/live_notifications_repository.dart';
import '../features/notifications/notification_screens.dart';

class AppDependencies {
  const AppDependencies.unavailable()
    : services = const ServiceRepositories.unavailable(),
      liveAccount = null,
      liveVideos = null,
      liveCreators = null,
      livePoints = null,
      liveContent = null,
      liveBusiness = null,
      liveEvents = null,
      liveAdvertising = null,
      liveNotifications = null,
      liveComments = null,
      creatorOnboardingEnabled = false,
      pointsEnabled = false,
      moderationEnabled = false,
      businessContext = null,
      searchHistory = null,
      api = null,
      device = const PlatformDeviceBridge();

  const AppDependencies._(
    this.services,
    this.liveAccount,
    this.liveVideos,
    this.liveCreators,
    this.livePoints,
    this.liveContent,
    this.liveBusiness,
    this.liveEvents,
    this.liveAdvertising,
    this.liveNotifications,
    this.liveComments,
    this.creatorOnboardingEnabled,
    this.pointsEnabled,
    this.moderationEnabled,
    this.businessContext,
    this.searchHistory,
    this.api,
    this.device,
  );

  factory AppDependencies.live(
    String baseUrl, {
    CredentialStore? credentialStore,
    DeviceBridge? device,
    SearchHistoryStore? searchHistoryStore,
    BusinessContextStore? businessContextStore,
    http.Client? client,
    bool eventsEnabled = EventsFeature.enabled,
    bool advertisingEnabled = AdvertisingFeature.enabled,
    bool notificationsEnabled = NotificationsFeature.enabled,
    bool commentsEnabled = CommentsFeature.enabled,
    bool creatorOnboardingEnabled = const bool.fromEnvironment(
      'KOLOVIBE_CREATOR_ONBOARDING_ENABLED',
      defaultValue: true,
    ),
    bool pointsEnabled = const bool.fromEnvironment(
      'KOLOVIBE_POINTS_ENABLED',
      defaultValue: true,
    ),
    bool moderationEnabled = const bool.fromEnvironment(
      'KOLOVIBE_MODERATION_ENABLED',
      defaultValue: true,
    ),
  }) {
    final api = ApiClient(baseUrl, client: client);
    final account = LiveAccountRepository(
      api,
      credentialStore ?? const PlatformCredentialStore(),
    );
    final history = SearchHistory(
      searchHistoryStore ?? const SecureSearchHistoryStore(),
    );
    final context = BusinessContext(
      businessContextStore ?? const SecureBusinessContextStore(),
    );
    // Signing out forgets the recent searches and the remembered business on this device.
    account.onSessionEnded = () async {
      await history.clearAll();
      await context.clear();
    };
    return AppDependencies._(
      ServiceRepositories(
        account: account,
        discovery: const UnavailableServices(),
        creators: const UnavailableServices(),
        content: const UnavailableServices(),
        engagement: const UnavailableServices(),
        points: const UnavailableServices(),
        moderation: const UnavailableServices(),
        settings: const UnavailableServices(),
      ),
      account,
      LiveVideoRepository(api),
      LiveCreatorRepository(api),
      pointsEnabled ? LivePointsRepository(account) : null,
      LiveContentRepository(account),
      LiveBusinessRepository(api, account),
      eventsEnabled ? LiveEventsRepository(account) : null,
      advertisingEnabled ? LiveAdvertisingRepository(account) : null,
      notificationsEnabled ? LiveNotificationsRepository(account) : null,
      commentsEnabled ? LiveCommentsRepository(account) : null,
      creatorOnboardingEnabled,
      pointsEnabled,
      moderationEnabled,
      context,
      history,
      api,
      device ?? const PlatformDeviceBridge(),
    );
  }

  final ServiceRepositories services;
  final LiveAccountRepository? liveAccount;
  final LiveVideoRepository? liveVideos;
  final LiveCreatorRepository? liveCreators;
  final LivePointsRepository? livePoints;
  final LiveContentRepository? liveContent;
  final LiveBusinessRepository? liveBusiness;

  /// Events attendee flows; null while the Events flag is closed ([EventsFeature]) or no gateway is configured.
  final LiveEventsRepository? liveEvents;

  /// Advertiser team flows; null while the Advertising flag is closed or no gateway is configured.
  final LiveAdvertisingRepository? liveAdvertising;

  /// The account's notification inbox and preferences; null while the Notifications flag is closed
  /// ([NotificationsFeature]) or no gateway is configured.
  final LiveNotificationsRepository? liveNotifications;

  /// Video comments, creator comment controls and the block list; null while the comments flag is closed
  /// ([CommentsFeature]) or no gateway is configured.
  final LiveCommentsRepository? liveComments;

  /// Client mirrors of the Gateway's closed-by-default core capabilities.
  final bool creatorOnboardingEnabled;
  final bool pointsEnabled;
  final bool moderationEnabled;

  /// The business the signed-in person is working in; a device-local convenience, never authority.
  final BusinessContext? businessContext;

  /// Device-local recent searches; never sent to the service.
  final SearchHistory? searchHistory;

  /// Public gateway client for unauthenticated reads; null when unavailable.
  final ApiClient? api;
  final DeviceBridge device;
  FeatureRepository get repository => RepositoryDispatcher(services);
}
