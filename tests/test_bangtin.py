"""Kiểm tra Bảng tin: nhắn qua Telegram, hiện ở trang chủ, tự xoá sau thời gian đã chọn."""
import sqlite3
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import bangtin
import telegram
from test_app import SiteTestCase, run_sql, site

NOW = datetime(2026, 10, 31, 3, 0, tzinfo=timezone.utc)  # 10:00 sáng giờ Việt Nam
OWNER = "123456"


def message(text, chat_id=OWNER, sender=OWNER, kind="private", update_id=1, age=0):
    return {"update_id": update_id, "message": {"text": text, "chat": {"id": int(chat_id), "type": kind},
                                                 "from": {"id": int(sender)}, "date": int(time.time()) - age}}


class ParseTests(unittest.TestCase):
    def test_plain_text_lasts_a_day(self):
        self.assertEqual(bangtin.parse("Đang ôn thi", NOW), ("dang", "Đang ôn thi", NOW + timedelta(hours=24)))

    def test_durations(self):
        for text, span in [
            ("30p Đang họp", timedelta(minutes=30)),
            ("45m Đang họp", timedelta(minutes=45)),
            ("2g Ở thư viện", timedelta(hours=2)),
            ("2h Ở thư viện", timedelta(hours=2)),
            ("3n Đi Đà Lạt", timedelta(days=3)),
            ("1d Đi Đà Lạt", timedelta(days=1)),
            ("30ngày Lâu", timedelta(days=30)),
        ]:
            with self.subTest(text=text):
                action = bangtin.parse(text, NOW)
                self.assertEqual(action[0], "dang")
                self.assertEqual(action[2], NOW + span)
                self.assertNotIn(text.split()[0], action[1])

    def test_forever_and_edge_cases(self):
        self.assertEqual(bangtin.parse("mãi Chào bạn", NOW), ("dang", "Chào bạn", None))
        # Chỉ có thời gian mà không có chữ thì coi như chữ bình thường.
        self.assertEqual(bangtin.parse("30p", NOW)[1], "30p")
        self.assertEqual(bangtin.parse("2024 là năm nhuận", NOW)[1], "2024 là năm nhuận")
        self.assertEqual(bangtin.parse("31n Quá lâu", NOW)[0], "loi")
        self.assertEqual(bangtin.parse("0p Không", NOW)[0], "loi")
        self.assertEqual(bangtin.parse("   ", NOW)[0], "loi")
        self.assertEqual(bangtin.parse("x" * 1001, NOW)[0], "loi")

    def test_commands(self):
        self.assertEqual(bangtin.parse("/ds"), ("ds",))
        self.assertEqual(bangtin.parse("/xoa"), ("xoa", None))
        self.assertEqual(bangtin.parse("/xoa 5"), ("xoa", 5))
        self.assertEqual(bangtin.parse("/xoa@tenbot 5"), ("xoa", 5))
        self.assertEqual(bangtin.parse("/xoahet"), ("xoahet",))
        self.assertEqual(bangtin.parse("/start"), ("help",))
        self.assertEqual(bangtin.parse("/xoa abc")[0], "loi")
        self.assertEqual(bangtin.parse("/la")[0], "loi")

    def test_left_text(self):
        self.assertEqual(bangtin.left_text(None, NOW), "ghim")
        self.assertEqual(bangtin.left_text(NOW + timedelta(minutes=25, seconds=10), NOW), "còn 25 phút")
        self.assertEqual(bangtin.left_text(NOW + timedelta(hours=3, minutes=5), NOW), "còn 3 giờ")
        self.assertEqual(bangtin.left_text(NOW + timedelta(days=2, hours=1), NOW), "còn 2 ngày")
        self.assertEqual(bangtin.left_text(NOW + timedelta(seconds=10), NOW), "sắp xoá")
        self.assertEqual(bangtin.left_text(NOW + timedelta(hours=1, minutes=59, seconds=50), NOW), "còn 2 giờ")
        self.assertEqual(bangtin.left_text(NOW + timedelta(minutes=59, seconds=50), NOW), "còn 1 giờ")
        self.assertEqual(bangtin.left_text(NOW + timedelta(hours=23, minutes=50), NOW), "còn 1 ngày")


class BoardCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM board_messages")

    def tearDown(self):
        run_sql("DELETE FROM board_messages")
        super().tearDown()

    def db(self):
        db = sqlite3.connect(site.DB_PATH, isolation_level=None)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return db


class HandleTests(BoardCase):
    def test_post_list_delete(self):
        db = self.db()
        reply = bangtin.handle(db, "2g Ở thư viện", NOW)
        self.assertIn("Đã đăng tin số", reply)
        self.assertIn("12:00 ngày 31/10", reply)
        bangtin.handle(db, "mãi Chào bạn", NOW)
        listing = bangtin.handle(db, "/ds", NOW)
        self.assertIn("Ở thư viện (còn 2 giờ)", listing)
        self.assertIn("Chào bạn (ghim)", listing)
        self.assertIn("Đã xoá tin số", bangtin.handle(db, "/xoa", NOW))
        self.assertEqual(len(bangtin.active(db, NOW)), 1)
        self.assertEqual(bangtin.handle(db, "/xoa 999", NOW), "Không có tin đó.")
        self.assertEqual(bangtin.handle(db, "/xoahet", NOW), "Đã xoá 1 tin.")

    def test_expired_messages_are_deleted(self):
        db = self.db()
        bangtin.handle(db, "30p Sắp hết", NOW)
        bangtin.handle(db, "Còn lâu", NOW)
        self.assertEqual(len(bangtin.active(db, NOW + timedelta(minutes=29))), 2)
        self.assertEqual([row["body"] for row in bangtin.active(db, NOW + timedelta(minutes=31))], ["Còn lâu"])
        # Hết hạn là xoá hẳn khỏi cơ sở dữ liệu, không chỉ ẩn.
        self.assertEqual(run_sql("SELECT COUNT(*) FROM board_messages")[0][0], 1)

    def test_limit(self):
        db = self.db()
        for number in range(bangtin.ACTIVE_MAX):
            bangtin.handle(db, f"Tin {number}", NOW)
        self.assertIn("Xoá bớt", bangtin.handle(db, "Thêm nữa", NOW))


class OwnerOnlyTests(BoardCase):
    def test_strangers_are_ignored(self):
        db = self.db()
        replies = []
        updates = [
            message("Tin của chủ", update_id=10),
            message("Người lạ", chat_id="999", sender="999", update_id=11),
            message("Nhóm", kind="group", update_id=12),
            message("Giả chủ trong nhóm", chat_id="-100", update_id=13),
            {"update_id": 14, "message": {"chat": {"id": int(OWNER), "type": "private"}, "from": {"id": int(OWNER)},
                                          "date": int(time.time()), "photo": []}},
            {"update_id": "lạ"},
        ]
        offset = bangtin.process_updates(db, updates, OWNER, replies.append)
        self.assertEqual(offset, 15)
        self.assertEqual([row["body"] for row in bangtin.active(db)], ["Tin của chủ"])
        self.assertEqual(len(replies), 2)  # Trả lời tin của chủ, và báo ảnh không nhận. Người lạ không được trả lời.
        self.assertIn("chỉ nhận chữ", replies[1])

    def test_old_messages_are_not_published(self):
        # Tin nhắn cho bot từ trước khi bật Bảng tin vẫn nằm ở Telegram 24 giờ. Không được tự đăng lên trang chủ.
        db = self.db()
        replies = []
        updates = [
            message("Tin riêng từ sáng", update_id=20, age=9 * 3600),
            message("Tin không rõ giờ", update_id=21),
            message("Tin vừa gửi", update_id=22, age=30),
        ]
        del updates[1]["message"]["date"]
        offset = bangtin.process_updates(db, updates, OWNER, replies.append)
        self.assertEqual(offset, 23)  # Tin cũ vẫn được đánh dấu đã đọc, để Telegram không gửi lại.
        self.assertEqual([row["body"] for row in bangtin.active(db)], ["Tin vừa gửi"])
        self.assertEqual(len(replies), 1)

    def test_loop_does_nothing_without_telegram(self):
        notifier = telegram.Notifier("", "")
        with mock.patch("telegram.call") as call:
            bangtin.inbox_loop(site.DB_PATH, notifier)
        call.assert_not_called()

    def test_loop_reads_and_replies(self):
        notifier = telegram.Notifier("ma-bot-thu", OWNER)
        stop = threading.Event()
        sent = []

        def fake_call(token, method, params=None, timeout=None):
            if method == "getUpdates":
                if params.get("offset") == 8:
                    stop.set()
                    return []
                return [message("15p Đang thử", update_id=7)]
            sent.append(params["text"])
            return {}

        with mock.patch("telegram.call", side_effect=fake_call):
            bangtin.inbox_loop(site.DB_PATH, notifier, stop)
        self.assertEqual(run_sql("SELECT body FROM board_messages"), [("Đang thử",)])
        self.assertIn("Đã đăng tin số", sent[0])

    def test_loop_survives_network_errors(self):
        notifier = telegram.Notifier("ma-bot-thu", OWNER)
        stop = threading.Event()
        calls = []

        def broken(*args, **kwargs):
            calls.append(1)
            if len(calls) >= 2:
                stop.set()
            raise telegram.TelegramError("không kết nối được tới Telegram")

        with mock.patch("telegram.call", side_effect=broken), mock.patch("bangtin.time.sleep") as nap:
            with self.assertLogs("site.bangtin", "WARNING"):
                bangtin.inbox_loop(site.DB_PATH, notifier, stop)
        self.assertEqual(len(calls), 2)
        nap.assert_called_with(bangtin.RETRY_SECONDS)


class HomePageTests(BoardCase):
    def test_hidden_when_empty(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('data-board-news="/bang-tin.json" hidden', html)
        self.assertEqual(self.client.get("/bang-tin.json").get_json(), {"items": []})

    def test_shows_messages_safely(self):
        bangtin.handle(self.db(), "2g <script>alert(1)</script> Ở thư viện")
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn('data-board-news="/bang-tin.json" hidden', html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; Ở thư viện", html)
        self.assertNotIn("<script>alert(1)", html)
        response = self.client.get("/bang-tin.json")
        item = response.get_json()["items"][0]
        self.assertEqual(item["body"], "<script>alert(1)</script> Ở thư viện")
        self.assertEqual(item["left"], "còn 2 giờ")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_script_uses_text_only(self):
        code = (site.BASE_DIR / "static" / "site.js").read_text(encoding="utf-8")
        start = code.index("function setupBoardNews()")
        part = code[start:code.index("// Nút \"Nghe bài này\"")]
        self.assertNotIn("innerHTML", part)
        self.assertIn("body.textContent = item.body", part)

    def test_serve_starts_the_inbox(self):
        source = (site.BASE_DIR / "serve.py").read_text(encoding="utf-8")
        self.assertIn("threading.Thread(target=board_inbox_loop, daemon=True).start()", source)


if __name__ == "__main__":
    unittest.main()
