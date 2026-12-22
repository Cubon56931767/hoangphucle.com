"""Đợt rà soát 22/12/2026: những lỗi nhìn thấy trên trang thật, giữ cho không quay lại."""
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import co_phieu
from test_phan_tich import SLUG, BODY, AnalysisCase, front

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")


class CssTests(unittest.TestCase):
    def test_overlapping_cards_keep_their_first_letters_clear(self):
        self.assertRegex(CSS, r"\.home-pt-the:not\(:first-child\) \{[^}]*padding-left: 42px")

    def test_market_tabs_stick_below_the_two_row_header(self):
        self.assertIn(".board-tabs { top: 104px; }", CSS)

    def test_link_underline_skips_buttons(self):
        self.assertNotRegex(CSS, r"\[data-sang\] main p a,")

    def test_assistant_box_uses_the_shared_field_style_in_both_themes(self):
        self.assertIn('html[data-theme="light"][data-sang] .tro-ly-o textarea', CSS)
        self.assertRegex(CSS, r"html\[data-dem\][^{]*\.tro-ly-o textarea")

    def test_latex_forms_style_their_inputs(self):
        self.assertIn("var(--s-field-bg", (ROOT / "static" / "latex" / "latex.css").read_text(encoding="utf-8"))


class DescriptionTests(AnalysisCase):
    def test_long_summary_is_cut_for_search_engines(self):
        self.image()
        self.write(front(summary="Lãi suất qua đêm bật lên " * 12) + BODY)
        html = self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True)
        found = html.split('<meta name="description" content="', 1)[1].split('"', 1)[0]
        self.assertLessEqual(len(found), 165)
        self.assertTrue(found.endswith("…"))


class ForeignTests(unittest.TestCase):
    def test_runs_in_background_and_returns_the_result(self):
        gate = threading.Event()
        with mock.patch.object(co_phieu, "foreign", side_effect=lambda code: gate.wait(2) and code):
            finish = co_phieu.start_foreign("FPT")
            gate.set()
            self.assertEqual(finish(), "FPT")

    def test_slow_source_does_not_hold_the_page(self):
        gate = threading.Event()
        with mock.patch.object(co_phieu, "PAGE_WAIT_SECONDS", 0.05), \
                mock.patch.object(co_phieu, "foreign", side_effect=lambda code: gate.wait(2)):
            began = time.monotonic()
            self.assertIsNone(co_phieu.start_foreign("FPT")())
            self.assertLess(time.monotonic() - began, 1)
            gate.set()
