import { buildDefaultMatrix, INITIAL_MOCK_STATE } from '../mocks/mockData.js';

const USE_MOCK = (import.meta.env?.VITE_USE_MOCK ?? 'true') === 'true';
const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '');
const STATE_MUTATING_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

let unauthorizedHandler = null;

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
 * Lớp gọi API tập trung:
 * - Gửi kèm Cookie HttpOnly (credentials: 'include')
 * - Tự động gắn header X-CSRF-Token cho mọi request thay đổi dữ liệu
 * - Tự động thông báo khi phiên hết hạn (401)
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
    throw new ApiError('Không thể kết nối tới máy chủ OGK-Server. Vui lòng kiểm tra mạng hoặc trạng thái backend.', 0);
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
      !path.startsWith('/api/auth/me') &&
      !path.startsWith('/api/auth/login')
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

function delay(ms = 180) {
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
  if (/^https?:\/\//i.test(clean) || clean.includes('/')) {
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
// Auth & Session Helpers (Mock Mode + Real FastAPI)
// ---------------------------------------------------------------------------
export const DEMO_CREDENTIALS = {
  email: 'parent@openguardkid.local',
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

function readMockSession() {
  try {
    const raw = window.sessionStorage.getItem(MOCK_SESSION_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeMockSession(user) {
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
// Public API Methods
// ---------------------------------------------------------------------------

export const apiClient = {
  isMockMode: USE_MOCK,

  setUnauthorizedHandler(handler) {
    unauthorizedHandler = handler;
  },

  resetMockStore() {
    mockStore = structuredClone(INITIAL_MOCK_STATE);
    pendingPairingCodes.clear();
    failedLoginCount = 0;
    lockedUntilEpoch = 0;
    writeMockSession(null);
  },

  async getSession() {
    if (!USE_MOCK) {
      try {
        return await request('/api/auth/me');
      } catch (err) {
        if (err.status === 401 || err.status === 403) return null;
        throw err;
      }
    }
    await delay(80);
    const user = readMockSession();
    if (user?.fullName) {
      mockStore.parentName = user.fullName;
    }
    return user;
  },

  async login({ email, password, totpCode = '' }) {
    if (!USE_MOCK) {
      return request('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password, totpCode }),
      });
    }
    await delay(240);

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

    if (totpCode && !/^\d{6}$/.test(totpCode.trim())) {
      throw new ApiError('Mã xác thực 2 yếu tố (TOTP) phải gồm 6 chữ số.', 422);
    }

    failedLoginCount = 0;
    const sessionUser = {
      id: record.id,
      email: record.email,
      fullName: record.fullName,
      role: record.role,
    };
    mockStore.parentName = record.fullName;
    writeMockSession(sessionUser);
    pushAudit(`Phụ huynh (${record.fullName})`, 'Chưa đăng nhập', 'Đăng nhập phiên mới (12 giờ)');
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

    if (!USE_MOCK) {
      return request('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({ fullName, email, password, consentAccepted }),
      });
    }
    await delay(260);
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
    if (!USE_MOCK) {
      return request('/api/auth/logout', { method: 'POST' });
    }
    await delay(100);
    const current = readMockSession();
    if (current) {
      pushAudit(`Phụ huynh (${current.fullName})`, 'Phiên đang hoạt động', 'Đăng xuất & hủy phiên');
    }
    writeMockSession(null);
    return { ok: true };
  },

  async getDashboardState() {
    if (!USE_MOCK) {
      return request('/api/dashboard/state');
    }
    await delay(120);
    return cloneState();
  },

  async getDeviceStatus(childId, deviceId) {
    if (!USE_MOCK) {
      return request(`/api/devices/${encodeURIComponent(deviceId)}/status?child_id=${encodeURIComponent(childId)}`);
    }
    await delay(80);
    const { device } = findChildAndDevice(childId, deviceId);
    if (!device) return null;
    if (device.online) {
      device.lastSync = 'Vừa xong';
      device.lastSyncEpoch = Date.now();
    }
    return structuredClone(device);
  },

  async createChild({ name, age }) {
    const cleanName = String(name || '').trim();
    const numericAge = Number(age);
    if (cleanName.length < 2 || cleanName.length > 50) {
      throw new ApiError('Tên hồ sơ trẻ phải có từ 2 đến 50 ký tự.', 422);
    }
    if (!Number.isInteger(numericAge) || numericAge < 3 || numericAge > 17) {
      throw new ApiError('Độ tuổi của trẻ phải là số nguyên từ 3 đến 17 tuổi.', 422);
    }
    if (!USE_MOCK) {
      return request('/api/children', {
        method: 'POST',
        body: JSON.stringify({ name: cleanName, age: numericAge }),
      });
    }
    await delay(200);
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
    if (cleanName.length < 2 || cleanName.length > 50) {
      throw new ApiError('Tên hồ sơ trẻ phải có từ 2 đến 50 ký tự.', 422);
    }
    if (!Number.isInteger(numericAge) || numericAge < 3 || numericAge > 17) {
      throw new ApiError('Độ tuổi của trẻ phải là số nguyên từ 3 đến 17 tuổi.', 422);
    }
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}`, {
        method: 'PUT',
        body: JSON.stringify({ name: cleanName, age: numericAge }),
      });
    }
    await delay(180);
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
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}`, {
        method: 'DELETE',
      });
    }
    await delay(220);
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
    if (cleanName.length < 2 || cleanName.length > 40) {
      throw new ApiError('Tên thiết bị phải có từ 2 đến 40 ký tự.', 422);
    }
    if (!USE_MOCK) {
      return request(`/api/devices/${encodeURIComponent(deviceId)}`, {
        method: 'PATCH',
        body: JSON.stringify({ childId, name: cleanName }),
      });
    }
    await delay(160);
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
    if (!USE_MOCK) {
      return request(`/api/devices/${encodeURIComponent(deviceId)}?child_id=${encodeURIComponent(childId)}`, {
        method: 'DELETE',
      });
    }
    await delay(220);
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
    if (!USE_MOCK) {
      return request('/api/pairing/generate', {
        method: 'POST',
        body: JSON.stringify({ childId, deviceName }),
      });
    }
    await delay(180);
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
    if (!USE_MOCK) {
      return request('/api/pairing/verify', {
        method: 'POST',
        body: JSON.stringify({ childId, code: normalized }),
      });
    }
    await delay(220);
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
      lastSyncEpoch: Date.now(),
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
    if (!USE_MOCK) {
      return request(`/api/devices/${encodeURIComponent(deviceId)}/commands`, {
        method: 'POST',
        body: JSON.stringify({ childId, command, message }),
      });
    }
    await delay(260);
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
      pushEvent(child, device, 'locked', `Khóa khẩn: ${cleanMsg}`, 0);
    } else if (command === 'unlock') {
      device.isLocked = false;
      device.pausedUntil = null;
      device.lockMessage = '';
      device.lastSync = 'Vừa xong';
      feedbackTitle = `Đã mở khóa ${device.name}`;
      feedbackDetail = 'Thiết bị tiếp tục hoạt động bình thường theo lịch hiện tại.';
      pushAudit(`Phụ huynh (${mockStore.parentName})`, `${device.name}: Khóa/Tạm nghỉ`, `${device.name}: Mở khóa`);
      pushEvent(child, device, 'override_granted', 'Mở khóa thiết bị khẩn cấp', 0);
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
      pushEvent(child, device, 'override_granted', '+15 phút thưởng từ phụ huynh', 900);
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
      pushEvent(child, device, 'override_granted', `Tạm nghỉ 2 giờ đến ${untilStr}`, 7200);
    }

    return { feedbackTitle, feedbackDetail, state: cloneState() };
  },

  async respondToRequest(childId, requestId, action, parentReply = '') {
    if (!USE_MOCK) {
      return request(`/api/requests/${encodeURIComponent(requestId)}/${action}`, {
        method: 'POST',
        body: JSON.stringify({ childId, parentReply }),
      });
    }
    await delay(200);
    const { child, device } = findChildAndDevice(childId);
    const reqItem = child.requests.find((r) => r.id === requestId);
    if (!reqItem) {
      throw new ApiError('Không tìm thấy yêu cầu của trẻ.', 404);
    }
    const approved = action === 'approve';
    const reply =
      parentReply.trim() ||
      (approved ? 'Bố/Mẹ đồng ý nhé!' : 'Hết giờ rồi, để ngày mai con dùng tiếp nhé.');
    reqItem.status = approved ? 'approved' : 'rejected';
    reqItem.parentReply = reply;
    reqItem.resolvedAt = shortTime();

    if (approved && reqItem.type === 'extra_time') {
      child.dailyLimitMin += 15;
      child.bonusTodayMin += 15;
      pushEvent(child, device, 'override_granted', `Duyệt xin thêm giờ (${reqItem.requestedValue})`, 900);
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
      pushEvent(child, device, 'override_granted', `Mở tên miền ${reqItem.requestedValue}`, 0);
    }

    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Yêu cầu ${reqItem.requestedValue}: Chờ duyệt`,
      `${approved ? 'Đồng ý' : 'Từ chối'} (${reqItem.requestedValue}) · "${reply}"`
    );
    return { state: cloneState() };
  },

  async submitChildRequest(childId, reqType, requestedValue, reason) {
    if (!USE_MOCK) {
      return request('/api/child/requests', {
        method: 'POST',
        body: JSON.stringify({ childId, reqType, requestedValue, reason }),
      });
    }
    await delay(180);
    const { child, device } = findChildAndDevice(childId);
    child.requests.unshift({
      id: `req-${Date.now().toString(36)}`,
      type: reqType === 'extra_time' ? 'extra_time' : 'false_positive',
      requestedValue: requestedValue.trim(),
      reason: reason.trim(),
      createdAt: `${shortTime()} · Hôm nay`,
      status: 'pending',
      parentReply: '',
      resolvedAt: '',
    });
    pushEvent(child, device, 'unlock_request', `${requestedValue.trim()} — ${reason.trim()}`, 0);
    pushAudit(
      `Trẻ (${child.name})`,
      'Chưa có yêu cầu',
      `Gửi yêu cầu NT3: ${requestedValue.trim()} — "${reason.trim()}"`
    );
    return { state: cloneState() };
  },

  async saveScheduleQuotas(childId, deviceId, quotas) {
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/schedule/quotas`, {
        method: 'PUT',
        body: JSON.stringify({ deviceId, ...quotas }),
      });
    }
    await delay(220);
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

  async saveScheduleMatrix(childId, deviceId, matrix) {
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/schedule/matrix`, {
        method: 'PUT',
        body: JSON.stringify({ deviceId, matrix }),
      });
    }
    await delay(240);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const countSlots = (m) => m.reduce((acc, row) => acc + row.reduce((s, v) => s + (v ? 1 : 0), 0), 0);
    const oldSlots = countSlots(child.schedule.matrix);
    const newSlots = countSlots(matrix);
    child.schedule.matrix = structuredClone(matrix);
    const nextVer = bumpPolicy(child, device);

    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      `Ma trận 7×48: ${oldSlots} khung mở`,
      `Ma trận 7×48: ${newSlots} khung mở (v${nextVer})`
    );
    return { policyVersion: nextVer, totalSlots: newSlots, state: cloneState() };
  },

  async addApp(childId, deviceId, appPayload) {
    if (!/^[a-fA-F0-9]{64}$/.test(appPayload.sha256.trim())) {
      throw new ApiError('Mã băm SHA-256 phải gồm đúng 64 ký tự hex.', 422);
    }
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/apps`, {
        method: 'POST',
        body: JSON.stringify({ deviceId, ...appPayload }),
      });
    }
    await delay(200);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const newApp = {
      id: `app-${Date.now().toString(36)}`,
      name: appPayload.name.trim(),
      processName: appPayload.processName.trim(),
      sha256: appPayload.sha256.trim().toLowerCase(),
      group: appPayload.group,
      blocked: Boolean(appPayload.blocked),
    };
    child.apps.unshift(newApp);
    bumpPolicy(child, device);
    pushAudit(
      `Phụ huynh (${mockStore.parentName})`,
      'Chưa có trong danh sách',
      `Thêm ứng dụng ${newApp.name} (${newApp.processName}, SHA-256: ${newApp.sha256.slice(0, 10)}…)`
    );
    return { app: newApp, state: cloneState() };
  },

  async toggleApp(childId, deviceId, appId) {
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/apps/${encodeURIComponent(appId)}/toggle`, {
        method: 'POST',
        body: JSON.stringify({ deviceId }),
      });
    }
    await delay(140);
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

  async deleteApp(childId, deviceId, appId) {
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/apps/${encodeURIComponent(appId)}`, {
        method: 'DELETE',
        body: JSON.stringify({ deviceId }),
      });
    }
    await delay(140);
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
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/domains`, {
        method: 'POST',
        body: JSON.stringify({ deviceId, domain: cleanDomain, mode: targetMode, note }),
      });
    }
    await delay(160);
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
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/domains/${encodeURIComponent(domainId)}/toggle`, {
        method: 'POST',
        body: JSON.stringify({ deviceId }),
      });
    }
    await delay(140);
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
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/domains/${encodeURIComponent(domainId)}`, {
        method: 'DELETE',
        body: JSON.stringify({ deviceId }),
      });
    }
    await delay(140);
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

  async toggleWebCategory(childId, deviceId, categoryId) {
    if (!USE_MOCK) {
      return request(
        `/api/children/${encodeURIComponent(childId)}/web-categories/${encodeURIComponent(categoryId)}/toggle`,
        {
          method: 'POST',
          body: JSON.stringify({ deviceId }),
        }
      );
    }
    await delay(140);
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

  async toggleSafeSearch(childId, deviceId) {
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/safesearch/toggle`, {
        method: 'POST',
        body: JSON.stringify({ deviceId }),
      });
    }
    await delay(140);
    const { child, device } = findChildAndDevice(childId, deviceId);
    const oldState = child.safeSearchEnabled ? 'Bật' : 'Tắt';
    child.safeSearchEnabled = !child.safeSearchEnabled;
    const newState = child.safeSearchEnabled ? 'Bật' : 'Tắt';
    bumpPolicy(child, device);
    pushAudit(`Phụ huynh (${mockStore.parentName})`, `SafeSearch: ${oldState}`, `SafeSearch: ${newState}`);
    return { state: cloneState() };
  },

  async getPolicy(childId, deviceId) {
    if (!USE_MOCK) {
      return request(
        `/api/children/${encodeURIComponent(childId)}/policy${deviceId ? `?device_id=${encodeURIComponent(deviceId)}` : ''}`
      );
    }
    await delay(90);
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

  async getEvents({ childId, deviceId = '', type = 'all', limit = 50 } = {}) {
    if (!USE_MOCK) {
      const params = new URLSearchParams();
      if (childId) params.set('child_id', childId);
      if (deviceId) params.set('device_id', deviceId);
      if (type && type !== 'all') params.set('type', type);
      if (limit) params.set('limit', String(limit));
      return request(`/api/events?${params.toString()}`);
    }
    await delay(140);
    const all = Array.isArray(mockStore.events) ? mockStore.events : [];
    const filtered = all.filter((ev) => {
      if (childId && ev.child_id !== childId) return false;
      if (deviceId && ev.device_id !== deviceId && ev.device_id !== 'unpaired') return false;
      if (type && type !== 'all' && ev.type !== type) return false;
      return true;
    });
    return {
      events: structuredClone(filtered.slice(0, limit)),
      total: filtered.length,
    };
  },

  async exportReportCsv(childId) {
    if (!USE_MOCK) {
      const res = await request(`/api/reports/${encodeURIComponent(childId)}/export.csv`);
      const blob = await res.blob();
      triggerDownload(blob, `ogk-report-${childId}.csv`);
      return;
    }
    const { child } = findChildAndDevice(childId);
    const rows = [
      ['OpenGuardKid - Bao cao su dung minh bach (NT2)'],
      ['Ho so tre', child.name],
      [],
      ['Ngay', 'Thoi gian su dung (phut)', 'Han muc (phut)'],
      ...child.report.dailyUsage.map((d) => [d.day, d.minutes, d.limit]),
      [],
      ['Top Ung dung', 'Nhom', 'Phut'],
      ...child.report.topApps.map((a) => [a.name, a.group, a.minutes]),
      [],
      ['Top Ten mien cap 2 (NT2)', 'Nhom', 'Phut'],
      ...child.report.topDomains.map((dom) => [dom.domain, dom.category, dom.minutes]),
    ];
    const csv = '\uFEFF' + rows.map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n');
    triggerDownload(new Blob([csv], { type: 'text/csv;charset=utf-8' }), `ogk-report-${child.id}.csv`);
  },

  async exportReportPdf(childId) {
    if (!USE_MOCK) {
      const res = await request(`/api/reports/${encodeURIComponent(childId)}/export.pdf`);
      const blob = await res.blob();
      triggerDownload(blob, `ogk-report-${childId}.pdf`);
      return;
    }
    const { child } = findChildAndDevice(childId);
    const lines = [
      'OpenGuardKid - Bao cao minh bach 7 ngay (NT2 & NT5)',
      `Ho so: ${child.name} (${child.id})`,
      `Tong so lan bi chan trong tuan: ${child.report.blockedCountWeek}`,
      '------------------------------------------------------------',
      'Thoi luong theo ngay:',
      ...child.report.dailyUsage.map((d) => `  ${d.day}: ${d.minutes} / ${d.limit} phut`),
      'Top Ten mien cap 2 (Chi luu ten mien goc - NT2):',
      ...child.report.topDomains.map((dom) => `  - ${dom.domain} (${dom.minutes} phut)`),
    ];
    triggerDownload(buildMinimalPdf(lines), `ogk-report-${child.id}.pdf`);
  },

  async deleteChildData(childId, deviceId) {
    if (!USE_MOCK) {
      return request(`/api/children/${encodeURIComponent(childId)}/data`, {
        method: 'DELETE',
        body: JSON.stringify({ deviceId }),
      });
    }
    await delay(280);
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

