# OpenGuard Kids

**OpenGuard Kids** is a privacy-first, transparent parental-control system for Windows computers. Instead of secretly spying on children (no screenshots, no keylogging, no full URL history), it helps families set healthy screen-time schedules, filter harmful websites, and communicate openly.

> **🎬 Video Demo (Full 8 Features — Parent Dashboard + Real Windows 10 VMware):**  
> https://youtu.be/5eMiqC0Vu-g

It has three clean modules:
- **Parent Dashboard (`dashboard/`):** Friendly React + Vite web app where parents manage screen time, 7×48 weekly schedules, app/web rules, real-time lock/pause/bonus controls, and reports.
- **Backend API (`backend/`):** FastAPI + SQLite/Alembic server with Argon2id auth, CSRF protection, Ed25519 signed policies, AES-GCM encrypted sensitive fields, and WebSocket urgent command delivery (`<5s`).
- **Windows Child Agent (`agent/`):** Runs quietly on the child's Windows PC/VM with a playful **Guardy Kid Companion** desktop window, System Tray icon, GUI Pairing Wizard, Local UDP DNS Proxy (`127.0.0.1:53`), Process Controller, and SQLite offline cache.

---

## Quick Start: 2-Machine Setup (Parent PC + Child Windows VM)

This is the easiest way for teammates, graders, or new users to run the full system right after cloning `develop`.

### Prerequisites
- **Parent Laptop (Host):** Windows 10/11, **Python 3.11+**, **Node.js 20+**
- **Child Virtual Machine:** **Windows 10 (64-bit)** VM with `4–6 GB` RAM and `4` vCPUs *(or a second physical Windows PC on the same Wi-Fi)*
  - **Recommended VM software on Windows 11:** **VMware Workstation Pro** *(free for personal use)* — runs smoothly alongside Windows 11's Memory Integrity (VBS).
  - **If using Oracle VirtualBox 7:** Before booting your VM, enable NAT-to-Host loopback while the VM is powered off:
    ```powershell
    VBoxManage modifyvm "<YourVMName>" --nat-localhostreachable1 on
    ```
    *(If VirtualBox feels slow or freezes on Windows 11 26H2, turn off **Windows Security → Device security → Core isolation → Memory integrity** and reboot, or use VMware Workstation Pro.)*

---

### Step 1 — Start the Parent Machine (Host Laptop)

Open PowerShell in the cloned repository folder and run **one command**:

```powershell
# For VMware Workstation Pro (default — auto-detects VMnet8 IP):
.\scripts\start-parent-host.ps1

# Or for VirtualBox NAT (keeps Backend bound strictly to 127.0.0.1:8000):
.\scripts\start-parent-host.ps1 -VmMode virtualbox

# Or for a second physical Windows PC on the same Wi-Fi/LAN:
.\scripts\start-parent-host.ps1 -VmMode lan
```

**What this automatically does:**
1. Creates `.venv` & installs `backend/requirements.txt` (first run only).
2. Installs `dashboard/node_modules` via `npm ci` (first run only).
3. Generates local **Ed25519** + **AES-GCM** keys into gitignored `backend/.env`, runs Alembic migrations to `head`, and seeds demo data.
4. Starts **Backend API (`:8000`)** and **Live Parent Dashboard (`http://localhost:5173`)**.
5. **Prints the exact 1-line command** (with your Host URL & Ed25519 public key) to copy into the Child VM!

> **Demo Parent Login (`http://localhost:5173`):**  
> Click **Dùng thử ngay (Demo)** or sign in with `parent@openguardkid.com` / `OGK@PhuHuynh2026`.

*(VMware Firewall note: If your Child VM cannot reach `http://192.168.x.1:8000/health`, run this once in an Administrator PowerShell on the Host to allow port `8000` from your private VMware subnet only:)*
```powershell
New-NetFirewallRule -DisplayName "OpenGuardKids-VMware-8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -RemoteAddress 192.168.0.0/16 -Action Allow
```

---

### Step 2 — Install on the Child Windows VM (One Time Only)

Inside your Child Windows 10/11 VM (with **Python 3.11+** installed):
1. Clone this repository (`git clone -b develop https://github.com/tuanholmestar/OpenGuardKid.git`) and open **Windows PowerShell (Admin)** inside the folder.
2. Paste and run the **1-line command** printed at the end of Step 1:
   ```powershell
   .\agent\scripts\install-child-agent.ps1 -ServerUrl "<URL_FROM_STEP_1>" -PublicKeyB64 "<PUBKEY_FROM_STEP_1>" -OptimizeVmRam
   ```
   *(Add `-OptimizeVmRam` on a 4–6 GB VM to turn off Hibernation, SysMain, Search Indexing, and Xbox/Telemetry bloat—frees ~1.5–2 GB RAM without touching any OpenGuard Kids services.)*
3. **Close PowerShell!** You never need to open PowerShell on the Child VM again:
   - An **`OpenGuard Kids`** shortcut is now on the Child VM Desktop (launches windowless via `pythonw.exe` as Admin).
   - **Guardy Kid Companion** opens automatically.

---

### Step 3 — Pair Without PowerShell (GUI Pairing Wizard)

1. On your **Parent Dashboard** (`http://localhost:5173`), click **`+ Ghép máy`** → enter a device name (e.g. `Child-PC`) → copy the **8-character code**.
2. On the **Child VM**, the **Guardy Pairing Window** pops up automatically (or double-click **`OpenGuard Kids`** on the Desktop):
   - Type the **8-character code** and click **`🔗 Ghép nối ngay`**.
   - Guardy verifies the Ed25519 key, stores the device token in Windows DPAPI, and switches straight into the live **Guardy Kid Companion** window + System Tray!
3. **Re-pairing anytime for a live demo:** Right-click the **OpenGuard Kids** icon in the Child VM's System Tray → click **`🔄 Ghép lại thiết bị`** to clear the old pairing and re-open the GUI Pairing Wizard.

---

## Live Demo Feature Walkthrough

Once paired, try these side-by-side (**Parent Browser** ↔ **Child VM**):

| Feature | Action on Parent Dashboard (`localhost:5173`) | What Happens on Child VM |
| :--- | :--- | :--- |
| **Live Online & Policy Sync** | Open **Tổng quan** | Device turns **Trực tuyến (Online)** and shows **Đồng bộ v1** |
| **Instant Web/DNS Blocking** | **Ứng dụng & Web → Trang web** → block `tiktok.com` or `facebook.com` | Browser is blocked via `127.0.0.1:53` AND an always-on-top **Guardy popup card** appears with a 1-click **"Báo chặn nhầm"** button |
| **Mandatory Safe Sites (NT6)** | Try blocking `tongdai111.vn` or `*.edu.vn` | Rejected (`403`) — school & emergency sites always stay accessible |
| **Real-Time Lock / Pause (<5s)** | Click **Khóa máy** (with a friendly message) or **Tạm nghỉ** | WebSocket delivers command in `<5s`; Guardy pops up a friendly **Rest-Time / Lock overlay** showing the parent's message |
| **Unlock & Bonus Time** | Click **Mở khóa** or **+15 phút** | Lock overlay closes automatically and Guardy pops up a cheerful celebration toast |
| **Two-Way Child Requests** | Open **Lời nhắn của Bé** on **Tổng quan** | Child clicks **⏰ Xin thêm giờ** or **🌐 Báo chặn nhầm** in Guardy → appears on Parent Dashboard to Approve / Reject |
| **Reports & Privacy** | Open **Báo cáo** | Live 7-day usage chart, Top Apps/Domains, safe CSV export, Audit Log, and per-child **Xóa dữ liệu** |

---

## Emergency DNS Restore & Troubleshooting

- **Internet doesn't load after killing the Agent mid-run?**  
  Run this standalone rollback script as Administrator inside the Child VM to restore original DHCP/static DNS servers immediately:
  ```powershell
  .\agent\scripts\restore-dns.ps1
  ```
- **Hardening NTFS ACLs on a shared child PC (optional production/demo step):**
  ```powershell
  .\agent\scripts\harden-acl.ps1
  ```
- **Anti-bypass browser DNS/DoH Firewall Lock (optional, reversible):**  
  Blocks browsers (Chrome, Edge, Firefox, Brave, Opera) from bypassing `127.0.0.1:53` via external port `53` or public DoH/DoQ (`1.1.1.1`, `8.8.8.8`, `9.9.9.9` on `443/853`) while keeping OpenGuard Kids' own DNS Proxy working:
  ```powershell
  .\agent\scripts\harden-firewall-dns.ps1
  # To undo cleanly:
  .\agent\scripts\harden-firewall-dns.ps1 -Revert
  ```
- **Parent forgot their password (self-hosted CLI recovery):**
  ```powershell
  .\.venv\Scripts\python.exe -m backend.scripts.reset_password --email parent@example.com --password "NewStrongPassword2026"
  ```
  *(Re-hashes with Argon2id, clears any login lockout, revokes old sessions, and logs an audit entry.)*
- **Want to preview Dashboard UI without running the Backend?**
  ```powershell
  cd dashboard
  $env:VITE_USE_MOCK = "true"
  npm run dev
  ```
  *(By default `VITE_USE_MOCK=false` connects to the real Backend via Vite's proxy.)*

---

## Real-Family Deployment (1–2 Families: Parent at Work ↔ Child at Home)

For **1–2 real families**, SQLite is already sufficient—you just need **(1) an HTTPS server reachable over the internet** and **(2) the standalone `OpenGuardKids.exe`** on the child's Windows PC (so the child's PC never needs Python or PowerShell).

### 1. Host the Unified Parent + API Server Over HTTPS (Single Origin)

FastAPI automatically serves both the built Parent Dashboard (`dashboard/dist/`) and the API + WebSocket (`/ws/agent`) from **one single HTTPS URL** (zero CORS or cookie issues on phones or work laptops):

- **Option A — Free Instant Remote Access (\$0, Cloudflare Quick Tunnel):**
  1. Install `cloudflared` once: `winget install Cloudflare.cloudflared`
  2. Run:
     ```powershell
     .\scripts\start-remote-family.ps1
     ```
  3. It builds `dashboard/dist`, opens a live `https://*.trycloudflare.com` tunnel, **auto-computes the exact TLS SPKI SHA-256 Pin (`OGK_TLS_PINS_SHA256`)**, and prints the Parent URL (open on your phone 4G or work laptop!) and the Child setup values.

- **Option B — Always-On Cloud Hosting (`Dockerfile` + `render.yaml`):**
  - Deploy directly from GitHub using the included `Dockerfile` and `render.yaml` (Render, Railway, Fly.io, or any Docker VPS) with a persistent `/data` disk for `openguard_kids.db`.
  - Set `ENVIRONMENT=production`, `ALLOWED_ORIGINS=https://your-domain.com`, `OGK_AES_GCM_KEY`, `POLICY_ED25519_PRIVATE_KEY_B64`, and `POLICY_ED25519_PUBLIC_KEY_B64` in your host's environment variables.

### 2. Build & Install Standalone `OpenGuardKids.exe` on the Child's PC (No Python Needed!)

1. **On your dev/build PC**, bundle the standalone Windows executable + installer folder:
   ```powershell
   .\agent\scripts\build-child-exe.ps1
   ```
   This produces a ready-to-copy folder: `dist\OpenGuardKids-Child-Installer\`.
2. **Copy that folder to the child's Windows PC** (USB or cloud drive) and run as Administrator once:
   ```powershell
   .\Install-OpenGuardKids.ps1 -ServerUrl "https://your-domain-or-tunnel" -PublicKeyB64 "<ED25519_PUB_B64>" -TlsPinsSha256 "<TLS_PIN>" -EnableFirewallLock
   ```
   - Installs `OpenGuardKids.exe` to `C:\Program Files\OpenGuardKids\`,
   - Registers an elevated **Auto-Start at Logon** Scheduled Task (runs automatically on every reboot with zero UAC prompt for the child),
   - Applies DoH hardening, NTFS ACLs, and optional browser DNS firewall lock,
   - Launches **Guardy Kid Companion** → opens the **GUI Pairing Wizard** so the parent just types the 8-character code once from their phone/work laptop!

---

## Running Automated Tests

```powershell
# Backend unit & security suite
.\.venv\Scripts\python.exe -m pytest backend/tests -q

# Windows Agent suite (DNS proxy, crypto, process controller, tray & Kid Companion GUI)
.\agent\venv\Scripts\python.exe -m pytest agent/tests -q

# Dashboard unit, Real-Mode API & production build
cd dashboard
npm test
npm run build
```

---

## Security & Architecture Notes

- **Privacy by design (NT1–NT6):** Only bare domains (never full URLs/query strings), app names, and durations are stored—no screenshots, keylogging, audio, or camera capture. Educational (`*.edu.vn`, `*.gov.vn`) and child helpline (`tongdai111.vn`, `sosvietnam.org`, 111/113/114/115) domains are hard-allowlisted.
- **Policy & Data Integrity:** Production Agent fails closed unless `OGK_ED25519_PUBLIC_KEY_PEM` is valid; sensitive DB fields use AES-GCM (`OGK_AES_GCM_KEY`); Parent routes enforce HttpOnly session cookies, double-submit CSRF, and `Origin` checks.
- **Production TLS:** Use HTTPS/WSS with `OGK_TLS_PINS_SHA256` (Base64 SPKI SHA-256 pins) for any non-local deployment; keep `backend/.env` and signing secrets out of Git.
- **Full Documentation & Acceptance Reports:** See `docs/BaoCao.docx` (main project report), `docs/BaoCaoKyThuatMang.pdf` (M1–M6 network technical report), `docs/FINAL_ACCEPTANCE_REPORT.md`, `docs/API_CONTRACT.md`, `docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`, `docs/THREATMODEL.md` (STRIDE + OWASP ASVS v4.0), `docs/PRIVACY.md` (incl. kid-friendly guide), and `docs/AI_USAGE.md`.
- **Automated Acceptance & Benchmark Toolkit:** Run `.\tools\acceptance\collect_evidence.ps1` to execute all automated suites (957 tests) and M4 benchmarks (35 samples/metric), writing evidence to `docs/evidence/`.
