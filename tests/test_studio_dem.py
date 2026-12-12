"""Giao diện tối "Studio Đêm": lớp CSS tự tạo từ bản sáng (frontend/dem.mjs) và công tắc quay về Terminal."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from test_app import SiteTestCase, site

BASE_DIR = Path(__file__).resolve().parent.parent
SCOPE = 'html[data-dem]:not([data-theme="light"])'


class StyleSheetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = (BASE_DIR / "static" / "style.css").read_text(encoding="utf-8")

    def test_built_stylesheet_has_the_generated_dark_layer(self):
        self.assertIn("Studio Đêm:", self.css)
        self.assertGreater(self.css.count(SCOPE), 500)
        # Bản sáng vẫn nguyên: luật sáng không bị đổi thành luật tối.
        self.assertGreater(self.css.count('html[data-theme="light"][data-sang="a"]'), 80)  # sau khi bỏ luật của các ô cũ ở trang chủ (12/2026)

    def test_hand_tuned_palette_comes_last_and_beats_generated_tokens(self):
        hand = self.css.rindex("/* --- ./themes/dem-a.css --- */")
        generated = self.css.index("Studio Đêm:")
        self.assertGreater(hand, generated)
        self.assertIn(SCOPE + "[data-sang] {\n  --bg: #0b0b10;", self.css[hand:])

    def test_terminal_effects_are_removed_before_generated_rules(self):
        before = self.css.index("/* --- ./themes/dem-truoc.css --- */")
        self.assertLess(before, self.css.index("Studio Đêm:"))
        block = self.css[before:self.css.index("Studio Đêm:")]
        self.assertIn(".rain {\n  display: none;", block)

    def test_generated_keyframes_are_renamed_so_light_ones_stay_untouched(self):
        for name in re.findall(r"@keyframes ([\w-]+)-dem\b", self.css):
            self.assertIn(f"@keyframes {name} ", self.css.replace(f"@keyframes {name}-dem", ""))

    def test_no_long_dash(self):
        self.assertNotIn("—", self.css[self.css.index("/* --- ./themes/dem-truoc.css --- */"):])


class SwitchTests(unittest.TestCase):
    def test_site_js_turns_studio_night_on_unless_an_archived_design_is_shown(self):
        js = (BASE_DIR / "static" / "site.js").read_text(encoding="utf-8")
        self.assertIn("document.currentScript.dataset.luuTru", js)
        self.assertIn('if (!archived) document.documentElement.dataset.dem = "a";', js)
        self.assertLess(js.index('dataset.dem = "a"'), js.index("applyTheme(themeMode());"))
        self.assertNotIn("kieu-toi", js)

    def test_settings_dialog_no_longer_has_a_dark_style_switch(self):
        html = (BASE_DIR / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertNotIn("data-dark-choice", html)
        self.assertIn('data-luu-tru="{{ old_design }}"', html)

    def test_rain_stops_in_studio_night(self):
        js = (BASE_DIR / "static" / "rain.js").read_text(encoding="utf-8")
        self.assertIn("root.dataset.dem", js)


class ArchiveTests(SiteTestCase):
    """Nền Terminal (đến 16/11/2026) nằm ở trang Lưu trữ giao diện."""

    def test_terminal_snapshot_is_the_pre_studio_night_stylesheet(self):
        css = (BASE_DIR / "static" / "luu-tru" / "2026-11-terminal.css").read_text(encoding="utf-8")
        self.assertNotIn("data-dem", css)
        self.assertIn('html[data-theme="light"][data-sang="a"]', css)
        self.assertIn(".rain", css)

    def test_choosing_the_terminal_archive_loads_old_css_and_marks_site_js(self):
        self.assertIn("2026-11-terminal", site.DESIGNS)
        page = self.client.get("/luu-tru").get_data(as_text=True)
        self.assertIn("Dùng lại giao diện Terminal", page)
        browser = {"Accept": "text/html", "User-Agent": "Mozilla/5.0"}
        self.client.get("/luu-tru/2026-11-terminal")
        home = self.client.get("/", headers=browser).get_data(as_text=True)
        self.assertIn("/static/luu-tru/2026-11-terminal.css", home)
        self.assertIn('data-luu-tru="2026-11-terminal"', home)
        self.client.get("/luu-tru/hien-tai")
        home = self.client.get("/", headers=browser).get_data(as_text=True)
        self.assertNotIn("data-luu-tru", home)
        self.assertIn("/static/style.css", home)


class EffectsTests(unittest.TestCase):
    """Lớp hiệu ứng: bầu trời có sao (frontend/src/motion/dem.ts), viền sáng, tia sáng chạy quanh viền."""

    @classmethod
    def setUpClass(cls):
        cls.css = (BASE_DIR / "static" / "style.css").read_text(encoding="utf-8")
        cls.js = (BASE_DIR / "static" / "anim.js").read_text(encoding="utf-8")
        cls.source = (BASE_DIR / "frontend" / "src" / "motion" / "dem.ts").read_text(encoding="utf-8")

    def test_bundle_builds_the_sky_only_for_studio_night(self):
        self.assertIn("dem-troi", self.js)
        self.assertIn("dem-co-troi", self.js)
        self.assertIn('root.dataset.theme !== "light"', self.source)
        self.assertIn('classList.contains("reader")', self.source)
        self.assertIn('setAttribute("aria-hidden", "true")', self.source)

    def test_loops_stop_when_hidden_and_calm_mode_draws_once(self):
        self.assertIn("visibilitychange", self.source)
        self.assertIn("document.hidden", self.source)
        self.assertIn('calm() ? "yen" : "dong"', self.source)

    def test_css_has_animated_border_and_still_versions(self):
        self.assertIn("@property --dem-goc", self.css)
        self.assertIn("@keyframes dem-quay", self.css)
        reduce_block = self.css[self.css.index("@media (prefers-reduced-motion: reduce) {\n  .dem-cq,"):]
        self.assertIn("animation: none;", reduce_block[:400])
        self.assertIn('html[data-motion="reduce"] .dem-cq', self.css)

    def test_static_aurora_only_hidden_when_js_built_the_sky(self):
        self.assertIn('html.dem-co-troi[data-dem]:not([data-theme="light"])[data-sang] body::before {\n  display: none;', self.css)

    def test_no_inline_styles_needed(self):
        self.assertNotIn(".style.cssText", self.source)
        self.assertNotIn("innerHTML", self.source)


@unittest.skipUnless(shutil.which("node"), "cần node")
class ColorMappingTests(unittest.TestCase):
    def run_node(self, code):
        script = f'import {{ mapColor, darkLayer }} from "{BASE_DIR / "frontend" / "dem.mjs"}";\n{code}'
        done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_roles_turn_light_ink_and_paper_into_dark_versions(self):
        out = self.run_node(
            'const L = (c) => { const [r,g,b] = c; return Math.round((Math.max(r,g,b) + Math.min(r,g,b)) / 5.1); };\n'
            'console.log([L(mapColor([20,20,20,1], "chu")), L(mapColor([255,255,255,1], "nen")),'
            ' mapColor([22,22,26,0.09], "vien").slice(0,3).join(","), mapColor([0,0,0,0.1], "bong")[3] > 0.1].join(" "));'
        )
        ink, paper, border, shadow = out.split(" ")
        self.assertGreater(int(ink), 60)
        self.assertLess(int(paper), 12)
        self.assertEqual(border, "255,255,255")
        self.assertEqual(shadow, "true")

    def test_only_light_selectors_are_copied(self):
        out = self.run_node(
            'const css = `html[data-theme="light"] .a, .b { color: #111; }\\n'
            'html:not([data-theme="light"]) .c { color: #eee; }\\n@media (min-width: 9px) {'
            ' html[data-theme="light"] .d { background: #fff; } }`;\n'
            'console.log(JSON.stringify(darkLayer(css)));'
        )
        self.assertIn('html[data-dem]:not([data-theme=\\"light\\"]) .a {', out)
        self.assertNotIn(".b", out)
        self.assertNotIn(".c", out)
        self.assertIn("@media (min-width: 9px)", out)
        self.assertIn('"rules":2', out)


if __name__ == "__main__":
    unittest.main()
