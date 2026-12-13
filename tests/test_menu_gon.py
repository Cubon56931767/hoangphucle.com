"""Thanh trên cùng gọn trên điện thoại và nút dòng lệnh "›_" trên thanh (17/11/2026).

- Nút menu ghi "Menu" (không còn "Danh mục", trùng tên với trang Danh mục đầu tư /danh-muc).
- Bảng menu vẫn có đủ mọi mục của thanh menu cùng ba mục phụ, trang đang xem được đánh dấu.
- Nút "›_" do static/terminal.js tạo trên thanh trên cùng; viên "Dòng lệnh" trên tiêu đề mỗi trang đã bỏ.
- CSS ở frontend/styles/pages/menu-gon.css: một hàng từ 720 px trở xuống, mục menu cao ít nhất 44 px.
"""
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

from test_app import SiteTestCase
from test_phan_tich import AnalysisCase, front

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "frontend" / "styles"
CSS = STYLES / "pages" / "menu-gon.css"
TERMINAL_JS = ROOT / "static" / "terminal.js"
TERMINAL_CSS = STYLES / "pages" / "terminal.css"
SITE_JS = ROOT / "static" / "site.js"
BASE = ROOT / "templates" / "base.html"
EM_DASH = chr(0x2014)  # Dấu gạch dài, viết bằng mã để file này không chứa nó.


class HeaderParts(HTMLParser):
    """Gom link trong nav.site-nav và trong .mobile-nav-sheet, cùng các nút của thanh trên cùng."""

    def __init__(self):
        super().__init__()
        self.in_header = 0
        self.zone = None
        self.zone_depth = 0
        self.depth = 0
        self.nav = []
        self.sheet = []
        self.current = []
        self.buttons = []
        self.summary = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "header" and "site-header" in classes:
            self.in_header = 1
        if not self.in_header:
            return
        self.depth += 1
        if tag == "nav" and "site-nav" in classes:
            self.zone, self.zone_depth = "nav", self.depth
        if tag == "div" and "mobile-nav-sheet" in classes:
            self.zone, self.zone_depth = "sheet", self.depth
        if tag == "a" and self.zone:
            getattr(self, self.zone).append(attrs.get("href"))
            if self.zone == "sheet" and attrs.get("aria-current") == "page":
                self.current.append(attrs.get("href"))
        if tag == "button":
            self.buttons.append(attrs)
        if tag == "summary":
            self.summary = attrs

    def handle_endtag(self, tag):
        if not self.in_header:
            return
        if self.zone and self.depth == self.zone_depth:
            self.zone = None
        self.depth -= 1
        if tag == "header":
            self.in_header = 0


def header_of(html):
    parts = HeaderParts()
    parts.feed(html)
    return parts


class MenuMarkupTests(AnalysisCase):
    def setUp(self):
        super().setUp()
        # Có bài phân tích thì menu có 7 mục, như trang thật.
        self.write(front(slug="2026-11-10-lam-phat", day="2026-11-10", title="Lạm phát", summary="Tóm tắt.")
                   + "Nội dung.\n", slug="2026-11-10-lam-phat")

    def test_menu_button_says_menu(self):
        for path in ["/", "/phan-tich", "/thi-truong", "/en"]:
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                summary = re.search(r'<summary class="mobile-nav-summary"[^>]*>(.*?)</summary>', html, re.S)
                self.assertIsNotNone(summary)
                self.assertIn('aria-label="Menu"', summary.group(0))
                self.assertIn('<span class="mobile-nav-chu">Menu</span>', summary.group(1))
                self.assertNotIn("Danh mục", summary.group(0))

    def test_sheet_lists_every_nav_link_and_the_extras(self):
        html = self.client.get("/phan-tich").get_data(as_text=True)
        parts = header_of(html)
        self.assertGreaterEqual(len(parts.nav), 7)
        self.assertEqual(parts.sheet[:len(parts.nav)], parts.nav)
        # Thêm Đăng nhập (đăng nhập chung, 13/12/2026): trên điện thoại hẹp nút tài khoản nằm trong Menu.
        for extra in ["/trang", "/ngau-nhien", "/luu-tru"]:
            self.assertIn(extra, parts.sheet)
        self.assertTrue(any(link.startswith("/dang-nhap") for link in parts.sheet), parts.sheet)
        self.assertEqual(len(parts.sheet), len(parts.nav) + 4)
        self.assertIn('<div class="mobile-nav-them">', html)
        # Trang đang xem được đánh dấu (cả bài phân tích thuộc mục Phân tích).
        self.assertEqual(parts.current, ["/phan-tich"])
        post = header_of(self.client.get("/phan-tich/2026-11-10-lam-phat").get_data(as_text=True))
        self.assertEqual(post.current, ["/phan-tich"])

    def test_english_sheet_has_only_its_own_links(self):
        parts = header_of(self.client.get("/en").get_data(as_text=True))
        self.assertEqual(parts.sheet, parts.nav)

    def test_header_buttons_have_names_and_menu_comes_last(self):
        html = self.client.get("/phan-tich").get_data(as_text=True)
        parts = header_of(html)
        labels = {(b.get("class") or "").split()[0]: b.get("aria-label") for b in parts.buttons}
        self.assertEqual(labels["palette-open"], "Tìm nhanh (Ctrl K)")
        self.assertEqual(labels["settings-btn"], "Tuỳ chỉnh hiển thị")
        # Nút ☾ lấy tên từ site.js (giao diện đang dùng), chữ cho máy đọc màn hình có sẵn trong nút.
        self.assertIn("data-theme-label", html)
        self.assertIn('button.setAttribute("aria-label", button.title);', SITE_JS.read_text(encoding="utf-8"))
        # Nút ☰ đứng sau các nút khác, để phím Tab đi đúng thứ tự trên màn hình.
        header = html[html.index('<header class="site-header'):html.index("</header>")]
        self.assertLess(header.index("data-settings-open"), header.index("data-mobile-nav"))
        self.assertLess(header.index("data-palette-open"), header.index("data-theme-toggle"))
        # Không có JavaScript thì không có nút dòng lệnh: nút do terminal.js tạo, không nằm sẵn trong trang.
        self.assertNotIn("tty-header-btn", html)


class TerminalButtonTests(unittest.TestCase):
    def setUp(self):
        self.code = TERMINAL_JS.read_text(encoding="utf-8")

    def test_header_button_is_built_by_the_script(self):
        for piece in ('el("button", "tty-header-btn")', 'setAttribute("aria-label", "Mở dòng lệnh")',
                      'button.title = "Mở dòng lệnh"', 'setAttribute("aria-controls", PANEL_ID)',
                      'setAttribute("aria-expanded", "false")', 'setAttribute("aria-keyshortcuts", "`")',
                      '"›_"', 'querySelector("[data-theme-toggle]")', 'icon.setAttribute("aria-hidden", "true")'):
            self.assertIn(piece, self.code)

    def test_pill_above_titles_is_gone(self):
        for old in ("tty-pill", "tty-open", "tty-trigger", "tty-hint", "function enhance"):
            self.assertNotIn(old, self.code)
            self.assertNotIn(old, TERMINAL_CSS.read_text(encoding="utf-8"))

    def test_panel_opens_at_top_of_main_when_prompt_hidden(self):
        place = self.code[self.code.index("function place()"):self.code.index("function open(")]
        self.assertIn('insertAdjacentElement("afterend", panel)', place)
        self.assertIn("main.insertBefore(panel, main.firstChild)", place)
        self.assertIn("getClientRects().length", self.code[self.code.index("function shownPrompt()"):])

    def test_shortcut_and_home_shell_still_work(self):
        setup = self.code[self.code.index("  function setup() {"):]
        self.assertIn('event.key !== "`"', setup)
        self.assertIn("else open();", setup)
        self.assertIn("if (reopen && !homeShell()) open(true);", setup)
        opening = self.code[self.code.index("function open(reopened)"):self.code.index("function close(")]
        self.assertLess(opening.index("homeShell()"), opening.index("build()"))
        self.assertIn("shell.focus()", opening)

    def test_escape_returns_focus_to_the_header_button(self):
        closing = self.code[self.code.index("function close(returnFocus)"):self.code.index("function addOpener()")]
        self.assertIn("opener.focus()", closing)
        self.assertIn('opener.setAttribute("aria-expanded", "false")', closing)


class MenuCssTests(unittest.TestCase):
    def setUp(self):
        self.css = CSS.read_text(encoding="utf-8")

    def block(self, query):
        start = self.css.index(query)
        depth = 0
        for at in range(self.css.index("{", start), len(self.css)):
            depth += {"{": 1, "}": -1}.get(self.css[at], 0)
            if depth == 0:
                return self.css[start:at]
        return self.css[start:]

    def test_imported_once_before_motion(self):
        index = (STYLES / "index.css").read_text(encoding="utf-8")
        self.assertEqual(index.count('@import "./pages/menu-gon.css";'), 1)
        self.assertLess(index.index('@import "./pages/menu-gon.css";'), index.index('@import "./motion.css";'))

    def test_phone_header_is_one_row_with_dropdown(self):
        phone = self.block("@media (max-width: 720px) {")
        for piece in (".site-header .site-nav {\n    display: none;", "flex-wrap: nowrap;", "min-height: 54px;",
                      ".site-header .mobile-nav-sheet {\n    position: absolute;", "top: calc(100% + 8px);",
                      "min-height: 46px;", 'a[aria-current="page"]::after'):
            self.assertIn(piece, phone)
        # Mục menu cao ít nhất 44 px.
        heights = [int(h) for h in re.findall(r"\.mobile-nav-sheet a \{[^}]*min-height: (\d+)px", phone)]
        self.assertTrue(heights and min(heights) >= 44)

    def test_header_glass_moves_under_so_the_sheet_can_blur(self):
        phone = self.block("@media (max-width: 720px) {")
        self.assertIn('html[data-theme="light"][data-sang] .page > .site-header::after {', phone)
        self.assertIn("backdrop-filter: var(--s-header-blur);", phone)
        self.assertIn("z-index: -1;", phone)

    def test_colours_come_from_theme_variables(self):
        # Studio Đêm tự chép luật sáng (frontend/dem.mjs): dùng biến --s-* thì bản tối lấy đúng bảng màu của dem-a.css.
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", self.css))

    def test_reduced_motion_and_narrow_phones(self):
        self.assertIn("prefers-reduced-motion: no-preference", self.css)
        self.assertIn('html:not([data-motion="reduce"])', self.css)
        self.assertIn("@media (max-width: 479px)", self.css)
        self.assertIn("@media (max-width: 365px)", self.css)

    def test_desktop_keeps_buttons_together(self):
        self.assertIn(".site-header .tty-header-btn + .theme-toggle {\n    margin-left: 0;", self.css)

    def test_menu_closes_when_a_link_is_picked(self):
        code = SITE_JS.read_text(encoding="utf-8")
        self.assertIn('event.target.closest(".mobile-nav-sheet a")) mobileNav.open = false;', code)

    def test_no_long_dash(self):
        for path in (CSS, TERMINAL_JS, TERMINAL_CSS, SITE_JS, BASE, Path(__file__)):
            with self.subTest(path=path.name):
                self.assertNotIn(EM_DASH, path.read_text(encoding="utf-8"))


class NoInlineStyleTests(SiteTestCase):
    def test_header_has_no_inline_style(self):
        html = self.client.get("/").get_data(as_text=True)
        header = html[html.index('<header class="site-header'):html.index("</header>")]
        self.assertNotIn("style=", header)


if __name__ == "__main__":
    unittest.main()
