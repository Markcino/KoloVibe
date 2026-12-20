// Soak (T3_92): a steady mix of 90% reads and 10% writes for hours, to expose leaks, queue growth, connection
// exhaustion and disk growth that a short test misses. Watch the Alloy metrics and alerts while it runs: the
// result is the SLO thresholds below plus the absence of drift in memory, queue depth and dead letters.
// Same safety rules as write-journeys.js; writes run only when KOLOVIBE_LOADTEST_ALLOW_WRITES=yes.
import { loadConfig, loadTokens, pick, sloThresholds } from './lib/config.js';
import { browseFeed, discoverVideos, engage, readComments, searchCreators } from './lib/journeys.js';

const config = loadConfig();
const writes = __ENV.KOLOVIBE_LOADTEST_ALLOW_WRITES === 'yes';
if (writes && !['local', 'disposable'].includes(config.environment)) {
  throw new Error('soak writes run only against a local or disposable environment');
}
const tokens = writes ? loadTokens(__ENV.KOLOVIBE_LOADTEST_TOKENS_FILE) : [];
if (writes && tokens.length === 0) {
  throw new Error('soak writes need KOLOVIBE_LOADTEST_TOKENS_FILE with test-account tokens');
}

export const options = {
  scenarios: {
    soak: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.KOLOVIBE_LOADTEST_RATE || 5),
      timeUnit: '1s',
      duration: __ENV.KOLOVIBE_LOADTEST_HOLD || '2h',
      preAllocatedVUs: Number(__ENV.KOLOVIBE_LOADTEST_VUS || 20),
      maxVUs: Number(__ENV.KOLOVIBE_LOADTEST_MAX_VUS || 100),
    },
  },
  thresholds: sloThresholds(config),
  summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
  return { videoIds: discoverVideos(config.baseUrl) };
}

export default function (data) {
  if (writes && Math.random() < 0.1) {
    engage(config.baseUrl, data.videoIds, pick(tokens));
    return;
  }
  browseFeed(config.baseUrl, data.videoIds);
  if (tokens.length > 0) {
    readComments(config.baseUrl, data.videoIds, pick(tokens));
  }
  if (Math.random() < 0.1) {
    searchCreators(config.baseUrl);
  }
}
