# Bảng tin thế giới (the-gioi.hoangphucle.com)

Bản tự chạy, không chính thức, của [World Monitor](https://github.com/koala73/worldmonitor) (giấy phép AGPL-3.0).
Tên "World Monitor" là nhãn hiệu của dự án gốc; trang này không phải trang chính thức.

- Chạy image dựng sẵn của dự án gốc trong máy ảo colima riêng trên Mac mini (hồ sơ `the-gioi`, tách khỏi máy ảo của Immich và Paperless; `colima start -p the-gioi --cpu 2 --memory 3 --vm-type vz`, LaunchAgent `vn.colima.the-gioi` tự bật khi đăng nhập), chỉ nghe ở `127.0.0.1:3000`; Cloudflare Tunnel đưa ra `the-gioi.hoangphucle.com`.
- Phần sửa duy nhất: `dashboard.html` do `tuy_bien.py` viết lại (tên hiển thị, dải ghi nguồn, mặc định tiếng Việt, bố cục thiên về tài chính, bật tin Việt). `?lang=en` giữ nguyên bản gốc tiếng Anh.
- `docker-compose.override.yml`: đặt cạnh `docker-compose.yml` gốc; bind cổng về 127.0.0.1 và dựng image nhỏ `worldmonitor-tuy-bien:local` từ image gốc, chép `dashboard.html` đã tùy biến vào (máy ảo colima không gắn thư mục home của Mac nên không bind mount file được).
- Nạp dữ liệu định kỳ: `com.hoangphucle.the-gioi-seed.plist` (mẫu LaunchAgent chạy `scripts/run-seeders.sh` mỗi giờ), chép vào `~/Library/LaunchAgents/` rồi `launchctl bootstrap gui/$(id -u)`.
- Khoá API (Claude cho phân tích AI, FRED, Finnhub, NASA FIRMS): chạy `bash the-gioi/nhap-khoa.sh` trên MacBook; khoá đi qua SSH vào `.env` trên Mac mini, không hiện ra màn hình.
- Chữ tiếng Việt: `vi-sua.json` (480 chuỗi viết lại cho tự nhiên, đúng thuật ngữ báo tài chính) được `dich_vi.py` áp vào gói tiếng Việt của bản gốc lúc dựng image.
- Cập nhật bản gốc: `sh ~/personal-site/the-gioi/cap-nhat.sh` trên Mac mini.
- Mã nguồn tương ứng (AGPL mục 13): mã gốc ở commit ghi trong chú thích đầu `dashboard.html`, cộng các file trong thư mục này.
- Vá Claude cho đường LLM generic: `va_llm.py` bọc body gửi tới `LLM_API_URL` bằng `hplBoNhiet()`, bỏ `temperature` và `top_p` khi tên model bắt đầu bằng `claude` (Claude 5.5 và 4.x trả 400 nếu còn các trường này; nhà cung cấp khác giữ nguyên). Chạy lúc dựng image trên file JS trong `/app/api`, in số chỗ vá và dừng nếu số chỗ khác dự kiến (bản gốc đổi mã). Mã vá công khai theo AGPL-3.0.
