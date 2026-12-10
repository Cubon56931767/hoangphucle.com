"""Khung cuộn bảng (.board-scroll) phải giữ được chữ ẩn bên trong, không làm trang tràn ngang trên điện thoại."""
import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "static" / "style.css").read_text(encoding="utf-8")


class BoardScrollTests(unittest.TestCase):
    def test_board_scroll_is_positioned_so_sr_only_text_stays_inside(self):
        rule = re.search(r"\n\.board-scroll \{([^}]*)\}", CSS)
        self.assertIsNotNone(rule)
        self.assertIn("position: relative;", rule.group(1))
        self.assertIn("overflow-x: auto;", rule.group(1))


if __name__ == "__main__":
    unittest.main()
