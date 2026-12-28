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
    // Wave 2B endpoints
    if (method === 'GET' && path === '/children/child-1') {
      return jsonResponse({
        id: CHILD,
        parent_id: 'parent-1',
        name: 'Nhân A',
        age: 10,
        bonus_today_min: 15,
      });
    }
    if (method === 'GET' && path === '/children/child-1/child-view') {
      return jsonResponse({
        accounts: [
          {
            id: 'cv-1',
            email: 'be@example.com',
            full_name: 'Child View (Nhân A)',
            role: 'child-view',
            child_id: CHILD,
            is_active: true,
            created_at: '2026-12-27T10:00:00Z',
          },
        ],
      });
    }
    if (method === 'POST' && path === '/children/child-1/child-view') {
      return jsonResponse(
        {
          id: 'cv-new-1',
          email: body.email,
          full_name: body.full_name || 'Child View (Nhân A)',
          role: 'child-view',
          child_id: CHILD,
          is_active: true,
          created_at: '2026-12-27T10:05:00Z',
        },
        201
      );
    }
    if (method === 'DELETE' && /^\/children\/child-1\/child-view\/[^/]+$/.test(path)) {
      const accountId = path.split('/').pop();
      return jsonResponse({ revoked: true, account_id: accountId });
    }
    if (method === 'GET' && path === '/children/child-1/app-groups') {
      return jsonResponse({
        groups: [
          {
            id: 'grp-1',
            child_id: CHILD,
            name: 'Games',
            description: 'PC Games',
            daily_limit_min: 45,
            is_archived: false,
            items: [{ id: 'itm-1', app_identifier: 'steam.exe', display_name: 'Steam' }],
            created_at: '2026-12-27T08:00:00Z',
            updated_at: '2026-12-27T08:00:00Z',
          },
        ],
      });
    }
    if (method === 'POST' && path === '/children/child-1/app-groups') {
      return jsonResponse(
        {
          id: 'grp-created-1',
          child_id: CHILD,
          name: body.name,
          description: body.description ?? null,
          daily_limit_min: body.daily_limit_min ?? null,
          is_archived: false,
          items: (body.items || []).map((it, idx) => ({
            id: `itm-${idx}`,
            app_identifier: it.app_identifier,
            display_name: it.display_name ?? null,
          })),
          created_at: '2026-12-27T09:00:00Z',
          updated_at: '2026-12-27T09:00:00Z',
        },
        201
      );
    }
    if (method === 'PATCH' && /^\/children\/child-1\/app-groups\/[^/]+$/.test(path)) {
      const gid = path.split('/').pop();
      return jsonResponse({
        id: gid,
        child_id: CHILD,
        name: body.name || 'Games',
        description: body.description ?? null,
        daily_limit_min: body.daily_limit_min ?? null,
        is_archived: Boolean(body.is_archived),
        items: (body.items || []).map((it, idx) => ({
          id: `itm-${idx}`,
          app_identifier: it.app_identifier,
          display_name: it.display_name ?? null,
        })),
        created_at: '2026-12-27T08:00:00Z',
        updated_at: '2026-12-27T09:30:00Z',
      });
    }
    if (method === 'DELETE' && /^\/children\/child-1\/app-groups\/[^/?]+(?:\?archive=true)?$/.test(path)) {
      const archived = path.includes('archive=true');
      const gid = path.split('?')[0].split('/').pop();
      return jsonResponse({ id: gid, archived, deleted: !archived });
    }
    if (method === 'GET' && path === '/children/child-1/app-groups/usage') {
      return jsonResponse({
        child_id: CHILD,
        date: '2026-12-27',
        groups: [
          {
            group_id: 'grp-1',
            name: 'Games',
            daily_limit_min: 45,
            used_min: 30.5,
            remaining_min: 14.5,
            exceeded: false,
          },
        ],
      });
    }
    if (method === 'GET' && path === '/children/child-1/reward-tasks') {
      return jsonResponse({
        tasks: [
          {
            id: 'task-1',
            child_id: CHILD,
            parent_id: 'parent-1',
            title: 'Làm bài tập Toán',
            description: 'Trang 42',
            reward_minutes: 20,
            due_at: null,
            status: 'assigned',
            child_note: null,
            parent_note: null,
            submitted_at: null,
            resolved_at: null,
            credited_at: null,
            created_at: '2026-12-27T07:00:00Z',
            updated_at: '2026-12-27T07:00:00Z',
          },
        ],
      });
    }
    if (method === 'POST' && path === '/children/child-1/reward-tasks') {
      return jsonResponse(
        {
          id: 'task-created-1',
          child_id: CHILD,
          parent_id: 'parent-1',
          title: body.title,
          description: body.description ?? null,
          reward_minutes: body.reward_minutes,
          due_at: body.due_at ?? null,
          status: 'assigned',
          child_note: null,
          parent_note: null,
          submitted_at: null,
          resolved_at: null,
          credited_at: null,
          created_at: '2026-12-27T10:00:00Z',
          updated_at: '2026-12-27T10:00:00Z',
        },
        201
      );
    }
    if (method === 'POST' && /^\/children\/child-1\/reward-tasks\/[^/]+\/submit$/.test(path)) {
      const tid = path.split('/')[4];
      return jsonResponse({
        id: tid,
        child_id: CHILD,
        parent_id: 'parent-1',
        title: 'Làm bài tập Toán',
        description: null,
        reward_minutes: 20,
        due_at: null,
        status: 'submitted',
        child_note: body.child_note ?? null,
        parent_note: null,
        submitted_at: '2026-12-27T10:15:00Z',
        resolved_at: null,
        credited_at: null,
        created_at: '2026-12-27T10:00:00Z',
        updated_at: '2026-12-27T10:15:00Z',
      });
    }
    if (method === 'POST' && /^\/children\/child-1\/reward-tasks\/[^/]+\/review$/.test(path)) {
      const tid = path.split('/')[4];
      const approved = body.decision === 'approve';
      return jsonResponse({
        id: tid,
        child_id: CHILD,
        parent_id: 'parent-1',
        title: 'Làm bài tập Toán',
        description: null,
        reward_minutes: 20,
        due_at: null,
        status: approved ? 'approved' : 'rejected',
        child_note: 'Con làm xong rồi ạ',
        parent_note: body.parent_note ?? null,
        submitted_at: '2026-12-27T10:15:00Z',
        resolved_at: '2026-12-27T10:20:00Z',
        credited_at: approved ? '2026-12-27T10:20:00Z' : null,
        created_at: '2026-12-27T10:00:00Z',
        updated_at: '2026-12-27T10:20:00Z',
      });
    }
    if (method === 'GET' && path === '/auth/2fa/status') {
      return jsonResponse({ enabled: false, recovery_codes_remaining: 0 });
    }
    if (method === 'POST' && path === '/auth/2fa/enroll') {
      return jsonResponse({
        secret: 'JBSWY3DPEHPK3PXP',
        otpauth_uri: 'otpauth://totp/OpenGuard%20Kids:parent@example.com?secret=JBSWY3DPEHPK3PXP&issuer=OpenGuard+Kids',
      });
    }
    if (method === 'POST' && path === '/auth/2fa/verify') {
      if (body.code === '000000') {
        return jsonResponse({ detail: 'Invalid TOTP code' }, 401);
      }
      return jsonResponse({
        enabled: true,
        recovery_codes: ['AAAA-BBBB', 'CCCC-DDDD', 'EEEE-FFFF', 'GGGG-HHHH', 'JJJJ-KKKK', 'LLLL-MMMM', 'NNNN-PPPP', 'QQQQ-RRRR'],
      });
    }
    if (method === 'POST' && path === '/auth/2fa/disable') {
      return jsonResponse({ enabled: false });
    }
    if (method === 'GET' && /^\/reports\/export\/csv\?child_id=child-1&days=7$/.test(path)) {
      return {
        ok: true,
        status: 200,
        headers: {
          get: (name) => {
            const k = String(name).toLowerCase();
            if (k === 'content-type') return 'text/csv; charset=utf-8';
            if (k === 'content-disposition') return 'attachment; filename="openguard-report-child-1.csv"';
            return '';
          },
        },
        text: async () => '\ufefftimestamp,child_name,device_id,type,subject,duration_sec\n2026-12-27T08:00:00Z,Nhân A,dev-1,domain_query,vio.edu.vn,600\n',
      };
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

test('Wave 2B F5: createChildViewAccount, listChildViewAccounts & revokeChildViewAccount', async () => {
  await assert.rejects(
    () => apiClient.createChildViewAccount(CHILD, { email: 'kid@example.com', password: 'short' }),
    (err) => err instanceof ApiError && err.status === 422
  );
  assert.equal(fetchCalls.length, 0, 'password < 10 chars rejected client-side before fetch');

  const created = await apiClient.createChildViewAccount(CHILD, {
    email: 'kid1@example.com',
    password: 'StrongKidPassword123',
    fullName: 'Góc Bé Minh',
  });
  assert.equal(created.id, 'cv-new-1');
  assert.equal(created.email, 'kid1@example.com');
  assert.equal(created.role, 'child-view');
  assert.equal(created.childId, CHILD);

  const postCall = calls('POST', (c) => c.path === '/children/child-1/child-view')[0];
  assert.ok(postCall, 'must POST /children/child-1/child-view');
  assert.equal(postCall.body.full_name, 'Góc Bé Minh');

  const listed = await apiClient.listChildViewAccounts(CHILD);
  assert.equal(listed.accounts.length, 1);
  assert.equal(listed.accounts[0].isActive, true);

  const revoked = await apiClient.revokeChildViewAccount(CHILD, 'cv-new-1');
  assert.deepEqual(revoked, { revoked: true, account_id: 'cv-new-1' });
  assert.equal(
    calls('DELETE', (c) => c.path === '/children/child-1/child-view/cv-new-1').length,
    1
  );
});

test('Wave 2B F1: createAppGroup, updateAppGroup, deleteAppGroup(archive) & getAppGroupsUsage', async () => {
  const created = await apiClient.createAppGroup(CHILD, {
    name: 'Nhóm Game',
    description: 'Game cuối ngày',
    dailyLimitMin: 45,
    items: [{ appIdentifier: 'Steam.EXE', displayName: 'Steam' }],
  });
  assert.equal(created.id, 'grp-created-1');
  assert.equal(created.dailyLimitMin, 45);
  assert.equal(created.items[0].appIdentifier, 'steam.exe');

  const postCall = calls('POST', (c) => c.path === '/children/child-1/app-groups')[0];
  assert.deepEqual(postCall.body, {
    name: 'Nhóm Game',
    description: 'Game cuối ngày',
    daily_limit_min: 45,
    items: [{ app_identifier: 'steam.exe', display_name: 'Steam' }],
  });

  const updated = await apiClient.updateAppGroup(CHILD, 'grp-created-1', {
    dailyLimitMin: null,
  });
  assert.equal(updated.dailyLimitMin, null);
  const patchCall = calls('PATCH', (c) => c.path === '/children/child-1/app-groups/grp-created-1')[0];
  assert.equal(patchCall.body.daily_limit_min, null);

  const usage = await apiClient.getAppGroupsUsage(CHILD);
  assert.equal(usage.childId, CHILD);
  assert.equal(usage.groups.length, 1);
  assert.equal(usage.groups[0].usedMin, 30.5);
  assert.equal(usage.groups[0].remainingMin, 14.5);
  assert.equal(usage.groups[0].exceeded, false);

  const archived = await apiClient.deleteAppGroup(CHILD, 'grp-created-1', { archive: true });
  assert.deepEqual(archived, { id: 'grp-created-1', archived: true, deleted: false });
  assert.equal(
    calls('DELETE', (c) => c.path === '/children/child-1/app-groups/grp-created-1?archive=true').length,
    1
  );
});

test('Wave 2B F1: createRewardTask, submitRewardTask & reviewRewardTask', async () => {
  const created = await apiClient.createRewardTask(CHILD, {
    title: 'Làm bài tập Toán',
    description: 'Trang 42',
    rewardMinutes: 20,
  });
  assert.equal(created.id, 'task-created-1');
  assert.equal(created.rewardMinutes, 20);
  assert.equal(created.status, 'assigned');

  const postCreate = calls('POST', (c) => c.path === '/children/child-1/reward-tasks')[0];
  assert.deepEqual(postCreate.body, {
    title: 'Làm bài tập Toán',
    reward_minutes: 20,
    description: 'Trang 42',
  });

  const submitted = await apiClient.submitRewardTask(CHILD, 'task-created-1', 'Con làm xong rồi ạ');
  assert.equal(submitted.status, 'submitted');
  assert.equal(submitted.childNote, 'Con làm xong rồi ạ');

  const postSubmit = calls('POST', (c) => c.path === '/children/child-1/reward-tasks/task-created-1/submit')[0];
  assert.deepEqual(postSubmit.body, { child_note: 'Con làm xong rồi ạ' });

  const approved = await apiClient.reviewRewardTask(CHILD, 'task-created-1', 'approve', 'Giỏi lắm!');
  assert.equal(approved.status, 'approved');
  assert.equal(approved.parentNote, 'Giỏi lắm!');
  assert.ok(approved.creditedAt, 'approved task must carry creditedAt');

  const postReview = calls('POST', (c) => c.path === '/children/child-1/reward-tasks/task-created-1/review')[0];
  assert.deepEqual(postReview.body, { decision: 'approve', parent_note: 'Giỏi lắm!' });
});

test('Wave 2B F5: enrollTotp, verifyTotpEnrollment (with 401 non-logout safety) & disableTotp', async () => {
  let unauthorizedCalled = false;
  apiClient.setUnauthorizedHandler(() => {
    unauthorizedCalled = true;
  });

  try {
    const status = await apiClient.getTotpStatus();
    assert.deepEqual(status, { enabled: false, recoveryCodesRemaining: 0 });

    const enrolled = await apiClient.enrollTotp();
    assert.equal(enrolled.secret, 'JBSWY3DPEHPK3PXP');
    assert.ok(enrolled.otpauthUri.startsWith('otpauth://totp/'));

    // Invalid TOTP code returns 401 without forcing logout via unauthorizedHandler
    await assert.rejects(
      () => apiClient.verifyTotpEnrollment('000000'),
      (err) => err instanceof ApiError && err.status === 401
    );
    assert.equal(unauthorizedCalled, false, '401 on /auth/2fa/verify must not trigger session logout');

    const verified = await apiClient.verifyTotpEnrollment('123456');
    assert.equal(verified.enabled, true);
    assert.equal(verified.recoveryCodes.length, 8);

    const disabled = await apiClient.disableTotp({ password: 'ParentPassword123', code: 'AAAA-BBBB' });
    assert.equal(disabled.enabled, false);
    const disableCall = calls('POST', (c) => c.path === '/auth/2fa/disable')[0];
    assert.deepEqual(disableCall.body, { password: 'ParentPassword123', code: 'AAAA-BBBB' });
  } finally {
    apiClient.setUnauthorizedHandler(null);
  }
});

test('Wave 2B F3: downloadReportCsv hits /reports/export/csv in Real Mode and falls back cleanly in Mock Mode', async () => {
  const realCsv = await apiClient.downloadReportCsv({ id: CHILD, name: 'Nhân A' }, 7);
  assert.equal(realCsv.filename, 'openguard-report-child-1.csv');
  assert.ok(realCsv.csvText.includes('vio.edu.vn'));
  assert.equal(
    calls('GET', (c) => c.path === '/reports/export/csv?child_id=child-1&days=7').length,
    1
  );

  // Mock mode fallback
  apiClient.__setUseMockForTests(true);
  const mockCsv = await apiClient.downloadReportCsv(
    {
      id: 'child-mock',
      name: '=CMD()test',
      report: {
        dailyUsage: [{ day: 'T2', minutes: 20, limit: 90 }],
        topApps: [],
        topDomains: [],
      },
    },
    7
  );
  assert.equal(mockCsv.filename, 'ogk-report-child-mock.csv');
  assert.ok(mockCsv.csvText.startsWith('\uFEFF'));
  assert.ok(mockCsv.csvText.includes('"\'=CMD()test"'));
});

test('Wave 2B F4: child-view real session hydrates assigned child, scoped audit logs & reward tasks without calling parent-only endpoints', async () => {
  // Override /audit-logs to return a scoped child log carrying child_id
  const prevFetch = globalThis.fetch;
  globalThis.fetch = async (url, options = {}) => {
    const method = (options.method || 'GET').toUpperCase();
    const path = String(url);
    if (method === 'GET' && path === '/audit-logs?page=1&page_size=50') {
      fetchCalls.push({ method, path, body: null });
      return jsonResponse({
        logs: [
          {
            id: 42,
            child_id: CHILD,
            actor: 'Phụ huynh',
            action: 'policy_activated',
            target_type: 'policy',
            target_id: ACTIVE_POLICY_ID,
            old_value: null,
            new_value: { version: 1 },
            ip_address: null,
            created_at: '2026-12-27T08:00:00Z',
          },
        ],
      });
    }
    return prevFetch(url, options);
  };

  quotaUsagePayload = {
    child_id: CHILD,
    used_today_min: 35,
    bonus_today_min: 15,
    limit_min: 105,
  };

  const state = await apiClient.getDashboardState({
    id: 'cv-1',
    email: 'be@example.com',
    fullName: 'Child View (Nhân A)',
    role: 'child-view',
  });

  assert.equal(state.children.length, 1);
  assert.equal(state.children[0].id, CHILD);
  assert.equal(state.children[0].usedTodayMin, 35);
  assert.equal(state.children[0].dailyLimitMin, 105);
  assert.equal(state.children[0].rewardTasks.length, 1);
  assert.equal(state.auditLogs.length, 1);
  assert.equal(state.auditLogs[0].ip, '—');

  // Must NOT call parent-only list endpoints (/children or /devices)
  assert.equal(calls('GET', (c) => c.path === '/children').length, 0);
  assert.equal(calls('GET', (c) => c.path === '/devices').length, 0);
});
