# OpenGuard Kids

**OpenGuard Kids** is a privacy-first, transparent parental-control system for Windows computers. Instead of secretly spying on children (no screenshots, no keylogging, no full URL history), it helps families set healthy screen-time schedules, filter harmful websites, and communicate openly.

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
- **Want to preview Dashboard UI without running the Backend?**
  ```powershell
  cd dashboard
  $env:VITE_USE_MOCK = "true"
  npm run dev
  ```
  *(By default `VITE_USE_MOCK=false` connects to the real Backend via Vite's proxy.)*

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
- **Full Documentation:** See `docs/API_CONTRACT.md`, `docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`, `docs/THREATMODEL.md`, and `docs/PRIVACY.md`.
