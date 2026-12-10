"""Tường pixel: câu báo dưới nút "Tô ô này" đếm ngược số giây chờ, không đứng yên ở 60 giây."""
import unittest
from pathlib import Path

JS = (Path(__file__).resolve().parent.parent / "static" / "tuong-pixel.js").read_text(encoding="utf-8")


class CountdownTests(unittest.TestCase):
    def test_paint_message_uses_the_live_countdown(self):
        self.assertIn('sayCountdown("Đã tô cột "', JS)
        self.assertNotIn('". Chờ " + (data.cho || cooldown) + " giây để tô tiếp."', JS)

    def test_countdown_is_hidden_from_screen_readers_and_updated_by_the_timer(self):
        self.assertIn('countdown.setAttribute("aria-hidden", "true");', JS)
        tick = JS[JS.index("function tick() {"):JS.index("function setWait(")]
        self.assertIn("updateCountdown();", tick)

    def test_blocked_paint_also_counts_down(self):
        self.assertIn('return sayCountdown("Chưa tới lượt bạn.");', JS)


if __name__ == "__main__":
    unittest.main()
