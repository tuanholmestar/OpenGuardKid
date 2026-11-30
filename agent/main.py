
import os
import json
import datetime
import psutil
import requests

# -----------------------------------------------------------------
# 1. CẤU HÌNH THÔNG TIN THIẾT BỊ MẪU (Mock Config)
# -----------------------------------------------------------------

DEVICE_ID = "device_001"
CHILD_ID = "child_001"
POLICY_ID = "policy_001"

# Chỉ gửi dữ liệu khi người dùng chủ động cấu hình URL Backend.
BACKEND_API_URL = os.environ.get("OPENGUARD_BACKEND_API_URL", "").strip()
OUTPUT_JSON_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "events.json"
)


def get_current_utc_timestamp() -> str:
    """Trả về dấu thời gian chuẩn ISO 8601 UTC"""
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%SZ"
    )


# -----------------------------------------------------------------
# 2. ĐỌC DANH SÁCH TIẾN TRÌNH VÀ CHUYỂN THÀNH EVENT
# -----------------------------------------------------------------

def collect_running_processes():
    """
    Quét các tiến trình đang chạy và chuyển thành danh sách Event.
    Chỉ lấy tên tiến trình, không đọc nội dung cửa sổ hoặc phím gõ.
    """

    events = []
    seen_processes = set()

    print("[*] Đang quét các tiến trình đang hoạt động trên Windows...")

    for proc in psutil.process_iter(['pid', 'name']):
        try:
            process_info = proc.info
            pid = process_info['pid']
            process_name = process_info['name']

            if not process_name:
                continue

            if process_name.lower() in [
                "system idle process",
                "system"
            ]:
                continue

            # Chỉ ghi nhận mỗi tên ứng dụng một lần
            if process_name.lower() in seen_processes:
                continue

            seen_processes.add(process_name.lower())

            event = {
                "ts": get_current_utc_timestamp(),
                "device_id": DEVICE_ID,
                "child_id": CHILD_ID,
                "type": "app_start",
                "subject": process_name,
                "duration_sec": 0,
                "policy_id": POLICY_ID,
                "pid": pid
            }

            events.append(event)

        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
            psutil.ZombieProcess
        ):
            continue

    return events


# -----------------------------------------------------------------
# 3. LƯU HOẶC GỬI EVENT
# -----------------------------------------------------------------

def save_events_to_file(events, filename=OUTPUT_JSON_FILE):
    """Lưu danh sách Event vào file JSON cục bộ"""

    with open(filename, "w", encoding="utf-8") as file:
        json.dump(
            events,
            file,
            indent=2,
            ensure_ascii=False
        )

    print(
        f"[THÀNH CÔNG] Đã lưu {len(events)} sự kiện "
        f"mẫu vào tệp '{filename}'"
    )


def send_events_to_backend(events, url=BACKEND_API_URL):
    """Gửi Event sang Backend qua HTTP POST nếu API sẵn sàng"""

    if not url:
        print(
            "[*] Chưa cấu hình Backend "
            "(OPENGUARD_BACKEND_API_URL); bỏ qua gửi dữ liệu."
        )
        return False

    payload = {
        "device_id": DEVICE_ID,
        "events": events
    }

    headers = {
        "Content-Type": "application/json"
    }

    try:
        print(
            f"[*] Đang thử kết nối và gửi dữ liệu "
            f"tới Backend: {url} ..."
        )

        response = requests.post(
            url,
            json=payload,
            headers=headers,
            timeout=3
        )

        if 200 <= response.status_code < 300:
            print(
                "[THÀNH CÔNG] Backend đã nhận dữ liệu "
                f"(Status code: {response.status_code})"
            )
            return True
        else:
            print(
                "[CẢNH BÁO] Backend trả về mã lỗi: "
                f"{response.status_code}"
            )
            return False

    except requests.exceptions.RequestException as error:
        print(
            "[THÔNG BÁO] Không thể kết nối tới Backend "
            f"({error}). Sẽ chỉ lưu file JSON."
        )
        return False


# -----------------------------------------------------------------
# 4. HÀM CHÍNH (MAIN ENTRYPOINT)
# -----------------------------------------------------------------

def main():
    print("=" * 60)
    print(" OpenGuard Kids - Windows Agent (Kiểm thử tuần 1)")
    print("=" * 60)

    # 1. Quét và tạo sự kiện
    events = collect_running_processes()
    print(f"[*] Thu thập được {len(events)} tiến trình hợp lệ.")

    # 2. In thử 3 sự kiện đầu tiên
    print("\n--- [MẪU 3 SỰ KIỆN ĐẦU TIÊN TẠO RA] ---")
    print(
        json.dumps(
            events[:3],
            indent=2,
            ensure_ascii=False
        )
    )
    print("----------------------------------------\n")

    # 3. Luôn lưu ra file events.json để nộp bài
    save_events_to_file(events)

    # 4. Thử gửi sang Backend
    send_events_to_backend(events)


if __name__ == "__main__":
    main()
