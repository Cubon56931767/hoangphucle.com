# Bảng tin thế giới (the-gioi.hoangphucle.com)

Bản tự chạy, không chính thức, của [World Monitor](https://github.com/koala73/worldmonitor) (giấy phép AGPL-3.0).
Tên "World Monitor" là nhãn hiệu của dự án gốc; trang này không phải trang chính thức.

- Chạy image dựng sẵn của dự án gốc trong máy ảo colima có sẵn trên Mac mini (dùng chung với Immich, Paperless), chỉ nghe ở `127.0.0.1:3000`; Cloudflare Tunnel đưa ra `the-gioi.hoangphucle.com`.
- Phần sửa duy nhất: `dashboard.html` do `tuy_bien.py` viết lại (tên hiển thị, dải ghi nguồn, mặc định tiếng Việt, bố cục thiên về tài chính, bật tin Việt). `?lang=en` giữ nguyên bản gốc tiếng Anh.
- `docker-compose.override.yml`: đặt cạnh `docker-compose.yml` gốc; bind cổng về 127.0.0.1 và dựng image nhỏ `worldmonitor-tuy-bien:local` từ image gốc, chép `dashboard.html` đã tùy biến vào (máy ảo colima không gắn thư mục home của Mac nên không bind mount file được).
- Nạp dữ liệu định kỳ: `com.hoangphucle.the-gioi-seed.plist` (mẫu LaunchAgent chạy `scripts/run-seeders.sh` mỗi giờ), chép vào `~/Library/LaunchAgents/` rồi `launchctl bootstrap gui/$(id -u)`.
- Cập nhật bản gốc: `sh ~/personal-site/the-gioi/cap-nhat.sh` trên Mac mini.
- Mã nguồn tương ứng (AGPL mục 13): mã gốc ở commit ghi trong chú thích đầu `dashboard.html`, cộng các file trong thư mục này.
