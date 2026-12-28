# Freelance Radar

A local Node.js + Express web app for students looking to land their first freelance income in 4–5 months (and save up for a PC) without falling for job scams.

## Features
- **Live Hiring Trends & Job Radar:** Fetches live postings from open public feeds (**Remotive**, **RemoteOK**, **Arbeitnow**, **Reddit** `r/forhire` & `r/freelance_forhire`, and **Hacker News**), categorizes hiring niches, extracts in-demand skills, and flags beginner/student-friendly roles.
- **Scam & Untruthfulness Scanner:** Automatically scores every fetched job *and* lets you paste any post from **Facebook Groups, Telegram, LinkedIn, X, Discord, Zalo, or Upwork** to check for upfront fees, crypto/task scams, off-platform redirects, unrealistic pay bait, and unpaid test work.
- **Tailored Pitch & Rate Helper:** Click **Draft Pitch** on any live job, scanned post, or CRM item to generate 3 custom non-spammy pitch styles (Short DM, Structured Scope + Milestone, and Clarify Scope First) using your saved student profile plus starter rate & payment safety guidance.
- **Application & Client CRM Tracker:** Save opportunities from the live feed or external sites (Upwork, Facebook, LinkedIn, Discord), track stages (`Saved` → `Applied` → `Replied` → `Won / Paid`), set follow-up dates, store pitches/notes in `data/crm-data.json`, and log paid gigs directly into your PC Fund.
- **5-Month Student Roadmap & PC Savings Tracker:** Compare 4 student-friendly niches, track your monthly checklist (with an **Exam Week Pause Mode**), and track savings toward your PC build goal.
- **One-Click Desktop Shortcut:** Created at `Desktop\Freelance Radar.lnk` with a custom `FR` logo. Clicking it automatically starts the server (if not already running) and opens `http://localhost:3456`.

## How to Run
Double-click **Freelance Radar** on your Desktop, or run manually:

```powershell
cd "c:\HK1 (năm 2)\Mạng máy tính\Do an MMT\freelance-radar"
npm start
```

Then open **http://localhost:3456** in your browser.
