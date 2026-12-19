// Read load: anonymous feed browsing, video detail, comments and creator search at a constant arrival rate.
//
//   KOLOVIBE_LOADTEST_BASE_URL=https://<disposable host> KOLOVIBE_LOADTEST_CONFIRM_HOST=<disposable host> \
//   KOLOVIBE_LOADTEST_ENVIRONMENT=disposable k6 run infra/loadtest/read-journeys.js
//
// Rates and durations are environment values with conservative defaults; record the values with the results.
import { loadConfig, sloThresholds } from './lib/config.js';
import { browseFeed, discoverVideos, searchCreators } from './lib/journeys.js';

const config = loadConfig();

export const options = {
  scenarios: {
    read: {
      executor: 'ramping-arrival-rate',
      startRate: 1,
      timeUnit: '1s',
      preAllocatedVUs: Number(__ENV.KOLOVIBE_LOADTEST_VUS || 20),
      maxVUs: Number(__ENV.KOLOVIBE_LOADTEST_MAX_VUS || 100),
      stages: [
        { target: Number(__ENV.KOLOVIBE_LOADTEST_RATE || 10), duration: __ENV.KOLOVIBE_LOADTEST_RAMP || '2m' },
        { target: Number(__ENV.KOLOVIBE_LOADTEST_RATE || 10), duration: __ENV.KOLOVIBE_LOADTEST_HOLD || '10m' },
        { target: 0, duration: '1m' },
      ],
    },
  },
  thresholds: sloThresholds(config),
  summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
  return { videoIds: discoverVideos(config.baseUrl) };
}

export default function (data) {
  browseFeed(config.baseUrl, data.videoIds);
  if (Math.random() < 0.2) {
    searchCreators(config.baseUrl);
  }
}
