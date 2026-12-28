/**
 * Live job feed fetchers from public, open APIs & social hiring boards.
 * Each source fails gracefully and reports its exact status (live / error)
 * so the dashboard stays accurate and transparent.
 */

const USER_AGENT = 'FreelanceRadarStudentApp/1.0 (educational job trend tracker)';
const FETCH_TIMEOUT_MS = 8000;

function stripHtml(html = '') {
  return String(html)
    .replace(/<style[^>]*>[\s\S]*?<\/style>/gi, ' ')
    .replace(/<script[^>]*>[\s\S]*?<\/script>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'")
    .replace(/\s+/g, ' ')
    .trim();
}

async function fetchJson(url, headers = {}) {
  const res = await fetch(url, {
    headers: {
      'User-Agent': USER_AGENT,
      Accept: 'application/json',
      ...headers,
    },
    signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} ${res.statusText}`);
  }
  return res.json();
}

async function fetchRemotive() {
  const data = await fetchJson('https://remotive.com/api/remote-jobs?limit=60');
  const jobs = Array.isArray(data.jobs) ? data.jobs : [];
  return jobs.map((j) => ({
    id: `remotive-${j.id}`,
    source: 'Remotive',
    platformType: 'Remote Job Board',
    title: j.title || 'Untitled Role',
    company: j.company_name || 'Unknown Company',
    location: j.candidate_required_location || 'Remote',
    salary: j.salary || '',
    jobType: j.job_type || 'remote',
    url: j.url || '',
    postedAt: j.publication_date || new Date().toISOString(),
    tags: Array.isArray(j.tags) ? j.tags.slice(0, 8) : [],
    description: stripHtml(j.description || '').slice(0, 1200),
  }));
}

async function fetchRemoteOK() {
  const data = await fetchJson('https://remoteok.com/api');
  // First element of RemoteOK API is legal/metadata notice
  const rows = Array.isArray(data) ? data.slice(1, 55) : [];
  return rows
    .filter((j) => j && j.position)
    .map((j) => {
      const min = j.salary_min ? Number(j.salary_min) : 0;
      const max = j.salary_max ? Number(j.salary_max) : 0;
      const salary =
        min && max
          ? `$${min.toLocaleString()} - $${max.toLocaleString()}/yr`
          : min
            ? `From $${min.toLocaleString()}/yr`
            : '';
      return {
        id: `remoteok-${j.id}`,
        source: 'RemoteOK',
        platformType: 'Remote Job Board',
        title: j.position,
        company: j.company || 'Unknown Company',
        location: j.location || 'Worldwide Remote',
        salary,
        jobType: 'remote',
        url: j.url || (j.slug ? `https://remoteok.com/remote-jobs/${j.slug}` : 'https://remoteok.com'),
        postedAt: j.date || new Date().toISOString(),
        tags: Array.isArray(j.tags) ? j.tags.slice(0, 8) : [],
        description: stripHtml(j.description || '').slice(0, 1200),
      };
    });
}

async function fetchArbeitnow() {
  const data = await fetchJson('https://www.arbeitnow.com/api/job-board-api');
  const rows = Array.isArray(data.data) ? data.data.slice(0, 45) : [];
  return rows.map((j, idx) => ({
    id: `arbeitnow-${j.slug || idx}`,
    source: 'Arbeitnow',
    platformType: 'Tech Job Board',
    title: j.title || 'Untitled Role',
    company: j.company_name || 'Unknown Company',
    location: j.remote ? `Remote (${j.location || 'Global'})` : j.location || 'On-site/Hybrid',
    salary: '',
    jobType: Array.isArray(j.job_types) && j.job_types.length ? j.job_types[0] : j.remote ? 'remote' : 'full-time',
    url: j.url || '',
    postedAt: j.created_at ? new Date(j.created_at * 1000).toISOString() : new Date().toISOString(),
    tags: Array.isArray(j.tags) ? j.tags.slice(0, 8) : [],
    description: stripHtml(j.description || '').slice(0, 1200),
  }));
}

async function fetchRedditSubreddit(subreddit, label) {
  const url = `https://www.reddit.com/r/${subreddit}/new.json?limit=35`;
  const data = await fetchJson(url);
  const children = data?.data?.children || [];

  return children
    .map((c) => c.data)
    .filter((post) => {
      if (!post || post.stickied) return false;
      const titleLower = (post.title || '').toLowerCase();
      // Keep only [Hiring] posts (exclude [For Hire] posts where freelancers advertise themselves)
      if (titleLower.includes('[for hire]') || titleLower.startsWith('for hire')) return false;
      return titleLower.includes('hiring') || subreddit === 'hiring' || subreddit === 'DesignJobs';
    })
    .map((post) => {
      const text = `${post.title || ''}\n${post.selftext || ''}`;
      const budgetMatch = text.match(/\$\s?\d{2,5}(\s?[-–]\s?\$?\d{2,5})?(\s?\/?\s?(hr|hour|day|week|mo|month|project|fixed))?/i);
      return {
        id: `reddit-${post.id}`,
        source: label,
        platformType: 'Social Platform (Reddit)',
        title: (post.title || '').replace(/^\[hiring\]\s*/i, '').trim(),
        company: `u/${post.author || 'reddit_user'}`,
        location: 'Remote / Freelance',
        salary: budgetMatch ? budgetMatch[0] : '',
        jobType: 'freelance',
        url: `https://www.reddit.com${post.permalink}`,
        postedAt: post.created_utc ? new Date(post.created_utc * 1000).toISOString() : new Date().toISOString(),
        tags: [subreddit, 'freelance'],
        description: stripHtml(post.selftext || post.title || '').slice(0, 1200),
      };
    });
}

async function fetchRedditVietnam(subreddit, label, isSearch = false) {
  const url = isSearch
    ? `https://www.reddit.com/r/${subreddit}/search.json?q=hiring%20OR%20tuy%E1%BB%83n%20OR%20freelance&restrict_sr=1&sort=new&limit=25`
    : `https://www.reddit.com/r/${subreddit}/new.json?limit=25`;
  const data = await fetchJson(url);
  const children = data?.data?.children || [];

  return children
    .map((c) => c.data)
    .filter((post) => {
      if (!post || post.stickied) return false;
      const text = `${post.title || ''} ${post.selftext || ''}`.toLowerCase();
      if (text.includes('[for hire]') || text.startsWith('looking for a job')) return false;
      if (subreddit === 'JobsVN') return true;
      return /\b(hiring|looking\s+for|tuyển|freelance|developer|editor|designer|part[\s-]?time)\b/i.test(text);
    })
    .map((post) => {
      const text = `${post.title || ''}\n${post.selftext || ''}`;
      const budgetMatch =
        text.match(/\$\s?\d{2,5}(\s?[-–]\s?\$?\d{2,5})?(\s?\/?\s?(hr|hour|day|week|mo|month|project))?/i) ||
        text.match(/\d+(\.\d+)?\s?(triệu|tr|m|k)\s?(\/\s?(tháng|giờ|h|video|project|bài))?/i);
      return {
        id: `reddit-vn-${post.id}`,
        source: label,
        platformType: 'Vietnam Social Feed',
        title: (post.title || '').replace(/^\[hiring\]\s*/i, '').trim(),
        company: `u/${post.author || 'reddit_user'}`,
        location: 'Vietnam / Remote',
        salary: budgetMatch ? budgetMatch[0] : '',
        jobType: /part[\s-]?time|freelance/i.test(text) ? 'freelance' : 'vietnam',
        url: `https://www.reddit.com${post.permalink}`,
        postedAt: post.created_utc ? new Date(post.created_utc * 1000).toISOString() : new Date().toISOString(),
        tags: ['vietnam', subreddit],
        description: stripHtml(post.selftext || post.title || '').slice(0, 1200),
      };
    });
}

async function fetchHackerNewsHiring() {
  const url =
    'https://hn.algolia.com/api/v1/search_by_date?tags=comment&query=hiring%20remote%20freelance&hitsPerPage=25';
  const data = await fetchJson(url);
  const hits = Array.isArray(data.hits) ? data.hits : [];

  return hits
    .filter((h) => h && h.comment_text && h.comment_text.length > 80)
    .map((h) => {
      const clean = stripHtml(h.comment_text);
      const firstLine = clean.split(/[.|\n]/)[0].slice(0, 100).trim();
      return {
        id: `hn-${h.objectID}`,
        source: 'Hacker News',
        platformType: 'Tech Community',
        title: firstLine || 'Startup Remote / Freelance Hiring Post',
        company: `HN: ${h.author || 'founder'}`,
        location: /remote/i.test(clean) ? 'Remote' : 'Check post',
        salary: (clean.match(/\$\s?\d{2,3}k(\s?[-–]\s?\$?\d{2,3}k)?/i) || [''])[0],
        jobType: /contract|freelance|part[\s-]?time/i.test(clean) ? 'freelance' : 'remote',
        url: `https://news.ycombinator.com/item?id=${h.objectID}`,
        postedAt: h.created_at || new Date().toISOString(),
        tags: ['startup', 'hacker-news'],
        description: clean.slice(0, 1200),
      };
    });
}

async function fetchAllLiveJobs() {
  const sourceDefinitions = [
    { name: 'Remotive', fn: fetchRemotive },
    { name: 'RemoteOK', fn: fetchRemoteOK },
    { name: 'Arbeitnow', fn: fetchArbeitnow },
    { name: 'Reddit r/forhire', fn: () => fetchRedditSubreddit('forhire', 'Reddit r/forhire') },
    { name: 'Reddit r/freelance_forhire', fn: () => fetchRedditSubreddit('freelance_forhire', 'Reddit r/freelance_forhire') },
    { name: 'Reddit r/JobsVN', fn: () => fetchRedditVietnam('JobsVN', 'Reddit r/JobsVN', false) },
    { name: 'Reddit r/VietNam (Hiring)', fn: () => fetchRedditVietnam('VietNam', 'Reddit r/VietNam', true) },
    { name: 'Hacker News', fn: fetchHackerNewsHiring },
  ];

  const results = await Promise.allSettled(sourceDefinitions.map((s) => s.fn()));

  const jobs = [];
  const sourceStatuses = [];

  results.forEach((result, idx) => {
    const def = sourceDefinitions[idx];
    if (result.status === 'fulfilled') {
      const count = result.value.length;
      jobs.push(...result.value);
      sourceStatuses.push({
        name: def.name,
        status: 'live',
        count,
        error: null,
      });
    } else {
      sourceStatuses.push({
        name: def.name,
        status: 'unavailable',
        count: 0,
        error: result.reason?.message || 'Fetch failed',
      });
    }
  });

  // Sort newest first
  jobs.sort((a, b) => new Date(b.postedAt).getTime() - new Date(a.postedAt).getTime());

  return {
    fetchedAt: new Date().toISOString(),
    jobs,
    sourceStatuses,
  };
}

module.exports = {
  fetchAllLiveJobs,
};
