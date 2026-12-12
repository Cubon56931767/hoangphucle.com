"""Kiểm tra sao lưu tự động, đăng bài từ Telegram, biểu đồ danh mục, đặt lịch gặp và bản tiếng Anh."""
import re
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import bangtin
import prices
import sao_luu
from test_app import SiteTestCase, patch_site, run_sql, site
import trang.thi_truong
import viec_nen

TABLES = ("til", "picks", "paper_trades", "portfolio_daily", "meeting_slots", "meeting_requests", "cv_entries",
          "papers", "settings", "contact_links", "attempts")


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


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=site.BASE_DIR / "tmp"))
        self.db_path = self.tmp / "data" / "site.db"
        self.db_path.parent.mkdir()
        db = sqlite3.connect(self.db_path)
        db.execute("CREATE TABLE t (x)")
        db.execute("INSERT INTO t VALUES ('giữ lại')")
        db.commit()
        db.close()
        self.library = self.tmp / "data" / "thu-vien"
        self.library.mkdir()
        (self.library / ("a" * 32)).write_bytes(b"%PDF-1")
        self.target = self.tmp / "sao-luu"

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_backup_database_and_library(self):
        message = sao_luu.run(self.db_path, self.library, self.target, now=datetime(2026, 11, 1, 2, 30))
        self.assertIn("1 file Thư viện mới", message)
        copy = self.target / "site-20261101-0230.db"
        self.assertEqual(sqlite3.connect(copy).execute("SELECT x FROM t").fetchone()[0], "giữ lại")
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.target / "thu-vien" / ("a" * 32)).read_bytes(), b"%PDF-1")
        # Lần sau không chép lại file cũ.
        self.assertIn("0 file", sao_luu.run(self.db_path, self.library, self.target, now=datetime(2026, 11, 2, 2, 30)))

    def test_keeps_three_days_of_copies_then_one_a_day(self):
        start = datetime(2026, 11, 1, 0, 30)
        for step in range(48):  # 4 ngày, 2 tiếng một bản.
            last = start + timedelta(hours=sao_luu.INTERVAL_HOURS * step)
            sao_luu.run(self.db_path, self.library, self.target, now=last)
        times = sorted(sao_luu.copy_times(self.target))
        self.assertEqual(max(times), last)
        # 3 ngày gần nhất đủ 37 bản; ngày 1/11 chỉ còn bản muộn nhất trước mốc 3 ngày.
        self.assertEqual(times[1], last - timedelta(days=sao_luu.KEEP_DAYS))
        self.assertEqual(times[0], datetime(2026, 11, 1, 20, 30))
        self.assertEqual(len(times), 38)

    def test_daily_copies_kept_thirty_days(self):
        self.target.mkdir()
        last = datetime(2026, 12, 20, 10, 30)
        for days in range(1, 41):  # Bản cũ có sẵn: 40 ngày, mỗi ngày hai bản.
            for hour in (8, 20):
                made = (last - timedelta(days=days)).replace(hour=hour)
                (self.target / f"site-{made:%Y%m%d-%H%M}.db").write_bytes(b"cu")
        sao_luu.run(self.db_path, self.library, self.target, now=last)
        times = sorted(sao_luu.copy_times(self.target))
        # Ngày nằm vắt qua mốc 3 ngày giữ bản muộn nhất trước mốc, nên chỉ xét các ngày cũ hẳn.
        old = [made for made in times if made.date() < (last - timedelta(days=sao_luu.KEEP_DAYS)).date()]
        self.assertEqual(len({made.date() for made in old}), len(old))  # Mỗi ngày cũ chỉ một bản.
        self.assertTrue(all(made.hour == 20 for made in old))  # Bản muộn nhất trong ngày.
        self.assertGreater(min(times), last - timedelta(days=sao_luu.KEEP_DAILY_DAYS))
        self.assertEqual(len(old), 27)

    def test_only_removes_its_own_old_copies(self):
        self.target.mkdir()
        other = self.target / "site-truoc-nang-cap.db"
        other.write_bytes(b"giu")
        sao_luu.run(self.db_path, self.library, self.target, now=datetime(2026, 11, 1, 0, 30))
        # Máy tắt lâu: bản cũ chỉ bị xoá khi đã chép xong bản mới.
        sao_luu.run(self.db_path, self.library, self.target, now=datetime(2026, 12, 1, 0, 30))
        self.assertEqual([made.month for made in sao_luu.copy_times(self.target)], [12])
        self.assertTrue(other.exists())

    def test_leftover_from_power_cut_is_cleaned(self):
        self.target.mkdir()
        leftover = self.target / "site-20261101-0030.dang-chep"
        leftover.write_bytes(b"do dang")
        sao_luu.run(self.db_path, self.library, self.target, now=datetime(2026, 11, 1, 2, 30))
        self.assertFalse(leftover.exists())

    def test_catch_up_after_power_cut(self):
        now = datetime(2026, 11, 1, 12, 0)
        self.assertTrue(sao_luu.backup_is_due(self.target, now))
        sao_luu.run(self.db_path, self.library, self.target, now=now)
        self.assertFalse(sao_luu.backup_is_due(self.target, now + timedelta(hours=1)))
        self.assertTrue(sao_luu.backup_is_due(self.target, now + timedelta(hours=sao_luu.INTERVAL_HOURS)))

    def test_deleted_library_files_kept_for_a_while(self):
        sao_luu.run(self.db_path, self.library, self.target, now=datetime(2026, 11, 1, 2, 30))
        (self.library / ("a" * 32)).unlink()
        sao_luu.run(self.db_path, self.library, self.target, now=datetime(2026, 11, 2, 2, 30))
        kept = self.target / "thu-vien" / ("a" * 32)
        self.assertTrue(kept.exists())
        marker = kept.with_name(kept.name + ".da-xoa")
        import os
        old = (datetime.now() - timedelta(days=sao_luu.KEEP_REMOVED_DAYS + 1)).timestamp()
        os.utime(marker, (old, old))
        sao_luu.run(self.db_path, self.library, self.target)
        self.assertFalse(kept.exists())

    def test_refuses_data_folder_as_target(self):
        with self.assertRaises(sao_luu.BackupError):
            sao_luu.run(self.db_path, self.library, self.db_path.parent)

    def test_new_target_is_backed_up_right_away(self):
        stop = threading.Event()
        records = []

        def record(message):
            records.append(message)
            stop.set()

        sao_luu.loop(self.db_path, self.library, self.target, record, records.append, stop=stop)
        self.assertIn("Sao lưu xong", records[0])
        self.assertEqual(len(sao_luu.copy_times(self.target)), 1)

    def test_recent_backup_waits_for_the_next_slot(self):
        sao_luu.run(self.db_path, self.library, self.target, now=datetime.now(sao_luu.TIMEZONE))
        stop = mock.Mock()
        stop.is_set.return_value = False
        stop.wait.return_value = True  # Dừng ngay khi bắt đầu chờ tới mốc kế tiếp.
        with mock.patch("sao_luu.run") as run:
            sao_luu.loop(self.db_path, self.library, self.target, mock.Mock(), mock.Mock(), stop=stop)
        run.assert_not_called()
        stop.wait.assert_called_once()

    def test_stuck_target_is_reported(self):
        # macOS giữ lệnh mở thư mục iCloud để chờ người bấm cho phép: phải báo, không được im lặng.
        release = threading.Event()
        stop = threading.Event()
        records, alerts = [], []

        def stuck(_target, _now):
            release.wait(5)
            return False

        def alert(text):
            alerts.append(text)
            release.set()
            stop.set()

        with mock.patch("sao_luu.HANG_SECONDS", 0.05), mock.patch("sao_luu.backup_is_due", side_effect=stuck):
            sao_luu.loop(self.db_path, self.library, self.target, records.append, alert, stop=stop)
        self.assertIn("treo", alerts[0])
        self.assertIn("LỖI", records[0])

    def test_next_run_is_every_two_hours(self):
        tz = sao_luu.TIMEZONE
        for now, expected in (
            (datetime(2026, 11, 1, 1, 0, tzinfo=tz), datetime(2026, 11, 1, 2, 30, tzinfo=tz)),
            (datetime(2026, 11, 1, 2, 30, tzinfo=tz), datetime(2026, 11, 1, 4, 30, tzinfo=tz)),
            (datetime(2026, 11, 1, 3, 0, tzinfo=tz), datetime(2026, 11, 1, 4, 30, tzinfo=tz)),
            (datetime(2026, 11, 1, 23, 0, tzinfo=tz), datetime(2026, 11, 2, 0, 30, tzinfo=tz)),
        ):
            with self.subTest(now=now):
                self.assertEqual(sao_luu.next_run(now), expected)

    def test_serve_starts_backup(self):
        source = (site.BASE_DIR / "serve.py").read_text(encoding="utf-8")
        self.assertIn("threading.Thread(target=backup_loop, daemon=True).start()", source)


class TelegramPostingTests(Case):
    def test_title_falls_back_to_domain(self):
        with mock.patch("garden.fetch", side_effect=__import__("garden").FetchError("Link trỏ vào mạng nội bộ")):
            self.assertEqual(bangtin.page_title_of("https://www.example.com/a"), ("example.com", "example.com"))


class ChartTests(Case):
    def add_trade(self):
        run_sql("INSERT INTO paper_trades (traded_on, code, side, qty, price, created_at) "
                "VALUES ('2026-10-01', 'FPT', 'buy', 100, 100, 'x')")

    def board(self, price=110.0, index="1.850,12"):
        board = prices.Board(enabled=False)
        board.quotes = lambda: {"FPT": {"price": price, "ref": price, "matched": True, "state": "up"}} if price else {}
        board.index.current = lambda: {"data": {"value": index}} if index else None
        return board

    def test_records_once_after_close(self):
        self.add_trade()
        friday_close = datetime(2026, 10, 30, 15, 10, tzinfo=site.TIMEZONE)
        self.assertFalse(viec_nen.record_portfolio_day(datetime(2026, 10, 30, 14, 0, tzinfo=site.TIMEZONE), self.board()))
        self.assertFalse(viec_nen.record_portfolio_day(datetime(2026, 10, 31, 16, 0, tzinfo=site.TIMEZONE), self.board()))
        self.assertFalse(viec_nen.record_portfolio_day(friday_close, self.board(price=None)))
        self.assertTrue(viec_nen.record_portfolio_day(friday_close, self.board()))
        self.assertFalse(viec_nen.record_portfolio_day(friday_close, self.board()))
        day, total, vn30 = run_sql("SELECT day, total, vn30 FROM portfolio_daily")[0]
        self.assertEqual((day, vn30), ("2026-10-30", 1850.12))
        self.assertAlmostEqual(total, 100_000_000 - 10_000_000 * 1.0015 + 11_000_000)

    def test_chart(self):
        self.assertIsNone(trang.thi_truong.portfolio_chart([{"day": "2026-10-30", "total": 1, "vn30": 1}]))
        rows = [{"day": "2026-10-29", "total": 100.0, "vn30": 1000.0}, {"day": "2026-10-30", "total": 110.0, "vn30": 990.0}]
        chart = trang.thi_truong.portfolio_chart(rows)
        self.assertAlmostEqual(chart["mine_end"], 10.0)
        self.assertAlmostEqual(chart["market_end"], -1.0)
        self.assertEqual(len(chart["mine"].split()), 2)
        self.add_trade()
        for row in rows:
            run_sql("INSERT INTO portfolio_daily (day, total, vn30) VALUES (?, ?, ?)", row["day"], row["total"], row["vn30"])
        html = self.client.get("/danh-muc").get_data(as_text=True)
        self.assertIn('<polyline class="pf-line-mine"', html)
        self.assertIn("+10,00%", html)
        self.assertNotIn("style=", html)


class MeetingTests(Case):
    """Khách tự chọn ngày giờ trên tờ lịch, bạn duyệt qua Telegram (nút bấm hoặc lệnh)."""

    def when(self, days=3, time="19:00"):
        return (datetime.now(site.TIMEZONE) + timedelta(days=days)).date().isoformat(), time

    def book(self, days=3, time="19:00", minutes="30", ip="198.51.100.30", **extra):
        day, time = self.when(days, time)
        data = {"csrf_token": self.token("/so-luu-but"), "day": day, "time": time, "minutes": minutes,
                "name": "Lan", "contact": "lan@example.com", "topic": "Hỏi về du học", **extra}
        return self.client.post("/hen", data=data, headers={"CF-Connecting-IP": ip})

    def test_calendar_page(self):
        html = self.client.get("/hen").get_data(as_text=True)
        day, _ = self.when(3)
        self.assertIn(f'name="day" value="{day}"', html)
        self.assertIn("<option>19:00</option>", html)
        self.assertNotIn("style=", html)
        self.assertNotIn("chưa có khung giờ trống", html)

    def test_booking_flow_with_telegram_buttons(self):
        with patch_site("send_owner") as notify:
            response = self.book()
        self.assertEqual(response.status_code, 302)
        token = response.headers["Location"].rsplit("/", 1)[1]
        text = notify.call_args.args[0]
        buttons = notify.call_args.kwargs["buttons"]
        self.assertIn("19:00 đến 19:30", text)
        # Có tên và nội dung để duyệt ngay trên Telegram, nhưng không có cách liên lạc của khách.
        self.assertIn("Lan", text)
        self.assertIn("du học", text)
        self.assertNotIn("lan@example.com", text)
        request_id = run_sql("SELECT id FROM meeting_requests")[0][0]
        self.assertEqual(buttons, [("Nhận", f"hen:nhan:{request_id}"), ("Từ chối", f"hen:tuchoi:{request_id}")])
        status = self.client.get(f"/hen/{token}")
        self.assertIn("đang chờ mình xác nhận", status.get_data(as_text=True))
        self.assertIn("noindex", status.headers["X-Robots-Tag"])
        # Bấm nút "Nhận" trên Telegram.
        calls = []
        query = {"id": "q1", "data": f"hen:nhan:{request_id}", "from": {"id": 123456},
                 "message": {"message_id": 9, "text": text, "chat": {"id": 123456, "type": "private"}}}
        bangtin.process_updates(self.db(), [{"update_id": 1, "callback_query": query}], "123456", lambda t: None,
                                decide=site.decide_meeting, api=lambda method, params: calls.append((method, params)))
        self.assertEqual(run_sql("SELECT status FROM meeting_requests")[0][0], "accepted")
        self.assertEqual([method for method, _ in calls], ["answerCallbackQuery", "editMessageText"])
        self.assertIn("Đã nhận", calls[1][1]["text"])
        self.assertIn("đã xác nhận", self.client.get(f"/hen/{token}").get_data(as_text=True))

    def test_buttons_from_strangers_are_ignored(self):
        with patch_site("send_owner"):
            self.book()
        request_id = run_sql("SELECT id FROM meeting_requests")[0][0]
        query = {"id": "q1", "data": f"hen:nhan:{request_id}", "from": {"id": 999},
                 "message": {"message_id": 9, "text": "x", "chat": {"id": 123456, "type": "private"}}}
        bangtin.process_updates(self.db(), [{"update_id": 1, "callback_query": query}], "123456", lambda t: None,
                                decide=site.decide_meeting, api=lambda *a: None)
        self.assertEqual(run_sql("SELECT status FROM meeting_requests")[0][0], "pending")

    def test_no_double_booking(self):
        with patch_site("send_owner"):
            self.assertEqual(self.book().status_code, 302)
            clash = self.book(time="19:00", minutes="15", ip="198.51.100.31")
            self.assertEqual(clash.status_code, 400)
            self.assertIn("trùng một lịch", clash.get_data(as_text=True))
            self.assertEqual(self.book(time="20:00", ip="198.51.100.32").status_code, 302)
        request_id = run_sql("SELECT MIN(id) FROM meeting_requests")[0][0]
        reply = bangtin.handle(self.db(), f"/tuchoi {request_id} Hôm đó mình bận", decide=site.decide_meeting)
        self.assertIn("Đã từ chối", reply)
        # Lịch bị từ chối thì giờ đó trống lại.
        with patch_site("send_owner"):
            self.assertEqual(self.book(time="19:00", ip="198.51.100.33").status_code, 302)

    def test_validation_and_limits(self):
        with patch_site("send_owner"):
            for extra in [dict(days=-1), dict(days=0, time="00:00"), dict(days=200), dict(time="05:00"),
                          dict(time="20:45", minutes="30"), dict(minutes="999"), dict(time="abc"),
                          dict(name=""), dict(name="ghé https://spam.example"), dict(website="bot")]:
                with self.subTest(extra=extra):
                    self.assertEqual(self.book(ip="198.51.100.50", **extra).status_code, 400)
            self.assertEqual(run_sql("SELECT COUNT(*) FROM meeting_requests")[0][0], 0)
            codes = [self.book(days=3 + n, ip="198.51.100.40").status_code for n in range(4)]
        self.assertEqual(codes, [302, 302, 302, 400])

    def test_admin_settings(self):
        self.login()
        self.admin_post("/admin/lich-hen/cai-dat", **{"from": "9", "to": "17", "days": "14", "notice": "24",
                                                      "place": "Thư viện trường"})
        html = self.client.get("/hen").get_data(as_text=True)
        self.assertIn("<option>09:00</option>", html)
        self.assertNotIn("<option>17:00</option>", html)
        self.assertIn("Thư viện trường", html)
        self.admin_post("/admin/lich-hen/cai-dat", **{"from": "20", "to": "8", "days": "14", "notice": "24"})
        self.assertIn("Thư viện trường", self.client.get("/hen").get_data(as_text=True))

    def test_old_slot_bookings_still_show(self):
        start = (datetime.now(site.TIMEZONE) + timedelta(days=2)).strftime("%Y-%m-%dT10:00")
        run_sql("INSERT INTO meeting_slots (starts_at, minutes, place, status, created_at) VALUES (?, 30, 'Cũ', 'held', 'x')", start)
        slot = run_sql("SELECT MAX(id) FROM meeting_slots")[0][0]
        run_sql("INSERT INTO meeting_requests (slot_id, token, name, contact, topic, created_at) "
                "VALUES (?, 'tokencu123', 'A', 'a@b.vn', 'x', 'x')", slot)
        site.init_db()
        self.assertEqual(run_sql("SELECT starts_at, minutes, place FROM meeting_requests")[0], (start, 30, "Cũ"))
        self.assertIn("10:00 đến 10:30", self.client.get("/hen/tokencu123").get_data(as_text=True))

    def test_skipped_old_commands_are_reported(self):
        replies = []
        old = {"update_id": 5, "message": {"text": "/nhan 3", "date": int(__import__("time").time()) - 3600,
                                           "chat": {"id": 123456, "type": "private"}, "from": {"id": 123456}}}
        bangtin.process_updates(self.db(), [old], "123456", replies.append)
        self.assertEqual(len(replies), 1)
        self.assertIn("bỏ qua 1 lệnh", replies[0])


class EnglishTests(Case):
    def test_pages_in_english(self):
        response = self.client.get("/en")
        html = response.get_data(as_text=True)
        self.assertIn('<html lang="en">', html)
        self.assertIn("Business Administration student", html)
        self.assertIn('hreflang="vi" href="https://hoangphucle.com/"', html)
        self.assertIn(">Home<", html)
        self.assertNotIn("Đang diễn ra", html)
        self.assertIn('hreflang="en" href="https://hoangphucle.com/en"', self.client.get("/").get_data(as_text=True))
        self.assertEqual(self.client.get("/en/cv").status_code, 200)
        self.assertEqual(self.client.get("/en/research").status_code, 200)

    def test_cv_and_research_fall_back_to_vietnamese(self):
        self.login()
        self.admin_post("/admin/cv", section="Học vấn", title="Quản trị Kinh doanh", title_en="Business Administration",
                        period="2023 - 2027")
        self.admin_post("/admin/cv", section="Kỹ năng", title="Tin học văn phòng")
        html = self.client.get("/en/cv").get_data(as_text=True)
        self.assertIn("<h2>Education</h2>", html)
        self.assertIn("Business Administration", html)
        self.assertIn('lang="vi">Tin học văn phòng', html)
        entry = run_sql("SELECT id FROM cv_entries WHERE title = 'Tin học văn phòng'")[0][0]
        self.admin_post("/admin/cv", entry_id=str(entry), section="Kỹ năng", title="Tin học văn phòng", title_en="Office software")
        self.assertIn("Office software", self.client.get("/en/cv").get_data(as_text=True))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM cv_entries")[0][0], 2)
        run_sql("INSERT INTO papers (title, created_at) VALUES ('Kinh tế xanh', '2026')")
        paper = run_sql("SELECT id FROM papers")[0][0]
        self.assertIn('lang="vi">Kinh tế xanh', self.client.get("/en/research").get_data(as_text=True))
        self.admin_post(f"/admin/nghien-cuu/{paper}/tieng-anh", title_en="Green growth in South Korea", role_en="Lead author")
        self.assertIn("Green growth in South Korea", self.client.get("/en/research").get_data(as_text=True))

    def test_no_long_dash_in_english_pages(self):
        for name in ("en_home.html", "en_cv.html", "en_research.html"):
            self.assertNotIn("—", (site.BASE_DIR / "templates" / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()


class AppleLayoutTests(SiteTestCase):
    """Bố cục học từ Apple.com: ô lớn ở trang chủ và sơ đồ trang ở chân trang."""

    def tearDown(self):
        run_sql("DELETE FROM cv_entries")
        super().tearDown()

    def test_home_tiles_only_show_pages_with_content(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('class="chon-muc tile-market"', html)
        self.assertIn('<a class="chon-chu" href="/thi-truong">Thị trường</a>', html)
        self.assertIn('class="more-link" href="/thi-truong"', html)
        self.assertNotIn("tile-cv", html)
        run_sql("INSERT INTO cv_entries (section, title) VALUES ('Học vấn', 'Thử')")
        self.assertIn("tile-cv", self.client.get("/").get_data(as_text=True))

    def test_footer_directory(self):
        html = self.client.get("/vuon").get_data(as_text=True)
        self.assertIn('<nav class="directory" aria-label="Sơ đồ trang" data-directory>', html)
        self.assertIn("<summary>Tài chính</summary>", html)
        self.assertIn('href="/thi-truong">Thị trường</a>', html)
        self.assertIn('href="/trang">Mọi trang</a>', html)
        self.assertNotIn("data-directory", self.client.get("/en").get_data(as_text=True))
        self.assertNotIn("style=", html)

    def test_no_apple_assets(self):
        css = (site.BASE_DIR / "static" / "style.css").read_text(encoding="utf-8")
        self.assertNotIn("SF Pro", css)
        self.assertNotIn("apple.com", css)


class ThemeAndOwnerBarTests(SiteTestCase):
    def test_theme_toggle(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("data-theme-toggle hidden", html)
        self.assertIn('data-label-light="Sáng"', html)
        self.assertIn('data-label-light="Light"', self.client.get("/en").get_data(as_text=True))
        code = (site.BASE_DIR / "static" / "site.js").read_text(encoding="utf-8")
        # Áp dụng ngay khi tải trang (trong <head>), để không chớp màu tối trước khi đổi sang sáng.
        self.assertIn("applyTheme(themeMode());", code)
        self.assertIn('var THEME_MODES = ["dark", "light", "auto"];', code)
        self.assertIn('"(prefers-color-scheme: light)"', code)
        css = (site.BASE_DIR / "static" / "style.css").read_text(encoding="utf-8")
        self.assertIn('html[data-theme="light"] {', css)
        self.assertIn('html[data-theme="light"] .rain', css)
        self.assertIn('dataset.theme === "light"', (site.BASE_DIR / "static" / "rain.js").read_text(encoding="utf-8"))

    def test_owner_bar_only_for_owner(self):
        self.assertNotIn("owner-bar", self.client.get("/thu-vien").get_data(as_text=True))
        self.login()
        html = self.client.get("/thu-vien").get_data(as_text=True)
        self.assertIn('class="owner-bar"', html)
        self.assertIn('href="/admin/thu-vien">Tải file lên Thư viện', html)
        self.assertIn('class="btn" href="/admin/thu-vien">Tải file lên', html)
        admin = self.client.get("/admin").get_data(as_text=True)
        self.assertIn('class="admin-card" href="/admin/thu-vien"', admin)
