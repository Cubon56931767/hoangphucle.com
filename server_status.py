"""Trạng thái của Mac Mini để hiện trên trang.

Chỉ có những con số chung chung. Không có địa chỉ IP, tên máy hay phiên bản phần mềm,
vì những thứ đó chỉ giúp ích cho người muốn tấn công máy.
"""
import os
import shutil
import time

HARDWARE = "Mac Mini M4, RAM 16 GB"


def human_span(seconds):
    """Đổi số giây thành dạng dễ đọc, ví dụ "3 ngày 9 giờ"."""
    minutes = int(seconds // 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days} ngày {hours} giờ"
    if hours:
        return f"{hours} giờ {minutes} phút"
    return f"{minutes} phút"


def uptime_text():
    # Trên macOS, đồng hồ này đếm từ lúc bật máy.
    return human_span(time.clock_gettime(time.CLOCK_MONOTONIC))


def snapshot():
    cores = os.cpu_count() or 1
    disk = shutil.disk_usage("/")
    return {
        "hardware": HARDWARE,
        "uptime": uptime_text(),
        "busy": min(round(os.getloadavg()[0] / cores * 100), 100),
        "cores": cores,
        "disk": round(disk.used / disk.total * 100),
    }
