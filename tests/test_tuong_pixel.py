"""Tường pixel (/tuong-pixel, tuong_pixel.py): thời gian chờ, CSRF, kiểm tra ô và màu, bản tin thay đổi, hoàn tác,
tua nhanh, không lưu IP thật, bản chữ cho curl. Không gọi mạng, không gửi Telegram thật."""
import io
import json
import os
import re
import sqlite3
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from PIL import Image

import tuong_pixel
from test_app import IP, SiteTestCase, patch_site, run_sql, site, token_from

CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
WGET = {"User-Agent": "Wget/1.21", "Accept": "*/*"}
EM_DASH = "\u2014"


def rgb(hex_color):
    return tuple(int(hex_color[index:index + 2], 16) for index in (1, 3, 5))


BLANK_RGB = rgb(tuong_pixel.IMAGE_BLANK)
BLACK_RGB = rgb(tuong_pixel.PALETTE[3][0])


def connect():
    db = sqlite3.connect(site.DB_PATH, timeout=5, isolation_level=None)
    return db


class PixelTestCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        for table in ("pixel_log", "pixel_cells", "pixel_days"):
            run_sql(f"DELETE FROM {table}")
        run_sql("DELETE FROM settings WHERE key = ?", tuong_pixel.NOTICE_KEY)
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.folder = Path(self._dir.name)
        patcher = mock.patch.dict(os.environ, {"TUONG_PIXEL_DIR": str(self.folder), "TUONG_PIXEL_GIAY": "60",
                                               "TUONG_PIXEL_CUNG_IP": "4", "TUONG_PIXEL_BAO": "120"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def page_token(self, client=None, ip=IP):
        client = client or self.client
        return token_from(client.get("/tuong-pixel", headers={"CF-Connecting-IP": ip}).get_data(as_text=True))

    def paint(self, x, y, color, client=None, ip=IP, token=None, **extra):
        client = client or self.client
        data = {"csrf_token": token or self.page_token(client, ip), "x": str(x), "y": str(y), "mau": str(color)}
        data.update(extra)
        return client.post("/tuong-pixel.json", data=data,
                           headers={"CF-Connecting-IP": ip, "Accept": "application/json"})

    def state(self, query=""):
        response = self.client.get("/tuong-pixel.json" + query, headers={"CF-Connecting-IP": IP})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def cell(self, x, y):
        return self.state()["luoi"][y * tuong_pixel.SIZE + x]

    def age(self, seconds):
        """Lùi giờ mọi lượt tô, như thể đã trôi qua bấy nhiêu giây."""
        run_sql("UPDATE pixel_log SET at = at - ?", seconds)


class PageTests(PixelTestCase):
    def test_page_has_wall_palette_and_no_inline_style(self):
        response = self.client.get("/tuong-pixel")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Security-Policy"], site.CSP)
        html = response.get_data(as_text=True)
        self.assertIn("Tường pixel", html)
        self.assertIn(f'data-tp-luoi="{"." * tuong_pixel.CELLS}"', html)
        raw = re.search(r'data-tp-bang-mau="([^"]+)"', html).group(1)
        palette = json.loads(raw.replace("&#34;", '"').replace("&quot;", '"'))
        self.assertEqual(len(palette), 16)
        self.assertEqual(palette[4], {"ma": 4, "mau": tuong_pixel.PALETTE[4][0], "ten": "Đỏ"})
        self.assertEqual(html.count('class="tp-mau"'), 16)
        self.assertIn('name="csrf_token"', html)
        self.assertIn("/static/tuong-pixel.js", html)
        # Không JavaScript: ảnh PNG cùng nơi và câu giải thích, trong <noscript>.
        self.assertRegex(html, r"<noscript>\s*<img class=\"tp-anh\" src=\"/tuong-pixel.png\?phien=0\"")
        self.assertIn("Cần bật JavaScript để tô màu", html)
        self.assertNotIn("style=", html)
        self.assertNotIn(EM_DASH, html)
        self.assertIn("/rieng-tu", html)

    def test_palette_is_sixteen_distinct_colours(self):
        colours = [color for color, _ in tuong_pixel.PALETTE]
        self.assertEqual(len(set(colours)), 16)
        for color in colours:
            self.assertRegex(color, r"^#[0-9a-f]{6}$")
        self.assertEqual(len({name for _, name in tuong_pixel.PALETTE}), 16)

    def test_listed_in_pages_sitemap_admin_and_privacy(self):
        with site.app.test_request_context("/"):
            self.assertIn("tuong_pixel_page", [page["endpoint"] for page in site.all_pages()])
        self.assertIn("/tuong-pixel", self.client.get("/trang").get_data(as_text=True))
        self.assertIn("https://hoangphucle.com/tuong-pixel<", self.client.get("/sitemap.xml").get_data(as_text=True))
        commands = self.client.get("/lenh.json").get_data(as_text=True)
        self.assertIn("/tuong-pixel", commands)
        privacy = self.client.get("/rieng-tu").get_data(as_text=True)
        self.assertIn("Tường pixel", privacy)
        self.assertIn("90 ngày", privacy)
        self.login()
        self.assertIn("/admin/tuong-pixel", self.client.get("/admin").get_data(as_text=True))

    def test_static_files_have_no_long_dash(self):
        root = Path(site.__file__).parent
        for path in (root / "static" / "tuong-pixel.js", root / "tuong_pixel.py",
                     root / "frontend" / "styles" / "pages" / "tuong-pixel.css",
                     root / "templates" / "tuong_pixel.html", root / "templates" / "admin_tuong_pixel.html"):
            with self.subTest(path=path.name):
                self.assertNotIn(EM_DASH, path.read_text(encoding="utf-8"))
        self.assertIn('@import "./pages/tuong-pixel.css";',
                      (root / "frontend" / "styles" / "index.css").read_text(encoding="utf-8"))

    def test_png_of_current_wall(self):
        self.paint(0, 0, 4)
        response = self.client.get("/tuong-pixel.png")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/png")
        etag = response.headers["ETag"]
        picture = Image.open(io.BytesIO(response.data))
        self.assertEqual(picture.size, (480, 480))
        self.assertEqual(picture.convert("RGB").getpixel((5, 5)), (0xe5, 0x48, 0x4d))
        self.assertEqual(picture.convert("RGB").getpixel((475, 475)), BLANK_RGB)
        again = self.client.get("/tuong-pixel.png", headers={"If-None-Match": etag})
        self.assertEqual(again.status_code, 304)


class PaintTests(PixelTestCase):
    def test_paint_then_cooldown_enforced_by_server(self):
        response = self.paint(3, 5, 7)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["cho"], 60)
        self.assertEqual(self.cell(3, 5), "7")
        again = self.paint(4, 5, 2)
        self.assertEqual(again.status_code, 429)
        self.assertFalse(again.get_json()["ok"])
        self.assertGreater(again.get_json()["cho"], 55)
        self.assertEqual(self.cell(4, 5), ".")
        # Trang và JSON cũng cho biết còn phải chờ bao lâu.
        self.assertGreater(self.state()["cho"], 55)
        self.age(61)
        self.assertEqual(self.state()["cho"], 0)
        self.assertEqual(self.paint(4, 5, 2).status_code, 200)
        self.assertEqual(self.cell(4, 5), "2")

    def test_cooldown_is_configurable(self):
        with mock.patch.dict(os.environ, {"TUONG_PIXEL_GIAY": "5"}):
            self.assertEqual(self.paint(0, 0, 1).get_json()["cho"], 5)
            self.age(6)
            self.assertEqual(self.paint(1, 0, 1).status_code, 200)
        with mock.patch.dict(os.environ, {"TUONG_PIXEL_GIAY": "khong-phai-so"}):
            self.assertEqual(tuong_pixel.cooldown(), 60)

    def test_csrf_is_required(self):
        self.client.get("/tuong-pixel")
        for token in ("", "sai-ma"):
            with self.subTest(token=token):
                response = self.client.post("/tuong-pixel.json", data={"csrf_token": token, "x": "1", "y": "1", "mau": "1"})
                self.assertEqual(response.status_code, 400)
        fresh = site.app.test_client()
        response = fresh.post("/tuong-pixel.json", data={"x": "1", "y": "1", "mau": "1"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM pixel_log")[0][0], 0)

    def test_bounds_and_colours_are_strict(self):
        token = self.page_token()
        bad = [("48", "0", "1"), ("0", "48", "1"), ("-1", "0", "1"), ("0", "0", "16"), ("0", "0", "-1"),
               ("01", "0", "1"), ("1.0", "0", "1"), (" 1", "0", "1"), ("", "0", "1"), ("a", "0", "1"),
               ("1e1", "0", "1"), ("0", "0", "１"), ("100", "0", "1"), ("0", "0", "")]
        for x, y, color in bad:
            with self.subTest(x=x, y=y, color=color):
                response = self.paint(x, y, color, token=token)
                self.assertEqual(response.status_code, 400)
                self.assertFalse(response.get_json()["ok"])
        response = self.client.post("/tuong-pixel.json", data={"csrf_token": token, "x": "1"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM pixel_log")[0][0], 0)
        self.assertIsNone(tuong_pixel.parse_paint({"x": ["1"], "y": "1", "mau": "1"}))
        self.assertEqual(tuong_pixel.parse_paint({"x": "47", "y": "0", "mau": "15"}), (47, 0, 15))

    def test_same_colour_does_not_use_up_the_turn(self):
        self.assertEqual(self.paint(2, 2, 9).status_code, 200)
        self.age(61)
        response = self.paint(2, 2, 9)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["cho"], 0)
        self.assertEqual(self.paint(2, 2, 10).status_code, 200)

    def test_shared_ip_allows_a_few_people_then_stops(self):
        clients = [site.app.test_client() for _ in range(5)]
        for number, client in enumerate(clients[:4]):
            self.assertEqual(self.paint(number, 1, 3, client=client, ip="198.51.100.7").status_code, 200)
        response = self.paint(9, 9, 5, client=clients[4], ip="198.51.100.7")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.paint(9, 9, 5, client=clients[4], ip="198.51.100.8").status_code, 200)

    def test_clearing_cookie_does_not_skip_the_wait_alone(self):
        with mock.patch.dict(os.environ, {"TUONG_PIXEL_CUNG_IP": "1"}):
            self.assertEqual(self.paint(0, 0, 1).status_code, 200)
            other = site.app.test_client()
            self.assertEqual(self.paint(1, 0, 1, client=other).status_code, 429)

    def test_no_raw_ip_is_stored(self):
        addresses = ("198.51.100.23", "2001:db8:abcd:12::7")
        for number, address in enumerate(addresses):
            self.assertEqual(self.paint(number, 0, 6, client=site.app.test_client(), ip=address).status_code, 200)
        rows = run_sql("SELECT * FROM pixel_log") + run_sql("SELECT * FROM pixel_cells") + run_sql("SELECT * FROM pixel_days")
        dump = json.dumps(rows)
        for address in addresses + ("198.51.100", "2001:db8"):
            self.assertNotIn(address, dump)
        for visitor, ip in run_sql("SELECT visitor, ip FROM pixel_log"):
            self.assertRegex(visitor, r"^[0-9a-f]{32}$")
            self.assertRegex(ip, r"^[0-9a-f]{32}$")
            self.assertNotEqual(visitor, ip)
        # Mã IP là đúng mã chung của trang (app.visitor_id), không phải IP.
        with site.app.test_request_context("/", headers={"CF-Connecting-IP": addresses[0]}):
            self.assertEqual(run_sql("SELECT ip FROM pixel_log WHERE x = 0")[0][0], site.visitor_id())

    def test_spike_sends_one_telegram_notice_per_hour(self):
        with mock.patch.dict(os.environ, {"TUONG_PIXEL_BAO": "3"}), patch_site("send_owner") as send:
            for number in range(5):
                self.paint(number, 1, 5, client=site.app.test_client(), ip=f"203.0.113.{number + 20}")
            self.assertEqual(send.call_count, 1)
            text = send.call_args[0][0]
            self.assertIn("Tường pixel", text)
            self.assertIn("/admin/tuong-pixel", text)
            self.assertNotIn("203.0.113", text)
            self.assertNotIn(EM_DASH, text)
            # Hơn một giờ sau, vẫn dồn dập thì báo lại một lần nữa.
            run_sql("UPDATE settings SET value = ? WHERE key = ?", repr(time.time() - 3700), tuong_pixel.NOTICE_KEY)
            self.paint(10, 1, 5, client=site.app.test_client(), ip="203.0.113.40")
            self.assertEqual(send.call_count, 2)


class FeedTests(PixelTestCase):
    def test_full_grid_then_only_changes(self):
        full = self.state()
        self.assertEqual(full["rong"], 48)
        self.assertEqual(len(full["luoi"]), 48 * 48)
        self.assertEqual(len(full["bang_mau"]), 16)
        self.assertEqual(full["nghi"], 60)
        start = full["phien"]
        self.paint(10, 20, 11)
        self.paint(11, 20, 12, client=site.app.test_client(), ip="192.0.2.10")
        changed = self.state(f"?tu={start}")
        self.assertNotIn("luoi", changed)
        self.assertEqual(sorted(changed["doi"]), [[10, 20, 11], [11, 20, 12]])
        self.assertGreater(changed["phien"], start)
        self.assertEqual(self.state(f"?tu={changed['phien']}")["doi"], [])
        # Phiên lạ (lớn hơn phiên hiện tại, không phải số) thì gửi lại cả tường.
        for query in ("?tu=999999999", "?tu=abc", "?tu=-1", "?tu="):
            with self.subTest(query=query):
                self.assertIn("luoi", self.state(query))
        self.assertEqual(self.cell(10, 20), "b")

    def test_paint_response_carries_changes_since_client_version(self):
        start = self.state()["phien"]
        self.paint(0, 0, 1, client=site.app.test_client(), ip="192.0.2.11")
        data = self.paint(1, 1, 2, tu=str(start)).get_json()
        self.assertEqual(sorted(data["doi"]), [[0, 0, 1], [1, 1, 2]])

    def test_too_many_changes_send_the_whole_wall(self):
        start = self.state()["phien"]
        with mock.patch.object(tuong_pixel, "FEED_MAX", 1):
            self.paint(0, 0, 1, client=site.app.test_client(), ip="192.0.2.12")
            self.paint(1, 0, 1, client=site.app.test_client(), ip="192.0.2.13")
            self.assertIn("luoi", self.state(f"?tu={start}"))

    def test_cleared_cells_reach_the_feed(self):
        self.paint(5, 5, 3)
        start = self.state()["phien"]
        db = connect()
        try:
            self.assertEqual(tuong_pixel.clear(db), 1)
        finally:
            db.close()
        self.assertEqual(self.state(f"?tu={start}")["doi"], [[5, 5, -1]])
        self.assertEqual(self.cell(5, 5), ".")


class RollbackTests(PixelTestCase):
    def setUp(self):
        super().setUp()
        self.db = connect()
        self.addCleanup(self.db.close)
        self.t0 = time.time() - 7200

    def put(self, x, y, color, visitor="a" * 32, ip="b" * 32, at=0):
        status, _, _ = tuong_pixel.paint(self.db, x, y, color, visitor, ip, now=self.t0 + at)
        self.assertEqual(status, 200)

    def grid(self):
        return tuong_pixel.grid(self.db)

    def test_rollback_area_to_a_moment(self):
        self.put(0, 0, 1, at=0)
        self.put(1, 0, 2, at=100)
        self.put(0, 0, 4, visitor="c" * 32, ip="d" * 32, at=200)
        self.put(5, 5, 6, visitor="c" * 32, ip="d" * 32, at=300)
        changed = tuong_pixel.rollback_area(self.db, 0, 0, 1, 0, self.t0 + 150)
        self.assertEqual(changed, 1)
        self.assertEqual(self.grid()[0:2], "12")
        self.assertEqual(self.grid()[5 * 48 + 5], "6")  # Ngoài vùng: giữ nguyên.
        # Về lúc trước khi có ai tô: vùng trống trơn.
        self.assertEqual(tuong_pixel.rollback_area(self.db, 1, 0, 0, 0, self.t0 - 10), 2)
        self.assertEqual(self.grid()[0:2], "..")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM pixel_log WHERE kind = 'quan-tri'").fetchone()[0], 3)
        # Hoàn tác cũng nằm trong nhật ký, nên hoàn tác lại được.
        tuong_pixel.rollback_area(self.db, 0, 0, 47, 47, self.t0 + 350)
        self.assertEqual(self.grid()[0:2], "42")

    def test_rollback_one_visitor_keeps_other_people_on_top(self):
        vandal, vandal_ip = "e" * 32, "f" * 32
        self.put(0, 0, 1, at=0)
        self.put(1, 0, 1, at=70)
        self.put(0, 0, 3, visitor=vandal, ip=vandal_ip, at=100)
        self.put(1, 0, 3, visitor=vandal, ip=vandal_ip, at=200)
        self.put(2, 0, 3, visitor=vandal, ip=vandal_ip, at=300)
        self.put(1, 0, 8, visitor="9" * 32, ip="8" * 32, at=400)  # Người khác tô đè lên.
        self.assertEqual(tuong_pixel.rollback_visitor(self.db, vandal), 2)
        self.assertEqual(self.grid()[0:3], "18.")
        # Theo mã IP cũng được, và lần hai không còn gì để đổi.
        self.assertEqual(tuong_pixel.rollback_visitor(self.db, vandal_ip), 0)
        self.assertEqual(tuong_pixel.rollback_visitor(self.db, "not-a-hash"), 0)

    def test_clear_then_restore(self):
        self.put(3, 3, 5, at=0)
        self.put(4, 3, 6, at=100)
        before_clear = time.time()
        self.assertEqual(tuong_pixel.clear(self.db, now=before_clear + 1), 2)
        self.assertEqual(self.grid(), "." * 2304)
        tuong_pixel.rollback_area(self.db, 0, 0, 47, 47, before_clear, now=before_clear + 2)
        self.assertEqual(self.grid()[3 * 48 + 3:3 * 48 + 5], "56")

    def test_prune_keeps_last_state_without_visitor_codes(self):
        old = time.time() - 100 * 86400
        tuong_pixel.paint(self.db, 0, 0, 1, "a" * 32, "b" * 32, now=old)
        tuong_pixel.paint(self.db, 0, 0, 2, "a" * 32, "b" * 32, now=old + 100)
        tuong_pixel.paint(self.db, 1, 1, 3, "a" * 32, "b" * 32, now=old + 200)
        self.put(1, 1, 4, at=0)
        self.assertEqual(tuong_pixel.prune(self.db), 1)
        rows = self.db.execute("SELECT x, y, color, visitor, ip FROM pixel_log ORDER BY id").fetchall()
        self.assertEqual(rows[:2], [(0, 0, 2, "", ""), (1, 1, 3, "", "")])
        self.assertEqual(rows[2][3], "a" * 32)
        self.assertEqual(tuong_pixel.state_at(self.db, old + 300)[0], 2)

    def test_admin_pages_need_login_then_work(self):
        self.put(0, 0, 1, at=0)
        self.put(0, 0, 7, visitor="e" * 32, ip="f" * 32, at=100)
        for path in ("/admin/tuong-pixel/vung", "/admin/tuong-pixel/khach", "/admin/tuong-pixel/xoa-trang"):
            with self.subTest(path=path):
                response = self.client.post(path, data={"csrf_token": self.token("/admin")})
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/admin"))
        self.assertEqual(self.client.get("/admin/tuong-pixel").status_code, 302)
        self.login()
        html = self.client.get("/admin/tuong-pixel").get_data(as_text=True)
        self.assertIn("Hoàn tác một vùng", html)
        self.assertIn("e" * 12, html)
        self.assertNotIn("style=", html)
        self.assertNotIn(EM_DASH, html)
        moment = datetime.fromtimestamp(self.t0 + 60, tuong_pixel.TIMEZONE).strftime("%Y-%m-%dT%H:%M")
        response = self.admin_post("/admin/tuong-pixel/vung", x1="1", y1="1", x2="2", y2="2", luc=moment)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.grid()[0], "1")
        for bad in ({"x1": "0"}, {"x2": "49"}, {"luc": "hôm qua"}, {"luc": "2020-01-01T00:00"}):
            fields = {"x1": "1", "y1": "1", "x2": "2", "y2": "2", "luc": moment, **bad}
            with self.subTest(bad=bad):
                self.admin_post("/admin/tuong-pixel/vung", **fields)
                self.assertIn("Chưa đổi gì cả", self.client.get("/admin/tuong-pixel").get_data(as_text=True))
        self.put(0, 0, 7, visitor="e" * 32, ip="f" * 32, at=200)
        self.admin_post("/admin/tuong-pixel/khach", ma="E" * 32)
        self.assertEqual(self.grid()[0], "1")
        self.admin_post("/admin/tuong-pixel/khach", ma="xyz")
        self.assertIn("Mã khách phải đủ 32 ký tự", self.client.get("/admin/tuong-pixel").get_data(as_text=True))
        self.admin_post("/admin/tuong-pixel/xoa-trang")
        self.assertEqual(self.grid(), "." * 2304)


class TimelapseTests(PixelTestCase):
    DAY = date(2026, 11, 15)

    def setUp(self):
        super().setUp()
        self.db = connect()
        self.addCleanup(self.db.close)
        self.start, _ = tuong_pixel.day_bounds(self.DAY)

    def test_day_bounds_are_vietnam_midnight(self):
        start, end = tuong_pixel.day_bounds(self.DAY)
        self.assertEqual(datetime.fromtimestamp(start, tuong_pixel.TIMEZONE).strftime("%Y-%m-%d %H:%M"), "2026-11-15 00:00")
        self.assertEqual(end - start, 86400)

    def test_renders_previous_day_into_gif_and_gallery(self):
        tuong_pixel.paint(self.db, 0, 0, 3, "a" * 32, "b" * 32, now=self.start - 50)  # Hôm trước nữa: có sẵn từ đầu.
        for number in range(6):
            tuong_pixel.paint(self.db, number, 1, number + 4, f"{number:032x}", f"{number + 1:032x}",
                              now=self.start + 3600 * (number + 1))
        tuong_pixel.paint(self.db, 9, 9, 1, "a" * 32, "b" * 32, now=self.start + 86400 + 10)  # Hôm sau: không tính.
        made = tuong_pixel.make_timelapses(self.db, now=self.start + 86400 + 600, out_dir=self.folder)
        self.assertEqual(made, [self.DAY - timedelta(days=1), self.DAY])
        gif = Image.open(self.folder / "2026-11-15.gif")
        self.assertEqual(gif.size, (288, 294))
        self.assertGreater(gif.n_frames, 2)
        first = gif.convert("RGB")
        self.assertEqual(first.getpixel((2, 2)), BLACK_RGB)  # Ô (0, 0) đã đen từ hôm trước.
        self.assertEqual(first.getpixel((2, 8)), BLANK_RGB)  # Ô (0, 1) chưa tô.
        gif.seek(gif.n_frames - 1)
        last = gif.convert("RGB")
        self.assertEqual(last.getpixel((2, 8)), (0xe5, 0x48, 0x4d))
        self.assertEqual(last.getpixel((9 * 6 + 2, 9 * 6 + 2)), BLANK_RGB)
        self.assertGreater(Image.open(self.folder / "2026-11-15.gif").info.get("duration", 0), 0)
        self.assertEqual(Image.open(self.folder / "2026-11-15.png").size, (288, 294))
        self.assertEqual(self.db.execute("SELECT paints, painters FROM pixel_days WHERE day = '2026-11-15'").fetchone(),
                         (6, 6))
        # Chạy lại không dựng lại; ngày không ai tô không có file.
        self.assertEqual(tuong_pixel.make_timelapses(self.db, now=self.start + 86400 + 1200, out_dir=self.folder), [])
        self.assertFalse((self.folder / "2026-11-13.gif").exists())
        self.assertEqual(self.db.execute("SELECT paints FROM pixel_days WHERE day = '2026-11-13'").fetchone(), (0,))
        # Mất file thì dựng lại.
        (self.folder / "2026-11-15.gif").unlink()
        self.assertEqual(tuong_pixel.make_timelapses(self.db, now=self.start + 86400 + 1800, out_dir=self.folder),
                         [self.DAY])

        html = self.client.get("/tuong-pixel").get_data(as_text=True)
        self.assertIn('src="/tuong-pixel/ngay/2026-11-15.gif"', html)
        self.assertIn('<source srcset="/tuong-pixel/ngay/2026-11-15.png" media="(prefers-reduced-motion: reduce)">', html)
        self.assertIn("Chủ nhật, 15/11/2026", html)
        response = self.client.get("/tuong-pixel/ngay/2026-11-15.gif")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/gif")
        self.assertIn("max-age=86400", response.headers["Cache-Control"])
        response.close()
        for path in ("/tuong-pixel/ngay/2026-11-13.gif", "/tuong-pixel/ngay/2026-13-01.gif",
                     "/tuong-pixel/ngay/2026-11-15.txt", "/tuong-pixel/ngay/..%2Fapp.gif"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_tiny_timelapse_frames_are_capped(self):
        for number in range(30):
            tuong_pixel.paint(self.db, number % 48, number // 48, number % 16, f"{number:032x}", f"{number:032x}",
                              now=self.start + 60 * number)
        gif, still, paints, painters = tuong_pixel.timelapse(self.db, self.DAY, scale=1, frames_max=5)
        picture = Image.open(io.BytesIO(gif))
        self.assertEqual(picture.size, (48, 48 + tuong_pixel.GIF_BAR))
        self.assertLessEqual(picture.n_frames, 6)
        self.assertEqual((paints, painters), (30, 30))
        self.assertIsNone(tuong_pixel.timelapse(self.db, self.DAY - timedelta(days=1)))


class TextTests(PixelTestCase):
    def test_curl_gets_a_coloured_wall(self):
        self.paint(0, 0, 4)
        response = self.client.get("/tuong-pixel", headers=CURL)
        self.assertEqual(response.mimetype, "text/plain")
        text = response.get_data(as_text=True)
        self.assertIn("Tường pixel", text)
        self.assertEqual(text.count("▀"), 48 * 24)
        self.assertIn("\033[38;5;", text)
        self.assertIn("1 ô đã có màu", text)
        self.assertNotIn(EM_DASH, text)
        self.assertNotIn("Set-Cookie", response.headers)

    def test_wget_gets_plain_digits(self):
        self.paint(1, 0, 10)
        text = self.client.get("/tuong-pixel", headers=WGET).get_data(as_text=True)
        self.assertNotIn("\033", text)
        rows = [line for line in text.splitlines() if re.fullmatch(r"[.0-9a-f]{48}", line)]
        self.assertEqual(len(rows), 48)
        self.assertEqual(rows[0][:3], ".a.")
        self.assertIn("a Xanh da trời", text)

    def test_home_lists_the_wall_for_curl(self):
        self.assertIn("curl hoangphucle.com/tuong-pixel", self.client.get("/", headers=CURL).get_data(as_text=True))

    def test_xterm_colours_are_close(self):
        self.assertEqual(tuong_pixel._xterm("#000000"), 16)
        self.assertEqual(tuong_pixel._xterm("#ffffff"), 231)
        self.assertEqual(tuong_pixel._xterm("#ff0000"), 196)
        self.assertEqual(len(set(tuong_pixel.XTERM)), len(tuong_pixel.XTERM))
