"""Dọn CSS ngày 17/11/2026: gỡ luật không bao giờ thắng, thêm token, giữ cỡ static/style.css.

Mọi thay đổi đã được chứng minh không đổi một điểm ảnh nào (chụp toàn trang 19 trang, hai giao diện, 390 và
1440 px, trước và sau). Các kiểm tra dưới đây giữ cho phần đã gỡ không quay lại và CSS không phình ra.
"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "frontend" / "styles"
TOKENS = STYLES / "tokens.css"
LIGHT = STYLES / "themes" / "light.css"

# Cỡ static/style.css dựng từ mã nguồn (node frontend/css.mjs) sau đợt dọn, cộng khoảng 5% để còn chỗ thêm luật.
# Trước đợt dọn: 604 842 byte (gzip -9: 117 375). Sau: 454 834 byte (gzip -9: 78 131).
SIZE_BUDGET = 478_000
GZIP_BUDGET = 82_000


def css_files():
    return sorted(STYLES.rglob("*.css"))


def without_comments(text):
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def declarations(prop):
    """(file, giá trị) của mọi khai báo prop trong frontend/styles, bỏ chú thích."""
    out = []
    for path in css_files():
        for match in re.finditer(r"(?<![\w-])" + re.escape(prop) + r"\s*:\s*([^;{}]+)", without_comments(path.read_text(encoding="utf-8"))):
            out.append((path.relative_to(STYLES).as_posix(), " ".join(match.group(1).split())))
    return out


class TokenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tokens = without_comments(TOKENS.read_text(encoding="utf-8"))
        cls.root = cls.tokens[cls.tokens.index(":root {"):]
        cls.root = cls.root[: cls.root.index("\n}")]

    def test_type_scale_is_defined_once(self):
        scale = {"--fs-3xs": "0.72rem", "--fs-2xs": "0.75rem", "--fs-xs": "0.8rem", "--fs-sm": "0.85rem",
                 "--fs-md": "0.9rem", "--fs-base": "1rem", "--fs-lg": "1.05rem"}
        for name, value in scale.items():
            self.assertIn(f"  {name}: {value};", self.root)
            self.assertEqual(sum(len(re.findall(re.escape(name) + r"\s*:", without_comments(p.read_text(encoding="utf-8"))))
                                 for p in css_files()), 1, name)

    def test_font_sizes_equal_to_a_step_use_the_token(self):
        steps = {"0.72rem", "0.75rem", "0.8rem", "0.85rem", "0.9rem", "1rem", "1.05rem"}
        raw = [(f, v) for f, v in declarations("font-size") if v.replace(" !important", "") in steps]
        self.assertEqual(raw, [])
        self.assertGreater(sum(1 for _, v in declarations("font-size") if v.startswith("var(--fs-")), 150)

    def test_one_name_for_pill_radius(self):
        self.assertIn("  --radius-pill: 999px;", self.root)
        for path in css_files():
            text = without_comments(path.read_text(encoding="utf-8"))
            self.assertNotRegex(text, r"--r-(sm|md|lg|pill)\b", path.name)
            self.assertNotRegex(text, r"var\(--radius-pill,", path.name)
        for name in ("border-radius", "--s-radius-btn"):
            self.assertNotIn("999px", [v for _, v in declarations(name)])

    def test_motion_duration_names(self):
        for name, base in (("fast", 2), ("normal", 3), ("slow", 4), ("slower", 5)):
            self.assertIn(f"  --dur-{name}: var(--dur-{base});", self.root)
        # Các luật dùng tên; --dur-2..5 chỉ còn ở tokens.css (giá trị gốc và lúc co về 0.01ms).
        for path in css_files():
            if path == TOKENS:
                continue
            self.assertNotRegex(without_comments(path.read_text(encoding="utf-8")), r"var\(--dur-[2-5]\b", path.name)

    def test_reduced_motion_still_collapses_the_base_durations(self):
        reduce_block = self.tokens[self.tokens.index("@media (prefers-reduced-motion: reduce)"):]
        for n in range(1, 6):
            self.assertIn(f"--dur-{n}: 0.01ms;", reduce_block)
        self.assertIn("html.reader {", self.tokens)

    def test_accent_is_defined_in_fewer_places(self):
        count = sum(len(re.findall(r"(?<![\w-])--accent\s*:", without_comments(p.read_text(encoding="utf-8")))) for p in css_files())
        self.assertLessEqual(count, 18)


class StickerLeftoverTests(unittest.TestCase):
    """Bản sáng "sticker" đầu tiên: luật Studio luôn đè, nên đã gỡ khỏi light.css và các file khác."""

    @classmethod
    def setUpClass(cls):
        cls.light = without_comments(LIGHT.read_text(encoding="utf-8"))
        cls.all = "\n".join(without_comments(p.read_text(encoding="utf-8")) for p in css_files())

    def test_light_css_is_small(self):
        self.assertLess(len(LIGHT.read_text(encoding="utf-8").splitlines()), 160)

    def test_no_ink_borders_or_hard_shadows_in_light_css(self):
        for gone in ("2px solid var(--ink)", "1.5px solid var(--ink)", "box-shadow: var(--hard", "--hard:",
                     "--hard-sm:", "--hard-lg:", "#fff8ec;\n", "--bg: #fff8ec", "studio-drift", "--aurora-angle",
                     ":nth-child(6n", ":nth-child(4n", ":nth-child(5n", ".heat-cell.heat-", ".term-chips",
                     ".btn {", ".tile,", ".site-header {", ".site-footer {", "h2::before"):
            self.assertNotIn(gone, self.light, gone)

    def test_old_light_palettes_are_gone(self):
        # Bảng màu sáng cũ trong tokens.css và legacy.css (kiểu Apple), năm biến thể màu nhấn sáng của tokens.css.
        self.assertNotIn('html[data-theme="light"][data-accent=', without_comments(TOKENS.read_text(encoding="utf-8")))
        legacy = without_comments((STYLES / "legacy.css").read_text(encoding="utf-8"))
        for gone in ("--accent: #0066cc", "--board-up: #1a7f37", "background: #0077ed"):
            self.assertNotIn(gone, legacy)
        sang = without_comments((STYLES / "themes" / "sang-chung.css").read_text(encoding="utf-8"))
        for gone in ("--s-radius: 16px", "--s-btn-bg: var(--accent)", "--s-term-accent: #1d6b3a"):
            self.assertNotIn(gone, sang)

    def test_no_selectors_for_markup_that_no_longer_exists(self):
        self.assertNotIn('[data-theme="dark"]', self.all.replace(':not([data-theme="dark"])', ""))
        for cls in ("page-head", "ascii-banner", "cmd-input", "book-card", "meeting-slot", "meeting-day",
                    "reading-item", "server-card", "term-dot-r", "reduce-motion"):
            self.assertNotRegex(self.all, r"\." + cls + r"(?![\w-])", cls)

    def test_studio_rules_that_did_the_undoing_are_still_there(self):
        sang = without_comments((STYLES / "themes" / "sang-chung.css").read_text(encoding="utf-8"))
        self.assertIn('html[data-theme="light"][data-sang] h2::before {\n  content: none;', sang)
        self.assertIn('html[data-theme="light"][data-sang] .btn {', sang)


@unittest.skipUnless(shutil.which("node"), "cần node")
class SizeBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", str(ROOT / "frontend" / "css.mjs")], capture_output=True, timeout=60)
        if done.returncode:
            raise AssertionError(done.stderr.decode())
        cls.css = done.stdout

    def test_built_stylesheet_stays_under_budget(self):
        self.assertLess(len(self.css), SIZE_BUDGET)

    def test_gzipped_stylesheet_stays_under_budget(self):
        import gzip

        self.assertLess(len(gzip.compress(self.css, 9)), GZIP_BUDGET)

    def test_build_keeps_section_markers_but_no_other_comments(self):
        text = self.css.decode("utf-8")
        self.assertIn("/* --- ./themes/dem-a.css --- */", text)
        self.assertIn("/* --- Studio Đêm:", text)
        comments = [c for c in re.findall(r"/\*.*?\*/", text, flags=re.S) if not c.startswith("/* ---")]
        self.assertEqual(comments, [])

    def test_strings_that_look_like_comments_survive(self):
        script = (
            f'import {{ stripComments }} from "{ROOT / "frontend" / "css.mjs"}";\n'
            'process.stdout.write(stripComments(\'/* a */\\n.x { content: "/* giữ */"; }\\n/* --- giữ --- */\\n\'));'
        )
        done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('content: "/* giữ */"', done.stdout)
        self.assertIn("/* --- giữ --- */", done.stdout)
        self.assertNotIn("/* a */", done.stdout)

    def test_matches_frontend_build_output_when_built(self):
        built = ROOT / "static" / "style.css"
        text = built.read_bytes()
        if b"/* --- ./tokens.css --- */\n/* ====" in text:
            self.skipTest("static/style.css là bản build cũ (còn chú thích), chưa chạy npm run build")
        self.assertEqual(text, self.css)


if __name__ == "__main__":
    unittest.main()
