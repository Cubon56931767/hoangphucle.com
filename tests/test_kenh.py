"""Kênh Telegram công khai (kenh.py): lệnh /kenh, hàng chờ đăng bài, chỉ đăng bài mới và mỗi bài một lần.
Không gọi Telegram thật: mọi lời gọi đều là hàm giả."""
import json
import os
import tempfile
import time
from pathlib import Path
from unittest import mock

import bangtin
import kenh
from test_app import SiteTestCase, run_sql, site
from test_app import patch_site
import viec_nen

CHANNEL = {"id": -1001234567890, "type": "channel", "title": "Phân tích của Phúc", "username": "phuc_phan_tich"}
VI = "2026-11-16-lai-suat-tuan"
EN = "2026-11-16-rates-weekly"


def front(slug, lang="vi", title="Lãi suất tuần này", summary="Lãi suất liên ngân hàng hạ nhiệt sau khi NHNN bơm tiền."):
    extra = "ngon_ngu: en\n" if lang == "en" else ""
    return (f'---\ntieu_de: "{title}"\nslug: {slug}\nloai: tuan\nngay: 2026-11-16\nso_lieu_den: "hết phiên 13/11/2026"\n'
            f'tom_tat: "{summary}"\n{extra}---\n\n## Số liệu\n\nNội dung bài.\n')


class FakeTelegram:
    """Giả các lời gọi Telegram của lệnh /kenh. answers: {method: kết quả hoặc lỗi}."""

    def __init__(self, **answers):
        self.answers = {"getChat": CHANNEL, "getMe": {"id": 42, "is_bot": True},
                        "getChatMember": {"status": "administrator", "can_post_messages": True}}
        self.answers.update(answers)
        self.calls = []

    def __call__(self, method, params):
        self.calls.append((method, params))
        answer = self.answers[method]
        if isinstance(answer, Exception):
            raise answer
        return answer


class KenhCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM settings WHERE key IN (?, ?, ?, ?, ?)",
                kenh.CHANNEL, kenh.OUTBOX, kenh.POSTED, viec_nen.ANALYSIS_NOTIFIED, viec_nen.ANALYSIS_OUTBOX)
        kenh._failures.update(count=0, warned=False)
        self.db = viec_nen.raw_db()
        self.addCleanup(self.db.close)

    def connect(self, api=None):
        return kenh.command(self.db, "@phuc_phan_tich", api or FakeTelegram())


class CommandTests(KenhCase):
    def test_target_forms(self):
        self.assertEqual(kenh.target_of("@phuc_phan_tich"), "@phuc_phan_tich")
        self.assertEqual(kenh.target_of("phuc_phan_tich"), "@phuc_phan_tich")
        self.assertEqual(kenh.target_of("https://t.me/phuc_phan_tich"), "@phuc_phan_tich")
        self.assertEqual(kenh.target_of("-1001234567890"), "-1001234567890")
        for bad in ("@ab", "t.me/+AbCdEf", "@ten kenh", "12345", "<script>"):
            self.assertIsNone(kenh.target_of(bad), bad)

    def test_connect_checks_channel_and_admin_rights_then_saves(self):
        api = FakeTelegram()
        reply = self.connect(api)
        self.assertIn("Đã nối kênh Phân tích của Phúc (@phuc_phan_tich)", reply)
        self.assertEqual([method for method, _ in api.calls], ["getChat", "getMe", "getChatMember"])
        self.assertEqual(api.calls[2][1], {"chat_id": -1001234567890, "user_id": 42})
        self.assertEqual(kenh.channel(self.db)["id"], "-1001234567890")
        # Kênh nằm trong bảng settings, không phải .env.
        saved = json.loads(run_sql("SELECT value FROM settings WHERE key = ?", kenh.CHANNEL)[0][0])
        self.assertEqual(saved["username"], "phuc_phan_tich")
        self.assertIn("Kênh đang nối: Phân tích của Phúc", kenh.command(self.db, "", api))

    def test_refusals_change_nothing(self):
        cases = {
            "chưa là quản trị viên": FakeTelegram(getChatMember={"status": "member"}),
            "chưa có quyền Đăng tin": FakeTelegram(getChatMember={"status": "administrator", "can_post_messages": False}),
            "không phải kênh": FakeTelegram(getChat={**CHANNEL, "type": "supergroup"}),
            "Không tìm thấy kênh": FakeTelegram(getChat=site.telegram.TelegramError("Telegram trả lỗi 400")),
            "Bot chưa ở trong kênh": FakeTelegram(getChatMember=site.telegram.TelegramError("Telegram trả lỗi 400")),
            "Chưa kiểm tra được kênh vì không kết nối": FakeTelegram(
                getChat=site.telegram.TelegramError("không kết nối được tới Telegram")),
        }
        for expected, api in cases.items():
            with self.subTest(expected):
                reply = self.connect(api)
                self.assertIn(expected, reply)
                self.assertIn("Chưa đổi gì", reply)
                self.assertIsNone(kenh.channel(self.db))
        self.assertIn("Không đọc được tên kênh", kenh.command(self.db, "@a b", FakeTelegram()))

    def test_turn_off_drops_waiting_posts(self):
        self.connect()
        kenh.queue_post(self.db, {"slug": VI, "kind": "tuan", "lang": "vi", "title": "A", "summary": "B"}, site.SITE_URL)
        self.assertIn("Đang chờ đăng: 1 bài", kenh.command(self.db, "", FakeTelegram()))
        self.assertIn("Đã bỏ 1 bài đang chờ đăng", kenh.command(self.db, "tat", FakeTelegram()))
        self.assertIsNone(kenh.channel(self.db))
        self.assertEqual(kenh.pending(self.db), [])
        self.assertIn("Chưa nối kênh nào", kenh.command(self.db, "", FakeTelegram()))
        self.assertIn("không có gì để tắt", kenh.command(self.db, "tắt", FakeTelegram()))

    def test_command_reaches_bot_and_help_mentions_it(self):
        self.assertIn("/kenh @tenkenh", bangtin.HELP)
        self.assertIn("kenh", viec_nen.owner_commands())
        with patch_site("telegram_api", FakeTelegram()):
            reply = bangtin.handle(self.db, "/kenh @phuc_phan_tich", commands=viec_nen.owner_commands())
        self.assertIn("Đã nối kênh", reply)
        self.assertIn("Kênh đang nối", bangtin.handle(self.db, "/kenh", commands=viec_nen.owner_commands()))


class OutboxTests(KenhCase):
    POST = {"slug": VI, "kind": "tuan", "lang": "vi", "title": "Lãi suất tuần này", "summary": "Tóm tắt.",
            "kind_name": "Bài tuần"}

    def test_nothing_queued_without_a_channel(self):
        self.assertFalse(kenh.queue_post(self.db, self.POST, site.SITE_URL))
        self.assertEqual(kenh.pending(self.db), [])

    def test_message_and_each_slug_only_once(self):
        self.connect()
        self.assertTrue(kenh.queue_post(self.db, self.POST, site.SITE_URL))
        self.assertFalse(kenh.queue_post(self.db, self.POST, site.SITE_URL))
        english = {**self.POST, "slug": EN, "lang": "en", "kind_name": "Weekly analysis", "title": "Rates this week"}
        self.assertTrue(kenh.queue_post(self.db, english, site.SITE_URL))
        texts = [item["text"] for item in kenh.pending(self.db)]
        self.assertEqual(texts[0], "📊 Phân tích mới · Bài tuần\nLãi suất tuần này\n\nTóm tắt.\n\n"
                                   f"Đọc bài: https://hoangphucle.com/phan-tich/{VI}")
        self.assertTrue(texts[1].startswith("📊 Phân tích mới, bài tiếng Anh · Bài tuần\nRates this week"))
        self.assertNotIn("\u2014", "".join(texts))

    def test_outage_keeps_posts_and_order(self):
        self.connect()
        for number in range(3):
            kenh.queue_post(self.db, {**self.POST, "slug": f"{VI}-{number}"}, site.SITE_URL)
        down = mock.Mock(side_effect=site.telegram.TelegramError("không kết nối được tới Telegram"))
        self.assertEqual(kenh.flush(self.db, down), 0)
        self.assertEqual(len(kenh.pending(self.db)), 3)
        # Gửi được tin đầu thì mất mạng: tin đầu không bị gửi lại lần sau.
        flaky = mock.Mock(side_effect=[None, site.telegram.TelegramError("không kết nối được tới Telegram")])
        self.assertEqual(kenh.flush(self.db, flaky), 1)
        up = mock.Mock()
        self.assertEqual(kenh.flush(self.db, up), 2)
        self.assertEqual([call.args[0] for call in up.call_args_list], ["-1001234567890"] * 2)
        self.assertTrue(up.call_args_list[0].args[1].endswith(f"{VI}-1"))
        self.assertEqual(kenh.pending(self.db), [])

    def test_outbox_is_capped(self):
        self.connect()
        for number in range(kenh.OUTBOX_MAX + 4):
            kenh.queue_post(self.db, {**self.POST, "slug": f"{VI}-{number}"}, site.SITE_URL)
        pending = kenh.pending(self.db)
        self.assertEqual(len(pending), kenh.OUTBOX_MAX)
        self.assertEqual(pending[-1]["slug"], f"{VI}-{kenh.OUTBOX_MAX + 3}")

    def test_owner_is_warned_once_when_telegram_keeps_refusing(self):
        self.connect()
        kenh.queue_post(self.db, self.POST, site.SITE_URL)
        refused = mock.Mock(side_effect=site.telegram.TelegramError("Telegram trả lỗi 403"))
        warn = mock.Mock()
        for _ in range(kenh.REFUSED_WARN_AFTER + 5):
            kenh.flush(self.db, refused, warn)
        warn.assert_called_once()
        self.assertIn("Chưa đăng được bài lên kênh Phân tích của Phúc", warn.call_args.args[0])
        self.assertEqual(len(kenh.pending(self.db)), 1)


class AnnounceTests(KenhCase):
    """Nối với announce_new_analysis: bài mới thì đăng kênh cùng lúc báo riêng, bài sửa lại thì không."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.posts = Path(self.tmp.name) / "phan-tich"
        self.posts.mkdir()
        patcher = mock.patch.dict(os.environ, {"PHAN_TICH_DIR": str(self.posts),
                                               "PHAN_TICH_ANH_DIR": str(Path(self.tmp.name) / "anh")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, slug, **options):
        path = self.posts / f"{slug}.md"
        path.write_text(front(slug, **options), encoding="utf-8")
        later = time.time() + len(list(self.posts.iterdir()))
        os.utime(path, (later, later))

    def test_new_posts_go_to_channel_once_updates_do_not(self):
        owner = mock.Mock()
        self.assertEqual(viec_nen.announce_new_analysis(self.db, owner), [])  # Lần đầu chỉ ghi nhớ.
        self.connect()
        self.write(VI)
        self.write(EN, lang="en", title="Rates this week", summary="Interbank rates eased.")
        self.assertEqual(sorted(viec_nen.announce_new_analysis(self.db, owner)), sorted([VI, EN]))
        channel = mock.Mock()
        self.assertEqual(kenh.flush(self.db, channel), 2)
        sent = {call.args[1].rsplit("/", 1)[1]: call.args[1] for call in channel.call_args_list}
        self.assertIn("Lãi suất tuần này", sent[VI])
        self.assertIn("Lãi suất liên ngân hàng hạ nhiệt", sent[VI])
        self.assertIn("bài tiếng Anh", sent[EN])
        self.assertNotIn("bài tiếng Anh", sent[VI])
        # Sửa bài (cùng slug): không báo lại, không đăng kênh lần nữa.
        self.write(VI, summary="Bản sửa: lãi suất liên ngân hàng tiếp tục giảm.")
        self.assertEqual(viec_nen.announce_new_analysis(self.db, owner), [])
        self.assertEqual(kenh.pending(self.db), [])

    def test_channel_waits_for_owner_notice_and_is_not_doubled(self):
        viec_nen.announce_new_analysis(self.db, mock.Mock())
        self.connect()
        self.write(VI)
        failing = mock.Mock(side_effect=site.telegram.TelegramError("không kết nối được tới Telegram"))
        self.assertEqual(viec_nen.announce_new_analysis(self.db, failing), [])
        self.assertEqual(kenh.pending(self.db), [])
        self.assertEqual(viec_nen.announce_new_analysis(self.db, mock.Mock()), [VI])
        self.assertEqual(viec_nen.announce_new_analysis(self.db, mock.Mock()), [])
        self.assertEqual(len(kenh.pending(self.db)), 1)

    def test_no_channel_post_when_telegram_is_off(self):
        viec_nen.announce_new_analysis(self.db, None)
        self.connect()
        self.write(VI)
        viec_nen.announce_new_analysis(self.db, None)
        self.assertEqual(kenh.pending(self.db), [])
