# hoangphucle.com

[Tiếng Việt](#tiếng-việt) · [English](#english)

![Trang chủ](docs/anh/trang-chu.jpg)

## Tiếng Việt

Mã nguồn trang cá nhân **[hoangphucle.com](https://hoangphucle.com)** của Hoàng Phúc, sinh viên Quản trị Kinh doanh, quan tâm tới tài chính và thị trường. Toàn bộ trang tự viết bằng Flask, chạy trên một chiếc Mac Mini ở nhà và ra Internet qua Cloudflare Tunnel, không thuê máy chủ, không mở cổng router.

> Đây là bản công khai, được xuất tự động từ repo riêng sau mỗi lần thêm tính năng. Khoá bí mật, dữ liệu người dùng, cơ sở dữ liệu, ghi chú nội bộ và thông tin máy chủ đã được lọc ra; mỗi bản đều qua gitleaks và một bộ mẫu cấm trước khi đẩy lên.

### Có gì trong trang

| Khu | Nội dung |
|---|---|
| **Phân tích** | Bài phân tích vĩ mô và chứng khoán Việt Nam, song ngữ, có biểu đồ, thẻ số liệu tự vẽ, trình chiếu. Bài thả vào một thư mục chờ là trang tự kiểm định dạng và đăng sau khoảng 10 giây. |
| **Thị trường** | VN30, bản đồ nhiệt toàn thị trường, vàng, tỷ giá, tiền điện tử; bộ lọc và so sánh cổ phiếu; bảng vĩ mô, mốc vĩ mô sắp tới (tải được file `.ics`). |
| **LaTeX Editor** | Soạn LaTeX ngay trên trình duyệt, xem PDF cạnh bên, cùng sửa và bình luận, lịch sử từng file, nhiều mẫu có sẵn, xuất sang Overleaf. Bộ dịch chạy trong hộp cát của macOS. |
| **Tài liệu tham khảo** | Dán DOI, ISBN hay link để ra trích dẫn Harvard, APA, MLA, Chicago, IEEE (dữ liệu Crossref, Open Library); lưu dự án và chia sẻ. |
| **Hỏi trợ lý AI** | Khung trò chuyện với trợ lý AI của chủ trang (repo [tro-ly-ai](https://github.com/Cubon56931767/tro-ly-ai)): hỏi chung, để lời nhắn, đặt lịch hẹn. |
| **Góc trò chơi** | Sàn ảo (giao dịch giả với giá thật), đoán VN-Index, đoán chữ kinh tế, cỗ máy thời gian đầu tư, gõ tiếng Việt nhanh... |
| **Còn lại** | Sổ lưu bút, Ghi chép và Vườn ghi chú, Đọc tin (RSS), thư viện tài liệu, góc ôn thi IELTS và CFA, lịch âm, bầu trời và trạm ISS, tường pixel, hộp thư thời gian, săn vé máy bay, bot Telegram, thống kê lượt xem có lọc bot, PWA, giao diện sáng và tối. |

<p>
<img src="docs/anh/latex.jpg" width="49%" alt="LaTeX Editor">
<img src="docs/anh/tham-khao.jpg" width="49%" alt="Tài liệu tham khảo">
<img src="docs/anh/tro-ly.jpg" width="49%" alt="Hỏi trợ lý AI">
<img src="docs/anh/choi.jpg" width="49%" alt="Góc trò chơi">
</p>

### Kỹ thuật

- **Python 3 + Flask + SQLite**, phục vụ bằng waitress ở `127.0.0.1`, đưa ra ngoài bằng Cloudflare Tunnel; launchd giữ dịch vụ luôn chạy.
- `app.py` là lõi (cấu hình, cơ sở dữ liệu, bảo vệ, hàm chung); mỗi khu trang là một module trong `trang/`; việc chạy nền ở `viec_nen.py`.
- Bảo vệ: CSP chặt, CSRF, giới hạn tần suất, khoá đăng nhập sau nhiều lần sai, `/admin` hai lớp (Cloudflare Access và mật khẩu), chống SSRF khi đọc link ngoài.
- Sao lưu tự động trong máy và lên Cloudflare R2 (mã hoá trước khi gửi); một máy dự phòng tự nhận khách ở chế độ chỉ đọc khi máy chính mất điện.
- Gần 1.900 phép thử (`unittest`).
- Giao diện viết tay bằng HTML, CSS và JavaScript thuần; một số phần (LaTeX Editor) đóng gói bằng esbuild trong `frontend/`.

### Chạy thử trong máy

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env              # điền SECRET_KEY, ADMIN_PASSWORD
.venv/bin/python serve.py         # mở http://127.0.0.1:8090
```

Muốn xem nhanh với dữ liệu giả, không cần `.env`: `.venv/bin/python tests/preview_server.py`.

Chạy kiểm thử: `.venv/bin/python -m unittest discover -s tests`.

## English

Source code of **[hoangphucle.com](https://hoangphucle.com)**, the personal website of Hoang Phuc, a business administration student interested in finance and markets. It is a hand-built Flask app that runs on a Mac Mini at home and is served through Cloudflare Tunnel.

> This is the public mirror, exported automatically from a private repository after each new feature. Secrets, user data, databases, internal notes and server details are stripped out, and every export is checked with gitleaks and a list of forbidden patterns before it is pushed.

**Highlights:** Vietnamese macro and equity analysis posts that publish themselves from a drop folder; a live market board with heatmap, screener and macro calendar; an in-browser collaborative LaTeX editor with PDF preview; a citation generator (Harvard, APA, MLA, Chicago, IEEE); a chat box for the owner's AI assistant ([tro-ly-ai](https://github.com/Cubon56931767/tro-ly-ai)); finance mini-games including a paper-trading floor; and many smaller pages. Around 1,900 unit tests.

**Run locally:** see the commands above (`pip install -r requirements.txt`, copy `.env.example` to `.env`, then `python serve.py`), or `python tests/preview_server.py` for a preview with fake data.

---

© Hoàng Phúc. Mã nguồn công khai để tham khảo; nội dung bài viết thuộc về tác giả.
