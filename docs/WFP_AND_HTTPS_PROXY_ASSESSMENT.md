# Technical Assessment: HTTP(S) Intercepting Proxy & Windows Filtering Platform (WFP)

**Feature Scope:** F2 — *Có thì tốt: Đánh giá/mở rộng HTTP(S) proxy hoặc WFP*  
**Status:** Architectural Assessment & Blocker Record (**Intentionally NOT implemented in Đợt A**)  
**Current Active Filtering Layer:** Local UDP DNS Proxy (`127.0.0.1:53`) + SafeSearch VIP Redirection + Enterprise Browser DoH Policy (`vm-dns-hardening.ps1`) + Reversible Browser DNS/DoH Firewall Lock (`harden-firewall-dns.ps1`).

---

## 1. Executive Summary & Decision

We evaluated replacing or augmenting OpenGuard Kids' Local UDP DNS Proxy (`agent/core/dns_proxy.py`) with either:
1. A local **HTTP(S) Intercepting (MITM) Proxy**, or
2. A **Windows Filtering Platform (WFP)** kernel/callout driver.

**Decision:** Do **not** implement an HTTPS MITM proxy or WFP kernel driver in this project scope. Neither can be delivered safely, transparently, and compatibly without violating core privacy principles (NT2/NT4), breaking modern TLS/certificate-pinned applications, or requiring Microsoft WHQL/EV kernel code-signing certificates unavailable to an academic/small-family deployment.

Instead, OpenGuard Kids uses a **defense-in-depth, zero-MITM network architecture** that works cleanly in user mode:
- Local RFC 1035 UDP DNS Proxy (`127.0.0.1:53`) with 6-category dataset (200+ entries), subdomain matching, SafeSearch VIP mapping, and NT6 mandatory allowlist.
- Enterprise browser DoH disable policy (`agent/scripts/vm-dns-hardening.ps1`) + read-only runtime policy inspection (`inspect_browser_doh_policies`).
- Reversible browser-scoped outbound DNS/DoH/DoQ firewall rules (`agent/scripts/harden-firewall-dns.ps1`).
- Non-destructive periodic manual DNS tamper detection (`check_adapter_dns_status`).

---

## 2. Option A: Local HTTP(S) Intercepting Proxy — Analysis

| Dimension | Assessment |
|---|---|
| **Potential Benefit** | Could inspect HTTP `Host`/URL paths (e.g., blocking `youtube.com/shorts` while allowing `youtube.com/watch`) and render a custom HTML "Blocked by OpenGuard Kids" page directly in the browser. |
| **Windows Privileges Required** | Requires **Administrator** rights to install a custom **Root CA certificate** into `LocalMachine\Root` and configure system proxy (`WinINET` / `WinHTTP`) or transparent redirection. |
| **Privacy & NT2 Conflict (CRITICAL)** | Decrypting HTTPS traffic gives the Agent full access to **URL paths, query strings, cookies, login passwords, private messages, and banking/school portals**—directly conflicting with **NT2** (*never collect full URLs or message/document content*) and vastly expanding the attack surface if the local Root CA private key is compromised. |
| **Compatibility & Breakage Risks** | Breaks applications using **TLS Certificate Pinning** (Windows Update, Microsoft Store, Discord, Zoom, banking apps, and even OpenGuard Kids' own pinned API client), breaks HTTP/3 (QUIC over UDP 443), and creates severe security liability if the local proxy mishandles certificate validation of upstream servers. |
| **Operational Complexity** | Must maintain a full TLS terminator (e.g., `mitmproxy`/OpenSSL dynamic cert minting), handle HSTS/OCSP/ALPN/WebSockets/QUIC, and safely clean up `LocalMachine\Root` certificates and proxy settings on crash/uninstall. |

### Verdict on Option A
- **SNI-only TLS passthrough** (reading plaintext TLS ClientHello SNI without decrypting) avoids Root CA MITM, *but* modern browsers increasingly deploy **Encrypted Client Hello (ECH)**, which encrypts SNI—and SNI-only inspection provides no additional granularity over our existing Local DNS Proxy + DoH blocking while still requiring a transparent TCP redirector (WFP).
- **Full HTTPS MITM** is **rejected** on privacy (NT2) and security (Root CA liability) grounds.

---

## 3. Option B: Windows Filtering Platform (WFP) — Analysis

| Dimension | Assessment |
|---|---|
| **Potential Benefit** | Kernel/OS-level packet and ALE (`FWPM_LAYER_ALE_AUTH_CONNECT_V4/V6`) enforcement that can enforce per-process/per-IP network rules and prevent DNS/VPN/proxy bypasses regardless of browser settings. |
| **User-Mode vs. Kernel-Mode WFP** | - **User-mode WFP (`Fwpuclnt.dll` / Windows Firewall API):** Already usable via `New-NetFirewallRule` / `FwpmFilterAdd0` without a kernel driver—this is **what `agent/scripts/harden-firewall-dns.ps1` leverages** safely to block browser direct port 53 and public DoH/DoQ resolver IPs (`443/853`).<br>- **Kernel-mode WFP Callout Driver (`.sys`):** Required for deep packet inspection, transparent proxy redirection (`FWPM_LAYER_ALE_CONNECT_REDIRECT_V4`), or inline DNS/SNI payload parsing. |
| **Signing & OS Blockers (CRITICAL)** | Windows 10/11 (64-bit) with Secure Boot & HVCI (Memory Integrity) **refuses to load unsigned kernel drivers**. A WFP callout `.sys` driver requires an **Extended Validation (EV) Code Signing Certificate** + **Microsoft Hardware Dev Center (WHQL) attestation signing**. |
| **Stability Risk** | Any memory or IRQL bug in a kernel callout driver causes an immediate **BSOD (Blue Screen of Death)** or complete loss of network connectivity on the child's PC. |

### Verdict on Option B
- **User-mode WFP filtering (via Windows Firewall API):** **Adopted** in `agent/scripts/harden-firewall-dns.ps1` (safe, zero BSOD risk, reversible with `-Revert`, no kernel driver needed).
- **Kernel-mode WFP callout driver (`.sys`):** **Blocked / Out of Scope** without EV/WHQL signing infrastructure and dedicated kernel QA.

---

## 4. Summary of Blockers & Future Roadmap

| Blocker | Impact | Practical Mitigation Already Implemented |
|---|---|---|
| No EV/WHQL kernel driver signing | Cannot deploy kernel WFP callout driver on Windows 10/11 | User-mode Windows Firewall rules (`harden-firewall-dns.ps1`) + Local DNS Proxy (`127.0.0.1:53`) |
| Root CA MITM violates NT2 & breaks pinned apps | Cannot decrypt HTTPS payloads safely | Bare-domain DNS filtering + SafeSearch VIP + Guardy Kid Companion popup explaining every block (NT4) |
| Browser DoH / ECH bypasses UDP 53 | Unmanaged browsers could resolve domains over HTTPS | Enterprise DoH registry policy (`vm-dns-hardening.ps1`) + read-only DoH audit (`inspect_browser_doh_policies`) + firewall DoH IP block + DNS tamper monitor (`check_adapter_dns_status`) |

If future commercial development requires per-URL filtering (e.g., filtering specific YouTube channels) without HTTPS MITM, the recommended privacy-preserving path is an **official signed Browser Extension (Chrome/Edge/Firefox WebExtension)** governed by enterprise `ExtensionInstallForcelist` policy, keeping network decryption out of the OS entirely.
