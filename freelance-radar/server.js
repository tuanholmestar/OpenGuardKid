const path = require('path');
const express = require('express');
const { fetchAllLiveJobs } = require('./src/jobSources');
const { enrichAndAnalyzeJobs } = require('./src/trendAnalyzer');
const { analyzeScamRisk } = require('./src/scamDetector');
const { NICHE_GUIDES, FIVE_MONTH_PLAN, ANTI_SCAM_CHECKLIST } = require('./src/roadmapData');
const crmStore = require('./src/crmStore');
const { generateTailoredPitches } = require('./src/pitchHelper');

const app = express();
const PORT = process.env.PORT || 3456;
const CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes

app.use(express.json({ limit: '1mb' }));
app.use(express.static(path.join(__dirname, 'public')));

let cache = {
  timestamp: 0,
  payload: null,
};

async function getJobData(forceRefresh = false) {
  const now = Date.now();
  if (!forceRefresh && cache.payload && now - cache.timestamp < CACHE_TTL_MS) {
    return { ...cache.payload, cached: true };
  }

  const raw = await fetchAllLiveJobs();
  const analyzed = enrichAndAnalyzeJobs(raw.jobs);

  const payload = {
    fetchedAt: raw.fetchedAt,
    sourceStatuses: raw.sourceStatuses,
    trends: analyzed.trends,
    jobs: analyzed.jobs,
  };

  cache = {
    timestamp: now,
    payload,
  };

  return { ...payload, cached: false };
}

app.get('/api/health', (_req, res) => {
  res.json({ ok: true, service: 'freelance-radar', time: new Date().toISOString() });
});

app.get('/api/jobs', async (req, res) => {
  try {
    const forceRefresh = req.query.refresh === '1' || req.query.refresh === 'true';
    const data = await getJobData(forceRefresh);

    let filtered = data.jobs;

    const { category, risk, source, beginnerOnly, q } = req.query;

    if (category && category !== 'all') {
      filtered = filtered.filter((j) => j.category === category);
    }
    if (risk && risk !== 'all') {
      filtered = filtered.filter((j) => j.scamReport.riskLevel === risk);
    }
    if (source && source !== 'all') {
      filtered = filtered.filter((j) => j.source === source);
    }
    if (beginnerOnly === '1' || beginnerOnly === 'true') {
      filtered = filtered.filter((j) => j.beginnerFriendly);
    }
    if (q && String(q).trim()) {
      const term = String(q).trim().toLowerCase();
      filtered = filtered.filter((j) => {
        const hay = `${j.title} ${j.company} ${j.description} ${(j.detectedSkills || []).join(' ')} ${j.category}`.toLowerCase();
        return hay.includes(term);
      });
    }

    res.json({
      fetchedAt: data.fetchedAt,
      cached: data.cached,
      sourceStatuses: data.sourceStatuses,
      trends: data.trends,
      totalMatched: filtered.length,
      jobs: filtered.slice(0, 120),
    });
  } catch (err) {
    console.error('Error in /api/jobs:', err);
    res.status(500).json({ error: 'Failed to load live job feeds', details: err.message });
  }
});

app.post('/api/scan', (req, res) => {
  const { title, description, company, salary, source } = req.body || {};
  if (!title && !description) {
    return res.status(400).json({ error: 'Please paste a job title or description to analyze.' });
  }
  const report = analyzeScamRisk({
    title: title || '',
    description: description || '',
    company: company || '',
    salary: salary || '',
    source: source || 'Manual Paste',
  });
  res.json(report);
});

app.get('/api/roadmap', (_req, res) => {
  res.json({
    niches: NICHE_GUIDES,
    plan: FIVE_MONTH_PLAN,
    antiScamChecklist: ANTI_SCAM_CHECKLIST,
  });
});

// Student Pitch Profile
app.get('/api/profile', (_req, res) => {
  res.json(crmStore.getProfile());
});

app.put('/api/profile', (req, res) => {
  const saved = crmStore.saveProfile(req.body || {});
  res.json(saved);
});

// Tailored Pitch / Proposal Helper
app.post('/api/pitch', (req, res) => {
  const { job, profile } = req.body || {};
  if (!job || (!job.title && !job.description)) {
    return res.status(400).json({ error: 'Job details are required to draft a pitch.' });
  }
  const storedProfile = crmStore.getProfile();
  const mergedProfile = { ...storedProfile, ...(profile || {}) };
  const result = generateTailoredPitches(job, mergedProfile);
  res.json(result);
});

// Applications CRM (persisted in data/crm-data.json)
app.get('/api/applications', (_req, res) => {
  res.json(crmStore.listApplications());
});

app.post('/api/applications', (req, res) => {
  const body = req.body || {};
  if (!body.title) {
    return res.status(400).json({ error: 'Job title is required.' });
  }
  const result = crmStore.addApplication(body);
  res.status(result.duplicate ? 200 : 201).json(result);
});

app.patch('/api/applications/:id', (req, res) => {
  const updated = crmStore.updateApplication(req.params.id, req.body || {});
  if (!updated) {
    return res.status(404).json({ error: 'Application not found.' });
  }
  res.json(updated);
});

app.delete('/api/applications/:id', (req, res) => {
  const deleted = crmStore.deleteApplication(req.params.id);
  if (!deleted) {
    return res.status(404).json({ error: 'Application not found.' });
  }
  res.json({ ok: true });
});

app.listen(PORT, () => {
  console.log(`Freelance Radar running at http://localhost:${PORT}`);
});
