"""Kiểm thử trang Thị trường theo ngày (/thi-truong/lich-su): đọc bảng thi_truong_ngay, gộp số nhiều phiên, trang và bản chữ."""
import json
import sqlite3
import unittest
from datetime import date, timedelta

import lich_su_view as view
from test_app import SiteTestCase, run_sql

EM_DASH = "\u2014"
SCHEMA = "CREATE TABLE IF NOT EXISTS thi_truong_ngay (day TEXT PRIMARY KEY, saved_at TEXT NOT NULL, data TEXT NOT NULL)"
START = date(2026, 8, 3)


def trading_days(count, start=START):
    days, day = [], start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def session(index, sectors=None, codes=None, totals=None, index_pct=0.5, close=None):
    """Một phiên giả đủ mọi khoá, số thay đổi theo index để kiểm được cộng dồn."""
    up = 100 + index
    return {
        "breadth": {"HOSE": {"up": up, "down": 200 - index, "flat": 48, "ceil": 2, "bottom": 1, "total": 348, "value": 3e12},
                    "HNX": {"up": 50, "down": 60, "flat": 20, "total": 130}},
        "sectors": sectors if sectors is not None else [
            {"name": "Ngân hàng", "change": 1.0, "value": 7e11, "net": -1e9, "up": 10, "down": 5, "count": 27},
            {"name": "Bất động sản", "change": -1.0, "value": 5e11, "net": 2e9, "up": 3, "down": 12, "count": 20},
        ],
        "foreign": {"totals": totals if totals is not None else {"HOSE": -1e11, "HNX": 2e9, "UPCOM": -1e9},
                    "codes": codes if codes is not None else {"FPT": 5e10, "VIC": -3e10, "HPG": 1e9}},
        "index": {"VNINDEX": {"close": close if close is not None else 1700.0 + index, "pct": index_pct}},
    }


def series(count, **kwargs):
    return [(day, session(number, **kwargs)) for number, day in enumerate(trading_days(count))]


class Numbers(unittest.TestCase):
    def test_window_choice(self):
        self.assertEqual(view.window_of("60"), 60)
        self.assertEqual(view.window_of("20"), 20)
        for raw in ("", "30", "abc", None, "60 ", "-20"):
            self.assertEqual(view.window_of(raw), 20)

    def test_compound(self):
        self.assertAlmostEqual(view.compound([1, 1]), 2.01)
        self.assertAlmostEqual(view.compound([None, 10, -10]), -1.0)
        self.assertAlmostEqual(view.compound(iter([50, -50])), -25.0)
        self.assertIsNone(view.compound([]))
        self.assertIsNone(view.compound([None, None]))

    def test_formatting_uses_real_minus_and_billions(self):
        self.assertEqual(view.billions(-1.03e11), "−103")
        self.assertEqual(view.billions(3.5e9), "+3,5")
        self.assertEqual(view.billions(-3.5e9, signed=False), "3,5")
        self.assertEqual(view.billions(None), "")
        self.assertEqual(view.percent(-0.004), "0,00%")
        self.assertEqual(view.percent(1.234), "+1,23%")

    def test_numbers_from_json_are_checked(self):
        self.assertIsNone(view._num(True))
        self.assertIsNone(view._num("12"))
        self.assertIsNone(view._num(float("nan")))
        self.assertEqual(view._num(3), 3.0)


class Windows(unittest.TestCase):
    def test_window_slices_last_sessions(self):
        days = series(65)
        page = view.view(days, 20)
        self.assertEqual((page["count"], page["first"], page["last"]), (20, days[-20][0], days[-1][0]))
        self.assertFalse(page["short"])
        page = view.view(days, "60")
        self.assertEqual((page["window"], page["count"], page["first"]), (60, 60, days[-60][0]))
        self.assertEqual(page["foreign"]["count"], 60)

    def test_short_history_says_so(self):
        page = view.view(series(12), 60)
        self.assertEqual((page["count"], page["short"]), (12, True))
        self.assertIsNone(view.view([], 20))

    def test_foreign_flow_totals_cumulative_and_gaps(self):
        days = series(4)
        days[1] = (days[1][0], {"breadth": days[1][1]["breadth"]})  # Phiên cũ chưa có khối ngoại.
        flow = view.foreign_flow(days)
        self.assertEqual(flow["count"], 3)
        # Mỗi phiên −100 + 2 − 1 = −99 tỷ, ba phiên có số.
        self.assertEqual(flow["total"], "−297")
        self.assertEqual((flow["buy_days"], flow["sell_days"], flow["dir"]), (0, 3, "down"))
        self.assertEqual([row["cumulative"] for row in flow["rows"]], ["−297", "−198", "", "−99,0"])
        self.assertEqual({item["floor"]: item["net"] for item in flow["floors"]},
                         {"HOSE": "−300", "HNX": "+6,0", "UPCOM": "−3,0"})
        chart = str(flow["chart"])
        self.assertEqual(chart.count("<svg"), 2)  # Bản rộng và bản hẹp.
        self.assertIn("chưa có số khối ngoại", chart)
        self.assertIn("HOSE −100", chart)
        self.assertEqual(chart.count('class="ls-cot ls-giam"'), 6)

    def test_breadth_percent_and_latest_rows(self):
        days = series(14)
        days[-1][1]["breadth"]["HOSE"].pop("total")  # Thiếu tổng thì cộng tăng, giảm, đứng giá.
        days[-1][1]["breadth"]["HOSE"]["flat"] = 0
        result = view.breadth(days)
        self.assertEqual(len(result["rows"]), view.BREADTH_ROWS)
        self.assertEqual(result["rows"][0]["day"], days[-1][0].strftime("%d/%m/%Y"))
        self.assertEqual(result["rows"][0]["pct"], "38%")  # 113 / (113 + 187 + 0)
        self.assertEqual(result["above"], 0)
        self.assertIn('class="ls-moc"', str(result["chart"]))
        self.assertTrue(result["has_index"])


class Sectors(unittest.TestCase):
    NAMES = ("Xuống", "Hai", "Ba", "Bốn", "Năm", "Sáu", "Lên")

    def rotation_days(self):
        days = []
        for number, day in enumerate(trading_days(25)):
            late = number >= 20
            changes = {"Xuống": -10 if late else 1.0, "Hai": 0.5, "Ba": 0.4, "Bốn": 0.3, "Năm": 0.2, "Sáu": 0.1,
                       "Lên": 10 if late else -0.5}
            sectors = [{"name": name, "change": changes[name], "net": 1e9} for name in self.NAMES]
            days.append((day, session(number, sectors=sectors)))
        return days

    def test_compounded_changes_and_sort(self):
        result = view.sector_rotation(self.rotation_days())
        rows = {row["name"]: row for row in result["rows"]}
        self.assertEqual(result["rows"][0]["name"], "Lên")
        self.assertAlmostEqual(rows["Lên"]["week"], (1.1 ** 5 - 1) * 100)
        self.assertAlmostEqual(rows["Lên"]["month"], (0.995 ** 15 * 1.1 ** 5 - 1) * 100)
        self.assertAlmostEqual(rows["Hai"]["month"], (1.005 ** 20 - 1) * 100)
        self.assertEqual(rows["Hai"]["net_text"], "+20,0")
        self.assertEqual([row["rank"] for row in result["rows"]], list(range(1, 8)))

    def test_rank_moves_vs_previous_week(self):
        result = view.sector_rotation(self.rotation_days())
        rows = {row["name"]: row for row in result["rows"]}
        self.assertEqual((rows["Lên"]["move"], rows["Xuống"]["move"], rows["Ba"]["move"]), (6, -6, 0))
        self.assertEqual((result["rising"], result["falling"]), (["Lên"], ["Xuống"]))
        self.assertEqual((rows["Lên"]["trend"], rows["Xuống"]["trend"], rows["Ba"]["trend"]), ("up", "down", None))
        self.assertTrue(result["compared"])

    def test_no_comparison_with_too_few_sessions(self):
        result = view.sector_rotation(self.rotation_days()[-6:])
        self.assertFalse(result["compared"])
        self.assertTrue(all(row["move"] is None for row in result["rows"]))

    def test_sector_missing_some_sessions_and_sparkline(self):
        days = series(10)
        days[3][1]["sectors"] = [{"name": "Ngân hàng", "change": 1.0}]
        rows = {row["name"]: row for row in view.sector_rotation(days)["rows"]}
        self.assertEqual(rows["Bất động sản"]["sessions"], 9)
        self.assertAlmostEqual(rows["Bất động sản"]["month"], (0.99 ** 9 - 1) * 100)
        self.assertIn("<polyline", str(rows["Ngân hàng"]["spark"]))
        self.assertIn("ls-spark-tang", str(rows["Ngân hàng"]["spark"]))


class Codes(unittest.TestCase):
    def test_top_buy_sell_and_buy_days(self):
        days = series(3)
        days[0][1]["foreign"]["codes"] = {"FPT": -1e10, "VIC": -3e10, "bad!": 9e12, "low": 1e12, "HPG": True}
        result = view.top_codes(days)
        self.assertEqual([row["code"] for row in result["buy"]], ["FPT", "HPG"])
        self.assertEqual([row["code"] for row in result["sell"]], ["VIC"])
        fpt = result["buy"][0]
        self.assertEqual((fpt["net_text"], fpt["buy_days"], result["sessions"]), ("+90,0", 2, 3))
        self.assertEqual(result["sell"][0]["w"], 100.0)

    def test_limit_ten(self):
        codes = {f"M{number:02d}": (number - 15) * 1e9 for number in range(30)}
        result = view.top_codes(series(2, codes=codes))
        self.assertEqual(len(result["buy"]), 10)
        self.assertEqual(result["buy"][0]["code"], "M29")
        self.assertEqual(result["sell"][0]["code"], "M00")
        self.assertIsNone(view.top_codes(series(2, codes={})))


class Week(unittest.TestCase):
    def test_summary_and_text(self):
        days = series(8, index_pct=1.0)
        summary = view.week_summary(days)
        self.assertEqual((summary["count"], summary["first"], summary["last"]), (5, days[-5][0], days[-1][0]))
        self.assertAlmostEqual(summary["index"]["change"], (1.01 ** 5 - 1) * 100)
        self.assertEqual((summary["foreign"]["buy_days"], summary["foreign"]["sell_days"]), (0, 5))
        self.assertEqual((summary["best"][0], summary["worst"][0]), ("Ngân hàng", "Bất động sản"))
        text = view.week_text(summary)
        self.assertIn("VN-Index đóng cửa 1.707,00 điểm, tăng 5,10% sau 5 phiên.", text)
        self.assertIn("Khối ngoại bán ròng 495 tỷ đồng trên cả ba sàn, 0 phiên mua ròng và 5 phiên bán ròng.", text)
        self.assertIn("Nhóm ngành mạnh nhất: Ngân hàng (+5,10%). Yếu nhất: Bất động sản (−4,90%).", text)
        self.assertIn("mua ròng nhiều nhất FPT (+250 tỷ đồng), bán ròng nhiều nhất VIC (−150 tỷ đồng)", text)
        self.assertNotIn(EM_DASH, text)
        self.assertEqual([tile["label"] for tile in view.week_tiles(summary)],
                         ["VN-Index", "Khối ngoại ròng", "Nhóm ngành mạnh nhất", "Nhóm ngành yếu nhất", "Độ rộng HOSE"])

    def test_index_change_from_closes_when_percent_missing(self):
        days = series(6)
        for number, (_, data) in enumerate(days):
            data["index"]["VNINDEX"] = {"close": 1000.0 + number * 10}
        summary = view.week_summary(days)
        self.assertAlmostEqual(summary["index"]["change"], 5.0)  # 1050 so với 1000 trước tuần.

    def test_missing_everything_still_works(self):
        days = [(day, data) for day, data in zip(trading_days(4), (
            {}, {"breadth": "x", "sectors": "y", "foreign": None, "index": 5},
            {"sectors": [None, {"name": 5}, {"name": "", "change": 1}], "foreign": {"totals": {"HOSE": "abc"}, "codes": []}},
            {"breadth": {"HOSE": {"up": 10}}, "foreign": {"codes": {"FPT": 1e9}}},
        ))]
        page = view.view(days, 20)
        self.assertEqual(page["count"], 4)
        self.assertIsNone(page["foreign"])
        self.assertIsNone(page["breadth"])
        self.assertIsNone(page["sectors"])
        self.assertEqual([row["code"] for row in page["codes"]["buy"]], ["FPT"])
        self.assertEqual(page["week"]["lines"], ["Khối ngoại mua ròng nhiều nhất FPT (+1,0 tỷ đồng)."])
        self.assertIn("Tuần qua bằng số", page["week_text"])
        self.assertIn("Chưa có dữ liệu", view.week_text(None))


class Loading(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")

    def test_missing_table_is_empty(self):
        self.assertEqual(view.load(self.db), [])
        self.assertIsNone(view.latest_info(self.db))

    def test_rows_sorted_bad_rows_skipped_and_limit(self):
        self.db.execute(SCHEMA)
        rows = [("2026-11-13", json.dumps(session(1))), ("2026-11-11", json.dumps(session(0))),
                ("2026-11-12", "{hỏng"), ("ngay-sai", "{}"), ("2026-11-10", "[1, 2]")]
        self.db.executemany("INSERT INTO thi_truong_ngay VALUES (?, 'x', ?)", rows)
        days = view.load(self.db)
        self.assertEqual([day.isoformat() for day, _ in days], ["2026-11-11", "2026-11-13"])
        self.assertEqual([day.isoformat() for day, _ in view.load(self.db, 1)], ["2026-11-13"])
        self.assertEqual(view.latest_info(self.db), {"count": 4, "last": date(2026, 11, 13)})


def store(days):
    run_sql(SCHEMA)
    for day, data in days:
        run_sql("INSERT OR REPLACE INTO thi_truong_ngay VALUES (?, ?, ?)", day.isoformat(), "2026-11-16T08:30:00Z",
                json.dumps(data, ensure_ascii=False))


class Page(SiteTestCase):
    BROWSER = {"User-Agent": "Mozilla/5.0", "Accept": "text/html"}

    def setUp(self):
        super().setUp()
        run_sql("DROP TABLE IF EXISTS thi_truong_ngay")
        # Để lại bảng trống (đúng cấu trúc) cho các kiểm thử khác.
        self.addCleanup(run_sql, SCHEMA)
        self.addCleanup(run_sql, "DROP TABLE IF EXISTS thi_truong_ngay")

    def test_without_table_or_rows(self):
        for _ in range(2):
            response = self.client.get("/thi-truong/lich-su", headers=self.BROWSER)
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn("Chưa có dữ liệu", html)
            self.assertNotIn("<svg class=\"ls-svg", html)
            text = self.client.get("/thi-truong/lich-su.txt")
            self.assertEqual((text.status_code, text.mimetype), (200, "text/plain"))
            self.assertIn("Chưa có dữ liệu", text.get_data(as_text=True))
            self.assertNotIn('href="/thi-truong/lich-su"', self.client.get("/thi-truong").get_data(as_text=True))
            self.assertNotIn("/thi-truong/lich-su", self.client.get("/sitemap.xml").get_data(as_text=True))
            self.assertNotIn('href="/thi-truong/lich-su"', self.client.get("/trang").get_data(as_text=True))
            curl = self.client.get("/thi-truong/lich-su", headers={"User-Agent": "curl/8.7.1"})
            self.assertIn("Chưa có dữ liệu", curl.get_data(as_text=True))
            run_sql(SCHEMA)  # Lần hai: bảng có nhưng chưa có dòng nào.

    def test_with_data(self):
        store(series(30))
        response = self.client.get("/thi-truong/lich-su", headers=self.BROWSER)
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("Khối ngoại ròng toàn thị trường", "Độ rộng thị trường", "Xoay vòng ngành",
                     "Mã khối ngoại gom và xả nhiều nhất 20 phiên", "Tuần qua bằng số", 'href="/thi-truong/FPT"',
                     'aria-current="page">20 phiên', "ls-svg ls-rong", "ls-svg ls-hep"):
            self.assertIn(text, html)
        self.assertNotIn("style=", html)
        self.assertNotIn(EM_DASH, html)
        self.assertEqual(html.count("<script"), self.client.get("/trang").get_data(as_text=True).count("<script"))
        wide = self.client.get("/thi-truong/lich-su?phien=60", headers=self.BROWSER).get_data(as_text=True)
        self.assertIn('aria-current="page">60 phiên', wide)
        self.assertIn("Mới lưu được 30 phiên", wide)

    def test_links_sitemap_text_and_curl(self):
        store(series(8))
        market = self.client.get("/thi-truong").get_data(as_text=True)
        self.assertIn('href="/thi-truong/lich-su"', market)
        self.assertIn("Đã lưu 8 phiên", market)
        self.assertIn("https://hoangphucle.com/thi-truong/lich-su<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertIn('href="/thi-truong/lich-su"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn('"/thi-truong/lich-su"', self.client.get("/lenh.json").get_data(as_text=True))
        text = self.client.get("/thi-truong/lich-su.txt").get_data(as_text=True)
        self.assertTrue(text.startswith("Tuần qua bằng số ("))
        self.assertIn("Khối ngoại bán ròng", text)
        curl = self.client.get("/thi-truong/lich-su", headers={"User-Agent": "curl/8.7.1"})
        self.assertEqual(curl.mimetype, "text/plain")
        body = curl.get_data(as_text=True)
        self.assertIn("Thị trường theo ngày (8 phiên)", body)
        self.assertIn("Gom nhiều nhất 8 phiên: FPT +400", body)

    def test_stock_page_route_still_works_for_codes(self):
        # /thi-truong/lich-su không bị trang từng mã nuốt mất (trang mã viết thường thì chuyển sang viết hoa).
        self.assertEqual(self.client.get("/thi-truong/lich-su").status_code, 200)
        self.assertEqual(self.client.get("/thi-truong/fpt").status_code, 301)


if __name__ == "__main__":
    unittest.main()
