"""Giờ Việt Nam dùng chung: múi giờ và ngày hôm nay. Mọi module của trang lấy từ đây thay vì tự khai báo lại."""
from datetime import datetime
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def today_vn():
    """Ngày hôm nay theo giờ Việt Nam."""
    return datetime.now(TIMEZONE).date()
