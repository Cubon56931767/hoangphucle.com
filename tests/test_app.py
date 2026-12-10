"""Kiểm tra tự động. Chạy: .venv/bin/python -m unittest discover -s tests"""
import os
import re
import sqlite3
import sys
import tempfile
import unicodedata
import unittest
from unittest import mock
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
(BASE_DIR / "tmp").mkdir(exist_ok=True)
_tmp = tempfile.TemporaryDirectory(dir=BASE_DIR / "tmp")

TEST_PASSWORD = "mat-khau-chi-de-thu-0123456789"
os.environ.update(
    SECRET_KEY="khoa-chi-de-thu-0123456789-0123456789",
    ADMIN_PASSWORD=TEST_PASSWORD,
    COOKIE_SECURE="0",
    SITE_DB_PATH=str(Path(_tmp.name) / "test.db"),
    # Khi chạy trên máy thật, kiểm thử không được đọc file tin thật hay dùng tài khoản Spotify thật.
    PUBLIC_READING_PATH=str(Path(_tmp.name) / "khong-co.json"),
    SPOTIFY_CLIENT_ID="",
    SPOTIFY_REFRESH_TOKEN="",
    MARKET_ENABLED="0",
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_CHAT_ID="",
    # Máy bay, bão, ISS, Polymarket, Cloudflare Radar: kiểm thử không gọi mạng thật (nguon_ngoai.py).
    NGUON_NGOAI="tat",
    CLOUDFLARE_RADAR_TOKEN="",
    SERPAPI_KEY="",
)
sys.path.insert(0, str(BASE_DIR))

import app as site  # noqa: E402
import trang  # noqa: E402
import viec_nen  # noqa: E402
import trang.chinh

IP = "203.0.113.9"
# Mọi module của trang: lõi app.py, các module trong trang/ và các việc chạy nền.
SITE_MODULES = (site, *trang.nap_het(), viec_nen)


class patch_site:
    """Như mock.patch.object(site, name, ...), nhưng thay ở mọi module của trang đang giữ cùng đối tượng đó.

    Các module trong trang/ nhập hàm dùng chung bằng `from app import ...`, nên mỗi module có tên riêng trỏ tới hàm ấy.
    Thay ở app.py thôi thì các module đó vẫn gọi hàm cũ. Dùng được với `with`, `ExitStack` hay start() và stop().
    """

    def __init__(self, name, new=mock.DEFAULT, **kwargs):
        self.name, self.new, self.kwargs, self.patchers = name, new, kwargs, []

    def start(self):
        found = [module for module in SITE_MODULES if self.name in vars(module)]
        if not found:
            raise AttributeError(f"Không module nào của trang có tên {self.name}")
        original = vars(found[0])[self.name]
        new = mock.MagicMock(**self.kwargs) if self.new is mock.DEFAULT else self.new
        for module in found:
            if vars(module)[self.name] is original:
                patcher = mock.patch.object(module, self.name, new)
                patcher.start()
                self.patchers.append(patcher)
        return new

    def stop(self):
        while self.patchers:
            self.patchers.pop().stop()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
        return False


def run_sql(sql, *params):
    db = sqlite3.connect(site.DB_PATH)
    try:
        rows = db.execute(sql, params).fetchall()
        db.commit()
        return rows
    finally:
        db.close()


def token_from(html):
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


class SiteTestCase(unittest.TestCase):
    def setUp(self):
        self.client = site.app.test_client()
        # Trình duyệt thật luôn gửi ngôn ngữ; thiếu thì loc_bot.py coi là máy.
        self.client.environ_base["HTTP_ACCEPT_LANGUAGE"] = "vi-VN,vi;q=0.9"
        run_sql("DELETE FROM messages")
        run_sql("DELETE FROM attempts")
        run_sql("DELETE FROM now_log")
        run_sql("UPDATE now_fields SET value = '', updated_at = NULL")

    def seen(self, path="/", headers=None, client=None):
        """Mở trang như người thật: trình duyệt gửi ngôn ngữ, rồi JavaScript của trang báo "đang xem" ngay
        (/hien-dien.json), lúc đó lượt xem mới được cộng (loc_bot.py)."""
        client = client or self.client
        headers = {"Accept-Language": "vi-VN,vi;q=0.9", **(headers or {})}
        response = client.get(path, headers=headers)
        client.get("/hien-dien.json", query_string={"o": path.split("?")[0]}, headers=headers)
        return response

    def token(self, path="/so-luu-but", client=None):
        return token_from((client or self.client).get(path).get_data(as_text=True))

    def post_entry(self, name="Lan", message="Chào bạn", ip=IP, client=None, **extra):
        client = client or self.client
        data = {"csrf_token": self.token(client=client), "name": name, "message": message}
        data.update(extra)
        return client.post("/so-luu-but", data=data, headers={"CF-Connecting-IP": ip})

    def login(self, password=TEST_PASSWORD, ip=IP, client=None):
        client = client or self.client
        return client.post(
            "/admin/login",
            data={"csrf_token": self.token("/admin", client=client), "password": password},
            headers={"CF-Connecting-IP": ip},
        )

    def admin_post(self, path, **data):
        data["csrf_token"] = self.token("/admin")
        return self.client.post(path, data=data)

    def only_message_id(self):
        return run_sql("SELECT id FROM messages")[0][0]


class PublicPageTests(SiteTestCase):
    def test_pages_open(self):
        for path, text in [
            ("/", "Hoàng Phúc"),
            ("/dang-dien-ra", "Đang nghe"),
            ("/so-luu-but", "Sổ lưu bút"),
            ("/admin", "Mật khẩu"),
        ]:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertIn(text, response.get_data(as_text=True), path)

    def test_missing_page_is_friendly(self):
        response = self.client.get("/khong-co")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Không tìm thấy", response.get_data(as_text=True))

    def test_home_sets_no_cookie(self):
        self.assertNotIn("Set-Cookie", self.client.get("/").headers)

    def test_static_links_carry_a_version(self):
        html = self.client.get("/").get_data(as_text=True)
        for name in ["style.css", "site.js", "rain.js", "favicon.svg"]:
            match = re.search(rf"/static/{re.escape(name)}\?v=(\d+)", html)
            self.assertIsNotNone(match, name)
            self.assertEqual(self.client.get(f"/static/{name}?v={match.group(1)}").status_code, 200)

    def test_favicon_ico_for_browsers_that_ask_for_it(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/x-icon")
        self.assertTrue(response.data.startswith(b"\x00\x00\x01\x00"))
        self.assertEqual(response.headers["Cache-Control"], "public, max-age=86400")
        response.close()
        self.assertIn('href="/favicon.ico"', self.client.get("/").get_data(as_text=True))

    def test_empty_feed_is_dated_on_launch_day(self):
        with patch_site("feed_entries", return_value=[]):
            feed = self.client.get("/feed.xml").get_data(as_text=True)
        self.assertIn(f"<updated>{site.SITE_LAUNCH.isoformat()}T00:00:00+00:00</updated>", feed)

    def test_security_headers(self):
        headers = self.client.get("/").headers
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_unknown_host_is_rejected(self):
        response = self.client.get("/", headers={"Host": "evil.example"})
        self.assertEqual(response.status_code, 400)

    def test_public_host_is_accepted(self):
        response = self.client.get("/", headers={"Host": "hoangphucle.com"})
        self.assertEqual(response.status_code, 200)

    def test_old_live_host_is_rejected(self):
        response = self.client.get("/", headers={"Host": "live.hoangphucle.com"})
        self.assertEqual(response.status_code, 400)

    def test_www_redirects_to_root_domain(self):
        response = self.client.get("/so-luu-but?trang=2", headers={"Host": "www.hoangphucle.com"})
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers["Location"], "https://hoangphucle.com/so-luu-but?trang=2")
        response = self.client.get("/", headers={"Host": "www.hoangphucle.com"})
        self.assertEqual(response.headers["Location"], "https://hoangphucle.com/")

    def test_plain_http_visitors_go_to_https(self):
        response = self.client.get(
            "/so-luu-but?trang=2",
            headers={"Host": "hoangphucle.com", "CF-Visitor": '{"scheme":"http"}'},
        )
        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers["Location"], "https://hoangphucle.com/so-luu-but?trang=2")

    def test_https_visitors_stay(self):
        response = self.client.get(
            "/", headers={"Host": "hoangphucle.com", "CF-Visitor": '{"scheme":"https"}'}
        )
        self.assertEqual(response.status_code, 200)

    def test_oversized_request_is_rejected(self):
        response = self.client.post("/so-luu-but", data={"message": "x" * 20000})
        self.assertEqual(response.status_code, 413)


class GuestbookTests(SiteTestCase):
    def test_message_waits_for_approval(self):
        response = self.post_entry(message="Lời nhắn chờ duyệt")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(run_sql("SELECT status FROM messages"), [("pending",)])
        self.assertNotIn("Lời nhắn chờ duyệt", self.client.get("/so-luu-but").get_data(as_text=True))

    def test_thank_you_shows_after_sending(self):
        self.post_entry()
        self.assertIn("Cảm ơn bạn", self.client.get("/so-luu-but").get_data(as_text=True))

    def test_html_is_escaped_in_public_and_admin(self):
        attack = "<script>alert(1)</script><img src=x onerror=alert(1)>"
        self.post_entry(name="<b>Lan</b>", message=attack)
        self.login()
        admin_html = self.client.get("/admin").get_data(as_text=True)
        self.assertNotIn("<script>alert", admin_html)
        self.assertIn("&lt;script&gt;", admin_html)
        self.assertNotIn("<b>Lan</b>", admin_html)
        self.admin_post(f"/admin/messages/{self.only_message_id()}/approve")
        public_html = self.client.get("/so-luu-but").get_data(as_text=True)
        self.assertNotIn("<script>alert", public_html)
        self.assertNotIn("<img src=x", public_html)
        self.assertIn("&lt;script&gt;", public_html)

    def test_length_limits(self):
        self.assertEqual(self.post_entry(name="a" * site.NAME_MAX).status_code, 302)
        self.assertEqual(self.post_entry(message="a" * site.MESSAGE_MAX).status_code, 302)
        run_sql("DELETE FROM messages")
        run_sql("DELETE FROM attempts")
        self.assertEqual(self.post_entry(name="a" * (site.NAME_MAX + 1)).status_code, 400)
        self.assertEqual(self.post_entry(message="a" * (site.MESSAGE_MAX + 1)).status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages"), [(0,)])

    def test_empty_fields_are_rejected(self):
        self.assertEqual(self.post_entry(name="   ").status_code, 400)
        self.assertEqual(self.post_entry(message=" \n ").status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages"), [(0,)])

    def test_text_is_kept_after_an_error(self):
        response = self.post_entry(message="xem http://a.b nhé")
        self.assertIn("xem http://a.b nhé", response.get_data(as_text=True))

    def test_honeypot_pretends_success_but_saves_nothing(self):
        response = self.post_entry(website="http://spam.example")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages"), [(0,)])

    def test_links_are_rejected(self):
        for text in [
            "http://example.com",
            "HTTPS://EXAMPLE.COM/abc",
            "hxxp://example.com",
            "ftp://example.org",
            "www.example.xyz",
            "vào example.com nhé",
            "vào example.vn nhé",
            "example . com",
            "example[dot]com",
            "example dot com",
            "t.co/abc",
            "bit.ly/abc",
            "exam​ple.com",
            "example．com",
            "ｅｘａｍｐｌｅ.ｃｏｍ",
            "<a href=x>bấm</a>",
            "[bấm](x)",
            "mailto:a@b",
            "1.2.3.4",
        ]:
            with self.subTest(text=text):
                run_sql("DELETE FROM attempts")
                response = self.post_entry(message=text)
                self.assertEqual(response.status_code, 400)
                self.assertIn("đường link", response.get_data(as_text=True))
        self.assertEqual(self.post_entry(name="example.com").status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages"), [(0,)])

    def test_normal_vietnamese_is_not_mistaken_for_a_link(self):
        for text in [
            "Mình ở TP.HCM, ghé chơi nhé!",
            "Mình ở TP.HCM/Đà Nẵng",
            "Sách, phim, nhạc, v.v. đều hay.",
            "Cảm ơn. Top 1 luôn nhé",
            "Hay lắm. Live show khi nào?",
            "Điểm 8.75/10 nha",
            "Hay quá!Ai cũng thích.",
            "Chúc mừng năm mới 🎉👨‍👩‍👧",
        ]:
            with self.subTest(text=text):
                run_sql("DELETE FROM attempts")
                self.assertEqual(self.post_entry(message=text).status_code, 302)

    def test_vietnamese_is_stored_in_composed_form(self):
        self.post_entry(name=unicodedata.normalize("NFD", "Hoàng Phúc"))
        self.assertEqual(run_sql("SELECT name FROM messages"), [("Hoàng Phúc",)])

    def test_control_characters_are_removed(self):
        self.post_entry(message="Chào\x00 bạn‮ nhé")
        self.assertEqual(run_sql("SELECT body FROM messages"), [("Chào bạn nhé",)])

    def test_rate_limit_is_per_visitor(self):
        for _ in range(5):
            self.assertEqual(self.post_entry().status_code, 302)
        blocked = self.post_entry(message="Lần thứ sáu")
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Lần thứ sáu", blocked.get_data(as_text=True))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages"), [(5,)])
        self.assertEqual(self.post_entry(ip="203.0.113.10").status_code, 302)

    def test_rate_limit_daily_cap(self):
        now = site.time.time()
        visitor = None
        self.post_entry()
        visitor = run_sql("SELECT visitor FROM attempts")[0][0]
        for _ in range(19):
            run_sql(
                "INSERT INTO attempts (scope, visitor, at) VALUES ('guestbook', ?, ?)",
                visitor,
                now - 3600,
            )
        self.assertEqual(self.post_entry().status_code, 429)

    def test_rate_limit_counts_failed_tries_and_honeypot(self):
        for _ in range(3):
            self.post_entry(message="http://a.com")
        for _ in range(2):
            self.post_entry(website="robot")
        self.assertEqual(self.post_entry().status_code, 429)

    def test_invalid_cf_header_falls_back_to_real_address(self):
        for _ in range(5):
            self.post_entry(ip="không phải IP")
        self.assertEqual(self.post_entry(ip="cũng không phải").status_code, 429)
        self.assertEqual(self.post_entry(ip="127.0.0.1").status_code, 429)

    def test_ipv6_neighbours_share_a_limit(self):
        for number in range(5):
            self.assertEqual(self.post_entry(ip=f"2001:db8:1:2::{number + 1}").status_code, 302)
        self.assertEqual(self.post_entry(ip="2001:db8:1:2::ff").status_code, 429)
        self.assertEqual(self.post_entry(ip="2001:db8:1:3::1").status_code, 302)

    def test_real_addresses_are_not_stored(self):
        self.post_entry()
        stored = run_sql("SELECT visitor FROM attempts")[0][0]
        self.assertNotIn(IP, stored)

    def test_missing_or_wrong_csrf_is_rejected(self):
        data = {"name": "Lan", "message": "Chào"}
        self.assertEqual(self.client.post("/so-luu-but", data=data).status_code, 400)
        self.client.get("/so-luu-but")
        data["csrf_token"] = "sai"
        self.assertEqual(self.client.post("/so-luu-but", data=data).status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages"), [(0,)])

    def test_pending_queue_has_a_cap(self):
        for _ in range(trang.chinh.PENDING_MAX):
            run_sql(
                "INSERT INTO messages (name, body, created_at) VALUES ('a', 'b', ?)",
                site.utc_now(),
            )
        self.assertEqual(self.post_entry().status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages"), [(trang.chinh.PENDING_MAX,)])


class AdminTests(SiteTestCase):
    def test_disguised_admin_paths_are_refused(self):
        for raw_path, path in [
            ("/%61dmin", "/admin"),
            ("/a%64min", "/admin"),
            ("/admi%6E/login", "/admin/login"),
            ("/%61dmin?x=1", "/admin"),
            ("//admin", "/admin"),
        ]:
            with self.subTest(raw_path=raw_path):
                response = self.client.get(path, environ_overrides={"REQUEST_URI": raw_path})
                self.assertEqual(response.status_code, 404)
                self.assertNotIn("csrf_token", response.get_data(as_text=True))
        self.assertEqual(self.client.get("/%61dmin").status_code, 404)

    def test_plain_admin_path_still_works(self):
        response = self.client.get("/admin", environ_overrides={"REQUEST_URI": "/admin?x=1"})
        self.assertEqual(response.status_code, 200)

    def test_actions_need_login(self):
        self.post_entry()
        message_id = self.only_message_id()
        token = self.token("/admin")
        for path in [
            f"/admin/messages/{message_id}/approve",
            f"/admin/messages/{message_id}/delete",
            "/admin/now",
        ]:
            response = self.client.post(path, data={"csrf_token": token, "listening": "x"})
            self.assertEqual(response.status_code, 302, path)
        self.assertEqual(run_sql("SELECT status FROM messages"), [("pending",)])
        self.assertEqual(run_sql("SELECT value FROM now_fields WHERE key = 'listening'"), [("",)])

    def test_wrong_password(self):
        response = self.login("sai-mat-khau")
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("Chờ duyệt", self.client.get("/admin").get_data(as_text=True))

    def test_lockout_blocks_even_the_right_password(self):
        for _ in range(5):
            self.assertEqual(self.login("sai-mat-khau").status_code, 401)
        self.assertEqual(self.login().status_code, 429)
        self.assertNotIn("Chờ duyệt", self.client.get("/admin").get_data(as_text=True))
        other = site.app.test_client()
        self.assertEqual(self.login(ip="203.0.113.77", client=other).status_code, 302)

    def test_good_login_resets_wrong_tries(self):
        for _ in range(4):
            self.login("sai-mat-khau")
        self.assertEqual(self.login().status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM attempts WHERE scope = 'login'"), [(0,)])

    def test_approve_publishes_the_message(self):
        self.post_entry(message="Duyệt tôi đi")
        self.login()
        self.assertIn("Duyệt tôi đi", self.client.get("/admin").get_data(as_text=True))
        response = self.admin_post(f"/admin/messages/{self.only_message_id()}/approve")
        self.assertEqual(response.status_code, 302)
        anonymous = site.app.test_client()
        self.assertIn("Duyệt tôi đi", anonymous.get("/so-luu-but").get_data(as_text=True))

    def test_delete_removes_the_message(self):
        self.post_entry(message="Xoá tôi đi")
        self.login()
        self.admin_post(f"/admin/messages/{self.only_message_id()}/delete")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages"), [(0,)])

    def test_now_fields_are_saved_and_escaped(self):
        self.login()
        self.admin_post("/admin/now", listening="Nhạc <i>Trịnh</i>", reading="Dế Mèn", working_on="")
        html = site.app.test_client().get("/dang-dien-ra").get_data(as_text=True)
        self.assertIn("Nhạc &lt;i&gt;Trịnh&lt;/i&gt;", html)
        self.assertIn("Dế Mèn", html)
        self.assertIn("Chưa cập nhật", html)
        self.assertIn("Cập nhật lần cuối", html)
        self.assertNotIn("Trước đó", html)

    def test_now_history_tracks_previous_updates_and_can_delete(self):
        self.login()
        self.admin_post("/admin/now", listening="", reading="Dế Mèn", working_on="Ôn thi")
        self.admin_post("/admin/now", listening="", reading="Số Đỏ", working_on="Viết khoá luận")
        html = site.app.test_client().get("/dang-dien-ra").get_data(as_text=True)
        self.assertIn("Trước đó", html)
        self.assertIn("Dế Mèn", html)
        self.assertIn("Ôn thi", html)
        log_id = run_sql("SELECT id FROM now_log WHERE reading = 'Dế Mèn'")[0][0]
        self.admin_post(f"/admin/nhat-ky-now/{log_id}/xoa")
        self.assertNotIn("Dế Mèn", site.app.test_client().get("/dang-dien-ra").get_data(as_text=True))

    def test_now_field_length_limit(self):
        self.login()
        self.admin_post("/admin/now", listening="a" * (site.NOW_VALUE_MAX + 1))
        self.assertEqual(run_sql("SELECT value FROM now_fields WHERE key = 'listening'"), [("",)])

    def test_admin_actions_need_csrf(self):
        self.post_entry()
        self.login()
        message_id = self.only_message_id()
        response = self.client.post(f"/admin/messages/{message_id}/delete")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages"), [(1,)])

    def test_logout(self):
        self.login()
        self.assertIn("Chờ duyệt", self.client.get("/admin").get_data(as_text=True))
        self.admin_post("/admin/logout")
        self.assertNotIn("Chờ duyệt", self.client.get("/admin").get_data(as_text=True))

    def test_admin_session_ends_12_hours_after_login_even_when_busy(self):
        self.login()
        with self.client.session_transaction() as saved:
            saved["admin_since"] -= site.ADMIN_SESSION_MAX + 1
        self.assertNotIn("Chờ duyệt", self.client.get("/admin").get_data(as_text=True))

    def test_session_without_login_time_must_log_in_again(self):
        self.login()
        with self.client.session_transaction() as saved:
            del saved["admin_since"]
        self.assertNotIn("Chờ duyệt", self.client.get("/admin").get_data(as_text=True))

    def test_logout_also_ends_a_copied_cookie(self):
        self.login()
        thief = site.app.test_client()
        with self.client.session_transaction() as saved:
            copied = dict(saved)
        with thief.session_transaction() as stolen:
            stolen.update(copied)
        self.assertIn("Chờ duyệt", thief.get("/admin").get_data(as_text=True))
        self.admin_post("/admin/logout")
        self.assertNotIn("Chờ duyệt", thief.get("/admin").get_data(as_text=True))
        self.login()
        self.assertIn("Chờ duyệt", self.client.get("/admin").get_data(as_text=True))

    def test_stranger_cannot_log_the_admin_out(self):
        self.login()
        stranger = site.app.test_client()
        stranger.post("/admin/logout", data={"csrf_token": self.token("/admin", client=stranger)})
        self.assertIn("Chờ duyệt", self.client.get("/admin").get_data(as_text=True))

    def test_session_cookie_flags(self):
        cookie = self.client.get("/admin").headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_admin_is_not_cached_or_indexed(self):
        headers = self.client.get("/admin").headers
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("noindex", headers["X-Robots-Tag"])


if __name__ == "__main__":
    unittest.main()
