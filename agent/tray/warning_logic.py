"""Logic cảnh báo thời gian còn lại (10, 5, 1 phút).

Thuần túy, không phụ thuộc giao diện. Mỗi mốc chỉ bật cảnh báo đúng 1 lần
trong chu kỳ giảm dần, và tự reset khi thời gian còn lại tăng lên
(ví dụ phụ huynh thưởng thêm giờ).
"""

from __future__ import annotations

from typing import Iterable, List, Optional

WARNING_THRESHOLDS: tuple[int, ...] = (10, 5, 1)


class WarningTracker:
    """Theo dõi các mốc cảnh báo thời gian còn lại.

    Ví dụ:
        tracker = WarningTracker()
        tracker.check(12)  # []
        tracker.check(10)  # [10]  <- cảnh báo 10 phút
        tracker.check(9)   # []    <- chưa đến mốc mới
        tracker.check(5)   # [5]   <- cảnh báo 5 phút
        tracker.check(20)  # []    <- tăng thời gian => reset trạng thái
        tracker.check(5)   # [5]   <- cảnh báo lại 5 phút sau khi reset
    """

    def __init__(self, thresholds: Optional[Iterable[int]] = None) -> None:
        self.thresholds = tuple(sorted(thresholds or WARNING_THRESHOLDS, reverse=True))
        self._warned: set[int] = set()
        self._last_remaining: Optional[int] = None

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def check(self, remaining_minutes: int) -> List[int]:
        """Kiểm tra mốc cảnh báo mới tại thời gian còn lại cho trước.

        Trả về danh sách các mốc (int) cần hiển thị cảnh báo **lần đầu**
        trong chu kỳ giảm dần hiện tại. Rỗng nếu không có mốc mới.
        """
        # Nếu thời gian tăng (phụ huynh thưởng thêm giờ) -> reset trạng thái.
        if self._last_remaining is not None and remaining_minutes > self._last_remaining:
            self._warned.clear()

        self._last_remaining = remaining_minutes

        newly: List[int] = []
        for threshold in self.thresholds:
            if remaining_minutes <= threshold and threshold not in self._warned:
                self._warned.add(threshold)
                newly.append(threshold)

        return newly

    def reset(self) -> None:
        """Xóa tất cả trạng thái cảnh báo đã ghi nhận."""
        self._warned.clear()
        self._last_remaining = None

    @property
    def warned_thresholds(self) -> frozenset[int]:
        """Các mốc đã từng được cảnh báo trong chu kỳ hiện tại."""
        return frozenset(self._warned)

    @property
    def last_remaining(self) -> Optional[int]:
        """Thời gian còn lại zuletzt được kiểm tra."""
        return self._last_remaining
