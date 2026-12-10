"""Ảnh số liệu của bài phân tích (the_so_lieu.py), trang /phan-tich/<slug>/the.png và ảnh đăng kênh Telegram (kenh.py).
Bài, ảnh và thư mục nhớ ảnh nằm trong thư mục tạm. Không gọi Telegram thật."""
import io
import json
import os
import struct
import tempfile
import time
import unicodedata
import urllib.error
from datetime import date
from pathlib import Path
from unittest import mock

import kenh
import phan_tich
import the_so_lieu
from test_app import SiteTestCase, site
from test_kenh import KenhCase
import dich_vu
import viec_nen

ROOT = Path(__file__).resolve().parent.parent
SLUG = "2026-11-08-nhnn-doi-tien-ngan-lay-tien-dai"
EN = "2026-11-08-sbv-swaps-short-money-for-long"
DRAFT = "2026-11-09-ban-nhap"
PNG = b"\x89PNG\r\n\x1a\n"
LONG_DASH = chr(0x2014)  # Dấu gạch dài: viết bằng mã để chính file này không chứa nó.
VIETNAMESE = "Ngân hàng Nhà nước đổi tiền ngắn lấy tiền dài"

TABLE = """| Chỉ tiêu | Mức | Ghi chú |
| --- | --- | --- |
| Tỷ giá trung tâm (6/11) | 25.615 đ/USD | Giảm 8 đồng, phiên giảm thứ 6 liên tiếp |
| Lãi suất liên ngân hàng qua đêm (5/11) | **4,50%** | Ngày 3/11 là 3,70% |
| CPI tháng 10 | +5,09% so với cùng kỳ | Cao nhất từ đầu năm |
| [VN-Index](https://vndirect.com.vn) (6/11) | 1.740,73 điểm | +1,2% trong tuần |
| Khối ngoại bán ròng (tuần) | -2.150 tỷ đồng | Tuần bán ròng thứ 3 |
| Bơm ròng qua OMO (tuần) | +48.800 tỷ đồng | Kỳ hạn 7 đến 14 ngày |
| Giá vàng SJC (6/11) | 152,5 triệu đồng/lượng | Đi ngang |
"""

BODY = f"""Mở bài.

| Khái niệm | Ý chính | Ví dụ trong bài |
| --- | --- | --- |
| Hoán đổi ngoại tệ (FX swap) | Đổi tiền hôm nay, đổi lại sau một kỳ hạn đã hẹn | NHNN mua USD kỳ hạn 6 tháng |

## Số liệu tuần

{TABLE}
## Kịch bản

| Kịch bản | Giả định | Lãi suất và tỷ giá | Chứng khoán |
| --- | --- | --- | --- |
| Cơ sở | Fed giữ lãi suất 3,75% | Ổn định | Đi ngang |
"""

EN_BODY = """## Data

| Indicator | Level | Change |
| --- | --- | --- |
| Central rate (6 Nov) | 25,615 VND/USD | -8 dong |
| Overnight interbank rate | 4.50% | +0.80 pp |
| October CPI | +5.09% y/y | Highest this year |
| VN-Index | 1,740.73 pts | +1.2% |
"""


def front(slug=SLUG, title=f"Phân tích tuần 2 đến 6/11/2026: {VIETNAMESE}", kind="tuan", extra="",
          summary="NHNN hút tiền ngắn qua OMO nhưng mở kênh VND 6 tháng qua hoán đổi. Chứng khoán hưởng lợi."):
    return (f'---\ntieu_de: "{title}"\nslug: {slug}\nloai: {kind}\nngay: 2026-11-08\n'
            f'so_lieu_den: "hết phiên 6/11/2026"\ntom_tat: "{summary}"\n{extra}---\n\n')


def post_of(body, **info):
    """Bài giả cho các hàm vẽ, không cần file."""
    post = {"slug": SLUG, "title": f"Phân tích tuần: {VIETNAMESE}", "kind": "tuan", "kind_name": "Bài tuần",
            "lang": "vi", "date": date(2026, 11, 8), "data_until": "hết phiên 6/11/2026",
            "summary": "NHNN hút tiền ngắn qua OMO. Chứng khoán hưởng lợi.", "source": "---\n---\n\n" + body}
    post.update(info)
    return post


def size_of(data):
    return struct.unpack(">II", data[16:24])


class TempFolders:
    """Bài, ảnh của bài và thư mục nhớ ảnh số liệu trong thư mục tạm."""

    def use_temp_folders(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.posts, self.cards = root / "phan-tich", root / "the"
        self.posts.mkdir()
        patcher = mock.patch.dict(os.environ, {"PHAN_TICH_DIR": str(self.posts), "PHAN_TICH_ANH_DIR": str(root / "anh"),
                                               "PHAN_TICH_THE_DIR": str(self.cards)})
        patcher.start()
        self.addCleanup(patcher.stop)
        the_so_lieu._memory.clear()
        self.addCleanup(the_so_lieu._memory.clear)

    def write(self, text, slug=SLUG):
        path = self.posts / f"{slug}.md"
        path.write_text(text, encoding="utf-8")
        later = time.time() + len(list(self.posts.iterdir()))
        os.utime(path, (later, later))
        return path


class NumberTests(SiteTestCase):
    def test_first_data_table_is_used_and_capped_at_six(self):
        items = the_so_lieu.numbers(post_of(BODY))
        # Bảng khái niệm (chữ dài) đứng trước bị bỏ qua, bảng kịch bản đứng sau không được đọc tới.
        self.assertEqual(len(items), 6)
        self.assertEqual([item["label"] for item in items[:4]],
                         ["Tỷ giá trung tâm (6/11)", "Lãi suất liên ngân hàng qua đêm (5/11)", "CPI tháng 10",
                          "VN-Index (6/11)"])
        first, rate, cpi, index, foreign, omo = items
        self.assertEqual((first["head"], first["tail"], first["tone"]), ("25.615 đ/USD", "", ""))
        self.assertEqual(first["extra"], "Giảm 8 đồng, phiên giảm thứ 6 liên tiếp")
        self.assertEqual(rate["head"], "4,50%")  # Chữ đậm của Markdown đã bỏ.
        self.assertEqual((cpi["head"], cpi["tail"], cpi["tone"]), ("+5,09%", "so với cùng kỳ", "tang"))
        self.assertEqual((index["head"], index["extra_tone"]), ("1.740,73 điểm", "tang"))
        self.assertEqual((foreign["head"], foreign["tone"]), ("-2.150 tỷ đồng", "giam"))
        self.assertEqual((omo["head"], omo["tone"]), ("+48.800 tỷ đồng", "tang"))

    def test_split_value_and_tone(self):
        cases = {
            "25.615 đ/USD": ("25.615 đ/USD", ""),
            "4,50%": ("4,50%", ""),
            "+5,09% so với cùng kỳ": ("+5,09%", "so với cùng kỳ"),
            "1.740,73 điểm": ("1.740,73 điểm", ""),
            "-2.150 tỷ đồng": ("-2.150 tỷ đồng", ""),
            "152,5 triệu đồng/lượng": ("152,5 triệu đồng/lượng", ""),
            "+0,25 điểm % so với tuần trước": ("+0,25 điểm %", "so với tuần trước"),
            "4,5%/năm": ("4,5%/năm", ""),
            "25,615 VND/USD (6 Nov)": ("25,615 VND/USD", "(6 Nov)"),
            "-2,150 bn VND": ("-2,150 bn VND", ""),
            "1.640,5": ("1.640,5", ""),
            "Chưa công bố": ("Chưa công bố", ""),
            "khoảng 82 tỷ USD": ("khoảng 82 tỷ USD", ""),
        }
        for value, expected in cases.items():
            with self.subTest(value):
                self.assertEqual(the_so_lieu.split_value(value), expected)
        for value, tone in (("+5,09%", "tang"), ("-0,4 điểm %", "giam"), ("−0,4", "giam"), ("– 3 phiên", "giam"),
                            ("25.615 đ/USD", ""), ("Giảm 8 đồng", ""), ("", "")):
            self.assertEqual(the_so_lieu._tone(value), tone, value)

    def test_value_column_by_header_and_tables_without_numbers(self):
        body = ("| Mã | Ngành | Giá trị | Thay đổi |\n| --- | --- | --- | --- |\n"
                "| VCB | Ngân hàng | 92.500 đ | +1,2% |\n| FPT | Công nghệ | 130.000 đ | -0,8% |\n")
        items = the_so_lieu.numbers(post_of(body))
        self.assertEqual([(item["label"], item["head"], item["extra"], item["extra_tone"]) for item in items],
                         [("VCB", "92.500 đ", "+1,2%", "tang"), ("FPT", "130.000 đ", "-0,8%", "giam")])
        self.assertEqual(the_so_lieu.numbers(post_of("Không có bảng nào.\n")), [])
        words = "| Khái niệm | Ý chính |\n| --- | --- |\n| Carry | Vay đồng lãi thấp để đầu tư đồng lãi cao |\n"
        self.assertEqual(the_so_lieu.numbers(post_of(words)), [])
        # Ô trống và dòng không có số bị bỏ, bảng vẫn được dùng khi phần lớn dòng có số.
        mixed = ("| Chỉ tiêu | Mức |\n| --- | --- |\n| Qua đêm | 4,50% |\n| GDP quý 3 | Chưa công bố |\n"
                 "| Tỷ giá | 25.615 đ/USD |\n| Trống | |\n")
        self.assertEqual([item["label"] for item in the_so_lieu.numbers(post_of(mixed))], ["Qua đêm", "Tỷ giá"])


class TextFitTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        if not the_so_lieu.available():
            self.skipTest("Máy này chưa có Pillow")

    def test_font_has_every_vietnamese_letter(self):
        from PIL import Image, ImageDraw

        font = the_so_lieu._font(True, 40)

        def glyph(letter):
            image = Image.new("L", (60, 70))
            ImageDraw.Draw(image).text((8, 56), letter, font=font, fill=255, anchor="ls")
            return image.tobytes()

        missing = glyph(chr(0xE000))  # Ký tự không có trong font thì hiện thành ô vuông.
        letters = set(VIETNAMESE + "ăâđêôơưĂÂĐÊÔƠƯàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ")
        for letter in letters - {" "}:
            with self.subTest(letter):
                self.assertNotEqual(glyph(letter), missing)
        # Chữ gõ kiểu dấu rời (NFD) được ghép lại trước khi vẽ: Pillow không tự ghép.
        self.assertEqual(the_so_lieu._clean(unicodedata.normalize("NFD", VIETNAMESE)), VIETNAMESE)
        self.assertEqual(the_so_lieu._clean("a\u0007b\n  c"), "ab c")

    def test_wrap_never_exceeds_width_and_cuts_at_word_boundary(self):
        font = the_so_lieu._font(True, 48)
        text = f"{VIETNAMESE} " + "Mộtchữrấtdàikhôngcókhoảngtrắngnàođểthửxem " + "và còn nhiều chữ nữa ở phía sau " * 4
        lines, cut = the_so_lieu.wrap(text, font, 500, 3)
        self.assertTrue(cut)
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertLessEqual(font.getlength(line), 500, line)
        self.assertTrue(lines[-1].endswith("…"))
        lines, cut = the_so_lieu.wrap(VIETNAMESE, font, 2000, 3)
        self.assertEqual((lines, cut), ([VIETNAMESE], False))
        short = the_so_lieu.ellipsize(VIETNAMESE, font, 420)
        self.assertTrue(short.endswith("…"))
        self.assertTrue(VIETNAMESE.startswith(short[:-1]))
        self.assertIn(VIETNAMESE[len(short) - 1], " ")  # Cắt đúng chỗ khoảng trắng, không cắt giữa chữ.
        self.assertLessEqual(font.getlength(short), 420)
        self.assertEqual(the_so_lieu.ellipsize("ngắn", font, 420), "ngắn")

    def test_takeaway_prefers_whole_summary_then_first_sentence(self):
        font = the_so_lieu._font(False, 28)
        summary = "NHNN hút tiền ngắn qua OMO. Chứng khoán hưởng lợi nhưng khối ngoại vẫn bán ròng mạnh."
        self.assertEqual(the_so_lieu.takeaway(summary, font, 2000, 1), [summary])
        self.assertEqual(the_so_lieu.takeaway(summary, font, 560, 1), ["NHNN hút tiền ngắn qua OMO."])
        lines = the_so_lieu.takeaway(summary, font, 300, 1)
        self.assertTrue(lines[0].endswith("…"))
        self.assertLessEqual(font.getlength(lines[0]), 300)


class LayoutTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        if not the_so_lieu.available():
            self.skipTest("Máy này chưa có Pillow")

    def assert_inside(self, placed, area, spec):
        x0, y0, x1, y1 = area
        for box, frame, item in placed:
            self.assertTrue(x0 <= box[0] < box[2] <= x1 and y0 <= box[1] < box[3] <= y1, box)
            value = the_so_lieu._font(True, frame["size"]).getlength(item["head"])
            self.assertLessEqual(value, box[2] - box[0] - 2 * spec["pad_x"], item["head"])
            self.assertLessEqual(frame["value_base"], box[3] - box[1] - spec["pad_bottom"])
            if frame["below"]:
                self.assertLessEqual(frame["sub_base"], box[3] - box[1] - spec["pad_bottom"])

    def test_numbers_that_do_not_fit_are_dropped_not_overflowing(self):
        body = TABLE.replace("| 1.740,73 điểm |", "| 1.234.567.890.123.456 tỷ đồng |")
        items = the_so_lieu.numbers(post_of(body))
        for kieu, area in (("doc", (72, 540, 1008, 1080)), ("ngang", (56, 280, 1144, 540))):
            spec = the_so_lieu.TILE_SPECS[kieu]
            placed = the_so_lieu._layout(items, area, spec)
            with self.subTest(kieu):
                self.assertNotIn("1.234.567.890.123.456 tỷ đồng", [item["head"] for _, _, item in placed])
                self.assertEqual(len(placed), 5)
                self.assert_inside(placed, area, spec)
                # Mọi số cùng một cỡ, các ô cùng hàng có số trên cùng một đường chân chữ.
                self.assertEqual(len({frame["size"] for _, frame, _ in placed}), 1)

    def test_short_area_drops_rows_instead_of_squeezing(self):
        items = the_so_lieu.numbers(post_of(BODY))
        spec = the_so_lieu.TILE_SPECS["doc"]
        area = (72, 600, 1008, 950)
        placed = the_so_lieu._layout(items, area, spec)
        self.assertEqual(len(placed), 4)  # Ba hàng không đủ chỗ: còn hai hàng, bốn ô.
        self.assertGreaterEqual(min(box[3] - box[1] for box, _, _ in placed), spec["tile_min_h"])
        self.assert_inside(placed, area, spec)
        self.assertEqual(the_so_lieu._layout(items, (72, 600, 1008, 700), spec), [])

    def test_png_sizes_for_every_kind_theme_and_post(self):
        posts = {
            "vi": post_of(BODY),
            "en": post_of(EN_BODY, lang="en", kind_name="Weekly analysis", title="The SBV swaps short money for long",
                          summary="Overnight rates cooled while the exchange rate held."),
            "khong-bang": post_of("Chỉ có chữ.", kind="kien-thuc", kind_name="Kiến thức", data_until=""),
            "dai": post_of(TABLE.replace("25.615 đ/USD", "1.234.567.890.123 tỷ đồng"), title="Tiêu đề " * 25,
                           summary="Mộtchữrấtdàikhôngcókhoảngtrắng" * 6, data_until="hết phiên " * 30),
        }
        for name, post in posts.items():
            for kieu, size in the_so_lieu.KIEU.items():
                for giao_dien in the_so_lieu.GIAO_DIEN:
                    with self.subTest(name=name, kieu=kieu, giao_dien=giao_dien):
                        data = the_so_lieu.render(post, kieu, giao_dien)
                        self.assertEqual(data[:8], PNG)
                        self.assertEqual(size_of(data), size)
        with self.assertRaises(ValueError):
            the_so_lieu.render(posts["vi"], "vuong")
        self.assertNotEqual(the_so_lieu.render(posts["vi"], "ngang", "toi"),
                            the_so_lieu.render(posts["vi"], "ngang", "sang"))


class RouteTests(TempFolders, SiteTestCase):
    def setUp(self):
        super().setUp()
        if not the_so_lieu.available():
            self.skipTest("Máy này chưa có Pillow")
        self.use_temp_folders()
        self.write(front(extra=f"ban_dich: {EN}\n") + BODY)
        self.write(front(EN, title="Week of 2 to 6 Nov 2026: the SBV swaps short money for long",
                         summary="Overnight rates cooled.", extra=f"ngon_ngu: en\nban_dich: {SLUG}\n") + EN_BODY, EN)
        self.write(front(DRAFT, title="Bản nháp", extra="nhap: true\n") + TABLE, DRAFT)

    def test_png_route_sizes_themes_and_public_cache(self):
        response = self.client.get(f"/phan-tich/{SLUG}/the.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/png")
        self.assertEqual(size_of(response.get_data()), (1080, 1350))
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=86400")
        wide = self.client.get(f"/phan-tich/{SLUG}/the.png?kieu=ngang&v=abc")
        self.assertEqual(size_of(wide.get_data()), (1200, 675))
        light = self.client.get(f"/phan-tich/{SLUG}/the.png?kieu=ngang&giao-dien=sang")
        self.assertEqual(size_of(light.get_data()), (1200, 675))
        self.assertNotEqual(light.get_data(), wide.get_data())
        for bad in ("?kieu=vuong", "?giao-dien=hong", "?kieu="):
            self.assertEqual(self.client.get(f"/phan-tich/{SLUG}/the.png{bad}").status_code, 404, bad)
        self.assertEqual(self.client.get("/phan-tich/2026-11-01-khong-co/the.png").status_code, 404)
        self.assertEqual(self.client.get("/phan-tich/khong-hop-le/the.png").status_code, 404)

    def test_drawn_once_per_post_version_memory_then_disk(self):
        with mock.patch.object(the_so_lieu, "render", wraps=the_so_lieu.render) as drawn:
            first = self.client.get(f"/phan-tich/{SLUG}/the.png?kieu=ngang").get_data()
            self.assertEqual(self.client.get(f"/phan-tich/{SLUG}/the.png?kieu=ngang").get_data(), first)
            self.assertEqual(drawn.call_count, 1)
            saved = list((self.cards / SLUG).glob("ngang-toi-*.png"))
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0].read_bytes(), first)
            # Khởi động lại trang (bộ nhớ trống): lấy từ đĩa, không vẽ lại.
            the_so_lieu._memory.clear()
            self.assertEqual(self.client.get(f"/phan-tich/{SLUG}/the.png?kieu=ngang").get_data(), first)
            self.assertEqual(drawn.call_count, 1)
            # Sửa bài: phiên bản mới, vẽ lại một lần, bản cũ trên đĩa được thay.
            self.write(front(title="Tiêu đề đã sửa", extra=f"ban_dich: {EN}\n") + BODY)
            changed = self.client.get(f"/phan-tich/{SLUG}/the.png?kieu=ngang").get_data()
            self.assertNotEqual(changed, first)
            self.assertEqual(drawn.call_count, 2)
            saved = list((self.cards / SLUG).glob("ngang-toi-*.png"))
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0].read_bytes(), changed)
            self.assertFalse(list((self.cards / SLUG).glob(".*.tam")))

    def test_cache_folder_failure_does_not_break_the_page(self):
        self.cards.write_text("không phải thư mục", encoding="utf-8")
        with self.assertLogs("site.the_so_lieu", "WARNING"):
            response = self.client.get(f"/phan-tich/{SLUG}/the.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data()[:8], PNG)

    def test_drafts_only_for_the_owner_and_never_cached_publicly(self):
        self.assertEqual(self.client.get(f"/phan-tich/{DRAFT}/the.png").status_code, 404)
        self.login()
        response = self.client.get(f"/phan-tich/{DRAFT}/the.png?kieu=ngang")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertIn("noindex", response.headers["X-Robots-Tag"])

    def test_post_page_links_and_og_image(self):
        html = self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True)
        version = the_so_lieu.version(phan_tich.find(SLUG))
        self.assertIn("Tải ảnh số liệu", html)
        self.assertIn(f'href="/phan-tich/{SLUG}/the.png?kieu=doc&amp;v={version}" download="{SLUG}-doc.png"', html)
        self.assertIn(f'href="/phan-tich/{SLUG}/the.png?kieu=ngang&amp;v={version}" download="{SLUG}-ngang.png"', html)
        self.assertIn(f"/phan-tich/{SLUG}/the.png?kieu=doc&amp;v={version}&amp;giao-dien=sang", html)
        self.assertIn(f'<meta property="og:image" content="https://hoangphucle.com/phan-tich/{SLUG}/the.png?'
                      f'kieu=ngang&amp;v={version}">', html)
        self.assertIn('<meta property="og:image:height" content="675">', html)
        self.assertEqual(html.count('property="og:image"'), 1)
        self.assertNotIn("style=", html)
        self.assertNotIn(LONG_DASH, html)
        english = self.client.get(f"/phan-tich/{EN}").get_data(as_text=True)
        self.assertIn("Download data card", english)
        self.assertIn(">Portrait</a>", english)
        # Trang khác vẫn dùng ảnh xem trước cũ, cỡ 1200x630.
        listing = self.client.get("/phan-tich").get_data(as_text=True)
        self.assertIn('<meta property="og:image:height" content="630">', listing)

    def test_without_pillow_page_falls_back_to_shared_preview(self):
        with mock.patch.object(the_so_lieu, "available", return_value=False):
            html = self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True)
            self.assertNotIn("Tải ảnh số liệu", html)
            self.assertIn(f"/og/phan-tich/{SLUG}.png", html)
            self.assertIn('<meta property="og:image:height" content="630">', html)
            self.assertEqual(self.client.get(f"/phan-tich/{SLUG}/the.png").status_code, 404)

    def test_card_for_is_public_only_and_swallows_errors(self):
        self.assertEqual(the_so_lieu.card_for(SLUG)[:8], PNG)
        self.assertIsNone(the_so_lieu.card_for(DRAFT))
        self.assertIsNone(the_so_lieu.card_for("2026-11-01-khong-co"))
        with mock.patch.object(the_so_lieu, "render", side_effect=RuntimeError("hỏng")):
            the_so_lieu._memory.clear()
            for path in self.cards.rglob("*.png"):
                path.unlink()
            with self.assertLogs("site.the_so_lieu", "WARNING") as logs:
                self.assertIsNone(the_so_lieu.card_for(SLUG))
            self.assertIn("RuntimeError", logs.output[0])


class ChannelPhotoTests(TempFolders, KenhCase):
    """kenh.flush với send_photo: ảnh khổ ngang kèm chú thích, chú thích dài, ảnh hỏng thì đăng chữ."""

    POST = {"slug": SLUG, "kind": "tuan", "lang": "vi", "title": "Lãi suất tuần này", "summary": "Tóm tắt ngắn.",
            "kind_name": "Bài tuần"}

    def setUp(self):
        super().setUp()
        self.use_temp_folders()
        self.connect()

    def queue(self, **changes):
        self.assertTrue(kenh.queue_post(self.db, {**self.POST, **changes}, site.SITE_URL))

    def test_real_card_goes_with_full_text_as_caption(self):
        if not the_so_lieu.available():
            self.skipTest("Máy này chưa có Pillow")
        self.write(front() + BODY)
        self.queue()
        text = kenh.pending(self.db)[0]["text"]
        photo, send = mock.Mock(), mock.Mock()
        self.assertEqual(kenh.flush(self.db, send, send_photo=photo), 1)
        chat_id, png, caption = photo.call_args.args
        self.assertEqual(chat_id, "-1001234567890")
        self.assertEqual((png[:8], size_of(png)), (PNG, (1200, 675)))
        self.assertEqual(caption, text)
        send.assert_not_called()
        self.assertEqual(kenh.pending(self.db), [])

    def test_long_caption_photo_then_full_text(self):
        self.queue(summary="Một câu tóm tắt dài. " * 70)
        text = kenh.pending(self.db)[0]["text"]
        self.assertGreater(kenh._utf16_length(text), kenh.CAPTION_MAX)
        photo, send = mock.Mock(), mock.Mock()
        with mock.patch.object(kenh, "_picture", return_value=PNG + b"anh"):
            self.assertEqual(kenh.flush(self.db, send, send_photo=photo), 1)
        caption = photo.call_args.args[2]
        self.assertLessEqual(kenh._utf16_length(caption), kenh.CAPTION_MAX)
        self.assertEqual(caption, "📊 Phân tích mới · Bài tuần\nLãi suất tuần này\n\n"
                                  f"Đọc bài: {site.SITE_URL}/phan-tich/{SLUG}")
        send.assert_called_once_with("-1001234567890", text)
        self.assertEqual(kenh.pending(self.db), [])
        # Tiêu đề dài bất thường vẫn không làm chú thích vượt giới hạn.
        self.assertLessEqual(kenh._utf16_length(kenh.short_caption("A\n" + "Tiêu đề " * 300 + "\n\nĐọc bài: x")),
                             kenh.CAPTION_MAX)

    def test_photo_is_not_sent_twice_when_text_fails_after_it(self):
        self.queue(summary="Một câu tóm tắt dài. " * 70)
        photo = mock.Mock()
        down = mock.Mock(side_effect=site.telegram.TelegramError("không kết nối được tới Telegram"))
        with mock.patch.object(kenh, "_picture", return_value=PNG):
            with self.assertLogs("site.kenh", "WARNING"):
                self.assertEqual(kenh.flush(self.db, down, send_photo=photo), 0)
            self.assertEqual(kenh.pending(self.db)[0]["anh"], "da-gui")
            up = mock.Mock()
            self.assertEqual(kenh.flush(self.db, up, send_photo=photo), 1)
        self.assertEqual(photo.call_count, 1)
        up.assert_called_once()
        self.assertEqual(kenh.pending(self.db), [])

    def test_falls_back_to_text_without_image_or_when_photo_is_refused(self):
        self.queue()
        photo, send = mock.Mock(), mock.Mock()
        with mock.patch.object(kenh, "_picture", return_value=None):
            self.assertEqual(kenh.flush(self.db, send, send_photo=photo), 1)
        photo.assert_not_called()
        self.assertTrue(send.call_args.args[1].startswith("📊 Phân tích mới · Bài tuần"))
        self.queue(slug=EN)
        refused = mock.Mock(side_effect=site.telegram.TelegramError("Telegram trả lỗi 400"))
        send = mock.Mock()
        with mock.patch.object(kenh, "_picture", return_value=PNG):
            with self.assertLogs("site.kenh", "WARNING") as logs:
                self.assertEqual(kenh.flush(self.db, send, send_photo=refused), 1)
            self.assertIn("đăng chữ thay ảnh", logs.output[0])
        refused.assert_called_once()
        send.assert_called_once()
        self.assertEqual(kenh.pending(self.db), [])
        # Chưa có bài trên trang (hay thiếu Pillow): card_for trả None, tin vẫn đi bằng chữ.
        self.queue(slug="2026-11-20-chua-co")
        send = mock.Mock()
        self.assertEqual(kenh.flush(self.db, send, send_photo=mock.Mock()), 1)
        send.assert_called_once()

    def test_network_error_on_photo_keeps_the_post_for_next_round(self):
        self.queue()
        down = mock.Mock(side_effect=site.telegram.TelegramError("không kết nối được tới Telegram"))
        send = mock.Mock()
        with mock.patch.object(kenh, "_picture", return_value=PNG):
            with self.assertLogs("site.kenh", "WARNING"):
                self.assertEqual(kenh.flush(self.db, send, send_photo=down), 0)
            send.assert_not_called()
            waiting = kenh.pending(self.db)
            self.assertEqual(len(waiting), 1)
            self.assertNotIn("anh", waiting[0])
            self.assertEqual(kenh._failures["count"], 1)
            photo = mock.Mock()
            self.assertEqual(kenh.flush(self.db, send, send_photo=photo), 1)
        photo.assert_called_once()
        send.assert_not_called()
        self.assertEqual(kenh._failures["count"], 0)

    def test_channel_photo_uses_bot_token(self):
        with mock.patch.object(dich_vu.telegram_client, "token", "123:abc"), \
                mock.patch.object(site.telegram, "send_photo") as upload:
            viec_nen.channel_photo("-1001234567890", PNG, "Chú thích")
        upload.assert_called_once_with("123:abc", "-1001234567890", PNG, "Chú thích")


class SendPhotoTests(SiteTestCase):
    """telegram.send_photo: tải ảnh lên bằng multipart/form-data, lỗi không lộ mã bot."""

    def test_multipart_body(self):
        seen = {}

        class Answer(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_open(request, timeout, context):
            seen.update(url=request.full_url, body=request.data, type=request.headers["Content-type"], timeout=timeout)
            return Answer(json.dumps({"ok": True, "result": {"message_id": 7}}).encode())

        with mock.patch("urllib.request.urlopen", fake_open):
            result = site.telegram.send_photo("123:abc", "-100123", PNG + b"anh", "Chú thích có dấu: tỷ giá")
        self.assertEqual(result, {"message_id": 7})
        self.assertTrue(seen["url"].endswith("/bot123:abc/sendPhoto"))
        self.assertTrue(seen["type"].startswith("multipart/form-data; boundary=hoangphucle-"))
        boundary = seen["type"].split("boundary=")[1].encode()
        self.assertTrue(seen["body"].endswith(b"--" + boundary + b"--\r\n"))
        self.assertIn(b'name="chat_id"\r\n\r\n-100123\r\n', seen["body"])
        self.assertIn('name="caption"\r\n\r\nChú thích có dấu: tỷ giá\r\n'.encode(), seen["body"])
        self.assertIn(b'name="photo"; filename="anh.png"\r\nContent-Type: image/png\r\n\r\n' + PNG + b"anh\r\n",
                      seen["body"])
        self.assertEqual(seen["timeout"], site.telegram.UPLOAD_TIMEOUT_SECONDS)

    def test_errors_hide_the_token(self):
        refused = urllib.error.HTTPError("https://api.telegram.org/bot123:abc/sendPhoto", 400, "Bad", {}, io.BytesIO())
        offline = urllib.error.URLError("x")
        for error, text in ((refused, "Telegram trả lỗi 400"), (offline, "không kết nối được tới Telegram")):
            with self.subTest(text), mock.patch("urllib.request.urlopen", side_effect=error):
                with self.assertRaises(site.telegram.TelegramError) as caught:
                    site.telegram.send_photo("123:abc", "-100123", PNG)
                self.assertEqual(str(caught.exception), text)
                self.assertNotIn("123:abc", str(caught.exception))


class SourceRuleTests(SiteTestCase):
    def test_no_long_dash_and_cache_folder_is_ignored(self):
        for name in ("the_so_lieu.py", "kenh.py", "telegram.py", "templates/phan_tich_bai.html",
                     "frontend/styles/pages/the-so-lieu.css", "tests/test_the_so_lieu.py"):
            self.assertNotIn(LONG_DASH, (ROOT / name).read_text(encoding="utf-8"), name)
        self.assertIn("content/phan-tich-the/", (ROOT / ".gitignore").read_text(encoding="utf-8"))
        index = (ROOT / "frontend/styles/index.css").read_text(encoding="utf-8")
        self.assertIn('@import "./pages/the-so-lieu.css";', index)

