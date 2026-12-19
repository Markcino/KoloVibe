// Write load: authenticated watch sessions, like and unlike, and comments, which fan out through RabbitMQ.
// Writes create data. Run only against a local or disposable environment seeded for the test, never staging or
// production: the script refuses unless KOLOVIBE_LOADTEST_ALLOW_WRITES=yes and the environment is local or
// disposable.
//
//   KOLOVIBE_LOADTEST_TOKENS_FILE=/path/outside/the/repo/tokens.txt KOLOVIBE_LOADTEST_ALLOW_WRITES=yes \
//   KOLOVIBE_LOADTEST_BASE_URL=... KOLOVIBE_LOADTEST_CONFIRM_HOST=... KOLOVIBE_LOADTEST_ENVIRONMENT=disposable \
//   k6 run infra/loadtest/write-journeys.js
import { loadConfig, loadTokens, pick, requireEnv, sloThresholds } from './lib/config.js';
import { discoverVideos, engage } from './lib/journeys.js';

const config = loadConfig();
if (requireEnv('KOLOVIBE_LOADTEST_ALLOW_WRITES') !== 'yes') {
  throw new Error('write journeys need KOLOVIBE_LOADTEST_ALLOW_WRITES=yes');
}
if (!['local', 'disposable'].includes(config.environment)) {
  throw new Error('write journeys run only against a local or disposable environment');
}
const tokens = loadTokens(requireEnv('KOLOVIBE_LOADTEST_TOKENS_FILE'));
if (tokens.length === 0) {
  throw new Error('the tokens file holds no test-account tokens');
}

export const options = {
  scenarios: {
    write: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.KOLOVIBE_LOADTEST_RATE || 2),
      timeUnit: '1s',
      duration: __ENV.KOLOVIBE_LOADTEST_HOLD || '10m',
      preAllocatedVUs: Number(__ENV.KOLOVIBE_LOADTEST_VUS || 10),
      maxVUs: Number(__ENV.KOLOVIBE_LOADTEST_MAX_VUS || 50),
    },
  },
  thresholds: sloThresholds(config),
  summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
  return { videoIds: discoverVideos(config.baseUrl) };
}

export default function (data) {
  engage(config.baseUrl, data.videoIds, pick(tokens));
}
