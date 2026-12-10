# Hướng dẫn viết và đăng bài phân tích (cho agent)

File này dành cho mọi agent (Claude Code, Claude Cowork, hay công cụ khác) được giao viết bài cho mục **Phân tích** của https://hoangphucle.com/phan-tich. Đọc hết trước khi viết. Làm đúng thì bài tự lên web khoảng 10 giây sau khi lưu, và chủ trang nhận tin báo qua Telegram.

## 1. Tóm tắt nhanh

1. Viết bài theo mục 3 đến 6, lưu thành `bai.md` có khối thông tin ở đầu (mục 6).
2. Đặt bài và hình vào **hộp chờ trên Mac Mini**:
   `/Users/chumay/personal-site/content/phan-tich-cho/<slug>/`
   gồm `bai.md`, `hinh-1.png`, `hinh-2.png`... Tên thư mục chính là `slug`.
3. Chép đủ bài và hình rồi mới tạo file rỗng `XONG` trong thư mục đó. **File `XONG` luôn tạo sau cùng.**
4. Khoảng 10 giây sau, trang tự kiểm tra và đăng. Đạt thì bài lên `https://hoangphucle.com/phan-tich/<slug>` và Telegram báo "Phân tích mới". Lỗi thì thư mục bị chuyển sang `content/phan-tich-loi/<slug>/` kèm `loi.txt`, và Telegram báo lý do.

Muốn kiểm tra trước khi gửi (trên MacBook hay Mac Mini, trong thư mục trang):

```bash
.venv/bin/python phan_tich.py content/phan-tich-cho/<slug>/bai.md
```

In ra `Đạt` là gửi được. Có lỗi thì lệnh in từng lỗi bằng tiếng Việt.

## 2. Ba loại bài

| | Bài tuần (`loai: tuan`) | Cập nhật nhanh (`loai: cap-nhat`) |
| --- | --- | --- |
| Khi nào | Mỗi tuần một bài, thường sáng Chủ nhật, tổng kết cả tuần | Mỗi 2 đến 3 ngày, khi có biến động hay tin chính sách đáng chú ý |
| Độ dài | Khoảng 1.800 đến 3.000 chữ (10 đến 15 phút đọc) | Khoảng 400 đến 900 chữ (2 đến 5 phút đọc) |
| Hình | 1 đến 3 hình (sơ đồ cơ chế, biểu đồ so sánh). Biểu đồ số liệu nên vẽ bằng khối `bieu-do` (mục 7.1) | 0 đến 1 hình |
| Bố cục | Mục 4.1 | Mục 4.2 |
| Tiêu đề | "Phân tích tuần 2 đến 6/11/2026: <ý chính>" | "Cập nhật nhanh 8/11/2026: <ý chính>" |

**Bài kiến thức (`loai: kien-thuc`)**, thêm ngày 10/11/2026: giải thích một khái niệm hay gỡ một cách hiểu sai (ví dụ "FX swap và OMO: đổi dạng tài sản, không làm ngân hàng có thêm vốn"). Khoảng 600 đến 1.200 chữ, không gắn với số liệu của tuần nào nên **không cần `so_lieu_den`**. Bố cục gợi ý: đoạn mở nêu cách hiểu sai, 3 đến 5 mục `##` đi từ khái niệm tới ví dụ (bảng chữ T, công thức, con số giả định ghi rõ là giả định), một mục "Phản biện lại chính mình", bảng "Ôn lại khái niệm", rồi "Nguồn". Tiêu đề là một nhận định, không cần ngày. Ý lấy từ bài của người khác thì ghi nguồn và viết lại bằng lời của mình, không chép.

Bài đầu tiên làm mẫu chuẩn cho bài tuần: https://hoangphucle.com/phan-tich/2026-11-06-nhnn-doi-tien-ngan-lay-tien-dai (bản Markdown gốc: thêm `.md` vào cuối link). Bài đăng thẳng trên Mac Mini không nằm trong git, nên muốn xem mẫu thì đọc qua link đó.

## 3. Cách phân tích

Mục tiêu là **giải thích cơ chế**, không chỉ kể tin. Người đọc là sinh viên tài chính tự học, nên mỗi kết luận phải đi kèm con số, nguồn và lý do.

### 3.1. Bắt đầu từ số liệu

Gom số liệu mới nhất trước khi viết, ghi rõ ngày của từng con số. Danh mục nên xem mỗi tuần:

- **Tỷ giá:** tỷ giá trung tâm, giá bán USD ở Vietcombank, giá USD tự do (Hà Nội), chỉ số USD (DXY).
- **Tiền tệ, lãi suất:** lãi suất liên ngân hàng qua đêm và 1 tháng (VND và USD), nghiệp vụ thị trường mở (OMO: bơm hay hút ròng, kỳ hạn, lãi suất), hoán đổi ngoại tệ nếu có, lãi suất huy động tham chiếu, tăng trưởng tín dụng.
- **Giá cả:** CPI so với cùng kỳ và bình quân từ đầu năm, lạm phát cơ bản, giá xăng dầu điều hành.
- **Thế giới:** lãi suất Fed và xác suất thay đổi ở kỳ họp tới (fed funds futures), lợi suất trái phiếu Mỹ, quyết định của các ngân hàng trung ương lớn.
- **Chứng khoán:** VN-Index (đóng cửa, thay đổi tuần, từ đầu năm), giá trị giao dịch HOSE, khối ngoại mua hay bán ròng (bao nhiêu phiên liên tiếp), nhóm ngành và mã dẫn dắt, vùng hỗ trợ và kháng cự lấy từ báo cáo của công ty chứng khoán.

Chỉ dùng số có nguồn. Số tự tính (lãi suất thực, điểm hoán đổi, chi phí vốn tổng hợp, ngày đáo hạn) thì nói rõ là tự tính, và ghi lại ở câu cuối bài.

### 3.2. Lập luận

- **Tách bạch con số:** trần và số thực tế (trần 2 tỷ USD không phải số tiền chắc chắn vào hệ thống), danh nghĩa và thực (lãi suất thực theo Fisher: r ≈ i − π), lạm phát chung và lạm phát cơ bản, kỳ hạn ngắn và kỳ hạn dài.
- **Đi từ trên xuống (top-down):** chính sách tiền tệ, rồi lãi suất và tỷ giá, rồi tới chứng khoán. Nói rõ nhóm ngành nào nhạy với yếu tố nào (bất động sản và chứng khoán nhạy với chi phí vốn).
- **Tách lực trong nước và lực bên ngoài:** ví dụ tỷ giá giảm là nhờ NHNN hay nhờ USD yếu.
- **Giải thích bằng khái niệm:** nêu cơ chế bằng khái niệm kinh tế có tên gọi (ngang giá lãi suất có phòng ngừa, nguyên tắc Tinbergen, carry...), rồi áp vào số thật của tuần.
- **Tự phản biện:** mỗi phần lớn có ít nhất một đoạn "Phản biện lại chính mình" hay "Nhưng mình muốn phản biện...": nêu điều kiện khiến kết luận sai, và con số nào sẽ cho biết.
- **Hỏi "ai trả giá":** mỗi lựa chọn chính sách có người hưởng và người chịu, nói rõ cả hai.
- **Không khuyến nghị đầu tư:** không bảo mua bán mã nào, không đưa giá mục tiêu như lời khuyên. Vùng kỹ thuật thì trích từ nguồn và ghi nguồn.

### 3.3. Kết bài

- **Bảng kịch bản:** ba dòng Cơ sở, Rủi ro (downside), Tích cực (upside). Các cột là Giả định, Lãi suất và tỷ giá, Chứng khoán. Nói rõ kịch bản cơ sở của mình và điều gì làm nó đổi.
- **Tín hiệu cần theo dõi tuần tới:** 4 đến 6 gạch đầu dòng, mỗi dòng là một con số hay sự kiện kiểm chứng được, có ngày công bố nếu biết.
- **Một câu hỏi chốt:** một câu ngắn nêu điều quan trọng nhất cần trả lời tuần tới.

## 4. Bố cục

### 4.1. Bài tuần

```markdown
<Đoạn mở đầu 3 đến 5 câu: chuyện chính của tuần, vì sao quan trọng, rủi ro lớn nhất và ngày cần nhớ.>

Số liệu tính đến <lúc nào, ví dụ: hết phiên 5/11 và phiên sáng 6/11/2026>.

## Số liệu tuần

| Chỉ tiêu | Mức | Ghi chú |
| --- | --- | --- |
| Tỷ giá trung tâm (6/11) | 25.615 đ/USD | Giảm 8 đồng, phiên giảm thứ 6 liên tiếp |
| Lãi suất liên ngân hàng qua đêm (5/11) | 4,50% | Ngày 3/11 là 3,70% |

## 1. <Chủ đề chính, viết thành nhận định hay câu hỏi>

<Phân tích, có hình nếu cần.>

![<Chú thích, kèm nguồn>](hinh-1.png)

<Đoạn giải thích hình.>

## 2. <Chủ đề thứ hai>

## 3. <Chủ đề thứ ba>

## 4. Chứng khoán: <ý chính>

## Kịch bản và tín hiệu cần theo dõi

| Kịch bản | Giả định | Lãi suất và tỷ giá | Chứng khoán |
| --- | --- | --- | --- |
| Cơ sở | ... | ... | ... |
| Rủi ro (downside) | ... | ... | ... |
| Tích cực (upside) | ... | ... | ... |

Tín hiệu cần theo dõi tuần tới:

- ...

<Một câu hỏi chốt.>

## Ôn lại khái niệm

| Khái niệm | Ý chính | Ví dụ trong bài |
| --- | --- | --- |
| Hoán đổi ngoại tệ (FX swap) | ... | ... |

## Nguồn

- <Tên nguồn> (<năm>) [<Tiêu đề bài>](https://...), <ngày tháng>.

Bài viết để tự học, không phải khuyến nghị đầu tư. <Nói rõ số nào mình tự tính.>
```

Mỗi tiêu đề `##` thành một dòng trong mục lục bên cạnh bài. Đánh số chủ đề trong tiêu đề ("## 1. ...") như mẫu, vì mục lục không tự đánh số.

Bảng "Ôn lại khái niệm" còn là nguồn của trang Thuật ngữ (mục 7.3), nên giữ đúng ô đầu là `Khái niệm` và ba cột như mẫu.

### 4.2. Cập nhật nhanh

```markdown
<Đoạn mở đầu 2 đến 3 câu: chuyện gì vừa xảy ra và ý nghĩa ngắn gọn.>

Số liệu tính đến <lúc nào>.

## Chuyện gì vừa xảy ra

## Số liệu

| Chỉ tiêu | Mức | Ghi chú |
| --- | --- | --- |

## Ý nghĩa

<Có ít nhất một đoạn tự phản biện.>

## Theo dõi tiếp

- ...

## Nguồn

- ...
```

## 5. Văn phong

- Viết tiếng Việt, xưng "mình", câu ngắn, giọng điềm tĩnh, không giật tít.
- Thuật ngữ: lần đầu viết tiếng Việt kèm tiếng Anh trong ngoặc, ví dụ "hoán đổi ngoại tệ (FX swap)", "lãi suất thực (real interest rate)".
- Số viết kiểu Việt Nam: `1.740,73`, `4,50%`, `25.615 đ/USD`, `48.800 tỷ đồng`. Chênh lệch lãi suất ghi là "điểm phần trăm". Khoảng số viết "3,75% đến 4,00%", không dùng dấu gạch.
- Ngày viết `6/11` hay `6/11/2026`. Mỗi con số trong bảng có ngày trong ngoặc ở cột Chỉ tiêu.
- Trích nguồn ngay trong câu: `(Vietnambiz, 2026)`. Cùng nguồn, cùng năm, nhiều bài thì thêm chữ: `(Vietstock, 2026a)`, `(Vietstock, 2026b)`, và mục Nguồn ghi đúng chữ đó.
- Chữ đậm dùng ít. Dấu trừ trong công thức nên dùng ký tự `−`.
- **Tuyệt đối không dùng dấu gạch dài (ký tự U+2014)** ở bất cứ đâu, kể cả trong bảng và chú thích hình. Bài có dấu này sẽ bị từ chối. Thay bằng dấu phẩy, dấu hai chấm, hay chữ "đến".
- Không viết HTML (thẻ như `<br>`, `<span>`): trang tắt HTML thô, thẻ sẽ hiện ra thành chữ.

## 6. Định dạng file

### 6.1. Khối thông tin

Đầu `bai.md` là khối thông tin giữa hai dòng `---`. Chỉ dùng dạng `khoa: gia_tri` và danh sách `[a, b]`. Trường lạ bị coi là lỗi.

```yaml
---
tieu_de: "Phân tích tuần 2 đến 6/11/2026: NHNN đổi tiền ngắn lấy tiền dài"
slug: 2026-11-06-nhnn-doi-tien-ngan-lay-tien-dai
loai: tuan
ngay: 2026-11-06
so_lieu_den: "hết phiên 5/11 và phiên sáng 6/11/2026"
tom_tat: "NHNN hút tiền ngắn qua OMO, mở kênh VND 6 tháng qua hoán đổi ngoại tệ 2 tỷ USD; tỷ giá hạ nhiệt chủ yếu nhờ USD yếu."
the: [lãi suất, tỷ giá, NHNN, Fed, VN-Index]
nhap: false
ngon_ngu: vi
ban_dich: 2026-11-06-sbv-swaps-short-money-for-long-money
cap_nhat: 2026-11-06
---
```

| Trường | Bắt buộc | Quy tắc |
| --- | --- | --- |
| `tieu_de` | có | Tối đa 160 ký tự. Có dấu hai chấm thì đặt trong ngoặc kép |
| `slug` | có | Chỉ `a-z`, `0-9`, `-`; bắt đầu bằng ngày có thật `YYYY-MM-DD-`; **trùng tên thư mục** trong hộp chờ. Ví dụ `2026-11-08-ty-gia-ha-nhiet` |
| `loai` | có | `tuan`, `cap-nhat` hay `kien-thuc` |
| `ngay` | có | Ngày đăng, dạng `YYYY-MM-DD` |
| `so_lieu_den` | có, trừ bài `kien-thuc` | Số liệu tính đến lúc nào, chữ tự do, tối đa 200 ký tự. Hiện thành ô nổi bật đầu bài |
| `tom_tat` | có | Một đến hai câu, tối đa 300 ký tự. Dùng cho danh sách bài, feed, tin Telegram và ảnh chia sẻ |
| `the` | không | Tối đa 12 thẻ, mỗi thẻ tối đa 40 ký tự. Dùng lại tên thẻ đã có (lãi suất, tỷ giá, NHNN, Fed, VN-Index, lạm phát, tín dụng, khối ngoại...) để lọc bài cho gọn |
| `nhap` | không | `true` thì bài là bản nháp: khách không thấy, chỉ chủ trang thấy khi đăng nhập, và Telegram không báo |
| `ngon_ngu` | không | `vi` (mặc định) hay `en`. Bài `en` có `<html lang="en">` và chữ trên trang bài bằng tiếng Anh ("Data as of", "Last updated") |
| `ban_dich` | không | Slug của bản dịch. Bài `vi` hiện link "Read in English", bài `en` hiện link "Đọc bằng tiếng Việt". Bản dịch chưa lên thì link tự ẩn, không lỗi |
| `cap_nhat` | không | Ngày sửa gần nhất, `YYYY-MM-DD`, không trước `ngay`. Hiện "Cập nhật lần cuối" đầu bài; feed và sitemap dùng ngày này |

| `kiem_chung` | không | Một nhận định đo được để trang **tự chấm** khi tới hạn, dạng `"VNINDEX >= 1.750 den 2026-11-30"`: mã (VNINDEX hay mã cổ phiếu), dấu `>=`, `<=`, `>` hay `<`, mức (số kiểu Việt Nam), chữ `den`, ngày hạn. Tới hạn trang lấy giá đóng cửa của phiên cuối cùng tính tới ngày đó và ghi đúng hay sai ngay đầu bài, không sửa tay được. Chỉ khai khi bài thật sự có nhận định như vậy |

Mỗi bài tuần và cập nhật nhanh còn tự có ô "Từ lúc đăng tới nay" ở đầu bài: VN-Index ngày đăng, VN-Index phiên gần nhất và phần trăm thay đổi. Không cần khai gì.

### 6.1b. Bản tiếng Anh

- Bản tiếng Anh là **một bài riêng**, thư mục và slug riêng, viết bằng tiếng Anh (ví dụ `2026-11-06-sbv-swaps-short-money-for-long-money`), có `ngon_ngu: en`.
- Hai bản trỏ vào nhau: bài `vi` có `ban_dich: <slug bản en>`, bài `en` có `ban_dich: <slug bản vi>`. Hai bản có thể gửi cách nhau vài phút.
- Danh sách `/phan-tich` chỉ hiện bản tiếng Việt, kèm nhãn nhỏ "EN" dẫn sang bản tiếng Anh. Feed, sitemap và tìm kiếm có cả hai bản.
- Bản tiếng Anh viết số theo kiểu tiếng Anh (`1,740.73`, `4.50%`), giữ nguyên tên riêng tiếng Việt (Dân trí, Thời báo Ngân hàng).

### 6.2. Nội dung Markdown

Trang dựng bằng markdown-it-py (CommonMark, có bảng). Dùng được:

- Tiêu đề `##` (vào mục lục) và `###`. Không dùng `#` trong thân bài, vì tiêu đề bài lấy từ `tieu_de`.
- Đoạn văn, chữ đậm `**...**`, chữ nghiêng, danh sách gạch đầu dòng và đánh số, trích dẫn `>`, mã `` `i_VND` ``, đường kẻ `---`.
- Bảng. Trang canh lề theo cả cột: cột mà mọi ô chỉ có số (kèm dấu và đơn vị như `%`, `điểm`, `tỷ`, `đ`) thì canh phải cả cột, cột có ô nào mang chữ (như `25.615 đ/USD` hay `+5,09% so với cùng kỳ`) thì canh trái cả cột. Ô số bắt đầu bằng `+` tô xanh, bằng `-` tô đỏ. Muốn ép cách canh thì dùng `---:`, `:---:` hay `:---` ở dòng kẻ. Cột đầu đứng yên khi cuộn ngang trên điện thoại, nên đặt tên chỉ tiêu ở cột đầu.
- Link: chỉ `https://...`, `http://...` hay link trong trang (`/thi-truong`). Link kiểu khác bị bỏ, chỉ còn chữ.
- Hình: viết `![Chú thích, kèm nguồn](hinh-1.png)` **đứng riêng một đoạn** (dòng trống trước và sau). Trang tự đổi thành khung hình có số thứ tự ("Hình 1.") và chú thích bên dưới.
- Biểu đồ vẽ từ số liệu: khối ` ```bieu-do ` (mục 7.1), không cần file hình.
- Mã cổ phiếu tự thành link (mục 7.2) và thuật ngữ đã có trong trang Thuật ngữ tự gạch chân chấm (mục 7.3). Không cần viết link tay.

Giới hạn: `bai.md` tối đa 200 KB. Số phút đọc tính theo 200 chữ một phút. Đường dẫn hình tự có `?v=<giờ sửa hình>`, nên thay hình cùng tên thì người đọc thấy hình mới ngay.

## 7. Hình

- Tên file: `hinh-1.png`, `hinh-2.png`... theo đúng thứ tự xuất hiện trong bài. Chỉ chữ thường, số và dấu `-`, đuôi `.png`, `.jpg`, `.jpeg`, `.webp` hay `.gif`. Không dùng link ảnh ngoài.
- Mỗi hình tối đa 2 MB. PNG nền trắng là hợp nhất: ở giao diện tối, trang đặt hình trên tấm nền sáng bo góc.
- Chiều ngang khoảng 1.300 đến 2.700 điểm ảnh. Chữ trong hình đủ to để đọc trên điện thoại. Hình có tiêu đề ngắn ở trên cùng.
- Chú thích trong `![...]` ghi nguồn số liệu và ngày, ví dụ "Nguồn: Thời báo Ngân hàng (5/11), Vietnambiz (2/11)".
- Sau mỗi hình nên có một đoạn ngắn nói hình cho thấy điều gì.

### 7.1. Biểu đồ vẽ từ số liệu (khối `bieu-do`)

Biểu đồ đường hay biểu đồ cột đơn giản thì viết thẳng số liệu trong bài, trang tự vẽ (rõ ở cả giao diện sáng và tối, đọc được trên điện thoại, có bảng số liệu bấm ra xem). Không cần làm file PNG.

````markdown
```bieu-do
loai: duong
tieu_de: Lãi suất liên ngân hàng VND
don_vi: %
nguon: Thời báo Ngân hàng (5/11), Vietnambiz (6/11)
Ngày;Qua đêm;1 tuần
3/11;3,70;4,10
4/11;4,20;4,30
5/11;4,50;4,35
```
````

- Bốn dòng thông tin ở đầu khối: `loai` (`duong` là biểu đồ đường, `cot` là biểu đồ cột), `tieu_de`, `nguon` là bắt buộc; `don_vi` không bắt buộc (`%`, `tỷ đồng`, `đ/USD`...). Dòng lạ bị coi là lỗi.
- Sau đó là bảng số: dòng đầu là tên cột (cột đầu là nhãn như ngày hay kỳ, các cột sau là chuỗi số), mỗi dòng sau là một mốc.
- **Cách viết số do dấu ngăn cột quyết định.** Ngăn bằng dấu chấm phẩy `;` thì số viết kiểu Việt Nam: `3,70`, `1.740,73`, `-412,5`. Ngăn bằng dấu phẩy `,` thì số viết dấu chấm thập phân và không ngăn hàng nghìn: `3.70`, `1740.73`. Nên dùng `;` cho bài tiếng Việt. Ô chỉ ghi số, không kèm `%` hay chữ (đơn vị để ở `don_vi`). Ô để trống là thiếu số: đường bị ngắt, cột không vẽ.
- Giới hạn: tối đa 4 chuỗi số; biểu đồ đường 2 đến 80 dòng; biểu đồ cột tối đa 24 dòng và tối đa 48 cột (số dòng nhân số chuỗi); nhãn tối đa 24 ký tự, tên cột 32, `tieu_de` 140, `nguon` 200.
- Biểu đồ đánh số chung với hình ("Hình 2."), `tieu_de` và `nguon` hiện thành chú thích. Hai chuỗi có đơn vị khác nhau (lãi suất và tỷ giá) thì vẽ hai biểu đồ, không gộp một khung.
- Khối sai thì kiểm tra báo lỗi bằng tiếng Việt kèm số dòng, và hộp chờ từ chối bài. Sơ đồ cơ chế hay hình vẽ tay vẫn dùng file PNG như mục 7.

### 7.2. Mã cổ phiếu tự thành link

Viết mã in hoa đứng riêng (`VCB`, `HPG`, `FPT`): lần nhắc đầu tiên trong bài tự thành link tới trang mã đó (`/thi-truong/VCB`), rê chuột thấy tên công ty. Chỉ mã có trong danh sách niêm yết mới thành link. Không tự gắn trong tiêu đề, chú thích hình, ô tiêu đề bảng, mã `code` hay link có sẵn. Chữ viết tắt trùng mã nhưng thường mang nghĩa khác (VND, USD, CPI, CEO, SBV, VIX...) không bao giờ tự thành link; muốn dẫn tới mã đó thì viết link tay, ví dụ `[VND](/thi-truong/VND)`.

### 7.3. Thuật ngữ

Trang https://hoangphucle.com/thuat-ngu tự gom mọi dòng trong bảng "Ôn lại khái niệm" của các bài đã đăng (bản nháp không tính): bảng có ô tiêu đề đầu là `Khái niệm` (bài tiếng Anh: `Concept`), ba cột khái niệm, ý chính, ví dụ.

- Ô khái niệm viết tên tiếng Việt, tên khác trong ngoặc: `Hoán đổi ngoại tệ (FX swap)`, `Điểm kỳ hạn (forward points; swap points)`. Nhiều tên khác thì ngăn bằng dấu phẩy hay chấm phẩy.
- Ý chính viết một câu đủ nghĩa khi đứng một mình: câu này hiện trên trang Thuật ngữ và hiện khi rê chuột vào thuật ngữ ở bài khác.
- Cùng thuật ngữ ở nhiều bài thì gộp làm một, ý chính lấy từ bài mới nhất, ví dụ của từng bài đều được giữ. Dùng lại đúng tên đã có trên trang Thuật ngữ để khỏi thành hai mục.
- Ở bài khác, lần nhắc đầu tiên của thuật ngữ (hay tên khác của nó) trong đoạn văn và gạch đầu dòng tự gạch chân chấm, dẫn tới trang Thuật ngữ. Bài tự định nghĩa thuật ngữ trong bảng của chính nó thì không gạch. Tên viết hoa hết (OMO, CIP) chỉ khớp đúng chữ hoa; tên dưới 3 ký tự bị bỏ qua.

### 7.4. Bản nghe (podcast)

Bài đăng xong được Mac Mini tự đọc thành file nghe (giọng Linh có sẵn trong macOS, bài tiếng Anh dùng giọng Samantha), thường xong trong vòng một phút, hiện thành khung "Nghe bài này" ở đầu bài và vào podcast https://hoangphucle.com/phan-tich/podcast.xml. Sửa bài thì bản nghe tự làm lại. Để nghe dễ hiểu:

- Viết số, ngày, đơn vị đúng quy ước ở mục 5 (`1.740,73`, `4,50%`, `6/11/2026`, `25.615 đ/USD`, `Q3/2026`): máy đổi các dạng này sang lời đọc. Khoảng số viết "3,75% đến 4,00%".
- Chữ viết tắt thường gặp (NHNN, TPCP, KBNN, YoY, P/E, VN-Index...) đã có lời đọc; chữ in hoa khác đọc từng chữ cái (GDP thành "G D P"). Chữ viết tắt lạ thì viết đầy đủ ở lần đầu.
- Bảng tối đa 8 dòng và 4 cột được đọc từng dòng; bảng lớn hơn chỉ được báo "xem trên trang", nên ý chính của bảng lớn phải nằm trong câu văn ngay dưới bảng.
- Hình và biểu đồ chỉ được đọc tên (chú thích ảnh, `tieu_de` của khối `bieu-do`): câu văn quanh hình nói rõ hình cho thấy gì. Code, mục Nguồn và trích nguồn dạng `(Tên, 2026)` không được đọc.
- Xem trước chữ máy sẽ đọc: `.venv/bin/python am_thanh.py kich-ban <slug>` trên Mac Mini.

## 8. Lưu và đăng

### 8.1. Cách chính: hộp chờ trên Mac Mini

- Đường dẫn: `/Users/chumay/personal-site/content/phan-tich-cho/<slug>/` trên Mac Mini (địa chỉ Tailscale `100.64.0.10`, tài khoản `chumay`). Quy ước chi tiết có trong `README.md` của chính thư mục đó.
- Thứ tự bắt buộc: `bai.md` và các hình trước, file rỗng `XONG` sau cùng. Trang bỏ qua thư mục chưa có `XONG`, nên chép dở không sao.
- Agent ghi được thẳng vào ổ đĩa Mac Mini thì cứ lưu vào đường dẫn trên. Agent ở MacBook thì chép qua SSH, như sau:

```bash
rsync -az --exclude XONG -e "ssh -i ~/.ssh/khoa_may_chu -o IdentitiesOnly=yes" \
  <thư mục bài>/ chumay@may-chu:personal-site/content/phan-tich-cho/<slug>/
```

```bash
ssh -i ~/.ssh/khoa_may_chu -o IdentitiesOnly=yes chumay@may-chu "touch personal-site/content/phan-tich-cho/<slug>/XONG"
```

Trang trên Mac Mini xem hộp chờ khoảng 10 giây một lần (`analysis_loop` trong `app.py`, gọi `phan_tich.xu_ly_hop_cho()`):

- **Đạt:** hình chép vào `static/phan-tich/<slug>/`, bài chép thành `content/phan-tich/<slug>.md`, lên web ngay, không cần khởi động lại. Thư mục trong hộp chờ chuyển sang `content/phan-tich-da-dang/`.
- **Lỗi:** thư mục chuyển sang `content/phan-tich-loi/<slug>/` kèm `loi.txt` ghi lý do. Telegram báo lý do. Sửa xong thì chép lại cả thư mục vào hộp chờ, tạo `XONG` sau cùng.
- **Sửa bài đã đăng:** gửi lại thư mục cùng `slug`, đủ `bai.md`, hình và `XONG`. Giữ nguyên `ngay`, đặt `cap_nhat` là ngày sửa (thiếu thì trang tự điền ngày hôm nay). Trang cất bản đang chạy (file `.md` và hình) vào `content/phan-tich-cu/<slug>/<YYYYMMDD-HHMMSS>/` (giữ 10 bản mới nhất), chép hình mới trước, bỏ hình không còn được nhắc tới, rồi mới thay bài. Đường dẫn bài không đổi, ngày đăng gốc được giữ, và Telegram báo "Đã cập nhật". Bản sửa bị lỗi thì bản đang chạy giữ nguyên. Không đổi slug khi sửa bài (sẽ thành bài mới và link cũ vẫn trỏ bài cũ).
- **Telegram:** mỗi bài công khai mới được báo đúng một lần. Lệnh `/phantich` trong Telegram xem 5 bài mới nhất, thư mục còn kẹt trong hộp chờ và bài bị lỗi.

### 8.2. Cách phụ: đăng tay từ MacBook

Trong Claude Code ở `~/personal-site` trên MacBook: thả bài vào `content/phan-tich-cho/<slug>/` của MacBook rồi gõ `/dang-phan-tich`. Lệnh nhận cả bản tải từ Claude Docs chưa có khối thông tin (mục "Bài xuất từ Claude Docs" trong `KE-HOACH-PHAN-TICH.md`).

### 8.3. Không được làm

- Không ghi thẳng vào `content/phan-tich/` hay `static/phan-tich/` trên Mac Mini, vì như vậy bỏ qua bước kiểm tra. Luôn đi qua hộp chờ.
- Không khởi động lại trang, không dùng `sudo`, không xoá file. Không đụng `.env`, `data/`, `tunnel/`, `logs/`, `launchd/`, và không in nội dung các file bí mật ra màn hình.
- Không dùng `rsync --delete` lên Mac Mini: bài đăng thẳng trên Mac Mini không có trong git, xoá là mất.
- Không bịa số liệu, không bịa nguồn. Không đưa dữ liệu cá nhân của chủ trang vào bài.

### 8.4. Gửi kèm số vĩ mô cho trang Bảng vĩ mô

Trang https://hoangphucle.com/vi-mo tự lấy tỷ giá trung tâm, lãi suất Mỹ, dầu và vàng. Các số của Việt Nam chưa có nguồn tự động thì agent gửi kèm khi viết bài, bằng file `vi-mo.json` đặt thẳng trong hộp chờ (`content/phan-tich-cho/vi-mo.json`, không nằm trong thư mục bài nào). Khoảng 10 giây sau trang đọc file, ghi các dòng đúng, và chuyển file sang `content/phan-tich-da-dang/` (có dòng sai thì sang `content/phan-tich-loi/` và Telegram báo lý do).

```json
{
  "lnh_on": {"value": "4,50%", "as_of": "2026-11-10", "source": "Thời báo Ngân hàng", "link": "https://..."},
  "omo_rong": {"value": "+12.000 tỷ đồng", "as_of": "2026-11-10", "source": "Vietnambiz", "link": "https://..."}
}
```

- Chỉ nhận các khoá: `lnh_on`, `lnh_1w`, `lnh_1m` (lãi suất liên ngân hàng qua đêm, 1 tuần, 1 tháng), `omo_ls` (lãi suất OMO), `omo_rong` (bơm hay hút ròng trong tuần, có dấu + hay −), `tin_phieu` (tín phiếu NHNN đang lưu hành), `usd_tu_do` (USD tự do bán ra), `huy_dong_12t` (lãi suất huy động 12 tháng nhóm ngân hàng lớn), `tin_dung` (tăng trưởng tín dụng từ đầu năm), `cpi` (CPI so với cùng kỳ).
- `value` tối đa 40 ký tự, viết số kiểu Việt Nam kèm đơn vị. `as_of` là ngày của số liệu (`YYYY-MM-DD`, không ở tương lai). `source` bắt buộc, tối đa 120 ký tự. `link` không bắt buộc, phải bắt đầu bằng `https://`.
- Chỉ gửi số đã có trong bài và có nguồn. Không có số mới thì không gửi khoá đó, trang giữ số cũ và tự ghi "số cũ" khi quá 7 ngày.

## 9. Lỗi thường gặp

| Lỗi trong `loi.txt` | Cách sửa |
| --- | --- |
| Thiếu trường bắt buộc: ... | Thêm trường đó vào khối thông tin (mục 6.1) |
| slug (...) phải trùng tên file hay tên thư mục | Đổi tên thư mục cho trùng `slug`, hay sửa `slug` |
| slug chỉ được có a-z, 0-9 và dấu - ... | Bỏ dấu tiếng Việt, chữ hoa, dấu cách; bắt đầu bằng ngày |
| Có dấu gạch dài (ký tự U+2014) ở dòng ... | Thay bằng dấu phẩy, dấu hai chấm hay chữ "đến" |
| Thiếu ảnh hinh-N.png | Chép hình đó vào cùng thư mục với `bai.md` |
| Ảnh "..." phải là tên file ... | Dùng tên `hinh-N.png`, không dùng link ảnh ngoài hay đường dẫn |
| Ảnh ... lớn hơn 2 MB / File lớn hơn 200 KB | Nén hình, hay rút gọn bài |
| Trường lạ ở dòng ... / loai chỉ nhận ... | Chỉ dùng các trường và giá trị ở mục 6.1 |
| kiem_chung phải có dạng ... | Viết đúng dạng `"VNINDEX >= 1.750 den 2026-11-30"` |
| ngon_ngu chỉ nhận vi hoặc en / ban_dich phải là slug ... | Sửa đúng dạng ở mục 6.1 và 6.1b |
| cap_nhat không được trước ngay đăng | Đặt `cap_nhat` bằng hay sau `ngay` |
| Biểu đồ thứ N (khối bieu-do ở dòng ...): ... | Sửa khối theo mục 7.1. Hay gặp nhất: thiếu `nguon`, số có `%`, hay ngăn cột bằng dấu phẩy mà số viết `3,70` (đổi sang `;`) |

## 10. Kiểm tra sau khi đăng

```bash
curl -s -o /dev/null -w '%{http_code}\n' -A "Mozilla/5.0 (kiem tra monitor)" https://hoangphucle.com/phan-tich/<slug>
```

Phải ra `200`. Tiêu đề bài phải có trong https://hoangphucle.com/phan-tich. Chữ "monitor" trong User-Agent giúp lượt kiểm tra không bị tính vào thống kê lượt xem.

## 11. Tham khảo

- `KE-HOACH-PHAN-TICH.md`: kế hoạch gốc của mục Phân tích.
- `phan_tich.py`: đọc, kiểm tra và dựng bài; `xu_ly_hop_cho()` là phần tự đăng.
- `bieu_do.py`: khối `bieu-do` thành SVG. `phan_tich_them.py`: link mã cổ phiếu, bảng khái niệm và trang `/thuat-ngu`.
- `am_thanh.py`: bản nghe của bài (lệnh `say` của macOS) và podcast `/phan-tich/podcast.xml`.
- `app.py`: các trang `/phan-tich`, `analysis_loop`, tin báo Telegram và lệnh `/phantich`.
- `templates/phan_tich.html`, `templates/phan_tich_bai.html`, `templates/thuat_ngu.html`, phần "Mục Phân tích" trong `frontend/styles/pages.css` và `frontend/styles/pages/phan-tich-them.css`: giao diện.
- `tests/test_phan_tich.py`, `tests/test_phan_tich_them.py`: kiểm thử, chạy bằng `.venv/bin/python -m unittest discover -s tests`.
