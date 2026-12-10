"""Lỗi tìm thấy khi rà soát giao diện và chức năng toàn trang ngày 16/11/2026. Mỗi lỗi một kiểm thử để không quay lại."""
import re
import unittest
from pathlib import Path

import ban_chu
import og_image
from test_app import SiteTestCase, run_sql, site
from test_phan_tich import AnalysisCase, front

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "frontend" / "styles"
EM_DASH = chr(0x2014)  # Dấu gạch dài, viết bằng mã để file này không chứa nó.


def source_css():
    """Ghép các file CSS nguồn theo đúng thứ tự của frontend/styles/index.css, như build.mjs làm."""
    parts = []
    for line in (STYLES / "index.css").read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*@import\s+[\"'](.+?)[\"']\s*;", line)
        if match:
            parts.append((STYLES / match.group(1)).read_text(encoding="utf-8"))
    return "\n".join(parts)


def rule_body(css, selector):
    """Thân các khối CSS có đúng bộ chọn này (không lồng trong bộ chọn khác)."""
    pattern = re.compile(r"(?:^|})\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", re.MULTILINE)
    return " ".join(pattern.findall(css))


class EnglishHomeContactTests(SiteTestCase):
    """/en: nút liên hệ từng hiện rỗng (href="" và không có chữ) vì biến links trùng tên với menu trong base.html."""

    def tearDown(self):
        run_sql("DELETE FROM contact_links")
        super().tearDown()

    def test_contact_buttons_have_link_and_label(self):
        run_sql("INSERT INTO contact_links (label, url) VALUES ('GitHub', 'https://github.com/vidu')")
        run_sql("INSERT INTO contact_links (label, url) VALUES ('Email', 'mailto:ban@example.com')")
        html = self.client.get("/en").get_data(as_text=True)
        self.assertIn('href="https://github.com/vidu"', html)
        self.assertIn('href="mailto:ban@example.com"', html)
        buttons = re.findall(r'<a class="social-btn[^"]*" href="([^"]*)"[^>]*>(.*?)</a>', html)
        self.assertEqual(len(buttons), 2)
        for href, label in buttons:
            self.assertTrue(href)
            self.assertTrue(re.sub(r"<[^>]+>", "", label).strip())

    def test_no_contact_section_without_links(self):
        html = self.client.get("/en").get_data(as_text=True)
        self.assertNotIn('class="social-btn', html)


class SitemapEnglishTests(SiteTestCase):
    """Sitemap có /en nhưng thiếu /en/cv và /en/research dù hai trang này công khai và có link hreflang."""

    def tearDown(self):
        run_sql("DELETE FROM cv_entries")
        run_sql("DELETE FROM papers")
        super().tearDown()

    def test_english_cv_and_research_listed_when_they_have_content(self):
        run_sql("DELETE FROM cv_entries")
        run_sql("DELETE FROM papers")
        xml = self.client.get("/sitemap.xml").get_data(as_text=True)
        self.assertNotIn("/en/cv<", xml)
        self.assertNotIn("/en/research<", xml)
        run_sql("INSERT INTO cv_entries (section, title) VALUES ('Học vấn', 'Cử nhân')")
        run_sql("INSERT INTO papers (title, created_at) VALUES ('Bài thử', '2026-11-01T00:00:00+00:00')")
        xml = self.client.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn("https://hoangphucle.com/en/cv<", xml)
        self.assertIn("https://hoangphucle.com/en/research<", xml)


class StockRedirectTests(SiteTestCase):
    """/thi-truong/fpt?code=x từng lỗi 500: request.args được chuyền nguyên vào url_for."""

    def test_lowercase_code_with_odd_query_redirects(self):
        for query in ("?code=x", "?_external=1", "?_scheme=javascript", "?_anchor=a"):
            with self.subTest(query=query):
                response = self.client.get("/thi-truong/fpt" + query)
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response.headers["Location"], "/thi-truong/FPT")

    def test_known_parameters_are_kept(self):
        response = self.client.get("/thi-truong/fpt?khung=5n&ky=quy&rac=1")
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers["Location"], "/thi-truong/FPT?khung=5n&ky=quy")


class TerminalColourTests(unittest.TestCase):
    """Bản chữ cho curl: dấu "-" của mã chưa khớp lệnh từng bị tô đỏ như số âm."""

    def test_lone_dash_is_not_red(self):
        pen = ban_chu.Pen("curl/8.7.1")
        self.assertEqual(pen.signed("-"), "-")
        self.assertEqual(pen.signed("    -"), "    -")
        self.assertEqual(pen.signed(""), "")
        self.assertIn(ban_chu.RED, pen.signed("-1,20"))
        self.assertIn(ban_chu.GREEN, pen.signed("▲ +0,85%"))

    def test_table_leaves_unmatched_rows_plain(self):
        pen = ban_chu.Pen("curl/8.7.1")
        lines = ban_chu.table([["Mã", "Giá", "+/-"], ["FPT", "38,50", "-"], ["ACB", "21,40", "-1,40"]], pen)
        self.assertNotIn(ban_chu.RED, lines[1])
        self.assertIn(ban_chu.RED, lines[2])


class ArchiveMessageTests(SiteTestCase):
    """Lưu trữ giao diện: lời báo từng ghi "giao diện năm 2026-terminal"."""

    def test_message_names_the_design(self):
        response = self.client.get("/luu-tru/2026-terminal", follow_redirects=True)
        html = response.get_data(as_text=True)
        self.assertNotIn("giao diện năm 2026-terminal", html)
        self.assertNotIn("giao diện lưu trữ: 2026-terminal", html)
        self.assertIn(site.DESIGNS["2026-terminal"], html)
        self.client.get("/luu-tru/hien-tai")


class ScrollTableCssTests(unittest.TestCase):
    """Bảng trong khung "cuộn ngang được" (/vi-mo, /du-doan) từng đẩy cả trang rộng ra trên điện thoại."""

    def test_scroll_box_scrolls_everywhere(self):
        body = rule_body(source_css(), ".bang-cuon")
        self.assertIn("overflow-x: auto", body)
        self.assertIn("max-width: 100%", body)

    def test_old_market_strips_are_gone(self):
        # Dải biểu đồ chữ của VN-Index (/doc-tin) và lưới ô VN30 cũ đã thay bằng thẻ chỉ số và bản đồ nhiệt thị trường
        # (18/11/2026), nên CSS của chúng được gỡ để style.css có chỗ dưới ngân sách (tests/test_don_css.py).
        css = source_css()
        for gone in (".market-spark", ".board-spark", ".heatmap-grid", ".heat-cell"):
            self.assertNotIn(gone, css, gone)

    def test_macro_page_uses_the_scroll_box(self):
        run_sql("DELETE FROM macro_manual")
        run_sql("INSERT INTO macro_manual (key, value, as_of, source, link, updated_at) "
                "VALUES ('cpi', '5,09%', '2026-11-04', 'Thử', '', '2026-11-04')")
        try:
            html = site.app.test_client().get("/vi-mo").get_data(as_text=True)
        finally:
            run_sql("DELETE FROM macro_manual")
        self.assertIn('class="bang-cuon"', html)


class MobileMenuCssTests(unittest.TestCase):
    """Menu di động đang mở thì nút Liên hệ ở góc không được che lên menu."""

    def test_corner_button_hides_while_menu_is_open(self):
        body = rule_body(source_css(), "body:has(.mobile-nav[open]) .corner-contact")
        self.assertIn("visibility: hidden", body)


class ContrastCssTests(unittest.TestCase):
    """Chữ gần như trùng màu nền ở vài chỗ (đo bằng Chrome không giao diện, ngày 16/11/2026)."""

    def test_rules_exist(self):
        css = source_css()
        cases = {
            # Hàng xóm, giao diện sáng: chữ đen trên nút nền đen (1,1:1).
            # Số người đang xem trên chân trang nền xanh hoặc đen (1,7:1 và 2,4:1).
            ".site-footer .hien-dien": "color: inherit",
            # Mã cổ phiếu tím trên cột nền tím nhạt (3,5:1).
            'html[data-theme="light"] .board th a': "color: var(--ink)",
            # Nhãn "số cũ" bị mờ theo ô cha.
            ".vm-cu td": "opacity: 1",
            # Nhãn "đang phát" trong cửa sổ dòng lệnh sáng (3,6:1).
            'html[data-theme="light"] .term .live-tag': "--accent-deep: #0b4d24",
            # Ô gõ lệnh không có dấu hiệu khi được chọn bằng bàn phím.
            'html:not([data-theme="light"]) .term-input:focus-within': "box-shadow",
            # Ô ngày "23/11" ở /hen rộng hơn ô trên màn hình 320px.
            ".cal-day .cal-num": "flex-direction: column",
        }
        for selector, declaration in cases.items():
            with self.subTest(selector=selector):
                self.assertIn(declaration, rule_body(css, selector))


class GardenMapTests(unittest.TestCase):
    """Bản đồ Vườn ghi chú lấy bề ngang cả lề trong của khung, nên tràn ra mép phải màn hình điện thoại."""

    def test_canvas_width_excludes_padding(self):
        js = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        start = js.index("function setupGardenMap")
        body = js[start:js.index("resize();", start)]
        self.assertNotIn("rect.width - 2", body)
        self.assertIn("paddingLeft", body)
        self.assertIn("paddingRight", body)


class MoreLinkArrowTests(SiteTestCase):
    """.more-link đã có dấu › do CSS thêm vào. Chữ của link mà có thêm → thì hiện hai mũi tên ("cũ → ›")."""

    def test_more_links_have_no_arrow_in_text(self):
        for path in ("/", "/phan-tich", "/thi-truong", "/vuon"):
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                self.assertIsNone(re.search(r'class="more-link[^"]*"[^>]*>[^<]*[→›»]\s*</a>', html))


class TerminalDateTests(unittest.TestCase):
    """Lệnh date ở cửa sổ dòng lệnh từng in "lúc 12:52 Thứ Hai, 16 tháng 11, 2026" (dateStyle kèm timeStyle của vi-VN)."""

    def test_date_command_builds_its_own_order(self):
        js = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        start = js.index("      date: function")
        body = js[start:js.index("},", start)]
        self.assertNotIn("timeStyle:", body)
        self.assertIn('weekday: "long"', body)


class YearCardNumberTests(SiteTestCase):
    """Tổng kết năm: số 4 chữ số trở lên (lượt xem trang) tràn qua viền ô nhỏ ở màn hình 768 đến 1440px."""

    def test_cards_carry_their_length_and_css_shrinks_long_numbers(self):
        # Lượt xem chỉ được đếm khi trang chạy JavaScript (loc_bot.py), nên ghi sẵn một ngày có lượt xem.
        run_sql("INSERT INTO page_views (day, path, views) VALUES (?, '/', 1234) "
                "ON CONFLICT (day, path) DO UPDATE SET views = 1234", site.today_vn().isoformat())
        self.addCleanup(run_sql, "DELETE FROM page_views WHERE path = '/' AND views = 1234")
        html = self.client.get("/nam").get_data(as_text=True)
        numbers = re.findall(r'<p class="wrap-number" data-count data-digits="(\d+)">(\d+)</p>', html)
        self.assertTrue(numbers)
        for length, number in numbers:
            self.assertEqual(int(length), len(number))
        css = source_css()
        self.assertIn("container-type: inline-size", rule_body(css, ".wrap-card"))
        for length in ("4", "5", "6"):
            self.assertIn("cqi", css.split(f'.wrap-number[data-digits="{length}"]', 1)[1].split("}", 1)[0])


class GameWordingTests(unittest.TestCase):
    """Trò đoán: kết quả từng in "Giá đi xuống -1,28%" (chữ đã nói chiều, số còn mang dấu)."""

    def test_result_line_drops_the_sign(self):
        js = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        line = next(row for row in js.splitlines() if '"Giá đi "' in row)
        self.assertIn('String(data.change).replace(/^[+-]/, "")', line)


class ShortcutHelpTests(unittest.TestCase):
    """Bảng phím tắt ghi phím t đổi "tối, sáng, tự động", nhưng phím t (nextTheme) chỉ đổi qua lại tối và sáng."""

    def test_t_key_description_matches_behaviour(self):
        js = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        self.assertNotIn('"Đổi giao diện tối, sáng, tự động"', js)
        self.assertRegex(js, r'event\.key === "t"\) \{\s*nextTheme\(\);')


@unittest.skipUnless(og_image.available(), "Thiếu Pillow hoặc font")
class OgImageWrapTests(unittest.TestCase):
    """Ảnh xem trước: chữ dài không có khoảng trắng (tên file, slug) từng tràn ra ngoài ảnh."""

    def test_long_word_is_split_to_fit(self):
        from PIL import Image, ImageDraw
        draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        font = og_image._font("JetBrainsMono-Bold.ttf", 46)
        lines = og_image._wrap(draw, "Bao-cao-tai-chinh-quy-3-nam-2026-cua-cong-ty-co-ten-rat-dai.pdf", font, 1000, 4)
        self.assertGreater(len(lines), 1)
        for line in lines:
            self.assertLessEqual(draw.textlength(line, font=font), 1000, line)

    def test_normal_titles_still_wrap_by_word(self):
        from PIL import Image, ImageDraw
        draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        font = og_image._font("JetBrainsMono-Bold.ttf", 68)
        lines = og_image._wrap(draw, "Phân tích tuần 2 đến 6/11/2026: NHNN đổi tiền ngắn lấy tiền dài", font, 1000, 3)
        self.assertEqual(" ".join(lines), "Phân tích tuần 2 đến 6/11/2026: NHNN đổi tiền ngắn lấy tiền dài")


class NoEmDashTests(unittest.TestCase):
    def test_new_files_have_no_em_dash(self):
        for path in (STYLES / "pages" / "loi-giao-dien.css", Path(__file__)):
            self.assertNotIn(EM_DASH, path.read_text(encoding="utf-8"), path.name)


class EnglishPostLocaleTests(AnalysisCase):
    """Bài phân tích tiếng Anh: thẻ html là lang="en" nhưng og:locale vẫn ghi vi_VN."""

    def test_english_post_has_english_locale(self):
        english = "2026-11-06-sbv-swaps"
        self.write(front(extra=f"ngon_ngu: vi\nban_dich: {english}\n") + "## Tóm tắt\n\nNgắn.\n")
        self.write(front(slug=english, title="Weekly Analysis: The SBV Swaps", summary="Short.", tags="[SBV]",
                         extra="ngon_ngu: en\nban_dich: 2026-11-06-nhnn-doi-tien\n") + "## Summary\n\nShort.\n", slug=english)
        html = self.client.get(f"/phan-tich/{english}").get_data(as_text=True)
        self.assertIn('<html lang="en">', html)
        self.assertIn('<meta property="og:locale" content="en_GB">', html)
        html = self.client.get("/phan-tich/2026-11-06-nhnn-doi-tien").get_data(as_text=True)
        self.assertIn('<meta property="og:locale" content="vi_VN">', html)


if __name__ == "__main__":
    unittest.main()
