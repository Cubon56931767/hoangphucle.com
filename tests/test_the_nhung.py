"""Thẻ nhúng (/the, the_nhung.py): SVG hợp lệ, escape chữ lạ, header cho ảnh, thẻ "Đang cập nhật", tuỳ chọn giao diện.
Không gọi mạng: VN-Index và bài phân tích đều là dữ liệu giả."""
import json
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

from test_app import SiteTestCase, run_sql, site

import market  # noqa: E402  (test_app đặt biến môi trường và đường dẫn trước)
import the_nhung  # noqa: E402
import dich_vu

LONG_DASH = chr(0x2014)  # Dấu gạch dài, viết bằng mã để chính file này không chứa nó.
SVG_NS = "{http://www.w3.org/2000/svg}"
CLOSES = [1702.5, 1698.1, 1705.3, 1712.8, 1709.0, 1715.6, 1722.4, 1718.9, 1725.1, 1731.7, 1728.3, 1735.0, 1741.2,
          1737.6, 1744.9, 1750.3, 1746.1, 1752.8, 1758.0, 1754.4, 1749.9, 1756.7, 1762.3, 1759.1, 1765.4, 1771.0,
          1767.5, 1762.2, 1755.6, 1741.62]
QUOTE = {"value": "1.741,62", "change": "-0,79%", "direction": "down", "date": "14/11/2026", "spark": "▁▂▃",
         "stamp": 0, "closes": CLOSES}
# Số cũ chưa có "closes" (như PREVIEW_MARKET trong tests/preview_server.py): biểu đồ dựng lại từ dãy vạch.
OLD_QUOTE = {"value": "1.741,62", "change": "-0,80%", "direction": "down", "date": "30/10/2026", "spark": "▁▂█▇",
             "stamp": 0}
POST = {"title": "Lãi suất liên ngân hàng tăng vọt: NHNN đang phát tín hiệu gì cho tỷ giá và thanh khoản cuối năm?",
        "kind_name": "Bài tuần", "date": date(2026, 11, 14), "minutes": 7, "summary": "Tóm tắt.", "slug": "x"}
HOSTILE = ('</text><script>alert(1)</script><text x="0">&amp; "nháy" \'đơn\' ]]> <![CDATA[x]]> '
           '\x00\x07\x1b\u202e\ufeff\ufffe\ud800 <style>*{fill:red}</style> Ỷ Ỗ Ặ')
BROWSER = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"


def parse(svg):
    """Phân tích như một file XML độc lập. Lỗi cú pháp thì kiểm thử hỏng ngay."""
    return ElementTree.fromstring(svg.encode("utf-8"))


def texts(root):
    return [element.text or "" for element in root.iter(f"{SVG_NS}text")]


def every_card():
    for theme in the_nhung.THEMES:
        for width in the_nhung.WIDTHS.values():
            yield f"thi-truong {theme} {width}", the_nhung.market_card(QUOTE, theme, width)
            yield f"thi-truong cu {theme} {width}", the_nhung.market_card(OLD_QUOTE, theme, width)
            yield f"thi-truong trong {theme} {width}", the_nhung.market_card(None, theme, width)
            yield f"phan-tich {theme} {width}", the_nhung.analysis_card(POST, theme, width)
            yield f"phan-tich trong {theme} {width}", the_nhung.analysis_card(None, theme, width)
            yield f"tong-hop {theme} {width}", the_nhung.combo_card(
                QUOTE, POST, [("Đang đọc", "Sách"), ("Đang làm", "Mô hình")], theme, width)
            yield f"tong-hop trong {theme} {width}", the_nhung.combo_card(None, None, (), theme, width)


class CardTests(unittest.TestCase):
    def test_every_card_is_a_standalone_svg(self):
        for label, (svg, _) in every_card():
            with self.subTest(label):
                self.assertTrue(svg.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<svg '))
                root = parse(svg)
                self.assertEqual(root.tag, f"{SVG_NS}svg")
                width, height = int(root.get("width")), int(root.get("height"))
                self.assertIn(width, the_nhung.WIDTHS.values())
                self.assertEqual(root.get("viewBox"), f"0 0 {width} {height}")
                self.assertEqual(root.get("role"), "img")
                self.assertTrue(root.find(f"{SVG_NS}title").text)
                self.assertIn("sans-serif", root.get("font-family"))
                # Không có gì trỏ ra ngoài: không link, không ảnh, không script, không CSS tải thêm.
                body = svg.replace('xmlns="http://www.w3.org/2000/svg"', "", 1)
                for banned in ("href", "<image", "<script", "<foreignObject", "url(", "@import", "http:", "https:"):
                    self.assertNotIn(banned, body)
                self.assertNotIn(LONG_DASH, svg)
                # Mọi chữ nằm trong khung thẻ (ước lượng bề ngang theo the_nhung.text_width).
                for element in root.iter(f"{SVG_NS}text"):
                    x, size = float(element.get("x")), float(element.get("font-size"))
                    mono = "monospace" in (element.get("font-family") or "")
                    span = the_nhung.text_width(element.text, size, element.get("font-weight") == "700", mono)
                    start = x - span if element.get("text-anchor") == "end" else x
                    self.assertGreaterEqual(start, 1, element.text)
                    self.assertLessEqual(start + span, width - the_nhung.SHADOW, element.text)

    def test_market_card_numbers_sparkline_and_time(self):
        svg, ready = the_nhung.market_card(QUOTE)
        self.assertTrue(ready)
        words = texts(parse(svg))
        for expected in ("VN-Index", "1.741,62", "-13,98 (-0,79%)", "Phiên 14/11/2026", "30 phiên +2,30%",
                         "hoangphucle.com/thi-truong"):
            self.assertIn(expected, words)
        self.assertEqual(len(parse(svg).findall(f"{SVG_NS}polyline")), 1)
        points = parse(svg).find(f"{SVG_NS}polyline").get("points").split()
        self.assertEqual(len(points), 30)
        # Giảm trong phiên thì chữ đỏ; 30 phiên vẫn tăng nên đường biểu đồ xanh.
        self.assertIn(f'fill="{the_nhung.SANG["giam"]}" class="f-giam"', svg)
        self.assertIn(f'stroke="{the_nhung.SANG["tang"]}" class="s-tang"', svg)
        self.assertIn("VN-Index 1.741,62, giảm 0,79% (phiên 14/11/2026)", svg)
        self.assertIn("Không phải lời khuyên đầu tư", svg)

    def test_market_card_rebuilds_old_sparkline_from_bars(self):
        view = the_nhung.market_view(OLD_QUOTE)
        self.assertEqual(view["series"], [0, 1, 7, 6])
        self.assertEqual(view["change"], "-0,80%")
        self.assertIsNone(view["period"])
        svg, ready = the_nhung.market_card(OLD_QUOTE)
        self.assertTrue(ready)
        self.assertIn("4 phiên", texts(parse(svg)))

    def test_parse_history_keeps_closes_for_the_card(self):
        now = int(time.time())
        closes = [1000 + index for index in range(40)]
        body = json.dumps({"s": "ok", "t": [now - (40 - index) * 86400 for index in range(40)], "c": closes})
        quote = market.parse_history(body.encode(), now=now)
        self.assertEqual(quote["closes"], closes[-30:])
        self.assertEqual(the_nhung.market_view(quote)["change"], "+1,00 (+0,10%)")

    def test_bad_quotes_fall_back(self):
        for quote in (None, {}, {"value": "1"}, "chu", {"value": "1", "change": "+1%", "closes": [1, "x"]}):
            with self.subTest(quote=quote):
                svg, _ = the_nhung.market_card(quote)
                parse(svg)
        self.assertIsNone(the_nhung.market_view({"value": "1"}))
        view = the_nhung.market_view({"value": "1", "change": "+1%", "direction": "lạ", "closes": [1, True, 2]})
        self.assertEqual((view["direction"], view["series"]), ("flat", None))

    def test_empty_cards_say_updating_and_are_not_ready(self):
        for svg, ready in (the_nhung.market_card(None), the_nhung.analysis_card(None),
                           the_nhung.analysis_card({"title": "  "}), the_nhung.combo_card(None, None)):
            self.assertFalse(ready)
            self.assertIn("Đang cập nhật", texts(parse(svg)))
        self.assertFalse(the_nhung.combo_card(QUOTE, None)[1])
        self.assertTrue(the_nhung.combo_card(QUOTE, POST)[1])

    def test_analysis_title_wraps_to_two_lines(self):
        svg, ready = the_nhung.analysis_card(POST)
        self.assertTrue(ready)
        words = texts(parse(svg))
        title_lines = [text for text in words if text and text[0] in "Lđ" and len(text) > 20]
        self.assertEqual(len(title_lines), 2)
        self.assertTrue(title_lines[1].endswith("…"))
        self.assertEqual(" ".join(title_lines)[:-1].rstrip(), POST["title"][:len(" ".join(title_lines)) - 1].rstrip())
        for expected in ("Bài tuần", "14/11/2026", "Đọc bài (7 phút) →", "hoangphucle.com/phan-tich"):
            self.assertIn(expected, words)
        # Thẻ hẹp: bỏ số phút để chân thẻ không chồng chữ.
        self.assertIn("Đọc bài →", texts(parse(the_nhung.analysis_card(POST, width=320)[0])))
        # Tiêu đề ngắn một dòng thì có thêm tóm tắt.
        short = dict(POST, title="Ỷ lại, Ỗ, Ặ", summary="Một câu tóm tắt.")
        self.assertIn("Một câu tóm tắt.", texts(parse(the_nhung.analysis_card(short)[0])))

    def test_wrap_breaks_long_words_and_adds_ellipsis(self):
        lines = the_nhung.wrap("Tiêu-đề-rất-dài-không-có-khoảng-trắng-" * 8, 18, 300, 2, bold=True)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))
        for line in lines:
            self.assertLessEqual(the_nhung.text_width(line, 18, bold=True), 300)
        self.assertEqual(the_nhung.wrap("Ngắn", 18, 300, 2), ["Ngắn"])
        self.assertEqual(the_nhung.wrap("", 18, 300, 2), [])
        # Chữ chưa chuẩn NFC (dấu rời) đo bằng đúng chữ đã chuẩn.
        self.assertAlmostEqual(the_nhung.text_width("Việt", 14), the_nhung.text_width("Vie\u0323\u0302t", 14))
        self.assertGreater(the_nhung.text_width("ư", 14), the_nhung.text_width("u", 14))

    def test_hostile_text_is_escaped_and_cleaned(self):
        post = dict(POST, title=HOSTILE, kind_name="<b>loại</b>", summary=HOSTILE)
        doing = [("Đang đọc", HOSTILE), ("Đang làm", "<img src=x onerror=alert(1)>")]
        for svg, _ in (the_nhung.analysis_card(post, width=520), the_nhung.combo_card(QUOTE, post, doing),
                       the_nhung.analysis_card(dict(post, title="ngắn"))):
            root = parse(svg)
            self.assertNotIn("<script", svg)
            self.assertNotIn("<style>*", svg)
            self.assertNotIn("<img", svg)
            self.assertNotIn("<b>", svg)
            self.assertNotIn("CDATA[x]]>", svg)
            self.assertEqual(len(list(root.iter(f"{SVG_NS}style"))), 1)  # Chỉ thẻ <style> của trang (tu-dong).
            joined = " ".join(texts(root)) + root.find(f"{SVG_NS}title").text
            self.assertIn("</text><script>", joined)  # Hiện thành chữ, không thành thẻ.
            for bad in ("\x00", "\x07", "\x1b", "\u202e", "\ufeff", "\ufffe", "\ud800"):
                self.assertNotIn(bad, joined)
                self.assertNotIn(bad, svg)
        self.assertEqual(the_nhung.esc('<a href="x">\'&'), "&lt;a href=&quot;x&quot;&gt;&#39;&amp;")

    def test_themes(self):
        auto, _ = the_nhung.market_card(QUOTE, "tu-dong")
        dark, _ = the_nhung.market_card(QUOTE, "toi")
        light, _ = the_nhung.market_card(QUOTE, "sang")
        # Tự động: màu sáng sẵn trong thuộc tính, <style> đổi sang màu tối khi máy người xem để giao diện tối.
        self.assertIn("<style>@media (prefers-color-scheme: dark){", auto)
        self.assertIn(f".f-nen{{fill:{the_nhung.TOI['nen']}}}", auto)
        self.assertIn(f'fill="{the_nhung.SANG["nen"]}" stroke="{the_nhung.SANG["vien"]}" class="f-nen s-vien"', auto)
        # Tối và sáng cố định: không cần <style>, màu nằm hết trong thuộc tính.
        for svg, palette in ((dark, the_nhung.TOI), (light, the_nhung.SANG)):
            self.assertNotIn("<style", svg)
            self.assertIn(f'fill="{palette["nen"]}"', svg)
            self.assertIn(f'fill="{palette["chu"]}"', svg)
        self.assertNotIn(the_nhung.SANG["nen"], dark)
        self.assertNotIn(the_nhung.TOI["nen"], light)
        self.assertEqual(the_nhung.DARK_STYLE.count("{"), the_nhung.DARK_STYLE.count("}"))

    def test_options(self):
        cases = [
            ({}, ("tu-dong", 420)),
            ({"giao-dien": "toi", "rong": "nho"}, ("toi", 320)),
            ({"giao-dien": "sang", "rong": "lon"}, ("sang", 520)),
            ({"rong": "520"}, ("tu-dong", 520)),
            ({"giao-dien": "<script>", "rong": "99999"}, ("tu-dong", 420)),
            ({"giao-dien": "TOI", "rong": "-1"}, ("tu-dong", 420)),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                self.assertEqual(the_nhung.options(args), expected)

    def test_combo_lists_reading_and_doing(self):
        svg, _ = the_nhung.combo_card(QUOTE, POST, [("Đang đọc", "Một cuốn sách"), ("Đang làm", ""),
                                                      ("Đang làm", "Một dự án")])
        words = texts(parse(svg))
        for expected in ("Hoàng Phúc", "hoangphucle.com", "1.741,62", "-0,79%", "Phân tích mới", "Đang đọc",
                         "Một cuốn sách", "Một dự án"):
            self.assertIn(expected, words)
        self.assertEqual(words.count("Đang làm"), 1)  # Mục trống thì không hiện.
        shorter, _ = the_nhung.combo_card(QUOTE, POST)
        self.assertLess(int(parse(shorter).get("height")), int(parse(svg).get("height")))

    def test_source_files_have_no_long_dash(self):
        root = Path(the_nhung.__file__).parent
        for path in (root / "the_nhung.py", root / "templates" / "the_nhung.html",
                     root / "frontend" / "styles" / "pages" / "the-nhung.css", Path(__file__)):
            self.assertNotIn(LONG_DASH, path.read_text(encoding="utf-8"), path.name)


class RouteTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM page_views")
        run_sql("DELETE FROM visits")

    def get(self, path, quote=QUOTE, posts=(POST,), **kwargs):
        with mock.patch.object(dich_vu, "market_client", mock.Mock(current=lambda: quote)), \
                mock.patch.object(site.phan_tich, "listed", return_value=list(posts)):
            return self.client.get(path, **kwargs)

    def test_headers_for_an_image(self):
        for name in the_nhung.CARDS:
            with self.subTest(name):
                response = self.get(f"/the/{name}.svg")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Content-Type"], "image/svg+xml; charset=utf-8")
                self.assertEqual(response.headers["Cache-Control"], "public, max-age=600")
                self.assertEqual(response.headers["Content-Security-Policy"], the_nhung.CSP)
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                self.assertNotIn("Set-Cookie", response.headers)
                etag = response.headers["ETag"]
                self.assertRegex(etag, r'^"[0-9a-f]{32}"$')
                parse(response.get_data(as_text=True))
                again = self.get(f"/the/{name}.svg", headers={"If-None-Match": etag})
                self.assertEqual(again.status_code, 304)
                self.assertEqual(again.data, b"")
                self.assertEqual(again.headers["Content-Security-Policy"], the_nhung.CSP)

    def test_card_csp_is_strict_and_only_on_cards(self):
        self.assertEqual(the_nhung.CSP, "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        self.assertNotIn("script", the_nhung.CSP)
        for path in ("/the", "/the/khong-co.svg", "/thi-truong", "/"):
            with self.subTest(path):
                self.assertEqual(self.get(path).headers["Content-Security-Policy"], site.CSP)
        self.assertEqual(self.get("/the/khong-co.svg").status_code, 404)
        self.assertEqual(self.get("/the/thi-truong.png").status_code, 404)

    def test_empty_data_gives_updating_card_kept_one_minute(self):
        for name in the_nhung.CARDS:
            with self.subTest(name):
                response = self.get(f"/the/{name}.svg", quote=None, posts=())
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Cache-Control"], "public, max-age=60")
                self.assertIn("Đang cập nhật", texts(parse(response.get_data(as_text=True))))

    def test_real_market_client_when_disabled(self):
        # Kiểm thử chạy với MARKET_ENABLED=0: market_client.current() là None, thẻ vẫn trả lời.
        response = self.client.get("/the/thi-truong.svg")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Đang cập nhật", response.get_data(as_text=True))

    def test_no_network_during_the_request(self):
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("không được gọi mạng")):
            for name in the_nhung.CARDS:
                self.assertEqual(self.get(f"/the/{name}.svg").status_code, 200)

    def test_query_options(self):
        dark = self.get("/the/thi-truong.svg?giao-dien=toi&rong=nho").get_data(as_text=True)
        self.assertNotIn("<style", dark)
        self.assertEqual(parse(dark).get("width"), "320")
        self.assertIn(the_nhung.TOI["nen"], dark)
        auto = self.get("/the/phan-tich.svg?giao-dien=lung-tung&rong=9999").get_data(as_text=True)
        self.assertIn("prefers-color-scheme: dark", auto)
        self.assertEqual(parse(auto).get("width"), "420")
        light = self.get("/the/tong-hop.svg?giao-dien=sang&rong=lon").get_data(as_text=True)
        self.assertEqual(parse(light).get("width"), "520")
        self.assertNotIn(the_nhung.TOI["nen"], light)

    def test_combo_uses_public_now_fields_but_not_listening(self):
        # SQLite không lưu được nửa cặp surrogate, nên bỏ ký tự đó ở đây (thẻ vẫn tự lọc nếu gặp).
        run_sql("UPDATE now_fields SET value = ? WHERE key = 'reading'", HOSTILE.replace("\ud800", ""))
        run_sql("UPDATE now_fields SET value = 'Mô hình lạm phát' WHERE key = 'working_on'")
        run_sql("UPDATE now_fields SET value = 'Bài hát riêng' WHERE key = 'listening'")
        svg = self.get("/the/tong-hop.svg").get_data(as_text=True)
        words = texts(parse(svg))
        self.assertIn("Đang đọc", words)
        self.assertIn("Mô hình lạm phát", words)
        self.assertNotIn("Đang nghe", svg)
        self.assertNotIn("Bài hát riêng", svg)
        self.assertNotIn("<script", svg)

    def test_hostile_post_title_through_the_route(self):
        svg = self.get("/the/phan-tich.svg", posts=(dict(POST, title=HOSTILE),)).get_data(as_text=True)
        root = parse(svg)
        self.assertNotIn("<script", svg)
        self.assertIn("</text><script>", root.find(f"{SVG_NS}title").text)

    def test_cards_are_not_counted_as_page_views(self):
        for name in the_nhung.CARDS:
            self.get(f"/the/{name}.svg", headers={"User-Agent": BROWSER})
        self.get("/the/thi-truong.svg", headers={"User-Agent": "github-camo (876543e7)"})
        self.assertEqual(run_sql("SELECT COUNT(*) FROM page_views WHERE path LIKE '/the/%'")[0][0], 0)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM visits WHERE path LIKE '/the/%'")[0][0], 0)
        # Cùng cách mở, trang HTML /the thì được đếm: kiểm thử này đo được việc đếm.
        self.get("/the", headers={"User-Agent": BROWSER})
        self.client.get("/hien-dien.json?o=/the", headers={"User-Agent": BROWSER})
        self.assertEqual(run_sql("SELECT views FROM page_views WHERE path = '/the'")[0][0], 1)

    def test_page_shows_cards_and_snippets(self):
        response = self.get("/the")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("<h1>Thẻ nhúng</h1>", html)
        for name in the_nhung.CARDS:
            self.assertIn(f'src="/the/{name}.svg?giao-dien=toi"', html)
            self.assertIn(f'src="/the/{name}.svg?giao-dien=sang"', html)
        self.assertIn("[![Thị trường](https://hoangphucle.com/the/thi-truong.svg)](https://hoangphucle.com/thi-truong)",
                      html)
        self.assertIn("&lt;a href=&#34;https://hoangphucle.com/thi-truong&#34;&gt;&lt;img src=&#34;"
                      "https://hoangphucle.com/the/thi-truong.svg&#34;", html)
        self.assertIn("&lt;picture&gt;", html)
        self.assertNotIn("style=", html)
        self.assertEqual(html.count("<script"), 5)  # dau-trang, site, rain, anim và terminal.js (dòng lệnh)
        self.assertNotIn(LONG_DASH, html)

    def test_listed_in_pages_index_and_sitemap(self):
        self.assertIn('href="/the"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn("<loc>https://hoangphucle.com/the</loc>", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertEqual(self.client.get("/og/trang/embed_page.png").status_code in (200, 302), True)


if __name__ == "__main__":
    unittest.main()
