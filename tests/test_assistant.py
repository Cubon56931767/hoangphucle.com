"""Kiểm tra bản tin buổi sáng, hồ sơ du học, /trangthai và cảnh báo ổ đĩa, thống kê lượt xem, chi tiêu."""
import re
import sqlite3
import threading
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

import bangtin
import tro_ly
from test_app import SiteTestCase, patch_site, run_sql, site
import dich_vu
import viec_nen

TABLES = ("expenses", "applications", "app_items", "page_views", "paper_trades", "settings", "messages",
          "private_messages", "meeting_requests", "library_files")
NOW = datetime(2026, 11, 2, 7, 0, tzinfo=tro_ly.TIMEZONE)


class Case(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.clear()

    def tearDown(self):
        self.clear()
        super().tearDown()

    def clear(self):
        for table in TABLES:
            run_sql(f"DELETE FROM {table}")

    def db(self):
        db = sqlite3.connect(site.DB_PATH, isolation_level=None)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return db

    def command(self, text, now=NOW):
        return bangtin.handle(self.db(), text, now=now, commands=viec_nen.owner_commands())


class AmountTests(unittest.TestCase):
    def test_amounts(self):
        for text, value in [("45k", 45_000), ("45K", 45_000), ("1,2tr", 1_200_000), ("1.5tr", 1_500_000),
                            ("2triệu", 2_000_000), ("150.000", 150_000), ("150000", 150_000), ("1.200k", 1_200_000),
                            ("3,5k", 3_500), ("1.200.000d", 1_200_000)]:
            with self.subTest(text=text):
                self.assertEqual(tro_ly.parse_amount(text), value)
        for text in ["0", "abc", "-5k", "", "99999999999999"]:
            with self.subTest(text=text):
                self.assertIsNone(tro_ly.parse_amount(text))

    def test_categories(self):
        self.assertEqual(tro_ly.guess_category("ăn trưa với bạn"), "Ăn uống")
        self.assertEqual(tro_ly.guess_category("Grab đi học"), "Đi lại")
        self.assertEqual(tro_ly.guess_category("mua sách tài chính"), "Học tập")
        self.assertEqual(tro_ly.guess_category("linh tinh"), "Khác")


class ExpenseTests(Case):
    def test_telegram_flow(self):
        reply = self.command("/chi 45k ăn trưa")
        self.assertIn("Đã ghi chi 45.000 đ (Ăn uống)", reply)
        self.command("/chi 1,2tr học phí IELTS")
        self.command("/thu 3tr lương thêm")
        self.assertIn("Cách dùng", self.command("/chi ăn trưa"))
        summary = self.command("/chitieu")
        self.assertIn("chi 1.245.000 đ, thu 3.000.000 đ", summary)
        self.assertIn("Học tập: 1.200.000 đ", summary)
        self.assertIn("Đã xoá khoản 3.000.000 đ", self.command("/xoachi"))
        self.assertEqual(run_sql("SELECT spent_on FROM expenses LIMIT 1"), [("2026-11-02",)])

    def test_telegram_updates_now_and_records_log(self):
        self.assertIn("chưa cập nhật", self.command("/dangdoc"))
        self.assertIn("Đã cập nhật Đang đọc: Tâm lý học tiền bạc", self.command("/dangdoc Tâm lý học tiền bạc"))
        self.assertIn("Đã cập nhật Đang làm: Chuẩn bị hồ sơ MSc", self.command("/danglam Chuẩn bị hồ sơ MSc"))
        self.assertIn("Đã cập nhật Đang đọc: Nhà đầu tư thông minh", self.command("/dangdoc Nhà đầu tư thông minh"))
        html = self.client.get("/dang-dien-ra").get_data(as_text=True)
        self.assertIn("Nhà đầu tư thông minh", html)
        self.assertIn("Chuẩn bị hồ sơ MSc", html)
        self.assertIn("Trước đó", html)
        self.assertIn("Tâm lý học tiền bạc", html)

    def test_admin_page(self):
        self.login()
        self.admin_post("/admin/chi-tieu", kind="chi", amount="50k", note="cà phê", day=site.today_vn().isoformat())
        self.admin_post("/admin/chi-tieu", kind="chi", amount="0", note="sai", day=site.today_vn().isoformat())
        self.admin_post("/admin/chi-tieu", kind="chi", amount="10k", day="2099-01-01")
        self.assertEqual(run_sql("SELECT amount, category FROM expenses"), [(50_000, "Ăn uống")])
        html = self.client.get("/admin/chi-tieu").get_data(as_text=True)
        self.assertIn("50.000 đ", html)
        self.assertNotIn("style=", html)
        self.assertIn("2026", self.client.get("/admin/chi-tieu?thang=2026-01").get_data(as_text=True))
        self.assertEqual(self.client.get("/admin/chi-tieu?thang=abc").status_code, 200)

    def test_private(self):
        self.assertEqual(self.client.get("/admin/chi-tieu").status_code, 302)
        self.assertEqual(self.client.get("/admin/du-hoc").status_code, 302)
        self.assertEqual(self.client.get("/admin/thong-ke").status_code, 302)


class ApplicationTests(Case):
    def add(self, school, deadline, status="chuan-bi"):
        run_sql("INSERT INTO applications (school, program, deadline, status, created_at) VALUES (?, 'MSc Finance', ?, ?, 'x')",
                school, deadline, status)
        return run_sql("SELECT MAX(id) FROM applications")[0][0]

    def test_reminders_only_on_milestones(self):
        today = date(2026, 11, 2)
        first = self.add("Trường A", "2026-11-09")
        self.add("Trường B", "2026-11-06")  # Còn 4 ngày: không phải mốc nhắc.
        self.add("Trường C", "2026-11-03")
        self.add("Trường D", "2026-11-09", status="da-nop")
        run_sql("INSERT INTO app_items (app_id, text, done) VALUES (?, 'Thư giới thiệu', 0)", first)
        lines = tro_ly.reminders(self.db(), today)
        self.assertEqual(len(lines), 2)
        self.assertIn("Trường A (MSc Finance): hạn 09/11, còn 7 ngày, thiếu 1 giấy tờ", lines[1])
        self.assertIn("Trường C", lines[0])
        self.assertIn("Trường D (MSc Finance): Đã nộp", self.command("/hoso"))

    def test_admin_flow(self):
        self.login()
        self.admin_post("/admin/du-hoc", school="Trường thử", program="MSc Finance", deadline="2027-01-15",
                        status="chuan-bi", link="https://example.ac.uk")
        self.admin_post("/admin/du-hoc", school="", status="chuan-bi")
        self.admin_post("/admin/du-hoc", school="X", status="la")
        self.admin_post("/admin/du-hoc", school="X", status="chuan-bi", link="javascript:alert(1)")
        app_id = run_sql("SELECT id FROM applications")[0][0]
        self.assertEqual(run_sql("SELECT COUNT(*) FROM applications")[0][0], 1)
        self.admin_post(f"/admin/du-hoc/{app_id}/giay-to", doi="them", text="Bảng điểm")
        item = run_sql("SELECT id FROM app_items")[0][0]
        self.admin_post(f"/admin/du-hoc/{app_id}/giay-to", doi="xong", item_id=str(item))
        self.assertEqual(run_sql("SELECT done FROM app_items")[0][0], 1)
        html = self.client.get("/admin/du-hoc").get_data(as_text=True)
        self.assertIn("Bảng điểm", html)
        self.assertIn("is-done", html)
        self.admin_post("/admin/du-hoc", app_id=str(app_id), school="Trường thử", status="da-nop")
        self.assertEqual(run_sql("SELECT status FROM applications")[0][0], "da-nop")
        self.admin_post(f"/admin/du-hoc/{app_id}/xoa")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM app_items")[0][0], 0)

    def test_public_page_shows_only_results(self):
        self.assertIn("chưa cập nhật", self.client.get("/du-hoc").get_data(as_text=True))
        self.login()
        self.admin_post("/admin/du-hoc", school="Leeds", program="MSc Economics and Finance", status="offer-dk",
                        scholarship="£6.000", note="Cọc £2.000, bí mật", hien="1")
        self.admin_post("/admin/du-hoc", school="King's College London", program="MSc Finance", status="bo-sung",
                        deadline="2027-01-15", hien="1")
        self.admin_post("/admin/du-hoc", school="Trường đang soạn", status="chuan-bi", hien="1")
        self.admin_post("/admin/du-hoc", school="Trường ẩn", status="da-nop")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM applications")[0][0], 4)
        html = self.client.get("/du-hoc").get_data(as_text=True)
        self.assertIn("Leeds", html)
        self.assertIn("Offer có điều kiện", html)
        self.assertIn("Học bổng: £6.000", html)
        self.assertIn("King&#39;s College London", html)
        self.assertIn("Đang xét", html)
        self.assertIn("2 hồ sơ đã nộp · 1 offer · 1 đang chờ kết quả", html)
        # Ghi chú riêng, hạn nộp, hồ sơ còn chuẩn bị và trường đã tắt hiện không được lộ ra.
        for secret in ("bí mật", "Trường đang soạn", "Trường ẩn", "15/01", "2027-01-15"):
            self.assertNotIn(secret, html)
        self.assertLess(html.index("Leeds"), html.index("King"))
        self.assertIn('href="/du-hoc"', self.client.get("/cv").get_data(as_text=True))
        self.assertIn("/du-hoc", self.client.get("/sitemap.xml").get_data(as_text=True))


class BriefAndStatusTests(Case):
    def test_brief_without_prices_is_honest(self):
        text = viec_nen.compose_brief(self.db(), now=NOW)
        self.assertIn("Bản tin sáng Thứ Hai 02/11/2026", text)
        self.assertIn("VN30: chưa có số.", text)
        self.assertIn("Vàng: chưa có số.", text)

    def test_brief_with_data(self):
        run_sql("INSERT INTO applications (school, program, deadline, status, created_at) "
                "VALUES ('Trường A', 'MSc', '2026-11-10', 'chuan-bi', 'x')")
        run_sql("INSERT INTO expenses (spent_on, amount, kind, category, created_at) VALUES ('2026-11-01', 80000, 'chi', 'Khác', 'x')")
        index = {"data": {"value": "1.850,12", "change": "+0,85%", "date": "31/10/2026"}}
        news = [{"title": "Tin thử", "source": "Nguồn"}]
        with mock.patch.object(dich_vu.price_board.index, "current", return_value=index), \
                patch_site("load_reading", return_value=(news, None)):
            text = viec_nen.compose_brief(self.db(), now=NOW)
        self.assertIn("VN30: 1.850,12 (+0,85%)", text)
        self.assertIn("Trường A (MSc): hạn 10/11, còn 8 ngày", text)
        self.assertIn("Chi tiêu hôm qua 80.000 đ", text)
        self.assertIn("- Tin thử (Nguồn)", text)
        self.assertIn("Bản tin sáng", self.command("/bantin"))

    def test_status_command(self):
        run_sql("INSERT INTO settings (key, value) VALUES ('backup_last', 'Sao lưu xong lúc 02:30')")
        text = self.command("/trangthai")
        self.assertIn("ổ đĩa đã dùng", text)
        self.assertIn("Sao lưu xong lúc 02:30", text)
        self.assertIn("Lời nhắn chờ duyệt: 0", text)

    def test_disk_warning_once_a_day(self):
        sent = []
        with mock.patch.object(site.server_status, "snapshot", return_value={"disk": 95}), \
                patch_site("telegram_send", side_effect=sent.append), \
                mock.patch.object(dich_vu.telegram_client, "enabled", True):
            self.assertTrue(viec_nen.check_disk(NOW))
            self.assertFalse(viec_nen.check_disk(NOW))
            self.assertTrue(viec_nen.check_disk(NOW + timedelta(days=1)))
        self.assertIn("95%", sent[0])
        with mock.patch.object(site.server_status, "snapshot", return_value={"disk": 50}):
            self.assertFalse(viec_nen.check_disk(NOW + timedelta(days=2)))

    def test_morning_loop_sends_once(self):
        stop = threading.Event()
        sent = []

        def send(text):
            sent.append(text)
            stop.set()

        prepared = []
        with mock.patch.object(tro_ly, "next_time", return_value=datetime.now(tro_ly.TIMEZONE) + timedelta(seconds=0.2)):
            tro_ly.morning_loop(send, lambda: "Bản tin thử", lambda: prepared.append(1), stop)
        self.assertEqual(sent, ["Bản tin thử"])
        self.assertEqual(prepared, [1])

    def test_serve_starts_morning_loop(self):
        source = (site.BASE_DIR / "serve.py").read_text(encoding="utf-8")
        self.assertIn("threading.Thread(target=morning_loop, daemon=True).start()", source)


class ViewStatsTests(Case):
    BROWSER = {"User-Agent": "Mozilla/5.0 (iPhone) Safari/605", "Accept": "text/html"}

    def test_counts_pages_not_bots_or_admin(self):
        self.seen("/", headers=self.BROWSER)
        self.seen("/", headers=self.BROWSER)
        self.seen("/vuon", headers=self.BROWSER)
        self.client.get("/", headers={"User-Agent": "Googlebot/2.1"})
        self.client.get("/", headers={"User-Agent": "curl/8.7.1"})
        self.client.get("/khong-co", headers=self.BROWSER)
        self.client.get("/static/style.css", headers=self.BROWSER)
        self.client.get("/bang-tin.json", headers=self.BROWSER)
        rows = dict(run_sql("SELECT path, views FROM page_views"))
        self.assertEqual(rows, {"/": 2, "/vuon": 1})
        self.login()
        self.client.get("/", headers=self.BROWSER)
        self.assertEqual(dict(run_sql("SELECT path, views FROM page_views"))["/"], 2)
        html = self.client.get("/admin/thong-ke").get_data(as_text=True)
        self.assertIn("<rect class=\"stat-bar\"", html)
        self.assertIn(">3<", html)
        self.assertNotIn("style=", html)

    def test_nothing_personal_is_stored(self):
        columns = [row[1] for row in run_sql("PRAGMA table_info(page_views)")]
        self.assertEqual(columns, ["day", "path", "views"])
        self.client.get("/", headers=self.BROWSER)
        self.assertNotIn("Set-Cookie", self.client.get("/", headers=self.BROWSER).headers)

    def test_old_views_are_purged(self):
        run_sql("INSERT INTO page_views (day, path, views) VALUES ('2020-01-01', '/', 5)")
        viec_nen.purge_old_views()
        self.assertEqual(run_sql("SELECT COUNT(*) FROM page_views")[0][0], 0)


if __name__ == "__main__":
    unittest.main()
