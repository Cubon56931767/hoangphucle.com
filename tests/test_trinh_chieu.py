"""Trình chiếu bài phân tích (trinh_chieu.py, ma_qr.py, /phan-tich/<slug>/trinh-chieu).
Bài và ảnh nằm trong thư mục tạm, không đụng tới content/ thật."""
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ma_qr
import phan_tich
import trinh_chieu
from test_app import SiteTestCase, site

ROOT = Path(site.__file__).parent
SLUG = "2026-11-14-nhnn-hut-tien-ngan"
EN = "2026-11-14-sbv-drains-short-money"
DRAFT = "2026-11-15-ban-nhap"
URL = f"https://hoangphucle.com/phan-tich/{SLUG}"
LONG_DASH = chr(0x2014)  # Dấu gạch dài, viết bằng mã để chính file này không chứa nó.


def front(slug=SLUG, title="Phân tích tuần: NHNN hút tiền ngắn", summary="NHNN hút ròng qua OMO, tỷ giá hạ nhiệt.",
          extra=""):
    return (f'---\ntieu_de: "{title}"\nslug: {slug}\nloai: tuan\nngay: 2026-11-14\n'
            f'so_lieu_den: "hết phiên 13/11/2026"\ntom_tat: "{summary}"\nthe: [lãi suất]\n{extra}---\n\n')


LONG = ("Ngân hàng Nhà nước vừa hút tiền ngắn hạn qua thị trường mở, vừa mở kênh hoán đổi kỳ hạn sáu tháng. "
        "Lãi suất qua đêm vì thế giảm mạnh trong khi lãi suất một tháng gần như đứng yên. ") * 6
ROWS = "\n".join(f"| MA{number:02d} | {number}.000 | +{number},0% |" for number in range(1, 19))
CHART = """```bieu-do
loai: duong
tieu_de: Lãi suất liên ngân hàng
don_vi: %
nguon: NHNN
Ngày;Qua đêm;1 tuần
7/11;4,85;4,95
8/11;4,70;4,90
11/11;4,60;4,85
```"""

BODY = f"""Mở đầu ngắn của bài.

## Số liệu chính

Bảng dưới đây tóm tắt các chỉ tiêu:

| Chỉ tiêu | Tuần trước | Tuần này |
| --- | ---: | ---: |
| VN-Index | 1.640,5 | 1.652,8 |
| Qua đêm | 4,85% | 4,45% |

Nhìn chung, tiền ngắn rẻ đi.

## Thanh khoản

{LONG}

{CHART}

### Kênh hoán đổi

Đoạn một về kênh hoán đổi.

- Ý thứ nhất.
- Ý thứ hai.

![Khối lượng hoán đổi](hinh-1.png)

## Cổ phiếu ngân hàng

Giá đóng cửa của 18 ngân hàng:

| Mã | Giá | Thay đổi |
| --- | ---: | ---: |
{ROWS}

Đoạn sau bảng thứ nhất.

Đoạn sau bảng thứ hai.

---

Đoạn sau dòng ngắt trang.

## Kết luận

- Tiền ngắn rẻ đi.
- Tỷ giá hạ nhiệt.
"""


def html_of(body, slug=SLUG):
    return phan_tich.render_post(slug, body)["html"]


def deck_of(body, summary="Tóm tắt của bài.", lang="vi", title="Tiêu đề"):
    post = {"title": title, "summary": summary, "lang": lang, "html": html_of(body)}
    return trinh_chieu.build(post, URL)


class QrTests(unittest.TestCase):
    def test_reference_values(self):
        # Ví dụ "HELLO WORLD" phiên bản 1-M quen thuộc: 16 mã dữ liệu ra đúng 10 mã sửa lỗi.
        data = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
        self.assertEqual(ma_qr.reed_solomon(data, 10), [196, 35, 39, 119, 235, 215, 231, 226, 93, 23])
        self.assertEqual(ma_qr.format_bits("M", 0), 0b101010000010010)
        self.assertEqual(ma_qr.format_bits("L", 0), 0b111011111000100)
        self.assertEqual(ma_qr.version_bits(7), 0b000111110010010100)
        self.assertEqual([ma_qr.capacity(version, "M") for version in (1, 5, 7, 10)], [14, 84, 122, 213])
        self.assertEqual(ma_qr.capacity(10, "L"), 271)

    def test_every_version_has_consistent_block_table(self):
        for version in range(1, ma_qr.VERSION_MAX + 1):
            grid = ma_qr._Grid(version)
            grid.patterns()
            free = sum(not cell for row in grid.fixed for cell in row)
            for level in ("L", "M"):
                ec, groups = ma_qr.BLOCKS[version][level]
                total = sum(count * (words + ec) for count, words in groups)
                with self.subTest(version=version, level=level):
                    # Số ô trống cho dữ liệu đủ chứa mọi mã, phần dư chỉ là vài bit thừa (0, 3, 4 hay 7 bit).
                    self.assertIn(free - total * 8, (0, 3, 4, 7))

    def test_matrix_shape_and_finder_patterns(self):
        matrix = ma_qr.encode(URL)
        size = len(matrix)
        self.assertEqual((size - 17) % 4, 0)
        finder = [[True] * 7, [True, False, False, False, False, False, True]] + \
                 [[True, False, True, True, True, False, True]] * 3 + \
                 [[True, False, False, False, False, False, True], [True] * 7]
        for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
            self.assertEqual([row[left:left + 7] for row in matrix[top:top + 7]], finder)
        self.assertTrue(matrix[size - 8][8])  # Ô tối cố định cạnh ô định vị dưới trái.

    def test_svg_is_safe_and_too_long_text_gives_none(self):
        drawing = str(ma_qr.svg(URL, label='Đọc "bài" <ngay>'))
        self.assertTrue(drawing.startswith('<svg class="ma-qr"'))
        self.assertIn('fill="#ffffff"', drawing)
        self.assertIn("&lt;ngay&gt;", drawing)
        self.assertNotIn("style=", drawing)
        self.assertNotIn("<script", drawing)
        self.assertIsNone(ma_qr.encode("x" * 300))
        self.assertIsNone(ma_qr.svg("x" * 300))


class SplitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"PHAN_TICH_ANH_DIR": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.deck = deck_of(BODY)
        self.slides = self.deck["slides"]

    def kinds(self, slides=None):
        return [slide["kind"] for slide in slides or self.slides]

    def find(self, kind, title=None):
        return [slide for slide in self.slides if slide["kind"] == kind and (title is None or slide["title"] == title)]

    def test_order_cover_first_takeaways_last(self):
        self.assertEqual(self.kinds(), ["bia", "chu", "bang", "chu", "bieu-do", "chu", "hinh", "bang", "bang", "chu",
                                        "chu", "ket"])
        self.assertEqual([slide["number"] for slide in self.slides], list(range(1, 13)))
        self.assertEqual(self.deck["total"], 12)
        self.assertEqual(self.slides[1]["title"], "Mở đầu")
        final = self.slides[-1]
        self.assertEqual(final["title"], "Kết luận")
        self.assertIn("<li>Tiền ngắn rẻ đi.</li>", str(final["body"]))
        self.assertEqual(final["anchors"], ["ket-luan"])
        # Mục kết luận đã lên trang cuối thì không lặp lại ở giữa.
        self.assertEqual([slide for slide in self.slides[:-1] if slide["title"] == "Kết luận"], [])
        self.assertEqual(self.deck["short_url"], f"hoangphucle.com/phan-tich/{SLUG}")
        self.assertIn("<svg", str(self.deck["qr"]))

    def test_table_gets_its_own_slide_with_lead_and_tail(self):
        table = self.find("bang", "Số liệu chính")[0]
        self.assertIn("<table>", str(table["body"]))
        self.assertIn("Bảng dưới đây tóm tắt các chỉ tiêu:", str(table["lead"]))
        self.assertIn("Nhìn chung, tiền ngắn rẻ đi.", str(table["tail"]))
        self.assertEqual(table["anchors"], ["so-lieu-chinh"])
        self.assertEqual((table["rows"], table["columns"]), (2, 3))

    def test_long_table_is_split_and_keeps_its_header(self):
        parts = self.find("bang", "Cổ phiếu ngân hàng")
        self.assertEqual([part["part"] for part in parts], ["1/2", "2/2"])
        self.assertEqual([part["rows"] for part in parts], [9, 9])
        for part in parts:
            self.assertIn("<thead>", str(part["body"]))
            self.assertIn("<th>Mã</th>", str(part["body"]))
        self.assertIn("MA01", str(parts[0]["body"]))
        self.assertNotIn("MA10", str(parts[0]["body"]))
        self.assertIn("MA18", str(parts[1]["body"]))
        self.assertIn("Giá đóng cửa của 18 ngân hàng:", str(parts[0]["lead"]))
        self.assertEqual(str(parts[1]["lead"]), "")

    def test_text_after_table_and_page_break(self):
        after = [slide for slide in self.slides if slide["title"] == "Cổ phiếu ngân hàng" and slide["kind"] == "chu"]
        self.assertEqual(len(after), 2)
        self.assertIn("Đoạn sau bảng thứ nhất.", str(after[0]["body"]))
        self.assertIn("Đoạn sau bảng thứ hai.", str(after[0]["body"]))
        # Dòng --- là chỗ ngắt trang.
        self.assertIn("Đoạn sau dòng ngắt trang.", str(after[1]["body"]))
        self.assertNotIn("Đoạn sau bảng", str(after[1]["body"]))
        self.assertEqual([slide["cont"] for slide in after], ["tiếp", "tiếp"])

    def test_chart_slide_moves_data_table_and_description_to_notes(self):
        chart = self.find("bieu-do")[0]
        self.assertEqual(chart["title"], "Lãi suất liên ngân hàng")
        self.assertEqual(chart["kicker"], "Thanh khoản")
        body = str(chart["body"])
        self.assertIn('class="pt-bd-svg pt-bd-rong"', body)
        self.assertIn('<figcaption data-hinh="1">', body)
        self.assertNotIn("pt-bd-so-lieu", body)
        notes = "".join(str(note) for note in chart["notes"])
        self.assertIn("Biểu đồ đường, 3 mốc", notes)
        self.assertIn('<details class="pt-bd-so-lieu">', notes)

    def test_image_slide_is_full_size_without_link_or_lazy_loading(self):
        image = self.find("hinh")[0]
        body = str(image["body"])
        self.assertIn('<figure class="pt-hinh">', body)
        self.assertIn("<img ", body)
        self.assertNotIn("pt-hinh-mo", body)
        self.assertNotIn('loading="lazy"', body)
        self.assertIn('<figcaption data-hinh="2">Khối lượng hoán đổi</figcaption>', body)
        self.assertEqual(image["kicker"], "Thanh khoản · Kênh hoán đổi")

    def test_long_paragraph_is_shortened_and_kept_whole_in_notes(self):
        slide = [slide for slide in self.slides if slide["title"] == "Thanh khoản" and slide["kind"] == "chu"][0]
        body = str(slide["body"])
        self.assertIn('<p class="tc-rut-gon">', body)
        self.assertLess(len(body), len(LONG))
        self.assertTrue(body.count("Ngân hàng Nhà nước") >= 1)
        notes = "".join(str(note) for note in slide["notes"])
        self.assertIn(LONG.strip(), notes)
        self.assertEqual(slide["anchors"], ["thanh-khoan"])

    def test_subsection_starts_a_new_slide_with_section_as_kicker(self):
        sub = [slide for slide in self.slides if slide["title"] == "Kênh hoán đổi"][0]
        self.assertEqual(sub["kicker"], "Thanh khoản")
        self.assertEqual(sub["anchors"], ["kenh-hoan-doi"])
        self.assertIn("<li>Ý thứ nhất.</li>", str(sub["body"]))

    def test_text_never_exceeds_the_budget(self):
        paragraphs = "\n\n".join(f"Đoạn số {number}: " + "chữ " * 60 for number in range(1, 15))
        deck = deck_of(f"## Một mục dài\n\n{paragraphs}\n")
        text = [slide for slide in deck["slides"] if slide["kind"] == "chu"]
        self.assertGreater(len(text), 3)
        for slide in text:
            blocks = str(slide["body"]).count("<p>")
            self.assertLessEqual(blocks, trinh_chieu.MAX_BLOCKS)
            self.assertLessEqual(slide["load"], trinh_chieu.BUDGET)
        # Mọi đoạn đều có mặt đúng một lần, theo thứ tự.
        joined = "".join(str(slide["body"]) for slide in text)
        self.assertEqual(re.findall(r"Đoạn số (\d+)", joined), [str(number) for number in range(1, 15)])

    def test_partition_is_minimal_and_balanced(self):
        self.assertEqual(trinh_chieu.partition([3, 3, 3, 3], budget=10, most=4), [(0, 2), (2, 4)])
        self.assertEqual(trinh_chieu.partition([1] * 9, budget=100, most=4), [(0, 3), (3, 6), (6, 9)])
        self.assertEqual(trinh_chieu.partition([20, 1], budget=10, most=4), [(0, 1), (1, 2)])
        self.assertEqual(trinh_chieu.partition([], budget=10), [])

    def test_long_numbered_list_is_split_and_keeps_numbering(self):
        items = "\n".join(f"{number}. Mục số {number} " + "chữ " * 30 for number in range(1, 13))
        deck = deck_of(f"## Danh sách\n\n{items}\n")
        lists = [str(slide["body"]) for slide in deck["slides"] if slide["kind"] == "chu"]
        self.assertGreater(len(lists), 1)
        self.assertTrue(lists[0].startswith("<ol>"))
        self.assertRegex(lists[1], r'^<ol start="\d+">')
        joined = "".join(lists)
        self.assertEqual(re.findall(r"Mục số (\d+)", joined), [str(number) for number in range(1, 13)])

    def test_takeaways_too_long_stay_as_slides_and_final_uses_summary(self):
        body = "## Mở bài\n\nChữ.\n\n## Kết luận\n\n" + ("Một câu rất dài về kết luận của bài. " * 30) + "\n"
        deck = deck_of(body, summary="Tóm tắt riêng.")
        self.assertIn("Kết luận", [slide["title"] for slide in deck["slides"][:-1]])
        final = deck["slides"][-1]
        self.assertEqual(final["title"], "Ý chính")
        self.assertIn("Tóm tắt riêng.", str(final["body"]))

    def test_no_takeaway_section_and_english_strings(self):
        deck = deck_of("## What happened\n\nRates fell.\n", summary="Short summary.", lang="en")
        self.assertEqual(deck["slides"][-1]["title"], "Key takeaways")
        self.assertIn("Short summary.", str(deck["slides"][-1]["body"]))
        self.assertEqual(deck["ui"]["read_full"], "Read the full article")
        # "Tóm tắt" ở đầu bài không bị coi là ý chính, ở cuối bài thì có.
        early = deck_of("## Tóm tắt\n\nĐầu bài.\n\n## Phần chính\n\nThân bài.\n")
        self.assertEqual(early["slides"][1]["title"], "Tóm tắt")
        late = deck_of("## Phần chính\n\nThân bài.\n\n## Tóm tắt\n\nCuối bài.\n")
        self.assertEqual(late["slides"][-1]["title"], "Tóm tắt")

    def test_empty_section_becomes_divider_and_anchors_are_kept(self):
        deck = deck_of("## Phần trống\n\n## Phần có chữ\n\n### Mục con\n\nChữ.\n")
        kinds = [(slide["kind"], slide["title"], slide["anchors"]) for slide in deck["slides"][1:-1]]
        self.assertEqual(kinds, [("muc", "Phần trống", ["phan-trong"]),
                                 ("chu", "Mục con", ["phan-co-chu", "muc-con"])])

    def test_split_blocks_finds_top_level_elements_only(self):
        blocks = trinh_chieu.split_blocks(html_of(BODY))
        kinds = [block["kind"] for block in blocks]
        self.assertEqual(kinds.count("bang"), 2)
        self.assertEqual(kinds.count("bieu-do"), 1)
        self.assertEqual(kinds.count("hinh"), 1)
        self.assertEqual(kinds.count("ngat"), 1)
        heading = [block for block in blocks if block["kind"] == "h2"][0]
        self.assertEqual(trinh_chieu._heading(heading), "Số liệu chính")
        listing = [block for block in blocks if block["tag"] == "ul"][0]
        self.assertEqual(listing["items"], ["Ý thứ nhất.", "Ý thứ hai."])
        # Hai bảng của bài, cộng bảng số liệu gập lại của biểu đồ.
        self.assertEqual("".join(block["html"] for block in blocks).count("<table>"), 3)


class RouteTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.posts, self.images = root / "phan-tich", root / "anh"
        self.posts.mkdir()
        patcher = mock.patch.dict(os.environ, {"PHAN_TICH_DIR": str(self.posts), "PHAN_TICH_ANH_DIR": str(self.images)})
        patcher.start()
        self.addCleanup(patcher.stop)
        from PIL import Image

        (self.images / SLUG).mkdir(parents=True)
        Image.new("RGB", (640, 320), "white").save(self.images / SLUG / "hinh-1.png")
        (self.posts / f"{SLUG}.md").write_text(front() + BODY, encoding="utf-8")
        (self.posts / f"{EN}.md").write_text(
            front(slug=EN, title="Weekly: the SBV drains short money", summary="Rates fell.", extra="ngon_ngu: en\n")
            + "## What happened\n\nRates fell.\n\n## Key takeaways\n\n- Cheaper short money.\n", encoding="utf-8")
        (self.posts / f"{DRAFT}.md").write_text(
            front(slug=DRAFT, title="Bản nháp", extra="nhap: true\n") + "## Một mục\n\nNháp.\n", encoding="utf-8")

    def get(self, slug):
        return self.client.get(f"/phan-tich/{slug}/trinh-chieu")

    def test_deck_renders_every_slide_without_inline_style_or_script(self):
        response = self.get(SLUG)
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertEqual(len(re.findall(r'<section class="tc-trang', html)), 12)
        for number in range(1, 13):
            self.assertIn(f'id="{number}" data-tc-trang="{number}"', html)
        self.assertNotIn("style=", html)
        self.assertNotRegex(html, r"<script(?![^>]*\ssrc=)")
        self.assertRegex(html, r'<script src="/static/trinh-chieu\.js(\?v=\d+)?" data-ma="[A-Za-z0-9_-]{12}"></script>')
        self.assertEqual(len(re.findall(r"<script", html)), 1)
        self.assertNotRegex(html, r"\son[a-z]+=")
        self.assertNotIn(LONG_DASH, html)
        self.assertNotIn('class="site-header', html)
        self.assertNotIn('class="site-footer', html)
        self.assertIn("Content-Security-Policy", response.headers)
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertRegex(html, r'<link rel="stylesheet" href="/static/style\.css(\?v=\d+)?">')
        self.assertIn(f'<link rel="canonical" href="https://hoangphucle.com/phan-tich/{SLUG}">', html)

    def test_cover_takeaways_qr_and_notes(self):
        html = self.get(SLUG).get_data(as_text=True)
        self.assertIn('<h1 class="tc-bia-tieu-de">Phân tích tuần: NHNN hút tiền ngắn</h1>', html)
        self.assertIn("Số liệu tính đến</span> hết phiên 13/11/2026", html)
        self.assertIn("Thứ Bảy, 14/11/2026", html)
        self.assertIn('<svg class="ma-qr"', html)
        self.assertIn(f">hoangphucle.com/phan-tich/{SLUG}</a>", html)
        self.assertIn("Bài viết để tự học, không phải khuyến nghị đầu tư.", html)
        self.assertIn('<details class="tc-ghi-chu-trang" data-tc-ghi-chu-trang>', html)
        self.assertIn('<span class="tc-neo" id="kenh-hoan-doi"></span>', html)
        self.assertIn('<kbd>F</kbd>', html)
        self.assertIn("Ghi chú cho người trình bày", html)

    def test_english_post_gets_english_strings(self):
        html = self.get(EN).get_data(as_text=True)
        self.assertIn('<html lang="en" class="tc-html">', html)
        self.assertIn("← Back to the article", html)
        self.assertIn("Read the full article", html)
        self.assertIn("Data as of", html)
        self.assertIn("Written for self-study, not investment advice.", html)
        self.assertIn('title="Next slide"', html)
        self.assertNotIn("Trang sau", html)
        page = self.client.get(f"/phan-tich/{EN}").get_data(as_text=True)
        self.assertIn(f'href="/phan-tich/{EN}/trinh-chieu">Present as slides</a>', page)

    def test_unknown_or_bad_slug_is_404(self):
        self.assertEqual(self.get("2026-11-14-khong-co").status_code, 404)
        self.assertEqual(self.get("khong-dung-dang").status_code, 404)
        self.assertEqual(self.client.get(f"/phan-tich/{SLUG}/trinh-chieu/them").status_code, 404)

    def test_draft_only_for_logged_in_owner(self):
        self.assertEqual(self.get(DRAFT).status_code, 404)
        self.login()
        response = self.get(DRAFT)
        self.assertEqual(response.status_code, 200)
        self.assertIn("noindex", response.headers.get("X-Robots-Tag", ""))
        self.assertIn('<span class="tc-nhap">Bản nháp.</span>', response.get_data(as_text=True))

    def test_post_page_has_slides_button(self):
        html = self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True)
        self.assertIn(f'<a class="btn btn-quiet pt-nut-trinh-chieu" href="/phan-tich/{SLUG}/trinh-chieu">Trình chiếu</a>',
                      html)
        self.assertNotIn("style=", html)


class FileTests(unittest.TestCase):
    def test_css_is_imported_once_and_scoped(self):
        index = (ROOT / "frontend" / "styles" / "index.css").read_text(encoding="utf-8")
        self.assertEqual(index.count('@import "./pages/trinh-chieu.css";'), 1)
        css = (ROOT / "frontend" / "styles" / "pages" / "trinh-chieu.css").read_text(encoding="utf-8")
        # Khổ giấy 16:9 chỉ áp cho trang chiếu (trang có tên), không đổi khổ khi in các trang khác.
        self.assertIn("@page trinh-chieu", css)
        self.assertNotRegex(css, r"@page\s*\{")
        self.assertIn("page: trinh-chieu;", css)

    def test_no_long_dash_in_new_files(self):
        for path in ("trinh_chieu.py", "ma_qr.py", "templates/trinh_chieu.html", "static/trinh-chieu.js",
                     "frontend/styles/pages/trinh-chieu.css", "tests/test_trinh_chieu.py"):
            with self.subTest(path=path):
                self.assertNotIn(LONG_DASH, (ROOT / path).read_text(encoding="utf-8"))

    def test_script_has_the_promised_shortcuts(self):
        code = (ROOT / "static" / "trinh-chieu.js").read_text(encoding="utf-8")
        for key in ('"ArrowRight"', '"PageDown"', '"PageUp"', '"Home"', '"End"', '"f"', '"o"', '"n"', '"t"', '"?"',
                    '"Escape"', "requestFullscreen", "touchstart", "hashchange", "replaceState", "BroadcastChannel"):
            with self.subTest(key=key):
                self.assertIn(key, code)
        self.assertNotIn("innerHTML", code)
        self.assertNotIn("eval(", code)


if __name__ == "__main__":
    unittest.main()
