// Shared configuration and safety checks for the KoloVibe k6 scripts (OPS-28, #160).
//
// These scripts must never run against production or any environment without an approved test plan. The target is
// only ever taken from the environment, and the run refuses to start unless the operator repeats the target host
// in KOLOVIBE_LOADTEST_CONFIRM_HOST and names an allowed environment class.

const ALLOWED_ENVIRONMENTS = ['local', 'disposable', 'approved-test'];

export function requireEnv(name) {
  const value = __ENV[name];
  if (value === undefined || value === '') {
    throw new Error(`${name} is required`);
  }
  return value;
}

export function hostOf(url) {
  const match = /^https?:\/\/([^/:?#]+)(?::\d+)?(?:[/?#]|$)/.exec(url);
  if (!match) {
    throw new Error('KOLOVIBE_LOADTEST_BASE_URL must be an http(s) URL');
  }
  return match[1].toLowerCase();
}

export function loadConfig() {
  const baseUrl = requireEnv('KOLOVIBE_LOADTEST_BASE_URL').replace(/\/+$/, '');
  const host = hostOf(baseUrl);
  const environment = requireEnv('KOLOVIBE_LOADTEST_ENVIRONMENT');
  if (!ALLOWED_ENVIRONMENTS.includes(environment)) {
    throw new Error(`KOLOVIBE_LOADTEST_ENVIRONMENT must be one of ${ALLOWED_ENVIRONMENTS.join(', ')}; production is never allowed`);
  }
  if (requireEnv('KOLOVIBE_LOADTEST_CONFIRM_HOST').toLowerCase() !== host) {
    throw new Error('KOLOVIBE_LOADTEST_CONFIRM_HOST must repeat the target host exactly');
  }
  if (environment !== 'local' && !baseUrl.startsWith('https://')) {
    throw new Error('a non-local target must use https');
  }
  if (environment === 'approved-test') {
    // The approved test plan (issue or operations plan) that allows this run, recorded with the results.
    requireEnv('KOLOVIBE_LOADTEST_PLAN_REF');
  }
  return {
    baseUrl,
    environment,
    // SLO-derived defaults (infra/observability/rules/thresholds.yaml): 95% of requests within 1000 ms, and an
    // error ratio within the 99.9% availability target. Override for an experiment; record the values used.
    latencyThresholdMs: Number(__ENV.KOLOVIBE_LOADTEST_P95_MS || 1000),
    maxErrorRate: Number(__ENV.KOLOVIBE_LOADTEST_MAX_ERROR_RATE || 0.001),
  };
}

export function sloThresholds(config) {
  return {
    http_req_failed: [`rate<${config.maxErrorRate}`],
    http_req_duration: [`p(95)<${config.latencyThresholdMs}`],
    checks: ['rate>0.99'],
  };
}

// Bearer tokens of dedicated load-test accounts, one per line, in a local file that is never committed. Tokens are
// read in the init context only and never logged.
export function loadTokens(path) {
  if (!path) {
    return [];
  }
  return open(path).split('\n').map((line) => line.trim()).filter((line) => line.length > 0);
}

export function authHeaders(token) {
  return { headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' } };
}

export function pick(items) {
  return items[Math.floor(Math.random() * items.length)];
}
