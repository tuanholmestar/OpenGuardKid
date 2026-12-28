/**
 * Transparent, rule-based Scam & Untruthfulness Detector for freelance & remote job posts.
 * Works on both live-fetched listings and manually pasted posts from Facebook, Telegram,
 * LinkedIn, X/Twitter, Discord, Upwork, Fiverr, etc.
 *
 * Returns a trust score (0-100), risk level, detected red flags, positive trust signals,
 * and actionable safety advice so the user understands *why* a post is flagged.
 */

const RED_FLAG_RULES = [
  {
    id: 'upfront_payment',
    severity: 'critical',
    penalty: 45,
    label: 'Upfront Fee / Deposit / "Registration" Payment',
    explanation:
      'Legitimate employers never ask you to pay a registration fee, security deposit, training fee, or buy equipment out of pocket before starting.',
    patterns: [
      /\b(registration|application|onboarding|security|verification|processing|training)\s+fee\b/i,
      /\bpay\s+(us\s+)?(a\s+)?(small\s+)?(fee|deposit)\b/i,
      /\b(upfront|advance)\s+(fee|deposit|payment)\b/i,
      /\brefund(ed|able)?\s+(after|once|deposit|fee)\b/i,
      /\bđóng\s+(phí|cọc|tiền\s+cọc|phí\s+đăng\s+ký)\b/i,
      /\b(cọc|đặt\s+cọc)\s+\d+/i,
      /\bphí\s+(hồ\s+sơ|đào\s+tạo|giữ\s+chỗ|xác\s+minh)\b/i,
    ],
  },
  {
    id: 'fake_check_crypto_task',
    severity: 'critical',
    penalty: 45,
    label: 'Task Scam / Crypto Top-Up / Fake Check Scheme',
    explanation:
      'Scammers often offer "simple liking/reviewing tasks", ask you to deposit USDT/crypto to unlock earnings, or mail you a check to "buy office equipment".',
    patterns: [
      /\b(usdt|trc20|erc20|binance\s+pay|crypto\s+wallet)\b.*\b(deposit|top[\s-]?up|recharge|unlock|commission)\b/i,
      /\b(deposit|recharge|top[\s-]?up)\b.*\b(usdt|crypto|withdraw|task)\b/i,
      /\b(cashier'?s?\s+check|mobile\s+deposit|buy\s+equipment\s+from\s+our\s+vendor)\b/i,
      /\b(like\s+videos|subscribe\s+and\s+earn|rate\s+hotels|app\s+optimization\s+tasks|click\s+orders|đánh\s+giá\s+sản\s+phẩm|tăng\s+tương\s+tác|nhiệm\s+vụ\s+chốt\s+đơn)\b/i,
      /\bnạp\s+(tiền|vốn|usdt)\b/i,
    ],
  },
  {
    id: 'off_platform_messaging',
    severity: 'high',
    penalty: 25,
    label: 'Push to Telegram / WhatsApp / Zalo Only',
    explanation:
      'Moving immediately to encrypted chat apps (Telegram/WhatsApp) is a common tactic to avoid platform moderation, escrow protection, and verifiable company emails.',
    patterns: [
      /\b(message|dm|contact|text|reach\s+out|apply)\s+(me\s+)?(on|via|at)\s+(telegram|whatsapp|signal|viber|zalo)\b/i,
      /\b(t\.me\/|wa\.me\/|telegram\s*[:@]|whatsapp\s*[:+])\b/i,
      /\b(inbox|nhắn\s+tin)\s+(qua\s+)?(telegram|zalo)\b/i,
    ],
  },
  {
    id: 'unrealistic_pay',
    severity: 'high',
    penalty: 25,
    label: 'Unrealistic Pay for Zero Experience',
    explanation:
      'Promises like "$500/day with no experience" or "$50/hr simple typing/copy-paste" are classic bait used to lure students.',
    patterns: [
      /\b(no\s+experience\s+(needed|required)|anyone\s+can\s+do\s+this|zero\s+skills?)\b.{0,80}\b(\$\s*[1-9]\d{2,}|\d{2,}\s*\/\s*(hr|hour|day)|easy\s+money|passive\s+income)\b/i,
      /\b(\$\s*[2-9]\d{2,}\s*\/?\s*(day|daily)|earn\s+\$\s*[1-9]\d{3,}\s*(a\s+|per\s+)?week)\b.{0,80}\b(no\s+experience|from\s+phone|part[\s-]?time|typing|data\s+entry)\b/i,
      /\b(việc\s+nhẹ\s+lương\s+cao|không\s+cần\s+kinh\s+nghiệm.{0,40}(triệu|tr)\/(ngày|tuần)|chỉ\s+cần\s+điện\s+thoại)\b/i,
      /\b(guaranteed\s+income|make\s+money\s+fast|get\s+rich|100%\s+legit|not\s+a\s+scam)\b/i,
    ],
  },
  {
    id: 'free_spec_work',
    severity: 'medium',
    penalty: 18,
    label: 'Unpaid "Test Project" / Spec Work Risk',
    explanation:
      'Some dishonest clients ask dozens of freelancers to complete real production work as an "unpaid test" and disappear with the output.',
    patterns: [
      /\b(unpaid|free)\s+(test|trial|sample|assignment|task|project|pilot)\b/i,
      /\b(do\s+a\s+free\s+sample|work\s+for\s+free\s+first|prove\s+yourself\s+first|exposure\s+only|revenue\s+share\s+only)\b/i,
      /\b(test\s+không\s+lương|làm\s+thử\s+miễn\s+phí)\b/i,
    ],
  },
  {
    id: 'urgency_pressure',
    severity: 'medium',
    penalty: 15,
    label: 'Artificial Urgency / High-Pressure Language',
    explanation:
      'Phrases like "DM IMMEDIATELY", "only 2 spots left", or "start in 10 minutes" are used to stop you from verifying the client.',
    patterns: [
      /\b(urgent(ly)?\s+hiring.{0,40}(dm\s+now|limited\s+spots|act\s+fast|first\s+come))\b/i,
      /\b(only\s+\d+\s+spots?\s+left|limited\s+slots|hurry\s+up|reply\s+immediately|instant\s+hire)\b/i,
      /\b(tuyển\s+gấp.{0,30}(không\s+yêu\s+cầu|nhận\s+việc\s+ngay|chỉ\s+còn\s+\d+\s+suất))\b/i,
    ],
  },
  {
    id: 'personal_email_or_identity',
    severity: 'medium',
    penalty: 18,
    label: 'Sensitive Personal Info or Account-Sharing Request',
    explanation:
      'Never share your ID/passport, bank login, Upwork/LinkedIn account credentials, or rent out your freelance account.',
    patterns: [
      /\b(rent\s+(your\s+)?(upwork|linkedin|fiverr|freelancer)\s+account|share\s+your\s+upwork|use\s+your\s+account)\b/i,
      /\b(send\s+(your\s+)?(ssn|social\s+security|bank\s+login|id\s+card|passport|cccd|cmnd))\b/i,
      /\b(cho\s+thuê\s+tài\s+khoản|mượn\s+tài\s+khoản|gửi\s+ảnh\s+(cccd|cmnd))\b/i,
    ],
  },
  {
    id: 'vague_no_deliverables',
    severity: 'low',
    penalty: 12,
    label: 'Very Vague Scope / Missing Real Job Details',
    explanation:
      'Real clients explain what they need built, edited, or written. Posts that only say "DM for details" hide the actual work.',
    patterns: [
      /\b(dm|comment|inbox)\s+(me\s+)?("?(interested|info|details)"?)\s+(for\s+(more\s+)?(info|details))\b/i,
      /\b(comment\s+"?yes"?|drop\s+your\s+email\s+below)\b/i,
      /\b(ib\s+để\s+biết\s+thêm|chấm\s+để\s+nhận\s+việc)\b/i,
    ],
  },
  {
    id: 'commission_mlm_only',
    severity: 'medium',
    penalty: 15,
    label: 'Commission-Only / Recruiting / MLM Pattern',
    explanation:
      'If your pay depends purely on recruiting others or cold-selling an unverified product with $0 base pay, you risk working weeks for nothing.',
    patterns: [
      /\b(commission[\s-]?only|100%\s+commission|recruit\s+others|build\s+your\s+downline|network\s+marketing)\b/i,
    ],
  },
];

const POSITIVE_TRUST_SIGNALS = [
  {
    id: 'clear_budget_or_salary',
    bonus: 10,
    label: 'Transparent Budget or Salary Range',
    test: (text, meta) =>
      Boolean(meta.salary) ||
      /\$\s?\d{2,6}(\s?[-–]\s?\$?\d{2,6})?(\s?\/?\s?(hr|hour|mo|month|yr|year|project|fixed))?/i.test(text) ||
      /\b\d{2,3}k\s*[-–]\s*\d{2,3}k\b/i.test(text),
  },
  {
    id: 'specific_skills',
    bonus: 10,
    label: 'Specific Technical or Creative Deliverables Mentioned',
    test: (text) =>
      /\b(react|next\.?js|typescript|javascript|python|node\.?js|wordpress|shopify|webflow|framer|figma|premiere|after\s+effects|davinci|tailwind|sql|postgres|django|fastapi|n8n|zapier|seo|copywriting|ui\/ux|html|css|blender|photoshop|illustrator)\b/i.test(
        text
      ),
  },
  {
    id: 'verified_company_or_board',
    bonus: 10,
    label: 'Named Company or Curated Job Board',
    test: (text, meta) =>
      Boolean(meta.company && meta.company.length > 1 && meta.company.toLowerCase() !== 'unknown') ||
      ['Remotive', 'RemoteOK', 'Arbeitnow', 'Hacker News'].includes(meta.source),
  },
  {
    id: 'structured_application',
    bonus: 8,
    label: 'Professional Application Process (Portfolio / GitHub / Company Domain)',
    test: (text) =>
      /\b(portfolio|github|resume|cv|apply\s+at|careers@|jobs@|hiring@)\b/i.test(text) ||
      /https?:\/\/(?!t\.me|wa\.me|bit\.ly|tinyurl)[a-z0-9.-]+\.[a-z]{2,}/i.test(text),
  },
];

/**
 * Analyze a job posting for scam / untruthfulness risk.
 * @param {object} input
 * @param {string} input.title
 * @param {string} input.description
 * @param {string} [input.company]
 * @param {string} [input.salary]
 * @param {string} [input.source]
 * @param {string} [input.url]
 */
function analyzeScamRisk(input = {}) {
  const title = String(input.title || '').trim();
  const description = String(input.description || '').trim();
  const company = String(input.company || '').trim();
  const salary = String(input.salary || '').trim();
  const source = String(input.source || 'Manual Paste').trim();

  const fullText = `${title}\n${company}\n${salary}\n${description}`;
  const wordCount = fullText.split(/\s+/).filter(Boolean).length;

  const redFlags = [];
  const positiveSignals = [];
  let score = 78; // Neutral-positive baseline before evidence

  for (const rule of RED_FLAG_RULES) {
    const matchedPattern = rule.patterns.find((regex) => regex.test(fullText));
    if (matchedPattern) {
      const match = fullText.match(matchedPattern);
      redFlags.push({
        id: rule.id,
        severity: rule.severity,
        penalty: rule.penalty,
        label: rule.label,
        explanation: rule.explanation,
        matchedSnippet: match ? match[0].slice(0, 80) : '',
      });
      score -= rule.penalty;
    }
  }

  // Structural heuristics: extremely short posts with no concrete details
  if (wordCount < 18 && !['Remotive', 'RemoteOK', 'Arbeitnow'].includes(source)) {
    redFlags.push({
      id: 'too_short',
      severity: 'low',
      penalty: 10,
      label: 'Suspiciously Short Description',
      explanation:
        'Very brief posts rarely explain scope, timeline, or client identity. Ask clarifying questions before committing time.',
      matchedSnippet: `${wordCount} words total`,
    });
    score -= 10;
  }

  // Excessive ALL CAPS or exclamation marks (common spam/bait signal)
  const capsWords = (fullText.match(/\b[A-Z]{4,}\b/g) || []).filter(
    (w) => !['HTML', 'CSS', 'JSON', 'REST', 'HTTP', 'SASS', 'SCSS', 'UIUX', 'REMOTE', 'HIRING', 'PAID', 'USD', 'EUR', 'FULL', 'PART', 'TIME', 'NODE', 'REACT', 'NEXT', 'FIGMA', 'VIDEO', 'EDIT', 'DATA', 'API'].includes(w)
  );
  if (capsWords.length >= 6 || /!{3,}/.test(fullText)) {
    redFlags.push({
      id: 'spam_formatting',
      severity: 'low',
      penalty: 8,
      label: 'Spammy / Hype Formatting',
      explanation: 'Heavy use of ALL CAPS or multiple exclamation marks is common in mass-posted bait ads.',
      matchedSnippet: capsWords.slice(0, 4).join(', ') || '!!!',
    });
    score -= 8;
  }

  for (const signal of POSITIVE_TRUST_SIGNALS) {
    if (signal.test(fullText, { company, salary, source })) {
      positiveSignals.push({
        id: signal.id,
        bonus: signal.bonus,
        label: signal.label,
      });
      score += signal.bonus;
    }
  }

  // Cap score cleanly
  const hasCritical = redFlags.some((f) => f.severity === 'critical');
  if (hasCritical) {
    score = Math.min(score, 25);
  }
  score = Math.max(0, Math.min(100, Math.round(score)));

  let riskLevel = 'low';
  let verdict = 'Likely Legitimate';
  let recommendation =
    'Looks reasonably solid. Still verify the client, agree on written scope, and use milestone payments or a 30–50% deposit for new clients.';

  if (score < 40 || hasCritical) {
    riskLevel = 'high';
    verdict = 'High Scam Risk — Avoid';
    recommendation =
      'Do NOT pay any money, share personal IDs, or move to Telegram/WhatsApp for "task deposits". Skip this listing and report it.';
  } else if (score < 70) {
    riskLevel = 'medium';
    verdict = 'Caution — Verify Before Applying';
    recommendation =
      'Some details are missing or risky. Ask for a clear written brief, verifiable company/LinkedIn profile, and paid milestones before doing any work.';
  }

  return {
    trustScore: score,
    riskLevel,
    verdict,
    recommendation,
    redFlags,
    positiveSignals,
  };
}

module.exports = {
  analyzeScamRisk,
  RED_FLAG_RULES,
};
