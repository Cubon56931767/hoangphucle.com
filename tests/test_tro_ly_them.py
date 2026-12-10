"""Trợ lý riêng qua Telegram (bangtin.py, tro_ly.py, telegram.py): tin gõ sai, lỗi giữa chừng, người lạ, nút bấm bị sửa,
giờ Việt Nam lúc nửa đêm và đầu tháng, bản tin 7 giờ đúng một lần mỗi ngày. Không gọi Telegram hay mạng thật."""
import http.client
import io
import json
import sqlite3
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import bangtin
import telegram
import tro_ly
from test_app import SiteTestCase, run_sql, site
import dich_vu
import viec_nen

OWNER = "123456"
TOKEN = "123456:MA-BI-MAT-CUA-BOT"
TABLES = ("expenses", "board_messages", "til", "picks", "meeting_requests", "settings")


def message(text, update_id, chat_id=OWNER, sender=OWNER, kind="private", age=0):
    return {"update_id": update_id, "message": {"text": text, "chat": {"id": int(chat_id), "type": kind},
                                                 "from": {"id": int(sender)}, "date": int(time.time()) - age}}


def button(data, update_id, sender=OWNER, chat_id=OWNER, kind="private"):
    return {"update_id": update_id, "callback_query": {
        "id": f"cb{update_id}", "from": {"id": int(sender)}, "data": data,
        "message": {"message_id": 77, "text": "Yêu cầu hẹn số 1", "chat": {"id": int(chat_id), "type": kind}}}}


class Case(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.clear()
        self.addCleanup(self.clear)

    def clear(self):
        for table in TABLES:
            run_sql(f"DELETE FROM {table}")

    def db(self, timeout=5.0):
        db = sqlite3.connect(site.DB_PATH, timeout=timeout, isolation_level=None)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return db

    def amounts(self):
        return [row[0] for row in run_sql("SELECT amount FROM expenses ORDER BY id")]

    def run_loop(self, batches, commands=None):
        """Chạy inbox_loop với Telegram giả: mỗi lần hỏi trả một loạt tin trong batches, hết thì dừng.
        Trả về (offset của từng lần hỏi, các tin bot đã gửi)."""
        notifier = telegram.Notifier(TOKEN, OWNER)
        stop = threading.Event()
        offsets, sent = [], []
        pending = list(batches)

        def fake_call(token, method, params=None, timeout=None):
            if method == "getUpdates":
                offsets.append(params.get("offset"))
                if not pending:
                    stop.set()
                    return []
                return pending.pop(0)
            sent.append(params.get("text"))
            return {}

        with mock.patch("telegram.call", side_effect=fake_call), mock.patch("bangtin.time.sleep"):
            bangtin.inbox_loop(site.DB_PATH, notifier, stop, decide=site.decide_meeting,
                               commands=commands or viec_nen.owner_commands())
        return offsets, sent


class AmountTests(unittest.TestCase):
    def test_typos_and_huge_numbers_are_rejected_not_crashing(self):
        # Trước đây "1.2.3k" làm float() lỗi, và chuỗi số rất dài thành vô cực làm round() lỗi: bot đứng 10 phút.
        for text in ["1.2.3k", "1,2,3tr", "1.2,3k", "9" * 400, "9" * 400 + "k", "45kk", "k", "", "-1k", "1e5",
                     "nan", "inf", "0,0001k", "１２.３.４k"]:
            with self.subTest(text=text[:20]):
                self.assertIsNone(tro_ly.parse_amount(text))

    def test_still_reads_normal_amounts(self):
        for text, value in [("45k", 45_000), ("1,2tr", 1_200_000), ("1.200.000", 1_200_000), ("１２k", 12_000),
                            ("2 triệu", 2_000_000), ("2triệu", 2_000_000), ("10000000000", 10_000_000_000)]:
            with self.subTest(text=text):
                self.assertEqual(tro_ly.parse_amount(text), value)


class CommandParsingTests(unittest.TestCase):
    def test_command_may_be_followed_by_a_new_line(self):
        self.assertEqual(bangtin.parse("/nhan 5\nHẹn bạn ở quán cũ"), ("nhan", 5, "Hẹn bạn ở quán cũ"))
        # /hoc và /doc (Học được, Khuyên đọc) đã bỏ ngày 19/11/2026.
        self.assertEqual(bangtin.parse("/hoc\nHôm nay học được về OMO")[0], "loi")
        self.assertEqual(bangtin.parse("/doc https://vneconomy.vn/bai Đáng đọc")[0], "loi")
        self.assertEqual(bangtin.parse("/xoa\n7"), ("xoa", 7))
        self.assertEqual(bangtin.parse("/XOA@TenBot 3"), ("xoa", 3))

    def test_odd_numbers_are_usage_errors_not_crashes(self):
        # "²" là chữ số với isdigit() nhưng int() không đọc được; số quá lớn thì SQLite không nhận.
        for text in ["/xoa ²", "/xoa 99999999999999999999", "/nhan ² chào", "/tuchoi 99999999999999999999",
                     "/xoa -1", "/xoa 1.5"]:
            with self.subTest(text=text):
                self.assertEqual(bangtin.parse(text)[0], "loi")

    def test_empty_and_unicode_text(self):
        self.assertEqual(bangtin.parse("")[0], "loi")
        self.assertEqual(bangtin.parse("/")[0], "loi")
        self.assertEqual(bangtin.parse("​​")[0], "loi")  # Chỉ có ký tự vô hình.
        self.assertEqual(bangtin.parse("Đi Đà Lạt 🌲 vui"), ("dang", "Đi Đà Lạt 🌲 vui", mock.ANY))


class OwnerCommandTests(Case):
    def command(self, text, now=None):
        return bangtin.handle(self.db(), text, now=now, commands=viec_nen.owner_commands())

    def test_newline_after_owner_command(self):
        self.assertIn("Đã ghi chi 45.000 đ", self.command("/chi\n45k cà phê"))
        self.assertEqual(self.amounts(), [45_000])

    def test_bad_amount_gets_usage_and_records_nothing(self):
        for text in ["/chi 1.2.3k cà phê", "/chi " + "9" * 400, "/thu 45kk lương", "/chi", "/chi    "]:
            with self.subTest(text=text[:20]):
                self.assertIn("Cách dùng", self.command(text))
        self.assertEqual(self.amounts(), [])

    def test_very_long_note_is_cut(self):
        reply = self.command("/chi 45k " + "ăn trưa " * 1000)
        self.assertIn("Đã ghi chi", reply)
        self.assertEqual(len(run_sql("SELECT note FROM expenses")[0][0]), tro_ly.NOTE_MAX)
        self.assertLess(len(reply), telegram.TEXT_MAX)

    def test_midnight_and_month_boundaries_use_vietnam_time(self):
        utc = timezone.utc
        self.command("/chi 10k trước nửa đêm", now=datetime(2026, 11, 30, 16, 59, 59, tzinfo=utc))  # 23:59:59 ngày 30/11
        self.command("/chi 20k sau nửa đêm", now=datetime(2026, 11, 30, 17, 0, 0, tzinfo=utc))  # 0:00 ngày 1/12
        self.command("/chi 30k giao thừa", now=datetime(2026, 12, 31, 17, 30, tzinfo=utc))  # 0:30 ngày 1/1/2027
        self.assertEqual(run_sql("SELECT spent_on, amount FROM expenses ORDER BY id"),
                         [("2026-11-30", 10_000), ("2026-12-01", 20_000), ("2027-01-01", 30_000)])
        november = self.command("/chitieu", now=datetime(2026, 11, 30, 16, 0, tzinfo=utc))
        self.assertIn("Tháng 11/2026: chi 10.000 đ", november)
        december = self.command("/chitieu", now=datetime(2026, 12, 1, 1, 0, tzinfo=utc))
        self.assertIn("Tháng 12/2026: chi 20.000 đ", december)
        january = self.command("/chitieu", now=datetime(2027, 1, 1, 0, 0, tzinfo=utc))
        self.assertIn("Tháng 01/2027: chi 30.000 đ", january)


class BatchIsolationTests(Case):
    def test_one_failing_command_does_not_replay_or_block_the_others(self):
        # Trước đây: lệnh thứ hai lỗi thì offset không tăng, Telegram gửi lại cả loạt, lệnh thứ nhất bị ghi lại mỗi 30 giây.
        offsets, sent = self.run_loop([[message("/chi 45k cà phê", 1), message("/chi 1.2.3k lỗi", 2),
                                        message("/chi 10k gửi xe", 3)]])
        self.assertEqual(self.amounts(), [45_000, 10_000])
        self.assertEqual(offsets, [None, 4])
        self.assertTrue(any("Cách dùng" in text for text in sent))

    def test_unexpected_error_is_reported_in_vietnamese_and_skipped(self):
        commands = viec_nen.owner_commands()
        commands["chitieu"] = mock.Mock(side_effect=sqlite3.OperationalError("database is locked"))
        with self.assertLogs("site.bangtin", "WARNING") as logs:
            offsets, sent = self.run_loop([[message("/chi 45k", 1), message("/chitieu", 2), message("/chi 5k", 3)]],
                                          commands=commands)
        self.assertEqual(self.amounts(), [45_000, 5_000])
        self.assertEqual(offsets, [None, 4])
        error = next(text for text in sent if "gặp lỗi" in text)
        self.assertIn("OperationalError", error)
        self.assertIn("gửi lại sau", error)
        self.assertNotIn(TOKEN, "\n".join(logs.output))
        self.assertNotIn("\u2014", "\n".join(sent))

    def test_real_database_lock_between_bot_and_a_request(self):
        holder = self.db()
        holder.execute("BEGIN IMMEDIATE")  # Một yêu cầu trang đang ghi.
        busy = self.db(timeout=0.05)
        replies = []
        # Lệnh ghi gặp khoá thì báo lỗi; lệnh chỉ đọc ngay sau đó vẫn chạy (WAL cho đọc trong lúc có người ghi).
        offset = bangtin.process_updates(busy, [message("/chi 45k", 1), message("/chitieu", 2)], OWNER,
                                         replies.append, commands=viec_nen.owner_commands())
        self.assertEqual(offset, 3)
        self.assertIn("gặp lỗi (OperationalError)", replies[0])
        self.assertIn("chưa ghi khoản nào", replies[1])
        holder.execute("ROLLBACK")
        bangtin.process_updates(busy, [message("/chi 45k", 3)], OWNER, replies.append, commands=viec_nen.owner_commands())
        self.assertEqual(self.amounts(), [45_000])

    def test_failed_cleanup_does_not_replay_the_batch(self):
        with mock.patch("bangtin.purge", side_effect=sqlite3.OperationalError("database is locked")):
            with self.assertLogs("site.bangtin", "WARNING"):
                offsets, _ = self.run_loop([[message("/chi 45k", 5)], []])
        self.assertEqual(self.amounts(), [45_000])
        self.assertEqual(offsets[:2], [None, 6])

    def test_loop_opens_and_closes_its_connection_each_round(self):
        real_connect = sqlite3.connect
        opened = []

        class Tracking(sqlite3.Connection):
            closed = False

            def close(self):
                self.closed = True
                super().close()

        def connect(*args, **kwargs):
            connection = real_connect(*args, factory=Tracking, **kwargs)
            opened.append(connection)
            return connection

        with mock.patch.object(bangtin.sqlite3, "connect", side_effect=connect):
            self.run_loop([[message("/chi 1k", 1)], [message("/chi 2k", 2)], []])
        self.assertGreaterEqual(len(opened), 3)  # Mỗi lần hỏi Telegram một kết nối mới.
        self.assertTrue(all(connection.closed for connection in opened))
        self.assertEqual(self.amounts(), [1_000, 2_000])


class StrangerTests(Case):
    def test_commands_from_strangers_groups_and_forged_senders_are_ignored(self):
        replies = []
        updates = [
            message("/chi 45k", 1, chat_id="999", sender="999"),
            message("/chi 45k", 2, kind="group"),
            message("/chi 45k", 3, chat_id="-100123", sender=OWNER, kind="supergroup"),
            message("/chi 45k", 4, chat_id=OWNER, sender="999"),
            message("/xoahet", 5, chat_id="999", sender="999"),
            {"update_id": 6, "edited_message": {"text": "/chi 45k", "chat": {"id": int(OWNER), "type": "private"},
                                                "from": {"id": int(OWNER)}, "date": int(time.time())}},
            {"update_id": 7, "message": "chuỗi lạ"},
            {"update_id": 8, "message": {"text": "/chi 45k", "chat": "lạ", "from": None}},
        ]
        offset = bangtin.process_updates(self.db(), updates, OWNER, replies.append, commands=viec_nen.owner_commands())
        self.assertEqual(offset, 9)
        self.assertEqual(replies, [])
        self.assertEqual(self.amounts(), [])


class ButtonTests(Case):
    def setUp(self):
        super().setUp()
        run_sql("INSERT INTO meeting_requests (id, slot_id, token, name, contact, topic, created_at, starts_at, minutes, "
                "place) VALUES (1, 0, 't1', 'Lan', 'lan@vidu.vn', 'Hỏi về du học', '2026-11-16T01:00:00+00:00', "
                "'2026-11-20T09:00', 30, 'Quán cà phê')")

    def status(self):
        return run_sql("SELECT status FROM meeting_requests WHERE id = 1")[0][0]

    def test_tampered_and_foreign_buttons_change_nothing(self):
        api = mock.Mock()
        updates = [
            button("hen:nhan:abc", 1), button("hen:xoa:1", 2), button("hen:nhan:1234567890", 3),
            button("hen:nhan:1\n", 4), button("hen:nhan:1; DROP TABLE meeting_requests", 5),
            button("hen:nhan:1", 6, sender="999"), button("hen:nhan:1", 7, chat_id="-100", kind="group"),
            {"update_id": 8, "callback_query": "lạ"},
            {"update_id": 9, "callback_query": {"id": "x", "from": {"id": int(OWNER)}, "data": "hen:nhan:1"}},
        ]
        offset = bangtin.process_updates(self.db(), updates, OWNER, mock.Mock(), decide=site.decide_meeting, api=api)
        self.assertEqual(offset, 10)
        self.assertEqual(self.status(), "pending")
        answers = [call.args[1]["text"] for call in api.call_args_list if call.args[0] == "answerCallbackQuery"]
        self.assertEqual(answers, ["Nút này không còn dùng được."] * 5)

    def test_owner_button_decides_once_and_double_click_is_harmless(self):
        api = mock.Mock()
        bangtin.process_updates(self.db(), [button("hen:nhan:1", 1), button("hen:tuchoi:1", 2)], OWNER, mock.Mock(),
                                decide=site.decide_meeting, api=api)
        self.assertEqual(self.status(), "accepted")
        answers = [call.args[1]["text"] for call in api.call_args_list if call.args[0] == "answerCallbackQuery"]
        self.assertIn("Đã nhận yêu cầu hẹn số 1", answers[0])
        self.assertIn("đã nhận rồi", answers[1])

    def test_button_error_is_reported_and_next_update_still_runs(self):
        replies = []
        decide = mock.Mock(side_effect=sqlite3.OperationalError("database is locked"))
        offset = bangtin.process_updates(self.db(), [button("hen:nhan:1", 1), message("/ds", 2)], OWNER, replies.append,
                                         decide=decide, api=mock.Mock())
        self.assertEqual(offset, 3)
        self.assertIn("gặp lỗi", replies[0])
        self.assertEqual(replies[1], "Không có tin nào đang hiện.")

    def test_telegram_errors_when_answering_a_button_are_only_logged(self):
        api = mock.Mock(side_effect=telegram.TelegramError("Telegram trả lỗi 400"))
        with self.assertLogs("site.bangtin", "WARNING"):
            bangtin.process_updates(self.db(), [button("hen:nhan:1", 1)], OWNER, mock.Mock(),
                                    decide=site.decide_meeting, api=api)
        self.assertEqual(self.status(), "accepted")


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class TelegramCallTests(unittest.TestCase):
    def test_cut_off_answers_become_telegram_errors_without_the_token(self):
        # Trước đây IncompleteRead hay BadStatusLine lọt ra ngoài: vòng nào chỉ bắt TelegramError thì bỏ dở việc.
        for problem in (http.client.IncompleteRead(b""), http.client.BadStatusLine("x"), http.client.LineTooLong("dòng")):
            with self.subTest(problem=type(problem).__name__):
                with mock.patch("urllib.request.urlopen", side_effect=problem):
                    with self.assertRaises(telegram.TelegramError) as caught:
                        telegram.call(TOKEN, "sendMessage", {"chat_id": OWNER, "text": "chào"})
                self.assertNotIn(TOKEN, str(caught.exception))
                self.assertIsNone(caught.exception.__cause__)

    def test_long_text_is_cut_to_fit_telegram(self):
        sent = []

        def fake_urlopen(request, timeout=None, context=None):
            sent.append(json.loads(request.data))
            return FakeResponse(b'{"ok": true, "result": {}}')

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            telegram.call(TOKEN, "sendMessage", {"chat_id": OWNER, "text": "a" * 5000})
            telegram.call(TOKEN, "editMessageText", {"chat_id": OWNER, "message_id": 1, "text": "📊" * 3000})
            telegram.call(TOKEN, "sendMessage", {"chat_id": OWNER, "text": "ngắn"})
        for params in sent[:2]:
            self.assertLessEqual(len(params["text"].encode("utf-16-le")) // 2, telegram.TEXT_MAX)
            self.assertTrue(params["text"].endswith("(Tin dài quá nên đã cắt bớt.)"))
        self.assertEqual(sent[2]["text"], "ngắn")

    def test_fit_keeps_short_text_and_never_splits_a_surrogate_pair(self):
        self.assertEqual(telegram.fit("Chào"), "Chào")
        text = "x" + "😀" * 2100
        cut = telegram.fit(text)
        self.assertLessEqual(len(cut.encode("utf-16-le")) // 2, telegram.TEXT_MAX)
        cut.encode("utf-8")  # Không có nửa ký tự.

    def test_failed_reply_never_logs_the_token(self):
        def fake_urlopen(request, timeout=None, context=None):
            raise urllib.error.URLError(f"không tới được {request.full_url}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(telegram.TelegramError) as caught:
                telegram.call(TOKEN, "getUpdates")
        self.assertNotIn(TOKEN, str(caught.exception))


class Clock:
    """Đồng hồ giả cho morning_loop: stop.wait(giây) tua đồng hồ thay vì chờ thật."""

    def __init__(self, start, until):
        self.now, self.until = start, until

    def is_set(self):
        return self.now >= self.until

    def wait(self, seconds):
        self.now = min(self.now + timedelta(seconds=seconds), self.until)
        return self.is_set()


def vn(*parts):
    return datetime(*parts, tzinfo=tro_ly.TIMEZONE)


class MorningBriefTests(unittest.TestCase):
    def run_process(self, start, until, store, send=None, remember=None):
        """Một lần chạy trang (một tiến trình), từ start tới until. store giữ ngày đã gửi, như bảng settings."""
        clock = Clock(start, until)
        sent = []

        class FakeDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock.now.astimezone(tz) if tz else clock.now

        def default_send(text):
            sent.append(clock.now)

        def default_remember(day):
            store["day"] = day

        with mock.patch.object(tro_ly, "datetime", FakeDatetime):
            tro_ly.morning_loop(send or default_send, lambda: "Bản tin", lambda: None, stop=clock,
                                last_sent=lambda: store.get("day"), remember=remember or default_remember)
        return sent

    def test_restart_right_after_seven_does_not_send_twice(self):
        store = {}
        first = self.run_process(vn(2026, 11, 16, 6, 0), vn(2026, 11, 16, 7, 0, 20), store)
        self.assertEqual(first, [vn(2026, 11, 16, 7, 0)])
        second = self.run_process(vn(2026, 11, 16, 7, 0, 30), vn(2026, 11, 17, 7, 1), store)
        self.assertEqual(second, [vn(2026, 11, 17, 7, 0)])

    def test_power_back_after_seven_sends_a_late_brief_once(self):
        store = {"day": date(2026, 11, 15)}
        sent = self.run_process(vn(2026, 11, 16, 7, 20), vn(2026, 11, 17, 7, 1), store)
        self.assertEqual(sent, [vn(2026, 11, 16, 7, 22), vn(2026, 11, 17, 7, 0)])
        self.assertEqual(store["day"], date(2026, 11, 17))

    def test_no_late_brief_after_eleven(self):
        sent = self.run_process(vn(2026, 11, 16, 11, 30), vn(2026, 11, 17, 7, 1), {})
        self.assertEqual(sent, [vn(2026, 11, 17, 7, 0)])

    def test_month_and_year_boundaries(self):
        store = {"day": date(2026, 12, 30)}
        sent = self.run_process(vn(2026, 12, 31, 8, 0), vn(2027, 1, 2, 7, 1), store)
        self.assertEqual(sent, [vn(2026, 12, 31, 8, 2), vn(2027, 1, 1, 7, 0), vn(2027, 1, 2, 7, 0)])

    def test_first_run_with_memory_does_not_send_a_late_duplicate(self):
        # Lần đầu chạy bản có ghi nhớ, giữa 7 và 11 giờ: bản cũ có thể đã gửi lúc 7 giờ, nên không gửi bù.
        store = {}
        sent = self.run_process(vn(2026, 11, 16, 8, 0), vn(2026, 11, 17, 7, 1), store)
        self.assertEqual(sent, [vn(2026, 11, 17, 7, 0)])
        self.assertEqual(store["day"], date(2026, 11, 17))

    def test_failed_send_is_retried_in_the_morning_and_sent_once(self):
        store, sent = {"day": date(2026, 11, 15)}, []
        attempts = []

        def flaky(text):
            attempts.append(1)
            if len(attempts) == 1:
                raise telegram.TelegramError("không kết nối được tới Telegram")
            sent.append(text)

        with self.assertLogs("site.brief", "WARNING"):
            self.run_process(vn(2026, 11, 16, 6, 59), vn(2026, 11, 16, 10, 0), store, send=flaky)
        self.assertEqual(sent, ["Bản tin"])
        self.assertEqual(len(attempts), 2)
        self.assertEqual(store["day"], date(2026, 11, 16))

    def test_database_write_failure_still_sends_only_once(self):
        def broken(day):
            raise sqlite3.OperationalError("database or disk is full")

        with self.assertLogs("site.brief", "WARNING"):
            sent = self.run_process(vn(2026, 11, 16, 6, 59), vn(2026, 11, 16, 10, 59), {}, remember=broken)
        self.assertEqual(len(sent), 1)

    def test_without_memory_behaves_as_before(self):
        clock = Clock(vn(2026, 11, 16, 7, 20), vn(2026, 11, 17, 7, 1))
        sent = []

        class FakeDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock.now.astimezone(tz) if tz else clock.now

        with mock.patch.object(tro_ly, "datetime", FakeDatetime):
            tro_ly.morning_loop(lambda text: sent.append(clock.now), lambda: "Bản tin", lambda: None, stop=clock)
        self.assertEqual(sent, [vn(2026, 11, 17, 7, 0)])


class BriefContentTests(Case):
    def test_brief_at_midnight_utc_uses_the_vietnam_day_and_month(self):
        run_sql("INSERT INTO expenses (spent_on, amount, kind, category, note, created_at) "
                "VALUES ('2026-11-30', 10000, 'chi', 'Khác', '', '2026-11-30T10:00:00+00:00')")
        text = viec_nen.compose_brief(self.db(), now=datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc))  # 0:00 ngày 1/12
        self.assertIn("01/12/2026", text)
        self.assertIn("Chi tiêu hôm qua 10.000 đ, tháng này 0 đ.", text)
        self.assertIn("VN30: chưa có số.", text)
        self.assertNotIn("\u2014", text)


class MorningWiringTests(Case):
    def test_site_remembers_the_day_in_settings(self):
        with mock.patch.object(dich_vu.telegram_client, "enabled", True), \
                mock.patch.object(tro_ly, "morning_loop") as loop:
            viec_nen.morning_loop()
        options = loop.call_args.kwargs
        self.assertIsNone(options["last_sent"]())
        options["remember"](date(2026, 11, 16))
        self.assertEqual(options["last_sent"](), date(2026, 11, 16))
        self.assertEqual(run_sql("SELECT value FROM settings WHERE key = ?", viec_nen.BRIEF_SENT), [("2026-11-16",)])


if __name__ == "__main__":
    unittest.main()
