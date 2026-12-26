import test, { beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { INITIAL_MOCK_STATE } from '../src/mocks/mockData.js';
import {
  apiClient,
  ApiError,
  buildReportCsv,
  DEMO_CREDENTIALS,
  formatCsvCell,
  filterAuditLogsForChild,
  normalizeAuditLog,
  sanitizeCsvCell,
} from '../src/services/apiClient.js';

test('Child View receives only audit records for the active child', () => {
  const logs = [
    normalizeAuditLog({
      id: 1,
      actor: 'Phụ huynh',
      action: 'update_policy',
      target_type: 'child',
      target_id: 'child-a',
      child_id: 'child-a',
      old_value: 'v1',
      new_value: 'v2',
      ip_address: '127.0.0.1',
      created_at: '2026-12-26T12:00:00Z',
    }),
    normalizeAuditLog({
      id: 2,
      actor: 'Phụ huynh',
      action: 'update_policy',
      target_type: 'child',
      target_id: 'child-b',
      child_id: 'child-b',
      old_value: 'v1',
      new_value: 'v2',
      ip_address: '127.0.0.1',
      created_at: '2026-12-26T12:01:00Z',
    }),
  ];

  assert.deepEqual(
    filterAuditLogsForChild(logs, 'child-a').map((log) => log.id),
    ['1']
  );
});

// BUG-03 regression: the Vite dev-server proxy must not rewrite the request
// Host/Origin toward the backend target (http://127.0.0.1:8000). If it did,
// ALLOWED_ORIGINS (which contains the dashboard origins on :5173 only) would
// reject the request with HTTP 403 "Invalid origin". changeOrigin=false
// preserves the dashboard origin so the backend accepts it.
test('BUG-03: Vite proxy uses changeOrigin=false (does not rewrite Origin to backend target)', async () => {
  const viteConfig = (await import('../vite.config.js')).default;
  assert.ok(viteConfig.server && viteConfig.server.proxy, 'proxy config must be present');
  for (const [prefix, cfg] of Object.entries(viteConfig.server.proxy)) {
    assert.ok(
      cfg.changeOrigin === false,
      `proxy prefix ${prefix} must use changeOrigin=false (got ${cfg.changeOrigin})`
    );
    assert.equal(cfg.target, 'http://127.0.0.1:8000');
  }
});

const ALLOWED_EVENT_TYPES = new Set([
  'app_start',
  'app_stop',
  'domain_query',
  'blocked_app',
  'blocked_domain',
  'quota_warning',
  'locked',
  'unlock_request',
  'override_granted',
]);

const EXPECTED_EVENT_FIELDS = [
  'event_id',
  'device_id',
  'child_id',
  'ts',
  'type',
  'subject',
  'duration_sec',
];

beforeEach(() => {
  apiClient.resetMockStore();
  // Unit tests run in explicit Mock Mode so they do not depend on a live backend.
  apiClient.__setUseMockForTests(true);
});

afterEach(() => {
  // Restore default Real Mode so no test silently leaves Mock Mode enabled.
  apiClient.__setUseMockForTests(null);
});

test('INITIAL_MOCK_STATE tuân thủ ma trận 7x48, NT6 allowlist và schema F3 7 trường (NT2)', () => {
  assert.ok(INITIAL_MOCK_STATE.children.length >= 1, 'Cần có ít nhất 1 hồ sơ trẻ mẫu');
  assert.ok(INITIAL_MOCK_STATE.nt6Allowlist.length >= 3, 'Cần đủ danh sách NT6 khóa cứng');

  for (const child of INITIAL_MOCK_STATE.children) {
    assert.equal(child.schedule.matrix.length, 7, `${child.id} phải có 7 hàng ngày`);
    for (const row of child.schedule.matrix) {
      assert.equal(row.length, 48, `${child.id} mỗi ngày phải có 48 khung 30 phút`);
      for (const cell of row) {
        assert.ok(cell === 0 || cell === 1, 'Giá trị ô ma trận phải là 0 hoặc 1');
      }
    }
    assert.ok(child.policyMeta?.policyId, 'Phải có policyMeta.policyId');
    assert.ok(child.policyMeta?.hmacDigest, 'Phải có policyMeta.hmacDigest');
  }

  assert.ok(Array.isArray(INITIAL_MOCK_STATE.events) && INITIAL_MOCK_STATE.events.length > 0);
  for (const ev of INITIAL_MOCK_STATE.events) {
    const keys = Object.keys(ev).sort();
    assert.deepEqual(keys, [...EXPECTED_EVENT_FIELDS].sort(), 'Sự kiện F3 phải có đúng 7 trường');
    assert.ok(ALLOWED_EVENT_TYPES.has(ev.type), `Loại sự kiện không hợp lệ: ${ev.type}`);
    assert.ok(Number.isFinite(ev.duration_sec) && ev.duration_sec >= 0, 'duration_sec phải >= 0');
    assert.equal(/https?:\/\/|[?#]|\/[^\s]+/.test(ev.subject), false, `NT2: subject không được chứa URL đầy đủ: ${ev.subject}`);
  }
});

test('Auth: đăng nhập demo, kiểm tra F5 đăng ký, khóa tạm 429 sau 5 lần sai và đăng xuất', async () => {
  const loginRes = await apiClient.login({
    email: DEMO_CREDENTIALS.email,
    password: DEMO_CREDENTIALS.password,
  });
  assert.equal(loginRes.user.email, DEMO_CREDENTIALS.email);
  assert.ok(loginRes.state.children.length > 0);

  await apiClient.logout();

  // Register validation (F5)
  await assert.rejects(
    () =>
      apiClient.register({
        fullName: 'A',
        email: 'short@test.local',
        password: 'Password1234',
        confirmPassword: 'Password1234',
        consentAccepted: true,
      }),
    (err) => err instanceof ApiError && err.status === 422
  );
  await assert.rejects(
    () =>
      apiClient.register({
        fullName: 'Phụ huynh Test',
        email: 'weak@test.local',
        password: '12345',
        confirmPassword: '12345',
        consentAccepted: true,
      }),
    (err) => err instanceof ApiError && err.status === 422
  );
  await assert.rejects(
    () =>
      apiClient.register({
        fullName: 'Phụ huynh Test',
        email: 'noconsent@test.local',
        password: 'StrongPassword123',
        confirmPassword: 'StrongPassword123',
        consentAccepted: false,
      }),
    (err) => err instanceof ApiError && err.status === 422
  );

  const regRes = await apiClient.register({
    fullName: 'Nguyễn Thị Kiểm Thử',
    email: `qa-${Date.now()}@openguardkid.local`,
    password: 'StrongPassword123',
    confirmPassword: 'StrongPassword123',
    consentAccepted: true,
  });
  assert.equal(regRes.user.fullName, 'Nguyễn Thị Kiểm Thử');
  await apiClient.logout();

  // 5 failed logins trigger HTTP 429 lockout
  for (let i = 0; i < 4; i += 1) {
    await assert.rejects(
      () => apiClient.login({ email: DEMO_CREDENTIALS.email, password: 'WrongPassword!' }),
      (err) => err instanceof ApiError && err.status === 401
    );
  }
  await assert.rejects(
    () => apiClient.login({ email: DEMO_CREDENTIALS.email, password: 'WrongPassword!' }),
    (err) => err instanceof ApiError && err.status === 429
  );
});

test('Children & Devices CRUD: tạo, sửa, ghép đôi 8 ký tự, đổi tên, gỡ thiết bị và xóa trẻ', async () => {
  await apiClient.login({
    email: DEMO_CREDENTIALS.email,
    password: DEMO_CREDENTIALS.password,
  });

  // Invalid child age
  await assert.rejects(
    () => apiClient.createChild({ name: 'Bé Test', age: 25 }),
    (err) => err instanceof ApiError && err.status === 422
  );

  const created = await apiClient.createChild({ name: 'Bé Gia Huy', age: 9 });
  assert.equal(created.child.name, 'Bé Gia Huy');
  assert.equal(created.child.age, 9);

  const updated = await apiClient.updateChild(created.child.id, { name: 'Gia Huy Lớp 4', age: 10 });
  assert.equal(updated.child.name, 'Gia Huy Lớp 4');

  const pairGen = await apiClient.generatePairingCode(created.child.id, 'PC-GIA-HUY');
  assert.match(pairGen.code, /^[A-Z0-9]{8}$/);
  assert.equal(pairGen.expiresInSeconds, 600);

  const pairVerify = await apiClient.verifyPairingCode(created.child.id, pairGen.code);
  assert.equal(pairVerify.device.name, 'PC-GIA-HUY');

  const renamed = await apiClient.renameDevice(
    created.child.id,
    pairVerify.device.id,
    'LAPTOP-HOC-TAP'
  );
  assert.equal(renamed.device.name, 'LAPTOP-HOC-TAP');

  const afterRevoke = await apiClient.revokeDevice(created.child.id, pairVerify.device.id);
  const childAfterRevoke = afterRevoke.state.children.find((c) => c.id === created.child.id);
  assert.equal(childAfterRevoke.devices.length, 0);

  const afterDelete = await apiClient.deleteChild(created.child.id);
  assert.equal(
    afterDelete.state.children.some((c) => c.id === created.child.id),
    false
  );
});

test('Policy, Apps SHA-256, Custom Domains (NT2/NT6), Commands, Requests, Events & Delete Data', async () => {
  const loginRes = await apiClient.login({
    email: DEMO_CREDENTIALS.email,
    password: DEMO_CREDENTIALS.password,
  });
  const child = loginRes.state.children[0];
  const device = child.devices[0];
  const initialVersion = device.policyVersion;

  // Quota update bumps policy version
  const quotaRes = await apiClient.saveScheduleQuotas(child.id, device.id, {
    weekdayLimitMin: 105,
    weekendLimitMin: 180,
    groupLimits: { studyUnlimited: true, studyMin: 120, gamesMin: 30, entertainmentMin: 45 },
  });
  assert.equal(quotaRes.policyVersion, initialVersion + 1);

  // Matrix update
  const newMatrix = Array.from({ length: 7 }, () => Array.from({ length: 48 }, (_, s) => (s >= 16 && s <= 39 ? 1 : 0)));
  const matrixRes = await apiClient.saveScheduleMatrix(child.id, device.id, newMatrix);
  assert.equal(matrixRes.totalSlots, 7 * 24);

  // Invalid SHA-256 rejected
  await assert.rejects(
    () =>
      apiClient.addApp(child.id, device.id, {
        name: 'BadApp',
        processName: 'bad.exe',
        sha256: 'not-a-hash',
        group: 'Khác',
        blocked: true,
      }),
    (err) => err instanceof ApiError && err.status === 422
  );

  // Valid app add -> toggle -> delete
  const validHash = 'a'.repeat(64);
  const addAppRes = await apiClient.addApp(child.id, device.id, {
    name: 'Scratch Desktop',
    processName: 'scratch.exe',
    sha256: validHash,
    group: 'Học tập',
    blocked: false,
  });
  assert.equal(addAppRes.app.sha256, validHash);
  const toggleAppRes = await apiClient.toggleApp(child.id, device.id, addAppRes.app.id);
  const toggledApp = toggleAppRes.state.children
    .find((c) => c.id === child.id)
    .apps.find((a) => a.id === addAppRes.app.id);
  assert.equal(toggledApp.blocked, true);
  const delAppRes = await apiClient.deleteApp(child.id, device.id, addAppRes.app.id);
  assert.equal(
    delAppRes.state.children.find((c) => c.id === child.id).apps.some((a) => a.id === addAppRes.app.id),
    false
  );

  // NT2 rejects full URL with path/query
  await assert.rejects(
    () =>
      apiClient.addCustomDomain(child.id, device.id, {
        domain: 'https://example.com/watch?v=123',
        mode: 'block',
      }),
    (err) => err instanceof ApiError && err.status === 422
  );

  // NT6 blocks banning protected domains
  await assert.rejects(
    () =>
      apiClient.addCustomDomain(child.id, device.id, {
        domain: 'tongdai111.vn',
        mode: 'block',
      }),
    (err) => err instanceof ApiError && err.status === 403
  );
  await assert.rejects(
    () =>
      apiClient.addCustomDomain(child.id, device.id, {
        domain: 'truonghoc.edu.vn',
        mode: 'block',
      }),
    (err) => err instanceof ApiError && err.status === 403
  );

  // Custom domain add -> toggle -> delete
  // Chọn miền chưa có trong fixture ban đầu của child-1 (vio.edu.vn, roblox.com, tiktok.com).
  const domRes = await apiClient.addCustomDomain(child.id, device.id, {
    domain: 'facebook.com',
    mode: 'block',
    note: 'Tạm chặn trong tuần thi',
  });
  assert.equal(domRes.domain.domain, 'facebook.com');
  const domToggled = await apiClient.toggleCustomDomain(child.id, device.id, domRes.domain.id);
  assert.equal(
    domToggled.state.children
      .find((c) => c.id === child.id)
      .customDomains.find((d) => d.id === domRes.domain.id).mode,
    'allow'
  );
  const domDeleted = await apiClient.deleteCustomDomain(child.id, device.id, domRes.domain.id);
  assert.equal(
    domDeleted.state.children
      .find((c) => c.id === child.id)
      .customDomains.some((d) => d.id === domRes.domain.id),
    false
  );

  // Emergency lock logs `locked` event & bonus_15m increases dailyLimitMin
  const lockRes = await apiClient.sendEmergencyCommand(child.id, device.id, 'lock', 'Đến giờ ăn tối');
  assert.equal(
    lockRes.state.children.find((c) => c.id === child.id).devices[0].isLocked,
    true
  );
  const lockedEvents = await apiClient.getEvents({ childId: child.id, type: 'locked' });
  assert.ok(lockedEvents.events.length >= 1, 'Lệnh lock phải sinh sự kiện locked');

  const bonusRes = await apiClient.sendEmergencyCommand(child.id, device.id, 'bonus_15m');
  assert.equal(
    bonusRes.state.children.find((c) => c.id === child.id).bonusTodayMin,
    child.bonusTodayMin + 15
  );

  // Child request submit + parent approve
  const reqRes = await apiClient.submitChildRequest(
    child.id,
    'extra_time',
    '+15 phút',
    'Con cần hoàn thành bài tập Toán'
  );
  const newestReq = reqRes.state.children.find((c) => c.id === child.id).requests[0];
  const approvedRes = await apiClient.respondToRequest(child.id, newestReq.id, 'approve', 'Đồng ý nhé!');
  const resolvedReq = approvedRes.state.children
    .find((c) => c.id === child.id)
    .requests.find((r) => r.id === newestReq.id);
  assert.equal(resolvedReq.status, 'approved');
  assert.equal(resolvedReq.parentReply, 'Đồng ý nhé!');

  // Delete child data clears events and report + logs Audit entry
  const wiped = await apiClient.deleteChildData(child.id, device.id);
  const wipedChild = wiped.state.children.find((c) => c.id === child.id);
  assert.equal(wipedChild.report.blockedCountWeek, 0);
  assert.equal(wipedChild.report.topApps.length, 0);
  assert.equal(wipedChild.report.topDomains.length, 0);

  const afterWipeEvents = await apiClient.getEvents({ childId: child.id });
  assert.equal(afterWipeEvents.events.length, 0);
  assert.ok(wiped.state.auditLogs.length >= 5, 'Nhật ký kiểm toán (NT5) phải ghi nhận mọi thay đổi');
});

test('CSV export: chống chèn công thức bảng tính (CSV Formula Injection)', () => {
  const dangerousCases = [
    ["=CMD|'/C calc'!A0", "'=CMD|'/C calc'!A0"],
    ['+1+1', "'+1+1"],
    ['-1+1', "'-1+1"],
    ['@SUM(1,2)', "'@SUM(1,2)"],
    ['\t=1+1', "'\t=1+1"],
    ['\r=1+1', "'\r=1+1"],
    ['  =HYPERLINK("http://evil","x")', "'  =HYPERLINK(\"http://evil\",\"x\")"],
  ];

  for (const [input, expectedSanitized] of dangerousCases) {
    assert.equal(sanitizeCsvCell(input), expectedSanitized);
    const quoted = formatCsvCell(input);
    assert.equal(quoted, `"${expectedSanitized.replace(/"/g, '""')}"`);
    assert.ok(quoted.startsWith('"\''), `Ô nguy hiểm phải bắt đầu bằng "' : ${quoted}`);
  }

  // Safe values remain unprefixed
  assert.equal(sanitizeCsvCell('vio.edu.vn'), 'vio.edu.vn');
  assert.equal(formatCsvCell(45), '"45"');
  assert.equal(formatCsvCell(null), '""');

  // Full report CSV serialization neutralizes formulas across child name, apps, and domains
  const csv = buildReportCsv({
    id: 'child-sec',
    name: "=CMD|'/C calc'!A0",
    report: {
      dailyUsage: [{ day: 'T2', minutes: 30, limit: 90 }],
      topApps: [{ name: '+1+1', group: '@SUM(1,2)', minutes: 20 }],
      topDomains: [{ domain: '-2+3', category: '\t=evil()', minutes: 10 }],
    },
  });

  assert.ok(csv.startsWith('\uFEFF'), 'CSV phải có UTF-8 BOM cho Excel tiếng Việt');
  assert.ok(csv.includes('"\'=CMD|\'/C calc\'!A0"'));
  assert.ok(csv.includes('"\'+1+1"'));
  assert.ok(csv.includes('"\'@SUM(1,2)"'));
  assert.ok(csv.includes('"\'-2+3"'));
  assert.ok(csv.includes('"\'\t=evil()"'));
});

test('Real Mode không tự fallback sang Mock dữ liệu giả khi backend không có (BUG-A)', async () => {
  // Không bật Mock Mode (mockOverride = null, USE_MOCK = false) và không có backend chạy.
  apiClient.__setUseMockForTests(false);
  try {
    await assert.rejects(
      () => apiClient.getSession(),
      (err) => err instanceof ApiError && err.status === 0
    );
  } finally {
    apiClient.__setUseMockForTests(true);
  }
});

