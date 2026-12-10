"""Kiểm tra Liên hệ, Nghiên cứu, Câu hỏi, Đời theo tuần, chân dung chữ, máy tính lãi kép và tin báo Telegram."""
import io
import json
import logging
import re
import unittest
import urllib.error
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from unittest import mock

import telegram
import telegram_setup
from test_app import IP, run_sql, site
from test_notebook import NotebookCase
import dich_vu
import trang.chinh
import trang.ghi_chep
import trang.quan_tri
import trang.quan_tri_ho_so

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "123456:mot-ma-gia-chi-de-thu-0123456789-abcdef"


class ProfileCase(NotebookCase):
    def setUp(self):
        super().setUp()
        for table in ("questions", "papers", "contact_links", "private_messages", "life_marks", "settings"):
            run_sql(f"DELETE FROM {table}")

    def send_private(self, name="Lan", message="Chào bạn", reply_to="", ip=IP, **extra):
        return self.client.post(
            "/lien-he",
            data={"csrf_token": self.token(), "name": name, "message": message, "reply_to": reply_to, **extra},
            headers={"CF-Connecting-IP": ip},
        )

    def sitemap(self):
        locs = ET.fromstring(self.client.get("/sitemap.xml").get_data())
        return [el.text for el in locs.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]


class AccessTests(ProfileCase):
    def test_every_write_needs_login(self):
        for path, fields in [
            ("/admin/lien-he", {"label": "A", "url": "https://a.vn"}),
            ("/admin/nghien-cuu", {"title": "T"}),
            ("/admin/nam-sinh", {"birth_year": "2000"}),
            ("/admin/moc-doi", {"on_date": "2020-01-01", "label": "M"}),
            ("/admin/chan-dung", {"avatar": "@"}),
            ("/admin/cau-hoi", {"body": "Hỏi"}),
            ("/admin/loi-nhan-rieng/1/xoa", {}),
        ]:
            with self.subTest(path=path):
                response = self.client.post(path, data={"csrf_token": self.token(), **fields})
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/admin"))
        for table in ("contact_links", "papers", "life_marks", "settings", "questions"):
            self.assertEqual(run_sql(f"SELECT COUNT(*) FROM {table}")[0][0], 0)

    def test_admin_page_needs_login(self):
        self.assertEqual(self.client.get("/admin/ho-so").status_code, 302)
        self.login()
        self.assertEqual(self.client.get("/admin/ho-so").status_code, 200)

    def test_new_pages_keep_the_csp_rules(self):
        for name in ["contact", "research", "questions", "weeks", "admin_profile"]:
            html = (ROOT / "templates" / f"{name}.html").read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertNotIn("style=", html)
                self.assertNotIn("<script", html)
                self.assertNotIn("\u2014", html)


class ContactTests(ProfileCase):
    def test_page_is_in_the_menu_and_the_sitemap(self):
        self.assertIn('href="/lien-he"', self.client.get("/").get_data(as_text=True))
        self.assertIn("https://hoangphucle.com/lien-he", self.sitemap())

    def test_private_message_only_shows_in_admin(self):
        response = self.send_private(name="Lan", message="Bí mật <b>riêng</b>", reply_to="lan@example.com")
        self.assertEqual(response.status_code, 302)
        for path in ["/", "/so-luu-but", "/lien-he", "/feed.xml", "/may-chu"]:
            with self.subTest(path=path):
                self.assertNotIn("Bí mật", self.client.get(path).get_data(as_text=True))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages")[0][0], 0)
        self.login()
        html = self.client.get("/admin").get_data(as_text=True)
        self.assertIn("Bí mật &lt;b&gt;riêng&lt;/b&gt;", html)
        self.assertIn("lan@example.com", html)
        item = run_sql("SELECT id FROM private_messages")[0][0]
        self.post(f"/admin/loi-nhan-rieng/{item}/xoa")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM private_messages")[0][0], 0)

    def test_link_is_fine_in_the_message_but_not_in_the_name(self):
        self.assertEqual(self.send_private(message="Xem https://a.vn nhé").status_code, 302)
        self.assertEqual(self.send_private(name="https://a.vn").status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM private_messages")[0][0], 1)

    def test_bad_input_is_refused_and_kept_in_the_form(self):
        for args in [{"name": " "}, {"message": " "}, {"name": "x" * 41},
                     {"message": "x" * (trang.chinh.PRIVATE_MESSAGE_MAX + 1)}, {"reply_to": "x" * (site.REPLY_TO_MAX + 1)}]:
            with self.subTest(args=list(args)):
                self.assertEqual(self.send_private(**args).status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM private_messages")[0][0], 0)
        self.assertIn("Viết dở", self.send_private(name="", message="Viết dở").get_data(as_text=True))

    def test_robots_and_floods_are_stopped(self):
        self.assertEqual(self.send_private(website="spam").status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM private_messages")[0][0], 0)
        for _ in range(4):
            self.assertEqual(self.send_private().status_code, 302)
        self.assertEqual(self.send_private().status_code, 429)

    def test_needs_the_form_token(self):
        self.assertEqual(self.client.post("/lien-he", data={"name": "A", "message": "B"}).status_code, 400)

    def test_inbox_cannot_fill_the_disk(self):
        for _ in range(site.PRIVATE_KEPT_MAX):
            run_sql("INSERT INTO private_messages (name, body, created_at) VALUES ('a', 'b', ?)", site.utc_now())
        self.assertEqual(self.send_private().status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM private_messages")[0][0], site.PRIVATE_KEPT_MAX)

    def test_contact_links(self):
        self.login()
        self.post("/admin/lien-he", label="LinkedIn", url="https://www.linkedin.com/in/ai-do/")
        self.post("/admin/lien-he", label="Email", url="ai@example.com")
        for url in ["javascript:alert(1)", "ai@", "ftp://a.vn", ""]:
            with self.subTest(url=url):
                self.post("/admin/lien-he", label="Sai", url=url)
        self.assertEqual(run_sql("SELECT url FROM contact_links ORDER BY id"), [
            ("https://www.linkedin.com/in/ai-do/",), ("mailto:ai@example.com",),
        ])
        html = self.client.get("/lien-he").get_data(as_text=True)
        self.assertIn('href="mailto:ai@example.com"', html)
        # LinkedIn hiện thành nút có biểu tượng, email vẫn là dòng chữ.
        self.assertIn('class="social-btn social-linkedin" href="https://www.linkedin.com/in/ai-do/"', html)
        self.assertIn(">ai@example.com<", html)
        item = run_sql("SELECT id FROM contact_links ORDER BY id")[0][0]
        self.post(f"/admin/lien-he/{item}/xoa")
        self.assertNotIn("linkedin", self.client.get("/lien-he").get_data(as_text=True))

    def test_site_does_not_publish_an_address_by_itself(self):
        html = self.client.get("/lien-he").get_data(as_text=True)
        self.assertNotIn("mailto:", html)
        self.assertNotIn("gmail", html)


class ResearchTests(ProfileCase):
    def test_hidden_until_there_is_a_paper(self):
        self.assertIn("working paper", self.client.get("/nghien-cuu").get_data(as_text=True))
        home = self.client.get("/").get_data(as_text=True)
        self.assertNotIn('href="/nghien-cuu"', home)
        self.assertNotIn("data-research", home)
        self.assertIn("Hỏi mình về bài này", home)
        self.assertNotIn("https://hoangphucle.com/nghien-cuu", self.sitemap())

    def test_paper_shows_everywhere(self):
        self.login()
        self.post("/admin/nghien-cuu", title="Bài <một>", role="Tác giả chính", summary="Tóm tắt", link="https://a.vn/b.pdf")
        html = self.client.get("/nghien-cuu").get_data(as_text=True)
        self.assertIn("Bài &lt;một&gt;", html)
        self.assertIn("https://a.vn/b.pdf", html)
        self.assertNotIn("Mình là tác giả chính", html)
        home = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="/nghien-cuu"', home)
        self.assertIn("data-research", home)
        self.assertIn("https://hoangphucle.com/nghien-cuu", self.sitemap())

    def test_bad_values_are_refused(self):
        self.login()
        self.post("/admin/nghien-cuu", title="")
        self.post("/admin/nghien-cuu", title="T", link="javascript:alert(1)")
        self.post("/admin/nghien-cuu", title="x" * (trang.quan_tri_ho_so.PAPER_TITLE_MAX + 1))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM papers")[0][0], 0)


class QuestionTests(ProfileCase):
    def test_add_show_delete(self):
        self.assertIn("quay lại sau", self.client.get("/cau-hoi").get_data(as_text=True))
        self.assertNotIn('href="/ghi-chep"', self.client.get("/").get_data(as_text=True))
        self.login()
        self.post("/admin/cau-hoi", body="Vì sao <lãi> kép?", note="Mình tò mò")
        self.assertIn("Vì sao &lt;lãi&gt; kép?", self.client.get("/cau-hoi").get_data(as_text=True))
        self.assertIn("Vì sao", self.client.get("/ghi-chep").get_data(as_text=True))
        home = self.client.get("/").get_data(as_text=True)
        self.assertIn('href="/ghi-chep"', home)
        self.assertIn("data-questions", home)
        self.assertIn("https://hoangphucle.com/cau-hoi", self.sitemap())
        self.assertIn("Câu hỏi: Vì sao", self.client.get("/feed.xml").get_data(as_text=True))
        item = run_sql("SELECT id FROM questions")[0][0]
        self.post(f"/admin/cau-hoi/{item}/xoa")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM questions")[0][0], 0)

    def test_empty_or_long_is_refused(self):
        self.login()
        self.post("/admin/cau-hoi", body=" ")
        self.post("/admin/cau-hoi", body="x" * (trang.quan_tri.QUESTION_MAX + 1))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM questions")[0][0], 0)


class WeeksTests(ProfileCase):
    def test_week_position(self):
        self.assertEqual(trang.ghi_chep.week_position(date(2000, 1, 1), 2000), (0, 0))
        self.assertEqual(trang.ghi_chep.week_position(date(2026, 10, 31), 2000), (26, 43))
        # 31/12 của năm nhuận là ngày thứ 366, vẫn phải nằm trong 52 ô.
        self.assertEqual(trang.ghi_chep.week_position(date(2024, 12, 31), 2000), (24, 51))

    def test_grid_counts_and_marks(self):
        grid = trang.ghi_chep.life_grid(2000, date(2026, 10, 31), [
            (date(1990, 1, 1), "Trước khi sinh"), (date(2100, 1, 1), "Quá xa"),
            (date(2001, 1, 1), "A"), (date(2001, 1, 2), "B"), (date(2026, 10, 31), "Hôm nay"),
        ])
        cells = [cell for row in grid["rows"] for cell in row["cells"]]
        tags = [tag for tag, _ in cells]
        self.assertEqual(len(grid["rows"]), trang.ghi_chep.LIFE_YEARS)
        self.assertEqual(len(cells), 4160)
        self.assertEqual(grid["lived"], "1.396")
        self.assertEqual(grid["total"], "4.160")
        self.assertEqual(tags.count("s"), 1)
        self.assertEqual(tags.count("u"), 1)
        # Tuần này tính là đã qua, ô mốc thì đứng thay ô thường.
        self.assertEqual(tags.count("i") + tags.count("u") + tags.count("s"), 1396)
        self.assertEqual(grid["rows"][1]["cells"][0], ("u", "A, B"))
        self.assertEqual(grid["rows"][26]["cells"][43], ("s", "Tuần này, Hôm nay"))
        self.assertEqual([mark["label"] for mark in grid["marks"]], ["A", "B", "Hôm nay"])

    def test_old_age_does_not_break_the_grid(self):
        grid = trang.ghi_chep.life_grid(1900, date(2026, 10, 31), [])
        self.assertEqual(grid["lived"], grid["total"])
        self.assertEqual({tag for row in grid["rows"] for tag, _ in row["cells"]}, {"i"})

    def test_hidden_until_the_year_is_filled(self):
        page = self.client.get("/doi-theo-tuan").get_data(as_text=True)
        self.assertIn("quay lại sau", page)
        self.assertNotIn("weeks-row", page)
        home = self.client.get("/").get_data(as_text=True)
        self.assertNotIn('href="/doi-theo-tuan"', home)
        self.assertNotIn("data-weeks", home)
        self.assertNotIn("https://hoangphucle.com/doi-theo-tuan", self.sitemap())

    def test_year_and_marks_from_admin(self):
        self.login()
        for bad in ["abc", "1899", "3000", "²⁰⁰⁰", "20000"]:
            with self.subTest(bad=bad):
                self.post("/admin/nam-sinh", birth_year=bad)
                self.assertEqual(run_sql("SELECT COUNT(*) FROM settings")[0][0], 0)
        self.post("/admin/nam-sinh", birth_year="2000")
        self.post("/admin/moc-doi", on_date="2020-05-01", label='Mốc <"lạ">')
        self.post("/admin/moc-doi", on_date="sai-ngay", label="Không lưu")
        page = self.client.get("/doi-theo-tuan").get_data(as_text=True)
        self.assertIn("Mốc &lt;&#34;lạ&#34;&gt;", page)
        self.assertNotIn('<"lạ">', page)
        self.assertNotIn("Không lưu", page)
        self.assertIn("Dự kiến tốt nghiệp đại học", page)
        self.assertEqual(page.count('<div class="weeks-row'), trang.ghi_chep.LIFE_YEARS)
        self.assertIn('href="/doi-theo-tuan"', self.client.get("/").get_data(as_text=True))
        self.assertIn("https://hoangphucle.com/doi-theo-tuan", self.sitemap())
        self.post("/admin/nam-sinh", birth_year="")
        self.assertNotIn("weeks-row", self.client.get("/doi-theo-tuan").get_data(as_text=True))


class AvatarTests(ProfileCase):
    def test_clean_avatar(self):
        self.assertEqual(trang.quan_tri_ho_so.clean_avatar(" .:\r\n@%#\r\n"), " .:\n@%#")
        for bad in ["", "   \n  ", "<script>", "abc", "@" * (trang.quan_tri_ho_so.AVATAR_MAX_COLS + 1),
                    "\n".join(["@"] * (trang.quan_tri_ho_so.AVATAR_MAX_ROWS + 1))]:
            with self.subTest(bad=bad[:10]):
                self.assertEqual(trang.quan_tri_ho_so.clean_avatar(bad), "")

    def test_save_show_delete(self):
        self.assertNotIn("avatar.txt", self.client.get("/admin/ho-so").get_data(as_text=True))
        self.login()
        self.post("/admin/chan-dung", avatar="<b>")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM settings")[0][0], 0)
        self.post("/admin/chan-dung", avatar=" .:\r\n@#%")
        self.assertEqual(run_sql("SELECT value FROM settings WHERE key = 'avatar'")[0][0], " .:\n@#%")
        home = self.client.get("/").get_data(as_text=True)
        info = re.search(r"data-info='([^']*)'", home).group(1)
        self.assertEqual(json.loads(info.replace("&#39;", "'"))["avatar"], " .:\n@#%")
        self.assertIn(" .:\n@#%", self.client.get("/admin/ho-so").get_data(as_text=True))
        self.post("/admin/chan-dung", xoa="1")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM settings")[0][0], 0)

    def test_photo_field_is_never_sent(self):
        html = (ROOT / "templates" / "admin_profile.html").read_text(encoding="utf-8")
        field = re.search(r'<input id="portrait-file"[^>]*>', html).group(0)
        self.assertNotIn("name=", field)
        self.assertNotIn("multipart", html)


class HuntTests(unittest.TestCase):
    def test_secrets_cannot_be_found_by_tab(self):
        script = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        commands = script[script.index("var commands = {"):script.index("function run(line)")]
        for secret in ['"xinchao"', '"72"', '"ls -a"', '"cat .bi-mat"', '"sudo make me a sandwich"']:
            with self.subTest(secret=secret):
                self.assertIn(f"line: {secret}", script)
                self.assertNotIn(secret, commands)

    def test_privacy_page_tells_the_truth(self):
        html = site.app.test_client().get("/rieng-tu").get_data(as_text=True)
        for word in ["Lời nhắn riêng", "Telegram", "localStorage", "LaTeX Editor", "latex_phien"]:
            with self.subTest(word=word):
                self.assertIn(word, html)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


class NotifierTests(unittest.TestCase):
    def setUp(self):
        # Chạy ngay thay vì mở luồng riêng, để kiểm tra được kết quả.
        patcher = mock.patch.object(telegram.threading, "Thread", side_effect=self.run_now)
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def run_now(target, args, daemon):
        return mock.Mock(start=lambda: target(*args))

    def test_without_config_nothing_is_sent(self):
        with mock.patch.object(telegram.urllib.request, "urlopen") as urlopen:
            for notifier in [telegram.Notifier(), telegram.Notifier(TOKEN, ""), telegram.Notifier("", "1")]:
                self.assertFalse(notifier.enabled)
                self.assertFalse(notifier.notify("Chào"))
        urlopen.assert_not_called()

    def test_sends_with_certificate_checks(self):
        answer = FakeResponse(json.dumps({"ok": True, "result": {}}).encode())
        with mock.patch.object(telegram.urllib.request, "urlopen", return_value=answer) as urlopen:
            self.assertTrue(telegram.Notifier(TOKEN, "42").notify("Chào"))
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, f"https://api.telegram.org/bot{TOKEN}/sendMessage")
        self.assertEqual(json.loads(request.data)["chat_id"], "42")
        self.assertEqual(json.loads(request.data)["text"], "Chào")
        self.assertIsNotNone(urlopen.call_args.kwargs["context"])

    def test_only_one_alert_a_minute(self):
        notifier = telegram.Notifier(TOKEN, "42")
        with mock.patch.object(notifier, "_send") as send, mock.patch.object(telegram.time, "monotonic") as clock:
            clock.return_value = 1000
            self.assertTrue(notifier.notify("Một"))
            clock.return_value = 1000 + telegram.MIN_GAP_SECONDS - 1
            self.assertFalse(notifier.notify("Hai"))
            clock.return_value = 1000 + telegram.MIN_GAP_SECONDS
            self.assertTrue(notifier.notify("Ba"))
        self.assertEqual(send.call_count, 2)

    def test_errors_never_reveal_the_token(self):
        failures = [
            urllib.error.HTTPError(f"https://api.telegram.org/bot{TOKEN}/sendMessage", 401, "x", {}, io.BytesIO()),
            urllib.error.URLError(f"bot{TOKEN}"),
            OSError(TOKEN),
        ]
        for failure in failures:
            with self.subTest(failure=type(failure).__name__):
                with mock.patch.object(telegram.urllib.request, "urlopen", side_effect=failure):
                    with self.assertLogs("site.telegram", logging.WARNING) as logs:
                        self.assertTrue(telegram.Notifier(TOKEN, "42").notify("Chào"))
                self.assertNotIn(TOKEN, "\n".join(logs.output))

    def test_strange_answer_is_an_error(self):
        for body in [b"khong phai json", b"[]", b'{"ok": false}']:
            with self.subTest(body=body):
                with mock.patch.object(telegram.urllib.request, "urlopen", return_value=FakeResponse(body)):
                    with self.assertRaises(telegram.TelegramError):
                        telegram.call(TOKEN, "getMe")


class OwnerAlertTests(ProfileCase):
    def setUp(self):
        super().setUp()
        self.alerts = mock.Mock(enabled=True)
        patcher = mock.patch.object(dich_vu, "telegram_client", self.alerts)
        patcher.start()
        self.addCleanup(patcher.stop)

    def send_public(self, **fields):
        data = {"csrf_token": self.token(), "name": "Lan", "message": "Chào bạn", **fields}
        return self.client.post("/so-luu-but", data=data, headers={"CF-Connecting-IP": IP})

    def test_alert_has_counts_but_no_visitor_words(self):
        self.send_private(name="Tên Riêng", message="Nội dung kín", reply_to="kin@example.com")
        self.send_public(name="Lan", message="Lời công khai")
        self.assertEqual(self.alerts.notify.call_count, 2)
        for call in self.alerts.notify.call_args_list:
            text = call.args[0]
            for private in ["Tên Riêng", "Nội dung", "kin@example.com", "Lan", "Lời công khai"]:
                self.assertNotIn(private, text)
            self.assertIn("/admin", text)
        self.assertIn("Chờ duyệt: 1. Lời nhắn riêng đang lưu: 1.", self.alerts.notify.call_args.args[0])

    def test_no_alert_for_robots_or_refused_messages(self):
        self.send_private(website="spam")
        self.send_private(name="")
        self.send_public(website="spam")
        self.send_public(message="https://a.vn")
        self.alerts.notify.assert_not_called()

    def test_admin_page_says_if_it_is_on(self):
        self.login()
        self.assertIn("Đang bật", self.client.get("/admin/ho-so").get_data(as_text=True))
        self.alerts.enabled = False
        self.assertIn("telegram_setup.py", self.client.get("/admin/ho-so").get_data(as_text=True))


class SetupScriptTests(unittest.TestCase):
    def test_token_goes_through_stdin_only(self):
        done = mock.Mock(returncode=0, stdout="2\n")
        with mock.patch.object(telegram_setup.subprocess, "run", return_value=done) as run:
            telegram_setup.write_env_on_mini(TOKEN, 42)
        self.assertNotIn(TOKEN, " ".join(run.call_args.args[0]))
        self.assertEqual(run.call_args.kwargs["input"], f"TELEGRAM_BOT_TOKEN={TOKEN}\nTELEGRAM_CHAT_ID=42\n")

    def test_failed_write_stops_the_script(self):
        done = mock.Mock(returncode=1, stdout="")
        with mock.patch.object(telegram_setup.subprocess, "run", return_value=done):
            with self.assertRaises(SystemExit):
                telegram_setup.write_env_on_mini(TOKEN, 42)

    def test_finds_only_a_private_chat_the_owner_confirms(self):
        updates = [
            {"update_id": 1, "message": {"chat": {"id": -5, "type": "group"}}},
            {"update_id": 2, "message": {"chat": {"id": 7, "type": "private", "first_name": "Người lạ"}}},
            {"update_id": 3, "message": {"chat": {"id": 8, "type": "private", "first_name": "Chính chủ"}}},
        ]
        with mock.patch.object(telegram, "call", return_value=updates), \
                mock.patch("builtins.input", side_effect=["k", "c"]) as ask:
            self.assertEqual(telegram_setup.find_chat(TOKEN), 8)
        self.assertEqual(ask.call_count, 2)

    def test_token_shape(self):
        self.assertTrue(telegram_setup.TOKEN_SHAPE.fullmatch(TOKEN))
        for bad in ["", "abc", "123:ngan", "chu:mot-ma-gia-chi-de-thu-0123456789"]:
            with self.subTest(bad=bad):
                self.assertFalse(telegram_setup.TOKEN_SHAPE.fullmatch(bad))


if __name__ == "__main__":
    unittest.main()
