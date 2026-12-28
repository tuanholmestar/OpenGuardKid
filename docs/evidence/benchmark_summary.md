# OpenGuard Kids — Performance Benchmark Summary (M4)

- **Timestamp (UTC):** `2026-12-28T15:12:41.813199+00:00`
- **Host OS:** `Windows 11 (10.0.26300)`
- **Python:** `3.15.0`
- **CPU Cores:** `16`
- **Upstream DNS:** `1.1.1.1`

## 1. DNS Latency (n = 35 samples/mode)

| Mode | Domain | Success | Min (ms) | Mean (ms) | p50 (ms) | p95 (ms) | Max (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| Direct (No Agent) | `example.org` | 35/35 | 32.332 | 76.644 | 93.866 | 107.757 | 115.06 |
| Agent DNS Proxy (Allowed) | `example.org` | 35/35 | 43.192 | 87.319 | 101.925 | 105.253 | 140.393 |
| Agent DNS Proxy (Blocked NXDOMAIN) | `example.com` | 35/35 | 0.243 | 0.37 | 0.339 | 0.541 | 0.609 |

## 2. Agent Resource Usage (n = 35 samples/phase)

| Metric | Min | Mean | p50 | p95 | Max |
|---|---:|---:|---:|---:|---:|
| CPU Idle (%) | 0.0 | 0.869 | 0.0 | 0.0 | 30.4 |
| CPU Active Burst (%) | 42.1 | 70.809 | 71.4 | 82.13 | 91.8 |
| RAM Idle (MB) | 45.855 | 45.855 | 45.855 | 45.855 | 45.855 |
| RAM Active Burst (MB) | 45.855 | 45.855 | 45.855 | 45.855 | 45.855 |

## 3. Policy Sign + Verify + Apply Propagation (n = 35 samples)

| Metric | Min (ms) | Mean (ms) | p50 (ms) | p95 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|
| Policy Crypto + Parse + DNS Apply | 0.224 | 0.447 | 0.254 | 0.559 | 5.792 |

> Note: End-to-end polling propagation over LAN/VM additionally depends on the configured Agent heartbeat interval (default 60s) or sub-second WebSocket push.
