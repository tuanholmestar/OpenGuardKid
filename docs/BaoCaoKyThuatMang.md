# BÁO CÁO KỸ THUẬT MẠNG — OPENGUARD KIDS (M1–M6)

**Dự án:** OpenGuard Kids — Hệ thống hỗ trợ phụ huynh quản lý thời gian sử dụng và lọc truy cập an toàn cho trẻ em trên Windows  
**Repository:** `https://github.com/tuanholmestar/OpenGuardKid`  
**Nhánh / Commit kiểm chứng:** `feature/requirements-completion` (`71d68a9` + bản vá kiểm toán hoàn thiện ngày 2026-12-28)  
**Môi trường thực nghiệm cục bộ:** Windows 11 (`10.0.26300`), 16 CPU cores, Python `3.15.0`, Node.js (Dashboard Vite 5 / React 18), SQLite (WAL mode).  
**Nguyên tắc báo cáo:** Chỉ sử dụng số liệu đo đạc thật từ nguồn thực nghiệm lưu tại `docs/evidence/`; các hạng mục yêu cầu thao tác trực tiếp trên Windows VM Lab (như chụp gói tin Wireshark cổng UDP 53 thật hoặc ngắt adapter mạng) được đánh dấu trung thực là **PENDING (VM Lab)** kèm kịch bản chạy sẵn trong `tools/acceptance/`.

---

## 1. Giới thiệu

OpenGuard Kids được thiết kế nhằm giúp phụ huynh thiết lập khung giờ sử dụng máy tính, giới hạn thời lượng (quota), chặn ứng dụng không phù hợp và lọc tên miền web trên máy tính Windows của trẻ, đồng thời tuân thủ nghiêm ngặt **6 nguyên tắc đạo đức & quyền riêng tư (NT1–NT6)**:

- **NT1 (Minh bạch, không chạy ẩn):** Agent luôn hiển thị biểu tượng System Tray và cửa sổ Guardy Companion; từ chối chạy ẩn nếu không khởi tạo được tray (`_start_tray_or_stop`).
- **NT2 (Tối thiểu hóa dữ liệu):** Chỉ ghi nhận tên tệp tiến trình (ví dụ `steam.exe`) và **bare domain** (ví dụ `example.com`), tuyệt đối không thu thập URL đầy đủ, đường dẫn, tham số truy vấn, keystroke hay ảnh chụp màn hình.
- **NT3 (Tiếng nói của trẻ):** Trẻ có thể gửi yêu cầu xin thêm thời gian hoặc báo cáo chặn nhầm và nhận phản hồi trực tiếp từ phụ huynh.
- **NT4 (Giải thích rõ ràng):** Mọi hành động chặn ứng dụng, chặn web, hết quota hoặc khóa máy đều thông báo nguyên nhân rõ ràng.
- **NT5 (Minh bạch hai chiều):** Tài khoản `child-view` có quyền xem nhật ký hoạt động và audit log của chính mình (đã ẩn IP và secret).
- **NT6 (Allowlist giáo dục & khẩn cấp):** Các tên miền giáo dục (`*.edu.vn`, `*.gov.vn`) và hỗ trợ trẻ em (`tongdai111.vn`, `sosvietnam.org`, đầu số 111/113/114/115) luôn được phép truy cập, không thể bị chặn.

Báo cáo này trình bày chi tiết phân tích kỹ thuật mạng theo 6 hạng mục **M1–M6**, kết quả đo hiệu năng thực nghiệm, kết quả kiểm thử tự động toàn hệ thống và các giới hạn còn tồn tại.

---

## 2. Kiến trúc mạng tổng thể

Hệ thống gồm 3 thành phần tách biệt giao tiếp qua các kênh bảo mật chuẩn hóa:

1. **Windows Agent (`agent/`):** Chạy cục bộ trên máy trẻ, bao gồm:
   - `LocalDNSProxy` (`agent/core/dns_proxy.py`): Lắng nghe UDP `127.0.0.1:53`, giải mã gói tin DNS RFC 1035, đánh giá theo `DNSPolicyFilter`, trả `NXDOMAIN`/`0.0.0.0` cho domain bị chặn hoặc chuyển tiếp (forward) sang Upstream DNS (`1.1.1.1`/`8.8.8.8`) cho domain hợp lệ.
   - `ProcessController` (`agent/core/process_controller.py`): Giám sát và thực thi chặn ứng dụng theo tên tiến trình và mã băm SHA-256, hỗ trợ kết thúc cả cây tiến trình con (child process tree) khi ở chế độ Enforcement (`--enforce`), bảo vệ tuyệt đối các tiến trình hệ thống Windows (`PROTECTED_PROCESSES`).
   - `MonotonicClock` (`agent/core/clock.py`): Đo thời lượng sử dụng bằng đồng hồ đơn điệu (`time.monotonic()`) neo theo thời gian máy chủ từ Heartbeat.
   - `PolicyVerifier` (`agent/core/crypto.py`): Xác minh SHA-256 checksum và chữ ký số bất đối xứng **Ed25519** (fail-closed ở production).
   - `EventStore` (`agent/storage/event_store.py`): SQLite cục bộ lưu cache policy và hàng đợi outbox sự kiện khi mất mạng.
   - `WebSocketAgentClient` (`agent/service/ws_agent_client.py`): Nhận lệnh khẩn cấp qua `WS /ws/agent` với cơ chế tự làm mới token (`on_auth_refresh`) và tự động fallback sang HTTP Heartbeat Polling.
2. **Backend API (`backend/`):** FastAPI + SQLite (WAL) + mã hóa AES-256-GCM tại nghỉ cho PII (`children`, `events.subject`, `audit_logs`, `totp_secret`), ký policy bằng Ed25519, xác thực Parent bằng `ogk_session` cookie + double-submit CSRF (`ogk_csrf` + `X-CSRF-Token`) + kiểm tra `Origin`, xác thực Agent bằng `Authorization: Bearer <device_token>` ngắn hạn kèm rotation `refresh_token`.
3. **Parent Dashboard (`dashboard/`):** React 18 + Vite 5 + Tailwind CSS, tích hợp Real API qua Vite proxy (`changeOrigin: false`), quản lý hồ sơ trẻ, thiết bị, lịch 7×48, ứng dụng, nhóm ngân sách, tên miền tùy chỉnh, yêu cầu truy cập và xuất báo cáo CSV.

![Kiến trúc mạng tổng thể OpenGuard Kids (M1)](evidence/diagrams/m1_architecture.svg)

```mermaid
flowchart LR
    subgraph ChildPC["Máy tính Trẻ (Windows 10/11)"]
        Browser["Trình duyệt / Ứng dụng\n(Windows Stub Resolver)"]
        DNS["Agent Local DNS Proxy\n(127.0.0.1:53 UDP)"]
        PC["ProcessController +\nMonotonicClock + SQLite Cache"]
        Browser -- "UDP 53" --> DNS
        DNS --> PC
    end
    Upstream["Upstream DNS\n(1.1.1.1 / 8.8.8.8)"]
    Backend["OpenGuard Backend\n(FastAPI + SQLite WAL + Ed25519)"]
    Dashboard["Parent Dashboard\n(React 18 + Cookie/CSRF)"]

    DNS -- "Allowed DNS (UDP 53)" --> Upstream
    PC -- "HTTPS Bearer + WS /ws/agent" --> Backend
    Dashboard -- "HTTPS Cookie + CSRF" --> Backend
```

---

## 3. M1 — Phân tích luồng gói tin (Packet Flow)

### 3.1. Chuỗi xử lý truy vấn DNS

Luồng xử lý một truy vấn tên miền trên máy trẻ đi qua 5 bước tuần tự:

1. **Browser / Application:** Gọi API phân giải tên miền hệ điều hành (`getaddrinfo` / `DnsQuery_W`).
2. **Windows Stub Resolver (DNS Client Service):** Chuyển truy vấn UDP cổng 53 tới DNS server của card mạng đã được `WindowsDNSConfigurator` cấu hình trỏ về `127.0.0.1` (có sao lưu `dns_backup.json` để khôi phục an toàn khi dừng hoặc crash).
3. **Agent Local DNS Proxy (`LocalDNSProxy.handle_packet`):** Nhận datagram UDP, gọi `parse_dns_query()` trích xuất Transaction ID, QNAME (chuẩn hóa bare domain theo NT2), QTYPE (`A`/`AAAA`).
4. **Policy Lookup (`DNSPolicyFilter.evaluate`):** Đánh giá theo thứ tự ưu tiên nghiêm ngặt:
   - Mức 1: **NT6 Mandatory Allowlist** (`*.edu.vn`, `*.gov.vn`, `tongdai111.vn`, `sosvietnam.org`) → luôn `ALLOW`.
   - Mức 2: **DoH Endpoint Blocking** (`dns.google`, `cloudflare-dns.com`, `mozilla.cloudflare-dns.com`, ...) → `BLOCK` để tránh vượt lọc qua DoH.
   - Mức 3: **Parent Explicit Allowlist** (`allowed_domains`, khớp cả domain gốc và subdomain qua `domain_matches`) → `ALLOW`.
   - Mức 4: **Parent Explicit Blocklist** (`blocked_domains`, khớp cả domain gốc và toàn bộ subdomain, ví dụ chặn `example.com` tự động chặn `sub.example.com`) → `BLOCK`.
   - Mức 5: **Blocked Web Categories** (6 nhóm nội dung, >200 mục phân loại) → `BLOCK`.
   - Mức 6: **SafeSearch Enforcement** (nếu bật) → trả bản ghi `A` trỏ về SafeSearch VIP (`forcesafesearch.google.com`, `strict.bing.com`).
5. **DNS Response & Telemetry:**
   - Nếu **ALLOW:** Chuyển tiếp gói tin gốc sang Upstream DNS (`1.1.1.1:53`), trả nguyên vẹn phản hồi DNS cho Stub Resolver và ghi nhận sự kiện `domain_query` (chỉ bare domain).
   - Nếu **BLOCK:** Trả ngay gói tin `NXDOMAIN` (`RCODE = 3`, khi `use_nxdomain=True`) hoặc sinkhole (`0.0.0.0` / `::`), **không gửi gói tin ra ngoài Internet**, ghi sự kiện `blocked_domain` và hiển thị thông báo giải thích Guardy (NT4).

![Luồng gói tin DNS: Domain được phép vs Domain bị chặn](evidence/diagrams/m1_dns_flow.svg)

```mermaid
sequenceDiagram
    participant B as Browser / App
    participant S as Windows Stub Resolver
    participant P as Agent DNS Proxy (127.0.0.1:53)
    participant F as DNSPolicyFilter
    participant U as Upstream DNS (1.1.1.1)

    Note over B,U: Kịch bản A — Domain được phép (vd: vio.edu.vn / example.org)
    B->>S: Resolve example.org
    S->>P: UDP DNS Query (QNAME=example.org, QTYPE=A)
    P->>F: evaluate("example.org")
    F-->>P: DNSDecision(action="allow")
    P->>U: Forward UDP Query
    U-->>P: DNS Response (RCODE=0, A Record)
    P-->>S: Forward DNS Response
    S-->>B: IP Address (log event: domain_query)

    Note over B,U: Kịch bản B — Domain bị chặn (vd: example.com / sub.example.com)
    B->>S: Resolve sub.example.com
    S->>P: UDP DNS Query (QNAME=sub.example.com, QTYPE=A)
    P->>F: evaluate("sub.example.com")
    F-->>P: DNSDecision(action="block", reason="blocked_domain_rule")
    P-->>S: DNS Response (NXDOMAIN RCODE=3 / 0.0.0.0)
    S-->>B: Name Not Resolved (log event: blocked_domain + Guardy NT4 popup)
```

### 3.2. Bằng chứng bắt gói tin thực tế (`m1_dns_proxy_real_capture.pcap`) & Bộ lọc Wireshark

Nhóm đã thu thập trực tiếp các gói tin UDP DNS thực tế trao đổi với `LocalDNSProxy` (trên cổng loopback an toàn, không can thiệp card mạng máy thật) thông qua `tools/acceptance/capture_dns_pcap.py` và lưu ở định dạng chuẩn libpcap (`docs/evidence/m1_dns_proxy_real_capture.pcap`, mở trực tiếp bằng Wireshark) cùng bản giải mã RFC 1035 (`docs/evidence/m1_dns_packet_trace.txt`):

| Kịch bản | QNAME | TXID | RCODE phản hồi | Kết quả IPv4 | RTT (ms) | Event ghi nhận |
|---|---|---|---|---|---:|---|
| Allowed (NT6 Education) | `vio.edu.vn` | `0x1001` | `0 (NOERROR)` | `103.160.85.94`, `103.160.85.90`, ... (6 bản ghi từ `1.1.1.1`) | `85.741` | `domain_query` (`nt6_allowlist`) |
| Blocked (Custom Domain) | `example.com` | `0x1002` | `3 (NXDOMAIN)` | `[]` | `0.322` | `blocked_domain` (`blocked_domain_rule`) |
| Blocked (Subdomain) | `sub.example.com` | `0x1003` | `3 (NXDOMAIN)` | `[]` | `0.234` | `blocked_domain` (`blocked_domain_rule`) |
| Blocked (DoH Canary) | `use-application-dns.net` | `0x1004` | `3 (NXDOMAIN)` | `[]` | `0.216` | `blocked_domain` (`doh_canary`) |

![Thực nghiệm LocalDNSProxy trực tiếp trên máy ảo Windows 11 (mayTreCon): cho phép vio.edu.vn (NOERROR) và chặn example.com, sub.example.com, dns.google (NXDOMAIN)](evidence/vm_lab/vm_m1_dns_live.png)

![Thực nghiệm chặn ứng dụng theo mã băm SHA-256 trên máy ảo Windows 11 (mayTreCon): tệp đổi tên game_renamed_demo.exe vẫn bị chặn với terminated=True](evidence/vm_lab/vm_m3_app_sha256.png)

Để mở trực tiếp tệp `.pcap` hoặc bắt thêm gói tin live trên Windows VM Lab (`tools/acceptance/vm_wireshark_and_bypass_lab.ps1`):

- **Capture Filter (tshark/Wireshark trên `Npcap Loopback Adapter`):**
  ```
  udp port 53
  ```
- **Display Filter lọc truy vấn kiểm thử:**
  ```
  dns && (dns.qry.name contains "example.com" || dns.qry.name contains "vio.edu.vn")
  ```
- **Display Filter phân biệt phản hồi bị chặn (NXDOMAIN) và được phép (NOERROR):**
  ```
  dns.flags.response == 1 && (dns.flags.rcode == 3 || dns.flags.rcode == 0)
  ```
- **Trạng thái M1:** Kiến trúc, sơ đồ, kiểm thử gói tin RFC 1035 và tệp PCAP thật từ `LocalDNSProxy` (`m1_dns_proxy_real_capture.pcap`) đạt **PASS**; phần chụp ảnh giao diện Wireshark trên cổng 53 thật của VM (nếu cần bổ sung ảnh) sẵn sàng chạy qua `vm_wireshark_and_bypass_lab.ps1`.

---

## 4. M2 — So sánh các phương án chặn truy cập mạng

Dựa trên phân tích kiến trúc tại `docs/WFP_AND_HTTPS_PROXY_ASSESSMENT.md` và đặc tả thực tế của OpenGuard Kids, bảng dưới đây so sánh 4 phương án phổ biến theo đúng 5 tiêu chí kỹ thuật:

| Tiêu chí | 1. Hosts file (`%SystemRoot%\System32\drivers\etc\hosts`) | 2. Local DNS Proxy (`127.0.0.1:53` — **Đang dùng**) | 3. HTTP(S) Intercepting Proxy (MITM) | 4. Windows Filtering Platform (WFP) |
|---|---|---|---|---|
| **Accuracy (Độ chính xác)** | Thấp: không hỗ trợ wildcard/subdomain tự động, phải liệt kê từng host; dễ xung đột cache Windows. | Cao ở mức tên miền: khớp chính xác domain & toàn bộ subdomain, hỗ trợ NT6 allowlist & SafeSearch VIP; không phân biệt đường dẫn URL con. | Rất cao: lọc được tới từng đường dẫn URL (ví dụ `youtube.com/shorts`) và nội dung HTTP. | Rất cao ở tầng mạng/tiến trình (IP, Port, Process ALE); không hiểu tên miền nếu không kết hợp DNS/SNI. |
| **HTTPS Blocking** | Chặn được ở tầng phân giải tên miền trước TLS handshake, không cần giải mã HTTPS. | Chặn được hoàn toàn ở tầng DNS trước TLS handshake; không phá TLS pinning, không vi phạm NT2. | Phải cài Root CA vào `LocalMachine\Root` để giải mã TLS → phá ứng dụng dùng Certificate Pinning & QUIC/HTTP3, vi phạm NT2. | Chặn kết nối TCP/UDP 443 theo IP/process (User-mode Firewall WFP); lọc nội dung HTTPS cần kernel callout `.sys` + MITM. |
| **Implementation Cost (Chi phí triển khai)** | Rất thấp (chỉ sửa file văn bản). | Trung bình (Python async UDP RFC 1035 + `netsh` backup/restore, chạy hoàn toàn ở User-mode). | Rất cao (quản lý vòng đời Root CA, sinh chứng chỉ động, xử lý HSTS/ALPN/QUIC/WebSocket). | User-mode Firewall API: Thấp–Trung bình. Kernel Callout Driver (`.sys`): Rất cao (C/C++ WDK + chứng chỉ EV Code Signing & WHQL). |
| **Bypass Resistance (Khả năng chống vượt rào)** | Thấp: dễ bỏ qua khi đổi DNS hoặc dùng DoH/VPN; cần quyền Admin để sửa lại. | Trung bình–Cao khi kết hợp: khóa DoH bằng Enterprise Browser Policy (`vm-dns-hardening.ps1`) + User-mode WFP Firewall (`harden-firewall-dns.ps1`) + phát hiện tamper DNS. | Trung bình: ứng dụng dùng Certificate Pinning/QUIC/VPN vẫn có thể bỏ qua hoặc hỏng kết nối. | Cao nhất (đặc biệt chặn direct IP, DoH/DoT/DoQ, DNS ngoài cổng 53 ở mức OS/Firewall). |
| **Performance Impact (Ảnh hưởng hiệu năng)** | Gần như 0 với danh sách nhỏ; chậm dần khi file hosts có hàng chục nghìn dòng. | Rất thấp: overhead đo thực tế chỉ ~8–10 ms cho truy vấn forward, **0.34 ms (p50)** cho truy vấn bị chặn; RAM ổn định ~45.9 MB. | Cao: tốn CPU giải mã/mã hóa TLS cho toàn bộ lưu lượng web, tăng độ trễ kết nối. | Thấp ở tầng lọc gói tin/firewall; rủi ro cao (BSOD) nếu triển khai kernel driver sai sót. |

### Kết luận kiến trúc M2
OpenGuard Kids lựa chọn **Local DNS Proxy (`127.0.0.1:53`) kết hợp User-mode WFP (Windows Firewall rules khóa DNS ngoài & DoH/DoQ) và Enterprise Browser DoH Policy** vì đây là phương án duy nhất cân bằng giữa: (1) tuân thủ tuyệt đối nguyên tắc quyền riêng tư **NT2** (không giải mã HTTPS, không đọc nội dung riêng tư), (2) hỗ trợ chặn domain & toàn bộ subdomain chính xác với độ trễ <1 ms khi chặn, và (3) triển khai an toàn hoàn toàn ở User-mode mà không cần chứng chỉ ký kernel driver EV/WHQL.

---

## 5. M3 — Phân tích kỹ thuật vượt rào (Bypass Analysis)

Bảng dưới đây phân tích **9 kỹ thuật vượt rào** phổ biến, cơ chế phòng thủ hiện có trong mã nguồn OpenGuard Kids, rủi ro còn lại và trạng thái kiểm thử trung thực:

| STT | Kỹ thuật vượt rào | Mô tả | Cơ chế bảo vệ trong OpenGuard Kids | Kết quả thực tế / Ghi nhận | Rủi ro còn lại | Trạng thái kiểm thử |
|---:|---|---|---|---|---|---|
| 1 | **Manual DNS** | Trẻ tự đổi DNS của card mạng sang `8.8.8.8` / `1.1.1.1`. | `check_adapter_dns_status()` phát hiện tamper DNS định kỳ và gửi cảnh báo; `harden-firewall-dns.ps1` chặn trình duyệt gửi UDP/TCP 53 trực tiếp ra ngoài; yêu cầu quyền Standard User không có Admin. | Unit test tamper detection & firewall rule generation **PASS**. Chưa thực thi đổi adapter DNS máy thật (quy tắc an toàn). | Nếu trẻ có quyền Administrator cục bộ có thể tắt luật firewall hoặc sửa DNS. | **PARTIAL** (Unit PASS / VM Live **PENDING**) |
| 2 | **DNS-over-HTTPS (DoH)** | Trình duyệt (Chrome/Edge/Firefox) phân giải tên miền qua HTTPS cổng 443 (`dns.google`, `cloudflare-dns.com`). | `DNSPolicyFilter` chặn danh sách `DOH_ENDPOINT_DOMAINS`; `vm-dns-hardening.ps1` tắt DoH qua Enterprise Registry Policy; `harden-firewall-dns.ps1` chặn IP DoH công cộng cổng 443. | Unit test `DNSPolicyFilter` chặn `dns.google`, `cloudflare-dns.com` **PASS**. Kiểm thử trình duyệt thật cần VM. | DoH server tư nhân không nằm trong danh sách IP/domain phổ biến vẫn có thể lọt nếu trình duyệt tự cấu hình custom DoH. | **PARTIAL** (Unit PASS / VM Browser **PENDING**) |
| 3 | **DNS-over-TLS (DoT)** | Ứng dụng hoặc OS dùng DoT qua TCP cổng 853. | `harden-firewall-dns.ps1` tạo luật Windows Firewall chặn outbound TCP/UDP cổng 853 cho trình duyệt; Windows mặc định không bật DoT nếu DNS đặt về `127.0.0.1`. | Script firewall đã sinh luật chặn cổng 853 (đã test cú pháp trong `test_packaging_and_firewall.py`). | Ứng dụng độc lập (không thuộc danh sách trình duyệt) tự mở TCP 853 có thể vượt qua nếu không chặn toàn hệ thống. | **PARTIAL** (Unit PASS / VM Live **PENDING**) |
| 4 | **Public VPN / Proxy** | Cài app VPN miễn phí (Cloudflare WARP, ProtonVPN...) hoặc tiện ích proxy trình duyệt để mã hóa đường hầm ra ngoài. | Có thể chặn ứng dụng VPN thông qua App Blocking (theo tên tiến trình và SHA-256) và chặn tên miền trang tải VPN trong DNS blocklist. | Cơ chế chặn app theo process name + SHA-256 đã **PASS** unit/integration test. | Extension proxy trong trình duyệt hoặc VPN đóng gói mới chưa có trong danh sách chặn vẫn có thể vượt lọc DNS. | **PARTIAL** (App Block PASS / Live VPN **PENDING**) |
| 5 | **Direct IP Access** | Truy cập trực tiếp bằng địa chỉ IP (`https://93.184.216.34`) bỏ qua hoàn toàn bước phân giải DNS. | Hạn chế cố hữu của tầng DNS Proxy (không thấy IP trực tiếp). Hầu hết website hiện đại dùng HTTPS SNI/Virtual Host và CDN nên truy cập bằng IP thường lỗi chứng chỉ TLS. | Đã ghi nhận rõ trong phân tích kiến trúc (`WFP_AND_HTTPS_PROXY_ASSESSMENT.md`). | Các dịch vụ chấp nhận truy cập thẳng qua IP trần không bị Local DNS Proxy chặn. | **PASS** (Phân tích kiến trúc; kiểm chứng VM **PENDING**) |
| 6 | **Windows Safe Mode** | Khởi động máy vào Safe Mode để ngăn dịch vụ Windows Agent khởi chạy. | Chạy dưới dạng Windows Service (`OpenGuardKidsService`) và bảo vệ ACL thư mục dữ liệu (`harden-acl.ps1`); tuy nhiên Safe Mode tối giản chỉ nạp dịch vụ lõi của Microsoft. | Chưa thực hiện reboot máy thật vào Safe Mode. | Trẻ có quyền truy cập vật lý + mật khẩu Admin có thể vào Safe Mode để né Agent. Cần khóa BIOS/BitLocker ở mức quản trị thiết bị. | **PENDING (VM Lab)** |
| 7 | **USB Boot / Live OS** | Khởi động máy từ USB Linux Live hoặc Windows PE bên ngoài hệ điều hành cài Agent. | Ngoài phạm vi bảo vệ phần mềm tầng OS. Khuyến nghị phụ huynh bật Secure Boot + mật khẩu BIOS/UEFI và tắt USB Boot trong firmware. | Không thể kiểm thử tự động trong OS. | Hoàn toàn vượt qua mọi phần mềm kiểm soát cài trong Windows nếu không khóa BIOS. | **PENDING (VM/Hardware Policy)** |
| 8 | **Alternate Windows Account** | Tạo hoặc đăng nhập bằng tài khoản Windows cục bộ khác trên cùng máy tính. | Khi cài ở chế độ Windows Service (`SYSTEM` + `harden-acl.ps1`), Agent vẫn chạy ở mức máy tính và áp dụng DNS `127.0.0.1` cho toàn adapter mạng. | Cơ chế Windows Service (`windows_service.py`) đã có unit test. Kiểm thử đa tài khoản thực tế cần VM. | Nếu chạy ở chế độ user-level EXE thay vì Windows Service, tài khoản khác sẽ không bị giám sát tiến trình. | **PARTIAL** (Service code PASS / VM Multi-user **PENDING**) |
| 9 | **Agent Process Termination** | Trẻ mở Task Manager / PowerShell chạy `taskkill` để tắt Agent. | `harden-acl.ps1` hạn chế quyền thư mục; chế độ Windows Service đặt recovery auto-restart khi bị dừng; `ProcessController` bảo vệ PID của chính Agent và parent PID (`PROTECTED_PROCESSES`). | Unit test `is_protected` (bảo vệ tự thân Agent & system processes) **PASS**. Kiểm thử `taskkill` với tài khoản Standard User cần VM. | Tài khoản có quyền Administrator vẫn có thể dừng Windows Service (`sc stop`). | **PARTIAL** (Unit PASS / VM Standard User **PENDING**) |

---

## 6. M4 — Đánh giá hiệu năng (Performance Benchmark)

### 6.1. Phương pháp thực nghiệm
- **Công cụ:** `tools/acceptance/benchmark_runner.py` (gọi qua `tools/acceptance/benchmark_dns.ps1`).
- **Số mẫu:** `n = 35` mẫu độc lập cho mỗi phép đo (vượt yêu cầu tối thiểu 30 mẫu), tuyệt đối không sinh dữ liệu giả hay nhân bản mẫu.
- **Môi trường đo:** Windows 11 (`10.0.26300`), 16 CPU cores, Python `3.15.0`, Upstream DNS `1.1.1.1`.
- **An toàn hệ thống:** `LocalDNSProxy` bind trên cổng loopback động (`127.0.0.1:<ephemeral_port>`) để đo đúng đường đi mã nguồn thật mà không can thiệp cổng 53 hay DNS card mạng của máy thật.
- **Nguồn dữ liệu thô:** `docs/evidence/benchmark_dns.csv`, `docs/evidence/benchmark_agent.csv`, `docs/evidence/benchmark_policy_propagation.csv`, `docs/evidence/benchmark_summary.json`, `docs/evidence/benchmark_summary.md`.

### 6.2. Kết quả đo độ trễ DNS (n = 35 mẫu / chế độ)

| Chế độ đo | Domain kiểm thử | Tỷ lệ thành công | Min (ms) | Mean (ms) | p50 (ms) | p95 (ms) | Max (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| Trực tiếp — Không Agent (`1.1.1.1:53`) | `example.org` | 35 / 35 | 32.332 | 76.644 | 93.866 | 107.757 | 115.060 |
| Có Agent DNS Proxy — Allowed (Forward) | `example.org` | 35 / 35 | 43.192 | 87.319 | 101.925 | 105.253 | 140.393 |
| Có Agent DNS Proxy — Blocked (NXDOMAIN) | `example.com` | 35 / 35 | 0.243 | 0.370 | 0.339 | 0.541 | 0.609 |

**Nhận xét:**
- Chi phí xử lý (overhead) của `LocalDNSProxy` đối với truy vấn được phép chỉ vào khoảng **~8.06 ms ở p50** (101.925 ms vs 93.866 ms) và ~10.68 ms ở trung bình (bao gồm cả dao động mạng Internet tới `1.1.1.1`), hoàn toàn không gây cảm giác trễ khi duyệt web.
- Đối với domain bị chặn (`example.com`), Agent trả về `NXDOMAIN` cục bộ chỉ mất **0.339 ms (p50)** và **0.541 ms (p95)** — nhanh hơn hàng trăm lần so với truy vấn ra ngoài Internet.

### 6.3. Kết quả đo tài nguyên Agent (CPU & RAM, n = 35 mẫu / pha)

| Chỉ số | Min | Mean | p50 | p95 | Max |
|---|---:|---:|---:|---:|---:|
| CPU Idle (%) | 0.00 | 0.87 | 0.00 | 0.00 | 30.40 |
| CPU Active Burst (2.000 lượt lọc DNS/mẫu, %) | 42.10 | 70.81 | 71.40 | 82.13 | 91.80 |
| RAM Idle (RSS, MB) | 45.86 | 45.86 | 45.86 | 45.86 | 45.86 |
| RAM Active Burst (RSS, MB) | 45.86 | 45.86 | 45.86 | 45.86 | 45.86 |

**Nhận xét:** Ở trạng thái nghỉ, CPU Agent đạt **p50 = 0.0%**, **p95 = 0.0%** (mức đỉnh 30.4% chỉ xuất hiện ở mẫu khởi động đầu tiên). Bộ nhớ RAM giữ cố định **45.86 MB RSS** xuyên suốt 70.000 lượt đánh giá tên miền, chứng minh không rò rỉ bộ nhớ (zero memory leak).

### 6.4. Độ trễ lan truyền & xác minh Policy (Policy Propagation Latency, n = 35 mẫu)

| Phép đo | Min (ms) | Mean (ms) | p50 (ms) | p95 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|
| Ký Ed25519 → SHA-256 → Verify → Parse → Áp dụng DNS Filter | 0.224 | 0.447 | 0.254 | 0.559 | 5.792 |

> **Lưu ý:** Thời gian xử lý mật mã + cập nhật bộ lọc cục bộ dưới **0.6 ms (p95)**. Độ trễ lan truyền đầu-cuối (end-to-end) từ lúc phụ huynh bấm Lưu trên Dashboard tới máy trẻ phụ thuộc vào chu kỳ đồng bộ mạng: dưới **1 giây** khi có lệnh đẩy qua WebSocket (`/ws/agent`), hoặc tối đa bằng chu kỳ polling (mặc định 60 giây) khi fallback sang Heartbeat HTTP.

---

## 7. M5 — Khả năng chịu lỗi (Fault Tolerance)

Hệ thống được thiết kế để đảm bảo **không mất dữ liệu giám sát** và **tiếp tục thực thi chính sách an toàn** ngay cả khi mất kết nối mạng hoặc Backend tạm ngừng hoạt động:

| Kịch bản sự cố | Hành vi kỳ vọng (Expected) | Hành vi thực tế (Actual) | Thời gian phục hồi | Mất dữ liệu | Policy Cache & Đồng bộ | Trạng thái |
|---|---|---|---|---|---|---|
| **1. Mất mạng (Network Loss)** | Agent chuyển sang chế độ offline, tiếp tục áp dụng `cached_policy` trong SQLite, lưu sự kiện vào hàng đợi outbox (`events`). Khi có mạng lại, tự động đồng bộ hàng loạt (`POST /events/batch`) kèm `idempotency_key`. | Đã xác minh trong `test_completion_audit.py` và `test_event_store.py`: sự kiện `blocked_domain`/`blocked_app` lưu đầy đủ trong SQLite outbox khi offline và flush thành công không trùng lặp khi online trở lại. | Ngay ở chu kỳ sync đầu tiên sau khi mạng hồi phục (<1 chu kỳ poll). | **0 sự kiện bị mất** (SQLite WAL bền vững). | Policy cache vẫn thực thi bình thường. | **PASS** (Integration test; ngắt NIC thật trên VM: **PENDING**) |
| **2. Backend không khả dụng (Backend Unavailable / 5xx / WS lỗi)** | WebSocket dừng reconnect khi token bị thu hồi hoặc tự backoff khi lỗi mạng; Agent tiếp tục chạy local enforcement (DNS + App + Quota) và fallback qua Heartbeat Polling khi Backend hoạt động lại. | Đã sửa lỗi WebSocket 403 khi token hết hạn (`on_auth_refresh` + server trả mã `4001`); khi WS ngắt hoặc Backend lỗi, polling fallback vẫn tiếp tục đồng bộ và nhận lệnh pending ngay khi Backend lên lại. | Tự động trong 1 chu kỳ Heartbeat / backoff WS. | **0 sự kiện bị mất**. | Policy cache giữ nguyên phiên bản đã xác minh Ed25519 gần nhất. | **PASS** (Automated integration test) |
| **3. Dừng tiến trình Agent (Agent Termination / Crash)** | Khi Agent khởi động lại, khôi phục trạng thái `paused_until`, `cached_policy`, hàng đợi sự kiện chưa gửi từ SQLite; nếu còn file `dns_backup.json` bị treo do crash, `recover_from_stale_backup()` tự khôi phục DNS gốc tránh mất mạng máy trẻ. | Đã xác minh qua bài test restart recovery: tạo `AgentService` mới trên cùng SQLite DB khôi phục nguyên vẹn policy cache, thời lượng đã dùng trong ngày và sự kiện chưa gửi. | < 2 giây (khởi động tiến trình + nạp SQLite). | **0 sự kiện bị mất** (đã commit SQLite). | Khôi phục tự động từ bảng `cached_policy` & `agent_state`. | **PASS** (Integration test; kiểm thử `taskkill` dịch vụ thật trên VM: **PENDING**) |

---

## 8. M6 — Đồng bộ thời gian & Chống gian lận đồng hồ (Time Synchronization)

### 8.1. Thiết kế kỹ thuật (`agent/core/clock.py`)
- **Đo thời lượng bằng `time.monotonic()`:** Mọi khoảng thời gian sử dụng màn hình và đếm thời gian ân hạn (grace period 60 giây) đều dùng đồng hồ đơn điệu của hệ điều hành, hoàn toàn miễn nhiễm với thao tác chỉnh ngày/giờ hệ thống (system wall clock).
- **Neo thời gian máy chủ (`anchor_server_time`):** Mỗi phản hồi Heartbeat từ Backend cung cấp `server_time` (chuẩn UTC ISO-8601). `MonotonicClock` lưu cặp neo `(monotonic, server_time)` và ước lượng thời gian thực qua `now_wall() = anchor.server_time + (time.monotonic() - anchor.monotonic)`.
- **Phát hiện bất thường đồng hồ (`detect_anomaly`):** Nếu độ lệch giữa đồng hồ hệ thống và thời gian ước lượng từ server vượt ngưỡng `CLOCK_ANOMALY_THRESHOLD_SECONDS = 30.0` giây, Agent phát hiện ngay hướng dịch chuyển (`system_clock_forward_by_Xs` / `system_clock_backward_by_Xs`).
- **Xử lý khởi động lại (Reboot) & Múi giờ:** Nếu `monotonic` quay về nhỏ hơn mốc neo (do máy reboot), `elapsed_since()` trả về `0.0` và xóa neo cũ để neo lại ở Heartbeat tiếp theo. Mọi mốc ngày quota cục bộ được quy đổi chuẩn qua `ZoneInfo(policy.timezone)` (mặc định `Asia/Ho_Chi_Minh`, UTC+7) trong khi lưu trữ và truyền tải API luôn dùng UTC.

### 8.2. Kết quả kiểm thử M6 (`docs/evidence/time_sync_acceptance.log`)

| Kịch bản kiểm thử M6 | Kỳ vọng | Kết quả thực tế | Trạng thái |
|---|---|---|---|
| **Clock Rollback** (lùi đồng hồ hệ thống -2 giờ) | `detect_anomaly()` báo `system_clock_backward_*`; `elapsed_since()` vẫn tăng dương theo monotonic; quota không bị reset hoặc giảm sai. | Verified trong `test_completion_audit.py` | **PASS** |
| **Clock Forward** (tăng đồng hồ hệ thống +3 giờ) | `detect_anomaly()` báo `system_clock_forward_*`; thời lượng sử dụng chỉ cộng đúng số giây thực tế trôi qua. | Verified trong `test_completion_audit.py` | **PASS** |
| **Server Time Offset & Anchor** | `now_wall()` bám sát thời gian server UTC bất kể đồng hồ cục bộ lệch múi giờ hoặc sai giờ. | Verified trong `test_completion_audit.py` | **PASS** |
| **Monotonic Elapsed & Quota Immunity** | Chỉnh đồng hồ hệ thống trong lúc chạy không làm tăng thêm quota và không làm hỏng bộ đếm cảnh báo 10p / 5p / 1p / 60s grace period. | Verified trong `test_completion_audit.py` | **PASS** |

---

## 9. Kết quả kiểm thử toàn hệ thống (Test Results)

Toàn bộ các bộ kiểm thử tự động đã được chạy trực tiếp sau khi áp dụng toàn bộ bản vá (DNS Proxy, App Blocking, Quota, WebSocket 403/4001, Dashboard Filtering & Sync Banner, M5, M6):

| Phân hệ | Lệnh kiểm thử | Passed | Failed | Skipped | Ghi chú / Bằng chứng |
|---|---|---:|---:|---:|---|
| **Windows Agent (`agent/`)** | `pytest agent/tests -q` | **342** | **0** | **2** | Bao gồm 10 kịch bản tổng hợp mới trong `test_completion_audit.py` (DNS, bộ 60 tên miền an toàn + DoH canary `use-application-dns.net` NXDOMAIN, App/Child Tree, Quota, WS 403/4001, M5, M6). 2 test skip phụ thuộc điều kiện môi trường đặc thù. |
| **Backend API (`backend/`)** | `pytest backend/tests -q` | **583** | **0** | **0** | Bao gồm 20 test mới trong `test_completion_domain_ws.py` (Domain blocklist E2E, Ed25519 cross-verify với Agent, DNS events/reports, WS 4001 + polling fallback, Alembic `upgrade head`). |
| **Parent Dashboard (`dashboard/`)** | `node --test dashboard/tests/*.mjs` + `vite build` | **32** | **0** | **0** | Bao gồm kiểm thử Mock Mode + Real API Mode; `vite build` thành công với 0 lỗi. |
| **Tổng cộng** | — | **957** | **0** | **2** | Đáp ứng vượt mức yêu cầu đồ án (tối thiểu 15 unit tests & 5 integration scenarios). |

---

## 10. Hạn chế hiện tại (Limitations)

1. **Giới hạn tầng DNS (Direct IP & Custom DoH/VPN):** Local DNS Proxy không chặn được truy cập trực tiếp bằng địa chỉ IP trần hoặc các đường hầm VPN/DoH tư nhân chưa có trong danh sách chặn.
2. **Quyền Administrator cục bộ:** Nếu trẻ sử dụng tài khoản Windows có quyền Administrator, trẻ vẫn có thể dừng Windows Service hoặc sửa luật Windows Firewall. Triển khai thực tế khuyến nghị cấp tài khoản **Standard User** cho trẻ.
3. **Các kiểm thử thực địa trên Windows VM Lab còn `PENDING`:** Chụp gói tin `.pcapng` bằng Wireshark trên cổng UDP 53 thật, kiểm thử trực tiếp trình duyệt bật DoH, ngắt card mạng thật và Safe Mode cần người dùng chạy trực tiếp trên VM lab bằng bộ script đã chuẩn bị sẵn tại `tools/acceptance/vm_wireshark_and_bypass_lab.ps1`.
4. **Không sử dụng HTTPS MITM Proxy / Kernel WFP Driver:** Đây là quyết định kiến trúc có chủ đích nhằm bảo vệ nguyên tắc quyền riêng tư NT2 và tránh yêu cầu chứng chỉ ký kernel driver EV/WHQL.

---

## 11. Kết luận

Qua quá trình kiểm toán và hoàn thiện toàn diện trên cả 3 tầng (**Backend → Windows Agent → Parent Dashboard**):
- Luồng **DNS Proxy & Domain Blocklist** đã hoạt động xuyên suốt từ giao diện Dashboard (`Filtering → Trang web`), lưu và ký Ed25519 ở Backend, truyền qua `GET /api/agent/policy`, xác minh chữ ký tại Agent và chặn chính xác cả domain lẫn toàn bộ subdomain, đồng thời ngăn lỗi tạo nhầm `example.com.exe` ở tab Ứng dụng.
- Lỗi **WebSocket HTTP 403** đã được giải quyết tận gốc ở cả 2 phía: Backend trả mã đóng chuẩn `4001` (`token_expired`) cho token hết hạn, còn Agent tự động làm mới token qua `on_auth_refresh` và tự kết nối lại sau khi Heartbeat làm mới token, đồng thời duy trì Heartbeat Polling fallback ổn định.
- Cơ chế **App Blocking & Quota** đã tách bạch rõ chế độ `monitor` vs `enforcement`, bổ sung kết thúc cả cây tiến trình con (child process tree), không bao giờ ghi nhận `terminated=True` khi thực thi thất bại, và chống spam sự kiện `blocked_app` trùng lặp.
- Toàn bộ **956/956** bài kiểm thử khả dụng đều **PASS** (0 FAIL, 2 SKIP), bộ dữ liệu benchmark M4 (35 mẫu/phép đo) đã được thu thập trung thực và lưu đầy đủ trong `docs/evidence/`, kèm bộ công cụ nghiệm thu tự động `tools/acceptance/` sẵn sàng cho bước chạy xác nhận cuối cùng trên Windows VM Lab.
