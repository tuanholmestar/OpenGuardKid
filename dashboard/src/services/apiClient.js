import { buildDefaultMatrix, INITIAL_MOCK_STATE } from '../mocks/mockData.js';

const USE_MOCK = (import.meta.env?.VITE_USE_MOCK ?? 'false') === 'true';

// Test-only seam: lets real-mode (USE_MOCK=false) branches run against a stubbed
// network in tests. Defaults to null (use USE_MOCK); production behavior unchanged.
let mockOverride = null;
function isMockModeActive() {
  return mockOverride === null ? USE_MOCK : mockOverride;
}
const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '');
const STATE_MUTATING_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

let unauthorizedHandler = null;
let lastRealSessionUser = null;

export class ApiError extends Error {
  constructor(message, status = 500) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function readCookie(name) {
  if (typeof document === 'undefined') return '';
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : '';
}

function getCsrfToken() {
  if (typeof document === 'undefined') return '';
  return (
    readCookie('ogk_csrf') ||
    readCookie('csrf_token') ||
    document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') ||
    ''
  );
}

/**
 * HTTP client tập trung khớp docs/API_CONTRACT.md v0.6:
 * - Gửi kèm Cookie HttpOnly (credentials: 'include')
 * - Tự động đính kèm X-CSRF-Token (double-submit cookie ogk_csrf) cho mọi request ghi
 * - Không dùng tiền tố /api giả; gọi đúng router prefix (/auth, /children, /devices, ...)
 * - Kích hoạt unauthorizedHandler khi nhận HTTP 401
 */
async function request(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase();
  const headers = {
    Accept: 'application/json',
    ...(options.headers || {}),
  };

  if (options.body && !(options.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  if (STATE_MUTATING_METHODS.has(method)) {
    const csrfToken = getCsrfToken();
    if (csrfToken) {
      headers['X-CSRF-Token'] = csrfToken;
    }
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      method,
      headers,
      credentials: 'include',
    });
  } catch {
    throw new ApiError(
      'Không thể kết nối tới máy chủ OGK-Server. Vui lòng kiểm tra mạng hoặc trạng thái backend.',
      0
    );
  }

  if (!response.ok) {
    let detail = `Lỗi máy chủ (${response.status})`;
    try {
      const errBody = await response.json();
      detail = errBody.detail || errBody.message || detail;
    } catch {
      // keep default detail
    }
    if (
      response.status === 401 &&
      unauthorizedHandler &&
      !path.startsWith('/auth/me') &&
      !path.startsWith('/auth/login') &&
      !path.startsWith('/auth/2fa/')
    ) {
      unauthorizedHandler(detail);
    }
    throw new ApiError(detail, response.status);
  }

  if (response.status === 204) return null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    return response.json();
  }
  return response;
}

// ---------------------------------------------------------------------------
// Real Backend Response Normalizers (snake_case Contract -> UI View Model)
// ---------------------------------------------------------------------------
function normalizeUser(user) {
  if (!user) return null;
  return {
    id: user.id,
    email: user.email,
    fullName: user.full_name || user.fullName || user.email,
    role: user.role || 'parent',
    totpEnabled: Boolean(user.totp_enabled ?? user.totpEnabled ?? false),
    childViewChildId: user.child_view_child_id || user.childViewChildId || user.child_id || null,
  };
}

function normalizeChildViewAccount(acc) {
  if (!acc) return null;
  return {
    id: acc.id,
    email: acc.email,
    fullName: acc.full_name || acc.fullName || acc.email,
    role: acc.role || 'child-view',
    childId: acc.child_id || acc.childId || '',
    isActive: Boolean(acc.is_active ?? acc.isActive ?? true),
    createdAt: acc.created_at || acc.createdAt || '',
  };
}

function normalizeAppGroup(group) {
  if (!group) return null;
  return {
    id: group.id,
    childId: group.child_id || group.childId || '',
    name: group.name || '',
    description: group.description ?? null,
    dailyLimitMin:
      group.daily_limit_min !== undefined
        ? group.daily_limit_min
        : group.dailyLimitMin !== undefined
          ? group.dailyLimitMin
          : null,
    isArchived: Boolean(group.is_archived ?? group.isArchived ?? false),
    items: Array.isArray(group.items)
      ? group.items.map((item) => ({
          id: item.id,
          appIdentifier: item.app_identifier || item.appIdentifier || '',
          displayName: item.display_name ?? item.displayName ?? null,
        }))
      : [],
    createdAt: group.created_at || group.createdAt || '',
    updatedAt: group.updated_at || group.updatedAt || '',
  };
}

function normalizeAppGroupUsage(res) {
  return {
    childId: res?.child_id || res?.childId || '',
    date: res?.date || new Date().toISOString().slice(0, 10),
    groups: Array.isArray(res?.groups)
      ? res.groups.map((g) => ({
          groupId: g.group_id || g.groupId || '',
          name: g.name || '',
          dailyLimitMin:
            g.daily_limit_min !== undefined
              ? g.daily_limit_min
              : g.dailyLimitMin !== undefined
                ? g.dailyLimitMin
                : null,
          usedMin: Number(g.used_min ?? g.usedMin ?? 0),
          remainingMin:
            g.remaining_min !== undefined
              ? g.remaining_min
              : g.remainingMin !== undefined
                ? g.remainingMin
                : null,
          exceeded: Boolean(g.exceeded),
        }))
      : [],
  };
}

function normalizeRewardTask(task) {
  if (!task) return null;
  return {
    id: task.id,
    childId: task.child_id || task.childId || '',
    parentId: task.parent_id || task.parentId || '',
    title: task.title || '',
    description: task.description ?? null,
    rewardMinutes: Number(task.reward_minutes ?? task.rewardMinutes ?? 0),
    dueAt: task.due_at ?? task.dueAt ?? null,
    status: task.status || 'assigned',
    childNote: task.child_note ?? task.childNote ?? null,
    parentNote: task.parent_note ?? task.parentNote ?? null,
    submittedAt: task.submitted_at ?? task.submittedAt ?? null,
    resolvedAt: task.resolved_at ?? task.resolvedAt ?? null,
    creditedAt: task.credited_at ?? task.creditedAt ?? null,
    createdAt: task.created_at || task.createdAt || '',
    updatedAt: task.updated_at || task.updatedAt || '',
  };
}

function normalizeAppIdentifierInput(raw) {
  const cleaned = String(raw || '').trim().toLowerCase();
  if (!cleaned) {
    throw new ApiError('Tên ứng dụng (app_identifier) không được để trống.', 422);
  }
  if (cleaned.length > 128 || /[\x00-\x1f/\\]|\/\//.test(cleaned)) {
    throw new ApiError(
      'Định danh ứng dụng phải là tên tiến trình (VD: steam.exe) hoặc mã SHA-256 64 ký tự hex.',
      422
    );
  }
  return cleaned;
}

function toAppGroupItemsPayload(items) {
  if (!Array.isArray(items)) return [];
  return items
    .map((item) => {
      if (typeof item === 'string') {
        const appIdentifier = normalizeAppIdentifierInput(item);
        return { app_identifier: appIdentifier, display_name: null };
      }
      const appIdentifier = normalizeAppIdentifierInput(
        item?.app_identifier ?? item?.appIdentifier ?? ''
      );
      const rawDisplay = item?.display_name ?? item?.displayName ?? null;
      const displayName = rawDisplay && String(rawDisplay).trim() ? String(rawDisplay).trim() : null;
      return { app_identifier: appIdentifier, display_name: displayName };
    })
    .filter(Boolean);
}

function formatSyncTime(raw) {
  if (!raw || raw === 'Chưa đồng bộ' || raw === 'Vừa xong' || raw === 'Vừa ghép nối') {
    return raw || 'Chưa đồng bộ';
  }
  const ms = Date.parse(raw);
  if (!Number.isFinite(ms)) return String(raw);
  return new Date(ms).toLocaleString('vi-VN');
}

function formatPausedUntil(raw) {
  if (!raw) return null;
  const text = String(raw).trim();
  if (!text) return null;
  if (/^\d{1,2}:\d{2}$/.test(text)) return text;
  const ms = Date.parse(text);
  if (!Number.isFinite(ms)) return text;
  return new Date(ms).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
}

function normalizeDevice(d) {
  const lastSeenMs = d.last_seen_at ? Date.parse(d.last_seen_at) : 0;
  const lastSyncMs = d.last_sync ? Date.parse(d.last_sync) : 0;
  const effectiveSeenMs = lastSeenMs || (Number.isFinite(lastSyncMs) ? lastSyncMs : 0);
  const isOnline =
    typeof d.online === 'boolean'
      ? d.online
      : effectiveSeenMs > 0 && Date.now() - effectiveSeenMs < 5 * 60 * 1000;
  return {
    id: d.id,
    childId: d.child_id,
    name: d.name,
    os: d.os || d.os_version || 'Windows x64',
    online: isOnline,
    isLocked: Boolean(d.is_locked),
    pausedUntil: formatPausedUntil(d.paused_until),
    lockMessage: d.lock_message || '',
    agentVersion: d.agent_version || 'unknown',
    lastSync: formatSyncTime(d.last_sync || d.last_seen_at || 'Chưa đồng bộ'),
    lastSyncEpoch: d.last_sync_epoch || (effectiveSeenMs ? Math.floor(effectiveSeenMs / 1000) : 0),
    policyVersion: d.policy_version ?? d.applied_policy_version ?? 0,
    ipAddress: d.ip_address || '—',
  };
}

export function normalizeAuditLog(log) {
  const fmt = (v) => {
    if (v == null) return '—';
    if (typeof v === 'string') return v;
    return JSON.stringify(v);
  };
  return {
    id: String(log.id),
    actor: log.actor || 'Hệ thống',
    action: log.action || '',
    targetType: log.target_type || '',
    targetId: log.target_id || '',
    childId: log.child_id || '',
    timestamp: log.created_at || log.timestamp || '—',
    ip: log.ip_address || log.ip || '—',
    oldValue: fmt(log.old_value ?? log.oldValue),
    newValue: fmt(log.new_value ?? log.newValue),
  };
}

export function filterAuditLogsForChild(logs, childId) {
  if (!Array.isArray(logs) || !childId) return [];
  return logs.filter((log) => {
    if (log.childId === childId) return true;
    return log.targetType === 'child' && log.targetId === childId;
  });
}

function toPolicyApiPayload(child, overrides = {}) {
  const matrix = overrides.schedule_matrix ?? child.schedule.matrix;
  const groupLimits = overrides.group_limits ?? {
    study_unlimited: Boolean(child.schedule.groupLimits.studyUnlimited),
    study_min: Number(child.schedule.groupLimits.studyMin),
    games_min: Number(child.schedule.groupLimits.gamesMin),
    entertainment_min: Number(child.schedule.groupLimits.entertainmentMin),
  };
  const appRules =
    overrides.app_rules ??
    child.apps.map((a) => ({
      id: a.id,
      name: a.name,
      process_name: a.processName,
      sha256: a.sha256,
      group: a.group,
      blocked: Boolean(a.blocked),
    }));
  const blockedWebCategories =
    overrides.blocked_web_categories ??
    child.webCategories.filter((c) => c.blocked).map((c) => c.id);
  const domainFields = customDomainsToPolicyFields(child);

  return {
    name: overrides.name || `Policy ${child.name}`,
    weekday_limit_min: Number(overrides.weekday_limit_min ?? child.schedule.weekdayLimitMin),
    weekend_limit_min: Number(overrides.weekend_limit_min ?? child.schedule.weekendLimitMin),
    group_limits: groupLimits,
    schedule_matrix: matrix,
    app_rules: appRules,
    blocked_web_categories: blockedWebCategories,
    blocked_domains: overrides.blocked_domains ?? domainFields.blocked_domains,
    allowed_domains: overrides.allowed_domains ?? domainFields.allowed_domains,
    safe_search_enabled: Boolean(overrides.safe_search_enabled ?? child.safeSearchEnabled),
  };
}

function customDomainsToPolicyFields(child) {
  const blocked = [];
  const allowed = [];
  for (const d of child.customDomains || []) {
    if (d.mode === 'allow') allowed.push(d.domain);
    else blocked.push(d.domain);
  }
  return { blocked_domains: blocked, allowed_domains: allowed };
}

async function fetchCustomDomainsReal(childId) {
  let activeRes;
  try {
    activeRes = await request(`/children/${encodeURIComponent(childId)}/policies/active`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      return null;
    }
    throw err;
  }
  const pol = activeRes?.policy;
  if (!pol) return null;
  return [
    ...(pol.blocked_domains || []).map((d) => ({ id: `dom:blocked:${d}`, domain: d, mode: 'block', note: '', addedAt: '—' })),
    ...(pol.allowed_domains || []).map((d) => ({ id: `dom:allow:${d}`, domain: d, mode: 'allow', note: '', addedAt: '—' })),
  ];
}

async function applyCustomDomainsReal(childId, customDomains) {
  const domainFields = customDomainsToPolicyFields({ customDomains });
  const activeRes = await request(`/children/${encodeURIComponent(childId)}/policies/active`).catch(() => null);
  let nextPolicy;
  if (activeRes?.policy?.id) {
    nextPolicy = await request(`/children/${encodeURIComponent(childId)}/policies/${encodeURIComponent(activeRes.policy.id)}`, {
      method: 'PATCH',
      body: JSON.stringify(domainFields),
    });
  } else {
    throw new ApiError(
      'Trẻ này chưa có policy nào để cập nhật. Vui lòng tạo policy trước khi thay đổi tên miền.',
      409
    );
  }
  await request(`/children/${encodeURIComponent(childId)}/policies/${encodeURIComponent(nextPolicy.id)}/activate`, {
    method: 'POST',
  });
  return { state: await hydrateDashboardStateReal() };
}

async function saveAndActivatePolicyReal(childId, partialPayload) {
  const activeRes = await request(`/children/${encodeURIComponent(childId)}/policies/active`).catch(
    () => null
  );
  let nextPolicy;
  if (activeRes?.policy?.id) {
    nextPolicy = await request(
      `/children/${encodeURIComponent(childId)}/policies/${encodeURIComponent(activeRes.policy.id)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(partialPayload),
      }
    );
  } else {
    nextPolicy = await request(`/children/${encodeURIComponent(childId)}/policies`, {
      method: 'POST',
      body: JSON.stringify(partialPayload),
    });
  }
  const activated = await request(
    `/children/${encodeURIComponent(childId)}/policies/${encodeURIComponent(nextPolicy.id)}/activate`,
    { method: 'POST' }
  );
  return {
    policy: nextPolicy,
    policyVersion: activated?.policy_version ?? nextPolicy.version,
  };
}

async function hydrateChildViewStateReal(effectiveUser) {
  const auditRes = await request('/audit-logs?page=1&page_size=50').catch(() => ({ logs: [] }));
  const normalizedAuditLogs = (auditRes?.logs || []).map(normalizeAuditLog);

  const scopedChildId =
    effectiveUser?.childViewChildId ||
    effectiveUser?.child_view_child_id ||
    effectiveUser?.childId ||
    normalizedAuditLogs.find((l) => l.childId)?.childId ||
    null;

  if (!scopedChildId) {
    return {
      parentName: effectiveUser?.fullName || 'Góc nhìn của Bé',
      children: [
        {
          id: effectiveUser?.id || 'child-view-self',
          name: effectiveUser?.fullName || 'Bé',
          age: 9,
          usedTodayMin: 0,
          dailyLimitMin: 90,
          bonusTodayMin: 0,
          groupUsage: { study: 0, games: 0, entertainment: 0 },
          devices: [],
          requests: [],
          rewardTasks: [],
          appGroups: [],
          schedule: {
            weekdayLimitMin: 90,
            weekendLimitMin: 150,
            groupLimits: {
              studyUnlimited: true,
              studyMin: 120,
              gamesMin: 45,
              entertainmentMin: 45,
            },
            matrix: buildDefaultMatrix(),
          },
          policyMeta: {
            policyId: 'Chưa kích hoạt',
            version: null,
            isActive: false,
            policyName: '',
            updatedAt: '—',
            hmacDigest: '',
            algorithm: 'Ed25519 / HMAC-SHA256',
          },
          safeSearchEnabled: true,
          customDomains: [],
          apps: [],
          webCategories: structuredClone(INITIAL_MOCK_STATE.children[0].webCategories),
          report: { blockedCountWeek: 0, dailyUsage: [], topApps: [], topDomains: [] },
        },
      ],
      nt6Allowlist: structuredClone(INITIAL_MOCK_STATE.nt6Allowlist),
      auditLogs: normalizedAuditLogs,
      events: [],
    };
  }

  const [childRes, activePolRes, quotaRes, tasksRes, groupsRes, groupsUsageRes] = await Promise.all([
    request(`/children/${encodeURIComponent(scopedChildId)}`).catch(() => null),
    request(`/children/${encodeURIComponent(scopedChildId)}/policies/active`).catch(() => null),
    request(`/reports/quota-usage?child_id=${encodeURIComponent(scopedChildId)}`).catch(() => null),
    request(`/children/${encodeURIComponent(scopedChildId)}/reward-tasks`).catch(() => ({ tasks: [] })),
    request(`/children/${encodeURIComponent(scopedChildId)}/app-groups`).catch(() => ({ groups: [] })),
    request(`/children/${encodeURIComponent(scopedChildId)}/app-groups/usage`).catch(() => null),
  ]);

  const pol = activePolRes?.policy;
  const blockedCatIds = new Set(pol?.blocked_web_categories || []);
  const baseCategories = structuredClone(INITIAL_MOCK_STATE.children[0].webCategories).map(
    (cat) => ({ ...cat, blocked: blockedCatIds.has(cat.id) })
  );
  const gl = pol?.group_limits || {};
  const usedTodayMin = Math.round(Number(quotaRes?.used_today_min ?? 0));
  const bonusTodayMin = Math.round(
    Number(quotaRes?.bonus_today_min ?? childRes?.bonus_today_min ?? 0)
  );
  const dailyLimit =
    quotaRes?.limit_min != null
      ? Math.round(Number(quotaRes.limit_min))
      : quotaRes?.effective_limit_min != null
        ? Math.round(Number(quotaRes.effective_limit_min))
        : (pol?.weekday_limit_min ?? 90) + bonusTodayMin;

  const hydratedChild = {
    id: childRes?.id || scopedChildId,
    name: childRes?.name || effectiveUser?.fullName || 'Bé',
    age: childRes?.age ?? 9,
    usedTodayMin,
    dailyLimitMin: dailyLimit,
    bonusTodayMin,
    groupUsage: { study: 0, games: 0, entertainment: 0 },
    devices: [],
    requests: [],
    rewardTasks: Array.isArray(tasksRes?.tasks) ? tasksRes.tasks.map(normalizeRewardTask) : [],
    appGroups: Array.isArray(groupsRes?.groups) ? groupsRes.groups.map(normalizeAppGroup) : [],
    appGroupsUsage: groupsUsageRes ? normalizeAppGroupUsage(groupsUsageRes) : null,
    schedule: {
      weekdayLimitMin: pol?.weekday_limit_min ?? 90,
      weekendLimitMin: pol?.weekend_limit_min ?? 150,
      groupLimits: {
        studyUnlimited: gl.study_unlimited ?? true,
        studyMin: gl.study_min ?? 120,
        gamesMin: gl.games_min ?? 45,
        entertainmentMin: gl.entertainment_min ?? 45,
      },
      matrix:
        Array.isArray(pol?.schedule_matrix) && pol.schedule_matrix.length === 7
          ? pol.schedule_matrix
          : buildDefaultMatrix(),
    },
    policyMeta: {
      policyId: pol?.id || 'Chưa kích hoạt',
      version: activePolRes?.policy_version ?? pol?.version ?? null,
      isActive: Boolean(pol && (pol.is_active ?? true)),
      policyName: pol?.name || '',
      updatedAt: pol?.created_at || '—',
      hmacDigest: activePolRes?.hmac_signature || '',
      algorithm: 'Ed25519 / HMAC-SHA256',
    },
    safeSearchEnabled: pol?.safe_search_enabled ?? true,
    customDomains: [
      ...(pol?.blocked_domains || []).map((d) => ({ id: `dom:blocked:${d}`, domain: d, mode: 'block', note: '', addedAt: '—' })),
      ...(pol?.allowed_domains || []).map((d) => ({ id: `dom:allow:${d}`, domain: d, mode: 'allow', note: '', addedAt: '—' })),
    ],
    apps: Array.isArray(pol?.app_rules)
      ? pol.app_rules.map((r) => ({
          id: r.id,
          name: r.name,
          processName: r.process_name || r.processName,
          sha256: r.sha256,
          group: r.group,
          blocked: Boolean(r.blocked),
        }))
      : [],
    webCategories: baseCategories,
    report: { blockedCountWeek: 0, dailyUsage: [], topApps: [], topDomains: [] },
  };

  return {
    parentName: effectiveUser?.fullName || hydratedChild.name,
    children: [hydratedChild],
    nt6Allowlist: structuredClone(INITIAL_MOCK_STATE.nt6Allowlist),
    auditLogs: normalizedAuditLogs,
    events: [],
  };
}

async function hydrateDashboardStateReal(sessionUser = null) {
  if (sessionUser) {
    lastRealSessionUser = sessionUser;
  }
  const effectiveUser = sessionUser || lastRealSessionUser;

  if (effectiveUser?.role === 'child-view') {
    return hydrateChildViewStateReal(effectiveUser);
  }

  const [childrenRes, devicesRes, auditRes] = await Promise.all([
    request('/children'),
    request('/devices'),
    request('/audit-logs?page=1&page_size=50').catch(() => ({ logs: [] })),
  ]);

  const rawChildren = Array.isArray(childrenRes?.children) ? childrenRes.children : [];
  const rawDevices = Array.isArray(devicesRes?.devices) ? devicesRes.devices : [];
  const normalizedDevices = rawDevices.map(normalizeDevice);

  const hydratedChildren = await Promise.all(
    rawChildren.map(async (c) => {
      const [activePolRes, reqsRes, dailyRes, topAppsRes, topDomainsRes, blockedRes, quotaRes] =
        await Promise.all([
          request(`/children/${encodeURIComponent(c.id)}/policies/active`).catch(() => null),
          request(`/access-requests?child_id=${encodeURIComponent(c.id)}&page=1&page_size=50`).catch(
            () => ({ requests: [] })
          ),
          request(`/reports/usage/daily?child_id=${encodeURIComponent(c.id)}`).catch(() => null),
          request(`/reports/top-apps?child_id=${encodeURIComponent(c.id)}`).catch(() => null),
          request(`/reports/top-domains?child_id=${encodeURIComponent(c.id)}`).catch(() => null),
          request(`/reports/blocked-count?child_id=${encodeURIComponent(c.id)}`).catch(() => null),
          request(`/reports/quota-usage?child_id=${encodeURIComponent(c.id)}`).catch(() => null),
        ]);

      const pol = activePolRes?.policy;
      const blockedCatIds = new Set(pol?.blocked_web_categories || []);
      const baseCategories = structuredClone(INITIAL_MOCK_STATE.children[0].webCategories).map(
        (cat) => ({ ...cat, blocked: blockedCatIds.has(cat.id) })
      );

      const gl = pol?.group_limits || {};
      const apps = Array.isArray(pol?.app_rules)
        ? pol.app_rules.map((r) => ({
            id: r.id,
            name: r.name,
            processName: r.process_name || r.processName,
            sha256: r.sha256,
            group: r.group,
            blocked: Boolean(r.blocked),
          }))
        : [];

      const childDevices = normalizedDevices.filter((d) => d.childId === c.id);
      const dailyList = Array.isArray(dailyRes?.daily_usage) ? dailyRes.daily_usage : [];
      const usedTodayMin = Math.round(
        Number(quotaRes?.used_today_min ?? dailyRes?.today_minutes ?? 0)
      );
      const bonusTodayMin = Math.round(
        Number(quotaRes?.bonus_today_min ?? c.bonus_today_min ?? 0)
      );
      const dailyLimit =
        quotaRes?.effective_limit_min != null
          ? Math.round(Number(quotaRes.effective_limit_min))
          : (pol?.weekday_limit_min ?? 90) + bonusTodayMin;

      return {
        id: c.id,
        name: c.name,
        age: c.age ?? 9,
        usedTodayMin,
        dailyLimitMin: dailyLimit,
        bonusTodayMin,
        groupUsage: { study: 0, games: 0, entertainment: 0 },
        devices: childDevices,
        requests: (reqsRes?.requests || []).map((r) => ({
          id: r.id,
          type: r.request_type,
          requestedValue: r.requested_value,
          reason: r.reason,
          createdAt: r.created_at || '—',
          status: r.status,
          parentReply: r.parent_reply || '',
          resolvedAt: r.resolved_at || '',
        })),
        schedule: {
          weekdayLimitMin: pol?.weekday_limit_min ?? 90,
          weekendLimitMin: pol?.weekend_limit_min ?? 150,
          groupLimits: {
            studyUnlimited: gl.study_unlimited ?? true,
            studyMin: gl.study_min ?? 120,
            gamesMin: gl.games_min ?? 45,
            entertainmentMin: gl.entertainment_min ?? 45,
          },
          matrix:
            Array.isArray(pol?.schedule_matrix) && pol.schedule_matrix.length === 7
              ? pol.schedule_matrix
              : buildDefaultMatrix(),
        },
        policyMeta: {
          policyId: pol?.id || 'Chưa kích hoạt',
          version: activePolRes?.policy_version ?? pol?.version ?? null,
          isActive: Boolean(pol && (pol.is_active ?? true)),
          policyName: pol?.name || '',
          updatedAt: pol?.created_at || '—',
          hmacDigest: activePolRes?.hmac_signature || '',
          algorithm: 'Ed25519 / HMAC-SHA256',
        },
        safeSearchEnabled: pol?.safe_search_enabled ?? true,
        customDomains: [
          ...(pol?.blocked_domains || []).map((d) => ({ id: `dom:blocked:${d}`, domain: d, mode: 'block', note: '', addedAt: '—' })),
          ...(pol?.allowed_domains || []).map((d) => ({ id: `dom:allow:${d}`, domain: d, mode: 'allow', note: '', addedAt: '—' })),
        ],
        apps,
        webCategories: baseCategories,
        report: {
          blockedCountWeek: Number(blockedRes?.blocked_count ?? blockedRes?.count ?? 0),
          dailyUsage: dailyList.map((d) => ({
            day: d.day || d.date || '',
            minutes: Math.round(Number(d.minutes ?? d.duration_min ?? 0)),
            limit: Number(d.limit ?? pol?.weekday_limit_min ?? 90),
          })),
          topApps: (topAppsRes?.top_apps || topAppsRes?.apps || []).map((a) => ({
            name: a.app || a.name || a.subject || 'Không rõ',
            group: a.group || 'Khác',
            minutes: Math.round(
              Number(a.minutes ?? a.duration_min ?? Math.round((a.duration_sec || 0) / 60))
            ),
          })),
          topDomains: (topDomainsRes?.top_domains || topDomainsRes?.domains || []).map((d) => ({
            domain: d.domain || d.subject || 'Không rõ',
            category: d.category || 'Chưa phân loại',
            minutes: Math.round(Number(d.minutes ?? d.count ?? 0)),
            unit: d.minutes == null && d.count != null ? 'queries' : 'minutes',
          })),
        },
      };
    })
  );

  return {
    parentName: effectiveUser?.fullName || 'Phụ huynh',
    children: hydratedChildren,
    nt6Allowlist: structuredClone(INITIAL_MOCK_STATE.nt6Allowlist),
    auditLogs: (auditRes?.logs || []).map(normalizeAuditLog),
    events: [],
  };
}

// ---------------------------------------------------------------------------
// In-memory Mock Store (chỉ kích hoạt khi VITE_USE_MOCK=true)
// ---------------------------------------------------------------------------
let mockStore = structuredClone(INITIAL_MOCK_STATE);
const pendingPairingCodes = new Map();

function nowFormatted() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())} · ${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`;
}

function shortTime() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function delay(ms = 140) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function findChild(childId) {
  const child = mockStore.children.find((c) => c.id === childId) || mockStore.children[0];
  if (!child) {
    throw new ApiError('Chưa có hồ sơ trẻ nào. Vui lòng tạo hồ sơ trẻ trước.', 404);
  }
  return child;
}

function findChildAndDevice(childId, deviceId) {
  const child = findChild(childId);
  const device = deviceId
    ? child.devices.find((d) => d.id === deviceId) || child.devices[0] || null
    : child.devices[0] || null;
  return { child, device };
}

function bumpPolicy(child, device) {
  const targetDevices = device ? [device] : child.devices;
  let nextVer = 1;
  if (targetDevices.length > 0) {
    nextVer = Math.max(...targetDevices.map((d) => d.policyVersion || 1)) + 1;
    targetDevices.forEach((d) => {
      d.policyVersion = nextVer;
    });
  } else {
    const currentNum = Number((child.policyMeta?.policyId || '').split('-V')[1] || 1);
    nextVer = currentNum + 1;
  }
  const shortChild = child.id.replace(/[^a-zA-Z0-9]/g, '').toUpperCase();
  child.policyMeta = {
    policyId: `POL-${shortChild}-V${String(nextVer).padStart(2, '0')}`,
    updatedAt: nowFormatted(),
    hmacDigest: Math.random().toString(16).slice(2, 10) + Date.now().toString(16),
    algorithm: 'Ed25519 / HMAC-SHA256 (dev mock)',
  };
  return nextVer;
}

function pushEvent(child, device, type, subject, durationSec = 0) {
  if (!Array.isArray(mockStore.events)) mockStore.events = [];
  mockStore.events.unshift({
    id: `evt-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
    ts: new Date().toISOString(),
    device_id: device?.id || 'unpaired',
    child_id: child.id,
    type,
    subject,
    duration_sec: durationSec,
    policy_id: child.policyMeta?.policyId || `POL-${child.id.toUpperCase()}-V01`,
  });
}

function normalizeDomainInput(raw) {
  let clean = String(raw || '').trim().toLowerCase();
  if (!clean) {
    throw new ApiError('Vui lòng nhập tên miền.', 422);
  }
  if (/^https?:\/\//i.test(clean) || clean.includes('/') || clean.includes('?') || clean.includes('#')) {
    throw new ApiError(
      'Theo nguyên tắc tối thiểu dữ liệu (NT2), chỉ nhập tên miền gốc (VD: example.com), không nhập URL hay đường dẫn chi tiết.',
      422
    );
  }
  clean = clean.replace(/^\*\./, '').replace(/\.+$/, '');
  if (!/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$/.test(clean)) {
    throw new ApiError('Tên miền không hợp lệ (VD: vio.edu.vn, roblox.com).', 422);
  }
  return clean;
}

function isNt6ProtectedDomain(domain) {
  return (
    domain.endsWith('.edu.vn') ||
    domain === 'edu.vn' ||
    domain === 'tongdai111.vn' ||
    domain.endsWith('.tongdai111.vn')
  );
}

function createDefaultChildProfile({ name, age }) {
  const childId = `child-${Date.now().toString(36)}`;
  const isYounger = age <= 11;
  const weekdayLimitMin = isYounger ? 90 : 120;
  const weekendLimitMin = isYounger ? 150 : 180;
  return {
    id: childId,
    name: name.trim(),
    age: Number(age),
    usedTodayMin: 0,
    dailyLimitMin: weekdayLimitMin,
    bonusTodayMin: 0,
    groupUsage: { study: 0, games: 0, entertainment: 0 },
    devices: [],
    requests: [],
    schedule: {
      weekdayLimitMin,
      weekendLimitMin,
      groupLimits: {
        studyUnlimited: true,
        studyMin: 120,
        gamesMin: isYounger ? 45 : 60,
        entertainmentMin: isYounger ? 45 : 60,
      },
      matrix: buildDefaultMatrix(),
    },
    policyMeta: {
      policyId: `POL-${childId.replace(/[^a-zA-Z0-9]/g, '').toUpperCase()}-V01`,
      updatedAt: nowFormatted(),
      hmacDigest: Date.now().toString(16).padEnd(32, 'a'),
      algorithm: 'Ed25519 / HMAC-SHA256 (dev mock)',
    },
    safeSearchEnabled: true,
    customDomains: [],
    apps: [
      {
        id: `app-${Date.now().toString(36)}-1`,
        name: 'Google Chrome',
        processName: 'chrome.exe',
        sha256: '5e884898da28047151d0e56f8dc6292773603d0d6aabbdd62a11ef721d1542d8',
        group: 'Học tập',
        blocked: false,
      },
    ],
    webCategories: structuredClone(INITIAL_MOCK_STATE.children[0].webCategories),
    report: {
      blockedCountWeek: 0,
      dailyUsage: [
        { day: 'T2', minutes: 0, limit: weekdayLimitMin },
        { day: 'T3', minutes: 0, limit: weekdayLimitMin },
        { day: 'T4', minutes: 0, limit: weekdayLimitMin },
        { day: 'T5', minutes: 0, limit: weekdayLimitMin },
        { day: 'T6', minutes: 0, limit: weekdayLimitMin },
        { day: 'T7', minutes: 0, limit: weekendLimitMin },
        { day: 'CN', minutes: 0, limit: weekendLimitMin },
      ],
      topApps: [],
      topDomains: [],
    },
  };
}

function pushAudit(actor, oldValue, newValue, ip = '192.168.1.10') {
  mockStore.auditLogs.unshift({
    id: `aud-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
    actor,
    timestamp: nowFormatted(),
    ip,
    oldValue,
    newValue,
  });
}

function cloneState() {
  return structuredClone(mockStore);
}

const CSV_FORMULA_PREFIX_RE = /^[=+\-@\t\r]/;

export function sanitizeCsvCell(value) {
  const raw = value == null ? '' : String(value);
  if (CSV_FORMULA_PREFIX_RE.test(raw) || CSV_FORMULA_PREFIX_RE.test(raw.trimStart())) {
    return `'${raw}`;
  }
  return raw;
}

export function formatCsvCell(value) {
  const safe = sanitizeCsvCell(value);
  return `"${safe.replace(/"/g, '""')}"`;
}

export function buildReportCsv(child) {
  if (!child) {
    throw new ApiError('Chưa có dữ liệu báo cáo để xuất CSV.', 404);
  }
  const report = child.report || {};
  const dailyUsage = Array.isArray(report.dailyUsage) ? report.dailyUsage : [];
  const topApps = Array.isArray(report.topApps) ? report.topApps : [];
  const topDomains = Array.isArray(report.topDomains) ? report.topDomains : [];

  const rows = [
    ['OpenGuardKid - Bao cao su dung minh bach (NT2)'],
    ['Ho so tre', child.name],
    [],
    ['Ngay', 'Thoi gian su dung (phut)', 'Han muc (phut)'],
    ...dailyUsage.map((d) => [d.day, d.minutes, d.limit]),
    [],
    ['Top Ung dung', 'Nhom', 'Phut'],
    ...topApps.map((a) => [a.name, a.group, a.minutes]),
    [],
    ['Top Ten mien cap 2 (NT2)', 'Nhom', topDomains.some((d) => d.unit === 'queries') ? 'Luot truy cap' : 'Phut'],
    ...topDomains.map((dom) => [dom.domain, dom.category, dom.minutes]),
  ];

  return (
    '\uFEFF' +
    rows.map((r) => r.map((v) => formatCsvCell(v)).join(',')).join('\n')
  );
}

function buildMinimalPdf(lines) {
  const sanitized = lines.map((line) =>
    line
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/đ/g, 'd')
      .replace(/Đ/g, 'D')
      .replace(/[^\x20-\x7E]/g, '?')
      .replace(/\\/g, '\\\\')
      .replace(/\(/g, '\\(')
      .replace(/\)/g, '\\)')
  );

  const commands = ['BT', '/F1 11 Tf', '50 760 Td', '15 TL'];
  sanitized.forEach((line, idx) => {
    commands.push(idx === 0 ? `(${line}) Tj` : `T* (${line}) Tj`);
  });
  commands.push('ET');
  const stream = commands.join('\n');

  const objects = [
    '1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n',
    '2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n',
    '3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n',
    `4 0 obj << /Length ${stream.length} >>\nstream\n${stream}\nendstream endobj\n`,
    '5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n',
  ];

  let pdf = '%PDF-1.4\n';
  const offsets = [0];
  for (const obj of objects) {
    offsets.push(pdf.length);
    pdf += obj;
  }
  const xrefOffset = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (let i = 1; i < offsets.length; i += 1) {
    pdf += `${String(offsets[i]).padStart(10, '0')} 00000 n \n`;
  }
  pdf += `trailer << /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF\n`;
  return new Blob([pdf], { type: 'application/pdf' });
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ---------------------------------------------------------------------------
// Auth & Session Helpers (Mock Mode)
// ---------------------------------------------------------------------------
export const DEMO_CREDENTIALS = {
  email: 'parent@openguardkid.com',
  password: 'OGK@PhuHuynh2026',
};

const MOCK_SESSION_KEY = 'ogk_mock_session';
const mockUsers = new Map([
  [
    DEMO_CREDENTIALS.email,
    {
      id: 'parent-1',
      email: DEMO_CREDENTIALS.email,
      password: DEMO_CREDENTIALS.password,
      fullName: INITIAL_MOCK_STATE.parentName,
      role: 'parent',
    },
  ],
]);
let failedLoginCount = 0;
let lockedUntilEpoch = 0;

// Wave 2B Mock Stores (F5 Child-View, F1 App Groups, F1 Reward Tasks, F5 TOTP 2FA)
function buildInitialMockChildViewAccounts() {
  return new Map([
    [
      'child-1',
      [
        {
          id: 'cv-demo-1',
          email: 'beminh@openguardkid.com',
          fullName: 'Góc xem Bé Minh',
          role: 'child-view',
          childId: 'child-1',
          isActive: true,
          createdAt: '2026-11-26T08:30:00Z',
        },
      ],
    ],
  ]);
}

function buildInitialMockAppGroups() {
  return new Map([
    [
      'child-1',
      [
        {
          id: 'grp-games-1',
          childId: 'child-1',
          name: 'Nhóm Trò chơi',
          description: 'Giới hạn thời gian chơi game mỗi ngày',
          dailyLimitMin: 45,
          isArchived: false,
          items: [
            { id: 'agi-1', appIdentifier: 'robloxplayerbeta.exe', displayName: 'Roblox Player' },
            { id: 'agi-2', appIdentifier: 'steam.exe', displayName: 'Steam Client' },
          ],
          createdAt: '2026-11-25T09:00:00Z',
          updatedAt: '2026-11-26T09:00:00Z',
        },
        {
          id: 'grp-study-1',
          childId: 'child-1',
          name: 'Nhóm Học tập',
          description: 'Không giới hạn cho ứng dụng học tập',
          dailyLimitMin: null,
          isArchived: false,
          items: [
            { id: 'agi-3', appIdentifier: 'scratch.exe', displayName: 'Scratch Desktop' },
          ],
          createdAt: '2026-11-25T09:05:00Z',
          updatedAt: '2026-11-26T09:05:00Z',
        },
      ],
    ],
  ]);
}

function buildInitialMockRewardTasks() {
  return new Map([
    [
      'child-1',
      [
        {
          id: 'task-demo-1',
          childId: 'child-1',
          parentId: 'parent-1',
          title: 'Dọn gọn góc học tập',
          description: 'Xếp sách vở gọn gàng trước bữa tối',
          rewardMinutes: 15,
          dueAt: null,
          status: 'submitted',
          childNote: 'Con dọn xong sạch sẽ rồi ạ!',
          parentNote: null,
          submittedAt: '2026-11-26T17:15:00Z',
          resolvedAt: null,
          creditedAt: null,
          createdAt: '2026-11-26T15:00:00Z',
          updatedAt: '2026-11-26T17:15:00Z',
        },
        {
          id: 'task-demo-2',
          childId: 'child-1',
          parentId: 'parent-1',
          title: 'Hoàn thành bài tập Toán trên VioEdu',
          description: 'Làm xong chủ đề Phép nhân',
          rewardMinutes: 20,
          dueAt: null,
          status: 'assigned',
          childNote: null,
          parentNote: null,
          submittedAt: null,
          resolvedAt: null,
          creditedAt: null,
          createdAt: '2026-11-26T16:00:00Z',
          updatedAt: '2026-11-26T16:00:00Z',
        },
      ],
    ],
  ]);
}

let mockChildViewAccounts = buildInitialMockChildViewAccounts();
let mockAppGroups = buildInitialMockAppGroups();
let mockRewardTasks = buildInitialMockRewardTasks();
let mockTotpState = {
  enabled: false,
  secret: null,
  recoveryCodes: [],
};

function generateMockRecoveryCodes(count = 8) {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  const codes = [];
  for (let i = 0; i < count; i += 1) {
    let part1 = '';
    let part2 = '';
    for (let j = 0; j < 4; j += 1) {
      part1 += chars[Math.floor(Math.random() * chars.length)];
      part2 += chars[Math.floor(Math.random() * chars.length)];
    }
    codes.push(`${part1}-${part2}`);
  }
  return codes;
}

function readMockSession() {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.sessionStorage.getItem(MOCK_SESSION_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeMockSession(user) {
  if (typeof window === 'undefined') return;
  try {
    if (user) {
      window.sessionStorage.setItem(MOCK_SESSION_KEY, JSON.stringify(user));
    } else {
      window.sessionStorage.removeItem(MOCK_SESSION_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

// ---------------------------------------------------------------------------
// Public API Methods (Mock Mode + Real Backend per docs/API_CONTRACT.md v0.6)
// ---------------------------------------------------------------------------
export const apiClient = {
  get isMockMode() {
    return isMockModeActive();
  },

  setUnauthorizedHandler(handler) {
    unauthorizedHandler = handler;
  },

  resetMockStore() {
    mockStore = structuredClone(INITIAL_MOCK_STATE);
    pendingPairingCodes.clear();
    failedLoginCount = 0;
    lockedUntilEpoch = 0;
    lastRealSessionUser = null;
    mockChildViewAccounts = buildInitialMockChildViewAccounts();
    mockAppGroups = buildInitialMockAppGroups();
    mockRewardTasks = buildInitialMockRewardTasks();
    mockTotpState = { enabled: false, secret: null, recoveryCodes: [] };
    writeMockSession(null);
  },

  // Test-only seams (no production behavior change; defaults preserve real modes).
  __setUseMockForTests(value) {
    mockOverride = value == null ? null : Boolean(value);
  },
  __getMockCustomDomainsForTests(childId) {
    const child = mockStore.children.find((c) => c.id === childId) || mockStore.children[0];
    return child ? structuredClone(child.customDomains || []) : [];
  },

  async getSession() {
    if (!isMockModeActive()) {
      try {
        const res = await request('/auth/me');
        const user = normalizeUser(res?.user);
        lastRealSessionUser = user;
        return user;
      } catch (err) {
        if (err.status === 401 || err.status === 403) {
          lastRealSessionUser = null;
          return null;
        }
        throw err;
      }
    }
    await delay(60);
    const user = readMockSession();
    if (user?.fullName) {
      mockStore.parentName = user.fullName;
    }
    return user;
  },

  async login({ email, password, totpCode = '' }) {
    if (!isMockModeActive()) {
      const payload = { email: email.trim(), password };
      if (totpCode && totpCode.trim()) {
        payload.totp_code = totpCode.trim();
      }
      const res = await request('/auth/login', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      const user = normalizeUser(res?.user);
      lastRealSessionUser = user;
      const state = await hydrateDashboardStateReal(user);
      return { user, state };
    }
    await delay(180);

    if (lockedUntilEpoch > Date.now()) {
      const minsLeft = Math.ceil((lockedUntilEpoch - Date.now()) / 60000);
      throw new ApiError(
        `Tài khoản đang tạm khóa do nhập sai 5 lần. Vui lòng thử lại sau ${minsLeft} phút.`,
        429
      );
    }

    const normEmail = email.trim().toLowerCase();
    const record = mockUsers.get(normEmail);
    if (!record || record.password !== password) {
      failedLoginCount += 1;
      if (failedLoginCount >= 5) {
        lockedUntilEpoch = Date.now() + 15 * 60 * 1000;
        failedLoginCount = 0;
        throw new ApiError(
          'Nhập sai quá 5 lần. Tài khoản bị khóa tạm 15 phút theo chính sách F5.',
          429
        );
      }
      throw new ApiError(
        `Email hoặc mật khẩu không đúng (còn ${5 - failedLoginCount} lần thử).`,
        401
      );
    }

    if (record.isActive === false) {
      throw new ApiError('Tài khoản đã bị thu hồi hoặc vô hiệu hóa.', 401);
    }

    if (record.role === 'parent' && mockTotpState.enabled) {
      const cleanedCode = String(totpCode || '').trim().toUpperCase();
      if (!cleanedCode) {
        throw new ApiError('Yêu cầu mã xác thực 2 yếu tố (TOTP).', 401);
      }
      const isRecovery = mockTotpState.recoveryCodes.includes(cleanedCode);
      if (isRecovery) {
        mockTotpState.recoveryCodes = mockTotpState.recoveryCodes.filter((c) => c !== cleanedCode);
      } else if (!/^\d{6}$/.test(cleanedCode)) {
        throw new ApiError('Mã xác thực 2 yếu tố (TOTP) không hợp lệ.', 401);
      }
    } else if (totpCode && !/^(?:\d{6}|[A-Za-z0-9]{4}-[A-Za-z0-9]{4})$/.test(totpCode.trim())) {
      throw new ApiError('Mã xác thực 2 yếu tố (TOTP) phải gồm 6 chữ số hoặc mã dự phòng XXXX-XXXX.', 422);
    }

    failedLoginCount = 0;
    const sessionUser = {
      id: record.id,
      email: record.email,
      fullName: record.fullName,
      role: record.role,
      totpEnabled: record.role === 'parent' ? mockTotpState.enabled : false,
      childViewChildId: record.childViewChildId || null,
    };
    mockStore.parentName = record.fullName;
    writeMockSession(sessionUser);
    pushAudit(`Phụ huynh (${record.fullName})`, 'Chưa đăng nhập', 'Đăng nhập phiên mới (12 giờ)');
    if (sessionUser.role === 'child-view' && sessionUser.childViewChildId) {
      const cloned = cloneState();
      cloned.children = cloned.children.filter((c) => c.id === sessionUser.childViewChildId);
      return { user: sessionUser, state: cloned };
    }
    return { user: sessionUser, state: cloneState() };
  },

  async register({ fullName, email, password, confirmPassword, consentAccepted }) {
    if (!fullName || fullName.trim().length < 2) {
      throw new ApiError('Họ và tên phụ huynh phải có ít nhất 2 ký tự.', 422);
    }
    if (!password || password.length < 10) {
      throw new ApiError('Mật khẩu phải có tối thiểu 10 ký tự theo chính sách bảo mật F5.', 422);
    }
    if (password !== confirmPassword) {
      throw new ApiError('Mật khẩu xác nhận không khớp.', 422);
    }
    if (!consentAccepted) {
      throw new ApiError('Cần xác nhận đồng thuận phụ huynh theo Nghị định 13/2023.', 422);
    }

    if (!isMockModeActive()) {
      const res = await request('/auth/register', {
        method: 'POST',
        body: JSON.stringify({
          full_name: fullName.trim(),
          email: email.trim(),
          password,
          confirm_password: confirmPassword,
          consent_accepted: Boolean(consentAccepted),
        }),
      });
      const user = normalizeUser(res?.user);
      lastRealSessionUser = user;
      const state = await hydrateDashboardStateReal(user);
      return { user, state };
    }
    await delay(180);
    const normEmail = email.trim().toLowerCase();
    if (mockUsers.has(normEmail)) {
      throw new ApiError('Email này đã được đăng ký trước đó.', 409);
    }
    const cleanName = fullName.trim();
    const newUser = {
      id: `parent-${Date.now().toString(36)}`,
      email: normEmail,
      password,
      fullName: cleanName,
      role: 'parent',
    };
    mockUsers.set(normEmail, newUser);

    const sessionUser = {
      id: newUser.id,
      email: newUser.email,
      fullName: newUser.fullName,
      role: newUser.role,
    };
    mockStore.parentName = cleanName;
    writeMockSession(sessionUser);
    pushAudit(
      `Phụ huynh (${cleanName})`,
      'Tài khoản mới',
      'Đăng ký thành công & xác nhận đồng thuận Nghị định 13/2023'
    );
    return { user: sessionUser, state: cloneState() };
  },

  async logout() {
    if (!isMockModeActive()) {
      try {
        return await request('/auth/logout', { method: 'POST' });
      } finally {
        lastRealSessionUser = null;
      }
    }
    await delay(80);
    const current = readMockSession();
    if (current) {
      pushAudit(`Phụ huynh (${current.fullName})`, 'Phiên đang hoạt động', 'Đăng xuất & hủy phiên');
    }
    writeMockSession(null);
    return { ok: true };
  },

  async getDashboardState(sessionUser = null) {
    if (!isMockModeActive()) {
      return hydrateDashboardStateReal(sessionUser);
    }
    await delay(80);
    const cloned = cloneState();
    const effective = sessionUser || readMockSession();
    if (effective?.role === 'child-view' && effective?.childViewChildId) {
      cloned.children = cloned.children.filter((c) => c.id === effective.childViewChildId);
    }
    return cloned;
  },

  async getDeviceStatus(childId, deviceId) {
    if (!isMockModeActive()) {
      const d = await request(
        `/devices/${encodeURIComponent(deviceId)}/status?child_id=${encodeURIComponent(childId)}`
      );
      return normalizeDevice({ ...d, child_id: d.child_id || childId });
    }
    await delay(60);
    const { device } = findChildAndDevice(childId, deviceId);
    if (!device) return null;
    if (device.online) {
      device.lastSync = 'Vừa xong';
      device.lastSyncEpoch = Math.floor(Date.now() / 1000);
    }
    return structuredClone(device);
  },

  async createChild({ name, age }) {
    const cleanName = String(name || '').trim();
    const numericAge = Number(age);
    if (cleanName.length < 2 || cleanName.length > 100) {
      throw new ApiError('Tên hồ sơ trẻ phải có từ 2 đến 100 ký tự.', 422);
    }
    if (!Number.isInteger(numericAge) || numericAge < 1 || numericAge > 18) {
      throw new ApiError('Độ tuổi của trẻ phải là số nguyên từ 1 đến 18 tuổi.', 422);
    }
    if (!isMockModeActive()) {
      const created = await request('/children', {
        method: 'POST',
        body: JSON.stringify({ name: cleanName, age: numericAge }),
      });
      const childObj = created?.child || created;
      const state = await hydrateDashboardStateReal();
      return { child: childObj, state };
    }
    await delay(140);
    const child = createDefaultChildProfile({ name: cleanName, age: numericAge });
    mockStore.children.push(child);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      'Chưa có hồ sơ',
      `Tạo hồ sơ trẻ ${child.name} (${child.age} tuổi)`
    );
    return { child: structuredClone(child), state: cloneState() };
  },

  async updateChild(childId, { name, age }) {
    const cleanName = String(name || '').trim();
    const numericAge = Number(age);
    if (cleanName.length < 2 || cleanName.length > 100) {
      throw new ApiError('Tên hồ sơ trẻ phải có từ 2 đến 100 ký tự.', 422);
    }
    if (!Number.isInteger(numericAge) || numericAge < 1 || numericAge > 18) {
      throw new ApiError('Độ tuổi của trẻ phải là số nguyên từ 1 đến 18 tuổi.', 422);
    }
    if (!isMockModeActive()) {
      const updated = await request(`/children/${encodeURIComponent(childId)}`, {
        method: 'PATCH',
        body: JSON.stringify({ name: cleanName, age: numericAge }),
      });
      const state = await hydrateDashboardStateReal();
      return { child: updated, state };
    }
    await delay(140);
    const child = findChild(childId);
    const oldDesc = `${child.name} (${child.age} tuổi)`;
    child.name = cleanName;
    child.age = numericAge;
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Hồ sơ: ${oldDesc}`,
      `Hồ sơ: ${child.name} (${child.age} tuổi)`
    );
    return { child: structuredClone(child), state: cloneState() };
  },

  async deleteChild(childId) {
    if (!isMockModeActive()) {
      await request(`/children/${encodeURIComponent(childId)}`, { method: 'DELETE' });
      const state = await hydrateDashboardStateReal();
      return { state };
    }
    await delay(160);
    const idx = mockStore.children.findIndex((c) => c.id === childId);
    if (idx === -1) throw new ApiError('Không tìm thấy hồ sơ trẻ.', 404);
    const removed = mockStore.children[idx];
    mockStore.children.splice(idx, 1);
    if (Array.isArray(mockStore.events)) {
      mockStore.events = mockStore.events.filter((e) => e.child_id !== childId);
    }
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Hồ sơ ${removed.name} (${removed.devices.length} thiết bị)`,
      'Đã xóa hồ sơ trẻ & thu hồi token các thiết bị liên quan'
    );
    return { state: cloneState() };
  },

  async renameDevice(childId, deviceId, newName) {
    const cleanName = String(newName || '').trim();
    if (cleanName.length < 2 || cleanName.length > 100) {
      throw new ApiError('Tên thiết bị phải có từ 2 đến 100 ký tự.', 422);
    }
    if (!isMockModeActive()) {
      const updated = await request(`/devices/${encodeURIComponent(deviceId)}`, {
        method: 'PATCH',
        body: JSON.stringify({ name: cleanName }),
      });
      const state = await hydrateDashboardStateReal();
      return { device: normalizeDevice(updated), state };
    }
    await delay(120);
    const { child, device } = findChildAndDevice(childId, deviceId);
    if (!device) throw new ApiError('Không tìm thấy thiết bị.', 404);
    const oldName = device.name;
    device.name = cleanName;
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Thiết bị ${oldName} (${child.name})`,
      `Đổi tên thành ${cleanName}`
    );
    return { device: structuredClone(device), state: cloneState() };
  },

  async revokeDevice(childId, deviceId) {
    if (!isMockModeActive()) {
      await request(`/devices/${encodeURIComponent(deviceId)}`, { method: 'DELETE' });
      const state = await hydrateDashboardStateReal();
      return { state };
    }
    await delay(160);
    const child = findChild(childId);
    const idx = child.devices.findIndex((d) => d.id === deviceId);
    if (idx === -1) throw new ApiError('Không tìm thấy thiết bị cần gỡ.', 404);
    const removed = child.devices[idx];
    child.devices.splice(idx, 1);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Thiết bị ${removed.name} (${child.name})`,
      'Gỡ thiết bị & đưa Access/Refresh token vào danh sách thu hồi (F5)'
    );
    return { state: cloneState() };
  },

  async generatePairingCode(childId, deviceName) {
    if (!isMockModeActive()) {
      const res = await request('/pairing/generate', {
        method: 'POST',
        body: JSON.stringify({ child_id: childId, device_name: deviceName.trim() }),
      });
      return {
        code: res.code,
        expiresInSeconds: res.expires_in_seconds ?? 600,
        childName: res.child_name,
        deviceName: res.device_name,
        state: await hydrateDashboardStateReal(),
      };
    }
    await delay(140);
    const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
    let code = '';
    for (let i = 0; i < 8; i += 1) {
      code += alphabet[Math.floor(Math.random() * alphabet.length)];
    }
    const { child } = findChildAndDevice(childId);
    pendingPairingCodes.set(code, {
      childId: child.id,
      deviceName: deviceName.trim(),
      expiresAt: Date.now() + 10 * 60 * 1000,
    });
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      'Chưa có mã ghép',
      `Tạo mã ghép ${code} cho ${child.name} (${deviceName.trim()})`
    );
    return {
      code,
      expiresInSeconds: 600,
      childName: child.name,
      deviceName: deviceName.trim(),
      state: cloneState(),
    };
  },

  async verifyPairingCode(childId, code) {
    const normalized = code.trim().toUpperCase();
    if (!/^[A-Z0-9]{8}$/.test(normalized)) {
      throw new ApiError('Mã ghép phải gồm đúng 8 ký tự chữ hoặc số.', 422);
    }
    if (!isMockModeActive()) {
      const res = await request('/pairing/verify', {
        method: 'POST',
        body: JSON.stringify({ child_id: childId, code: normalized }),
      });
      return {
        device: res.device ? normalizeDevice(res.device) : null,
        state: await hydrateDashboardStateReal(),
      };
    }
    await delay(160);
    const { child } = findChildAndDevice(childId);
    const pending = pendingPairingCodes.get(normalized);
    if (pending && pending.expiresAt < Date.now()) {
      pendingPairingCodes.delete(normalized);
      throw new ApiError('Mã ghép đã hết hạn 10 phút. Vui lòng tạo mã mới.', 410);
    }
    const currentVer =
      child.devices[0]?.policyVersion ||
      Number((child.policyMeta?.policyId || '').split('-V')[1] || 1);
    const newDevice = {
      id: `dev-${Date.now().toString(36)}`,
      name: pending ? pending.deviceName : `PC-MOI-${normalized.slice(0, 4)}`,
      os: 'Windows 11 x64',
      online: true,
      isLocked: false,
      pausedUntil: null,
      lockMessage: '',
      agentVersion: 'v1.4.2-win64',
      lastSync: 'Vừa ghép nối',
      lastSyncEpoch: Math.floor(Date.now() / 1000),
      policyVersion: currentVer,
      ipAddress: '192.168.1.55',
    };
    pendingPairingCodes.delete(normalized);
    child.devices.push(newDevice);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Mã ghép ${normalized}`,
      `Ghép thiết bị mới: ${newDevice.name} (${child.name})`
    );
    return { device: newDevice, state: cloneState() };
  },

  async sendEmergencyCommand(childId, deviceId, command, message = '') {
    if (!isMockModeActive()) {
      const body = { child_id: childId, command };
      if (command === 'lock') {
        body.message = message.trim() || 'Phụ huynh đã tạm khóa máy. Hãy nghỉ ngơi nhé con!';
      } else if (message.trim()) {
        body.message = message.trim();
      }
      const res = await request(`/devices/${encodeURIComponent(deviceId)}/commands`, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      return {
        feedbackTitle: res.feedback_title || 'Đã gửi lệnh',
        feedbackDetail: res.feedback_detail || '',
        state: await hydrateDashboardStateReal(),
      };
    }
    await delay(180);
    const { child, device } = findChildAndDevice(childId, deviceId);
    if (!device) {
      throw new ApiError(`Chưa có thiết bị nào được ghép cho ${child.name}.`, 400);
    }
    let feedbackTitle = '';
    let feedbackDetail = '';

    if (command === 'lock') {
      const cleanMsg = message.trim() || 'Phụ huynh đã tạm khóa máy. Hãy nghỉ ngơi nhé con!';
      const prev = device.isLocked ? 'Đang khóa' : 'Đang bảo vệ';
      device.isLocked = true;
      device.pausedUntil = null;
      device.lockMessage = cleanMsg;
      device.lastSync = 'Vừa xong';
      feedbackTitle = `Đã khóa máy ${device.name} ngay lập tức`;
      feedbackDetail = `Thông điệp hiển thị cho ${child.name}: "${cleanMsg}" (tuân thủ NT6).`;
      pushAudit(`Phụ huynh (${mockStore.parentName})`, `${device.name}: ${prev}`, `${device.name}: Khóa máy ngay`);
      pushEvent(child, device, 'locked', device.name, 0);
    } else if (command === 'unlock') {
      device.isLocked = false;
      device.pausedUntil = null;
      device.lockMessage = '';
      device.lastSync = 'Vừa xong';
      feedbackTitle = `Đã mở khóa ${device.name}`;
      feedbackDetail = 'Thiết bị tiếp tục hoạt động bình thường theo lịch hiện tại.';
      pushAudit(`Phụ huynh (${mockStore.parentName})`, `${device.name}: Khóa/Tạm nghỉ`, `${device.name}: Mở khóa`);
      pushEvent(child, device, 'override_granted', device.name, 0);
    } else if (command === 'bonus_15m') {
      const oldLimit = child.dailyLimitMin;
      child.dailyLimitMin += 15;
      child.bonusTodayMin += 15;
      device.isLocked = false;
      device.lastSync = 'Vừa xong';
      feedbackTitle = `Đã thưởng +15 phút cho ${child.name}`;
      feedbackDetail = `Hạn mức hôm nay tăng từ ${oldLimit} phút lên ${child.dailyLimitMin} phút.`;
      pushAudit(
        `Phụ huynh (${mockStore.parentName})`,
        `Hạn mức ${child.name}: ${oldLimit} phút`,
        `Hạn mức ${child.name}: ${child.dailyLimitMin} phút (+15p thưởng)`
      );
      pushEvent(child, device, 'override_granted', 'bonus_15m', 900);
    } else if (command === 'pause_2h') {
      const until = new Date(Date.now() + 2 * 3600 * 1000);
      const untilStr = `${String(until.getHours()).padStart(2, '0')}:${String(until.getMinutes()).padStart(2, '0')}`;
      device.isLocked = false;
      device.pausedUntil = untilStr;
      device.lastSync = 'Vừa xong';
      feedbackTitle = `Đã bật chế độ Tạm nghỉ 2 giờ trên ${device.name}`;
      feedbackDetail = `Tạm dừng kiểm soát đến ${untilStr}. Trẻ có thể xem thông tin này trong Nhật ký (NT5).`;
      pushAudit(
        `Phụ huynh (${mockStore.parentName})`,
        `${device.name}: Đang kiểm soát`,
        `${device.name}: Tạm nghỉ 2 giờ (đến ${untilStr})`
      );
      pushEvent(child, device, 'override_granted', 'pause_2h', 7200);
    }

    return { feedbackTitle, feedbackDetail, state: cloneState() };
  },

  async respondToRequest(childId, requestId, action, parentReply = '') {
    const statusValue = action === 'approve' ? 'approved' : 'rejected';
    if (!isMockModeActive()) {
      const params = new URLSearchParams({ status: statusValue });
      const cleanReply = String(parentReply || '').trim();
      if (cleanReply) {
        params.set('parent_reply', cleanReply);
      }
      await request(
        `/access-requests/${encodeURIComponent(requestId)}?${params.toString()}`,
        { method: 'PATCH' }
      );
      return { state: await hydrateDashboardStateReal() };
    }
    await delay(140);
    const { child, device } = findChildAndDevice(childId);
    const reqItem = child.requests.find((r) => r.id === requestId);
    if (!reqItem) {
      throw new ApiError('Không tìm thấy yêu cầu của trẻ.', 404);
    }
    const approved = statusValue === 'approved';
    const reply =
      parentReply.trim() ||
      (approved ? 'Bố/Mẹ đồng ý nhé!' : 'Hết giờ rồi, để ngày mai con dùng tiếp nhé.');
    reqItem.status = statusValue;
    reqItem.parentReply = reply;
    reqItem.resolvedAt = shortTime();

    if (approved && reqItem.type === 'extra_time') {
      child.dailyLimitMin += 15;
      child.bonusTodayMin += 15;
      pushEvent(child, device, 'override_granted', 'extra_time_15m', 900);
    } else if (approved && reqItem.type === 'false_positive') {
      if (!Array.isArray(child.customDomains)) child.customDomains = [];
      const domainCandidate = reqItem.requestedValue.trim().toLowerCase();
      if (/^(?:[a-z0-9-]+\.)+[a-z]{2,24}$/.test(domainCandidate)) {
        const existing = child.customDomains.find((d) => d.domain === domainCandidate);
        if (existing) {
          existing.mode = 'allow';
        } else {
          child.customDomains.unshift({
            id: `dom-${Date.now().toString(36)}`,
            domain: domainCandidate,
            mode: 'allow',
            note: 'Mở theo yêu cầu báo chặn nhầm (NT3)',
            addedAt: 'Hôm nay',
          });
        }
        bumpPolicy(child, device);
      }
      pushEvent(child, device, 'override_granted', domainCandidate, 0);
    }

    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Yêu cầu ${reqItem.requestedValue}: Chờ duyệt`,
      `${approved ? 'Đồng ý' : 'Từ chối'} (${reqItem.requestedValue}) · "${reply}"`
    );
    return { state: cloneState() };
  },

  async submitChildRequest(childId, reqType, requestedValue, reason) {
    if (!isMockModeActive()) {
      throw new ApiError(
        'Trong API Contract v0.6, POST /access-requests chỉ dành cho Agent (Bearer Device Token). Chế độ mô phỏng Child View trên web hoạt động trong Mock Mode.',
        501
      );
    }
    await delay(140);
    const { child, device } = findChildAndDevice(childId);
    const cleanValue = requestedValue.trim();
    child.requests.unshift({
      id: `req-${Date.now().toString(36)}`,
      type: reqType === 'extra_time' ? 'extra_time' : 'false_positive',
      requestedValue: cleanValue,
      reason: reason.trim(),
      createdAt: `${shortTime()} · Hôm nay`,
      status: 'pending',
      parentReply: '',
      resolvedAt: '',
    });
    pushEvent(
      child,
      device,
      'unlock_request',
      reqType === 'extra_time' ? 'extra_time' : cleanValue,
      0
    );
    pushAudit(
      `Trẻ (${child.name})`,
      'Chưa có yêu cầu',
      `Gửi yêu cầu NT3: ${cleanValue} — "${reason.trim()}"`
    );
    return { state: cloneState() };
  },

  async saveScheduleQuotas(childId, deviceId, quotas, currentChildSnapshot = null) {
    if (!isMockModeActive()) {
      const payload = currentChildSnapshot
        ? toPolicyApiPayload(currentChildSnapshot, {
            weekday_limit_min: quotas.weekdayLimitMin,
            weekend_limit_min: quotas.weekendLimitMin,
            group_limits: {
              study_unlimited: Boolean(quotas.groupLimits.studyUnlimited),
              study_min: Number(quotas.groupLimits.studyMin),
              games_min: Number(quotas.groupLimits.gamesMin),
              entertainment_min: Number(quotas.groupLimits.entertainmentMin),
            },
          })
        : {
            weekday_limit_min: Number(quotas.weekdayLimitMin),
            weekend_limit_min: Number(quotas.weekendLimitMin),
            group_limits: {
              study_unlimited: Boolean(quotas.groupLimits.studyUnlimited),
              study_min: Number(quotas.groupLimits.studyMin),
              games_min: Number(quotas.groupLimits.gamesMin),
              entertainment_min: Number(quotas.groupLimits.entertainmentMin),
            },
          };
      const saved = await saveAndActivatePolicyReal(childId, payload);
      return { policyVersion: saved.policyVersion, state: await hydrateDashboardStateReal() };
    }
    await delay(160);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const oldText = `Thường ${child.schedule.weekdayLimitMin}p / Cuối tuần ${child.schedule.weekendLimitMin}p`;
    child.schedule.weekdayLimitMin = quotas.weekdayLimitMin;
    child.schedule.weekendLimitMin = quotas.weekendLimitMin;
    child.schedule.groupLimits = { ...quotas.groupLimits };

    const day = new Date().getDay();
    const isWeekend = day === 0 || day === 6;
    child.dailyLimitMin =
      (isWeekend ? quotas.weekendLimitMin : quotas.weekdayLimitMin) + child.bonusTodayMin;
    const nextVer = bumpPolicy(child, device);

    const newText = `Thường ${quotas.weekdayLimitMin}p / Cuối tuần ${quotas.weekendLimitMin}p (Game ${quotas.groupLimits.gamesMin}p)`;
    pushAudit(`Phụ huynh (${mockStore.parentName})`, oldText, newText);
    return { policyVersion: nextVer, state: cloneState() };
  },

  async saveScheduleMatrix(childId, deviceId, matrix, currentChildSnapshot = null) {
    const countSlots = (m) => m.reduce((acc, row) => acc + row.reduce((s, v) => s + (v ? 1 : 0), 0), 0);
    const newSlots = countSlots(matrix);
    if (!isMockModeActive()) {
      const payload = currentChildSnapshot
        ? toPolicyApiPayload(currentChildSnapshot, { schedule_matrix: matrix })
        : { schedule_matrix: matrix };
      const saved = await saveAndActivatePolicyReal(childId, payload);
      return {
        policyVersion: saved.policyVersion,
        totalSlots: newSlots,
        state: await hydrateDashboardStateReal(),
      };
    }
    await delay(160);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const oldSlots = countSlots(child.schedule.matrix);
    child.schedule.matrix = structuredClone(matrix);
    const nextVer = bumpPolicy(child, device);

    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Ma trận 7×48: ${oldSlots} khung mở`,
      `Ma trận 7×48: ${newSlots} khung mở (v${nextVer})`
    );
    return { policyVersion: nextVer, totalSlots: newSlots, state: cloneState() };
  },

  async addApp(childId, deviceId, appPayload, currentChildSnapshot = null) {
    if (!/^[a-fA-F0-9]{64}$/.test(appPayload.sha256.trim())) {
      throw new ApiError('Mã băm SHA-256 phải gồm đúng 64 ký tự hex.', 422);
    }
    const newApp = {
      id: `app-${Date.now().toString(36)}`,
      name: appPayload.name.trim(),
      processName: appPayload.processName.trim(),
      sha256: appPayload.sha256.trim().toLowerCase(),
      group: appPayload.group,
      blocked: Boolean(appPayload.blocked),
    };
    if (!isMockModeActive()) {
      const baseApps = currentChildSnapshot ? [newApp, ...currentChildSnapshot.apps] : [newApp];
      const payload = currentChildSnapshot
        ? toPolicyApiPayload(currentChildSnapshot, {
            app_rules: baseApps.map((a) => ({
              id: a.id,
              name: a.name,
              process_name: a.processName,
              sha256: a.sha256,
              group: a.group,
              blocked: Boolean(a.blocked),
            })),
          })
        : {
            app_rules: [
              {
                id: newApp.id,
                name: newApp.name,
                process_name: newApp.processName,
                sha256: newApp.sha256,
                group: newApp.group,
                blocked: newApp.blocked,
              },
            ],
          };
      await saveAndActivatePolicyReal(childId, payload);
      return { app: newApp, state: await hydrateDashboardStateReal() };
    }
    await delay(140);
    const { child, device } = findChildAndDevice(childId, deviceId);
    child.apps.unshift(newApp);
    bumpPolicy(child, device);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      'Chưa có trong danh sách',
      `Thêm ứng dụng ${newApp.name} (${newApp.processName}, SHA-256: ${newApp.sha256.slice(0, 10)}…)`
    );
    return { app: newApp, state: cloneState() };
  },

  async toggleApp(childId, deviceId, appId, currentChildSnapshot = null) {
    if (!isMockModeActive()) {
      const updatedApps = (currentChildSnapshot?.apps || []).map((a) =>
        a.id === appId ? { ...a, blocked: !a.blocked } : a
      );
      const payload = toPolicyApiPayload(currentChildSnapshot, {
        app_rules: updatedApps.map((a) => ({
          id: a.id,
          name: a.name,
          process_name: a.processName,
          sha256: a.sha256,
          group: a.group,
          blocked: Boolean(a.blocked),
        })),
      });
      await saveAndActivatePolicyReal(childId, payload);
      return { state: await hydrateDashboardStateReal() };
    }
    await delay(120);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const target = child.apps.find((a) => a.id === appId);
    if (!target) throw new ApiError('Không tìm thấy ứng dụng.', 404);
    const oldState = target.blocked ? 'Đang chặn' : 'Cho phép';
    target.blocked = !target.blocked;
    const newState = target.blocked ? 'Đang chặn' : 'Cho phép';
    bumpPolicy(child, device);
    pushAudit(`Phụ huynh (${mockStore.parentName})`, `${target.name}: ${oldState}`, `${target.name}: ${newState}`);
    return { state: cloneState() };
  },

  async deleteApp(childId, deviceId, appId, currentChildSnapshot = null) {
    if (!isMockModeActive()) {
      const updatedApps = (currentChildSnapshot?.apps || []).filter((a) => a.id !== appId);
      const payload = toPolicyApiPayload(currentChildSnapshot, {
        app_rules: updatedApps.map((a) => ({
          id: a.id,
          name: a.name,
          process_name: a.processName,
          sha256: a.sha256,
          group: a.group,
          blocked: Boolean(a.blocked),
        })),
      });
      await saveAndActivatePolicyReal(childId, payload);
      return { state: await hydrateDashboardStateReal() };
    }
    await delay(120);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const idx = child.apps.findIndex((a) => a.id === appId);
    if (idx === -1) throw new ApiError('Không tìm thấy ứng dụng.', 404);
    const removed = child.apps[idx];
    child.apps.splice(idx, 1);
    bumpPolicy(child, device);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Ứng dụng ${removed.name}`,
      'Xóa khỏi danh sách kiểm soát'
    );
    return { state: cloneState() };
  },

  async addCustomDomain(childId, deviceId, { domain, mode, note = '' }) {
    const cleanDomain = normalizeDomainInput(domain);
    const targetMode = mode === 'allow' ? 'allow' : 'block';
    if (targetMode === 'block' && isNt6ProtectedDomain(cleanDomain)) {
      throw new ApiError(
        `Tên miền ${cleanDomain} thuộc danh sách miễn chặn vĩnh viễn (NT6: cổng trường học / tổng đài 111) và không thể bị chặn.`,
        403
      );
    }
    if (!isMockModeActive()) {
      const current = await fetchCustomDomainsReal(childId);
      if (current === null) {
        return applyCustomDomainsReal(childId, []);
      }
      if (current.some((d) => d.domain === cleanDomain)) {
        throw new ApiError(`Tên miền ${cleanDomain} đã tồn tại trong danh sách.`, 409);
      }
      const item = {
        id: `dom:${targetMode}:${cleanDomain}`,
        domain: cleanDomain,
        mode: targetMode,
        note: note.trim() || (targetMode === 'allow' ? 'Được phụ huynh cho phép' : 'Bị phụ huynh chặn'),
        addedAt: shortTime(),
      };
      const { state } = await applyCustomDomainsReal(childId, [item, ...current]);
      return { domain: item, state };
    }
    await delay(120);
    const { child, device } = findChildAndDevice(childId, deviceId);
    if (!Array.isArray(child.customDomains)) child.customDomains = [];
    if (child.customDomains.some((d) => d.domain === cleanDomain)) {
      throw new ApiError(`Tên miền ${cleanDomain} đã tồn tại trong danh sách.`, 409);
    }
    const item = {
      id: `dom-${Date.now().toString(36)}`,
      domain: cleanDomain,
      mode: targetMode,
      note: note.trim() || (targetMode === 'allow' ? 'Được phụ huynh cho phép' : 'Bị phụ huynh chặn'),
      addedAt: shortTime(),
    };
    child.customDomains.unshift(item);
    bumpPolicy(child, device);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      'Chưa có quy tắc tên miền',
      `Tên miền ${cleanDomain}: ${targetMode === 'allow' ? 'Cho phép' : 'Chặn'}`
    );
    return { domain: item, state: cloneState() };
  },

  async toggleCustomDomain(childId, deviceId, domainId) {
    if (!isMockModeActive()) {
      const current = await fetchCustomDomainsReal(childId);
      if (current === null) {
        return applyCustomDomainsReal(childId, []);
      }
      const target = current.find((d) => d.id === domainId);
      if (!target) throw new ApiError('Không tìm thấy tên miền.', 404);
      const nextMode = target.mode === 'block' ? 'allow' : 'block';
      if (nextMode === 'block' && isNt6ProtectedDomain(target.domain)) {
        throw new ApiError(`Không thể chặn tên miền bảo vệ NT6 (${target.domain}).`, 403);
      }
      const next = current.map((d) => (d.id === domainId ? { ...d, mode: nextMode } : d));
      const { state } = await applyCustomDomainsReal(childId, next);
      return { state };
    }
    await delay(120);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const target = (child.customDomains || []).find((d) => d.id === domainId);
    if (!target) throw new ApiError('Không tìm thấy tên miền.', 404);
    const nextMode = target.mode === 'block' ? 'allow' : 'block';
    if (nextMode === 'block' && isNt6ProtectedDomain(target.domain)) {
      throw new ApiError(`Không thể chặn tên miền bảo vệ NT6 (${target.domain}).`, 403);
    }
    const oldLabel = target.mode === 'block' ? 'Chặn' : 'Cho phép';
    target.mode = nextMode;
    const newLabel = target.mode === 'block' ? 'Chặn' : 'Cho phép';
    bumpPolicy(child, device);
    pushAudit(`Phụ huynh (${mockStore.parentName})`, `${target.domain}: ${oldLabel}`, `${target.domain}: ${newLabel}`);
    return { state: cloneState() };
  },

  async deleteCustomDomain(childId, deviceId, domainId) {
    if (!isMockModeActive()) {
      const current = await fetchCustomDomainsReal(childId);
      if (current === null) {
        return applyCustomDomainsReal(childId, []);
      }
      const idx = current.findIndex((d) => d.id === domainId);
      if (idx === -1) throw new ApiError('Không tìm thấy tên miền.', 404);
      const removed = current[idx];
      const next = current.filter((d) => d.id !== domainId);
      const { state } = await applyCustomDomainsReal(childId, next);
      return { domain: removed, state };
    }
    await delay(120);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const list = child.customDomains || [];
    const idx = list.findIndex((d) => d.id === domainId);
    if (idx === -1) throw new ApiError('Không tìm thấy tên miền.', 404);
    const removed = list[idx];
    list.splice(idx, 1);
    bumpPolicy(child, device);
    pushAudit(`Phụ huynh (${mockStore.parentName})`, `Tên miền ${removed.domain}`, 'Xóa khỏi danh sách tùy chỉnh');
    return { state: cloneState() };
  },

  async toggleWebCategory(childId, deviceId, categoryId, currentChildSnapshot = null) {
    if (!isMockModeActive()) {
      const updatedIds = (currentChildSnapshot?.webCategories || [])
        .map((c) => (c.id === categoryId ? { ...c, blocked: !c.blocked } : c))
        .filter((c) => c.blocked)
        .map((c) => c.id);
      const payload = toPolicyApiPayload(currentChildSnapshot, {
        blocked_web_categories: updatedIds,
      });
      await saveAndActivatePolicyReal(childId, payload);
      return { state: await hydrateDashboardStateReal() };
    }
    await delay(120);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const cat = child.webCategories.find((c) => c.id === categoryId);
    if (!cat) throw new ApiError('Không tìm thấy nhóm phân loại web.', 404);
    const oldState = cat.blocked ? 'Đang chặn' : 'Đang mở';
    cat.blocked = !cat.blocked;
    const newState = cat.blocked ? 'Đang chặn' : 'Đang mở';
    bumpPolicy(child, device);
    pushAudit(`Phụ huynh (${mockStore.parentName})`, `Nhóm Web ${cat.name}: ${oldState}`, `Nhóm Web ${cat.name}: ${newState}`);
    return { state: cloneState() };
  },

  async toggleSafeSearch(childId, deviceId, currentChildSnapshot = null) {
    if (!isMockModeActive()) {
      const payload = toPolicyApiPayload(currentChildSnapshot, {
        safe_search_enabled: !currentChildSnapshot?.safeSearchEnabled,
      });
      await saveAndActivatePolicyReal(childId, payload);
      return { state: await hydrateDashboardStateReal() };
    }
    await delay(120);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const oldState = child.safeSearchEnabled ? 'Bật' : 'Tắt';
    child.safeSearchEnabled = !child.safeSearchEnabled;
    const newState = child.safeSearchEnabled ? 'Bật' : 'Tắt';
    bumpPolicy(child, device);
    pushAudit(`Phụ huynh (${mockStore.parentName})`, `SafeSearch: ${oldState}`, `SafeSearch: ${newState}`);
    return { state: cloneState() };
  },

  async getPolicy(childId, deviceId) {
    if (!isMockModeActive()) {
      const res = await request(`/children/${encodeURIComponent(childId)}/policies/active`);
      const pol = res.policy || {};
      return {
        policy_id: pol.id,
        policy_version: res.policy_version ?? pol.version,
        is_active: Boolean(pol.is_active ?? true),
        updated_at: pol.created_at,
        hmac_digest: res.hmac_signature || '',
        weekday_limit_min: pol.weekday_limit_min,
        weekend_limit_min: pol.weekend_limit_min,
        safe_search: pol.safe_search_enabled,
        blocked_apps_count: (pol.app_rules || []).filter((a) => a.blocked).length,
        blocked_categories_count: (pol.blocked_web_categories || []).length,
        custom_domains_count: (pol.blocked_domains || []).length + (pol.allowed_domains || []).length,
      };
    }
    await delay(60);
    const { child, device } = findChildAndDevice(childId, deviceId);
    return {
      policy_id: child.policyMeta?.policyId || `POL-${child.id.toUpperCase()}-V01`,
      policy_version: device?.policyVersion || 1,
      updated_at: child.policyMeta?.updatedAt || 'Mới nhất',
      hmac_digest: child.policyMeta?.hmacDigest || '9f86d081884c7d65',
      weekday_limit_min: child.schedule.weekdayLimitMin,
      weekend_limit_min: child.schedule.weekendLimitMin,
      safe_search: child.safeSearchEnabled,
      blocked_apps_count: child.apps.filter((a) => a.blocked).length,
      blocked_categories_count: child.webCategories.filter((c) => c.blocked).length,
      custom_domains_count: (child.customDomains || []).length,
    };
  },

  async getEvents({ childId, deviceId = '', type = 'all', page = 1, pageSize = 50 } = {}) {
    if (!isMockModeActive()) {
      const params = new URLSearchParams();
      if (childId) params.set('child_id', childId);
      if (type && type !== 'all') params.set('type', type);
      params.set('page', String(page));
      params.set('page_size', String(pageSize));
      const res = await request(`/events?${params.toString()}`);
      const list = Array.isArray(res?.events) ? res.events : [];
      const filtered = deviceId ? list.filter((e) => e.device_id === deviceId) : list;
      return {
        events: filtered,
        total: res?.total ?? filtered.length,
        page: res?.page ?? page,
        page_size: res?.page_size ?? pageSize,
      };
    }
    await delay(100);
    const all = Array.isArray(mockStore.events) ? mockStore.events : [];
    const filtered = all.filter((ev) => {
      if (childId && ev.child_id !== childId) return false;
      if (deviceId && ev.device_id !== deviceId && ev.device_id !== 'unpaired') return false;
      if (type && type !== 'all' && ev.type !== type) return false;
      return true;
    });
    const start = (page - 1) * pageSize;
    return {
      events: structuredClone(filtered.slice(start, start + pageSize)),
      total: filtered.length,
      page,
      page_size: pageSize,
    };
  },

  async downloadReportCsv(child, days = 7) {
    if (!child || !child.id) {
      throw new ApiError('Chưa có dữ liệu báo cáo để xuất CSV.', 404);
    }
    const clampedDays = Math.min(90, Math.max(1, Number(days) || 7));

    if (!isMockModeActive()) {
      let response;
      try {
        response = await fetch(
          `${API_BASE_URL}/reports/export/csv?child_id=${encodeURIComponent(child.id)}&days=${encodeURIComponent(clampedDays)}`,
          {
            method: 'GET',
            headers: { Accept: 'text/csv, application/json' },
            credentials: 'include',
          }
        );
      } catch {
        throw new ApiError(
          'Không thể kết nối tới máy chủ OGK-Server. Vui lòng kiểm tra mạng hoặc trạng thái backend.',
          0
        );
      }

      if (!response.ok) {
        let detail = `Lỗi xuất CSV (${response.status})`;
        try {
          const errBody = await response.json();
          detail = errBody.detail || errBody.message || detail;
        } catch {
          // keep default detail
        }
        if (response.status === 401 && unauthorizedHandler) {
          unauthorizedHandler(detail);
        }
        throw new ApiError(detail, response.status);
      }

      const disposition = response.headers?.get?.('content-disposition') || '';
      const fnMatch = disposition.match(/filename="?([^";]+)"?/i);
      const filename = fnMatch ? fnMatch[1] : `openguard-report-${child.id}.csv`;
      const csvText =
        typeof response.text === 'function'
          ? await response.text()
          : '';
      if (typeof document !== 'undefined' && typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function') {
        triggerDownload(new Blob([csvText], { type: 'text/csv;charset=utf-8' }), filename);
      }
      return { filename, csvText };
    }

    const csvText = buildReportCsv(child);
    const filename = `ogk-report-${child.id}.csv`;
    if (typeof document !== 'undefined' && typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function') {
      triggerDownload(new Blob([csvText], { type: 'text/csv;charset=utf-8' }), filename);
    }
    return { filename, csvText };
  },

  async exportReportCsv(childId, childSnapshot = null, days = 7) {
    const child = childSnapshot || (isMockModeActive() ? findChild(childId) : { id: childId });
    return this.downloadReportCsv(child, days);
  },

  // -------------------------------------------------------------------------
  // Wave 2B — F5 Delegated Child-View Accounts
  // -------------------------------------------------------------------------
  async listChildViewAccounts(childId) {
    if (!isMockModeActive()) {
      const res = await request(`/children/${encodeURIComponent(childId)}/child-view`);
      const list = Array.isArray(res?.accounts) ? res.accounts : [];
      return { accounts: list.map(normalizeChildViewAccount) };
    }
    await delay(80);
    findChild(childId);
    const list = mockChildViewAccounts.get(childId) || [];
    return { accounts: structuredClone(list) };
  },

  async createChildViewAccount(childId, { email, password, fullName = '' }) {
    const cleanEmail = String(email || '').trim().toLowerCase();
    const cleanPassword = String(password || '');
    const cleanFullName = String(fullName || '').trim();
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      throw new ApiError('Email tài khoản xem của bé không hợp lệ.', 422);
    }
    if (cleanPassword.length < 10) {
      throw new ApiError('Mật khẩu tài khoản của bé phải có tối thiểu 10 ký tự (F5).', 422);
    }

    if (!isMockModeActive()) {
      const payload = { email: cleanEmail, password: cleanPassword };
      if (cleanFullName) payload.full_name = cleanFullName;
      const res = await request(`/children/${encodeURIComponent(childId)}/child-view`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      return normalizeChildViewAccount(res);
    }

    await delay(140);
    const child = findChild(childId);
    if (mockUsers.has(cleanEmail)) {
      throw new ApiError('Email này đã được đăng ký trước đó.', 409);
    }
    const existingAll = Array.from(mockChildViewAccounts.values()).flat();
    if (existingAll.some((a) => a.email === cleanEmail)) {
      throw new ApiError('Email này đã được đăng ký trước đó.', 409);
    }

    const account = {
      id: `cv-${Date.now().toString(36)}`,
      email: cleanEmail,
      fullName: cleanFullName || `Child View (${child.name})`,
      role: 'child-view',
      childId: child.id,
      isActive: true,
      createdAt: new Date().toISOString(),
    };
    const current = mockChildViewAccounts.get(child.id) || [];
    mockChildViewAccounts.set(child.id, [account, ...current]);
    mockUsers.set(cleanEmail, {
      id: account.id,
      email: cleanEmail,
      password: cleanPassword,
      fullName: account.fullName,
      role: 'child-view',
      childViewChildId: child.id,
      isActive: true,
    });
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      'Chưa có tài khoản xem',
      `Tạo tài khoản child-view ${cleanEmail} cho ${child.name}`
    );
    return structuredClone(account);
  },

  async revokeChildViewAccount(childId, accountId) {
    if (!isMockModeActive()) {
      return request(
        `/children/${encodeURIComponent(childId)}/child-view/${encodeURIComponent(accountId)}`,
        { method: 'DELETE' }
      );
    }
    await delay(120);
    const child = findChild(childId);
    const current = mockChildViewAccounts.get(child.id) || [];
    const target = current.find((a) => a.id === accountId);
    if (!target) {
      throw new ApiError('Không tìm thấy tài khoản xem của bé.', 404);
    }
    target.isActive = false;
    const mockUser = mockUsers.get(target.email);
    if (mockUser) mockUser.isActive = false;
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Tài khoản ${target.email}: Đang hoạt động`,
      `Đã thu hồi tài khoản xem của ${child.name}`
    );
    return { revoked: true, account_id: accountId };
  },

  // -------------------------------------------------------------------------
  // Wave 2B — F1 App Group Budgets
  // -------------------------------------------------------------------------
  async listAppGroups(childId, { includeArchived = false } = {}) {
    if (!isMockModeActive()) {
      const qs = includeArchived ? '?include_archived=true' : '';
      const res = await request(`/children/${encodeURIComponent(childId)}/app-groups${qs}`);
      const list = Array.isArray(res?.groups) ? res.groups : [];
      return { groups: list.map(normalizeAppGroup) };
    }
    await delay(80);
    findChild(childId);
    const list = (mockAppGroups.get(childId) || []).filter(
      (g) => includeArchived || !g.isArchived
    );
    return { groups: structuredClone(list) };
  },

  async getAppGroupsUsage(childId) {
    if (!isMockModeActive()) {
      const res = await request(`/children/${encodeURIComponent(childId)}/app-groups/usage`);
      return normalizeAppGroupUsage(res);
    }
    await delay(80);
    const child = findChild(childId);
    const activeGroups = (mockAppGroups.get(child.id) || []).filter((g) => !g.isArchived);
    const appEvents = (mockStore.events || []).filter(
      (ev) => ev.child_id === child.id && (ev.type === 'app_start' || ev.type === 'app_stop')
    );

    const groups = activeGroups.map((group) => {
      const idSet = new Set(group.items.map((i) => i.appIdentifier.toLowerCase()));
      const usedSec = appEvents.reduce((sum, ev) => {
        return idSet.has(String(ev.subject || '').trim().toLowerCase())
          ? sum + Number(ev.duration_sec || 0)
          : sum;
      }, 0);
      const usedMin = Math.round((usedSec / 60) * 100) / 100;
      if (group.dailyLimitMin == null) {
        return {
          groupId: group.id,
          name: group.name,
          dailyLimitMin: null,
          usedMin,
          remainingMin: null,
          exceeded: false,
        };
      }
      const remainingMin = Math.max(0, Math.round((group.dailyLimitMin - usedMin) * 100) / 100);
      return {
        groupId: group.id,
        name: group.name,
        dailyLimitMin: group.dailyLimitMin,
        usedMin,
        remainingMin,
        exceeded: usedMin >= group.dailyLimitMin,
      };
    });

    return {
      childId: child.id,
      date: new Date().toISOString().slice(0, 10),
      groups,
    };
  },

  async createAppGroup(childId, payload) {
    const cleanName = String(payload?.name || '').trim();
    if (!cleanName || cleanName.length > 80) {
      throw new ApiError('Tên nhóm ngân sách phải có từ 1 đến 80 ký tự.', 422);
    }
    const rawLimit =
      payload?.daily_limit_min !== undefined ? payload.daily_limit_min : payload?.dailyLimitMin;
    const dailyLimitMin = rawLimit === null || rawLimit === '' || rawLimit === undefined
      ? null
      : Number(rawLimit);
    if (
      dailyLimitMin !== null &&
      (!Number.isInteger(dailyLimitMin) || dailyLimitMin < 5 || dailyLimitMin > 720)
    ) {
      throw new ApiError('Hạn mức mỗi ngày của nhóm phải từ 5 đến 720 phút (hoặc không giới hạn).', 422);
    }
    const description =
      payload?.description && String(payload.description).trim()
        ? String(payload.description).trim()
        : null;
    const apiItems = toAppGroupItemsPayload(payload?.items || []);

    if (!isMockModeActive()) {
      const res = await request(`/children/${encodeURIComponent(childId)}/app-groups`, {
        method: 'POST',
        body: JSON.stringify({
          name: cleanName,
          description,
          daily_limit_min: dailyLimitMin,
          items: apiItems,
        }),
      });
      return normalizeAppGroup(res);
    }

    await delay(140);
    const child = findChild(childId);
    const existing = mockAppGroups.get(child.id) || [];
    if (existing.some((g) => g.name.toLowerCase() === cleanName.toLowerCase())) {
      throw new ApiError(`Nhóm "${cleanName}" đã tồn tại cho ${child.name}.`, 409);
    }
    const seen = new Set();
    for (const item of apiItems) {
      if (seen.has(item.app_identifier)) {
        throw new ApiError(`Ứng dụng "${item.app_identifier}" bị trùng trong nhóm.`, 409);
      }
      seen.add(item.app_identifier);
      const conflict = existing.find(
        (g) => !g.isArchived && g.items.some((i) => i.appIdentifier === item.app_identifier)
      );
      if (conflict) {
        throw new ApiError(
          `Ứng dụng "${item.app_identifier}" đã thuộc nhóm "${conflict.name}".`,
          409
        );
      }
    }

    const now = new Date().toISOString();
    const created = {
      id: `grp-${Date.now().toString(36)}`,
      childId: child.id,
      name: cleanName,
      description,
      dailyLimitMin,
      isArchived: false,
      items: apiItems.map((it, idx) => ({
        id: `agi-${Date.now().toString(36)}-${idx}`,
        appIdentifier: it.app_identifier,
        displayName: it.display_name,
      })),
      createdAt: now,
      updatedAt: now,
    };
    mockAppGroups.set(child.id, [created, ...existing]);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      'Chưa có nhóm',
      `Tạo nhóm ngân sách "${created.name}" (${dailyLimitMin == null ? 'Không giới hạn' : `${dailyLimitMin}p/ngày`})`
    );
    return structuredClone(created);
  },

  async updateAppGroup(childId, groupId, payload = {}) {
    const body = {};
    if ('name' in payload && payload.name !== undefined) {
      const cleanName = String(payload.name || '').trim();
      if (!cleanName || cleanName.length > 80) {
        throw new ApiError('Tên nhóm ngân sách phải có từ 1 đến 80 ký tự.', 422);
      }
      body.name = cleanName;
    }
    if ('description' in payload) {
      body.description =
        payload.description && String(payload.description).trim()
          ? String(payload.description).trim()
          : null;
    }
    if ('daily_limit_min' in payload || 'dailyLimitMin' in payload) {
      const rawLimit =
        'daily_limit_min' in payload ? payload.daily_limit_min : payload.dailyLimitMin;
      if (rawLimit === null || rawLimit === '') {
        body.daily_limit_min = null;
      } else {
        const num = Number(rawLimit);
        if (!Number.isInteger(num) || num < 5 || num > 720) {
          throw new ApiError('Hạn mức mỗi ngày phải từ 5 đến 720 phút (hoặc không giới hạn).', 422);
        }
        body.daily_limit_min = num;
      }
    }
    if ('is_archived' in payload || 'isArchived' in payload) {
      body.is_archived = Boolean(
        'is_archived' in payload ? payload.is_archived : payload.isArchived
      );
    }
    if ('items' in payload && payload.items !== undefined) {
      body.items = toAppGroupItemsPayload(payload.items);
    }

    if (!isMockModeActive()) {
      const res = await request(
        `/children/${encodeURIComponent(childId)}/app-groups/${encodeURIComponent(groupId)}`,
        {
          method: 'PATCH',
          body: JSON.stringify(body),
        }
      );
      return normalizeAppGroup(res);
    }

    await delay(140);
    const child = findChild(childId);
    const list = mockAppGroups.get(child.id) || [];
    const target = list.find((g) => g.id === groupId);
    if (!target) throw new ApiError('Không tìm thấy nhóm ngân sách.', 404);

    if (body.name && body.name.toLowerCase() !== target.name.toLowerCase()) {
      if (list.some((g) => g.id !== groupId && g.name.toLowerCase() === body.name.toLowerCase())) {
        throw new ApiError(`Nhóm "${body.name}" đã tồn tại.`, 409);
      }
      target.name = body.name;
    }
    if ('description' in body) target.description = body.description;
    if ('daily_limit_min' in body) target.dailyLimitMin = body.daily_limit_min;
    if ('is_archived' in body) {
      target.isArchived = body.is_archived;
      if (target.isArchived) target.items = [];
    }
    if ('items' in body && !target.isArchived) {
      const seen = new Set();
      for (const item of body.items) {
        if (seen.has(item.app_identifier)) {
          throw new ApiError(`Ứng dụng "${item.app_identifier}" bị trùng trong nhóm.`, 409);
        }
        seen.add(item.app_identifier);
        const conflict = list.find(
          (g) =>
            g.id !== groupId &&
            !g.isArchived &&
            g.items.some((i) => i.appIdentifier === item.app_identifier)
        );
        if (conflict) {
          throw new ApiError(
            `Ứng dụng "${item.app_identifier}" đã thuộc nhóm "${conflict.name}".`,
            409
          );
        }
      }
      target.items = body.items.map((it, idx) => ({
        id: `agi-${Date.now().toString(36)}-${idx}`,
        appIdentifier: it.app_identifier,
        displayName: it.display_name,
      }));
    }
    target.updatedAt = new Date().toISOString();
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Nhóm ${target.name}`,
      `Cập nhật ngân sách (${target.dailyLimitMin == null ? 'Không giới hạn' : `${target.dailyLimitMin}p/ngày`})`
    );
    return structuredClone(target);
  },

  async deleteAppGroup(childId, groupId, { archive = false } = {}) {
    if (!isMockModeActive()) {
      const qs = archive ? '?archive=true' : '';
      return request(
        `/children/${encodeURIComponent(childId)}/app-groups/${encodeURIComponent(groupId)}${qs}`,
        { method: 'DELETE' }
      );
    }
    await delay(120);
    const child = findChild(childId);
    const list = mockAppGroups.get(child.id) || [];
    const idx = list.findIndex((g) => g.id === groupId);
    if (idx === -1) throw new ApiError('Không tìm thấy nhóm ngân sách.', 404);
    const target = list[idx];
    if (archive) {
      target.isArchived = true;
      target.items = [];
      target.updatedAt = new Date().toISOString();
      pushAudit(`Phụ huynh (${mockStore.parentName})`, `Nhóm ${target.name}`, 'Lưu trữ nhóm ngân sách');
      return { id: groupId, archived: true, deleted: false };
    }
    list.splice(idx, 1);
    pushAudit(`Phụ huynh (${mockStore.parentName})`, `Nhóm ${target.name}`, 'Xóa nhóm ngân sách');
    return { id: groupId, archived: false, deleted: true };
  },

  // -------------------------------------------------------------------------
  // Wave 2B — F1 Reward Tasks
  // -------------------------------------------------------------------------
  async listRewardTasks(childId) {
    if (!isMockModeActive()) {
      const res = await request(`/children/${encodeURIComponent(childId)}/reward-tasks`);
      const list = Array.isArray(res?.tasks) ? res.tasks : [];
      return { tasks: list.map(normalizeRewardTask) };
    }
    await delay(80);
    findChild(childId);
    const list = mockRewardTasks.get(childId) || [];
    return { tasks: structuredClone(list) };
  },

  async createRewardTask(childId, payload) {
    const cleanTitle = String(payload?.title || '').trim();
    const rewardMinutes = Number(
      payload?.reward_minutes !== undefined ? payload.reward_minutes : payload?.rewardMinutes
    );
    const description =
      payload?.description && String(payload.description).trim()
        ? String(payload.description).trim()
        : null;
    const dueAt = payload?.due_at ?? payload?.dueAt ?? null;

    if (!cleanTitle || cleanTitle.length > 120) {
      throw new ApiError('Tên nhiệm vụ phải có từ 1 đến 120 ký tự.', 422);
    }
    if (!Number.isInteger(rewardMinutes) || rewardMinutes < 5 || rewardMinutes > 120) {
      throw new ApiError('Số phút thưởng phải là số nguyên từ 5 đến 120 phút.', 422);
    }

    if (!isMockModeActive()) {
      const body = { title: cleanTitle, reward_minutes: rewardMinutes };
      if (description) body.description = description;
      if (dueAt) body.due_at = dueAt;
      const res = await request(`/children/${encodeURIComponent(childId)}/reward-tasks`, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      return normalizeRewardTask(res);
    }

    await delay(130);
    const child = findChild(childId);
    const now = new Date().toISOString();
    const task = {
      id: `task-${Date.now().toString(36)}`,
      childId: child.id,
      parentId: 'parent-1',
      title: cleanTitle,
      description,
      rewardMinutes,
      dueAt,
      status: 'assigned',
      childNote: null,
      parentNote: null,
      submittedAt: null,
      resolvedAt: null,
      creditedAt: null,
      createdAt: now,
      updatedAt: now,
    };
    const existing = mockRewardTasks.get(child.id) || [];
    mockRewardTasks.set(child.id, [task, ...existing]);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      'Nhiệm vụ mới',
      `Giao nhiệm vụ "${task.title}" (+${task.rewardMinutes} phút) cho ${child.name}`
    );
    return structuredClone(task);
  },

  async submitRewardTask(childId, taskId, childNote = '') {
    const cleanNote = String(childNote || '').trim() || null;
    if (!isMockModeActive()) {
      const res = await request(
        `/children/${encodeURIComponent(childId)}/reward-tasks/${encodeURIComponent(taskId)}/submit`,
        {
          method: 'POST',
          body: JSON.stringify({ child_note: cleanNote }),
        }
      );
      return normalizeRewardTask(res);
    }

    await delay(120);
    const child = findChild(childId);
    const list = mockRewardTasks.get(child.id) || [];
    const task = list.find((t) => t.id === taskId);
    if (!task) throw new ApiError('Không tìm thấy nhiệm vụ.', 404);
    if (task.status !== 'assigned') {
      throw new ApiError('Nhiệm vụ này đã được nộp hoặc xử lý rồi.', 409);
    }
    const now = new Date().toISOString();
    task.status = 'submitted';
    task.childNote = cleanNote;
    task.submittedAt = now;
    task.updatedAt = now;
    pushAudit(
      `Trẻ (${child.name})`,
      `Nhiệm vụ "${task.title}": Đang làm`,
      `Bé báo đã hoàn thành${cleanNote ? ` · "${cleanNote}"` : ''}`
    );
    return structuredClone(task);
  },

  async reviewRewardTask(childId, taskId, decision, parentNote = '') {
    if (decision !== 'approve' && decision !== 'reject') {
      throw new ApiError('Quyết định duyệt phải là "approve" hoặc "reject".', 422);
    }
    const cleanNote = String(parentNote || '').trim() || null;
    if (!isMockModeActive()) {
      const res = await request(
        `/children/${encodeURIComponent(childId)}/reward-tasks/${encodeURIComponent(taskId)}/review`,
        {
          method: 'POST',
          body: JSON.stringify({ decision, parent_note: cleanNote }),
        }
      );
      return normalizeRewardTask(res);
    }

    await delay(130);
    const { child, device } = findChildAndDevice(childId);
    const list = mockRewardTasks.get(child.id) || [];
    const task = list.find((t) => t.id === taskId);
    if (!task) throw new ApiError('Không tìm thấy nhiệm vụ.', 404);
    if (task.status !== 'submitted' || task.creditedAt) {
      throw new ApiError('Nhiệm vụ không ở trạng thái chờ duyệt hoặc đã được cộng thưởng.', 409);
    }
    const now = new Date().toISOString();
    if (decision === 'reject') {
      task.status = 'rejected';
      task.parentNote = cleanNote;
      task.resolvedAt = now;
      task.updatedAt = now;
      pushAudit(
        `Phụ huynh (${mockStore.parentName})`,
        `Nhiệm vụ "${task.title}": Chờ duyệt`,
        `Từ chối nhiệm vụ${cleanNote ? ` · "${cleanNote}"` : ''}`
      );
      return structuredClone(task);
    }

    if ((child.bonusTodayMin || 0) + task.rewardMinutes > 180) {
      throw new ApiError(
        `Duyệt nhiệm vụ (+${task.rewardMinutes}p) sẽ vượt giới hạn thưởng tối đa 180 phút/ngày (hiện có ${child.bonusTodayMin}p).`,
        422
      );
    }
    task.status = 'approved';
    task.parentNote = cleanNote;
    task.resolvedAt = now;
    task.creditedAt = now;
    task.updatedAt = now;
    child.bonusTodayMin = (child.bonusTodayMin || 0) + task.rewardMinutes;
    child.dailyLimitMin = (child.dailyLimitMin || 0) + task.rewardMinutes;
    pushEvent(child, device, 'override_granted', 'reward_task_bonus', task.rewardMinutes * 60);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Nhiệm vụ "${task.title}": Chờ duyệt`,
      `Duyệt & thưởng +${task.rewardMinutes} phút cho ${child.name}`
    );
    return structuredClone(task);
  },

  // -------------------------------------------------------------------------
  // Wave 2B — F5 TOTP 2FA
  // -------------------------------------------------------------------------
  async getTotpStatus() {
    if (!isMockModeActive()) {
      const res = await request('/auth/2fa/status');
      return {
        enabled: Boolean(res?.enabled),
        recoveryCodesRemaining: Number(res?.recovery_codes_remaining ?? 0),
      };
    }
    await delay(60);
    return {
      enabled: Boolean(mockTotpState.enabled),
      recoveryCodesRemaining: mockTotpState.enabled ? mockTotpState.recoveryCodes.length : 0,
    };
  },

  async enrollTotp() {
    if (!isMockModeActive()) {
      const res = await request('/auth/2fa/enroll', { method: 'POST' });
      return {
        secret: res.secret,
        otpauthUri: res.otpauth_uri,
      };
    }
    await delay(120);
    if (mockTotpState.enabled) {
      throw new ApiError('Bảo mật 2 lớp (2FA) đang được bật sẵn.', 409);
    }
    const secret = 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP';
    mockTotpState.secret = secret;
    const email = readMockSession()?.email || DEMO_CREDENTIALS.email;
    const otpauthUri = `otpauth://totp/OpenGuard%20Kids:${encodeURIComponent(email)}?secret=${secret}&issuer=OpenGuard+Kids&algorithm=SHA1&digits=6&period=30`;
    return { secret, otpauthUri };
  },

  async verifyTotpEnrollment(code) {
    const cleanCode = String(code || '').trim();
    if (!/^\d{6}$/.test(cleanCode)) {
      throw new ApiError('Vui lòng nhập đúng mã xác thực 6 chữ số.', 422);
    }
    if (!isMockModeActive()) {
      const res = await request('/auth/2fa/verify', {
        method: 'POST',
        body: JSON.stringify({ code: cleanCode }),
      });
      return {
        enabled: Boolean(res?.enabled),
        recoveryCodes: Array.isArray(res?.recovery_codes) ? res.recovery_codes : [],
      };
    }
    await delay(120);
    if (mockTotpState.enabled) {
      throw new ApiError('Bảo mật 2 lớp (2FA) đã được kích hoạt.', 409);
    }
    if (!mockTotpState.secret) {
      throw new ApiError('Chưa khởi tạo mã thiết lập 2FA.', 422);
    }
    const recoveryCodes = generateMockRecoveryCodes(8);
    mockTotpState.enabled = true;
    mockTotpState.recoveryCodes = [...recoveryCodes];
    pushAudit(`Phụ huynh (${mockStore.parentName})`, '2FA: Tắt', '2FA: Đã kích hoạt (TOTP RFC 6238)');
    return { enabled: true, recoveryCodes };
  },

  async disableTotp({ password, code }) {
    const cleanCode = String(code || '').trim();
    if (!password || !cleanCode) {
      throw new ApiError('Vui lòng nhập mật khẩu hiện tại và mã TOTP hoặc mã dự phòng.', 422);
    }
    if (!isMockModeActive()) {
      const res = await request('/auth/2fa/disable', {
        method: 'POST',
        body: JSON.stringify({ password, code: cleanCode }),
      });
      return { enabled: Boolean(res?.enabled) };
    }
    await delay(120);
    if (!mockTotpState.enabled) {
      throw new ApiError('Bảo mật 2 lớp (2FA) hiện chưa được bật.', 409);
    }
    const session = readMockSession();
    const record = mockUsers.get((session?.email || DEMO_CREDENTIALS.email).toLowerCase());
    if (record && record.password !== password) {
      throw new ApiError('Mật khẩu hiện tại không đúng.', 401);
    }
    const upper = cleanCode.toUpperCase();
    if (!/^\d{6}$/.test(cleanCode) && !mockTotpState.recoveryCodes.includes(upper)) {
      throw new ApiError('Mã TOTP hoặc mã dự phòng không hợp lệ.', 401);
    }
    mockTotpState.enabled = false;
    mockTotpState.secret = null;
    mockTotpState.recoveryCodes = [];
    pushAudit(`Phụ huynh (${mockStore.parentName})`, '2FA: Đang bật', '2FA: Đã tắt');
    return { enabled: false };
  },

  async exportReportPdf(childId, childSnapshot = null) {
    const child = childSnapshot || (isMockModeActive() ? findChild(childId) : null);
    if (!child) throw new ApiError('Chưa có dữ liệu báo cáo để xuất PDF.', 404);
    const lines = [
      'OpenGuardKid - Bao cao minh bach 7 ngay (NT2 & NT5)',
      `Ho so: ${child.name} (${child.id})`,
      `Tong so lan bi chan trong tuan: ${child.report.blockedCountWeek}`,
      '------------------------------------------------------------',
      'Thoi luong theo ngay:',
      ...child.report.dailyUsage.map((d) => `  ${d.day}: ${d.minutes} / ${d.limit} phut`),
      'Top Ten mien cap 2 (Chi luu ten mien goc - NT2):',
      ...child.report.topDomains.map(
        (dom) => `  - ${dom.domain} (${dom.minutes} ${dom.unit === 'queries' ? 'luot' : 'phut'})`
      ),
    ];
    triggerDownload(buildMinimalPdf(lines), `ogk-report-${child.id}.pdf`);
  },

  async deleteChildData(childId, deviceId) {
    if (!isMockModeActive()) {
      try {
        await request(`/reports/children/${encodeURIComponent(childId)}/data`, {
          method: 'DELETE',
        });
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          await request('/reports/retention/run', { method: 'POST' });
        } else {
          throw err;
        }
      }
      return { state: await hydrateDashboardStateReal() };
    }
    await delay(180);
    const { child } = findChildAndDevice(childId, deviceId);
    child.report = {
      blockedCountWeek: 0,
      dailyUsage: child.report.dailyUsage.map((d) => ({ ...d, minutes: 0 })),
      topApps: [],
      topDomains: [],
    };
    if (Array.isArray(mockStore.events)) {
      mockStore.events = mockStore.events.filter((e) => e.child_id !== child.id);
    }
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Dữ liệu hoạt động của ${child.name}`,
      'Đã xóa toàn bộ trên Server & xếp hàng xóa SQLite cache Agent'
    );
    return { state: cloneState() };
  },
};
