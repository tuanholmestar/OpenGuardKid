import test from 'node:test';
import assert from 'node:assert/strict';
import { INITIAL_MOCK_STATE } from '../src/mocks/mockData.js';
import { apiClient, DEMO_CREDENTIALS } from '../src/services/apiClient.js';

test('INITIAL_MOCK_STATE complies with 7x48 matrix and NT2/NT6 rules', () => {
  assert.ok(INITIAL_MOCK_STATE.children.length >= 2);
  for (const child of INITIAL_MOCK_STATE.children) {
    assert.equal(child.schedule.matrix.length, 7);
    for (const row of child.schedule.matrix) {
      assert.equal(row.length, 48);
    }
    for (const dom of child.report.topDomains) {
      assert.ok(!dom.domain.includes('/'), `Domain must not include URL path: ${dom.domain}`);
      assert.ok(!dom.domain.startsWith('http'), `Domain must not include protocol: ${dom.domain}`);
    }
  }
  const nt6Ids = INITIAL_MOCK_STATE.nt6Allowlist.map((i) => i.id);
  assert.ok(nt6Ids.includes('nt6-school'));
  assert.ok(nt6Ids.includes('nt6-111'));
  assert.ok(nt6Ids.includes('nt6-sos'));
});

test('Auth: login, wrong password lockout after 5 attempts, and register validation', async () => {
  apiClient.resetMockStore();

  const loginRes = await apiClient.login({
    email: DEMO_CREDENTIALS.email,
    password: DEMO_CREDENTIALS.password,
  });
  assert.equal(loginRes.user.email, DEMO_CREDENTIALS.email);

  // Register validation: password < 10 chars rejected (F5)
  await assert.rejects(
    () =>
      apiClient.register({
        fullName: 'Phu Huynh Test',
        email: 'newparent@example.com',
        password: 'short',
        confirmPassword: 'short',
        consentAccepted: true,
      }),
    { status: 422 }
  );

  // Register success
  const regRes = await apiClient.register({
    fullName: 'Trần Minh Tâm',
    email: 'tam@example.com',
    password: 'StrongPassword#2026',
    confirmPassword: 'StrongPassword#2026',
    consentAccepted: true,
  });
  assert.equal(regRes.user.fullName, 'Trần Minh Tâm');

  // Lockout after 5 failed attempts (F5)
  for (let i = 0; i < 4; i += 1) {
    await assert.rejects(
      () => apiClient.login({ email: DEMO_CREDENTIALS.email, password: 'wrong-password' }),
      { status: 401 }
    );
  }
  await assert.rejects(
    () => apiClient.login({ email: DEMO_CREDENTIALS.email, password: 'wrong-password' }),
    { status: 429 }
  );
});

test('Children & Devices CRUD: create child, pair device, rename, revoke token, delete child', async () => {
  apiClient.resetMockStore();

  const created = await apiClient.createChild({ name: 'Bé An', age: 8 });
  assert.equal(created.child.name, 'Bé An');
  assert.equal(created.child.devices.length, 0);

  const pairGen = await apiClient.generatePairingCode(created.child.id, 'PC-BE-AN');
  assert.match(pairGen.code, /^[A-Z0-9]{8}$/);

  const pairVer = await apiClient.verifyPairingCode(created.child.id, pairGen.code);
  assert.equal(pairVer.device.name, 'PC-BE-AN');

  const renamed = await apiClient.renameDevice(created.child.id, pairVer.device.id, 'LAPTOP-AN-01');
  assert.equal(renamed.device.name, 'LAPTOP-AN-01');

  const revoked = await apiClient.revokeDevice(created.child.id, pairVer.device.id);
  const childAfterRevoke = revoked.state.children.find((c) => c.id === created.child.id);
  assert.equal(childAfterRevoke.devices.length, 0);

  const deleted = await apiClient.deleteChild(created.child.id);
  assert.ok(!deleted.state.children.some((c) => c.id === created.child.id));
});

test('Policy, Apps SHA-256, Custom Domains (NT2 & NT6), and Event API', async () => {
  apiClient.resetMockStore();
  const childId = 'child-1';
  const deviceId = 'dev-1';

  // Schedule quotas & matrix bump policy version
  const quotaRes = await apiClient.saveScheduleQuotas(childId, deviceId, {
    weekdayLimitMin: 100,
    weekendLimitMin: 160,
    groupLimits: { studyUnlimited: true, studyMin: 120, gamesMin: 30, entertainmentMin: 40 },
  });
  assert.equal(quotaRes.policyVersion, 15);

  // Reject invalid SHA-256
  await assert.rejects(
    () =>
      apiClient.addApp(childId, deviceId, {
        name: 'BadApp',
        processName: 'bad.exe',
        sha256: '1234',
        group: 'Khác',
        blocked: true,
      }),
    { status: 422 }
  );

  // Reject full URL in custom domain (NT2)
  await assert.rejects(
    () =>
      apiClient.addCustomDomain(childId, deviceId, {
        domain: 'https://example.com/path/secret',
        mode: 'block',
      }),
    { status: 422 }
  );

  // Reject blocking NT6 protected domain (.edu.vn / tongdai111.vn)
  await assert.rejects(
    () =>
      apiClient.addCustomDomain(childId, deviceId, {
        domain: 'tongdai111.vn',
        mode: 'block',
      }),
    { status: 403 }
  );

  // Add and toggle custom domain
  const domRes = await apiClient.addCustomDomain(childId, deviceId, {
    domain: 'gameonline.example.org',
    mode: 'block',
    note: 'Chặn test',
  });
  assert.equal(domRes.domain.domain, 'gameonline.example.org');

  // Emergency lock appends event to Event API
  await apiClient.sendEmergencyCommand(childId, deviceId, 'lock', 'Nghỉ ăn cơm');
  const eventsRes = await apiClient.getEvents({ childId, type: 'locked' });
  assert.ok(eventsRes.events.length >= 1);
  assert.equal(eventsRes.events[0].type, 'locked');
  assert.ok(eventsRes.events[0].policy_id.startsWith('POL-'));

  // Active policy summary check
  const policySummary = await apiClient.getPolicy(childId, deviceId);
  assert.equal(policySummary.weekday_limit_min, 100);
  assert.ok(policySummary.policy_version >= 16);
});

