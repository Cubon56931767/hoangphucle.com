"""Chạy trang web bằng waitress. Chỉ nghe trong máy, tunnel sẽ nối vào đây."""
import logging
import threading

from waitress import serve

import asean
import bau_troi
import ip_nguon
import lich_su_thi_truong
import may_du_phong
import nhan_bai
import phan_tich
import san_ao
import tuong_pixel
import vn30_thang
from app import DB_PATH, LATEX_DIR, SITE_URL, STANDBY, TRANG_KHACH_DIR, app, send_owner
import dich_vu  # noqa: E402  (sau app: app.py tạo các đối tượng trong dich_vu)
from viec_nen import (alert_loop, analysis_loop, backup_loop, board_inbox_loop, flight_loop, heartbeat_loop, macro_loop,
                      morning_loop, the_gioi_tuan_loop)

if __name__ == "__main__":
    # Log có giờ (logs/site.log), để biết lỗi xảy ra lúc nào. Phần của trang ghi cả dòng thông tin (đăng bài, báo Telegram).
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")
    logging.getLogger("site").setLevel(logging.INFO)
    if STANDBY:
        # Máy dự phòng (MacBook, may_du_phong.py): chỉ trả lời khách. Không chạy việc nền nào, để không nhắn Telegram,
        # không khớp lệnh, không sao lưu hai lần từ một bản dữ liệu tạm.
        serve(app, host="127.0.0.1", port=8090, threads=8, ident=None, channel_timeout=30)
        raise SystemExit(0)
    threading.Thread(target=heartbeat_loop, daemon=True).start()
    threading.Thread(target=board_inbox_loop, daemon=True).start()
    threading.Thread(target=alert_loop, daemon=True).start()
    threading.Thread(target=backup_loop, daemon=True).start()
    threading.Thread(target=ip_nguon.loop, daemon=True).start()
    threading.Thread(target=analysis_loop, daemon=True).start()
    threading.Thread(target=morning_loop, daemon=True).start()
    threading.Thread(target=macro_loop, daemon=True).start()
    threading.Thread(target=lich_su_thi_truong.loop, daemon=True).start()
    threading.Thread(target=flight_loop, daemon=True).start()
    threading.Thread(target=asean.loop, args=(DB_PATH,), daemon=True).start()
    threading.Thread(target=tuong_pixel.loop, args=(DB_PATH,), daemon=True).start()
    threading.Thread(target=san_ao.loop, args=(DB_PATH,), daemon=True).start()  # Khớp lệnh của Sàn ảo.
    # Thư tuần cho người nhận bài qua email (tắt khi chưa có khoá Resend trong .env).
    threading.Thread(target=nhan_bai.loop, args=(DB_PATH, phan_tich.listed, SITE_URL), daemon=True).start()
    # Bão, ISS, ảnh Trái Đất, Polymarket, Cloudflare Radar; báo Telegram khi có bão mới gần Việt Nam.
    threading.Thread(target=bau_troi.loop, args=(send_owner if dich_vu.telegram_client.enabled else None,), daemon=True).start()
    # Nhịp tim, bản dữ liệu 15 phút cho MacBook, trang dự phòng và bản xuất LaTeX trên Cloudflare (may_du_phong.py).
    threading.Thread(target=may_du_phong.loop, args=(DB_PATH, LATEX_DIR, send_owner if dich_vu.telegram_client.enabled else None),
                     daemon=True).start()
    # Giá cuối tháng VN30 cho trang khách nhiều file có vn30.js (Retirement lab), mỗi ngày sau 16 giờ.
    threading.Thread(target=vn30_thang.loop, args=(TRANG_KHACH_DIR,), daemon=True).start()
    # Bản tin tuần cho người theo dõi nước ở Bảng tin thế giới (sáng thứ Hai; email nếu bật Resend, không thì Telegram đã nối).
    threading.Thread(target=the_gioi_tuan_loop, daemon=True).start()
    serve(app, host="127.0.0.1", port=8090, threads=8, ident=None, channel_timeout=30)
