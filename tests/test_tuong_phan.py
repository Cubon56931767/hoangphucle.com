"""Tương phản chữ (WCAG AA) và bản đồ nhiệt VN30 ở Studio sáng và Studio Đêm.

Đọc thẳng các biến màu trong file nguồn (themes/sang-chung.css, sang-a.css, dem-a.css), tính độ tương phản WCAG 2
và độ sáng OKLCH bằng Python. Nếu static/style.css đã build từ nguồn này thì kiểm luôn bản build có cùng giá trị.
"""
import math
import re
import unittest
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STYLES = BASE_DIR / "frontend" / "styles"
LIGHT_A = 'html[data-theme="light"][data-sang="a"]'
LIGHT_COMMON = 'html[data-theme="light"][data-sang]'
DARK = 'html[data-dem]:not([data-theme="light"])[data-sang]'
MARKET = ("ceil", "up", "ref", "down", "floor")


def block(css, selector):
    """Biến --tên: giá trị (một dòng) trong khối đầu tiên đúng bộ chọn `selector {`."""
    start = css.index(selector + " {\n")
    body = css[start:css.index("\n}", start)]
    return dict(re.findall(r"^\s*(--[\w-]+):\s*([^;\n]+);", body, re.M))


def light_tokens():
    tokens = block((STYLES / "themes" / "sang-chung.css").read_text(encoding="utf-8"), LIGHT_COMMON)
    tokens.update(block((STYLES / "themes" / "sang-a.css").read_text(encoding="utf-8"), LIGHT_A))
    return tokens


def dark_tokens():
    return block((STYLES / "themes" / "dem-a.css").read_text(encoding="utf-8"), DARK)


def rgba(value):
    value = value.strip()
    if value.startswith("#"):
        h = value[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [1.0]
    parts = [float(p) for p in re.findall(r"[\d.]+", value)]
    return parts[:3] + [parts[3] if len(parts) > 3 else 1.0]


def over(top, bottom):
    a = top[3]
    return [top[i] * a + bottom[i] * (1 - a) for i in range(3)] + [1.0]


def tint(color, share, base):
    """color-mix(in srgb, color share, base)."""
    c, b = rgba(color), rgba(base)
    return [c[i] * share + b[i] * (1 - share) for i in range(3)] + [1.0]


def _linear(v):
    v /= 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def luminance(color):
    r, g, b = (_linear(v) for v in color[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    a, b = (rgba(x) if isinstance(x, str) else x for x in (a, b))
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def oklch(color):
    r, g, b = (_linear(v) for v in rgba(color)[:3])
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    lab_l = 0.2104542553 * l_ + 0.793617785 * m_ - 0.0040720468 * s_
    lab_a = 1.9779984951 * l_ - 2.428592205 * m_ + 0.4505937099 * s_
    lab_b = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.808675766 * s_
    return lab_l, math.hypot(lab_a, lab_b), math.degrees(math.atan2(lab_b, lab_a)) % 360


class MarketTextTests(unittest.TestCase):
    """Màu giá tăng, giảm, tham chiếu, trần, sàn đạt 4.5:1 trên mọi mặt nền chữ đó hay nằm."""

    def check(self, tokens, surfaces, label_base):
        for name in MARKET:
            color = tokens[f"--board-{name}"]
            # Nhãn nền pha 12% cùng màu (ví dụ nhãn "Nháp" trong bài phân tích, pt-nhan-nhap).
            for surface in surfaces + [tint(color, 0.12, label_base)]:
                with self.subTest(token=name, color=color, surface=surface):
                    self.assertGreaterEqual(contrast(color, surface), 4.5)

    def test_light(self):
        tokens = light_tokens()
        surfaces = [tokens["--bg"], "#ffffff", tokens["--s-th-bg"], tokens["--s-surface-2"]]
        self.check(tokens, surfaces, "#ffffff")

    def test_dark(self):
        tokens = dark_tokens()
        bg = rgba(tokens["--bg"])
        surfaces = [bg, tokens["--bg-2"], tokens["--bg-3"], tokens["--s-surface-2"],
                    over(rgba(tokens["--s-th-bg"]), rgba(tokens["--s-surface-2"])), "#22222c"]
        self.check(tokens, surfaces, tokens["--bg"])

    def test_vietnamese_board_hues_are_kept(self):
        ranges = {"ceil": (270, 330), "up": (120, 180), "ref": (70, 110), "floor": (195, 260)}
        for look, tokens in (("sáng", light_tokens()), ("đêm", dark_tokens())):
            for name, (low, high) in ranges.items():
                with self.subTest(look=look, token=name):
                    self.assertTrue(low <= oklch(tokens[f"--board-{name}"])[2] <= high)
            with self.subTest(look=look, token="down"):
                hue = oklch(tokens["--board-down"])[2]
                self.assertTrue(hue <= 40 or hue >= 345)


class ButtonTextTests(unittest.TestCase):
    def test_dark_accent_and_chip_and_main_button(self):
        tokens = dark_tokens()
        self.assertGreaterEqual(contrast(tokens["--accent-ink"], tokens["--accent"]), 4.5)
        self.assertGreaterEqual(contrast(tokens["--s-chip-active-ink"], tokens["--s-chip-active-bg"]), 4.5)
        for key in ("--s-btn-bg", "--s-btn-hover-bg"):
            for stop in re.findall(r"#[0-9a-fA-F]{6}", tokens[key]):
                with self.subTest(gradient=key, stop=stop):
                    self.assertGreaterEqual(contrast(tokens["--s-btn-ink"], stop), 4.5)

    def test_light_quick_post_label(self):
        tokens = light_tokens()
        color = tokens["--pt-nhanh"]
        self.assertGreaterEqual(contrast(color, tint(color, 0.12, "#ffffff")), 4.5)


class HeatMapTests(unittest.TestCase):
    """Bản đồ nhiệt VN30: biên độ đọc bằng độ sáng, đối xứng quanh ô đứng giá, chữ trên mọi ô đạt 4.5:1."""

    LOOKS = {"sáng": (light_tokens, -1), "đêm": (dark_tokens, 1)}

    def heat(self, tokens, key):
        return tokens[f"--s-heat-{key}"]

    def test_text_on_every_tile(self):
        for look, (load, _) in self.LOOKS.items():
            tokens = load()
            for key in ("ceil", "up-3", "up-2", "up-1", "flat", "down-1", "down-2", "down-3", "floor"):
                ink = tokens["--s-heat-ink-strong"] if key in ("ceil", "floor") else tokens["--s-heat-ink"]
                with self.subTest(look=look, tile=key, ink=ink):
                    self.assertTrue(ink.startswith("#"))
                    self.assertGreaterEqual(contrast(ink, self.heat(tokens, key)), 4.5)

    def test_each_half_is_monotone_with_visible_steps(self):
        for look, (load, sign) in self.LOOKS.items():
            tokens = load()
            for side in ("up", "down"):
                ramp = ["flat", f"{side}-1", f"{side}-2", f"{side}-3"]
                lights = [oklch(self.heat(tokens, key))[0] for key in ramp]
                for before, after, key in zip(lights, lights[1:], ramp[1:]):
                    with self.subTest(look=look, step=key):
                        # Bản sáng tối dần khi biến động lớn hơn, bản tối sáng dần. Mỗi bậc cách bậc trước >= 0.06.
                        self.assertGreaterEqual((after - before) * sign, 0.06)
                hues = [oklch(self.heat(tokens, key))[2] for key in ramp[1:]]
                with self.subTest(look=look, side=side, check="một sắc độ"):
                    self.assertLessEqual(max(hues) - min(hues), 40)

    def test_symmetric_and_ceiling_floor_beyond_the_ends(self):
        for look, (load, sign) in self.LOOKS.items():
            tokens = load()
            for n in (1, 2, 3):
                with self.subTest(look=look, step=n):
                    up, down = (oklch(self.heat(tokens, f"{side}-{n}"))[0] for side in ("up", "down"))
                    self.assertLess(abs(up - down), 0.02)
            end = max(oklch(self.heat(tokens, f"{side}-3"))[0] * sign for side in ("up", "down"))
            for key in ("ceil", "floor"):
                with self.subTest(look=look, tile=key):
                    self.assertGreaterEqual(oklch(self.heat(tokens, key))[0] * sign - end, 0.06)

    def test_mildest_steps_still_stand_out_from_the_page(self):
        for look, (load, _) in self.LOOKS.items():
            tokens = load()
            for key in ("up-1", "down-1"):
                with self.subTest(look=look, tile=key):
                    self.assertGreaterEqual(contrast(self.heat(tokens, key), tokens["--bg"]), 2.0)

    def test_vietnamese_hues(self):
        ranges = {"ceil": (270, 330), "floor": (195, 245), "flat": (70, 110), "up-1": (120, 180), "up-3": (120, 180)}
        for look, (load, _) in self.LOOKS.items():
            tokens = load()
            for key, (low, high) in ranges.items():
                with self.subTest(look=look, tile=key):
                    self.assertTrue(low <= oklch(self.heat(tokens, key))[2] <= high)
            for key in ("down-1", "down-3"):
                with self.subTest(look=look, tile=key):
                    self.assertLessEqual(oklch(self.heat(tokens, key))[2], 40)

    def test_ceiling_and_floor_tiles_use_the_strong_ink(self):
        # Từ 18/11/2026 lưới ô VN30 cũ đã gộp vào bản đồ nhiệt thị trường (pages/ban-do-nhiet.css): ô trần (.bdn-c)
        # và ô sàn (.bdn-f) vẫn phải dùng chữ đậm --s-heat-ink-strong.
        css = (STYLES / "pages" / "ban-do-nhiet.css").read_text(encoding="utf-8")
        for cls, key in ((".bdn-c", "ceil"), (".bdn-f", "floor")):
            rule = css[css.index(cls + " {"):]
            rule = rule[:rule.index("}")]
            self.assertIn(f"var(--s-heat-{key}", rule)
            self.assertIn("var(--s-heat-ink-strong", rule)


class SourceTests(unittest.TestCase):
    def test_new_stylesheet_is_imported_before_motion(self):
        index = (STYLES / "index.css").read_text(encoding="utf-8")
        self.assertLess(index.index('@import "./pages/tuong-phan.css";'), index.index('@import "./motion.css";'))
        css = (STYLES / "pages" / "tuong-phan.css").read_text(encoding="utf-8")
        for selector in (".lich-o.lich-o-ngoai", ".ve-o.ve-o-qua", ".dien-chua-ghi .dien-nhan", ".ve-tab-ma"):
            self.assertIn(selector, css)

    def test_no_long_dash(self):
        for path in (STYLES / "pages" / "tuong-phan.css", STYLES / "themes" / "dem-a.css", Path(__file__)):
            self.assertNotIn(chr(0x2014), path.read_text(encoding="utf-8"))


class BuiltStylesheetTests(unittest.TestCase):
    """static/style.css là file build (chủ trang build lại sau khi gộp). Đã build từ nguồn này thì giá trị phải khớp."""

    def setUp(self):
        self.css = (BASE_DIR / "static" / "style.css").read_text(encoding="utf-8")
        if "/* --- ./pages/tuong-phan.css --- */" not in self.css:
            self.skipTest("static/style.css chưa build lại từ nguồn mới")

    def test_dark_tokens_in_build_match_source(self):
        hand = self.css[self.css.rindex("/* --- ./themes/dem-a.css --- */"):]
        built = block(hand, DARK)
        for key, value in dark_tokens().items():
            if key.startswith(("--board-", "--s-heat-", "--accent-ink")):
                with self.subTest(token=key):
                    self.assertEqual(built[key], value)


if __name__ == "__main__":
    unittest.main()
