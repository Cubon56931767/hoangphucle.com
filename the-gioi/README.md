# Bảng tin thế giới (the-gioi.hoangphucle.com)

Bản tự chạy, không chính thức, của [World Monitor](https://github.com/koala73/worldmonitor) (giấy phép AGPL-3.0).
Tên "World Monitor" là nhãn hiệu của dự án gốc; trang này không phải trang chính thức.

- Chạy image dựng sẵn của dự án gốc trong máy ảo colima riêng trên Mac mini (hồ sơ `the-gioi`, tách khỏi máy ảo của Immich và Paperless; `colima start -p the-gioi --cpu 2 --memory 3 --vm-type vz`, LaunchAgent `vn.colima.the-gioi` tự bật khi đăng nhập), chỉ nghe ở `127.0.0.1:3000`; Cloudflare Tunnel đưa ra `the-gioi.hoangphucle.com`.
- Phần sửa duy nhất: `dashboard.html` do `tuy_bien.py` viết lại (tên hiển thị, dải ghi nguồn, mặc định tiếng Việt, bố cục thiên về tài chính, bật tin Việt). `?lang=en` giữ nguyên bản gốc tiếng Anh.
- `docker-compose.override.yml`: đặt cạnh `docker-compose.yml` gốc; bind cổng về 127.0.0.1 và dựng image nhỏ `worldmonitor-tuy-bien:local` từ image gốc, chép `dashboard.html` đã tùy biến vào (máy ảo colima không gắn thư mục home của Mac nên không bind mount file được).
- Nạp dữ liệu định kỳ: `com.hoangphucle.the-gioi-seed.plist` (mẫu LaunchAgent chạy `scripts/run-seeders.sh` mỗi giờ), chép vào `~/Library/LaunchAgents/` rồi `launchctl bootstrap gui/$(id -u)`.
- Ô "Căng thẳng địa chính trị": cần `seed-gdelt-bulk-materializer.mjs` chạy mỗi 15 phút. Nó nạp mỗi lượt chạy tối đa 2 ngày lịch sử và cần đủ 90 ngày (96 mốc mỗi ngày) mới chấm điểm; điểm cũng chỉ hiện khi dữ liệu mới hơn 45 phút. Chạy mỗi giờ thì lâu đầy và có lúc quá hạn, nên có thêm `com.hoangphucle.the-gioi-gdelt.plist` (mỗi 15 phút chạy seeder này và `seed-tension-evidence.mjs`, log `~/the-gioi/gdelt.log`). Cài như LaunchAgent seeder; sau khi cài khoảng 10 giờ là đủ 90 ngày. Không cần khoá API.
- Khoá API: chạy `bash the-gioi/nhap-khoa.sh` trên MacBook (xem mục "Đăng ký khoá miễn phí" bên dưới); khoá đi qua SSH vào `.env` trên Mac mini, không hiện ra màn hình.
- Chữ tiếng Việt: `vi-sua.json` (480 chuỗi viết lại cho tự nhiên, đúng thuật ngữ báo tài chính) được `dich_vi.py` áp vào gói tiếng Việt của bản gốc lúc dựng image.
- Cập nhật bản gốc: `sh ~/personal-site/the-gioi/cap-nhat.sh` trên Mac mini.
- Mã nguồn tương ứng (AGPL mục 13): mã gốc ở commit ghi trong chú thích đầu `dashboard.html`, cộng các file trong thư mục này.
- Vá Claude cho đường LLM generic: `va_llm.py` bọc body gửi tới `LLM_API_URL` bằng `hplBoNhiet()`, bỏ `temperature` và `top_p` khi tên model bắt đầu bằng `claude` (Claude 5.5 và 4.x trả 400 nếu còn các trường này; nhà cung cấp khác giữ nguyên). Chạy lúc dựng image trên file JS trong `/app/api`, in số chỗ vá và dừng nếu số chỗ khác dự kiến (bản gốc đổi mã). Mã vá công khai theo AGPL-3.0.
- Ngôn ngữ của phân tích AI theo giao diện (`va_llm.py`, `bam_ten.py`): khách xem tiếng Việt (mặc định hay `?lang=vi`) nhận tóm tắt bài và bản tin quốc gia bằng tiếng Việt văn phong báo tài chính, `?lang=en` giữ tiếng Anh. Tóm tắt bài (`summarize-article`) vốn đã nhận `lang`, đưa vào prompt và khoá cache; bản tin quốc gia vốn chỉ có dòng riêng cho tiếng Pháp nên đã thêm tiếng Việt và nâng phiên bản khoá cache. Chat analyst trả lời theo ngôn ngữ câu hỏi. Chưa làm: "Tóm tắt thế giới" (AI Insights, khoá Redis `news:insights:v1` dùng chung), phân tích cổ phiếu, deduct-situation (client không gửi `lang`).
- Qua mặt cache Cloudflare cho asset đã sửa: asset của image gốc có `cache-control: immutable` một năm. `bam_ten.py` chép file đã sửa sang tên có hậu tố hash nội dung (`locale-vi-XXXX.hpl-<8 ký tự>.js`, giữ cả file tên cũ) và chèn import map vào `dashboard.html` (no-store) ánh xạ URL cũ sang URL mới, nên không phải đổi nội dung các chunk khác.
- Tóm tắt bài với Claude 5.5: model mặc định suy nghĩ trước và phần đó tính vào `max_tokens` nên bản tóm tắt ra rỗng; `va_llm.py` thêm `thinking: {type: "between_tools"}` (cách API chỉ để tắt suy nghĩ trên model này) vào request tóm tắt trực tiếp khi `LLM_MODEL` là claude.
- Tóm tắt thế giới (AI Insights) bằng tiếng Việt: `seed-insights` chỉ ghi một bản tiếng Anh vào `news:insights:v1`. `dich_insights.py` (chạy trong LaunchAgent seeder sau `run-seeders.sh`) đọc khoá đó qua Redis REST, dịch `worldBrief` và `briefStoryLines` bằng `/v1/messages` (claude-sonnet-5-5, tắt suy nghĩ), kiểm số liệu, dấu trích `[n]` và dòng không đổi rồi ghi `news:insights:v1:vi` (sống 6 giờ); lỗi thì bỏ qua và giữ bản Anh. `va_bootstrap.py` thêm khoá bootstrap `insightsVi` (nhóm on-demand, cache 60 giây, mỗi khoá một URL nên CDN không trộn Anh với Việt). `tuy_bien.py` chèn script bọc `fetch`: giao diện tiếng Việt thì thay `data.insights` trong phản hồi `/api/bootstrap` bằng bản Việt, chỉ khi hai bản cùng `generatedAt`; tiếng Anh không đổi. Chạy tay: `python3 ~/personal-site/the-gioi/dich_insights.py`.
- Bản tin quốc gia (`get-country-intel-brief`) trả rỗng vì Claude 5.5 mặc định suy nghĩ và phần đó ăn hết trần 1100 token (log "Token-limited completion"); `va_llm.py` nâng trần lên 4000 khi `LLM_MODEL` là claude.
- Tiêu đề bản tin quốc gia tiếng Việt: khung do lời nhắc gốc quy định và client nhận ra bằng chữ tiếng Anh đúng chữ, nên `va_llm.py` bắt AI dùng bộ tiêu đề Việt (TÌNH HÌNH HIỆN TẠI, TÁC ĐỘNG ĐỐI VỚI <nước>, RỦI RO CHÍNH, TRIỂN VỌNG với 24/48/72 GIỜ TỚI, ĐIỂM CẦN THEO DÕI) khi `lang=vi`, và `va_tieu_de.py` vá chunk `format-intel-brief` để client nhận bộ đó (bam_ten.py đổi tên chunk theo hash).
- Biến thể (Tech, Finance, Hàng hoá, Năng lượng, Tin vui): bản gốc chọn theo tên miền con và nút chuyển trỏ sang `*.worldmonitor.app`. `va_bien_the.py` vá hai chunk (chỗ tính SITE_VARIANT và bảng URL nút chuyển, cả đường dự phòng của menu điện thoại) để biến thể chọn bằng `?variant=<tên>` ngay trên `the-gioi.hoangphucle.com`; `tuy_bien.py` đặt `window.hplBienThe` từ tham số (nhớ trong sessionStorage, giữ tham số khi app viết lại URL), cất và nạp riêng bố cục bảng, lớp bản đồ cho từng biến thể (thay cho localStorage riêng của mỗi tên miền con). Mặc định tiếng Việt, bố cục tài chính (v2, chỉ bật thêm bảng tỉ giá) chỉ áp cho bản chính `full`; biến thể khác giữ bố cục gốc. Nhãn "Good News" đổi thành "TIN VUI" bằng script nhỏ vì gói tiếng Việt không có chữ này.
- Đăng nhập bằng tài khoản hoangphucle.com (tài khoản LaTeX Editor, hạng đồng bộ với trợ lý): nút Sign in mở `/hpl/dang-nhap`. Flask (`trang/the_gioi.py`) chuyển sang `hoangphucle.com/the-gioi/cap-ve`, chưa đăng nhập thì qua trang đăng nhập LaTeX rồi quay lại, cấp mã một lần ký HMAC (60 giây, dùng một lần, gắn với cookie trạng thái của trình duyệt đã bấm), rồi `/hpl/nhan` đặt cookie phiên riêng của the-gioi (`hpl_tg`, HttpOnly, Secure, SameSite=Lax, 30 ngày, thu hồi bằng cách xoá dòng trong `the_gioi_phien`).
- Quyền theo hạng, kiểm ở máy chủ cho mọi API Pro: Thân thiết và Chủ trang dùng mọi API Pro (hạng bảng tin là mức cao nhất giữa hạng tài khoản và mã nhãn; mức LaTeX "Không giới hạn" tính như Chủ trang, hiện tên "Không giới hạn"); WM Analyst theo lượt mỗi ngày (Cơ bản 5, Bạn bè 20, Thân thiết 50, Chủ trang không giới hạn; bảng `the_gioi_luot`, hết lượt trả 429 kèm câu tiếng Việt). Các API Pro gọi AI (`analyze-stock`, `classify-event`, `deduct-situation`, `get-country-intel-brief` (ô Bản tin tình báo của bảng quốc gia; khách chưa đăng nhập vẫn chuyển tiếp không kèm khoá, nhận 401 của bản gốc), `run-scenario`, `trigger-simulation`; danh sách `DUONG_PRO_AI`) có trần riêng, gộp chung, tách khỏi lượt WM Analyst: Thân thiết 50 lượt mỗi ngày, Chủ trang không giới hạn (cột `pro` của `the_gioi_luot`), hết lượt trả 429 tiếng Việt, lỗi từ bảng tin thì trả lại lượt; `/hpl/toi` trả thêm `luot_pro_ngay` và `con_luot_pro`. Flask chuyển tiếp tới `127.0.0.1:3000` kèm `X-WorldMonitor-Key` là một khoá vận hành (biến `THE_GIOI_KHOA_VAN_HANH` trong `.env` của trang, cùng giá trị phải nằm trong `WORLDMONITOR_VALID_KEYS` của `.env` World Monitor; bản gốc chỉ nhận khoá vận hành, không nhận `WORLDMONITOR_RELAY_KEY` cho API Pro), giữ luồng SSE, bỏ cookie và Authorization của trình duyệt. Không cookie thì 401.
- Client mở Pro theo đúng đường bản gốc dành cho bản tự chạy: `/api/selfhost-key` (Flask trả lời) báo `active` cho hạng Pro nên `isSelfHostKeyUnlocked()` đúng, không vá chunk nào cho việc này. Hạng thấp hơn chỉ mở WM Analyst: `va_dang_nhap.py` vá hai chỗ trong chunk App (bảng `chat-analyst` và ô Analyst nổi đọc `window.hplAnalyst`), chạy sau `va_bien_the.py`, đếm chỗ như các script vá khác. Bản tự chạy không có Clerk nên app gốc không vẽ nút Sign in (`renderSignedOut` thoát sớm); script `DANG_NHAP` tự vẽ nút `#hpl-vao` (cạnh `#authWidgetMount`, từ 768px) và `#hpl-vao-dt` (menu điện thoại) khi chưa đăng nhập, chữ "Đăng nhập" hay "Sign in" theo ngôn ngữ, mang lớp `auth-signin-btn` nên bộ bắt click dẫn tới `/hpl/dang-nhap`. Script `DANG_NHAP` trong `tuy_bien.py` đọc cookie dấu `hpl_tg_dn`, vẽ ô tài khoản (tên, hạng, lượt còn lại, Đăng xuất bằng POST có mã chống CSRF) và hiện thông báo lỗi tiếng Việt của WM Analyst. `AN_DANG_NHAP` nay chỉ còn ẩn dải mời Pro, liên kết /pro, mục widget AI và MCP, Latest Brief (cần tài khoản Clerk và bản tin soạn riêng, bản tự chạy không có); ô Analyst ẩn khi chưa đăng nhập, nút xuất ẩn khi chưa ở hạng Pro.
- Tunnel: `/hpl/*`, `/api/selfhost-key`, `/api/chat-analyst` và các API Pro phải đi vào Flask (cổng 8090), còn lại vẫn tới cổng 3000. Mẫu ingress ở `tunnel-ingress-mau.yml` (danh sách đường lập từ `trang/the_gioi.py`, test kiểm khớp). Flask chỉ trả lời các đường này khi Host là `the-gioi.hoangphucle.com`, mọi đường khác trên host đó trả 404.
- Chữ tiếng Anh viết thẳng trong mã gốc (không qua gói ngôn ngữ nên `vi-sua.json` không sửa được): thanh tab dưới cùng trên điện thoại, nút Light Mode/Dark Mode, tên bảng và nút lọc của biến thể Tin vui. `DICH_THEM` trong `tuy_bien.py` thay đúng các nút chữ trùng trọn một khoá, chỉ khi giao diện là tiếng Việt.
- Dải ghi công nằm ở đáy trang, ngoài vùng app: `#app` thu bớt đúng chiều cao dải (biến `--hpl-dai-h`), thanh tab điện thoại nhích lên trên dải.
- Rà soát 17/12/2026: `va_khach.py` (chạy sau `va_dang_nhap.py`) đổi hộp đăng nhập Clerk, thông báo "Sign-in is not available in this build." của `openClerkSurface`, thành chuyển sang `/hpl/dang-nhap`, và bỏ ba lời mở `worldmonitor.app/pro`. Nút Follow (thanh "Weekly updates by email" của bảng nước) do `DANG_NHAP` trong `tuy_bien.py` điều khiển: chưa đăng nhập thì ghi nước đang xem vào sessionStorage rồi chuyển tới `/hpl/dang-nhap` (vào xong tự theo dõi), đã đăng nhập thì POST `/hpl/theo-doi` (đường nằm trong `hpl/.*` nên tunnel không đổi); ngôi sao Follow và nút thông báo của bản gốc bị ẩn vì chỉ lưu trong trình duyệt. `CHAN_NGOAI` chặn `/_vercel/insights/script.js` (trả HTML) và đổi tệp ranh giới ở `maps.worldmonitor.app` sang `/data/`. `AN_DANG_NHAP` ẩn liên kết về `worldmonitor.app`, nút tải ứng dụng và lớp bản đồ không có dữ liệu (`LOP_AN`). Ô tài khoản là chữ cái đầu có menu nhỏ; thanh trên co giãn (`TAI_KHOAN_CSS`).
- Rà soát lần 2 (17/12/2026), mọi thứ nằm trong `tuy_bien.py` (chạy ở trình duyệt, không đụng chunk): `TEN_O`, `NHAN_O`, `KHUNG_CHO`, `MISSION`, `MAU_DICH` dịch tên ô, nhãn nhỏ, khung chờ, cửa sổ Mission (cả title, aria-label), dòng trạng thái bản tin quốc gia và dòng "News coverage"; `KHOA_THO` sửa chú thích lộ khoá của ô Theo dõi ngân hàng trung ương (mã gốc gọi `t()` lúc nạp module, trước khi có gói ngôn ngữ). `CHAN_NGOAI` trả rỗng đúng dạng cho năm API của lớp đã ẩn (gián đoạn internet, bất thường lưu lượng, DDoS, khí hậu, gây nhiễu GPS) nên không còn 503. Ẩn bằng CSS: ô `internet-disruptions`, `aaii-sentiment` (aaii.com trả 403), `cot-positioning` (CFTC trả 403), `consumer-prices` (cần dịch vụ consumer-prices-core riêng), `airline-intel` (cần AviationStack trả phí), `climate` (thiếu nền Open-Meteo, hay bị 429), nhóm Nhà phát triển và link trang tĩnh trong Cài đặt, và ba thẻ bản tin quốc gia khi đang lỗi (điểm 5 yếu tố, Hoạt động công nghiệp, Lịch sử hằng ngày). Khoá miễn phí còn thiếu và nơi đăng ký: mục "Đăng ký khoá miễn phí".

## Đăng ký khoá miễn phí

Nhập khoá xong, ô và lớp tương ứng **tự hiện** khi dữ liệu đã nạp, không phải sửa mã hay dựng lại bảng tin. Mỗi khoá làm riêng được: có khoá nào nhập khoá đó, chạy lại lúc nào cũng được.

### Cách nhập

Trên MacBook, ở thư mục repo (bản mới nhất phải đã có trên Mac mini):

```bash
bash the-gioi/nhap-khoa.sh
```

Script hỏi từng khoá, ghi "đang có" hay "chưa có". Dán khoá (không hiện ra) rồi Enter; Enter trống thì giữ nguyên. Muốn nhập vài khoá thôi: `bash the-gioi/nhap-khoa.sh EIA_API_KEY AISSTREAM_API_KEY`. Sau đó nó sao lưu `.env` (`.env.truoc-khoa-<giờ>`), ghi khoá, khởi động lại container, gọi thử từng dịch vụ và báo HỢP LỆ hay BỊ TỪ CHỐI, rồi nạp dữ liệu ở nền (xem `~/the-gioi/khoa-nap.log` trên Mac mini). Vài phút sau tải lại bảng tin (ô tự hiện sau lần tải thứ nhất hay thứ hai).

### Nên làm trước (mở phần đang ẩn)

| Dịch vụ | Biến | Đăng ký ở | Cần gì, mất bao lâu | Mở |
|---|---|---|---|---|
| AISStream | `AISSTREAM_API_KEY` | https://aisstream.io/apikeys | Đăng nhập bằng GitHub, lấy ngay | Lớp AIS, tàu chở dầu trực tiếp |
| EIA | `EIA_API_KEY` | https://www.eia.gov/opendata/register.php | Email, khoá gửi qua thư sau vài phút | Ô Giá nhiên liệu, tồn kho dầu khí |
| Cloudflare Radar | `CLOUDFLARE_API_TOKEN` | https://dash.cloudflare.com/profile/api-tokens | Tài khoản Cloudflare sẵn có; Create Token, Custom token, quyền Account > Radar > Read | Ô và lớp Gián đoạn internet |
| Copernicus Data Space | `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET` | https://dataspace.copernicus.eu | Đăng ký, xác nhận email, vào Dashboard tạo OAuth client, khoảng 10 phút | Lớp và thẻ Hoạt động công nghiệp |
| Windy Webcams | `WINDY_API_KEY` | https://api.windy.com/keys | Tài khoản Windy, chọn Webcams API (gói miễn phí), ngay | Lớp Webcam |
| UCDP | `UCDP_ACCESS_TOKEN` | https://ucdp.uu.se/apidocs/ | Gửi email cho người quản API (địa chỉ ghi ở trang đó), nói mục đích dùng; 3 đến 5 ngày làm việc | Lớp Xung đột vũ trang |
| USDA FAS | `USDA_FAS_PSD_API_KEY` | https://api.data.gov/signup/ | Email, lấy ngay | Dự trữ lương thực, Bảng điểm 5 yếu tố |

### Làm thêm khi rảnh

| Dịch vụ | Biến | Đăng ký ở | Cần gì | Mở |
|---|---|---|---|---|
| OpenAQ | `OPENAQ_API_KEY` | https://explore.openaq.org/register | Email | Chất lượng không khí |
| WAQI | `WAQI_API_KEY` | https://aqicn.org/data-platform/token/ | Email xác nhận | Chất lượng không khí |
| IOM DTM | `DTM_API_KEY` | https://dtm.iom.int/data-and-analysis/dtm-api | Tài khoản, đăng ký gói API | Di dời dân |
| ENTSO-E | `ENTSO_E_TOKEN` | https://transparency.entsoe.eu/ | Đăng ký, gửi email xin quyền RESTful API, vài ngày | Giá điện châu Âu |
| ACLED | `ACLED_EMAIL`, `ACLED_PASSWORD` | https://acleddata.com/user/register | Tài khoản myACLED (email cơ quan được quyền rộng hơn); đặt mật khẩu riêng cho dịch vụ này | Biểu tình, xung đột chi tiết |
| GIE AGSI | `GIE_API_KEY` | https://agsi.gie.eu/account | Email | Kho khí đốt châu Âu |
| WTO | `WTO_API_KEY` | https://apiportal.wto.org/ | Tài khoản, đăng ký gói Timeseries | Thương mại |
| UN Comtrade | `COMTRADE_API_KEYS` | https://comtradedeveloper.un.org/ | Tài khoản, gói miễn phí | Thương mại song phương |
| SAM.gov | `SAM_GOV_API_KEY` | https://open.gsa.gov/api/get-opportunities-public-api/ | Tài khoản SAM.gov | Mua sắm công (ô Pro) |
| Manitoba 511 | `MANITOBA_511_KEY` | https://www.manitoba511.ca/developers/doc | Tài khoản My 511 | Đường bộ Canada |
| e-Stat | `ESTAT_APPID` | https://www.e-stat.go.jp/api/ | Tài khoản (trang tiếng Nhật, Anh) | CPI Nhật |
| IMF | `IMF_API_KEY` | https://portal.api.imf.org/ | Tài khoản | Số liệu IMF |
| Alpha Vantage | `ALPHA_VANTAGE_API_KEY` | https://www.alphavantage.co/support/#api-key | Email; 25 lượt/ngày | Giá dự phòng |
| CoinGecko Demo | `COINGECKO_DEMO_API_KEY` | https://www.coingecko.com/en/api/pricing | Tài khoản | Giá tiền mã hoá |
| OpenSky | `OPENSKY_CLIENT_ID`, `OPENSKY_CLIENT_SECRET` | https://opensky-network.org/ | Tài khoản, tạo API client | Chuyến bay |
| ReliefWeb | `RELIEFWEB_APPNAME` | https://apidoc.reliefweb.int/ | Xin duyệt tên ứng dụng | Tin thảm hoạ |
| NVD | `NVD_API_KEY` | https://nvd.nist.gov/developers/request-an-api-key | Email | Lỗ hổng CVE |
| AlienVault OTX | `OTX_API_KEY` | https://otx.alienvault.com/api | Tài khoản | Mối đe doạ mạng |
| AbuseIPDB | `ABUSEIPDB_API_KEY` | https://www.abuseipdb.com/account/api | Tài khoản | Mối đe doạ mạng |
| URLhaus | `URLHAUS_AUTH_KEY` | https://auth.abuse.ch/ | Đăng nhập tài khoản ngoài | Mối đe doạ mạng |
| FAA NOTAM | `NOTAM_KEY`, `NOTAM_SECRET` | https://api.faa.gov/ | Phải được FAA duyệt, có thể vài tuần | Đóng không phận |

FRED, Finnhub, NASA FIRMS đã có (Enter để giữ).

### Trả phí, script không hỏi

Claude (`ANTHROPIC_API_KEY`, đang dùng; đổi khoá bằng `nhap-khoa.sh --claude`), AviationStack (`AVIATIONSTACK_API`, gói miễn phí chỉ 100 lượt/tháng nên không đủ cho ô Ô vận hành), ICAO (`ICAO_API_KEY`), Wingbits (`WINGBITS_API_KEY`, gây nhiễu GPS), X (`X_BEARER_TOKEN`), OpenRouter, Exa, Brave, Firecrawl. Phần cần các khoá này vẫn ẩn.

Không mở được bằng khoá: AAII và COT (nguồn chặn địa chỉ mạng Việt Nam), mực nước hồ chứa (nguồn NASA trả 403), căn cứ quân sự (cần kho R2 riêng của bản gốc), consumer-prices (cần dịch vụ riêng), Latest Brief và Thông báo (cần tài khoản Clerk).

### Ẩn có điều kiện

`tuy_bien.py` (`CO_DIEU_KIEN`) ẩn sẵn bằng CSS. Trên trình duyệt, sau khi trang tải xong, script hỏi `/api/health?compact=1` (công khai, liệt kê khoá dữ liệu đang có vấn đề) và riêng AIS hỏi trạng thái nối AISStream; phần nào đã có dữ liệu thì gắn lớp `hpl-co-<cờ>` để hiện, và nhớ trong trình duyệt cho lần sau.
