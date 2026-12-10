"""Lịch sự kiện (/lich, lich.py): đọc sự kiện VNDirect, lịch vĩ mô nhập tay, trang, bản tin sáng. Không gọi mạng."""
import os
import re
import sqlite3
import unittest
from datetime import date
from unittest import mock

import co_phieu
import lich
from test_app import SiteTestCase, patch_site, run_sql, site
import viec_nen

TODAY = date(2026, 11, 16)

# Lấy từ câu trả lời thật của api-finfo.vndirect.com.vn/v4/events ngày 16/11/2026, bớt vài trường.
ROWS = [
    {"code": "VNM", "type": "DIVIDEND", "typeDesc": "Cổ tức bằng tiền", "note": "Trả cổ tức đợt 1/2026 (2500 đ/cp)",
     "dividend": 2500.0, "ratio": 25.0, "divPeriod": 1.0, "divYear": 2026.0, "effectiveDate": "2026-11-11",
     "expiredDate": "2026-11-26", "actualDate": "2026-11-26", "locale": "VN"},
    {"code": "GVR", "type": "meetingRight", "note": "ĐHĐCĐ bất thường năm 2026", "effectiveDate": "2026-11-26",
     "expiredDate": "2026-12-29", "locale": "VN"},
    {"code": "GVR", "type": "meetingRight", "note": "EGM 2026", "effectiveDate": "2026-11-26",
     "expiredDate": "2026-12-29", "locale": "EN_GB"},
    {"code": "GVR", "type": "MEETING", "note": "ĐHĐCĐ bất thường năm 2026", "effectiveDate": "2026-12-29",
     "expiredDate": "2026-12-29", "locale": "VN"},
    {"code": "FPT", "type": "KINDDIV", "note": "Tỷ lệ 100:10", "ratio": 10.0, "numberOfShares": 171432642.0,
     "effectiveDate": "2026-11-20", "expiredDate": "2026-11-23", "locale": "VN"},
    {"code": "FPT", "type": "updateListed", "note": "Số lượng 171,401,226 CP", "expiredDate": "2026-11-30", "locale": "VN"},
    {"code": "FPT", "type": "noticed", "note": "Nhắc nhở chậm báo cáo", "effectiveDate": "2026-11-18", "locale": "VN"},
    {"code": "SSI", "type": "ISSUE", "note": "Phát hành 359,985,557 cp cho CĐHH, giá 10000 đ/cp", "price": 10000.0,
     "ratio": 50.0, "effectiveDate": "2026-11-24", "expiredDate": "2027-01-12", "tradingStartDate": "2026-12-01",
     "tradingEndDate": "2026-12-20", "registerStartDate": "2026-12-01", "registerEndDate": "2026-12-28", "locale": "VN"},
    {"code": "E1VFVN30", "type": "LISTED", "note": "Số lượng -100,000 CP", "numberOfShares": -100000.0,
     "effectiveDate": "2026-11-19", "locale": "VN"},
    {"code": "HPG", "type": "POLL", "note": "V/v:Thông qua kế hoạch \u2014 năm 2027", "effectiveDate": "2026-11-17",
     "locale": "VN"},
    {"code": "TCB", "type": "DIVIDEND", "note": "Trả cổ tức (1000 đ/cp)", "dividend": 1000.0,
     "effectiveDate": "2027-03-01", "expiredDate": "2027-03-20", "locale": "VN"},
    {"code": "bad code", "type": "DIVIDEND", "effectiveDate": "2026-11-20", "locale": "VN"},
    {"code": "ACB", "type": "DIVIDEND", "effectiveDate": "không phải ngày", "locale": "VN"},
]


def events():
    return lich.parse_events({"data": ROWS})


class ParseTests(unittest.TestCase):
    def test_only_known_vietnamese_rows_with_dates(self):
        found = events()
        self.assertEqual([(event["code"], event["type"]) for event in found], [
            ("VNM", "DIVIDEND"), ("GVR", "meetingRight"), ("GVR", "MEETING"), ("FPT", "KINDDIV"), ("SSI", "ISSUE"),
            ("E1VFVN30", "LISTED"), ("HPG", "POLL"), ("TCB", "DIVIDEND"),
        ])
        self.assertIsNone(lich.parse_events({"loi": "x"}))
        self.assertIsNone(lich.parse_events([]))
        self.assertEqual(lich.parse_events({"data": []}), [])

    def test_entries_in_window_with_vietnamese_details(self):
        items = lich.entries(events(), TODAY, 60)
        by = {(item["code"], item["title"]): item for item in items}
        # Ngày GDKHQ của VNM đã qua, còn ngày trả tiền thì vẫn hiện.
        self.assertNotIn(("VNM", "Cổ tức tiền mặt"), by)
        paid = by[("VNM", "Trả cổ tức tiền mặt")]
        self.assertEqual((paid["day"], paid["role"]), (date(2026, 11, 26), "Ngày trả tiền"))
        self.assertEqual(paid["detail"], "2.500 đồng/cổ phiếu, đợt 1/2026")
        bonus = by[("FPT", "Cổ phiếu thưởng")]
        self.assertEqual(bonus["role"], "GDKHQ")
        self.assertEqual(bonus["detail"], "Có 100 cổ phiếu được nhận thêm 10 cổ phiếu. Ngày đăng ký cuối cùng 23/11/2026.")
        self.assertEqual(bonus["group"], "co-tuc")
        right = by[("GVR", "Chốt quyền dự đại hội cổ đông")]
        self.assertEqual(right["detail"], "Đại hội đồng cổ đông bất thường năm 2026. Họp ngày 29/12/2026.")
        self.assertEqual(by[("GVR", "Đại hội cổ đông")]["role"], "Ngày họp")
        issue = by[("SSI", "Quyền mua cổ phiếu phát hành thêm")]
        self.assertIn("Phát hành 359.985.557 cổ phiếu cho cổ đông hiện hữu, giá 10.000 đồng/cổ phiếu.", issue["detail"])
        self.assertIn("Đăng ký, nộp tiền mua 01/12/2026 đến 28/12/2026.", issue["detail"])
        self.assertEqual(by[("SSI", "Hạn cuối đăng ký mua cổ phiếu phát hành thêm")]["day"], date(2026, 12, 28))
        poll = by[("HPG", "Lấy ý kiến cổ đông bằng văn bản")]
        self.assertEqual(poll["detail"], "Về việc: Thông qua kế hoạch, năm 2027")
        # Chứng chỉ quỹ bị mua lại (số âm) và sự kiện quá 60 ngày thì không hiện.
        self.assertFalse(any(item["code"] in ("E1VFVN30", "TCB") for item in items))
        self.assertNotIn("\u2014", repr(items))
        only = lich.entries(events(), TODAY, 60, codes={"FPT"})
        self.assertEqual({item["code"] for item in only}, {"FPT"})


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(self.reset)
        self.reset()

    @staticmethod
    def reset():
        with co_phieu._lock:
            co_phieu._store.clear()
            co_phieu._busy.clear()
            co_phieu._spent.clear()

    def test_no_network_when_market_is_off(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "0"}), \
                mock.patch.object(co_phieu, "_get_json", side_effect=AssertionError("không được gọi mạng")):
            self.assertIsNone(lich.corporate(["FPT", "VNM"], TODAY))

    def test_one_request_for_all_codes_then_cached(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "1"}), \
                mock.patch.object(co_phieu, "_get_json", return_value={"data": ROWS}) as fetch:
            first = lich.corporate(["VNM", "FPT", "FPT", "khong-hop-le"], TODAY)
            second = lich.corporate(["FPT", "VNM"], TODAY)
        fetch.assert_called_once()
        url = fetch.call_args.args[0]
        self.assertTrue(url.startswith("https://api-finfo.vndirect.com.vn/v4/events?"))
        self.assertIn("q=code:FPT,VNM~locale:VN~effectiveDate:gte:2026-07-19~effectiveDate:lte:2027-01-30", url)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 8)
        self.assertEqual(lich.corporate([], TODAY), [])


class MacroTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);" + lich.SCHEMA)

    def test_seed_once_only_into_empty_table(self):
        self.assertEqual(lich.seed(self.db, "x"), len(lich.SEED))
        self.assertEqual(lich.seed(self.db, "x"), 0)
        self.db.execute("DELETE FROM macro_events")
        self.assertEqual(lich.seed(self.db, "x"), 0)  # Bạn xoá hết thì không tự gieo lại.
        other = sqlite3.connect(":memory:")
        other.executescript("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);" + lich.SCHEMA)
        other.execute("INSERT INTO macro_events (starts_on, title, created_at) VALUES ('2026-12-01', 'Có sẵn', 'x')")
        self.assertEqual(lich.seed(other, "x"), 0)

    def test_seed_dates_match_the_checked_sources(self):
        fomc = [(start, end) for start, end, title, *_ in lich.SEED if "FOMC" in title]
        self.assertEqual(fomc[0], ("2026-12-08", "2026-12-09"))
        self.assertEqual(len(fomc), 9)  # Kỳ cuối năm 2026 và tám kỳ năm 2027 trên trang của Fed.
        for start, end, title, note, source, link in lich.SEED:
            self.assertTrue(link.startswith("https://"))
            self.assertTrue(source)
            self.assertNotIn("\u2014", title + note + source)
            if "CPI" in title:
                self.assertEqual(start[-2:], "03")
            if end:
                self.assertLess(start, end)

    def test_check_event(self):
        good = {"starts_on": "2026-12-08", "ends_on": "2026-12-09", "title": " Fed  họp ", "note": "", "source": "Fed",
                "link": "https://www.federalreserve.gov/"}
        row, error = lich.check_event(good, TODAY)
        self.assertIsNone(error)
        self.assertEqual((row["title"], row["ends_on"]), ("Fed họp", "2026-12-09"))
        self.assertEqual(lich.check_event({**good, "ends_on": "2026-12-08"}, TODAY)[0]["ends_on"], "")
        for change, expected in (({"starts_on": "8/12"}, "Ngày bắt đầu chưa đúng"),
                                 ({"ends_on": "2026-12-01"}, "Ngày kết thúc"),
                                 ({"ends_on": "2027-01-30"}, "Ngày kết thúc"),
                                 ({"title": "  "}, "Thiếu tên"),
                                 ({"link": "javascript:alert(1)"}, "Link nguồn"),
                                 ({"starts_on": "2031-01-01"}, "ba năm tới"),
                                 ({"note": "x" * (lich.MACRO_NOTE_MAX + 1)}, "dài quá")):
            with self.subTest(change=change):
                row, error = lich.check_event({**good, **change}, TODAY)
                self.assertIsNone(row)
                self.assertIn(expected, error)

    def test_span_text(self):
        self.assertEqual(lich.span_text(date(2026, 12, 8), date(2026, 12, 9)), "8 đến 9/12")
        self.assertEqual(lich.span_text(date(2026, 11, 30), date(2026, 12, 1)), "30/11 đến 1/12")
        self.assertEqual(lich.span_text(date(2026, 12, 31), date(2027, 1, 1)), "31/12/2026 đến 01/01/2027")
        self.assertEqual(lich.span_text(date(2026, 12, 8), None), "")


class CalendarTests(unittest.TestCase):
    def macro(self):
        return [{"starts_on": "2026-11-15", "ends_on": "2026-11-17", "title": "Hội nghị đang diễn ra", "note": "",
                 "source": "", "link": ""},
                {"starts_on": "2026-11-26", "ends_on": "", "title": "Sự kiện vĩ mô", "note": "Ghi chú",
                 "source": "Nguồn", "link": "https://example.com"}]

    def test_groups_by_day_macro_first(self):
        groups = lich.calendar(lich.entries(events(), TODAY, 60), self.macro(), TODAY)
        self.assertEqual(groups[0]["day"], TODAY)  # Sự kiện nhiều ngày đang dở hiện ở hôm nay.
        self.assertEqual((groups[0]["relative"], groups[0]["today"]), ("Hôm nay", True))
        self.assertEqual(groups[1]["relative"], "Ngày mai")
        day = next(group for group in groups if group["day"] == date(2026, 11, 26))
        self.assertEqual([item["code"] for item in day["events"]], ["", "GVR", "VNM"])
        self.assertEqual(day["relative"], "Còn 10 ngày")
        self.assertEqual(day["weekday"], "Thứ Năm")
        weeks = lich.grid(groups, TODAY)
        self.assertTrue(all(len(week) == 7 for week in weeks))
        cells = [cell for week in weeks for cell in week]
        self.assertEqual(cells[0]["day"], TODAY)  # 16/11/2026 là thứ Hai.
        self.assertEqual(cells[0]["month"], "Th11")
        self.assertEqual(next(cell for cell in cells if cell["day"] == date(2026, 12, 1))["month"], "Th12")
        marked = next(cell for cell in cells if cell["day"] == date(2026, 11, 26))
        self.assertEqual((marked["count"], marked["groups"]), (3, ["vi-mo", "dai-hoi", "co-tuc"]))
        self.assertFalse(cells[-1]["in_range"] and cells[-1]["day"] > date(2027, 1, 15))

    def test_brief_lines(self):
        groups = lich.calendar(lich.entries(events(), TODAY, 7), [], TODAY)
        lines = lich.brief_lines(groups, True, "https://hoangphucle.com")
        self.assertEqual(lines[0], "Lịch 7 ngày tới:")
        self.assertIn("- T3 17/11: HPG: Lấy ý kiến cổ đông bằng văn bản", lines)
        self.assertIn("- T6 20/11: FPT: Cổ phiếu thưởng (GDKHQ), tỷ lệ 100:10", lines)
        short = lich.brief_lines(groups, True, "https://hoangphucle.com", limit=1)
        self.assertEqual(short[-1], f"- và {len(lines) - 2} sự kiện khác: https://hoangphucle.com/lich")
        self.assertEqual(lich.brief_lines([], False, "x"),
                         ["Lịch 7 ngày tới (chưa lấy được lịch doanh nghiệp từ VNDirect): không có sự kiện nào."])


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM macro_events")
        run_sql("DELETE FROM paper_trades")
        run_sql("DELETE FROM price_alerts")
        run_sql("DELETE FROM settings WHERE key = 'vn30_codes'")
        run_sql("INSERT INTO macro_events (starts_on, ends_on, title, note, source, link, created_at) VALUES "
                "('2026-12-08', '2026-12-09', 'Fed họp chính sách tiền tệ (FOMC)', 'Kỳ họp có SEP.', 'Fed', "
                "'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm', 'x')")
        for patcher in (patch_site("today_vn", return_value=TODAY),
                        mock.patch.object(lich, "corporate", side_effect=lambda codes, today: events())):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_page_lists_events_without_inline_code(self):
        response = self.client.get("/lich")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("Lịch sự kiện", "Fed họp chính sách tiền tệ (FOMC)", "8 đến 9/12", "Trả cổ tức tiền mặt",
                     "Ngày trả tiền", 'href="/thi-truong/GVR"', 'id="ngay-2026-11-26"', 'href="#ngay-2026-11-26"',
                     "Còn 10 ngày", "Nguồn: <a href=\"https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm\""):
            self.assertIn(text, html)
        self.assertNotIn("style=", html)
        self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
        self.assertNotIn("\u2014", html)
        self.assertNotIn("Chưa lấy được lịch doanh nghiệp", html)

    def test_alert_codes_only_for_the_owner(self):
        # HPG và SSI không thuộc VN30 mặc định: SSI có trong danh mục mô phỏng (công khai), HPG chỉ có trong báo giá.
        run_sql("INSERT INTO settings (key, value) VALUES ('vn30_codes', 'FPT VNM GVR')")
        run_sql("INSERT INTO paper_trades (traded_on, code, side, qty, price, created_at) "
                "VALUES ('2026-11-02', 'SSI', 'buy', 100, 30.5, 'x')")
        run_sql("INSERT INTO price_alerts (kind, symbol, op, threshold, created_at) VALUES ('stock', 'HPG', 'above', 30, 'x')")
        public = self.client.get("/lich").get_data(as_text=True)
        self.assertIn('href="/thi-truong/SSI"', public)
        self.assertNotIn("HPG", public)
        self.login()
        private = self.client.get("/lich").get_data(as_text=True)
        self.assertIn('href="/thi-truong/HPG"', private)
        self.assertIn("thấy cả các mã đặt báo giá", private)
        # Bản tin sáng (chỉ gửi riêng cho bạn) có cả mã báo giá.
        db = viec_nen.raw_db()
        try:
            brief = viec_nen.compose_brief(db, now=site.datetime(2026, 11, 16, 7, 0, tzinfo=site.TIMEZONE))
        finally:
            db.close()
        self.assertIn("Lịch 7 ngày tới:", brief)
        self.assertIn("- T3 17/11: HPG: Lấy ý kiến cổ đông bằng văn bản", brief)
        self.assertNotIn("FOMC", brief)  # 8/12 còn quá 7 ngày.

    def test_missing_vendor_data_is_said_plainly(self):
        with mock.patch.object(lich, "corporate", return_value=None):
            html = self.client.get("/lich").get_data(as_text=True)
        self.assertIn("Chưa lấy được lịch doanh nghiệp từ VNDirect", html)
        self.assertIn("Fed họp chính sách tiền tệ (FOMC)", html)

    def test_listed_in_sitemap_pages_palette_and_market(self):
        self.assertIn("https://hoangphucle.com/lich<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertIn('href="/lich"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn('"/lich"', self.client.get("/lenh.json").get_data(as_text=True))
        self.assertIn('href="/lich"', self.client.get("/thi-truong").get_data(as_text=True))


class AdminTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM macro_events")
        patcher = patch_site("today_vn", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_needs_login_and_csrf(self):
        self.assertEqual(self.client.get("/admin/lich-su-kien").status_code, 302)
        self.assertEqual(self.client.post("/admin/lich-su-kien", data={"title": "x"}).status_code, 400)
        self.login()
        self.assertEqual(self.client.post("/admin/lich-su-kien", data={"title": "x"}).status_code, 400)

    def test_add_edit_delete(self):
        self.login()
        response = self.admin_post("/admin/lich-su-kien", starts_on="2026-12-03", ends_on="", title="CPI tháng 11",
                                   note="Cục Thống kê công bố.", source="Cục Thống kê", link="https://www.nso.gov.vn/")
        self.assertEqual(response.status_code, 302)
        row = run_sql("SELECT id, title FROM macro_events")[0]
        self.assertEqual(row[1], "CPI tháng 11")
        admin_html = self.client.get("/admin/lich-su-kien").get_data(as_text=True)
        self.assertIn("Đã thêm: CPI tháng 11.", admin_html)
        self.assertNotIn("style=", admin_html)
        with mock.patch.object(lich, "corporate", return_value=[]):
            self.assertIn("CPI tháng 11", self.client.get("/lich").get_data(as_text=True))
        self.admin_post("/admin/lich-su-kien", id=str(row[0]), starts_on="2026-12-03", title="CPI tháng 11/2026",
                        source="Cục Thống kê", link="")
        self.assertEqual(run_sql("SELECT title, link FROM macro_events")[0], ("CPI tháng 11/2026", ""))
        bad = self.admin_post("/admin/lich-su-kien", starts_on="2026-12-03", title="X", link="ftp://x")
        self.assertEqual(bad.status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM macro_events")[0][0], 1)
        self.assertIn("Link nguồn", self.client.get("/admin/lich-su-kien").get_data(as_text=True))
        self.admin_post(f"/admin/lich-su-kien/{row[0]}/xoa")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM macro_events")[0][0], 0)
        self.assertIn('href="/admin/lich-su-kien"', self.client.get("/admin").get_data(as_text=True))
