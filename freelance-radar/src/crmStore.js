const fs = require('fs');
const path = require('path');

const DATA_DIR = path.join(__dirname, '..', 'data');
const DATA_FILE = path.join(DATA_DIR, 'crm-data.json');

const DEFAULT_DATA = {
  profile: {
    name: '',
    niche: 'Web & Frontend Dev',
    portfolioUrl: '',
    sampleWork: '',
    starterRate: '$15/hr or $150/project',
  },
  applications: [],
};

function ensureStore() {
  if (!fs.existsSync(DATA_DIR)) {
    fs.mkdirSync(DATA_DIR, { recursive: true });
  }
  if (!fs.existsSync(DATA_FILE)) {
    fs.writeFileSync(DATA_FILE, JSON.stringify(DEFAULT_DATA, null, 2), 'utf8');
  }
}

function readStore() {
  ensureStore();
  try {
    const raw = fs.readFileSync(DATA_FILE, 'utf8');
    const parsed = JSON.parse(raw);
    return {
      profile: { ...DEFAULT_DATA.profile, ...(parsed.profile || {}) },
      applications: Array.isArray(parsed.applications) ? parsed.applications : [],
    };
  } catch {
    return { ...DEFAULT_DATA, applications: [] };
  }
}

function writeStore(data) {
  ensureStore();
  fs.writeFileSync(DATA_FILE, JSON.stringify(data, null, 2), 'utf8');
}

function getProfile() {
  return readStore().profile;
}

function saveProfile(updates = {}) {
  const store = readStore();
  store.profile = {
    name: String(updates.name ?? store.profile.name).trim(),
    niche: String(updates.niche ?? store.profile.niche).trim(),
    portfolioUrl: String(updates.portfolioUrl ?? store.profile.portfolioUrl).trim(),
    sampleWork: String(updates.sampleWork ?? store.profile.sampleWork).trim(),
    starterRate: String(updates.starterRate ?? store.profile.starterRate).trim(),
  };
  writeStore(store);
  return store.profile;
}

function listApplications() {
  const { applications } = readStore();
  const sorted = [...applications].sort(
    (a, b) => new Date(b.updatedAt || b.createdAt).getTime() - new Date(a.updatedAt || a.createdAt).getTime()
  );

  const counts = {
    saved: 0,
    applied: 0,
    replied: 0,
    won: 0,
    archived: 0,
  };
  let totalEarned = 0;

  for (const app of sorted) {
    if (Object.prototype.hasOwnProperty.call(counts, app.status)) {
      counts[app.status]++;
    }
    if (app.status === 'won' && Number(app.earnedAmount) > 0) {
      totalEarned += Number(app.earnedAmount);
    }
  }

  return {
    applications: sorted,
    summary: {
      total: sorted.length,
      counts,
      totalEarned,
    },
  };
}

function addApplication(input = {}) {
  const store = readStore();
  const now = new Date().toISOString();

  // Avoid duplicate live job IDs if already saved
  if (input.jobId) {
    const existing = store.applications.find((a) => a.jobId === input.jobId);
    if (existing) {
      return { application: existing, duplicate: true };
    }
  }

  const validStatuses = ['saved', 'applied', 'replied', 'won', 'archived'];
  const status = validStatuses.includes(input.status) ? input.status : 'saved';

  const newApp = {
    id: `app-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    jobId: input.jobId ? String(input.jobId) : null,
    title: String(input.title || 'Untitled Opportunity').trim(),
    company: String(input.company || 'Unknown Client').trim(),
    source: String(input.source || 'Manual Entry').trim(),
    url: String(input.url || '').trim(),
    budget: String(input.budget || '').trim(),
    status,
    followUpDate: String(input.followUpDate || '').trim(),
    notes: String(input.notes || '').trim(),
    pitchUsed: String(input.pitchUsed || '').trim(),
    earnedAmount: Number(input.earnedAmount) > 0 ? Number(input.earnedAmount) : 0,
    loggedToPcFund: Boolean(input.loggedToPcFund),
    createdAt: now,
    updatedAt: now,
  };

  store.applications.unshift(newApp);
  writeStore(store);
  return { application: newApp, duplicate: false };
}

function updateApplication(id, updates = {}) {
  const store = readStore();
  const idx = store.applications.findIndex((a) => a.id === id);
  if (idx === -1) return null;

  const current = store.applications[idx];
  const validStatuses = ['saved', 'applied', 'replied', 'won', 'archived'];

  const updated = {
    ...current,
    title: updates.title !== undefined ? String(updates.title).trim() : current.title,
    company: updates.company !== undefined ? String(updates.company).trim() : current.company,
    source: updates.source !== undefined ? String(updates.source).trim() : current.source,
    url: updates.url !== undefined ? String(updates.url).trim() : current.url,
    budget: updates.budget !== undefined ? String(updates.budget).trim() : current.budget,
    status: updates.status && validStatuses.includes(updates.status) ? updates.status : current.status,
    followUpDate: updates.followUpDate !== undefined ? String(updates.followUpDate).trim() : current.followUpDate,
    notes: updates.notes !== undefined ? String(updates.notes).trim() : current.notes,
    pitchUsed: updates.pitchUsed !== undefined ? String(updates.pitchUsed).trim() : current.pitchUsed,
    earnedAmount: updates.earnedAmount !== undefined ? Math.max(0, Number(updates.earnedAmount) || 0) : current.earnedAmount,
    loggedToPcFund: updates.loggedToPcFund !== undefined ? Boolean(updates.loggedToPcFund) : current.loggedToPcFund,
    updatedAt: new Date().toISOString(),
  };

  store.applications[idx] = updated;
  writeStore(store);
  return updated;
}

function deleteApplication(id) {
  const store = readStore();
  const before = store.applications.length;
  store.applications = store.applications.filter((a) => a.id !== id);
  if (store.applications.length === before) return false;
  writeStore(store);
  return true;
}

module.exports = {
  getProfile,
  saveProfile,
  listApplications,
  addApplication,
  updateApplication,
  deleteApplication,
};
