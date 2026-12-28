const { analyzeScamRisk } = require('./scamDetector');

const CATEGORY_RULES = [
  {
    name: 'Web & Frontend Dev',
    keywords: /\b(frontend|front-end|web\s+dev|react|next\.?js|vue|angular|tailwind|html|css|wordpress|webflow|shopify|framer|landing\s+page|full[\s-]?stack|javascript|typescript)\b/i,
  },
  {
    name: 'Python, Backend & Automation',
    keywords: /\b(python|node\.?js|backend|back-end|api|fastapi|django|flask|n8n|zapier|make\.com|automation|scrap(e|ing)|bot|script|postgres|sql|golang|rust|java|c#|php|laravel)\b/i,
  },
  {
    name: 'Design & Video Editing',
    keywords: /\b(video\s+edit|editor|premiere|after\s+effects|davinci|capcut|thumbnail|figma|ui\/ux|ux\/ui|graphic\s+design|illustrator|photoshop|blender|3d|motion\s+design|brand\s+design|canva)\b/i,
  },
  {
    name: 'Data, AI & Analytics',
    keywords: /\b(data\s+analyst|data\s+science|machine\s+learning|llm|ai\s+engineer|prompt|power\s+bi|tableau|excel|google\s+sheets|analytics|etl|sql)\b/i,
  },
  {
    name: 'Marketing, SEO & Writing',
    keywords: /\b(seo|copywrit|content\s+writ|social\s+media|marketing|ads|facebook\s+ads|google\s+ads|email\s+marketing|blog|ghostwrit|community\s+manager|growth)\b/i,
  },
  {
    name: 'Virtual Assistant & Support',
    keywords: /\b(virtual\s+assistant|customer\s+support|customer\s+success|data\s+entry|admin\s+assistant|bookkeep|operations|moderator|qa\s+tester|manual\s+qa)\b/i,
  },
];

const SKILL_PATTERNS = [
  { name: 'React / Next.js', regex: /\b(react|next\.?js)\b/i },
  { name: 'TypeScript / JS', regex: /\b(typescript|javascript|node\.?js)\b/i },
  { name: 'Python', regex: /\bpython\b/i },
  { name: 'HTML / CSS / Tailwind', regex: /\b(html|css|tailwind)\b/i },
  { name: 'WordPress / Shopify / Webflow', regex: /\b(wordpress|shopify|webflow|framer)\b/i },
  { name: 'UI/UX & Figma', regex: /\b(figma|ui\/ux|ux\/ui|ui\s+design)\b/i },
  { name: 'Video Editing', regex: /\b(video\s+edit|premiere|after\s+effects|davinci|capcut|youtube\s+editor)\b/i },
  { name: 'AI / LLM / Automation', regex: /\b(ai|llm|openai|automation|n8n|zapier|make\.com|scraping)\b/i },
  { name: 'SQL / Data / Sheets', regex: /\b(sql|postgres|mysql|excel|google\s+sheets|power\s+bi|tableau)\b/i },
  { name: 'SEO & Content Writing', regex: /\b(seo|copywrit|content\s+writ|blog)\b/i },
  { name: 'Social Media & Ads', regex: /\b(social\s+media|tiktok|instagram|facebook\s+ads|google\s+ads)\b/i },
  { name: 'Graphic Design', regex: /\b(graphic\s+design|photoshop|illustrator|thumbnail|canva)\b/i },
];

function classifyCategory(text) {
  for (const cat of CATEGORY_RULES) {
    if (cat.keywords.test(text)) {
      return cat.name;
    }
  }
  return 'Other / General';
}

function extractSkills(text) {
  return SKILL_PATTERNS.filter((s) => s.regex.test(text)).map((s) => s.name);
}

function isBeginnerFriendly(title, description, jobType) {
  const combined = `${title} ${description}`;
  const seniorRe = /\b(senior|sr\.?|staff|principal|lead|director|vp|head\s+of|architect|[5-9]\+\s*years|\b10\+\s*years)\b/i;
  if (seniorRe.test(title)) return false;
  if (/\b(junior|entry[\s-]?level|intern|student|beginner|freelance|part[\s-]?time|project[\s-]?based|short[\s-]?term)\b/i.test(combined)) {
    return true;
  }
  return jobType === 'freelance' && !seniorRe.test(combined);
}

function enrichAndAnalyzeJobs(rawJobs) {
  const enrichedJobs = rawJobs.map((job) => {
    const combined = `${job.title} ${(job.tags || []).join(' ')} ${job.description}`;
    const category = classifyCategory(combined);
    const detectedSkills = extractSkills(combined);
    const beginnerFriendly = isBeginnerFriendly(job.title, job.description, job.jobType);
    const scamReport = analyzeScamRisk(job);

    return {
      ...job,
      category,
      detectedSkills,
      beginnerFriendly,
      scamReport,
    };
  });

  // Aggregate category counts
  const categoryMap = new Map();
  const skillMap = new Map();
  const sourceMap = new Map();
  let lowRisk = 0;
  let mediumRisk = 0;
  let highRisk = 0;
  let beginnerCount = 0;
  let withBudgetCount = 0;

  for (const job of enrichedJobs) {
    categoryMap.set(job.category, (categoryMap.get(job.category) || 0) + 1);
    sourceMap.set(job.source, (sourceMap.get(job.source) || 0) + 1);

    for (const skill of job.detectedSkills) {
      skillMap.set(skill, (skillMap.get(skill) || 0) + 1);
    }

    if (job.scamReport.riskLevel === 'low') lowRisk++;
    else if (job.scamReport.riskLevel === 'medium') mediumRisk++;
    else highRisk++;

    if (job.beginnerFriendly) beginnerCount++;
    if (job.salary) withBudgetCount++;
  }

  const total = enrichedJobs.length || 1;

  const topCategories = [...categoryMap.entries()]
    .map(([name, count]) => ({
      name,
      count,
      percent: Math.round((count / total) * 100),
    }))
    .sort((a, b) => b.count - a.count);

  const topSkills = [...skillMap.entries()]
    .map(([name, count]) => ({
      name,
      count,
      percent: Math.round((count / total) * 100),
    }))
    .sort((a, b) => b.count - a.count)
    .slice(0, 10);

  const bySource = [...sourceMap.entries()]
    .map(([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count);

  return {
    jobs: enrichedJobs,
    trends: {
      totalJobs: enrichedJobs.length,
      beginnerFriendlyCount: beginnerCount,
      withBudgetCount,
      riskBreakdown: {
        low: lowRisk,
        medium: mediumRisk,
        high: highRisk,
      },
      topCategories,
      topSkills,
      bySource,
    },
  };
}

module.exports = {
  enrichAndAnalyzeJobs,
};
