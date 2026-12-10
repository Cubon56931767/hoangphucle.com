"""Bốn phần thêm ngày 10/12/2026: mã theo dõi của khách, Bộ lọc cổ phiếu, mốc vĩ mô (sắp tới, vừa qua, file .ics)
và Nhận bài qua email. Không gọi VNDirect hay Resend thật."""
import os
import re
import sqlite3
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

import lich
import loc_co_phieu
import nhan_bai
from gio import TIMEZONE
from test_app import SiteTestCase, run_sql, site, token_from

ROOT = Path(__file__).resolve().parent.parent
MARKET = {"day": "2026-12-09", "flows": {}, "prices": {
    "FPT": {"floor": "HOSE", "pct": 1.2, "value": 1e11, "close": 98.5},
    "VNM": {"floor": "HOSE", "pct": -0.5, "value": 5e10, "close": 61.2},
    "HPG": {"floor": "HOSE", "pct": 0.0, "value": 9e10, "close": 27.35},
    "SHS": {"floor": "HNX", "pct": 2.0, "value": 3e10, "close": 15.1},
    "LOI": {"floor": "UPCOM", "pct": -1.0, "value": 1e8, "close": 5.0},
}}
RATIOS = {
    "FPT": {"cap": 9.0e13, "pe": 8.8, "pb": 2.1, "roe": 0.243, "yield": 0.038},
    "VNM": {"cap": 1.15e14, "pe": 10.1, "pb": 3.9, "roe": 0.311, "yield": 0.086},
    "HPG": {"cap": 1.66e14, "pe": 6.1, "pb": 1.1, "roe": 0.199, "yield": 0.023},
    "SHS": {"cap": 1.2e13, "pe": 14.0, "pb": 1.3, "roe": 0.09},
    "LOI": {"cap": 2e10, "pe": -3.0, "pb": 0.4, "roe": -0.1},
}


def screen(**args):
    return loc_co_phieu.view(MARKET, RATIOS, args, vn30=("FPT", "VNM", "HPG"))


class ScreenTests(unittest.TestCase):
    def test_parse_ratios_keeps_known_items_only(self):
        data = {"data": [{"code": "FPT", "itemCode": "51006", "value": 8.77}, {"code": "FPT", "itemCode": "52002", "value": 0.24},
                         {"code": "FPT", "itemCode": "99999", "value": 1}, {"code": "<x>", "itemCode": "51006", "value": 2},
                         {"code": "VNM", "itemCode": "51012", "value": "lạ"}, "rác"]}
        self.assertEqual(loc_co_phieu.parse_ratios(data), {"FPT": {"pe": 8.77, "roe": 0.24}})
        self.assertEqual(loc_co_phieu.parse_ratios(None), {})

    def test_typed_numbers_in_vietnamese_style(self):
        filters, *_ = loc_co_phieu.read_filters({"pb": "1,5", "von_hoa": "50.000", "roe": "15%", "pe": "12.5"})
        self.assertIn(("pb", "max", 1.5), filters)
        self.assertIn(("cap", "min", 50_000 * 1e9), filters)
        self.assertIn(("roe", "min", 0.15), filters)
        self.assertIn(("pe", "max", 12.5), filters)

    def test_bad_values_are_skipped_with_a_note(self):
        filters, floor, sort, order, errors, typed = loc_co_phieu.read_filters(
            {"pe": "abc", "roe": "1e9", "san": "<x>", "sap": "lạ", "co_tuc": "nan"})
        self.assertEqual(filters, [])
        self.assertEqual(len(errors), 3)
        self.assertEqual((floor, sort, order), ("HOSE", "von_hoa", "giam"))
        self.assertEqual(typed["pe"], "abc")

    def test_filters_floor_and_sort(self):
        page = screen(san="HOSE", pe="10", sap="pe", chieu="tang")
        self.assertEqual([row["code"] for row in page["rows"]], ["HPG", "FPT"])
        page = screen(san="", roe="20")
        self.assertEqual([row["code"] for row in page["rows"]], ["VNM", "FPT"])
        page = screen(san="VN30", sap="ma")
        self.assertEqual([row["code"] for row in page["rows"]], ["FPT", "HPG", "VNM"])

    def test_loss_makers_never_pass_pe_and_missing_values_fail_filters(self):
        self.assertNotIn("LOI", [row["code"] for row in screen(san="", pe="100")["rows"]])
        self.assertNotIn("SHS", [row["code"] for row in screen(san="", co_tuc="1")["rows"]])
        # Không lọc theo cổ tức thì mã thiếu số cổ tức vẫn hiện, xếp cuối khi xếp theo cổ tức.
        self.assertEqual(screen(san="", sap="co_tuc")["rows"][-1]["code"], "SHS")

    def test_numbers_are_written_vietnamese_style(self):
        row = next(row for row in screen(san="HOSE")["rows"] if row["code"] == "FPT")
        self.assertEqual((row["close"], row["pct"], row["roe"], row["cap"]), ("98,50", "+1,20%", "24,3%", "90.000"))
        self.assertEqual(row["direction"], "up")

    def test_not_ready_without_numbers(self):
        self.assertFalse(loc_co_phieu.view(None, None, {})["ready"])
        self.assertFalse(loc_co_phieu.view(MARKET, None, {})["ready"])

    def test_sort_link_flips_the_current_column(self):
        self.assertEqual(loc_co_phieu.sort_link({"sap": "pe", "chieu": "giam"}, "pe")["chieu"], "tang")
        self.assertEqual(loc_co_phieu.sort_link({"sap": "pe"}, "roe")["chieu"], "giam")
        self.assertEqual(loc_co_phieu.sort_link({}, "ma")["chieu"], "tang")
        self.assertNotIn("<x>", loc_co_phieu.sort_link({"san": "<x>"}, "pe").values())


class ScreenPageTests(SiteTestCase):
    def test_page_waits_for_numbers(self):
        html = self.client.get("/thi-truong/loc").get_data(as_text=True)
        self.assertIn("Máy chủ đang lấy chỉ số", html)
        self.assertNotIn("\u2014", html)

    def test_page_with_numbers(self):
        with mock.patch("co_phieu.market_raw", return_value=(MARKET, None)), \
                mock.patch("loc_co_phieu.ratios_soft", return_value=RATIOS):
            response = self.client.get("/thi-truong/loc?san=HOSE&pe=10&sap=pe&chieu=tang")
            plain = self.client.get("/thi-truong/loc")
        html = response.get_data(as_text=True)
        self.assertIn("2 mã khớp 1 điều kiện", html)
        self.assertLess(html.index(">HPG<"), html.index(">FPT<"))
        self.assertIn('data-theo-doi="HPG"', html)
        self.assertEqual(response.headers.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertIsNone(plain.headers.get("X-Robots-Tag"))
        self.assertNotIn(" style=", html)

    def test_market_page_links_screen_and_has_watchlist_box(self):
        html = self.client.get("/thi-truong").get_data(as_text=True)
        self.assertIn('href="/thi-truong/loc"', html)
        self.assertIn('id="theo-doi"', html)
        self.assertIn("theo-doi.js", html)


class WatchlistTests(SiteTestCase):
    def test_json_cleans_codes_and_reads_latest_session(self):
        with mock.patch("co_phieu.market_raw", return_value=(MARKET, None)):
            data = self.client.get("/thi-truong/theo-doi.json?ma=fpt,FPT,<b>,ZZZ,vnm").get_json()
        self.assertEqual([row["code"] for row in data["rows"]], ["FPT", "ZZZ", "VNM"])
        self.assertEqual(data["rows"][0]["close"], "98,50")
        self.assertEqual(data["rows"][0]["dir"], "up")
        self.assertEqual(data["rows"][1]["close"], "")
        self.assertEqual(data["day"], "09/12/2026")

    def test_at_most_twenty_codes(self):
        codes = ",".join(f"M{i:02d}" for i in range(40))
        self.assertEqual(len(self.client.get(f"/thi-truong/theo-doi.json?ma={codes}").get_json()["rows"]), 20)

    def test_stock_page_has_star_button(self):
        with mock.patch("co_phieu.company", return_value={"name": "FPT", "floor": "HOSE"}):
            html = self.client.get("/thi-truong/FPT").get_data(as_text=True)
        self.assertIn('data-theo-doi="FPT"', html)

    def test_script_stores_only_in_browser(self):
        script = (ROOT / "static" / "theo-doi.js").read_text(encoding="utf-8")
        self.assertIn("localStorage", script)
        self.assertNotIn("innerHTML", script)
        self.assertNotIn("\u2014", script)


class MacroTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.db = sqlite3.connect(site.DB_PATH)
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute("DELETE FROM macro_events")
        rows = [("2026-12-03", "", "Cục Thống kê công bố CPI tháng 11/2026", "Ghi chú; có, dấu", "Cục Thống kê", ""),
                ("2026-12-08", "2026-12-09", lich.FOMC, "", lich.FED, lich.FED_PAGE),
                ("2026-12-20", "", "Hội nghị khác", "", "", ""),
                ("2027-01-03", "", "Cục Thống kê công bố CPI tháng 12", "", "", "")]
        self.db.executemany("INSERT INTO macro_events (starts_on, ends_on, title, note, source, link, created_at) "
                            "VALUES (?, ?, ?, ?, ?, ?, 'x')", rows)
        self.db.commit()
        self.addCleanup(self.reseed)

    def reseed(self):
        run_sql("DELETE FROM macro_events")
        db = sqlite3.connect(site.DB_PATH)
        db.executemany("INSERT INTO macro_events (starts_on, ends_on, title, note, source, link, created_at) "
                       "VALUES (?, ?, ?, ?, ?, ?, 'x')", lich.SEED)
        db.commit()
        db.close()

    def test_upcoming_counts_down_and_includes_ongoing(self):
        found = lich.upcoming(self.db, date(2026, 12, 9))
        self.assertEqual([item["left"] for item in found], ["Đang diễn ra", "Còn 11 ngày", "Còn 25 ngày"])
        self.assertEqual(found[0]["when"], "8 đến 9/12")
        self.assertEqual(found[0]["topic"], "fomc")
        self.assertEqual(lich.upcoming(self.db, date(2026, 12, 19))[0]["left"], "Ngày mai")

    def test_recent_links_posts_on_the_same_topic(self):
        posts = [
            {"slug": "cap-nhat-fed", "title": "Cập nhật nhanh: Fed giữ lãi suất", "summary": "", "tags": [], "date": date(2026, 12, 10)},
            {"slug": "tuan", "title": "Phân tích tuần", "summary": "CPI tháng 11 xuống", "tags": [], "date": date(2026, 12, 6)},
            {"slug": "cu", "title": "Fed cũ", "summary": "", "tags": [], "date": date(2026, 11, 1)},
            {"slug": "khac", "title": "Vàng", "summary": "", "tags": ["vàng"], "date": date(2026, 12, 10)},
        ]
        found = lich.recent(self.db, date(2026, 12, 11), posts)
        self.assertEqual([item["topic"] for item in found], ["fomc", "cpi"])
        self.assertEqual([post["slug"] for post in found[0]["posts"]], ["cap-nhat-fed"])
        self.assertEqual([post["slug"] for post in found[1]["posts"]], ["tuan"])
        self.assertEqual(found[0]["ago"], "2 ngày trước")

    def test_ics_is_valid_and_escaped(self):
        text = lich.ics(self.db, date(2026, 12, 9), "https://hoangphucle.com", "20261209T000000Z")
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertEqual(text.count("BEGIN:VEVENT"), 4)
        self.assertIn("DTSTART;VALUE=DATE:20261208\r\nDTEND;VALUE=DATE:20261210", text)
        unfolded = text.replace("\r\n ", "")
        self.assertIn("Ghi chú\\; có\\, dấu", unfolded)
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75, line)
        self.assertNotIn("\u2014", text)

    def test_pages_show_the_new_parts(self):
        response = self.client.get("/lich/vi-mo.ics")
        self.assertEqual(response.mimetype, "text/calendar")
        self.assertIn("BEGIN:VEVENT", response.get_data(as_text=True))
        with mock.patch("trang.thi_truong.today_vn", return_value=date(2026, 12, 10)):
            lich_html = self.client.get("/lich").get_data(as_text=True)
            market_html = self.client.get("/thi-truong").get_data(as_text=True)
            macro_html = self.client.get("/vi-mo").get_data(as_text=True)
        self.assertIn("Mốc vĩ mô vừa qua", lich_html)
        self.assertIn("https://hoangphucle.com/lich/vi-mo.ics", lich_html)
        for html in (market_html, macro_html):
            self.assertIn("Mốc vĩ mô sắp tới", html)
            self.assertIn("Còn 10 ngày", html)


class MailCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM nhan_bai")
        run_sql("DELETE FROM settings WHERE key LIKE 'nhan_bai%'")
        patcher = mock.patch.dict(os.environ, {"NHAN_BAI_RESEND_KEY": "re_thu", "NHAN_BAI_GUI_TU": "Phúc <bai@hoangphucle.com>"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sent = []
        sender = mock.patch("nhan_bai.send", side_effect=lambda *args, **kw: self.sent.append(args))
        sender.start()
        self.addCleanup(sender.stop)
        thread = mock.patch("trang.nhan_bai.threading.Thread",
                            side_effect=lambda target, args, daemon: mock.Mock(start=lambda: target(*args)))
        thread.start()
        self.addCleanup(thread.stop)

    def subscribe(self, email="Lan@Example.com", **extra):
        data = {"csrf_token": self.token(), "email": email, **extra}
        return self.client.post("/nhan-bai", data=data)

    def token_of(self, email="lan@example.com"):
        return run_sql("SELECT token FROM nhan_bai WHERE email = ?", email)[0][0]


class MailFlowTests(MailCase):
    def test_off_without_keys(self):
        with mock.patch.dict(os.environ, {"NHAN_BAI_RESEND_KEY": ""}):
            self.assertIn("chưa mở", self.client.get("/nhan-bai").get_data(as_text=True))
            self.assertEqual(self.subscribe().status_code, 503)
            self.assertFalse(nhan_bai.enabled())
        self.assertEqual(self.sent, [])

    def test_subscribe_confirm_and_unsubscribe(self):
        response = self.subscribe()
        self.assertIn("bấm nút xác nhận", response.get_data(as_text=True))
        self.assertEqual(len(self.sent), 1)
        to, subject, body, text = self.sent[0][:4]
        token = self.token_of()
        self.assertEqual(to, "lan@example.com")
        self.assertIn(f"/nhan-bai/xac-nhan/{token}", body)
        # Mở link (GET) chưa xác nhận: máy quét link của hộp thư không tự đăng ký thay khách được.
        page = self.client.get(f"/nhan-bai/xac-nhan/{token}").get_data(as_text=True)
        self.assertEqual(run_sql("SELECT trang_thai FROM nhan_bai")[0][0], "cho")
        with mock.patch("trang.nhan_bai.send_owner") as owner:
            self.client.post(f"/nhan-bai/xac-nhan/{token}", data={"csrf_token": token_from(page)})
        owner.assert_called_once()
        self.assertEqual(run_sql("SELECT trang_thai FROM nhan_bai")[0][0], "co")
        # Nút "Huỷ đăng ký" của hộp thư: POST một chạm, không có phiên, không có mã CSRF.
        fresh = site.app.test_client()
        response = fresh.post(f"/nhan-bai/huy/{token}", data={"List-Unsubscribe": "One-Click"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(run_sql("SELECT trang_thai, email FROM nhan_bai")[0], ("huy", ""))
        self.assertIn("đã thôi nhận bài", self.client.get(f"/nhan-bai/huy/{token}").get_data(as_text=True))

    def test_unsubscribe_from_page_needs_csrf(self):
        self.subscribe()
        token = self.token_of()
        self.assertEqual(site.app.test_client().post(f"/nhan-bai/huy/{token}", data={}).status_code, 400)
        page = self.client.get(f"/nhan-bai/huy/{token}").get_data(as_text=True)
        self.client.post(f"/nhan-bai/huy/{token}", data={"csrf_token": token_from(page)})
        self.assertEqual(run_sql("SELECT trang_thai FROM nhan_bai")[0][0], "huy")

    def test_same_answer_and_no_second_mail_for_known_email(self):
        first = self.subscribe().get_data(as_text=True)
        second = self.subscribe(email="lan@example.com").get_data(as_text=True)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("bấm nút xác nhận", second)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM nhan_bai")[0][0], 1)
        self.assertIn("bấm nút xác nhận", first)

    def test_bad_email_honeypot_and_unknown_token(self):
        self.assertEqual(self.subscribe(email="khong-phai-email").status_code, 400)
        self.assertEqual(self.subscribe(email="bot@example.com", web="http://spam").status_code, 200)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM nhan_bai")[0][0], 0)
        self.assertEqual(self.client.get("/nhan-bai/xac-nhan/" + "x" * 32).status_code, 404)
        self.assertEqual(self.client.get("/nhan-bai/huy/ngan").status_code, 404)

    def test_rate_limited(self):
        for i in range(3):
            self.subscribe(email=f"a{i}@example.com")
        self.assertEqual(self.subscribe(email="a9@example.com").status_code, 429)

    def test_form_shows_on_analysis_page_only_when_on(self):
        self.assertIn('action="/nhan-bai"', self.client.get("/phan-tich").get_data(as_text=True))
        with mock.patch.dict(os.environ, {"NHAN_BAI_RESEND_KEY": ""}):
            self.assertNotIn('action="/nhan-bai"', self.client.get("/phan-tich").get_data(as_text=True))

    def test_admin_page(self):
        self.subscribe()
        self.login()
        html = self.client.get("/admin/nhan-bai").get_data(as_text=True)
        self.assertIn("lan@example.com", html)
        self.assertIn("chờ xác nhận", html)


def post(slug, day, title="Bài", lang="vi"):
    return {"slug": slug, "title": title, "summary": "Tóm tắt <b>đậm</b>", "date": day, "lang": lang,
            "kind_name": "Bài tuần", "minutes": 5}


class WeekTests(unittest.TestCase):
    SUNDAY_10 = datetime(2026, 12, 13, 10, 0, tzinfo=TIMEZONE).timestamp()

    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(nhan_bai.SCHEMA + "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);")
        for i, state in enumerate(("co", "co", "cho", "huy")):
            self.db.execute("INSERT INTO nhan_bai (email, token, trang_thai, tao_luc) VALUES (?, ?, ?, 'x')",
                            (f"n{i}@example.com" if state != "huy" else "", f"ma-bi-mat-{i:02d}-aaaaaaaaaaaa", state))
        self.posts = [post("moi", date(2026, 12, 12), "Bài mới & hay"), post("tuan", date(2026, 12, 13)),
                      post("cu", date(2026, 12, 6)), post("en", date(2026, 12, 12), lang="en")]
        self.sent = []

    def run_week(self, now=None, sender=None):
        return nhan_bai.run_week(self.db, self.posts, "https://hoangphucle.com", now or self.SUNDAY_10,
                                 sender=sender or (lambda *args: self.sent.append(args)), pause=0)

    def test_sends_once_to_confirmed_people(self):
        self.assertEqual(self.run_week(), 2)
        self.assertEqual(sorted(args[0] for args in self.sent), ["n0@example.com", "n1@example.com"])
        to, subject, body, text, headers = self.sent[0]
        self.assertEqual(subject, "2 bài phân tích tuần 7/12 đến 13/12/2026")
        self.assertIn("Bài mới &amp; hay", body)
        self.assertIn("&lt;b&gt;", body)
        self.assertNotIn("/phan-tich/cu", body)
        self.assertNotIn("/phan-tich/en", body)
        self.assertEqual(headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        self.assertIn("/nhan-bai/huy/ma-bi-mat-00", headers["List-Unsubscribe"])
        self.assertEqual(self.run_week(now=self.SUNDAY_10 + 3600), 0)

    def test_not_before_nine_and_not_on_empty_weeks(self):
        early = datetime(2026, 12, 13, 8, 0, tzinfo=TIMEZONE).timestamp()
        self.posts = [post("cu", date(2026, 12, 6))]
        self.assertEqual(self.run_week(now=early), 0)
        self.posts = [post("tuan", date(2026, 12, 13))]
        self.assertEqual(self.run_week(now=early), 0)  # Trước 9 giờ thì đợt gần nhất là tuần trước, không có bài.
        self.assertEqual(self.run_week(now=self.SUNDAY_10 + 4 * 86400), 0)  # Quá thứ Ba thì bỏ đợt đó.

    def test_stops_on_quota_and_resumes(self):
        def full(*args):
            raise nhan_bai.SendError("429", quota=True)

        self.assertEqual(self.run_week(sender=full), 0)
        self.assertEqual(self.run_week(), 2)

    def test_daily_limit(self):
        nhan_bai.note_sent(self.db, self.SUNDAY_10, nhan_bai.DAILY_LIMIT - 1)
        self.assertEqual(self.run_week(), 1)

    def test_this_sunday(self):
        monday = datetime(2026, 12, 14, 7, 0, tzinfo=TIMEZONE).timestamp()
        self.assertEqual(nhan_bai.this_sunday(monday), date(2026, 12, 13))
        self.assertEqual(nhan_bai.this_sunday(self.SUNDAY_10 - 3 * 3600), date(2026, 12, 6))

    def test_email_cleaning(self):
        self.assertEqual(nhan_bai.clean_email("  Lan@Example.COM "), "lan@example.com")
        for bad in ("", "lan", "lan@", "@a.com", "a@b", "a..b@c.com", "a@b.com\nBcc: x@y.com", "x" * 250 + "@a.com"):
            self.assertIsNone(nhan_bai.clean_email(bad), bad)


class SendTests(unittest.TestCase):
    def test_payload_and_errors(self):
        import json
        import urllib.error

        seen = []

        class Answer:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, *_):
                return b"{}"

        def opener(request, timeout, context):
            seen.append(request)
            return Answer()

        env = {"NHAN_BAI_RESEND_KEY": "re_khoa", "NHAN_BAI_GUI_TU": "bai@hoangphucle.com", "NHAN_BAI_TRA_LOI": ""}
        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen", opener):
            nhan_bai.send("lan@example.com", "Chủ đề", "<p>x</p>", "x", {"List-Unsubscribe": "<https://a/b>"})
        body = json.loads(seen[0].data)
        self.assertEqual(seen[0].full_url, "https://api.resend.com/emails")
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer re_khoa")
        self.assertEqual(body["from"], "Hoàng Phúc <bai@hoangphucle.com>")
        self.assertEqual(body["to"], ["lan@example.com"])
        self.assertNotIn("reply_to", body)

        def full(*args, **kw):
            raise urllib.error.HTTPError("u", 429, "x", {}, None)

        with mock.patch.dict(os.environ, env), mock.patch("urllib.request.urlopen", full):
            with self.assertRaises(nhan_bai.SendError) as caught:
                nhan_bai.send("lan@example.com", "a", "b", "c")
        self.assertTrue(caught.exception.quota)
        self.assertNotIn("lan@example.com", str(caught.exception))


class SourceTests(unittest.TestCase):
    def test_no_long_dash_in_new_files(self):
        for name in ("loc_co_phieu.py", "nhan_bai.py", "trang/nhan_bai.py", "templates/loc_co_phieu.html",
                     "templates/nhan_bai.html", "templates/_nhan_bai_form.html", "templates/admin_nhan_bai.html",
                     "templates/_moc_vi_mo.html", "frontend/styles/pages/thi-truong-them.css"):
            self.assertNotIn("\u2014", (ROOT / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
