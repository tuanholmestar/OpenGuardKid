// State
let allJobsData = null;
let roadmapData = null;
let crmState = { applications: [], summary: { total: 0, counts: {}, totalEarned: 0 } };
let crmFilter = 'all';
let pitchContext = { job: null, variants: [], activeVariantId: 'short_dm' };
let lastScanJob = null;

const STORAGE_KEYS = {
  checklist: 'freelanceRadar.checklist.v1',
  examMode: 'freelanceRadar.examMode.v1',
  pcFund: 'freelanceRadar.pcFund.v1',
};

function escapeHtml(str = '') {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatRelativeTime(iso) {
  const diffMs = Date.now() - new Date(iso).getTime();
  const mins = Math.max(1, Math.floor(diffMs / 60000));
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

// Tabs
function switchTab(tabName) {
  document.querySelectorAll('.tab').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.tab === tabName);
  });
  document.querySelectorAll('.tab-panel').forEach((panel) => {
    panel.classList.toggle('active', panel.id === `tab-${tabName}`);
  });
}

document.querySelectorAll('.tab').forEach((btn) => {
  btn.addEventListener('click', () => switchTab(btn.dataset.tab));
});

document.querySelectorAll('[data-jump]').forEach((btn) => {
  btn.addEventListener('click', () => switchTab(btn.dataset.jump));
});

// ========================
// TAB 1: LIVE JOBS & TRENDS
// ========================
async function loadLiveJobs(forceRefresh = false) {
  const refreshBtn = document.getElementById('refresh-btn');
  const lastUpdated = document.getElementById('last-updated');
  refreshBtn.disabled = true;
  refreshBtn.textContent = 'Fetching Live Feeds...';

  try {
    const params = new URLSearchParams();
    if (forceRefresh) params.set('refresh', '1');
    const q = document.getElementById('filter-q').value.trim();
    const category = document.getElementById('filter-category').value;
    const source = document.getElementById('filter-source').value;
    const risk = document.getElementById('filter-risk').value;
    const beginnerOnly = document.getElementById('filter-beginner').checked;

    if (q) params.set('q', q);
    if (category && category !== 'all') params.set('category', category);
    if (source && source !== 'all') params.set('source', source);
    if (risk && risk !== 'all') params.set('risk', risk);
    if (beginnerOnly) params.set('beginnerOnly', '1');

    const res = await fetch(`/api/jobs?${params.toString()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    allJobsData = data;

    lastUpdated.textContent = `Last updated: ${new Date(data.fetchedAt).toLocaleTimeString()} ${data.cached ? '(cached 5m)' : '(fresh live fetch)'}`;
    renderSourceStatuses(data.sourceStatuses);
    renderTrends(data.trends);
    populateFilterDropdowns(data.trends);
    renderJobs(data.jobs, data.totalMatched);
  } catch (err) {
    lastUpdated.textContent = `Failed to load live feeds: ${err.message}`;
    document.getElementById('job-list').innerHTML = `<div class="card"><p class="accent-red">Could not connect to backend API (${escapeHtml(err.message)}).</p></div>`;
  } finally {
    refreshBtn.disabled = false;
    refreshBtn.textContent = 'Refresh Live Feeds';
  }
}

function renderSourceStatuses(statuses = []) {
  const strip = document.getElementById('source-strip');
  strip.innerHTML = statuses
    .map((s) => {
      const cls = s.status === 'live' ? 'live' : 'unavailable';
      const text = s.status === 'live' ? `${s.name}: ${s.count} live` : `${s.name}: unavailable (${s.error})`;
      return `<span class="pill ${cls}">${escapeHtml(text)}</span>`;
    })
    .join('');
}

function renderTrends(trends) {
  document.getElementById('kpi-total').textContent = trends.totalJobs;
  document.getElementById('kpi-beginner').textContent = trends.beginnerFriendlyCount;
  document.getElementById('kpi-budget').textContent = trends.withBudgetCount;
  document.getElementById('kpi-flagged').textContent =
    (trends.riskBreakdown.medium || 0) + (trends.riskBreakdown.high || 0);

  const catEl = document.getElementById('category-bars');
  if (!trends.topCategories.length) {
    catEl.innerHTML = '<p class="muted">No live listings loaded yet. Check your internet connection and refresh.</p>';
  } else {
    const maxCat = Math.max(...trends.topCategories.map((c) => c.count), 1);
    catEl.innerHTML = trends.topCategories
      .map(
        (c) => `
        <div class="bar-row">
          <div class="bar-meta">
            <span>${escapeHtml(c.name)}</span>
            <strong>${c.count} (${c.percent}%)</strong>
          </div>
          <div class="bar-track">
            <div class="bar-fill" style="width: ${Math.max(4, Math.round((c.count / maxCat) * 100))}%"></div>
          </div>
        </div>`
      )
      .join('');
  }

  const skillEl = document.getElementById('skill-bars');
  if (!trends.topSkills.length) {
    skillEl.innerHTML = '<p class="muted">No skill mentions extracted yet.</p>';
  } else {
    const maxSkill = Math.max(...trends.topSkills.map((s) => s.count), 1);
    skillEl.innerHTML = trends.topSkills
      .map(
        (s) => `
        <div class="bar-row">
          <div class="bar-meta">
            <span>${escapeHtml(s.name)}</span>
            <strong>${s.count} posts</strong>
          </div>
          <div class="bar-track">
            <div class="bar-fill skill" style="width: ${Math.max(4, Math.round((s.count / maxSkill) * 100))}%"></div>
          </div>
        </div>`
      )
      .join('');
  }
}

function populateFilterDropdowns(trends) {
  const catSel = document.getElementById('filter-category');
  const prevCat = catSel.value;
  catSel.innerHTML =
    '<option value="all">All Categories</option>' +
    trends.topCategories
      .map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)} (${c.count})</option>`)
      .join('');
  if ([...catSel.options].some((o) => o.value === prevCat)) catSel.value = prevCat;

  const srcSel = document.getElementById('filter-source');
  const prevSrc = srcSel.value;
  srcSel.innerHTML =
    '<option value="all">All Sources</option>' +
    trends.bySource
      .map((s) => `<option value="${escapeHtml(s.name)}">${escapeHtml(s.name)} (${s.count})</option>`)
      .join('');
  if ([...srcSel.options].some((o) => o.value === prevSrc)) srcSel.value = prevSrc;
}

function isJobSavedInCrm(jobId) {
  return crmState.applications.some((a) => a.jobId === jobId);
}

function renderJobs(jobs, totalMatched) {
  document.getElementById('matched-count').textContent = totalMatched;
  const container = document.getElementById('job-list');

  if (!jobs.length) {
    container.innerHTML =
      '<div class="card"><p class="muted">No listings match your current filters. Try clearing filters or refreshing live feeds.</p></div>';
    return;
  }

  container.innerHTML = jobs
    .map((job) => {
      const r = job.scamReport;
      const trustClass = `trust-${r.riskLevel}`;
      const saved = isJobSavedInCrm(job.id);
      const flagsHtml = r.redFlags.length
        ? r.redFlags
            .map(
              (f) =>
                `<li class="flag-item ${f.severity}"><strong>${escapeHtml(f.label)}</strong> (${f.severity}) — ${escapeHtml(f.explanation)}</li>`
            )
            .join('')
        : '<li class="flag-item positive">No scam red flags detected in this listing.</li>';

      const positivesHtml = r.positiveSignals
        .map((p) => `<li class="flag-item positive">+${p.bonus} ${escapeHtml(p.label)}</li>`)
        .join('');

      return `
        <article class="job-card">
          <div class="job-top">
            <div>
              <h4 class="job-title">
                <a href="${escapeHtml(job.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(job.title)}</a>
              </h4>
              <div class="job-meta">
                <span><strong>${escapeHtml(job.company)}</strong></span>
                <span>• ${escapeHtml(job.source)}</span>
                <span>• ${escapeHtml(job.location)}</span>
                ${job.salary ? `<span>• <strong class="accent-green">${escapeHtml(job.salary)}</strong></span>` : ''}
                <span>• ${formatRelativeTime(job.postedAt)}</span>
              </div>
            </div>
            <span class="trust-pill ${trustClass}">Trust ${r.trustScore}/100 • ${escapeHtml(r.verdict)}</span>
          </div>

          <p class="job-desc">${escapeHtml(job.description.slice(0, 260))}${job.description.length > 260 ? '...' : ''}</p>

          <div class="job-tags">
            <span class="tag">${escapeHtml(job.category)}</span>
            ${job.beginnerFriendly ? '<span class="tag beginner">Student / Beginner Friendly</span>' : ''}
            ${(job.detectedSkills || []).map((s) => `<span class="tag">${escapeHtml(s)}</span>`).join('')}
          </div>

          <div class="job-actions">
            <button type="button" class="btn btn-sm btn-primary" data-pitch-job="${escapeHtml(job.id)}">Draft Pitch</button>
            <button type="button" class="btn btn-sm ${saved ? 'btn-success' : ''}" data-save-job="${escapeHtml(job.id)}">
              ${saved ? 'Saved in Tracker ✓' : '+ Save to Tracker'}
            </button>
            <a class="btn btn-sm" href="${escapeHtml(job.url)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">Open Post ↗</a>
          </div>

          <details class="job-details">
            <summary>Inspect Trust Breakdown & Safety Advice</summary>
            <p class="muted" style="margin: 8px 0;">${escapeHtml(r.recommendation)}</p>
            <ul class="flag-list">${flagsHtml}${positivesHtml}</ul>
          </details>
        </article>
      `;
    })
    .join('');

  container.querySelectorAll('[data-pitch-job]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const job = (allJobsData?.jobs || []).find((j) => j.id === btn.dataset.pitchJob);
      if (job) openPitchModal(job);
    });
  });

  container.querySelectorAll('[data-save-job]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const job = (allJobsData?.jobs || []).find((j) => j.id === btn.dataset.saveJob);
      if (!job) return;
      await saveJobToCrm(job, 'saved');
      btn.textContent = 'Saved in Tracker ✓';
      btn.classList.add('btn-success');
    });
  });
}

// Filter listeners
['filter-category', 'filter-source', 'filter-risk', 'filter-beginner'].forEach((id) => {
  document.getElementById(id).addEventListener('change', () => loadLiveJobs(false));
});

let searchTimer = null;
document.getElementById('filter-q').addEventListener('input', () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadLiveJobs(false), 250);
});

document.getElementById('refresh-btn').addEventListener('click', () => loadLiveJobs(true));

// ========================
// TAB 2: SCAM SCANNER
// ========================
const SCAN_EXAMPLES = {
  legit: {
    title: 'Freelance Frontend Developer for 3-Page SaaS Landing Site',
    source: 'Reddit',
    company: 'Northstar Analytics',
    salary: '$350 fixed (50% upfront)',
    desc: 'We are looking for a junior/mid freelance web developer to build a responsive 3-page marketing site from our Figma file using HTML/Tailwind or Next.js. Timeline is 10 days. Please share your GitHub or portfolio link and we will schedule a short call. Payment via Wise or Upwork milestone.',
  },
  scam: {
    title: 'URGENTLY HIRING! Remote Data Entry — $450/DAY NO EXPERIENCE NEEDED!!!',
    source: 'Facebook Group',
    company: 'Global Online Tasks',
    salary: '$450/day',
    desc: 'Anyone can do this from your phone! Earn $450 daily liking videos and rating products. Only 3 spots left — message me on Telegram @fast_hr_tasks immediately! Small refundable registration fee or USDT deposit required to unlock your commission withdrawals. 100% legit not a scam!',
  },
  unpaid: {
    title: 'Need Video Editor — DM for details',
    source: 'Discord',
    company: '',
    salary: '',
    desc: 'Urgently hiring an editor. Comment "interested" for details. Before we hire you, you must complete an unpaid test project editing a full 12-minute YouTube video to prove yourself first. Revenue share only for the first month.',
  },
};

function fillScanExample(key) {
  const ex = SCAN_EXAMPLES[key];
  document.getElementById('scan-title').value = ex.title;
  document.getElementById('scan-source').value = ex.source;
  document.getElementById('scan-company').value = ex.company;
  document.getElementById('scan-salary').value = ex.salary;
  document.getElementById('scan-desc').value = ex.desc;
  runManualScan();
}

document.getElementById('ex-legit').addEventListener('click', () => fillScanExample('legit'));
document.getElementById('ex-scam').addEventListener('click', () => fillScanExample('scam'));
document.getElementById('ex-unpaid').addEventListener('click', () => fillScanExample('unpaid'));

document.getElementById('scan-clear').addEventListener('click', () => {
  document.getElementById('scan-form').reset();
  lastScanJob = null;
  document.getElementById('scan-result-body').innerHTML =
    '<p class="muted">Paste a job post on the left and click <strong>Analyze Trust & Red Flags</strong>.</p>';
});

async function runManualScan(e) {
  if (e) e.preventDefault();
  const payload = {
    title: document.getElementById('scan-title').value.trim(),
    source: document.getElementById('scan-source').value,
    company: document.getElementById('scan-company').value.trim(),
    salary: document.getElementById('scan-salary').value.trim(),
    description: document.getElementById('scan-desc').value.trim(),
  };

  if (!payload.title && !payload.description) {
    document.getElementById('scan-result-body').innerHTML =
      '<p class="accent-amber">Please enter a job title or paste the job description first.</p>';
    return;
  }

  const res = await fetch('/api/scan', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const report = await res.json();
  lastScanJob = { ...payload, scamReport: report };

  const redFlagsHtml = report.redFlags.length
    ? report.redFlags
        .map(
          (f) => `
          <li class="flag-item ${f.severity}">
            <strong>${escapeHtml(f.label)}</strong> <span class="badge">${escapeHtml(f.severity)} (-${f.penalty})</span>
            <div style="margin-top:4px;">${escapeHtml(f.explanation)}</div>
            ${f.matchedSnippet ? `<div class="muted">Matched: <code>${escapeHtml(f.matchedSnippet)}</code></div>` : ''}
          </li>`
        )
        .join('')
    : '<li class="flag-item positive">No known scam patterns detected.</li>';

  const posHtml = report.positiveSignals.length
    ? report.positiveSignals
        .map((p) => `<li class="flag-item positive"><strong>+${p.bonus}</strong> ${escapeHtml(p.label)}</li>`)
        .join('')
    : '<li class="flag-item low">No strong verification signals found (named company, clear budget, or portfolio process).</li>';

  const actionButtons =
    report.riskLevel === 'high'
      ? '<div class="job-actions" style="margin-top:12px;"><span class="muted">High-risk post — best to skip this one.</span></div>'
      : `<div class="job-actions" style="margin-top:12px;">
           <button type="button" id="scan-draft-pitch-btn" class="btn btn-sm btn-primary">Draft Safe Pitch / Clarifying Questions</button>
           <button type="button" id="scan-save-crm-btn" class="btn btn-sm">+ Save to Tracker</button>
         </div>`;

  document.getElementById('scan-result-body').innerHTML = `
    <div class="score-box ${report.riskLevel}">
      <div class="score-circle">${report.trustScore}</div>
      <div>
        <strong style="font-size:16px;">${escapeHtml(report.verdict)}</strong>
        <p style="margin:4px 0 0; font-size:13.5px;">${escapeHtml(report.recommendation)}</p>
      </div>
    </div>
    ${actionButtons}

    <h4 style="margin:14px 0 6px;">Detected Red Flags (${report.redFlags.length})</h4>
    <ul class="flag-list">${redFlagsHtml}</ul>

    <h4 style="margin:14px 0 6px;">Positive Trust Signals (${report.positiveSignals.length})</h4>
    <ul class="flag-list">${posHtml}</ul>
  `;

  const draftBtn = document.getElementById('scan-draft-pitch-btn');
  if (draftBtn) {
    draftBtn.addEventListener('click', () => openPitchModal(lastScanJob));
  }
  const saveBtn = document.getElementById('scan-save-crm-btn');
  if (saveBtn) {
    saveBtn.addEventListener('click', async () => {
      await saveJobToCrm(lastScanJob, 'saved');
      saveBtn.textContent = 'Saved in Tracker ✓';
      saveBtn.classList.add('btn-success');
    });
  }
}

document.getElementById('scan-form').addEventListener('submit', runManualScan);

// ========================
// TAILORED PITCH HELPER MODAL
// ========================
async function loadProfileIntoModal() {
  const res = await fetch('/api/profile');
  const p = await res.json();
  document.getElementById('prof-name').value = p.name || '';
  document.getElementById('prof-niche').value = p.niche || '';
  document.getElementById('prof-portfolio').value = p.portfolioUrl || '';
  document.getElementById('prof-rate').value = p.starterRate || '';
  document.getElementById('prof-sample').value = p.sampleWork || '';
  return p;
}

async function openPitchModal(job) {
  pitchContext.job = job;
  document.getElementById('pitch-feedback').textContent = '';
  document.getElementById('pitch-job-subtitle').textContent = `${job.title || 'Job Opportunity'} • ${job.source || 'External'}`;
  document.getElementById('pitch-modal').classList.remove('hidden');

  await loadProfileIntoModal();
  await generatePitchesForCurrentJob();
}

async function generatePitchesForCurrentJob() {
  const profileOverride = {
    name: document.getElementById('prof-name').value.trim(),
    niche: document.getElementById('prof-niche').value.trim(),
    portfolioUrl: document.getElementById('prof-portfolio').value.trim(),
    starterRate: document.getElementById('prof-rate').value.trim(),
    sampleWork: document.getElementById('prof-sample').value.trim(),
  };

  const res = await fetch('/api/pitch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ job: pitchContext.job, profile: profileOverride }),
  });
  const data = await res.json();
  pitchContext.variants = data.variants || [];

  // Default to clarify tab if post had caution/high risk
  const risk = data.scamReport?.riskLevel || 'low';
  if (risk !== 'low' && pitchContext.variants.some((v) => v.id === 'clarify')) {
    pitchContext.activeVariantId = 'clarify';
  } else if (!pitchContext.variants.some((v) => v.id === pitchContext.activeVariantId)) {
    pitchContext.activeVariantId = pitchContext.variants[0]?.id || 'short_dm';
  }

  const guidanceEl = document.getElementById('pitch-guidance-banner');
  guidanceEl.className = `pitch-guidance ${risk === 'low' ? '' : 'warn'}`;
  guidanceEl.innerHTML = `
    <div><strong>Typical Starter Rate:</strong> ${escapeHtml(data.guidance?.starterRange || '')}</div>
    <div><strong>Payment Safety Tip:</strong> ${escapeHtml(data.guidance?.milestoneTip || '')}</div>
    ${risk !== 'low' ? `<div style="margin-top:4px;"><strong>Trust Caution (${data.scamReport.trustScore}/100):</strong> ${escapeHtml(data.scamReport.recommendation)}</div>` : ''}
  `;

  renderPitchVariants();
}

function renderPitchVariants() {
  const tabsEl = document.getElementById('pitch-variant-tabs');
  tabsEl.innerHTML = pitchContext.variants
    .map(
      (v) =>
        `<button type="button" class="btn btn-sm ${v.id === pitchContext.activeVariantId ? 'active-variant' : ''}" data-variant="${escapeHtml(v.id)}">${escapeHtml(v.label)}</button>`
    )
    .join('');

  tabsEl.querySelectorAll('[data-variant]').forEach((btn) => {
    btn.addEventListener('click', () => {
      pitchContext.activeVariantId = btn.dataset.variant;
      renderPitchVariants();
    });
  });

  const active = pitchContext.variants.find((v) => v.id === pitchContext.activeVariantId) || pitchContext.variants[0];
  document.getElementById('pitch-variant-hint').textContent = active ? `Best for: ${active.bestFor}` : '';
  document.getElementById('pitch-editor').value = active ? active.text : '';
}

document.getElementById('close-pitch-modal').addEventListener('click', () => {
  document.getElementById('pitch-modal').classList.add('hidden');
});

document.getElementById('pitch-modal').addEventListener('click', (e) => {
  if (e.target.id === 'pitch-modal') {
    document.getElementById('pitch-modal').classList.add('hidden');
  }
});

document.getElementById('save-profile-btn').addEventListener('click', async () => {
  const payload = {
    name: document.getElementById('prof-name').value.trim(),
    niche: document.getElementById('prof-niche').value.trim(),
    portfolioUrl: document.getElementById('prof-portfolio').value.trim(),
    starterRate: document.getElementById('prof-rate').value.trim(),
    sampleWork: document.getElementById('prof-sample').value.trim(),
  };
  await fetch('/api/profile', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  await generatePitchesForCurrentJob();
  document.getElementById('pitch-feedback').textContent = 'Profile saved & pitch updated!';
});

document.getElementById('copy-pitch-btn').addEventListener('click', async () => {
  const text = document.getElementById('pitch-editor').value;
  try {
    await navigator.clipboard.writeText(text);
    document.getElementById('pitch-feedback').textContent = 'Copied to clipboard!';
  } catch {
    document.getElementById('pitch-editor').select();
    document.execCommand('copy');
    document.getElementById('pitch-feedback').textContent = 'Copied!';
  }
});

document.getElementById('save-applied-btn').addEventListener('click', async () => {
  if (!pitchContext.job) return;
  const pitchUsed = document.getElementById('pitch-editor').value.trim();
  const job = pitchContext.job;

  // If already in CRM, update to applied; otherwise create new applied entry
  const existing = job.id ? crmState.applications.find((a) => a.jobId === job.id || a.id === job.id) : null;
  if (existing) {
    await fetch(`/api/applications/${encodeURIComponent(existing.id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: 'applied', pitchUsed }),
    });
    await loadCrmApplications();
  } else {
    await saveJobToCrm(job, 'applied', pitchUsed);
  }
  document.getElementById('pitch-feedback').textContent = 'Saved as Applied in My Applications!';
});

// ========================
// TAB 3: APPLICATIONS CRM
// ========================
async function loadCrmApplications() {
  const res = await fetch('/api/applications');
  crmState = await res.json();
  renderCrm();
}

async function saveJobToCrm(job, status = 'saved', pitchUsed = '') {
  const res = await fetch('/api/applications', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      jobId: job.id || null,
      title: job.title || 'Untitled Opportunity',
      company: job.company || 'Unknown Client',
      source: job.source || 'Manual',
      url: job.url || '',
      budget: job.salary || job.budget || '',
      status,
      pitchUsed,
    }),
  });
  await res.json();
  await loadCrmApplications();
}

function renderCrm() {
  const s = crmState.summary;
  const activeCount = (s.counts.saved || 0) + (s.counts.applied || 0) + (s.counts.replied || 0);
  document.getElementById('crm-tab-badge').textContent = activeCount;
  document.getElementById('crm-cnt-saved').textContent = s.counts.saved || 0;
  document.getElementById('crm-cnt-applied').textContent = s.counts.applied || 0;
  document.getElementById('crm-cnt-replied').textContent = s.counts.replied || 0;
  document.getElementById('crm-cnt-won').textContent = s.counts.won || 0;
  document.getElementById('crm-total-earned').textContent = `$${(s.totalEarned || 0).toLocaleString()}`;

  const listEl = document.getElementById('crm-list');
  const rows =
    crmFilter === 'all'
      ? crmState.applications
      : crmState.applications.filter((a) => a.status === crmFilter);

  if (!rows.length) {
    listEl.innerHTML =
      '<div class="card"><p class="muted">No applications in this view yet. Save jobs from <strong>Live Trends & Jobs</strong> or click <strong>+ Add External Job</strong> above.</p></div>';
    return;
  }

  listEl.innerHTML = rows
    .map(
      (app) => `
      <article class="crm-card" data-crm-id="${escapeHtml(app.id)}">
        <div class="job-top">
          <div>
            <h4 class="job-title">
              ${app.url ? `<a href="${escapeHtml(app.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(app.title)} ↗</a>` : escapeHtml(app.title)}
            </h4>
            <div class="job-meta">
              <span><strong>${escapeHtml(app.company)}</strong></span>
              <span>• ${escapeHtml(app.source)}</span>
              ${app.budget ? `<span>• ${escapeHtml(app.budget)}</span>` : ''}
              <span>• Updated ${formatRelativeTime(app.updatedAt || app.createdAt)}</span>
            </div>
          </div>
          <span class="badge">${escapeHtml(app.status.toUpperCase())}</span>
        </div>

        <div class="crm-fields">
          <div class="form-group">
            <label>Stage</label>
            <select data-crm-field="status">
              <option value="saved" ${app.status === 'saved' ? 'selected' : ''}>Saved</option>
              <option value="applied" ${app.status === 'applied' ? 'selected' : ''}>Applied</option>
              <option value="replied" ${app.status === 'replied' ? 'selected' : ''}>Replied</option>
              <option value="won" ${app.status === 'won' ? 'selected' : ''}>Won / Paid</option>
              <option value="archived" ${app.status === 'archived' ? 'selected' : ''}>Archived</option>
            </select>
          </div>
          <div class="form-group">
            <label>Follow-Up Date</label>
            <input type="date" data-crm-field="followUpDate" value="${escapeHtml(app.followUpDate || '')}" />
          </div>
          <div class="form-group">
            <label>Earned ($)</label>
            <input type="number" min="0" step="5" data-crm-field="earnedAmount" value="${Number(app.earnedAmount || 0)}" />
          </div>
          <div class="form-group">
            <label>Notes</label>
            <input type="text" data-crm-field="notes" placeholder="Client feedback, next step..." value="${escapeHtml(app.notes || '')}" />
          </div>
        </div>

        ${app.pitchUsed ? `<details class="job-details"><summary>View Pitch Sent</summary><pre style="white-space:pre-wrap;font-family:inherit;margin:8px 0 0;color:#cad5f0;">${escapeHtml(app.pitchUsed)}</pre></details>` : ''}

        <div class="crm-card-footer">
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button type="button" class="btn btn-sm btn-primary" data-crm-save>Save Changes</button>
            <button type="button" class="btn btn-sm" data-crm-pitch>Draft Pitch</button>
            ${app.status === 'won' && Number(app.earnedAmount) > 0 && !app.loggedToPcFund ? '<button type="button" class="btn btn-sm btn-success" data-crm-pc>Log $' + Number(app.earnedAmount) + ' to PC Fund</button>' : ''}
            ${app.loggedToPcFund ? '<span class="pill live">Logged to PC Fund ✓</span>' : ''}
          </div>
          <button type="button" class="btn btn-sm" data-crm-delete>Delete</button>
        </div>
      </article>
    `
    )
    .join('');

  listEl.querySelectorAll('.crm-card').forEach((card) => {
    const id = card.dataset.crmId;
    const appObj = crmState.applications.find((a) => a.id === id);

    const saveUpdates = async () => {
      const updates = {
        status: card.querySelector('[data-crm-field="status"]').value,
        followUpDate: card.querySelector('[data-crm-field="followUpDate"]').value,
        earnedAmount: Number(card.querySelector('[data-crm-field="earnedAmount"]').value) || 0,
        notes: card.querySelector('[data-crm-field="notes"]').value,
      };
      await fetch(`/api/applications/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updates),
      });
      await loadCrmApplications();
    };

    card.querySelector('[data-crm-save]').addEventListener('click', saveUpdates);
    card.querySelector('[data-crm-field="status"]').addEventListener('change', saveUpdates);

    card.querySelector('[data-crm-pitch]').addEventListener('click', () => {
      if (appObj) openPitchModal(appObj);
    });

    const pcBtn = card.querySelector('[data-crm-pc]');
    if (pcBtn) {
      pcBtn.addEventListener('click', async () => {
        const amt = Number(card.querySelector('[data-crm-field="earnedAmount"]').value) || 0;
        if (amt <= 0) return;
        addPcFundEntry(amt, `${appObj.title} (${appObj.company})`);
        await fetch(`/api/applications/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ loggedToPcFund: true, earnedAmount: amt }),
        });
        await loadCrmApplications();
      });
    }

    card.querySelector('[data-crm-delete]').addEventListener('click', async () => {
      await fetch(`/api/applications/${encodeURIComponent(id)}`, { method: 'DELETE' });
      await loadCrmApplications();
    });
  });
}

document.querySelectorAll('[data-crm-filter]').forEach((btn) => {
  btn.addEventListener('click', () => {
    crmFilter = btn.dataset.crmFilter;
    document.querySelectorAll('[data-crm-filter]').forEach((b) => {
      b.classList.toggle('active-filter', b.dataset.crmFilter === crmFilter);
    });
    renderCrm();
  });
});

document.getElementById('toggle-manual-crm-btn').addEventListener('click', () => {
  document.getElementById('manual-crm-card').classList.toggle('hidden');
});

document.getElementById('close-manual-crm-btn').addEventListener('click', () => {
  document.getElementById('manual-crm-card').classList.add('hidden');
});

document.getElementById('manual-crm-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  await fetch('/api/applications', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      title: document.getElementById('crm-new-title').value.trim(),
      company: document.getElementById('crm-new-company').value.trim(),
      source: document.getElementById('crm-new-source').value.trim(),
      budget: document.getElementById('crm-new-budget').value.trim(),
      status: document.getElementById('crm-new-status').value,
      url: document.getElementById('crm-new-url').value.trim(),
      followUpDate: document.getElementById('crm-new-followup').value,
      notes: document.getElementById('crm-new-notes').value.trim(),
    }),
  });
  e.target.reset();
  document.getElementById('manual-crm-card').classList.add('hidden');
  await loadCrmApplications();
});

// ========================
// TAB 4: ROADMAP & PC FUND
// ========================
async function loadRoadmap() {
  const res = await fetch('/api/roadmap');
  roadmapData = await res.json();

  document.getElementById('anti-scam-list').innerHTML = roadmapData.antiScamChecklist
    .map((rule) => `<li>${escapeHtml(rule)}</li>`)
    .join('');

  document.getElementById('niche-grid').innerHTML = roadmapData.niches
    .map(
      (n) => `
      <div class="niche-card">
        <h4>${escapeHtml(n.name)}</h4>
        <div class="job-tags">
          <span class="tag beginner">${escapeHtml(n.timeToFirstDollar)}</span>
          <span class="tag">${escapeHtml(n.starterRate)}</span>
        </div>
        <p class="muted" style="margin:0;">${escapeHtml(n.whyItWorks)}</p>
        <strong style="font-size:12.5px; margin-top:6px;">Core Skills:</strong>
        <ul>${n.coreStack.map((s) => `<li>${escapeHtml(s)}</li>`).join('')}</ul>
        <strong style="font-size:12.5px;">3 Portfolio Ideas:</strong>
        <ul>${n.starterPortfolio.map((p) => `<li>${escapeHtml(p)}</li>`).join('')}</ul>
      </div>`
    )
    .join('');

  renderChecklist();
}

function getCheckedMap() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEYS.checklist) || '{}');
  } catch {
    return {};
  }
}

function renderChecklist() {
  if (!roadmapData) return;
  const checked = getCheckedMap();
  document.getElementById('roadmap-list').innerHTML = roadmapData.plan
    .map(
      (m) => `
      <div class="month-card">
        <div class="month-head">
          <h4>${escapeHtml(m.month)} — ${escapeHtml(m.title)}</h4>
          <span class="badge">${escapeHtml(m.dailyPace)}</span>
        </div>
        ${m.tasks
          .map((t) => {
            const isDone = Boolean(checked[t.id]);
            return `
            <label class="task-item ${isDone ? 'done' : ''}">
              <input type="checkbox" data-task-id="${escapeHtml(t.id)}" ${isDone ? 'checked' : ''} />
              <span>${escapeHtml(t.text)}</span>
            </label>`;
          })
          .join('')}
      </div>`
    )
    .join('');

  document.querySelectorAll('[data-task-id]').forEach((cb) => {
    cb.addEventListener('change', (e) => {
      const map = getCheckedMap();
      map[e.target.dataset.taskId] = e.target.checked;
      localStorage.setItem(STORAGE_KEYS.checklist, JSON.stringify(map));
      e.target.closest('.task-item').classList.toggle('done', e.target.checked);
    });
  });
}

function initExamMode() {
  const toggle = document.getElementById('exam-mode-toggle');
  const banner = document.getElementById('exam-banner');
  const saved = localStorage.getItem(STORAGE_KEYS.examMode) === 'true';
  toggle.checked = saved;
  banner.classList.toggle('hidden', !saved);

  toggle.addEventListener('change', () => {
    localStorage.setItem(STORAGE_KEYS.examMode, String(toggle.checked));
    banner.classList.toggle('hidden', !toggle.checked);
  });
}

function getPcFundState() {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEYS.pcFund) || 'null');
    if (parsed && typeof parsed.goal === 'number' && Array.isArray(parsed.entries)) {
      return parsed;
    }
  } catch {}
  return { goal: 800, entries: [] };
}

function savePcFundState(state) {
  localStorage.setItem(STORAGE_KEYS.pcFund, JSON.stringify(state));
}

function addPcFundEntry(amount, note) {
  const state = getPcFundState();
  state.entries.unshift({
    amount: Number(amount),
    note: note || 'Freelance payout',
    date: new Date().toLocaleDateString(),
  });
  savePcFundState(state);
  renderPcFund();
}

function renderPcFund() {
  const state = getPcFundState();
  const totalSaved = state.entries.reduce((sum, e) => sum + Number(e.amount || 0), 0);
  const pct = Math.min(100, Math.round((totalSaved / Math.max(1, state.goal)) * 100));

  document.getElementById('pc-goal-input').value = state.goal;
  document.getElementById('pc-saved-display').textContent = `$${totalSaved.toLocaleString()}`;
  document.getElementById('pc-goal-display').textContent = `$${state.goal.toLocaleString()}`;
  document.getElementById('pc-percent-display').textContent = `${pct}%`;
  document.getElementById('pc-progress-fill').style.width = `${pct}%`;

  const list = document.getElementById('pc-history');
  if (!state.entries.length) {
    list.innerHTML = '<li class="muted">No savings logged yet — your first $20 or $50 gig will show up right here!</li>';
    return;
  }

  list.innerHTML = state.entries
    .map(
      (entry, idx) => `
      <li>
        <span><strong>+$${Number(entry.amount).toLocaleString()}</strong> — ${escapeHtml(entry.note || 'Freelance saving')} <span class="muted">(${escapeHtml(entry.date)})</span></span>
        <button class="btn btn-sm" data-del-pc="${idx}">Remove</button>
      </li>`
    )
    .join('');

  list.querySelectorAll('[data-del-pc]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const s = getPcFundState();
      s.entries.splice(Number(btn.dataset.delPc), 1);
      savePcFundState(s);
      renderPcFund();
    });
  });
}

document.getElementById('pc-goal-input').addEventListener('change', (e) => {
  const val = Math.max(100, Number(e.target.value) || 800);
  const state = getPcFundState();
  state.goal = val;
  savePcFundState(state);
  renderPcFund();
});

document.getElementById('pc-add-btn').addEventListener('click', () => {
  const amountInput = document.getElementById('pc-add-amount');
  const noteInput = document.getElementById('pc-add-note');
  const amount = Number(amountInput.value);
  if (!amount || amount <= 0) return;

  addPcFundEntry(amount, noteInput.value.trim() || 'Freelance payout');
  amountInput.value = '';
  noteInput.value = '';
});

// Boot
initExamMode();
renderPcFund();
loadRoadmap();
loadCrmApplications().then(() => loadLiveJobs(false));
