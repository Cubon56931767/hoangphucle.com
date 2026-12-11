"""Kiểm tra file hiệu ứng anim.js (dựng từ AnimateUI) và chỗ trang gắn hiệu ứng vào."""
import re
import unittest
from pathlib import Path

from test_app import SiteTestCase, site

ROOT = Path(site.__file__).parent
ANIM = ROOT / "static" / "anim.js"
SOURCE = ROOT / "frontend" / "src" / "main.tsx"


class AnimFileTests(unittest.TestCase):
    def test_built_file_and_source_are_both_in_repo(self):
        self.assertTrue(ANIM.is_file(), "Chưa build: cd frontend && npm run build")
        self.assertTrue(SOURCE.is_file())
        self.assertTrue((ROOT / "frontend" / "package-lock.json").is_file())

    def test_built_file_keeps_license_notice(self):
        head = ANIM.read_text(encoding="utf-8")[:600]
        self.assertIn("AnimateUI", head)
        self.assertIn("Commons Clause", head)
        self.assertIn("frontend/src/main.tsx", head)

    def test_built_file_needs_nothing_from_outside(self):
        code = ANIM.read_text(encoding="utf-8")
        self.assertNotIn("eval(", code)
        self.assertNotIn("new Function", code)
        self.assertNotIn('setAttribute("style"', code)
        self.assertIsNone(re.search(r"""import\(\s*["']https?:""", code))

    def test_size_stays_reasonable(self):
        # Khoảng 195 KB chưa nén, 70 KB khi nén. Lớn hơn nhiều là có gì đó kéo cả React vào.
        self.assertLess(ANIM.stat().st_size, 260_000)

    def test_does_nothing_when_visitor_wants_less_motion(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn('matchMedia("(prefers-reduced-motion: reduce)")', source)
        self.assertIn("if (!reduce) {", source)

    def test_counters_start_as_soon_as_they_show(self):
        # Lề âm làm ô sát mép dưới màn hình đứng ở số 0 dù khách đang nhìn thấy nó.
        self.assertNotIn("inViewMargin", SOURCE.read_text(encoding="utf-8"))

    def test_npm_ci_skips_react_peer_check(self):
        # Lúc build React được thay bằng Preact, nên file khoá không có React. Thiếu dòng này thì npm ci báo lỗi.
        npmrc = (ROOT / "frontend" / ".npmrc").read_text(encoding="utf-8")
        self.assertIn("legacy-peer-deps=true", npmrc)

    def test_source_has_no_long_dash(self):
        self.assertNotIn("—", SOURCE.read_text(encoding="utf-8"))


class AnimPageTests(SiteTestCase):
    def test_every_script_is_a_local_file(self):
        for path in ["/", "/may-chu", "/dang-dien-ra", "/doc-tin"]:
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                tags = re.findall(r"<script[^>]*>", html)
                # dau-trang.js, site.js, rain.js, anim.js và terminal.js (dòng lệnh gõ được, tests/test_terminal.py);
                # trang chủ thêm choi/con-tro.js (con trỏ của mọi người).
                self.assertEqual(len(tags), 6 if path == "/" else 5)
                for tag in tags:
                    self.assertRegex(tag, r'src="/static/(dau-trang|site|rain|anim|terminal|choi/con-tro)\.js(\?v=\d+)?"')
                self.assertIn("/static/anim.js", html)
                self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))

    def test_only_the_small_head_script_blocks_the_page(self):
        # Mọi script trong khung chung đều defer, trừ dau-trang.js (nhỏ, chạy ngay để không nháy màu).
        html = self.client.get("/").get_data(as_text=True)
        head = html.split("</head>", 1)[0]
        for tag in re.findall(r"<script[^>]*>", head):
            if "/static/dau-trang.js" in tag:
                self.assertNotIn("defer", tag)
            else:
                self.assertIn("defer", tag)
        self.assertLess((ROOT / "static" / "dau-trang.js").stat().st_size, 4000)

    def test_head_script_sets_the_same_storage_keys_as_site_js(self):
        head_js = (ROOT / "static" / "dau-trang.js").read_text(encoding="utf-8")
        site_js = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        for key in ["che-do-doc", "mau-nhan", "co-chu", "giam-chuyen-dong", "an-bang-chay", "giao-dien"]:
            self.assertIn(f'"{key}"', head_js)
            self.assertIn(f'"{key}"', site_js)
        self.assertNotIn("—", head_js)

    def test_anim_js_is_served(self):
        response = self.client.get("/static/anim.js")
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_server_numbers_are_marked_for_counting(self):
        html = self.client.get("/may-chu").get_data(as_text=True)
        self.assertGreaterEqual(html.count("<dd data-count>"), 4)

    def test_site_js_leaves_clock_to_anim_js(self):
        code = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        self.assertIn("clock.dataset.live", code)


class WowTests(unittest.TestCase):
    """Hiệu ứng trong frontend/src/wow.ts."""

    def test_wow_is_built_and_keeps_text_for_screen_readers(self):
        source = (ROOT / "frontend" / "src" / "wow.ts").read_text(encoding="utf-8")
        # Chữ thật luôn nằm trong trang (sr-only), phần chữ nhảy múa chỉ là bản sao aria-hidden.
        self.assertIn('real.className = "sr-only"', source)
        self.assertIn('fake.setAttribute("aria-hidden", "true")', source)
        # Hiệu ứng theo chuột không chạy trên điện thoại.
        self.assertIn('"(hover: hover) and (pointer: fine)"', source)
        self.assertNotIn("—", source)
        main = SOURCE.read_text(encoding="utf-8")
        self.assertIn("setupWow(run);", main)
        # wow.ts chỉ được gọi bên trong khối "không giảm chuyển động".
        self.assertLess(main.index("if (!reduce) {"), main.index("setupWow(run);"))
        self.assertIn("wow-aura", ANIM.read_text(encoding="utf-8"))
