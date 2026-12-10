"""Kiểm thử Bảng vĩ mô (/vi-mo): đọc số từ các nguồn, lấy lại theo hạn, số nhập tay, file từ agent."""
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import vi_mo
from test_app import SiteTestCase, run_sql, site

SBV_PAGE = """<html><script>var a = "1 Đô la Mỹ = 99 VND";</script><body>
<p>Ngân hàng Nhà nước Việt Nam công bố tỷ giá trung tâm của Đồng Việt Nam với Đô la Mỹ, áp dụng cho ngày 10/11/2026 như sau:</p>
<table><tr><td>Tỷ giá</td><td>1 Đô la Mỹ =</td><td>25.600 VND</td></tr></table>
<table><tr><td>1</td><td>USD</td><td>Đô la Mỹ</td><td>24.370,00</td><td>26.830,00</td></tr>
<tr><td>2</td><td>EUR</td><td>Đồng Euro</td><td>27.296,00</td><td>30.169,00</td></tr></table></body></html>"""
FED = json.dumps({"refRates": [{"effectiveDate": "2026-11-09", "type": "EFFR", "percentRate": 3.88,
                                "targetRateFrom": 3.75, "targetRateTo": 4.00}]})
UST = ('Date,"1 Mo","3 Mo","2 Yr","10 Yr","30 Yr"\n11/09/2026,4.04,4.24,4.56,4.88,5.26\n'
       "11/06/2026,4.02,4.19,4.51,4.86,5.26\nkhong phai ngay,1,2,3,4,5\n")
TODAY = date(2026, 11, 11)


class Parsers(unittest.TestCase):
    def test_sbv_page(self):
        self.assertEqual(vi_mo.parse_sbv(SBV_PAGE), {"central": 25600.0, "day": "2026-11-10", "buy": 24370.0, "sell": 26830.0})
        self.assertIsNone(vi_mo.parse_sbv("<html>Trang đang bảo trì</html>"))
        self.assertIsNone(vi_mo.parse_sbv(SBV_PAGE.replace("25.600", "2")))  # Số vô lý thì bỏ.

    def test_fed_and_treasury(self):
        self.assertEqual(vi_mo.parse_fed(FED), {"rate": 3.88, "day": "2026-11-09", "target_low": 3.75, "target_high": 4.0})
        found = vi_mo.parse_ust(UST)
        self.assertEqual((found["day"], found["rates"]["10 Yr"], found["changes"]["2 Yr"], found["changes"]["30 Yr"]),
                         ("2026-11-09", 4.88, 0.05, 0.0))
        self.assertIsNone(vi_mo.parse_ust("Date\n"))


class Refresh(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(vi_mo.SCHEMA)
        patcher = mock.patch.dict(os.environ, {"MARKET_ENABLED": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_due_sources_only_and_errors_keep_old_numbers(self):
        calls = []

        def good():
            calls.append("good")
            return {"close": 25524.0, "day": "2026-11-09", "percent": -0.29}

        def broken():
            calls.append("broken")
            raise TimeoutError

        sources = {"fx": (good, 1800), "sbv": (broken, 3 * 3600)}
        self.assertEqual(vi_mo.refresh(self.db, now=10_000_000, sources=sources), ["fx"])
        self.assertEqual(vi_mo.refresh(self.db, now=10_000_000 + 600, sources=sources), [])  # Chưa tới hạn, và nguồn lỗi chưa tới giờ thử lại.
        self.assertEqual(calls, ["good", "broken"])
        vi_mo.refresh(self.db, now=10_000_000 + vi_mo.RETRY_SECONDS + 1, sources=sources)
        self.assertEqual(calls, ["good", "broken", "broken"])
        sources["fx"] = (broken, 1800)
        vi_mo.refresh(self.db, now=10_000_000 + 4000, sources=sources)
        self.assertEqual(vi_mo.load_auto(self.db)["fx"]["close"], 25524.0)  # Lỗi thì giữ số cũ.

    def test_switched_off_in_tests_and_previews(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "0"}):
            self.assertEqual(vi_mo.refresh(self.db, sources={"fx": (lambda: 1 / 0, 1)}), [])


def fill_auto():
    run_sql("DELETE FROM macro_auto")
    data = {
        "sbv": {"central": 25600.0, "day": "2026-11-10", "buy": 24370.0, "sell": 26830.0},
        "fx": {"close": 25856.0, "day": "2026-11-10", "percent": 0.5},
        "fed": {"effr": {"rate": 3.88, "day": "2026-11-09", "target_low": 3.75, "target_high": 4.0},
                "sofr": {"rate": 3.9, "day": "2026-11-09"}},
        "ust": {"day": "2026-11-09", "rates": {"3 Mo": 4.24, "2 Yr": 4.56, "10 Yr": 4.88, "30 Yr": 5.26},
                "changes": {"3 Mo": 0.05, "2 Yr": 0.05, "10 Yr": -0.02, "30 Yr": 0.0}},
        "goods": {"GEN1ST_BRENT_OIL": {"close": 92.57, "day": "2026-10-20", "percent": -5.85}},
    }
    for name, value in data.items():
        run_sql("INSERT INTO macro_auto (name, data, fetched_at, tried_at) VALUES (?, ?, 1, 1)", name, json.dumps(value))


class MacroPage(SiteTestCase):
    def setUp(self):
        super().setUp()
        fill_auto()
        run_sql("DELETE FROM macro_manual")

    def test_view_computes_gap_spread_and_stale(self):
        db = sqlite3.connect(site.DB_PATH)
        sections = {section["key"]: section["rows"] for section in vi_mo.view(db, TODAY)}
        db.close()
        rows = {row["name"]: row for rows in sections.values() for row in rows}
        self.assertEqual(rows["Tỷ giá trung tâm"]["value"], "25.600 đ/USD")
        self.assertEqual(rows["Thị trường so với trung tâm"]["value"], "+1,00%")
        self.assertEqual(rows["Chênh lệch 10 năm trừ 2 năm"]["value"], "+0,32 điểm")
        self.assertEqual((rows["Trái phiếu Mỹ 10 năm"]["change"], rows["Trái phiếu Mỹ 10 năm"]["direction"]), ("-0,02 điểm", "giam"))
        self.assertTrue(rows["Dầu Brent"]["stale"])
        self.assertFalse(rows["SOFR"]["stale"])
        self.assertNotIn("viet-nam", sections)  # Chưa nhập tay số nào thì phần đó không hiện.

    def test_page_and_terminal_text(self):
        page = self.client.get("/vi-mo").get_data(as_text=True)
        for part in ("Bảng vĩ mô", "25.600 đ/USD", "3,75% đến 4,00%", "Dầu Brent"):
            self.assertIn(part, page)
        text = self.client.get("/vi-mo", headers={"User-Agent": "curl/8.7.1", "Accept": "*/*"})
        self.assertEqual(text.mimetype, "text/plain")
        self.assertIn("Tỷ giá trung tâm", text.get_data(as_text=True))

    def test_empty_board_still_renders(self):
        run_sql("DELETE FROM macro_auto")
        self.assertIn("Chưa lấy được số liệu", self.client.get("/vi-mo").get_data(as_text=True))

    def test_admin_enters_checks_and_removes_a_number(self):
        today = site.today_vn().isoformat()
        self.assertEqual(self.client.post("/admin/vi-mo", data={"csrf_token": self.token(), "key": "lnh_on", "value": "4,50%",
                                                                "as_of": today, "source": "Báo thử"}).status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM macro_manual")[0][0], 0)  # Chưa đăng nhập thì không ghi được.
        self.login()
        self.admin_post("/admin/vi-mo", key="lnh_on", value="4,50%", as_of=today, source="Báo thử", link="https://example.com/bai")
        self.admin_post("/admin/vi-mo", key="omo_ls", value="4,00%", as_of=today, source="")  # Thiếu nguồn.
        self.admin_post("/admin/vi-mo", key="khong-co", value="1", as_of=today, source="x")
        self.admin_post("/admin/vi-mo", key="cpi", value="3%", as_of=today, source="x", link="javascript:alert(1)")
        self.assertEqual(run_sql("SELECT key, value, link FROM macro_manual"), [("lnh_on", "4,50%", "https://example.com/bai")])
        page = self.client.get("/vi-mo").get_data(as_text=True)
        self.assertIn("Lãi suất liên ngân hàng qua đêm", page)
        self.assertIn("nhập tay", page)
        self.admin_post("/admin/vi-mo", key="lnh_on", value="", as_of=today, source="")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM macro_manual")[0][0], 0)


class AgentFeed(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.inbox = Path(self.root.name) / "phan-tich-cho"
        self.inbox.mkdir()
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(vi_mo.SCHEMA)

    def test_good_rows_saved_bad_rows_reported(self):
        self.assertIsNone(vi_mo.take_feed(self.inbox, self.db, TODAY, "x"))
        (self.inbox / "vi-mo.json").write_text(json.dumps({
            "lnh_on": {"value": "4,50%", "as_of": "2026-11-10", "source": "Thời báo Ngân hàng", "link": "https://example.com"},
            "omo_rong": {"value": "+12.000 tỷ đồng", "as_of": "2026-11-12", "source": "Ngày ở tương lai"},
            "la": {"value": "1", "as_of": "2026-11-10", "source": "x"},
            "cpi": "khong phai doi tuong",
        }), encoding="utf-8")
        saved, errors = vi_mo.take_feed(self.inbox, self.db, TODAY, "2026-11-11T00:00:00+00:00")
        self.assertEqual((saved, len(errors)), (1, 3))
        self.assertEqual(self.db.execute("SELECT key, value FROM macro_manual").fetchall(), [("lnh_on", "4,50%")])
        self.assertFalse((self.inbox / "vi-mo.json").exists())
        self.assertEqual(len(list((Path(self.root.name) / "phan-tich-loi").glob("vi-mo-*-loi.json"))), 1)

    def test_broken_file_does_not_crash(self):
        (self.inbox / "vi-mo.json").write_text("{khong phai json", encoding="utf-8")
        saved, errors = vi_mo.take_feed(self.inbox, self.db, TODAY, "x")
        self.assertEqual((saved, len(errors)), (0, 1))


if __name__ == "__main__":
    unittest.main()
