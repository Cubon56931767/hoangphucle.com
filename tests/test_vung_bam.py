"""Vùng bấm, nút Liên hệ ở góc, gạch chân link và đầu trang /thi-truong (rà soát ngày 17/11/2026).

CSS nằm ở frontend/styles/pages/vung-bam.css, chuyển động của nút Liên hệ ở static/site.js (setupCorner).
"""
import re
import unittest
from pathlib import Path

from test_app import SiteTestCase
from test_loi_giao_dien import rule_body, source_css

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "frontend" / "styles"
OWN_CSS = STYLES / "pages" / "vung-bam.css"
BUILT_CSS = ROOT / "static" / "style.css"
EM_DASH = chr(0x2014)
STUDIO_LIGHT = 'html[data-theme="light"][data-sang]'
STUDIO_DARK = 'html[data-dem]:not([data-theme="light"])[data-sang]'


def own_css():
    return OWN_CSS.read_text(encoding="utf-8")


def media_blocks(css, query):
    """Nội dung các khối @media có đúng điều kiện này (đếm ngoặc để lấy hết khối lồng)."""
    blocks = []
    for match in re.finditer(r"@media\s*" + re.escape(query) + r"\s*\{", css):
        depth, start = 1, match.end()
        index = start
        while depth and index < len(css):
            depth += {"{": 1, "}": -1}.get(css[index], 0)
            index += 1
        blocks.append(css[start:index - 1])
    return "\n".join(blocks)


def specificity(selector):
    """Độ nặng (id, lớp/thuộc tính/giả lớp, thẻ) của bộ chọn đơn giản; :not(x) tính theo x."""
    ids = classes = tags = 0
    for inner in re.findall(r":not\(([^)]*)\)", selector):
        a, b, c = specificity(inner)
        ids, classes, tags = ids + a, classes + b, tags + c
    rest = re.sub(r":not\([^)]*\)", "", selector)
    rest = re.sub(r"\[[^\]]*\]", lambda _: " .x", rest)
    ids += rest.count("#")
    classes += len(re.findall(r"\.[\w-]+", rest)) + len(re.findall(r"(?<!:):[\w-]+", rest))
    tags += len(re.findall(r"(?:^|[\s>+~])([a-z][\w-]*)", rest))
    return ids, classes, tags


class MarketHeaderTests(SiteTestCase):
    """/thi-truong: ba link dài gạch chân giữa tiêu đề và đoạn giới thiệu thành hàng chip ngắn sau đoạn giới thiệu."""

    def page(self):
        return self.client.get("/thi-truong").get_data(as_text=True)

    def test_more_links_come_after_the_lead(self):
        html = self.page()
        main = html[html.index('<main id="main">'):]
        heading = main.index("<h1>Thị trường</h1>")
        lead = main.index('<p class="lead">')
        row = main.index('<nav class="tt-xem-them" aria-label="Xem thêm">')
        self.assertLess(heading, lead)
        self.assertLess(lead, row)
        # Giữa tiêu đề và đoạn giới thiệu không còn dòng link nào.
        self.assertNotIn("<a ", main[heading:lead])

    def test_short_chip_labels_with_long_titles(self):
        html = self.page()
        row = html[html.index('<nav class="tt-xem-them"'):]
        row = row[:row.index("</nav>")]
        self.assertIn('<span class="tt-xem-them-ten" aria-hidden="true">Xem thêm:</span>', row)
        expected = [
            ("/vi-mo", "Bảng vĩ mô: tỷ giá trung tâm, lãi suất Mỹ, dầu, vàng", "Bảng vĩ mô"),
            ("/lich", "Lịch sự kiện: cổ tức, đại hội cổ đông, Fed họp", "Lịch sự kiện"),
            ("/thi-truong/so-sanh", "So sánh 2 đến 3 mã cổ phiếu: giá cùng mốc 100 và chỉ số cạnh nhau", "So sánh cổ phiếu"),
            ("/thi-truong/loc", "Lọc mọi mã theo P/E, P/B, ROE, cổ tức, vốn hoá", "Bộ lọc cổ phiếu"),
            ("https://the-gioi.hoangphucle.com/",
             "Bảng tin thế giới: bản đồ sự kiện, thị trường toàn cầu, tin quốc tế (dựa trên World Monitor)", "Tin thế giới"),
        ]
        for href, title, label in expected:
            with self.subTest(label=label):
                self.assertIn(f'<a class="pt-chip pt-chip-nho" href="{href}" title="{title}">{label}</a>', row)
        labels = re.findall(r">([^<>]+)</a>", row)
        self.assertEqual(labels, [label for _, _, label in expected])
        self.assertTrue(all(len(label) <= 16 for label in labels))
        # Câu dài cũ (có mũi tên) không còn là chữ của link.
        self.assertNotIn("vàng →</a>", html)
        self.assertNotIn("cạnh nhau →</a>", html)

    def test_template_has_no_inline_style_or_long_dash(self):
        text = (ROOT / "templates" / "market.html").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\sstyle=", text))
        self.assertNotIn(EM_DASH, text)


class CornerContactTests(SiteTestCase):
    """Nút Liên hệ ở góc: trên điện thoại là nút tròn chỉ có ✉ nhưng vẫn có tên "Liên hệ" cho máy đọc màn hình."""

    def test_accessible_name_is_lien_he(self):
        html = self.client.get("/").get_data(as_text=True)
        corner = html[html.index('<details class="corner-contact" data-corner-contact>'):]
        summary = corner[corner.index("<summary>"):corner.index("</summary>")]
        self.assertIn('<span aria-hidden="true">✉</span>', summary)
        # Bỏ phần aria-hidden, chữ còn lại là tên của nút.
        name = re.sub(r"<span aria-hidden=\"true\">.*?</span>", "", summary)
        self.assertEqual(re.sub(r"<[^>]+>", "", name).strip(), "Liên hệ")

    def test_phone_hides_label_visually_not_from_screen_readers(self):
        phone = media_blocks(own_css(), "(max-width: 45rem)")
        label = rule_body(phone, ".corner-contact-text")
        self.assertIn("clip-path: inset(50%)", label)
        self.assertIn("position: absolute", label)
        self.assertNotIn("display: none", label)
        # Không file CSS nào còn ẩn chữ của nút bằng display: none (cách cũ làm nút mất tên khi thu gọn).
        css = source_css()
        for match in re.finditer(r"([^{}]*\.corner-contact-text[^{}]*)\{([^}]*)\}", css):
            self.assertNotIn("display: none", match.group(2), match.group(1).strip())

    def test_phone_button_is_48px_round(self):
        phone = media_blocks(own_css(), "(max-width: 45rem)")
        body = rule_body(phone, ".corner-contact > summary")
        for part in ("width: 3rem", "height: 3rem", "border-radius: 50%", "padding: 0"):
            self.assertIn(part, body)
        self.assertRegex(rule_body(phone, ".page"), r"padding-bottom: (4\.5|5|5\.5)rem")

    def test_slides_away_and_respects_reduced_motion(self):
        css = own_css()
        phone = media_blocks(css, "(max-width: 45rem)")
        away = rule_body(phone, ".corner-contact.is-away")
        self.assertIn("transform: translateY(", away)
        self.assertIn("pointer-events: none", away)
        self.assertIn("transform: none", rule_body(phone, ".corner-contact.is-away:focus-within"))
        self.assertIn("transform: none", rule_body(media_blocks(css, "(prefers-reduced-motion: reduce)"),
                                                   ".corner-contact.is-away"))
        self.assertIn("transform: none", rule_body(css, 'html[data-motion="reduce"] .corner-contact.is-away'))

    def test_script_hides_on_scroll_down_and_near_footer(self):
        code = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        start = code.index("function setupCorner()")
        body = code[start:code.index("function setupDisplaySettings()")]
        self.assertIn('matchMedia("(max-width: 45rem)")', body)
        self.assertIn('classList.toggle("is-away"', body)
        self.assertIn(".site-footer", body)
        self.assertIn("!corner.open", body)
        self.assertIn("passive: true", body)
        self.assertNotIn("is-compact", code)


class TouchTargetTests(unittest.TestCase):
    """Vùng bấm từ 24 px (WCAG 2.2 AA 2.5.8), trên điện thoại 44 px ở chân trang, sơ đồ trang."""

    def test_min_sizes_exist(self):
        css = own_css()
        footer = rule_body(css, ".site-footer a:not(.footer-live-badge),\n.site-footer .footer-btn")
        self.assertIn("min-height: 1.5rem", footer)
        self.assertIn("min-width: 1.5rem", footer)
        self.assertIn("min-height: 1.5rem", rule_body(css, ".dir-group a"))
        self.assertIn("padding: 0.6rem 0.5rem", rule_body(css, ".hub-sub a"))
        self.assertIn("min-height: 1.75rem", rule_body(css, ".hub-sub .geo-btn"))
        self.assertIn("padding-block: 0.6rem", rule_body(css, ".fresh-head > a"))
        self.assertIn("min-width: 1.5rem", rule_body(css, ".anchor"))
        self.assertIn("display: block", rule_body(css, '.board th[scope="row"] a'))
        self.assertIn("width: 1.5rem", rule_body(css, ".la-o-nhuan input"))
        self.assertIn("display: block", rule_body(css, ".toc li a"))
        phone = media_blocks(css, "(max-width: 40rem)")
        self.assertIn("min-height: 2.75rem", rule_body(phone, ".site-footer a:not(.footer-live-badge),\n  .site-footer .footer-btn"))
        self.assertIn("min-height: 2.75rem", rule_body(phone, ".dir-group a"))

    def test_hit_areas_do_not_grow_the_layout(self):
        css = own_css()
        # Nới bằng padding thì phải trừ lại bằng lề âm cùng cỡ (hàng không cao thêm, chữ không xê dịch).
        self.assertIn("margin: -0.6rem -0.5rem", rule_body(css, ".hub-sub a"))
        self.assertIn("margin-block: -0.6rem", rule_body(css, ".fresh-head > a"))
        self.assertIn("margin: -0.45rem -0.7rem", rule_body(css, '.board th[scope="row"] a'))

    def test_imported_right_before_motion(self):
        lines = [line.strip() for line in (STYLES / "index.css").read_text(encoding="utf-8").splitlines()]
        # Sau vung-bam.css còn pages/ban-do-nhiet.css (không đụng vùng bấm), nên chỉ đòi nạp trước motion.css.
        self.assertLess(lines.index('@import "./pages/vung-bam.css";'), lines.index('@import "./motion.css";'))

    def test_no_long_dash(self):
        self.assertNotIn(EM_DASH, own_css())


class UnderlineTests(unittest.TestCase):
    """Chip, thẻ chủ đề, mục lục không gạch chân; link giữa câu chữ vẫn gạch chân (WCAG 1.4.1)."""

    NO_LINE = [
        f"{STUDIO_LIGHT} main .toc li a:not(.btn)",
        f"{STUDIO_LIGHT} main .pt-the li a:not(.btn)",
        f"{STUDIO_LIGHT} main li .pt-muc-tieu-de a:not(.btn)",
        f"{STUDIO_LIGHT} main .hub-card .hub-am a",
        f"{STUDIO_LIGHT} .site-footer a:not(.footer-live-badge)",
    ]
    GENERAL = f"{STUDIO_LIGHT} main li a:not(.btn)"

    def test_chips_tags_and_toc_have_no_underline(self):
        css = own_css()
        for selector in self.NO_LINE:
            with self.subTest(selector=selector):
                self.assertIn("text-decoration-line: none", rule_body(css, selector))
                # Nặng hơn luật gạch chân chung của themes/sang-chung.css (nạp sau file này).
                self.assertGreater(specificity(selector), specificity(self.GENERAL))
        chips = rule_body(css, f"{STUDIO_LIGHT} main a.pt-chip,\n{STUDIO_LIGHT} main p a.pt-nhan,\n"
                               f"{STUDIO_LIGHT} main p a.pt-nhan-en")
        self.assertIn("text-decoration-line: none", chips)

    def test_still_look_clickable(self):
        css = own_css()
        self.assertIn("text-decoration-line: underline",
                      rule_body(css, f"{STUDIO_LIGHT} main .toc li a:not(.btn):hover,\n"
                                     f"{STUDIO_LIGHT} main .toc li a:not(.btn):focus-visible"))
        self.assertIn("color: var(--accent-deep)", rule_body(css, f"{STUDIO_LIGHT} main .toc li a:not(.btn)"))
        self.assertIn("color: var(--accent-deep)", rule_body(css, f"{STUDIO_LIGHT} .site-footer a:not(.footer-live-badge)"))
        self.assertIn('content: " ›" / ""', rule_body(css, ".hub-sub a::after,\n.fresh-head > a::after"))

    def test_running_text_links_keep_underline(self):
        studio = (STYLES / "themes" / "sang-chung.css").read_text(encoding="utf-8")
        body = rule_body(studio, f"{STUDIO_LIGHT} main p a:where(:not(.btn)),\n{STUDIO_LIGHT} main li a:not(.btn),\n{STUDIO_LIGHT} main dd a")
        self.assertIn("text-decoration-line: underline", body)
        self.assertNotIn(".pt-noi-dung p a", own_css())

    def test_built_css_has_dark_copies(self):
        built = BUILT_CSS.read_text(encoding="utf-8")
        if "/* --- ./pages/vung-bam.css --- */" not in built:
            self.skipTest("static/style.css chưa build lại với vung-bam.css (cd frontend && npm run build)")
        for selector in self.NO_LINE:
            with self.subTest(selector=selector):
                self.assertIn("text-decoration-line: none", rule_body(built, selector))
                self.assertIn("text-decoration-line: none", rule_body(built, selector.replace(STUDIO_LIGHT, STUDIO_DARK)))


if __name__ == "__main__":
    unittest.main()
