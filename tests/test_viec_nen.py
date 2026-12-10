"""Việc chạy nền trong serve.py và các script chạy riêng: nhịp máy, báo giá, sao lưu, hộp chờ phân tích, bảng vĩ mô,
file tra IP, canh gác, kiểm tra nguồn. Mạng, Telegram và đồng hồ đều là giả. Vòng nào cũng không được chết vì một lỗi,
không giữ kết nối SQLite qua các vòng, và không nhắn lặp."""
import contextlib
import http.client
import io
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

import alerts
import canh_gac
import ip_nguon
import kiem_tra_nguon
import phan_tich
import prices
import sao_luu
import telegram
from test_app import SiteTestCase, patch_site, run_sql, site
from test_phan_tich import BODY, SLUG, InboxCase, front
import dich_vu
import viec_nen
import weather

TOKEN = "123456:MA-BI-MAT-CUA-BOT"
STATUS = {"hardware": "Mac Mini", "uptime": "1 giờ", "busy": 5, "cores": 10, "disk": 50}


class Tracking(sqlite3.Connection):
    """Kết nối SQLite biết mình đã đóng chưa, để kiểm tra vòng nền không giữ kết nối qua các vòng."""
    closed = False

    def close(self):
        self.closed = True
        super().close()


@contextlib.contextmanager
def tracked_connections(module):
    real_connect = sqlite3.connect
    opened = []

    def connect(*args, **kwargs):
        connection = real_connect(*args, factory=Tracking, **kwargs)
        opened.append(connection)
        return connection

    with mock.patch.object(module.sqlite3, "connect", side_effect=connect):
        yield opened


class WritesFail:
    """Kết nối mà mọi lệnh ghi đều lỗi, như khi ổ đầy hay cơ sở dữ liệu đang khoá. Đọc vẫn được."""

    def __init__(self, db, message="database or disk is full"):
        self.db, self.message = db, message

    def execute(self, sql, *args):
        if sql.lstrip().split(None, 1)[0].upper() in ("INSERT", "UPDATE", "DELETE"):
            raise sqlite3.OperationalError(self.message)
        return self.db.execute(sql, *args)

    def close(self):
        self.db.close()


def stop_at_first_wait():
    stop = mock.Mock()
    stop.is_set.return_value = False
    stop.wait.return_value = True
    return stop


# --- Nhịp máy (heartbeat_loop) ---


class HeartbeatTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM settings WHERE key = 'disk_warned'")

    def run_once(self):
        with mock.patch.object(site.time, "sleep", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                viec_nen.heartbeat_loop()

    def test_disk_alert_failure_does_not_stop_purging_old_views(self):
        # Trước đây báo ổ đầy lỗi (Telegram mất mạng) thì purge_old_views không bao giờ chạy: nhật ký có IP giữ mãi.
        with patch_site("record_heartbeat"), patch_site("record_portfolio_day"), \
                patch_site("record_diary"), \
                patch_site("check_disk", side_effect=telegram.TelegramError("không kết nối được tới Telegram")), \
                patch_site("purge_old_views") as purge:
            with self.assertLogs("site.uptime", "WARNING"):
                self.run_once()
        purge.assert_called_once()

    def test_every_step_failing_is_logged_and_the_loop_goes_on(self):
        locked = sqlite3.OperationalError("database is locked")
        steps = ("record_heartbeat", "record_portfolio_day", "record_diary", "check_disk", "purge_old_views")
        patches = [patch_site(name, side_effect=locked) for name in steps]
        with contextlib.ExitStack() as stack:
            mocks = [stack.enter_context(patch) for patch in patches]
            with self.assertLogs("site", "WARNING") as logs:
                self.run_once()
        for step in mocks:
            step.assert_called_once()
        self.assertEqual(len(logs.output), len(steps))

    def test_one_round_closes_every_connection(self):
        with mock.patch.object(weather, "current", return_value=None), \
                mock.patch.object(dich_vu.market_client, "current", return_value=None), \
                mock.patch.object(site.server_status, "snapshot", return_value=STATUS), \
                tracked_connections(site) as opened:
            self.run_once()
        self.assertGreaterEqual(len(opened), 3)
        self.assertTrue(all(connection.closed for connection in opened))

    def test_disk_warning_is_not_repeated_when_the_full_disk_refuses_the_note(self):
        # Ổ đầy hẳn thì không ghi được 'disk_warned'. Trước đây 5 phút sau lại nhắn, cả ngày nhắn liên tục.
        real_raw_db = viec_nen.raw_db
        sent = []
        with patch_site("_disk_warned_on", None), \
                mock.patch.object(site.server_status, "snapshot", return_value={**STATUS, "disk": 100}), \
                mock.patch.object(dich_vu.telegram_client, "enabled", True), \
                patch_site("telegram_send", side_effect=sent.append), \
                patch_site("raw_db", side_effect=lambda: WritesFail(real_raw_db())):
            moment = datetime(2026, 11, 16, 9, 0, tzinfo=site.TIMEZONE)
            for minutes in range(0, 30, 5):
                try:
                    viec_nen.check_disk(moment + timedelta(minutes=minutes))
                except sqlite3.OperationalError:
                    pass
            self.assertEqual(len(sent), 1)
            self.assertIn("100%", sent[0])
            with contextlib.suppress(sqlite3.OperationalError):
                viec_nen.check_disk(moment + timedelta(days=1))  # Hôm sau thì báo lại.
            self.assertEqual(len(sent), 2)
        self.assertNotIn("\u2014", sent[0])


# --- Báo giá (alerts.py) ---


class AlertCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM price_alerts")
        self.addCleanup(run_sql, "DELETE FROM price_alerts")

    def add(self, kind="index", symbol="", op="above", threshold=1.0):
        run_sql("INSERT INTO price_alerts (kind, symbol, op, threshold, created_at) VALUES (?, ?, ?, ?, 'x')",
                kind, symbol, op, threshold)

    def board(self, index="1.850,12", stocks=None):
        board = prices.Board(enabled=False)
        board.index.current = lambda: {"data": {"value": index}, "fetched_at": datetime.now(prices.TIMEZONE)}
        board.quotes = lambda: stocks or {}
        return board

    def db(self, timeout=5.0):
        db = sqlite3.connect(site.DB_PATH, timeout=timeout, isolation_level=None)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return db


class AlertTests(AlertCase):
    def test_locked_database_never_makes_the_bot_repeat_an_alert(self):
        # Trước đây gửi trước, ghi sau: ghi gặp khoá thì 30 giây sau gửi lại cùng một báo giá.
        self.add()
        holder = self.db()
        holder.execute("BEGIN IMMEDIATE")
        sent = []
        with self.assertRaises(sqlite3.OperationalError):
            alerts.check(self.db(timeout=0.05), self.board(), sent.append)
        holder.execute("ROLLBACK")
        db = self.db()
        self.assertEqual(alerts.check(db, self.board(), sent.append), 1)
        self.assertEqual(alerts.check(db, self.board(), sent.append), 0)
        self.assertEqual(len(sent), 1)

    def test_full_disk_after_sending_cannot_cause_a_second_message(self):
        self.add()
        sent = []
        with self.assertRaises(sqlite3.OperationalError):
            alerts.check(WritesFail(self.db()), self.board(), sent.append)
        self.assertEqual(sent, [])

    def test_one_broken_alert_does_not_block_the_others(self):
        self.add(kind="gold", op="below", threshold=90)
        self.add(kind="index", op="above", threshold=1000)
        board = self.board()
        board.gold.current = lambda: {"data": {"rows": []}, "fetched_at": datetime.now(prices.TIMEZONE)}  # Dữ liệu lạ.
        sent = []
        with self.assertLogs("site.alerts", "WARNING"):
            self.assertEqual(alerts.check(self.db(), board, sent.append), 1)
        self.assertIn("Chỉ số VN30 lên từ 1.000", sent[0])

    def test_unexpected_send_error_keeps_the_alert_armed(self):
        self.add()
        with self.assertLogs("site.alerts", "WARNING"):
            self.assertEqual(alerts.check(self.db(), self.board(), mock.Mock(side_effect=RuntimeError("lạ"))), 0)
        self.assertEqual(run_sql("SELECT fired_at FROM price_alerts"), [(None,)])

    def test_loop_survives_errors_and_closes_connections(self):
        stop = threading.Event()
        seen = []

        def fake_check(db, board, send, now=None):
            seen.append(db)
            if len(seen) == 1:
                raise sqlite3.OperationalError("database is locked")
            stop.set()
            return 0

        notifier = telegram.Notifier(TOKEN, "1")
        with mock.patch.object(alerts, "check", side_effect=fake_check), mock.patch.object(alerts, "CHECK_SECONDS", 0):
            with self.assertLogs("site.alerts", "WARNING") as logs:
                alerts.loop(site.DB_PATH, self.board(), notifier, lambda db: [], stop)
        self.assertEqual(len(seen), 2)
        for db in seen:
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")
        self.assertNotIn(TOKEN, "\n".join(logs.output))


# --- Sao lưu (sao_luu.py) ---


class BackupLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=site.BASE_DIR / "tmp"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db_path = self.tmp / "data" / "site.db"
        self.db_path.parent.mkdir()
        db = sqlite3.connect(self.db_path)
        db.execute("CREATE TABLE t (x)")
        db.commit()
        db.close()
        self.library = self.tmp / "data" / "thu-vien"
        self.library.mkdir()
        self.target = self.tmp / "sao-luu"

    def test_full_disk_still_alerts_when_the_result_cannot_be_saved(self):
        # Ổ đầy: sao lưu lỗi, và ghi kết quả vào cơ sở dữ liệu cũng lỗi. Trước đây vì thế mà không nhắn Telegram.
        alerts_sent = []

        def record(message):
            raise sqlite3.OperationalError("database or disk is full")

        problem = sao_luu.BackupError("Không sao lưu được: OSError: [Errno 28] No space left on device")
        with mock.patch("sao_luu.run", side_effect=problem):
            with self.assertLogs("site.backup", "WARNING"):
                sao_luu.loop(self.db_path, self.library, self.target, record, alerts_sent.append,
                             stop=stop_at_first_wait())
        self.assertEqual(len(alerts_sent), 1)
        self.assertIn("Sao lưu vừa rồi bị lỗi", alerts_sent[0])
        self.assertIn("No space left", alerts_sent[0])

    def test_stuck_backup_with_failing_record_keeps_the_loop_alive(self):
        # Trước đây ghi "LỖI: treo" mà lỗi thì vòng sao lưu chết hẳn, không bao giờ sao lưu nữa.
        release = threading.Event()
        alerts_sent = []

        def stuck(_target, _now):
            release.wait(5)
            return False

        def record(message):
            raise sqlite3.OperationalError("database is locked")

        def alert(text):
            alerts_sent.append(text)
            release.set()

        stop = stop_at_first_wait()
        with mock.patch("sao_luu.HANG_SECONDS", 0.05), mock.patch("sao_luu.backup_is_due", side_effect=stuck):
            with self.assertLogs("site.backup", "WARNING"):
                sao_luu.loop(self.db_path, self.library, self.target, record, alert, stop=stop)
        self.assertIn("treo", alerts_sent[0])
        stop.wait.assert_called_once()  # Vòng lặp đi tiếp tới lúc chờ mốc kế tiếp.

    def test_failed_copy_leaves_no_partial_file(self):
        real_connect = sqlite3.connect
        source_path = self.db_path

        class FullSource:
            def __init__(self, connection):
                self.connection = connection

            def backup(self, dest):
                dest.execute("CREATE TABLE dang_chep (x)")
                raise sqlite3.OperationalError("database or disk is full")

            def close(self):
                self.connection.close()

        def connect(path, *args, **kwargs):
            connection = real_connect(path, *args, **kwargs)
            return FullSource(connection) if Path(path) == source_path else connection

        with mock.patch.object(sao_luu.sqlite3, "connect", side_effect=connect):
            with self.assertRaises(sao_luu.BackupError) as caught:
                sao_luu.run(self.db_path, self.library, self.target, now=datetime(2026, 11, 16, 2, 30))
        self.assertIn("database or disk is full", str(caught.exception))
        self.assertEqual(list(self.target.glob("*dang-chep*")), [])
        self.assertEqual(sao_luu.copy_times(self.target), [])

    def test_missing_or_unreachable_target_is_reported(self):
        blocker = self.tmp / "khong-phai-thu-muc"
        blocker.write_text("x", encoding="utf-8")
        records, alerts_sent = [], []
        with self.assertLogs("site.backup", "WARNING"):
            sao_luu.loop(self.db_path, self.library, blocker / "iCloud" / "sao-luu", records.append, alerts_sent.append,
                         stop=stop_at_first_wait())
        self.assertTrue(records[0].startswith("LỖI: Không sao lưu được"))
        self.assertIn("Sao lưu vừa rồi bị lỗi", alerts_sent[0])

    def test_backups_rotate_across_a_month_boundary(self):
        start = datetime(2026, 11, 29, 0, 30)
        for step in range(5 * 24 // sao_luu.INTERVAL_HOURS):
            sao_luu.run(self.db_path, self.library, self.target, now=start + timedelta(hours=sao_luu.INTERVAL_HOURS * step))
        times = sorted(sao_luu.copy_times(self.target))
        last = start + timedelta(hours=sao_luu.INTERVAL_HOURS * (5 * 24 // sao_luu.INTERVAL_HOURS - 1))
        self.assertEqual(times[-1], last)
        recent = [made for made in times if made >= last - timedelta(days=sao_luu.KEEP_DAYS)]
        self.assertEqual(recent[0], last - timedelta(days=sao_luu.KEEP_DAYS))
        self.assertEqual(len(recent), sao_luu.KEEP_DAYS * 24 // sao_luu.INTERVAL_HOURS + 1)
        # Cũ hơn 3 ngày thì mỗi ngày còn đúng một bản, bản muộn nhất trước mốc: 29/11 22:30 và 30/11 20:30.
        self.assertEqual(times[:len(times) - len(recent)], [datetime(2026, 11, 29, 22, 30), datetime(2026, 11, 30, 20, 30)])


# --- Hộp chờ phân tích (phan_tich.xu_ly_hop_cho, analysis_loop) ---


class InboxRaceTests(InboxCase):
    def setUp(self):
        super().setUp()
        phan_tich._failed.clear()
        self.addCleanup(phan_tich._failed.clear)

    def broken_replace(self):
        real = os.replace

        def replace(src, dst):
            if str(dst).endswith(".md"):
                raise OSError(28, "No space left on device")
            return real(src, dst)

        return mock.patch.object(phan_tich.os, "replace", side_effect=replace)

    def test_failed_update_keeps_the_live_post_whole_and_is_not_retried(self):
        # Trước đây: ảnh cũ bị xoá trước khi thay bài, thay bài lỗi thì bài đang chạy mất ảnh; thư mục ở lại hộp chờ,
        # 10 giây thử lại một lần, mỗi lần cất thêm một bản cũ (giữ 10 bản, nên bản cũ thật bị đẩy mất).
        self.drop(front() + BODY)
        phan_tich.xu_ly_hop_cho()
        before = (self.posts / f"{SLUG}.md").read_text(encoding="utf-8")
        folder = self.drop(front() + "## Mới\n\n![Hình hai](hinh-2.png)\n")
        (folder / "hinh-1.png").unlink()
        self.image(folder=folder, name="hinh-2.png")
        with self.broken_replace(), self.assertLogs("site.phan_tich", "WARNING"):
            events = phan_tich.xu_ly_hop_cho()
            self.assertEqual(phan_tich.xu_ly_hop_cho(), [])
        self.assertEqual(events[0][:2], ("loi", SLUG))
        self.assertIn("No space left on device", events[0][2][0])
        self.assertTrue((self.images / SLUG / "hinh-1.png").is_file())
        self.assertEqual((self.posts / f"{SLUG}.md").read_text(encoding="utf-8"), before)
        self.assertFalse(folder.exists())
        self.assertIn("Lỗi khi đăng", (phan_tich.loi_dir() / SLUG / "loi.txt").read_text(encoding="utf-8"))
        self.assertEqual(len(list((phan_tich.cu_dir() / SLUG).iterdir())), 1)
        self.assertEqual(self.client.get(f"/phan-tich/{SLUG}").status_code, 200)

    def test_one_broken_folder_does_not_block_the_next(self):
        other = "2026-11-05-bai-loi"
        self.drop(front(slug=other, day="2026-11-05") + BODY, slug=other)
        self.drop(front() + BODY)
        real_read = phan_tich._read_plain

        def read_plain(path, limit):
            if Path(path).parent.name == other:
                raise PermissionError(13, "Permission denied")
            return real_read(path, limit)

        with mock.patch.object(phan_tich, "_read_plain", side_effect=read_plain), \
                self.assertLogs("site.phan_tich", "WARNING"):
            events = phan_tich.xu_ly_hop_cho()
        self.assertEqual([event[:2] for event in events], [("loi", other), ("dang", SLUG)])
        self.assertEqual(self.client.get(f"/phan-tich/{SLUG}").status_code, 200)

    def test_folder_that_cannot_be_moved_waits_for_a_new_done_marker(self):
        folder = self.drop(front() + BODY)
        with self.broken_replace(), mock.patch.object(phan_tich, "_move_out", side_effect=OSError("không chuyển được")), \
                self.assertLogs("site.phan_tich", "WARNING"):
            self.assertEqual(len(phan_tich.xu_ly_hop_cho()), 1)
            self.assertEqual(phan_tich.xu_ly_hop_cho(), [])
        later = time.time() + 30
        os.utime(folder / "XONG", (later, later))  # Chép lại thư mục, tạo XONG mới.
        self.assertEqual(phan_tich.xu_ly_hop_cho(), [("dang", SLUG, [])])

    def test_folder_renamed_while_publishing_does_not_break_the_inbox(self):
        folder = self.drop(front() + BODY)
        elsewhere = Path(self.tmp.name) / "doi-ten"

        def renamed(*args, **kwargs):
            folder.rename(elsewhere)
            return []

        with mock.patch.object(phan_tich, "kiem_tra", side_effect=renamed), self.assertLogs("site.phan_tich", "WARNING"):
            events = phan_tich.xu_ly_hop_cho()
        self.assertEqual(events[0][:2], ("loi", SLUG))
        self.assertEqual(phan_tich.xu_ly_hop_cho(), [])
        self.assertEqual(self.client.get(f"/phan-tich/{SLUG}").status_code, 404)

    def test_partial_upload_without_done_marker_is_left_alone(self):
        folder = self.drop(front() + BODY, done=False)
        (folder / "XONG").mkdir()  # Tên đúng nhưng là thư mục: chưa phải file XONG.
        self.assertEqual(phan_tich.xu_ly_hop_cho(), [])
        self.assertTrue((folder / "bai.md").is_file())


class AnalysisLoopTests(InboxCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM settings WHERE key IN (?, ?)", viec_nen.ANALYSIS_NOTIFIED, viec_nen.ANALYSIS_OUTBOX)
        phan_tich._failed.clear()

    def one_round(self, sent):
        with mock.patch.object(dich_vu.telegram_client, "enabled", True), \
                patch_site("telegram_send", side_effect=sent.append), \
                mock.patch.object(site.time, "sleep", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                viec_nen.analysis_loop()

    def test_draft_made_public_by_an_update_is_announced_once(self):
        # Trước đây nhận hai tin cho cùng một lần sửa: "Đã cập nhật" và "Phân tích mới".
        sent = []
        self.one_round(sent)
        self.drop(front(extra="nhap: true\n") + BODY)
        self.one_round(sent)
        self.assertEqual(sent, [])
        self.drop(front() + BODY)
        self.one_round(sent)
        self.assertEqual(len(sent), 1)
        self.assertIn("Phân tích mới", sent[0])
        self.drop(front() + BODY.replace("Theo dõi tỷ giá.", "Theo dõi giá vàng."))
        self.one_round(sent)
        self.assertEqual(len(sent), 2)
        self.assertIn("Đã cập nhật", sent[1])

    def test_loop_survives_inbox_errors_and_closes_its_connection(self):
        with mock.patch.object(phan_tich, "xu_ly_hop_cho", side_effect=RuntimeError("lạ")), \
                self.assertLogs("site.phan_tich", "WARNING"):
            self.one_round([])
        with patch_site("announce_new_analysis", side_effect=sqlite3.OperationalError("database is locked")), \
                tracked_connections(site) as opened, self.assertLogs("site.phan_tich", "WARNING"):
            self.one_round([])
        self.assertTrue(opened and all(connection.closed for connection in opened))


# --- Bảng vĩ mô và file tra IP ---


class MacroAndGeoLoopTests(unittest.TestCase):
    def test_macro_loop_survives_and_closes_its_connection(self):
        seen = []

        def broken(db):
            seen.append(db)
            raise sqlite3.OperationalError("database is locked")

        with mock.patch.object(site.vi_mo, "refresh", side_effect=broken), \
                mock.patch.object(site.time, "sleep", side_effect=KeyboardInterrupt) as nap, \
                self.assertLogs("site.vi_mo", "WARNING"):
            with self.assertRaises(KeyboardInterrupt):
                viec_nen.macro_loop()
        nap.assert_called_once_with(viec_nen.MACRO_CHECK_SECONDS)
        with self.assertRaises(sqlite3.ProgrammingError):
            seen[0].execute("SELECT 1")

    def test_geo_loop_survives_errors(self):
        with mock.patch.object(ip_nguon, "refresh", side_effect=RuntimeError("lạ")), \
                mock.patch.object(ip_nguon.time, "sleep", side_effect=KeyboardInterrupt) as nap, \
                self.assertLogs("site.ip_nguon", "WARNING"):
            with self.assertRaises(KeyboardInterrupt):
                ip_nguon.loop()
        nap.assert_called_once_with(ip_nguon.CHECK_SECONDS)

    @unittest.skipIf(ip_nguon.maxminddb is None, "chưa cài maxminddb")
    def test_geo_files_new_year_falls_back_to_december(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ip_nguon.use_dir(folder.name)
        self.addCleanup(ip_nguon.use_dir, site.DB_PATH.parent / "geoip")
        calls = []

        def fake_fetch(kind, month):
            calls.append((kind, month))
            if month == "2027-01":
                raise urllib.error.HTTPError("https://download.db-ip.com/", 404, "Not Found", None, None)
            return True

        with mock.patch.object(ip_nguon, "fetch", side_effect=fake_fetch):
            done = ip_nguon.refresh(date(2027, 1, 1))
        self.assertEqual(calls, [("city", "2027-01"), ("city", "2026-12"), ("asn", "2027-01"), ("asn", "2026-12")])
        self.assertIn("Đã tải city 2026-12.", done)


# --- Canh gác (canh_gac.py) và kiểm tra nguồn (kiem_tra_nguon.py) ---


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class WatchdogTests(unittest.TestCase):
    PROBLEMS = (http.client.IncompleteRead(b""), http.client.BadStatusLine("rác"), http.client.LineTooLong("dòng"),
                ConnectionResetError(54, "reset"), TimeoutError("timed out"))

    def test_half_dead_site_counts_as_down_instead_of_crashing(self):
        # Trước đây IncompleteRead hay BadStatusLine làm canh gác dừng giữa chừng, đúng lúc trang sắp sập.
        for problem in self.PROBLEMS:
            with self.subTest(problem=type(problem).__name__):
                with mock.patch("urllib.request.urlopen", side_effect=problem):
                    self.assertFalse(canh_gac.probe(canh_gac.LOCAL_URL))
                    self.assertFalse(canh_gac.send(TOKEN, "1", "chào"))

    def test_odd_telegram_answer_is_a_failed_send(self):
        with mock.patch("urllib.request.urlopen", return_value=FakeResponse(b"[1, 2]")):
            self.assertFalse(canh_gac.send(TOKEN, "1", "chào"))

    def test_run_keeps_state_and_queues_the_alert_without_logging_the_token(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        state_path, log_path = Path(folder.name) / "canh-gac.json", Path(folder.name) / "canh-gac.log"
        env = {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "1"}
        with mock.patch.object(canh_gac, "STATE_PATH", state_path), mock.patch.object(canh_gac, "LOG_PATH", log_path), \
                mock.patch.object(canh_gac, "read_env", return_value=env), \
                mock.patch.object(canh_gac, "service_state", return_value={"state": "running"}), \
                mock.patch.object(canh_gac.time, "sleep"), \
                mock.patch("urllib.request.urlopen", side_effect=http.client.BadStatusLine("rác")):
            canh_gac.run()
            canh_gac.run()
            state = canh_gac.load_state()
        self.assertEqual(state["fails"], 2)
        self.assertTrue(state["alerted"])
        self.assertIn("không chạy", state["outbox"][0]["text"])
        self.assertNotIn(TOKEN, log_path.read_text(encoding="utf-8"))
        self.assertNotIn(TOKEN, state_path.read_text(encoding="utf-8"))


class SourceCheckTests(unittest.TestCase):
    def test_all_sources_down_still_prints_the_summary(self):
        # Trước đây script hỏi VPS lần nữa để tìm mã thiếu, lỗi mạng lần đó làm script dừng trước dòng tổng kết.
        calls = []

        def down(url):
            calls.append(url)
            raise TimeoutError("timed out")

        output = io.StringIO()
        with mock.patch.object(prices, "http_get", side_effect=down), contextlib.redirect_stdout(output):
            self.assertEqual(kiem_tra_nguon.main(), 1)
        text = output.getvalue()
        self.assertIn("0/9 nguồn chạy được.", text)  # Thêm VN-Index, HNX, UPCoM và vốn hoá (bản đồ nhiệt).
        self.assertNotIn("Mã không có giá", text)
        self.assertEqual(sum(1 for url in calls if "vps.com.vn" in url), 1)
        self.assertNotIn("\u2014", text)


if __name__ == "__main__":
    unittest.main()
