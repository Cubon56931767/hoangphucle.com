"""Kiểm thử các lỗ hổng và lỗi tìm được trong đợt rà soát bảo mật ngày 16/11/2026. Mỗi lớp ứng với một lỗi đã sửa."""
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import bangtin
import garden
import phan_tich
import tro_ly
import vi_mo
import weather
from test_app import IP, SiteTestCase, run_sql, site
from test_phan_tich import BODY, SLUG, InboxCase, front
import trang.chinh
import viec_nen

ROOT = Path(__file__).resolve().parent.parent


class HugeNumberInPathTests(SiteTestCase):
    """Số trong đường dẫn lớn hơn số nguyên của SQLite từng làm máy chủ báo lỗi 500."""

    def test_huge_id_is_404_not_500(self):
        token = self.token()
        for path in ("/du-doan/99999999999999999999/doan", "/so-luu-but/99999999999999999999/tha-tim"):
            response = self.client.post(path, data={"csrf_token": token, "prob": "50"},
                                        headers={"CF-Connecting-IP": IP})
            self.assertEqual(response.status_code, 404, path)

    def test_normal_ids_still_route(self):
        self.assertEqual(self.client.get("/nam/2026").status_code, 200)
        self.assertEqual(self.client.get("/nam/99999999999999999999").status_code, 404)


class WwwRedirectTests(SiteTestCase):
    """www.hoangphucle.com chuyển sang hoangphucle.com: đường dẫn có ký tự xuống dòng từng gây lỗi 500."""

    def test_newline_in_path_is_encoded(self):
        response = self.client.get("/%0d%0aSet-Cookie:%20x=1", base_url="http://www.hoangphucle.com")
        self.assertEqual(response.status_code, 301)
        location = response.headers["Location"]
        self.assertTrue(location.startswith("https://hoangphucle.com/"))
        self.assertNotIn("\n", location)
        self.assertNotIn("\r", location)
        self.assertNotIn("x=1", " ".join(response.headers.getlist("Set-Cookie")))

    def test_query_is_kept_and_host_is_fixed(self):
        response = self.client.get("/tim?q=a%26b", base_url="http://www.hoangphucle.com")
        self.assertEqual(response.headers["Location"], "https://hoangphucle.com/tim?q=a%26b")
        response = self.client.get("/", base_url="http://www.hoangphucle.com")
        self.assertEqual(response.headers["Location"], "https://hoangphucle.com/")


class StockRedirectTests(SiteTestCase):
    """/thi-truong/fpt chuyển sang mã viết hoa. Trước đây ?code=... hay ?_method=... làm url_for lỗi 500."""

    def test_unknown_query_keys_are_dropped(self):
        response = self.client.get("/thi-truong/fpt?code=x&_method=POST&_external=1&_scheme=https&khung=3n&ky=quy")
        self.assertEqual(response.status_code, 301)
        location = response.headers["Location"]
        self.assertTrue(location.startswith("/thi-truong/FPT?"), location)
        self.assertIn("khung=3n", location)
        self.assertIn("ky=quy", location)
        for bad in ("code=", "_method", "_external", "_scheme"):
            self.assertNotIn(bad, location)


class GuestbookLetterDateTests(SiteTestCase):
    """Thư gửi tương lai: ngày mở phải lưu dạng YYYY-MM-DD, vì câu SQL so ngày bằng chuỗi."""

    def test_basic_iso_date_is_normalised(self):
        opens = site.today_vn() + timedelta(days=40)
        basic = opens.strftime("%Y%m%d")
        try:
            date.fromisoformat(basic)
        except ValueError:
            self.skipTest("Bản Python này không nhận ngày dạng YYYYMMDD.")
        response = self.post_entry(open_on=basic)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(run_sql("SELECT open_on FROM messages")[0][0], opens.isoformat())


class WeatherAbuseTests(SiteTestCase):
    """/song.json?thoi-tiet=1&lat=..&lon=..: mỗi toạ độ mới là một lần máy chủ gọi Open-Meteo và đứng chờ tới 3 giây.
    Người lạ gửi toạ độ liên tục từng bắt máy chủ gọi ra ngoài không giới hạn và chiếm hết luồng phục vụ."""

    def setUp(self):
        super().setUp()
        self.calls = []

        def fake_fetch(lat, lon, label):
            self.calls.append((lat, lon))
            return {"city": label, "temp_c": 25.0, "code": 0, "desc": "Trời quang", "live": True}

        patcher = mock.patch.object(weather, "fetch_open_meteo", side_effect=fake_fetch)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.reset()
        self.addCleanup(self.reset)

    @staticmethod
    def reset():
        with weather._lock:
            weather._cache.clear()
            weather._workers.clear()
            weather._spent.clear()

    def test_one_visitor_cannot_make_endless_lookups(self):
        for number in range(15):
            self.client.get(f"/song.json?thoi-tiet=1&lat={20 + number / 10:.2f}&lon=105.5",
                            headers={"CF-Connecting-IP": IP})
        self.assertLessEqual(len(self.calls), trang.chinh.WEATHER_LIMITS[0][0])
        # Khách khác vẫn hỏi được.
        before = len(self.calls)
        data = self.client.get("/song.json?thoi-tiet=1&lat=21.03&lon=105.85",
                               headers={"CF-Connecting-IP": "198.51.100.7"}).get_json()
        self.assertEqual(len(self.calls), before + 1)
        self.assertEqual(data["weather"]["temp_c"], 25.0)

    def test_global_budget_caps_outbound_calls(self):
        for number in range(weather.FETCH_BUDGET + 15):
            weather.current(f"{-40 + number / 10:.2f}", "20", allow_network=True)
        deadline = time.time() + 5
        while weather._workers and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(self.calls), weather.FETCH_BUDGET)

    def test_only_one_request_waits_on_open_meteo(self):
        release = threading.Event()

        def slow_fetch(lat, lon, label):
            release.wait(5)
            return {"city": label, "temp_c": 30.0, "code": 0, "desc": "Trời quang", "live": True}

        weather.fetch_open_meteo.side_effect = slow_fetch
        self.assertTrue(weather._sync_gate.acquire(blocking=False))  # Giả như đã có một lượt đang chờ.
        try:
            started = time.monotonic()
            result = weather.current("35.00", "139.00", allow_network=True)
            self.assertLess(time.monotonic() - started, 1)
            self.assertIsNone(result["temp_c"])
        finally:
            weather._sync_gate.release()
            release.set()


class InboxLinkTests(InboxCase):
    """Hộp chờ phân tích chép hình thẳng ra static/. Symlink hay hard link trỏ tới .env hay cơ sở dữ liệu
    từng có thể bị chép ra trang công khai dưới tên một tấm hình."""

    def secret(self):
        path = Path(self.tmp.name) / "bi-mat.env"
        path.write_text("SECRET_KEY=khong-duoc-lo\n", encoding="utf-8")
        return path

    def assert_secret_not_published(self):
        for path in Path(self.images).rglob("*"):
            if path.is_file():
                self.assertNotIn(b"khong-duoc-lo", path.read_bytes(), path)

    def test_symlinked_image_is_rejected(self):
        folder = self.drop(front() + BODY)
        (folder / "bi-mat.png").symlink_to(self.secret())
        events = phan_tich.xu_ly_hop_cho()
        self.assertEqual(events[0][:2], ("loi", SLUG))
        self.assertIn("symlink", " ".join(events[0][2]))
        self.assert_secret_not_published()
        self.assertEqual(self.client.get(f"/phan-tich/{SLUG}").status_code, 404)

    def test_hard_linked_image_is_rejected(self):
        folder = self.drop(front() + BODY)
        os.link(self.secret(), folder / "hinh-2.png")
        events = phan_tich.xu_ly_hop_cho()
        self.assertEqual(events[0][:2], ("loi", SLUG))
        self.assert_secret_not_published()

    def test_symlinked_post_file_is_rejected(self):
        folder = self.drop(front() + BODY)
        real = Path(self.tmp.name) / "bai-that.md"
        (folder / "bai.md").rename(real)
        (folder / "bai.md").symlink_to(real)
        events = phan_tich.xu_ly_hop_cho()
        self.assertEqual(events[0][:2], ("loi", SLUG))
        self.assertFalse((phan_tich.bai_dir() / f"{SLUG}.md").exists())

    def test_symlinked_folder_does_not_get_written_into(self):
        outside = Path(self.tmp.name) / "ngoai-hop-cho" / SLUG
        outside.mkdir(parents=True)
        self.image(folder=outside)
        (outside / "bai.md").write_text(front() + BODY, encoding="utf-8")
        (outside / "XONG").write_text("", encoding="utf-8")
        (self.inbox / SLUG).symlink_to(outside, target_is_directory=True)
        events = phan_tich.xu_ly_hop_cho()
        self.assertEqual(events[0][:2], ("loi", SLUG))
        self.assertFalse((outside / "loi.txt").exists())
        self.assertTrue((phan_tich.loi_dir() / f"{SLUG}-loi.txt").is_file())
        self.assertFalse((self.images / SLUG).exists())

    def test_normal_folder_still_publishes(self):
        self.drop(front() + BODY)
        self.assertEqual(phan_tich.xu_ly_hop_cho(), [("dang", SLUG, [])])
        self.assertTrue((self.images / SLUG / "hinh-1.png").is_file())

    def test_read_plain_refuses_links(self):
        secret = self.secret()
        link = Path(self.tmp.name) / "link.png"
        link.symlink_to(secret)
        self.assertIsNone(phan_tich._read_plain(link, 1024))
        self.assertEqual(phan_tich._read_plain(secret, 1024), secret.read_bytes())
        self.assertIsNone(phan_tich._read_plain(secret, 5))


class MacroFeedLinkTests(unittest.TestCase):
    def test_symlinked_feed_is_not_read(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            inbox = root / "phan-tich-cho"
            inbox.mkdir()
            real = root / "that.json"
            today = date(2026, 11, 16)
            real.write_text(json.dumps({"cpi": {"value": "3,2%", "as_of": "2026-11-10", "source": "GSO"}}),
                            encoding="utf-8")
            (inbox / vi_mo.FEED_FILE).symlink_to(real)
            db = sqlite3.connect(":memory:")
            db.executescript(vi_mo.SCHEMA)
            saved, errors = vi_mo.take_feed(inbox, db, today, "2026-11-16T00:00:00+00:00")
            self.assertEqual(saved, 0)
            self.assertIn("symlink", errors[0])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM macro_manual").fetchone()[0], 0)


class TelegramPoisonTests(unittest.TestCase):
    """Một lệnh Telegram ném lỗi từng làm offset không được lưu: cả loạt tin bị xử lý lại mỗi 30 giây,
    lệnh đứng trước (như /hoc) bị ghi trùng nhiều lần."""

    def setUp(self):
        self.db = viec_nen.raw_db()
        self.addCleanup(self.db.close)
        self.db.execute("DELETE FROM til")
        self.addCleanup(lambda: self.db.execute("DELETE FROM til"))

    def update(self, number, text):
        return {"update_id": number, "message": {"chat": {"id": 42, "type": "private"}, "from": {"id": 42},
                                                  "date": int(time.time()), "text": text}}

    def test_failing_command_does_not_block_offset(self):
        replies = []

        def boom(db, rest, now):
            raise sqlite3.OperationalError("database is locked")

        offset = bangtin.process_updates(
            self.db, [self.update(7, "Đang ôn thi"), self.update(8, "/hong"), self.update(9, "/ds")],
            "42", replies.append, commands={"hong": boom},
        )
        self.assertEqual(offset, 10)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM board_messages WHERE body = 'Đang ôn thi'").fetchone()[0], 1)
        self.assertIn("gặp lỗi", replies[1])
        self.assertEqual(len(replies), 3)

    def test_huge_number_in_command_does_not_raise(self):
        replies = []
        offset = bangtin.process_updates(self.db, [self.update(3, "/xoa 99999999999999999999999")], "42",
                                         replies.append)
        self.assertEqual(offset, 4)
        self.assertEqual(len(replies), 1)


class AmountParsingTests(SiteTestCase):
    """/chi trên Telegram và /admin/chi-tieu: số tiền sai dạng từng ném ValueError hay OverflowError."""

    def test_bad_amounts_return_none(self):
        for text in ("1,2,3k", "1.2,3tr", "9" * 400, "9" * 400 + "k"):
            self.assertIsNone(tro_ly.parse_amount(text), text)

    def test_good_amounts_still_work(self):
        self.assertEqual(tro_ly.parse_amount("45k"), 45_000)
        self.assertEqual(tro_ly.parse_amount("1,2tr"), 1_200_000)
        self.assertEqual(tro_ly.parse_amount("150.000"), 150_000)

    def test_admin_expense_form_does_not_crash(self):
        self.login()
        before = run_sql("SELECT COUNT(*) FROM expenses")[0][0]
        response = self.admin_post("/admin/chi-tieu", kind="chi", amount="1,2,3k", note="thử",
                                   day=site.today_vn().isoformat())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM expenses")[0][0], before)


class WebmentionFetchTests(unittest.TestCase):
    """garden.fetch (duyệt webmention, lệnh /doc): chặn địa chỉ nội bộ giấu trong IPv6 và đi đúng link chuyển hướng tương đối."""

    def resolve(self, address):
        return mock.patch.object(garden.socket, "getaddrinfo",
                                 return_value=[(None, None, None, "", (address, 443, 0, 0))])

    def test_nat64_and_6to4_loopback_are_blocked(self):
        for address in ("64:ff9b::7f00:1", "64:ff9b::a00:1", "2002:7f00:1::", "::ffff:192.168.1.1"):
            with self.resolve(address), self.assertRaises(garden.FetchError, msg=address):
                garden.public_address("vi-du.example", 443)

    def test_public_ipv6_is_allowed(self):
        with self.resolve("2606:4700:4700::1111"):
            self.assertEqual(garden.public_address("vi-du.example", 443), "2606:4700:4700::1111")

    def test_relative_redirect_stays_on_same_host(self):
        seen = []

        class FakeResponse:
            def __init__(self, status, location=""):
                self.status, self.location = status, location

            def getheader(self, name, default=""):
                return self.location if name == "Location" else default

            def read(self, size):
                return b"<html><a href='https://hoangphucle.com/vuon/a'>x</a></html>"

        class FakeConnection:
            def __init__(self, host, ip, **kwargs):
                self.host = host

            def request(self, method, path, headers=None):
                seen.append((self.host, path))

            def getresponse(self):
                return FakeResponse(302, "trang-2") if len(seen) == 1 else FakeResponse(200)

            def close(self):
                pass

        with mock.patch.object(garden, "public_address", return_value="93.184.216.34"), \
                mock.patch.object(garden, "PinnedHTTPSConnection", FakeConnection):
            garden.fetch("https://vi-du.example/bai/mot")
        self.assertEqual(seen, [("vi-du.example", "/bai/mot"), ("vi-du.example", "/bai/trang-2")])


class OfflineCacheTests(SiteTestCase):
    """Service worker lưu bản trang để đọc khi mất mạng. Trang chủ trang xem lúc đăng nhập (có bài nháp, nút quản trị)
    không được nằm lại trong bộ nhớ của trình duyệt sau khi đăng xuất."""

    def test_owner_views_are_marked_noindex(self):
        self.assertNotIn("X-Robots-Tag", self.client.get("/").headers)
        self.login()
        self.assertIn("noindex", self.client.get("/").headers.get("X-Robots-Tag", ""))
        self.assertIn("noindex", self.client.get("/phan-tich").headers.get("X-Robots-Tag", ""))

    def test_service_worker_skips_noindex_pages(self):
        code = (ROOT / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn('headers.get("X-Robots-Tag")', code)
        self.assertNotIn('"hp-v4"', code)


if __name__ == "__main__":
    unittest.main()
