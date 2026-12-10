"""Góc trò chơi (tro_choi.py, /choi/*, /tet, /con-tro.json). Không gọi mạng: lịch sử giá là số giả."""
import base64
import json
import random
import re
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import tro_choi
from test_app import SiteTestCase, patch_site, run_sql, site
import co_phieu
import trang.choi

BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Safari/605.1.15", "Accept-Language": "vi"}


def fake_rows(code="FPT", days=400, start=date(2024, 1, 2), price=100.0):
    rng = random.Random(code)
    rows, day = [], start
    for _ in range(days):
        while day.weekday() >= 5:
            day += timedelta(days=1)
        price *= 1 + rng.uniform(-0.02, 0.021)
        rows.append((day, round(price, 2), 1000))
        day += timedelta(days=1)
    return rows


class NameAndBoardTests(unittest.TestCase):
    def test_clean_name(self):
        self.assertEqual(tro_choi.clean_name("  Hoàng   Phúc  "), "Hoàng Phúc")
        self.assertEqual(tro_choi.clean_name("<script>x</script>"), "scriptxscript")
        self.assertEqual(tro_choi.clean_name("vào www.lua-dao.com"), tro_choi.DEFAULT_NAME)
        self.assertEqual(tro_choi.clean_name(""), tro_choi.DEFAULT_NAME)
        self.assertEqual(len(tro_choi.clean_name("a" * 99)), tro_choi.NAME_MAX)

    def test_week_key(self):
        self.assertEqual(tro_choi.week_key(date(2026, 11, 19)), "2026-T47")


class PuzzleTests(unittest.TestCase):
    def test_terms_are_valid_and_unique(self):
        items = tro_choi.puzzle_terms()
        self.assertGreater(len(items), 50)
        for item in items:
            letters = sum(len(word) for word in item["words"])
            self.assertTrue(4 <= letters <= 14, item)
            self.assertNotIn("—", item["hint"])
        self.assertEqual(len({" ".join(item["words"]) for item in items}), len(items))
        self.assertEqual(tro_choi.fold_letters("Lãi suất thực"), ["lai", "suat", "thuc"])
        self.assertEqual(tro_choi.fold_letters("Đình lạm"), ["dinh", "lam"])

    def test_daily_puzzle_is_stable_and_decodes(self):
        first = tro_choi.daily_puzzle(date(2026, 11, 19))
        self.assertEqual(first, tro_choi.daily_puzzle(date(2026, 11, 19)))
        self.assertEqual(first["number"], 1)
        data = json.loads(base64.b64decode(first["secret"]).decode("utf-8"))
        self.assertEqual([len(word) for word in data["words"]], first["pattern"])
        self.assertNotIn(data["term"], first["hint"])
        days = {tro_choi.daily_puzzle(date(2026, 11, 19) + timedelta(days=step))["secret"] for step in range(10)}
        self.assertGreater(len(days), 5)

    def test_glossary_terms_join_the_pool(self):
        items = tro_choi.puzzle_terms([{"term": "Hệ số beta", "definition": "Độ nhạy của một cổ phiếu với thị trường."},
                                       {"term": "x", "definition": "quá ngắn"}])
        self.assertIn("he so beta", {" ".join(item["words"]) for item in items})
        self.assertNotIn("x", {" ".join(item["words"]) for item in items})


class VniTests(unittest.TestCase):
    def test_open_session_skips_weekends_and_morning(self):
        friday = date(2026, 11, 20)
        before = datetime(2026, 11, 20, 20, 0, tzinfo=tro_choi.TIMEZONE)
        self.assertEqual(tro_choi.open_session(friday, before), date(2026, 11, 23))
        monday_late = datetime(2026, 11, 23, 9, 30, tzinfo=tro_choi.TIMEZONE)
        self.assertEqual(tro_choi.open_session(friday, monday_late), date(2026, 11, 24))

    def test_points(self):
        self.assertEqual(tro_choi.points(1700, 1700), 100.0)
        self.assertEqual(tro_choi.points(1690.5, 1700), 90.5)
        self.assertEqual(tro_choi.points(1500, 1700), 0.0)


class RoundTests(unittest.TestCase):
    def test_round_reveals_one_day_at_a_time_and_scores(self):
        rows = fake_rows()
        token, context = tro_choi.new_round("FPT", rows, random.Random(1), 0.0)
        self.assertEqual(len(context), tro_choi.CONTEXT_DAYS)
        self.assertEqual(context[0], 100.0)
        view = None
        for step in range(tro_choi.PLAY_DAYS):
            view = tro_choi.round_step(token, step % 2 == 0)
            self.assertEqual(view["step"], step + 1)
            if step < tro_choi.PLAY_DAYS - 1:
                self.assertNotIn("code", view)
        self.assertTrue(view["done"])
        self.assertEqual(view["code"], "FPT")
        self.assertAlmostEqual(view["edge"], round(view["value"] - view["hold_value"], 2))
        self.assertIsNone(tro_choi.round_step(token, True))
        self.assertTrue(tro_choi.mark_saved(token))
        self.assertFalse(tro_choi.mark_saved(token))
        self.assertIsNone(tro_choi.new_round("FPT", rows[:50], random.Random(1), 0.0))

    def test_time_machine(self):
        today = date(2026, 11, 19)
        result = tro_choi.time_machine({"FPT": fake_rows("FPT"), "VN-Index": fake_rows("VNINDEX")}, date(2024, 1, 1), 10, today)
        names = [item["name"] for item in result["summary"]]
        self.assertEqual(sorted(names), sorted(["FPT", "VN-Index", "Gửi tiết kiệm 6%/năm"]))
        saving = next(item for item in result["summary"] if item["name"].startswith("Gửi"))
        self.assertAlmostEqual(saving["cagr"], 6.0)
        self.assertGreater(saving["end"], 10)
        self.assertIsNone(tro_choi.time_machine({"FPT": fake_rows(days=5)}, date(2024, 1, 1), 10, today))

    def test_sentences(self):
        text = "Đây là một câu khá dài để gõ thử, có dấu đầy đủ và kết thúc đúng cách. ngắn. Câu có số 1234567 thì bỏ đi cho đỡ rối nhé."
        self.assertEqual(tro_choi.sentences([text]), ["Đây là một câu khá dài để gõ thử, có dấu đầy đủ và kết thúc đúng cách."])
        self.assertEqual(tro_choi.sentences([]), list(tro_choi.FALLBACK_SENTENCES))


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        for table in ("bang_xep_hang", "du_doan_vni"):
            run_sql(f"DELETE FROM {table}")

    def token(self, path="/choi/doan-vn-index"):
        html = self.client.get(path, headers=BROWSER).get_data(as_text=True)
        return re.search(r'(?:name="csrf_token" value|data-csrf)="([^"]+)"', html)[1]

    def test_pages_open(self):
        for path in ("/choi", "/choi/doan-chu", "/choi/doan-vn-index", "/choi/danh-bai-thi-truong", "/choi/co-may-thoi-gian",
                     "/choi/thong-doc", "/choi/go-phim", "/tet"):
            with self.subTest(path=path):
                response = self.client.get(path, headers=BROWSER)
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                self.assertIn("choi/choi.css", html)
                self.assertEqual(html.count("<h1"), 1)
                self.assertNotIn("style=", html)
                self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
                self.assertNotIn("—", html)

    def test_listed_everywhere(self):
        self.assertIn('href="/choi"', self.client.get("/trang").get_data(as_text=True))
        sitemap = self.client.get("/sitemap.xml").get_data(as_text=True)
        for path in ("/choi<", "/choi/doan-chu<", "/tet<"):
            self.assertIn(path, sitemap)
        self.assertIn("Góc trò chơi", self.client.get("/rieng-tu").get_data(as_text=True))
        self.assertIn("choi/con-tro.js", self.client.get("/").get_data(as_text=True))

    def test_vni_guess_and_scoring(self):
        closes = {date(2026, 11, 19): 1700.0}
        evening = datetime(2026, 11, 19, 20, 0, tzinfo=timezone(timedelta(hours=7)))  # Sau phiên 19/11: đoán cho phiên 20/11.
        with patch_site("vni_closes", return_value=closes), \
                patch_site("today_vn", return_value=date(2026, 11, 19)), \
                patch_site("datetime", wraps=datetime) as clock:
            clock.now.side_effect = lambda tz=None: evening.astimezone(tz) if tz else evening.replace(tzinfo=None)
            token = self.token()
            response = self.client.post("/choi/doan-vn-index", headers=BROWSER,
                                        data={"csrf_token": token, "gia_tri": "1.712,5", "ten": "Lan"})
            self.assertEqual(response.status_code, 200)
            self.assertIn("Đã ghi dự đoán", response.get_data(as_text=True))
            self.assertEqual(run_sql("SELECT phien, ten, gia_tri FROM du_doan_vni"), [("2026-11-20", "Lan", 1712.5)])
            bad = self.client.post("/choi/doan-vn-index", headers=BROWSER, data={"csrf_token": token, "gia_tri": "abc"})
            self.assertEqual(bad.status_code, 400)
        closes[date(2026, 11, 20)] = 1710.0
        with patch_site("vni_closes", return_value=closes), \
                patch_site("today_vn", return_value=date(2026, 11, 20)):
            html = self.client.get("/choi/doan-vn-index", headers=BROWSER).get_data(as_text=True)
        self.assertIn("Kết quả phiên 20/11", html)
        self.assertIn("97.5 điểm", html)

    def test_market_round_flow(self):
        rows = fake_rows()
        with mock.patch.object(co_phieu, "history_soft", return_value=rows):
            token = self.token("/choi/danh-bai-thi-truong")
            opened = self.client.post("/choi/danh-bai-thi-truong/van-moi", headers=BROWSER, data={"csrf_token": token}).get_json()
            self.assertEqual(len(opened["gia"]), tro_choi.CONTEXT_DAYS)
            view = None
            for _ in range(tro_choi.PLAY_DAYS):
                view = self.client.post("/choi/danh-bai-thi-truong/buoc", headers=BROWSER,
                                        data={"csrf_token": token, "van": opened["van"], "giu": "1"}).get_json()
            self.assertTrue(view["done"])
            self.assertAlmostEqual(view["edge"], 0.0)
            saved = self.client.post("/choi/danh-bai-thi-truong/luu", headers=BROWSER,
                                     data={"csrf_token": token, "van": opened["van"], "ten": "Minh"}).get_json()
            self.assertTrue(saved["luu"])
            again = self.client.post("/choi/danh-bai-thi-truong/luu", headers=BROWSER,
                                     data={"csrf_token": token, "van": opened["van"], "ten": "Minh"})
            self.assertEqual(again.status_code, 400)
        self.assertEqual(run_sql("SELECT tro, ten FROM bang_xep_hang"), [("danh-bai", "Minh")])
        self.assertIn("Minh", self.client.get("/choi/danh-bai-thi-truong", headers=BROWSER).get_data(as_text=True))
        lost = self.client.post("/choi/danh-bai-thi-truong/buoc", headers=BROWSER, data={"csrf_token": token, "van": "khong-co", "giu": "1"})
        self.assertEqual(lost.status_code, 404)
        self.assertEqual(self.client.post("/choi/danh-bai-thi-truong/van-moi", headers=BROWSER).status_code, 400)  # Thiếu CSRF.

    def test_time_machine_page(self):
        histories = {"FPT": fake_rows("FPT", 900, date(2019, 1, 2)), "VNINDEX": fake_rows("VNINDEX", 900, date(2019, 1, 2))}
        with patch_site("long_history", side_effect=lambda code, allow: histories.get(code)):
            html = self.client.get("/choi/co-may-thoi-gian?ma=FPT&nam=2019&tien=10", headers=BROWSER).get_data(as_text=True)
        self.assertIn("Gửi tiết kiệm 6%/năm", html)
        self.assertIn("pt-bieu-do", html)
        bad = self.client.get("/choi/co-may-thoi-gian?ma=ZZZ&nam=1990&tien=-1", headers=BROWSER).get_data(as_text=True)
        self.assertIn("Chọn một mã VN30", bad)

    def test_typing_score(self):
        token = self.token("/choi/go-phim")
        ok = self.client.post("/choi/go-phim/diem", headers=BROWSER,
                              data={"csrf_token": token, "wpm": "60", "chinh_xac": "95", "ten": "Hà"}).get_json()
        self.assertEqual(ok["diem"], 57.0)
        for wpm, accuracy in (("500", "90"), ("abc", "1"), ("50", "120")):
            response = self.client.post("/choi/go-phim/diem", headers=BROWSER,
                                        data={"csrf_token": token, "wpm": wpm, "chinh_xac": accuracy})
            self.assertEqual(response.status_code, 400)

    def test_fireworks_and_card(self):
        token = self.token("/tet")
        trang.choi.FIREWORKS.clear()
        trang.choi.FIREWORK_LAST.clear()
        fired = self.client.post("/tet/phao-hoa", headers=BROWSER, data={"csrf_token": token, "x": "0.4", "mau": "30"})
        self.assertEqual(fired.status_code, 200)
        too_fast = self.client.post("/tet/phao-hoa", headers=BROWSER, data={"csrf_token": token, "x": "0.4", "mau": "30"})
        self.assertEqual(too_fast.status_code, 429)
        mine = self.client.get("/tet/phao-hoa.json?sau=0", headers=BROWSER).get_json()
        self.assertEqual(mine["phao"], [])  # Pháo của chính mình không gửi lại.
        with patch_site("visitor_id", return_value="khach-khac"):
            others = self.client.get("/tet/phao-hoa.json?sau=0", headers=BROWSER).get_json()
        self.assertEqual(others["phao"][0]["x"], 0.4)
        card = self.client.get("/tet/thiep.png?ten=Lan&loi=1")
        if site.og_image.available():
            self.assertEqual(card.mimetype, "image/png")
            self.assertEqual(card.data[:8], b"\x89PNG\r\n\x1a\n")

    def test_cursors_are_shared_per_page_and_forgotten(self):
        trang.choi.CURSORS.clear()
        first = self.client.post("/con-tro.json", data={"x": "0.2", "y": "0.3", "trang": "/"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.get_json()["khac"], [])
        with patch_site("visitor_id", return_value="khach-b"):
            seen = self.client.post("/con-tro.json", data={"x": "0.5", "y": "0.5", "trang": "/"}).get_json()["khac"]
            elsewhere = self.client.post("/con-tro.json", data={"x": "0.5", "y": "0.5", "trang": "/khac"}).get_json()["khac"]
        self.assertEqual(len(seen), 1)
        self.assertEqual((seen[0]["x"], seen[0]["y"]), (0.2, 0.3))
        self.assertEqual(elsewhere, [])
        self.assertEqual(self.client.post("/con-tro.json", data={"x": "lạ"}).status_code, 400)
        trang.choi.CURSORS.clear()


if __name__ == "__main__":
    unittest.main()
