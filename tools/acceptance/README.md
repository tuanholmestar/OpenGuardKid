# OpenGuard Kids — Bộ Công Cụ Nghiệm Thu Tự Động (`tools/acceptance/`)

Tất cả script dưới đây đều an toàn để chạy lại nhiều lần, tự động ghi log vào `docs/evidence/`, trả về exit code rõ ràng (`0` = PASS, `!= 0` = FAIL), và **không tự thay đổi cấu hình mạng/firewall máy thật**.

## 1. Chạy nhanh trên máy local (An toàn, không đụng cấu hình mạng)

```powershell
# Chạy toàn bộ test suite (Agent + Backend + Dashboard) và xuất log
.\tools\acceptance\run_all_tests.ps1

# Chạy benchmark M4 (35 mẫu/phép đo: DNS không Agent vs có Agent, CPU/RAM, Policy propagation)
.\tools\acceptance\benchmark_dns.ps1 -Samples 35

# Hoặc gom toàn bộ bằng chứng tự động trong 1 lệnh
.\tools\acceptance\collect_evidence.ps1
```

## 2. Chạy từng hạng mục nghiệm thu riêng

| Script | Mục tiêu |
|---|---|
| `run_all_tests.ps1` | Toàn bộ unit + integration tests (Agent, Backend, Dashboard) |
| `test_dns_proxy.ps1` | Kiểm tra Local DNS Proxy (`-LivePort53` khi chạy trên VM có UDP 53) |
| `test_app_blocking.ps1` | Kiểm tra ProcessController, SHA-256, monitor vs enforcement mode |
| `benchmark_dns.ps1` | Đo độ trễ DNS không Agent vs có Agent (p50/p95, CSV/JSON/MD) |
| `benchmark_agent.ps1` | Đo CPU/RAM idle & active burst, Policy propagation latency |
| `test_policy_sync.ps1` | Kiểm tra Ed25519 signing/verification, WebSocket & polling fallback |
| `test_fault_tolerance.ps1` | Kiểm tra M5 (offline SQLite outbox, cached policy, recovery) |
| `test_time_sync.ps1` | Kiểm tra M6 (monotonic clock, server anchor, clock rollback/forward) |
| `collect_evidence.ps1` | Chạy tổng hợp và lưu toàn bộ vào `docs/evidence/` |
| `vm_wireshark_and_bypass_lab.ps1` | **(Chỉ chạy trên Windows VM lab)** Thu thập log M1/M3 thực tế + hướng dẫn Wireshark/tshark |

## 3. Hướng dẫn thu thập bằng chứng M1/M3 trên Windows VM Lab

1. Khởi động Backend và chạy Agent trên VM với quyền Administrator:
   ```powershell
   .\.venv\Scripts\python.exe -m agent.main --run --enforce --enable-dns-proxy --configure-system-dns
   ```
2. (Tùy chọn) Mở Wireshark trên VM, chọn interface `Npcap Loopback Adapter` (hoặc `Ethernet`), đặt Display Filter:
   ```
   dns && (dns.qry.name contains "example.com" || dns.qry.name contains "vio.edu.vn")
   ```
3. Chạy script probe (chỉ đọc, không phá cấu hình):
   ```powershell
   .\tools\acceptance\vm_wireshark_and_bypass_lab.ps1 -BlockedDomain example.com -AllowedDomain vio.edu.vn
   ```
4. Lưu file `.pcapng` và ảnh chụp Wireshark vào `docs/evidence/vm_lab/`.
