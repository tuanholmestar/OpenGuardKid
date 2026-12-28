const { analyzeScamRisk } = require('./scamDetector');

const RATE_GUIDANCE = {
  'Web & Frontend Dev': {
    starterRange: '$100 – $350 per landing page / $12–$22/hr',
    milestoneTip: 'Suggest 50% upfront (or escrow) + 50% upon live preview approval.',
  },
  'Python, Backend & Automation': {
    starterRange: '$80 – $300 per automation/script / $15–$25/hr',
    milestoneTip: 'Demo the script working on sample data before handing over final source/credentials.',
  },
  'Design & Video Editing': {
    starterRange: '$15 – $50 per short edit / $10–$25 per thumbnail / $12–$20/hr',
    milestoneTip: 'Send watermarked draft previews until payment milestone clears.',
  },
  'Data, AI & Analytics': {
    starterRange: '$75 – $250 per cleanup/dashboard / $14–$24/hr',
    milestoneTip: 'Agree on exact column/schema deliverables in writing before starting.',
  },
  'Marketing, SEO & Writing': {
    starterRange: '$30 – $120 per article/audit / $12–$20/hr',
    milestoneTip: 'Never write full free sample articles — share existing clips or a brief 3-bullet outline.',
  },
  default: {
    starterRange: '$80 – $250 per small fixed project / $12–$20/hr',
    milestoneTip: 'Use written scope + milestone escrow (or 30–50% deposit for direct clients).',
  },
};

function cleanClientGreeting(company = '', source = '') {
  if (!company || company.toLowerCase() === 'unknown' || company.toLowerCase() === 'unknown client') {
    return 'Hi there,';
  }
  if (company.startsWith('u/')) {
    return `Hi ${company},`;
  }
  if (company.startsWith('HN:')) {
    return 'Hi,';
  }
  if (/reddit|discord|facebook|x/i.test(source)) {
    return `Hi ${company} team,`;
  }
  return `Hi ${company} team,`;
}

function generateTailoredPitches(job = {}, profile = {}) {
  const title = String(job.title || 'your project').trim();
  const company = String(job.company || '').trim();
  const source = String(job.source || '').trim();
  const category = String(job.category || profile.niche || 'General').trim();
  const skills = Array.isArray(job.detectedSkills) && job.detectedSkills.length
    ? job.detectedSkills.slice(0, 3).join(', ')
    : profile.niche || 'this stack';

  const senderName = profile.name || '[Your Name]';
  const portfolioLine = profile.portfolioUrl
    ? `You can check my recent work here: ${profile.portfolioUrl}`
    : 'You can see my recent work here: [Your GitHub / Portfolio Link]';
  const sampleWork = profile.sampleWork
    ? profile.sampleWork
    : `a similar ${category.toLowerCase()} project`;
  const rateText = job.salary
    ? `Your stated budget (${job.salary}) works for me once we confirm the exact scope.`
    : `For a starter scope like this, my typical rate is ${profile.starterRate || '$15/hr or $150 fixed'} depending on final deliverables.`;

  const greeting = cleanClientGreeting(company, source);
  const scamReport = job.scamReport || analyzeScamRisk(job);
  const guidance = RATE_GUIDANCE[category] || RATE_GUIDANCE.default;

  const shortDm = `${greeting}

I saw your post for "${title}" and would love to help. I specialize in ${skills} and recently built ${sampleWork}.

${portfolioLine}

Quick question before we jump in: what is your target deadline and the #1 deliverable you want finished first? If it's a fit, I can share a clear breakdown and get started right away.

Best,
${senderName}`;

  const structuredProposal = `${greeting}

I'm reaching out about your "${title}" post. Here is how I'd approach this so you get a reliable, clean result without back-and-forth:

1. Scope & Stack: Handle the core build using ${skills}, keeping the code/assets organized and easy to maintain.
2. Relevant Proof: I recently completed ${sampleWork}. ${portfolioLine}
3. Timeline & Rate: ${rateText}
4. Safe Milestone Setup: ${guidance.milestoneTip}

If you can share any reference links or key requirements, I can send back a quick step-by-step plan today.

Thanks,
${senderName}`;

  const clarifyingQuestions = `${greeting}

Interested in your "${title}" listing! Before I give an accurate time & price estimate, could you clarify 3 quick points?

1. What are the exact deliverables you need in v1 (e.g., number of pages/edits/scripts)?
2. Do you already have assets/designs/data ready, or do those need to be created too?
3. What is your target timeline and preferred payment method (platform escrow or milestone)?

Here is my portfolio in the meantime: ${profile.portfolioUrl || '[Your Portfolio Link]'}

Best,
${senderName}`;

  return {
    scamReport,
    guidance,
    variants: [
      {
        id: 'short_dm',
        label: 'Short & Direct (Reddit / Discord / DM)',
        bestFor: 'Fast replies without sounding robotic or copy-pasted',
        text: shortDm,
      },
      {
        id: 'structured',
        label: 'Structured Scope + Milestone (Upwork / Email)',
        bestFor: 'Professional clients & fixed-price projects',
        text: structuredProposal,
      },
      {
        id: 'clarify',
        label: 'Clarify Scope First (For Vague Posts)',
        bestFor: 'When budget or requirements are unclear — protects you from scope creep',
        text: clarifyingQuestions,
      },
    ],
  };
}

module.exports = {
  generateTailoredPitches,
};
