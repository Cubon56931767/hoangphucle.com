import plistlib
import tempfile
import unittest
from pathlib import Path

import canh_gac


class StepTests(unittest.TestCase):
    def test_one_failure_is_quiet_two_alert_once_then_remind_and_recover(self):
        state, messages = canh_gac.step({}, "trang", 1000)
        self.assertEqual(messages, [])
        state, messages = canh_gac.step(state, "trang", 1120, {"state": "spawn scheduled", "penalty": True})
        self.assertEqual(len(messages), 1)
        self.assertIn("không chạy", messages[0])
        self.assertIn("launchctl bootstrap system", messages[0])
        state, messages = canh_gac.step(state, "trang", 1240)
        self.assertEqual(messages, [])
        state, messages = canh_gac.step(state, "trang", 1120 + canh_gac.REMIND_SECONDS)
        self.assertEqual(len(messages), 1)
        self.assertIn("vẫn chưa chạy lại", messages[0])
        state, messages = canh_gac.step(state, "ok", 1000 + 40 * 60)
        self.assertEqual(state, {"fails": 0})
        self.assertIn("chạy lại rồi", messages[0])
        self.assertIn("40 phút", messages[0])

    def test_short_blip_never_alerts(self):
        state, messages = canh_gac.step({}, "trang", 1000)
        state, messages = canh_gac.step(state, "ok", 1120)
        self.assertEqual((state, messages), ({"fails": 0}, []))

    def test_network_problem_has_its_own_text_and_running_service_hint(self):
        state, _ = canh_gac.step({}, "mang", 1000)
        _, messages = canh_gac.step(state, "mang", 1120)
        self.assertIn("tunnel Cloudflare", messages[0])
        text = canh_gac.down_text("trang", 1000, {"state": "running"})
        self.assertIn("vẫn đang chạy nhưng không trả lời", text)
        self.assertNotIn("bootstrap", text)


class OutboxTests(unittest.TestCase):
    def test_unsent_messages_wait_and_are_marked_late(self):
        state = canh_gac.flush({}, ["một"], 1000, lambda text: False)
        self.assertEqual([item["text"] for item in state["outbox"]], ["một"])
        sent = []
        state = canh_gac.flush(state, ["hai"], 1000 + 600, lambda text: sent.append(text) or True)
        self.assertEqual(state["outbox"], [])
        self.assertTrue(sent[0].startswith("(Gửi trễ"))
        self.assertEqual(sent[1], "hai")

    def test_outbox_is_capped(self):
        state = canh_gac.flush({}, [str(i) for i in range(30)], 1000, lambda text: False)
        self.assertEqual(len(state["outbox"]), canh_gac.OUTBOX_MAX)


class EnvAndPlistTests(unittest.TestCase):
    def test_read_env_handles_quotes_comments_and_export(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text("# ghi chú\nTELEGRAM_BOT_TOKEN='abc:def'\nexport TELEGRAM_CHAT_ID=42\nLINE\n", encoding="utf-8")
            self.assertEqual(canh_gac.read_env(path), {"TELEGRAM_BOT_TOKEN": "abc:def", "TELEGRAM_CHAT_ID": "42"})
            self.assertEqual(canh_gac.read_env(Path(folder) / "khong-co"), {})

    def test_plist_runs_every_two_minutes_with_given_python(self):
        data = plistlib.loads(plistlib.dumps(canh_gac.plist("/usr/local/bin/python3")))
        self.assertEqual(data["StartInterval"], 120)
        self.assertEqual(data["ProgramArguments"][0], "/usr/local/bin/python3")
        self.assertTrue(data["ProgramArguments"][1].endswith("canh_gac.py"))
        self.assertIn("bot", canh_gac.USER_AGENT)


if __name__ == "__main__":
    unittest.main()
