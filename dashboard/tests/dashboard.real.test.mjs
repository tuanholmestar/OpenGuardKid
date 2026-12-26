import test, { beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { apiClient, ApiError } from '../src/services/apiClient.js';

const CHILD = 'child-1';
const DEVICE = 'dev-1';
const ACTIVE_POLICY_ID = 'pol-active-1';

const SEED_POLICY = {
  id: ACTIVE_POLICY_ID,
  child_id: CHILD,
  version: 1,
  is_active: true,
  blocked_domains: ['roblox.com', 'tiktok.com'],
  allowed_domains: ['vio.edu.vn'],
};

const originalFetch = globalThis.fetch;

let fetchCalls;
let activePolicy;
let patchedPolicy;
let patchStatus;
let activateStatus;
let networkFail;
let activePolicyStatus;
let dailyUsagePayload;
let topAppsPayload;
let topDomainsPayload;
let quotaUsagePayload;
let deleteChildDataStatus;

function jsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: {
      get: (name) => (String(name).toLowerCase() === 'content-type' ? 'application/json' : ''),
    },
    json: async () => body,
  };
}

function seed() {
  activePolicy = structuredClone(SEED_POLICY);
  patchedPolicy = null;
  patchStatus = 200;
  activateStatus = 200;
  networkFail = false;
  activePolicyStatus = 200;
  dailyUsagePayload = { daily_usage: [], today_minutes: 0 };
  topAppsPayload = { top_apps: [] };
  topDomainsPayload = { top_domains: [] };
  quotaUsagePayload = undefined;
  deleteChildDataStatus = 200;
}

function installFetchStub() {
  fetchCalls = [];
  globalThis.fetch = async (url, options = {}) => {
    const method = (options.method || 'GET').toUpperCase();
    const path = String(url);
    const body = options.body ? JSON.parse(options.body) : null;
    fetchCalls.push({ method, path, body });

    if (networkFail) throw new TypeError('network down');

    if (method === 'GET' && path === '/children') {
      return jsonResponse({
        children: [{ id: CHILD, name: 'Nhân A', age: 10, bonus_today_min: 0 }],
      });
    }
    if (method === 'GET' && path === '/devices') {
      return jsonResponse({
        devices: [
          {
            id: DEVICE,
            child_id: CHILD,
            name: 'PC em',
            last_seen_at: new Date().toISOString(),
            applied_policy_version: activePolicy?.version ?? 0,
          },
        ],
      });
    }
    if (method === 'GET' && /^\/devices\/dev-1\/status\?child_id=child-1$/.test(path)) {
      return jsonResponse({
        id: DEVICE,
        name: 'PC em',
        os: 'Windows 11 x64',
        online: true,
        is_locked: false,
        paused_until: null,
        lock_message: '',
        agent_version: 'v1.4.2-win64',
        last_sync: new Date().toISOString(),
        last_sync_epoch: Math.floor(Date.now() / 1000),
        policy_version: activePolicy?.version ?? 0,
        ip_address: '10.0.2.15',
      });
    }
    if (method === 'GET' && path === '/audit-logs?page=1&page_size=50') {
      return jsonResponse({ logs: [] });
    }
    if (method === 'GET' && /^\/children\/child-1\/policies\/active$/.test(path)) {
      if (activePolicyStatus !== 200) {
        return jsonResponse({ detail: 'No active policy found' }, activePolicyStatus);
      }
      return jsonResponse({ policy: activePolicy, hmac_signature: 'sig' });
    }
    if (method === 'GET' && /^\/(?:children\/child-1\/)?access-requests\?/.test(path)) {
      return jsonResponse({ requests: [] });
    }
    if (method === 'GET' && /^\/reports\/usage\/daily\?/.test(path)) {
      return jsonResponse(dailyUsagePayload);
    }
    if (method === 'GET' && /^\/reports\/top-apps\?/.test(path)) {
      return jsonResponse(topAppsPayload);
    }
    if (method === 'GET' && /^\/reports\/top-domains\?/.test(path)) {
      return jsonResponse(topDomainsPayload);
    }
    if (method === 'GET' && /^\/reports\/blocked-count\?/.test(path)) {
      return jsonResponse({ blocked_count: 0 });
    }
    if (
      quotaUsagePayload !== undefined &&
      method === 'GET' &&
      /^\/reports\/quota-usage\?/.test(path)
    ) {
      return jsonResponse(quotaUsagePayload);
    }
    if (method === 'PATCH' && /^\/access-requests\/[^?]+\?/.test(path)) {
      return jsonResponse({ id: 'req-1', status: 'approved' });
    }
    if (method === 'DELETE' && /^\/reports\/children\/child-1\/data$/.test(path)) {
      if (deleteChildDataStatus !== 200) {
        return jsonResponse({ detail: 'Not found' }, deleteChildDataStatus);
      }
      return jsonResponse({ deleted_events: 4 });
    }
    if (method === 'POST' && path === '/reports/retention/run') {
      return jsonResponse({ deleted_count: 0 });
    }
    if (method === 'PATCH' && /^\/children\/child-1\/policies\/[^/]+$/.test(path)) {
      if (patchStatus !== 200) return jsonResponse({ detail: 'patch failed' }, patchStatus);
      patchedPolicy = {
        id: `pol-v${activePolicy.version + 1}`,
        child_id: CHILD,
        version: activePolicy.version + 1,
        is_active: false,
        blocked_domains: body.blocked_domains,
        allowed_domains: body.allowed_domains,
      };
      return jsonResponse({ policy: patchedPolicy });
    }
    if (method === 'POST' && /\/activate$/.test(path)) {
      if (activateStatus !== 200) return jsonResponse({ detail: 'activate failed' }, activateStatus);
      activePolicy = { ...patchedPolicy, is_active: true };
      return jsonResponse({ policy: activePolicy, policy_version: activePolicy.version });
    }
    throw new Error(`Unexpected request: ${method} ${path}`);
  };
}

function calls(method, predicate = () => true) {
  return fetchCalls.filter((c) => c.method === method && predicate(c));
}

function lastCall(method) {
  return calls(method).pop();
}

beforeEach(() => {
  seed();
  installFetchStub();
  apiClient.__setUseMockForTests(false);
  apiClient.resetMockStore();
});

afterEach(() => {
  apiClient.__setUseMockForTests(null);
  globalThis.fetch = originalFetch;
});

test('real addCustomDomain: PATCH domains (new first, allowed preserved), activate, rehydrate; mock store untouched', async () => {
  const mockBefore = apiClient.__getMockCustomDomainsForTests(CHILD);

  const res = await apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'facebook.com', mode: 'block' });

  assert.equal(res.domain.domain, 'facebook.com');
  assert.equal(res.domain.mode, 'block');

  const patch = lastCall('PATCH');
  assert.ok(patch, 'must PATCH the active policy');
  assert.match(patch.path, /\/children\/child-1\/policies\/[^/]+$/);
  assert.deepEqual(patch.body.blocked_domains, ['facebook.com', 'roblox.com', 'tiktok.com']);
  assert.deepEqual(patch.body.allowed_domains, ['vio.edu.vn']);

  const patchIdx = fetchCalls.findIndex((c) => c.method === 'PATCH');
  const activateIdx = fetchCalls.findIndex((c) => c.method === 'POST' && c.path.endsWith('/activate'));
  assert.ok(patchIdx >= 0, 'must PATCH before activating');
  assert.ok(activateIdx > patchIdx, 'must activate the new policy version after PATCH');

  const domains = res.state.children[0].customDomains;
  const byDomain = Object.fromEntries(domains.map((d) => [d.domain, d.mode]));
  assert.equal(byDomain['facebook.com'], 'block');
  assert.equal(byDomain['vio.edu.vn'], 'allow');
  assert.equal(byDomain['roblox.com'], 'block');
  assert.equal(byDomain['tiktok.com'], 'block');

  assert.deepEqual(
    apiClient.__getMockCustomDomainsForTests(CHILD),
    mockBefore,
    'real mode must not mutate the mock store'
  );
  assert.ok(
    !apiClient.__getMockCustomDomainsForTests(CHILD).some((d) => d.domain === 'facebook.com'),
    'mock store must not contain the real-mode domain'
  );
});

test('real addCustomDomain allow mode adds an allowed domain without changing blocked rules', async () => {
  const res = await apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'youtube.com', mode: 'allow' });

  const patch = lastCall('PATCH');
  assert.deepEqual(patch.body.blocked_domains, ['roblox.com', 'tiktok.com']);
  assert.deepEqual([...patch.body.allowed_domains].sort(), ['vio.edu.vn', 'youtube.com']);
  assert.equal(res.state.children[0].customDomains.find((d) => d.domain === 'youtube.com').mode, 'allow');
});

test('real toggleCustomDomain flips block -> allow and updates both policy lists', async () => {
  const res = await apiClient.toggleCustomDomain(CHILD, DEVICE, 'dom:blocked:roblox.com');

  const patch = lastCall('PATCH');
  assert.deepEqual(patch.body.blocked_domains, ['tiktok.com']);
  assert.deepEqual([...patch.body.allowed_domains].sort(), ['roblox.com', 'vio.edu.vn']);

  const roblox = res.state.children[0].customDomains.find((d) => d.domain === 'roblox.com');
  assert.equal(roblox.mode, 'allow');
});

test('real deleteCustomDomain removes only the target and preserves the remainder', async () => {
  const res = await apiClient.deleteCustomDomain(CHILD, DEVICE, 'dom:blocked:tiktok.com');

  const patch = lastCall('PATCH');
  assert.deepEqual(patch.body.blocked_domains, ['roblox.com']);
  assert.deepEqual(patch.body.allowed_domains, ['vio.edu.vn']);

  const domains = res.state.children[0].customDomains;
  assert.ok(!domains.some((d) => d.domain === 'tiktok.com'));
  assert.ok(domains.some((d) => d.domain === 'roblox.com'));
  assert.ok(domains.some((d) => d.domain === 'vio.edu.vn'));
});

test('real add blocked NT6 domain is rejected client-side with 403 and no policy write', async () => {
  await assert.rejects(
    () => apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'truonghoc.edu.vn', mode: 'block' }),
    (err) => err instanceof ApiError && err.status === 403
  );
  assert.equal(fetchCalls.length, 0, 'NT6 guard must run before any network call');
});

test('real add duplicate domain is 409 without a policy write', async () => {
  await assert.rejects(
    () => apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'roblox.com', mode: 'block' }),
    (err) => err instanceof ApiError && err.status === 409
  );
  assert.equal(calls('PATCH').length, 0);
  assert.equal(calls('POST').length, 0);
});

test('real add surfaces backend 422 and never activates', async () => {
  patchStatus = 422;
  await assert.rejects(
    () => apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'example.com', mode: 'block' }),
    (err) => err instanceof ApiError && err.status === 422
  );
  assert.equal(calls('POST').filter((c) => c.path.endsWith('/activate')).length, 0);
});

test('real add surfaces activate 500 instead of claiming success', async () => {
  activateStatus = 500;
  await assert.rejects(
    () => apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'example.com', mode: 'block' }),
    (err) => err instanceof ApiError && err.status === 500
  );
});

test('real add maps network failure to ApiError status 0', async () => {
  networkFail = true;
  await assert.rejects(
    () => apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'example.com', mode: 'block' }),
    (err) => err instanceof ApiError && err.status === 0
  );
});

test('real domain edits with no active policy fail clearly with 409 (no invalid POST)', async () => {
  activePolicy = null;
  await assert.rejects(
    () => apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'example.com', mode: 'block' }),
    (err) => err instanceof ApiError && err.status === 409
  );
  assert.equal(calls('POST').length, 0, 'must not POST a domain-only policy payload');
});

test('real toggle/delete unknown domain returns 404 without a policy write', async () => {
  await assert.rejects(
    () => apiClient.toggleCustomDomain(CHILD, DEVICE, 'dom:blocked:nope.com'),
    (err) => err instanceof ApiError && err.status === 404
  );
  await assert.rejects(
    () => apiClient.deleteCustomDomain(CHILD, DEVICE, 'dom:blocked:nope.com'),
    (err) => err instanceof ApiError && err.status === 404
  );
  assert.equal(calls('PATCH').length, 0);
});

test('default mode is real and calls the backend (no silent mock fallback)', async () => {
  apiClient.__setUseMockForTests(null);
  assert.equal(apiClient.isMockMode, false);
  seed();
  const before = apiClient.__getMockCustomDomainsForTests(CHILD);
  const res = await apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'youtube.com', mode: 'block' });

  assert.ok(res.domain, 'real mode must return the domain item');
  assert.equal(res.domain.id, 'dom:block:youtube.com', 'real mode must use domain-based id scheme');
  assert.equal(apiClient.__getMockCustomDomainsForTests(CHILD).length, before.length, 'real mode must not mutate the mock store');
  const p = fetchCalls.find((c) => c.method === 'PATCH' && c.path.includes('/policies/'));
  assert.ok(p, 'real mode must call the real PATCH policy endpoint, not fall back to mock');
});

test('real mode hydrates device online/offline, active policy version/status, and preserves childId on status poll', async () => {
  assert.equal(apiClient.isMockMode, false);

  const state = await apiClient.getDashboardState({ fullName: 'Phụ huynh Real' });
  assert.equal(state.children.length, 1);
  const child = state.children[0];
  assert.equal(child.policyMeta.policyId, ACTIVE_POLICY_ID);
  assert.equal(child.policyMeta.version, 1);
  assert.equal(child.policyMeta.isActive, true);
  assert.equal(child.policyMeta.hmacDigest, 'sig');

  assert.equal(child.devices.length, 1);
  assert.equal(child.devices[0].online, true);
  assert.equal(child.devices[0].policyVersion, 1);

  const polled = await apiClient.getDeviceStatus(CHILD, DEVICE);
  assert.equal(polled.id, DEVICE);
  assert.equal(polled.childId, CHILD);
  assert.equal(polled.online, true);
  assert.equal(polled.policyVersion, 1);
});

test('real mode hydrates daily_usage (duration_min), top_apps (app + duration_min), top_domains (count -> unit: queries), and quota-usage (used_today_min + bonus_today_min)', async () => {
  dailyUsagePayload = {
    daily_usage: [
      { date: '2026-12-20', duration_min: 42.4 },
      { date: '2026-12-21', duration_min: 67.6, limit: 120 },
    ],
  };
  topAppsPayload = {
    top_apps: [
      { app: 'chrome.exe', duration_min: 55.4 },
      { app: 'Scratch.exe', duration_min: 23.8, group: 'Học tập' },
    ],
  };
  topDomainsPayload = {
    top_domains: [
      { domain: 'vio.edu.vn', count: 18, category: 'Giáo dục' },
      { domain: 'olm.vn', minutes: 25, category: 'Giáo dục' },
    ],
  };
  quotaUsagePayload = {
    used_today_min: 67.6,
    bonus_today_min: 15,
  };

  const state = await apiClient.getDashboardState({ fullName: 'Trần Minh' });
  const child = state.children[0];

  assert.equal(child.usedTodayMin, 68);
  assert.equal(child.bonusTodayMin, 15);
  assert.equal(child.dailyLimitMin, 90 + 15);

  assert.deepEqual(child.report.dailyUsage, [
    { day: '2026-12-20', minutes: 42, limit: 90 },
    { day: '2026-12-21', minutes: 68, limit: 120 },
  ]);

  assert.deepEqual(child.report.topApps, [
    { name: 'chrome.exe', group: 'Khác', minutes: 55 },
    { name: 'Scratch.exe', group: 'Học tập', minutes: 24 },
  ]);

  assert.deepEqual(child.report.topDomains, [
    { domain: 'vio.edu.vn', category: 'Giáo dục', minutes: 18, unit: 'queries' },
    { domain: 'olm.vn', category: 'Giáo dục', minutes: 25, unit: 'minutes' },
  ]);
});

test('fetchCustomDomainsReal maps HTTP 404 on /policies/active cleanly to Vietnamese 409 ApiError', async () => {
  activePolicyStatus = 404;

  await assert.rejects(
    () => apiClient.addCustomDomain(CHILD, DEVICE, { domain: 'example.com', mode: 'block' }),
    (err) =>
      err instanceof ApiError &&
      err.status === 409 &&
      err.message.includes('chưa có policy') &&
      !err.message.includes('No active policy found')
  );

  await assert.rejects(
    () => apiClient.toggleCustomDomain(CHILD, DEVICE, 'dom:blocked:roblox.com'),
    (err) => err instanceof ApiError && err.status === 409
  );

  await assert.rejects(
    () => apiClient.deleteCustomDomain(CHILD, DEVICE, 'dom:blocked:roblox.com'),
    (err) => err instanceof ApiError && err.status === 409
  );

  assert.equal(calls('PATCH').length, 0);
  assert.equal(calls('POST').length, 0);
});

test('real respondToRequest sends parent_reply query param when non-empty and omits when blank', async () => {
  await apiClient.respondToRequest(CHILD, 'req-101', 'approve', 'Làm bài tốt nhé con!');
  let patch = lastCall('PATCH');
  assert.ok(patch, 'must PATCH /access-requests/:id');
  const urlWithReply = new URL(patch.path, 'http://localhost');
  assert.equal(urlWithReply.pathname, '/access-requests/req-101');
  assert.equal(urlWithReply.searchParams.get('status'), 'approved');
  assert.equal(urlWithReply.searchParams.get('parent_reply'), 'Làm bài tốt nhé con!');

  await apiClient.respondToRequest(CHILD, 'req-102', 'reject', '   ');
  patch = lastCall('PATCH');
  const urlWithoutReply = new URL(patch.path, 'http://localhost');
  assert.equal(urlWithoutReply.pathname, '/access-requests/req-102');
  assert.equal(urlWithoutReply.searchParams.get('status'), 'rejected');
  assert.equal(urlWithoutReply.searchParams.has('parent_reply'), false);
});

test('real deleteChildData calls per-child DELETE /reports/children/:id/data and falls back to /reports/retention/run only on 404', async () => {
  await apiClient.deleteChildData(CHILD, DEVICE);
  assert.equal(
    calls('DELETE', (c) => c.path === '/reports/children/child-1/data').length,
    1
  );
  assert.equal(
    calls('POST', (c) => c.path === '/reports/retention/run').length,
    0
  );

  fetchCalls = [];
  deleteChildDataStatus = 404;
  await apiClient.deleteChildData(CHILD, DEVICE);
  assert.equal(
    calls('DELETE', (c) => c.path === '/reports/children/child-1/data').length,
    1
  );
  assert.equal(
    calls('POST', (c) => c.path === '/reports/retention/run').length,
    1
  );
});

test('real mode caches lastRealSessionUser so mutations preserve state.parentName', async () => {
  const initial = await apiClient.getDashboardState({ fullName: 'Nguyễn Thị Lan' });
  assert.equal(initial.parentName, 'Nguyễn Thị Lan');

  const afterMutation = await apiClient.addCustomDomain(CHILD, DEVICE, {
    domain: 'facebook.com',
    mode: 'block',
  });
  assert.equal(afterMutation.state.parentName, 'Nguyễn Thị Lan');
});
