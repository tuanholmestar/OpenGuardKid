/**
 * Practical, student-safe 4-5 month freelance roadmap & niche comparison data.
 * Built for university students balancing classes, assignments, and exams.
 */

const NICHE_GUIDES = [
  {
    id: 'web-landing',
    name: 'Web Dev & Landing Pages',
    timeToFirstDollar: '2.5 – 4 months',
    starterRate: '$100 – $400 / project (or $12–$25/hr)',
    difficulty: 'Medium',
    whyItWorks:
      'Small businesses, creators, and indie startups constantly need fast landing pages, bug fixes, or WordPress/Framer/Next.js builds.',
    coreStack: ['HTML / CSS / Responsive Design', 'Tailwind CSS + JavaScript', 'React/Next.js OR WordPress/Framer', 'Git + Vercel/Netlify deployment'],
    starterPortfolio: [
      'A local coffee shop or gym landing page with booking form',
      'A sleek SaaS product homepage with pricing toggle',
      'A personal portfolio site with live project links',
    ],
  },
  {
    id: 'python-automation',
    name: 'Python, Scraping & Workflow Automation',
    timeToFirstDollar: '2 – 3.5 months',
    starterRate: '$80 – $350 / script or workflow',
    difficulty: 'Medium',
    whyItWorks:
      'Clients don’t care how fancy the UI is — they pay to save 10 hours/week on spreadsheets, lead lists, invoicing, or API syncing.',
    coreStack: ['Python basics + requests / BeautifulSoup', 'n8n / Make.com / Zapier', 'Google Sheets / Notion / Slack APIs', 'Clean CSV/JSON data processing'],
    starterPortfolio: [
      'Automated price or job alert bot sending Telegram/Discord summaries',
      'Lead/invoice data cleaner script (CSV → formatted Excel/Sheets)',
      'n8n workflow connecting a web form to Google Sheets + auto-email',
    ],
  },
  {
    id: 'video-design',
    name: 'Short-Form Video Editing & Thumbnails',
    timeToFirstDollar: '1.5 – 3 months',
    starterRate: '$15 – $50 / short video, $10 – $30 / thumbnail',
    difficulty: 'Low–Medium',
    whyItWorks:
      'Fastest visual proof of skill. YouTubers, TikTokers, and agencies always need reliable editors who deliver on time.',
    coreStack: ['DaVinci Resolve (free) or CapCut / Premiere', 'Pacing, subtitles, sound effects & retention hooks', 'Figma / Photoshop for high-CTR thumbnails'],
    starterPortfolio: [
      '3 re-edited 45-second clips of popular podcast/tech videos',
      '4 before-and-after YouTube thumbnail redesigns',
      'A 1-minute showreel hosted on YouTube (unlisted) or Google Drive',
    ],
  },
  {
    id: 'ui-frontend-slice',
    name: 'UI Design & Figma-to-Code Slicing',
    timeToFirstDollar: '3 – 4.5 months',
    starterRate: '$120 – $450 / multi-section UI',
    difficulty: 'Medium',
    whyItWorks:
      'Designers and agencies often have Figma mockups ready and just need someone reliable to turn them into pixel-clean responsive code.',
    coreStack: ['Figma Auto-Layout & Components', 'Semantic HTML + Modern CSS / Tailwind', 'Responsive mobile-first layout & basic JS interactions'],
    starterPortfolio: [
      '3 pixel-accurate frontend implementations of real Figma community designs',
      'A responsive dashboard UI with dark/light mode',
      'Clean GitHub repos with live preview links',
    ],
  },
];

const FIVE_MONTH_PLAN = [
  {
    id: 'm1',
    month: 'Month 1',
    title: 'Pick ONE Skill & Build Momentum',
    dailyPace: '60 min/day on normal days • 0 min during exam weeks',
    tasks: [
      { id: 'm1-t1', text: 'Compare the 4 niches above and commit to ONE for 90 days (no switching).' },
      { id: 'm1-t2', text: 'Follow ONE structured free course/playlist instead of jumping between 20 tutorials.' },
      { id: 'm1-t3', text: 'Build 2 tiny practice projects from scratch without copying line-by-line.' },
    ],
  },
  {
    id: 'm2',
    month: 'Month 2',
    title: 'Build a Client-Ready Portfolio',
    dailyPace: '60–90 min/day • Focus on real business problems',
    tasks: [
      { id: 'm2-t1', text: 'Build 3 realistic portfolio pieces (avoid generic to-do apps).' },
      { id: 'm2-t2', text: 'Publish them live (GitHub Pages, Vercel, Behance, or Drive) with clear before/after notes.' },
      { id: 'm2-t3', text: 'Write a clean 4-sentence bio explaining what problem you solve for clients.' },
    ],
  },
  {
    id: 'm3',
    month: 'Month 3',
    title: 'Safe Outreach & First Paid Gig',
    dailyPace: '45 min building + 30 min outreach (3–5 tailored pitches/week)',
    tasks: [
      { id: 'm3-t1', text: 'Set up 1–2 profiles (Upwork, Reddit r/forhire, LinkedIn, or local dev/design communities).' },
      { id: 'm3-t2', text: 'Run every interesting listing through the Scam Scanner before replying.' },
      { id: 'm3-t3', text: 'Land 1–2 small, clearly scoped starter projects and ask for a short testimonial.' },
    ],
  },
  {
    id: 'm4',
    month: 'Month 4',
    title: 'Refine, Raise Rates & Protect Your Time',
    dailyPace: 'Balance 1–2 active small clients around class schedule',
    tasks: [
      { id: 'm4-t1', text: 'Use written scope + 30–50% upfront milestone (or platform escrow) on every job.' },
      { id: 'm4-t2', text: 'Raise your rate by 15–25% after completing 2–3 successful deliveries.' },
      { id: 'm4-t3', text: 'Follow up with past happy clients to offer monthly updates or retainer work.' },
    ],
  },
  {
    id: 'm5',
    month: 'Month 5',
    title: 'Consistent Side Income & PC Build Fund',
    dailyPace: 'Sustainable 6–10 hrs/week alongside university',
    tasks: [
      { id: 'm5-t1', text: 'Create reusable templates/scripts so each project takes half the time.' },
      { id: 'm5-t2', text: 'Track every payout in the PC Savings Tracker and hit your hardware milestone.' },
    ],
  },
];

const ANTI_SCAM_CHECKLIST = [
  'Never pay a "registration fee", "security deposit", "training fee", or "crypto top-up" to unlock earnings.',
  'Never accept a mailed check to "buy equipment from our vendor" — the check will bounce days later.',
  'Be very skeptical of recruiters who immediately push you to Telegram or WhatsApp with vague job details.',
  'Never do a full production project as an "unpaid test". Offer a tiny 15-minute sample or point to your portfolio.',
  'Never rent out or share your Upwork, LinkedIn, Fiverr, bank, or ID/CCCD credentials.',
  'For direct clients outside escrow platforms, agree on deliverables in writing and take 30–50% upfront before starting.',
];

module.exports = {
  NICHE_GUIDES,
  FIVE_MONTH_PLAN,
  ANTI_SCAM_CHECKLIST,
};
