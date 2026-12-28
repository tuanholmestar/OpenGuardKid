# KỊCH BẢN QUAY VIDEO DEMO CHI TIẾT — OPENGUARD KIDS (BẢN HOÀN THIỆN F1–F5)

- **Tổng thời lượng bản đầy đủ:** ~7 phút 15 giây (có thêm **Bản rút gọn 3 phút** ở Phần 2 nếu hội đồng giới hạn thời gian).
- **Đối tượng xem:** Giảng viên hướng dẫn, hội đồng chấm đồ án Mạng Máy Tính / An toàn thông tin, và phụ huynh trải nghiệm thực tế.
- **Môi trường quay:**
  - **Máy Host (Bố/Mẹ):** Windows 11 + Chrome mở `http://localhost:5173` (giao diện Bố/Mẹ tông **Sky Blue** chủ đạo) + FastAPI Backend `0.0.0.0:8000` (SQLite Alembic `m4n5o6p7q8r9`).
  - **Máy ảo Child VM (Trẻ em):** VMware Workstation Pro chạy Windows 10 (6GB RAM) + Windows Agent + **Guardy Kid Companion Desktop GUI**.

---

## PHẦN 0: CHUẨN BỊ KỸ THUẬT & CHECKLIST TRƯỚC KHI BẤM RECORD

### 0.1. Cài đặt phần mềm quay (OBS Studio khuyến nghị)
- **Độ phân giải:** `1920×1080`, **30 fps**, bitrate `6000 kbps`, định dạng `MKV` (sau đó Remux sang `MP4` để tránh mất file nếu lỗi giữa chừng).
- **Thiết lập 3 Scene trong OBS (chuyển mượt bằng phím tắt):**
  1. `Scene 1 — Parent Web (F1)`: Full màn hình cửa sổ Chrome `http://localhost:5173` (zoom 100%, ẩn thanh bookmarks `Ctrl + Shift + B`).
  2. `Scene 2 — Child VM (F2)`: Full màn hình cửa sổ VMware Windows 10 (ẩn thanh toolbar trên cùng của VMware cho gọn).
  3. `Scene 3 — Split Screen (F3)`: Nửa trái là Chrome Bố/Mẹ, nửa phải là VMware Windows 10 Trẻ em (dùng ở Cảnh 2, Cảnh 4 và Cảnh 5 để giảng viên thấy **phản hồi thời gian thực 2 chiều**).

### 0.2. Checklist 60 giây trước khi quay
1. Bật **Không làm phiền (Do Not Disturb)** trên Windows Host để không bị nhảy thông báo Zalo/Messenger vào video.
2. Nhấp đúp biểu tượng **OpenGuard Kids** trên Desktop (hoặc chạy `.\scripts\start-parent-host.ps1`) → xác nhận `http://localhost:5173` mở mượt.
3. Đăng xuất tài khoản hiện tại (nếu đang đăng nhập) để quay từ **Landing Page** cho đẹp.
4. Khởi động **VMware Windows 10 (`OpenGuardKids-ChildVM`)**, mở sẵn Desktop sạch và kiểm tra máy ảo ping được Host (`http://<VMnet8-IP>:8000/health` trả `{"status":"ok"}`).
5. Mở sẵn 1 tab Notepad nhỏ ngoài vùng quay chứa các chuỗi dưới đây để copy-paste cực nhanh, không gõ nhầm:

| Mục | Giá trị chuẩn bị sẵn |
|---|---|
| Tài khoản Demo Bố/Mẹ | `parent@openguardkid.com` / `OGK@PhuHuynh2026` |
| Hồ sơ bé mới (nếu quay tạo mới) | Tên: `Bé An` · Tuổi: `9` |
| Tên thiết bị ghép nối | `Máy học tập VM` |
| Tài khoản xem của Bé (`child-view`) | Email: `bean@openguardkid.com` · Mật khẩu: `BeAn@Xem2026!` |
| Nhóm ngân sách ứng dụng | `Nhóm Trò chơi` (`45` phút/ngày, thêm `steam.exe`) |
| Tên miền test chặn & NT6 | Chặn: `tiktok.com` · Test miễn chặn NT6: `tongdai111.vn`, `vio.edu.vn` |
| Nhiệm vụ thưởng giờ | `Hoàn thành bài tập Toán` · `+15` phút · Ghi chú bé: `Con làm xong rồi ạ!` |
| Lời nhắn khi khóa máy | `Đến giờ ăn cơm rồi con nhé!` |

---

## PHẦN 1: KỊCH BẢN QUAY CHI TIẾT TỪNG KHUNG GIÂY (~7 PHÚT 15 GIÂY)

---

### CẢNH 1 (0:00 – 0:55): Mở đầu, Triết lý Minh bạch & Bảo mật Đăng nhập

| Mốc thời gian | Góc quay / Scene | Thao tác chuột & bàn phím chính xác | Lời thoại đọc nguyên văn | Callout / Chữ ghép hậu kỳ |
|---|---|---|---|---|
| **0:00 – 0:20** | `Scene 1` (Landing Page `http://localhost:5173`) | Để nguyên toàn cảnh Landing Page tông **Sky Blue** 3 giây, sau đó rê chuột chậm qua linh vật **Guardy**, 3 thẻ tính năng (*Hẹn giờ học & chơi*, *Chặn web xấu tự động*, *Bé xin thêm giờ dễ dàng*) và dừng nhẹ ở dải cam kết bên dưới. | *"Xin chào thầy/cô và các bạn. Hôm nay em xin trình bày bản hoàn thiện của hệ thống **OpenGuard Kids** — giải pháp hỗ trợ phụ huynh quản lý và đồng hành cùng trẻ sử dụng máy tính Windows an toàn, lành mạnh.*<br><br>*Khác với các phần mềm giám sát lén kiểu spyware, OpenGuard Kids được xây dựng dựa trên 6 nguyên tắc đạo đức và quyền riêng tư **NT1–NT6**: hoàn toàn minh bạch, không chạy ẩn, không chụp màn hình, không ghi bàn phím, không lưu full URL và luôn giữ mở các trang giáo dục `*.edu.vn` cùng Tổng đài bảo vệ trẻ em **111**."* | `OpenGuard Kids`<br>`Minh bạch · An toàn · NT1–NT6` |
| **0:20 – 0:38** | `Scene 1` (Landing → Dashboard) | Bấm nút **"Dùng thử ngay (Demo)"** (hoặc bấm **Đăng nhập** rồi bấm **Dùng thử tài khoản Demo**). Chờ Dashboard tải vào màn hình **Tổng quan**. | *"Giao diện phụ huynh được thiết kế với một màu chủ đạo **Guardy Sky Blue** tinh gọn, dễ đọc, giúp bố mẹ tập trung vào những thông tin quan trọng nhất mà vẫn giữ nét đồng nhất về linh vật và hình khối với giao diện của trẻ em."* | `Parent Dashboard · Real API Mode` |
| **0:38 – 0:55** | `Scene 1` (Sidebar góc dưới trái) | Bấm nút **"🔐 Bảo mật 2FA"** ở góc dưới sidebar → modal *Bảo mật 2 lớp (TOTP 2FA)* mở ra → bấm **"Bắt đầu thiết lập 2FA"** để hiện khóa thiết lập + đường dẫn `otpauth://` → đóng modal (`X`). | *"Về bảo mật tài khoản, hệ thống băm mật khẩu bằng **Argon2id**, dùng Cookie `HttpOnly` kết hợp bảo vệ **CSRF double-submit**, và hỗ trợ xác thực 2 lớp **TOTP 2FA** chuẩn **RFC 6238** tương thích Google Authenticator cùng 8 mã khôi phục dùng một lần."* | `Argon2id · HttpOnly Cookie · CSRF · RFC 6238 2FA` |

---

### CẢNH 2 (0:55 – 2:00): Quản lý Hồ sơ Bé & Ghép nối Máy Windows (F5 Pairing + Ed25519)

| Mốc thời gian | Góc quay / Scene | Thao tác chuột & bàn phím chính xác | Lời thoại đọc nguyên văn | Callout / Chữ ghép hậu kỳ |
|---|---|---|---|---|
| **0:55 – 1:15** | `Scene 1` (Tab **Hồ sơ Bé**) | Bấm mục **Hồ sơ Bé** trên sidebar → bấm **"+ Thêm Bé"** → nhập `Bé An`, tuổi `9` → bấm **Lưu**. Xác nhận thẻ `Bé An` hiện lên ngay không lỗi. Sau đó bấm **Chọn hồ sơ** trên thẻ `Bé Minh (Demo)` (hoặc dùng chính `Bé An`). | *"Ở mục **Hồ sơ Bé**, phụ huynh có thể tạo và quản lý nhiều hồ sơ con riêng biệt. Ngay khi lưu, tên và tuổi của trẻ được backend mã hóa bằng **AES-GCM** trước khi lưu vào SQLite — không lưu plaintext nhạy cảm trong cơ sở dữ liệu."* | `Mã hóa PII bằng AES-GCM (Fail-Closed)` |
| **1:15 – 1:45** | `Scene 3` (Split Screen: Trái = Chrome Host, Phải = VMware Win10) | **Bên trái (Host):** Bấm **"+ Ghép máy"** → nhập `Máy học tập VM` → bấm **"Lấy mã ghép máy"** → màn hình hiện **mã 8 ký tự** kèm đồng hồ đếm ngược `10:00`.<br>**Bên phải (VM Win10):** Mở **Guardy Pairing Wizard** (biểu tượng trên Desktop VM) → nhập đúng 8 ký tự vừa tạo → bấm **Ghép nối**. | *"Để kết nối máy tính Windows của bé, phụ huynh tạo một **mã ghép 8 ký tự** dùng một lần, tự hết hạn sau 10 phút.*<br><br>*Trên máy ảo Windows 10 của trẻ, ứng dụng **Guardy** có trình ghép nối đồ họa trực quan, phụ huynh không cần mở dòng lệnh PowerShell. Ngay khi xác thực thành công, Agent nhận Bearer Device Token, mã hóa lưu cục bộ bằng **Windows DPAPI** và bắt đầu kết nối thời gian thực."* | `Pairing 8 ký tự (10 phút) · Windows DPAPI` |
| **1:45 – 2:00** | `Scene 1` (Topbar & ActivePolicyBanner) | Quay về tab **Tổng quan** → chỉ chuột vào chấm xanh **Trực tuyến** bên cạnh tên máy → bấm nút **"Chi tiết"** trên thanh **Đang bảo vệ · Đồng bộ v1** để hiện `Mã quy tắc` và `Chữ ký số` rút gọn → bấm **Thu gọn**. | *"Trạng thái máy lập tức chuyển sang **Trực tuyến** và đồng bộ chính sách mới nhất. Toàn bộ gói chính sách đều được backend ký số bằng **Ed25519**; phía Windows Agent xác minh chữ ký trước khi áp dụng để chống mọi hành vi giả mạo."* | `Policy ký số Ed25519 · Đồng bộ thời gian thực` |

---

### CẢNH 3 (2:00 – 3:10): Quản lý Thời gian, Lịch tuần 7×48 & Nhóm Ngân sách (F1)

| Mốc thời gian | Góc quay / Scene | Thao tác chuột & bàn phím chính xác | Lời thoại đọc nguyên văn | Callout / Chữ ghép hậu kỳ |
|---|---|---|---|---|
| **2:00 – 2:35** | `Scene 1` (Tab **Lịch dùng máy**) | Bấm **Lịch dùng máy** trên sidebar:<br>1. Tăng/giảm stepper **Hạn mức ngày thường** (`90` phút) và **Cuối tuần** (`150` phút) → bấm **"Lưu hạn mức"** (hiện banner xanh *Đã lưu hạn mức thời gian!*).<br>2. Bấm preset **"Ngày học"** → sau đó **kéo chuột trực tiếp** quét mở/đóng vài ô 30 phút trên lưới **7×48** → bấm **"Lưu lịch tuần"** (hiện banner xanh *Đã lưu lịch dùng máy trong tuần!*). | *"Ở phân hệ **F1 — Quản lý thời gian**, phụ huynh đặt hạn mức riêng cho ngày thường và cuối tuần, đồng thời kéo chuột chọn trực quan từng khung 30 phút trên ma trận **7 ngày × 48 khung**.*<br><br>*Dưới máy Windows, Agent đo thời gian sử dụng thực tế bằng đồng hồ đơn điệu (monotonic clock): tự động dừng đếm khi máy khóa hoặc không thao tác quá 5 phút, phát hiện và vô hiệu hóa trò chỉnh lùi đồng hồ Windows, cảnh báo trước 10 – 5 – 1 phút với 60 giây ân hạn, và tích hợp **nhắc nghỉ mắt 20-20-20** thân thiện."* | `Ma trận 7×48 · Chống lùi đồng hồ · Nhắc nghỉ mắt 20-20-20` |
| **2:35 – 3:10** | `Scene 1` (Tab **Ứng dụng & Web** → **Nhóm ngân sách**) | Bấm **Ứng dụng & Web** → bấm sub-tab **"Nhóm ngân sách"** → bấm **"Tạo nhóm mới"**:<br>- Tên nhóm: `Nhóm Trò chơi`<br>- Hạn mức/ngày: `45` phút<br>- Ô ứng dụng: nhập `steam.exe`, tên hiển thị `Steam` → bấm **"+ Thêm vào nhóm"**<br>- Bấm **"Lưu nhóm"**. Chỉ vào thẻ nhóm vừa tạo có thanh tiến độ `0 / 45 phút` và biểu tượng sửa/lưu trữ/xóa. | *"Ngoài hạn mức tổng, hệ thống còn cho phép chia **Nhóm ngân sách ứng dụng** độc lập — ví dụ nhóm Học tập không giới hạn, còn Nhóm Trò chơi chỉ tối đa 45 phút mỗi ngày.*<br><br>*Mỗi ứng dụng chỉ thuộc duy nhất một nhóm (ràng buộc `UNIQUE` ở database) để tránh cấu hình chồng chéo hoặc tính trùng thời gian. Agent theo dõi theo cả tên tiến trình lẫn mã băm **SHA-256** và tự lưu tiến độ hằng ngày trong SQLite ngay cả khi mất mạng."* | `F1 Nâng cao · Ngân sách theo nhóm ứng dụng` |

---

### CẢNH 4 (3:10 – 4:30): Lọc Ứng dụng & Website DNS Proxy `127.0.0.1:53`, SafeSearch & NT6 (F2)

| Mốc thời gian | Góc quay / Scene | Thao tác chuột & bàn phím chính xác | Lời thoại đọc nguyên văn | Callout / Chữ ghép hậu kỳ |
|---|---|---|---|---|
| **3:10 – 3:30** | `Scene 1` (Tab **Ứng dụng & Web** → **Ứng dụng**) | Bấm sub-tab **"Ứng dụng"** → bấm **"Thêm ứng dụng"** → nhập nhanh tên `Scratch`, tệp chạy `scratch.exe`, nhóm `Học tập` (mã SHA-256 đã tự tạo sẵn hoặc dán mã thật) → bấm **Lưu** → thử gạt công tắc **Cho phép / Đang chặn** một lần để minh họa. | *"Ở phân hệ **F2 — Lọc ứng dụng và website**, phụ huynh kiểm soát từng ứng dụng dựa trên tên tiến trình và mã **SHA-256** của tệp thực thi, đồng thời Agent luôn bảo vệ danh sách tiến trình hệ thống Windows để không bao giờ gây treo máy."* | `Lọc App theo Process + SHA-256` |
| **3:30 – 4:00** | `Scene 1` (Tab **Ứng dụng & Web** → **Trang web**) | Bấm sub-tab **"Trang web"**:<br>1. Chỉ vào công tắc **Tìm kiếm an toàn (SafeSearch)** đang bật và 6 nhóm phân loại nội dung.<br>2. Nhập `tiktok.com`, chọn **Chặn**, bấm **Thêm** → thấy `tiktok.com` hiện lên với nhãn đỏ **Đang chặn**.<br>3. *(Cảnh ăn điểm)* Nhập `tongdai111.vn`, chọn **Chặn**, bấm **Thêm** → **banner đỏ lập tức từ chối** vì thuộc danh sách bảo vệ **NT6**.<br>4. Bấm **Xem** trên thanh xanh *"Luôn cho phép trang học tập (`*.edu.vn`) & khẩn cấp 111"*. | *"Về lọc web, hệ thống hỗ trợ SafeSearch, chặn nhanh theo 6 nhóm phân loại với bộ dữ liệu trên 200 tên miền, và chặn/mở riêng từng tên miền.*<br><br>*Như thầy/cô thấy, khi em thử chặn `tongdai111.vn`, hệ thống lập tức từ chối. Đây là cơ chế bảo vệ cứng **NT6** ở cả Backend, Dashboard và DNS Proxy để trẻ luôn truy cập được trang học tập và đường dây nóng bảo vệ trẻ em."* | `Bảo vệ cứng NT6 · Không thể chặn *.edu.vn & 111` |
| **4:00 – 4:30** | `Scene 3` hoặc `Scene 2` (VM Windows 10) | Chuyển sang **VM Windows 10** → mở trình duyệt:<br>1. Gõ `tiktok.com` → bị **Local DNS Proxy `127.0.0.1:53`** chặn (trả `NXDOMAIN`) và cửa sổ **Guardy Companion** bật lên thông báo thân thiện cho bé.<br>2. Mở tab mới gõ `vio.edu.vn` (hoặc `tongdai111.vn`) → trang tải bình thường. | *"Trên máy Windows của trẻ, mọi truy vấn DNS đi qua **Local DNS Proxy tại `127.0.0.1:53`**. Trang `tiktok.com` bị chặn ngay lập tức kèm thông báo dễ hiểu từ Guardy, còn các trang học tập vẫn truy cập bình thường.*<br><br>*Agent cũng định kỳ phát hiện nếu có hành vi đổi DNS thủ công (`dns_tamper`) và kiểm tra chính sách DoH của Chrome/Edge/Firefox mà không cần giải mã HTTPS MITM — giữ trọn quyền riêng tư NT2."* | `Local DNS Proxy 127.0.0.1:53 · Phát hiện đổi DNS & DoH` |

---

### CẢNH 5 (4:30 – 6:05): Tương tác 2 chiều — Nhiệm vụ thưởng, Child-View RBAC & Khóa máy khẩn cấp (F1, F4, F5)

| Mốc thời gian | Góc quay / Scene | Thao tác chuột & bàn phím chính xác | Lời thoại đọc nguyên văn | Callout / Chữ ghép hậu kỳ |
|---|---|---|---|---|
| **4:30 – 4:50** | `Scene 1` (Tab **Hồ sơ Bé** → **Tài khoản xem của Bé**) | Vào **Hồ sơ Bé** → bấm **"Tài khoản xem của Bé"** → bấm **"Tạo tài khoản"** → nhập `bean@openguardkid.com`, mật khẩu `BeAn@Xem2026!` → bấm **"Tạo ngay"** → thấy tài khoản hiện với nhãn xanh **Đang hoạt động** → đóng modal. | *"Theo phân quyền **RBAC (F5)**, phụ huynh có thể cấp riêng cho con một tài khoản vai trò `child-view` chỉ được phép xem dữ liệu của chính mình và không thể chỉnh sửa bất kỳ chính sách nào."* | `F5 RBAC · Cấp tài khoản Child-View riêng biệt` |
| **4:50 – 5:35** | `Scene 1` (Tab **Tổng quan** ↔ **Góc nhìn của Bé**) | 1. Về **Tổng quan** → bấm **"Giao nhiệm vụ"** → nhập `Hoàn thành bài tập Toán`, chọn `+15p` → bấm **"Giao ngay"**.<br>2. Bấm **"Góc nhìn của Bé"** trên sidebar → giao diện chuyển sang nền **trời xanh – vàng kem nhiều màu vui nhộn**.<br>3. Bấm **"Con đã làm xong!"** ở nhiệm vụ Toán → nhập `Con làm xong rồi ạ!` → bấm **"Gửi ngay"**.<br>4. Cuộn xuống bấm **"Xem lịch sử"** → chỉ vào **Thay đổi gần đây từ Bố/Mẹ (Audit Log)** và dòng cam kết *"Guardy không đọc tin nhắn và không chụp màn hình"*.<br>5. Bấm **"Góc Bố/Mẹ"** quay lại **Tổng quan** → bấm **"Duyệt (+15p)"** → chỉ vào số phút thưởng `+15p thưởng` tăng lên ngay ở góc phải thẻ Hero. | *"Thay vì chỉ cấm đoán, bố mẹ có thể giao nhiệm vụ thưởng giờ.*<br><br>*Khi chuyển sang **Góc nhìn của Bé**, giao diện tươi vui, nhiều màu sắc hơn nhưng vẫn giữ chung linh vật Guardy. Bé bấm báo hoàn thành nhiệm vụ, đồng thời có thể xem **lịch sử thay đổi cài đặt (Audit Log)** hoàn toàn minh bạch — đã được server lọc đúng phạm vi của bé và ẩn địa chỉ IP.*<br><br>*Khi bố mẹ bấm Duyệt, thời gian thưởng được cộng nguyên tử trên server (atomic update) và chống cộng trùng lặp."* | `F1 Reward Tasks · F4 Child Audit Log (ẩn IP)` |
| **5:35 – 6:05** | `Scene 3` (Split Screen: Host + VM Win10) | **Bên trái (Host - Tổng quan):**<br>1. Bấm **"Khóa máy"** → chọn chip lời nhắn `"Đến giờ ăn cơm rồi con nhé!"` → bấm **"Xác nhận khóa"**.<br>2. Chỉ sang **bên phải (VM Win10)**: cửa sổ **Guardy Companion** hiện thông báo khóa máy dịu dàng kèm đúng lời nhắn của Bố/Mẹ (không có cửa sổ PowerShell đen!).<br>3. Quay lại **bên trái**: bấm **"Mở khóa"** → sau đó bấm **"Tạm nghỉ 2h"** (thấy nhãn `Tạm nghỉ tới ...` ở thẻ Hero) → bấm **"Tiếp tục"** để hủy sớm. | *"Trong tình huống cần gọi con nghỉ ngơi ngay, bố mẹ bấm **Khóa máy** kèm lời nhắn thân thiện. Trên máy Windows của con, giao diện Guardy hiển thị nhẹ nhàng thay vì màn hình dòng lệnh thô cứng.*<br><br>*Ngoài ra nút **Tạm nghỉ 2h** cho phép tạm dừng giới hạn tối đa 2 giờ (khóa cứng ở server, không sửa policy gốc và tự hết hạn kể cả khi Agent mất mạng hoặc khởi động lại)."* | `Khóa máy thời gian thực · Parent Pause 2h` |

---

### CẢNH 6 (6:05 – 6:55): Báo cáo 7 ngày, Xuất CSV, Xóa dữ liệu & Retention 90 ngày (F3)

| Mốc thời gian | Góc quay / Scene | Thao tác chuột & bàn phím chính xác | Lời thoại đọc nguyên văn | Callout / Chữ ghép hậu kỳ |
|---|---|---|---|---|
| **6:05 – 6:30** | `Scene 1` (Tab **Báo cáo** → **Thống kê**) | Bấm **Báo cáo** trên sidebar:<br>1. Chỉ vào biểu đồ 7 ngày (cột xanh đậm đã dùng + đường nét đứt hạn mức), thẻ *Ứng dụng dùng nhiều* và *Trang web ghé thăm* (nhấn mạnh chỉ hiện tên miền gốc, không có URL chi tiết).<br>2. Bấm **"Xuất CSV"** → mở nhanh file `.csv` vừa tải về bằng Notepad/Excel để thấy rõ tiếng Việt không lỗi font. | *"Ở mục **Báo cáo (F3)**, phụ huynh theo dõi tổng quan 7 ngày qua với biểu đồ trực quan. Hệ thống chỉ thống kê tên ứng dụng và tên miền gốc (bare domain).*<br><br>*Nút **Xuất CSV** tải báo cáo trực tiếp từ backend với mã hóa **UTF-8 BOM** hiển thị chuẩn tiếng Việt và tự động lọc ký tự chống tấn công **CSV Formula Injection**."* | `Báo cáo 7 ngày · Export CSV UTF-8 BOM` |
| **6:30 – 6:55** | `Scene 1` (Tab **Báo cáo** → **Nhật ký** & **Xóa dữ liệu**) | 1. Bấm sub-tab **"Nhật ký"** → chỉ 2 cột *Hoạt động trên máy* (có bộ lọc loại sự kiện) và *Lịch sử thay đổi cài đặt (Audit Log)*.<br>2. Bấm **"Xóa dữ liệu"** ở góc phải → modal xác nhận 2 bước mở ra (tích ô đồng ý → bấm *Tiếp tục* để hiện ô gõ `XOA DU LIEU`, rồi bấm **Hủy** để giữ dữ liệu). | *"Phụ huynh có thể xem nhật ký hoạt động và Audit Log chi tiết. Về quyền riêng tư dữ liệu: backend chạy **background scheduler** tự động xóa mọi sự kiện quá **90 ngày**.*<br><br>*Khi phụ huynh yêu cầu **Xóa dữ liệu** qua bước xác nhận 2 lớp, server không chỉ xóa dữ liệu trên DB mà còn gửi lệnh `wipe_cache` có định danh duy nhất xuống Windows Agent để xóa sạch cache cục bộ — kể cả khi máy đang offline, Agent sẽ xử lý ngay khi kết nối lại và gửi ACK xác nhận."* | `Auto-Retention 90 ngày · Remote Wipe Cache` |

---

### CẢNH 7 (6:55 – 7:20): Tổng kết Kiến trúc, Kiểm thử & Lời cảm ơn

| Mốc thời gian | Góc quay / Scene | Thao tác chuột & bàn phím chính xác | Lời thoại đọc nguyên văn | Callout / Chữ ghép hậu kỳ |
|---|---|---|---|---|
| **6:55 – 7:20** | `Scene 1` (Quay về **Tổng quan** hoặc slide tổng kết kiến trúc) | Dừng hình gọn gàng trên màn hình **Tổng quan** sạch đẹp (hoặc chèn 1 slide tổng kết 10 giây cuối video). | *"Toàn bộ hệ thống OpenGuard Kids gồm 3 tầng — **Windows Agent**, **FastAPI Backend** và **React Dashboard** — đã hoàn thiện đầy đủ các phân hệ **F1 đến F5**, vượt qua hơn **930 ca kiểm thử tự động** (Backend, Agent, Dashboard, Migration, RBAC/IDOR, CSRF, AES-GCM) và **61 luồng kiểm thử tích hợp live E2E**.*<br><br>*Hệ thống cũng hỗ trợ triển khai linh hoạt từ mạng nội bộ gia đình đến truy cập từ xa qua HTTPS/Cloudflare Tunnel.*<br><br>*Em xin chân thành cảm ơn thầy/cô và các bạn đã lắng nghe!"* | `931+ Automated Tests · 61/61 Live E2E PASS`<br>`Cảm ơn thầy/cô và các bạn!` |

---

## PHẦN 2: BẢN RÚT GỌN 3 PHÚT (KHI THUYẾT TRÌNH GIỚI HẠN THỜI GIAN)

Nếu chỉ có đúng **3 phút**, quay gọn 5 bước cốt lõi sau:
1. **0:00 – 0:30:** Landing Page → nêu triết lý minh bạch NT1–NT6 → bấm **Dùng thử ngay (Demo)**.
2. **0:30 – 1:05:** Vào **Hồ sơ Bé** → lấy mã ghép 8 ký tự → ghép trên **VM Windows 10** bằng Guardy Wizard → hiện **Trực tuyến** & chữ ký **Ed25519**.
3. **1:05 – 1:45:** Vào **Ứng dụng & Web → Trang web** → chặn `tiktok.com` + thử chặn `tongdai111.vn` (bị chặn bởi NT6) → mở trình duyệt trên VM kiểm chứng ngay.
4. **1:45 – 2:30:** Vào **Tổng quan** → giao nhiệm vụ `+15p` → chuyển **Góc nhìn của Bé** nộp bài + xem Audit Log ẩn IP → quay lại duyệt `+15p` → bấm **Khóa máy** kèm lời nhắn và thấy Guardy hiện trên VM.
5. **2:30 – 3:00:** Vào **Báo cáo** → xem biểu đồ 7 ngày, bấm **Xuất CSV** → kết luận tổng thể bảo mật & kiểm thử.

---

## PHẦN 3: XỬ LÝ SỰ CỐ NHANH KHI ĐANG QUAY

- **Nếu VM Windows 10 không kết nối được Backend Host:** Kiểm tra firewall trên Host đã mở cổng 8000 cho dải VMnet8 (`New-NetFirewallRule -DisplayName 'OpenGuardKids-VMware-8000' -Direction Inbound -Protocol TCP -LocalPort 8000 -RemoteAddress 192.168.0.0/16 -Action Allow`).
- **Nếu muốn quay lại từ đầu với dữ liệu Demo sạch bong:** Tắt backend, xóa file `%LOCALAPPDATA%\OpenGuardKids\launcher\ogk_local.sqlite3` (cùng `-wal`, `-shm`) rồi nhấp đúp lại icon **OpenGuard Kids** trên Desktop — hệ thống sẽ tự chạy Alembic `upgrade head` và tạo lại dữ liệu Demo sạch trong 3 giây.
- **Nếu lỡ nói vấp một câu:** Im lặng 2 giây rồi đọc lại câu đó từ đầu — khi dựng video bằng CapCut chỉ cần cắt đúng đoạn vấp cực kỳ nhanh, không cần quay lại cả video.

---

## PHẦN 4: 6 CÂU HỎI PHẢN BIỆN HỘI ĐỒNG THƯỜNG GẶP & ĐÁP ÁN CHUẨN

1. **Hỏi: Nếu trẻ ngắt mạng hoặc chỉnh lùi đồng hồ Windows để chơi thêm thì sao?**
   - **Trả lời:** Windows Agent lưu chính sách đã ký **Ed25519**, usage hằng ngày và trạng thái `paused_until` trong SQLite cục bộ nên vẫn thực thi bình thường khi offline. Bộ đếm dùng đồng hồ đơn điệu (`monotonic`) để phát hiện và vô hiệu hóa hành vi chỉnh lùi đồng hồ hệ thống, đồng thời ghi sự kiện bất thường.
2. **Hỏi: Tại sao hệ thống không giải mã HTTPS (MITM Proxy) hay viết Kernel WFP driver?**
   - **Trả lời:** Giải mã HTTPS yêu cầu cài Root CA sẽ vi phạm trực tiếp nguyên tắc quyền riêng tư trẻ em **NT2** (không đọc nội dung/full URL) và làm hỏng các ứng dụng dùng TLS certificate pinning; còn WFP callout driver cần chứng chỉ EV Code Signing & WHQL của Microsoft. Thay vào đó, nhóm áp dụng kiến trúc phòng thủ theo chiều sâu ở user-mode: **Local DNS Proxy `127.0.0.1:53` + kiểm tra DoH policy trình duyệt + khóa Firewall DNS + phát hiện đổi DNS thủ công** (đã phân tích chi tiết trong `docs/WFP_AND_HTTPS_PROXY_ASSESSMENT.md`).
3. **Hỏi: Nếu máy chủ bị lộ file SQLite database thì dữ liệu trẻ em có bị đọc trộm không?**
   - **Trả lời:** Không đọc được plaintext. Mật khẩu băm bằng **Argon2id**; tên/tuổi trẻ, giá trị Audit Log, khóa bí mật TOTP 2FA và trường `events.subject` đều được mã hóa **AES-GCM** kèm blind index HMAC (fail-closed khi thiếu khóa, tuyệt đối không fallback về plaintext).
4. **Hỏi: Làm sao đảm bảo phụ huynh A không xem/sửa được dữ liệu của phụ huynh B, và tài khoản Bé không tự mở khóa được?**
   - **Trả lời:** Mọi API đều kiểm tra ownership ở tầng query/service (IDOR trả `404`), mọi cookie write endpoint đều bảo vệ bằng double-submit **CSRF + Origin check** (được kiểm tra tự động bằng exhaustive route introspection test), và vai trò `child-view` bị chặn ở cả `require_csrf` lẫn tầng service — chỉ đọc được dữ liệu trong scope `child_view_child_id` của chính mình; khi bị thu hồi, toàn bộ session bị xóa và từ chối ngay (`401`).
5. **Hỏi: Trẻ có thể tự tắt Agent hoặc sửa file cấu hình trên máy Windows không?**
   - **Trả lời:** Theo thiết kế triển khai Windows local privilege (F5), tài khoản của trẻ là Standard User (không thuộc `Administrators`), thư mục cấu hình/policy chỉ cấp quyền ghi cho `SYSTEM` và `Administrators` qua `icacls`, token lưu bằng **DPAPI**, và ứng dụng luôn hiển thị minh bạch trên khay hệ thống (fail-closed, không chạy ẩn).
6. **Hỏi: Nếu bố mẹ đi làm ở công ty (mạng 4G/Wi-Fi khác) còn con ở nhà thì có quản lý được không?**
   - **Trả lời:** Có. Hệ thống hỗ trợ sẵn chế độ một-origin HTTPS thông qua `scripts/start-remote-family.ps1` (Cloudflare Quick Tunnel HTTPS/WSS + tự tính SPKI SHA-256 TLS Pin cho Agent) hoặc triển khai qua `Dockerfile` / `render.yaml`, nên phụ huynh quản lý từ điện thoại hay laptop ở bất kỳ đâu đều tương tác thời gian thực với máy của con ở nhà.
