"""Kiểm tra Vườn ghi chú, Mọi trang, Mình dùng gì, Ngày này năm trước, Hàng xóm, Lưu trữ giao diện,
webmention, điểm khuyên đọc, Thấy qua, và chế độ đọc, âm thanh."""
import re
import sqlite3
import struct
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import garden
from test_app import SiteTestCase, TEST_PASSWORD, run_sql, site
from test_app import patch_site
import trang.quan_tri

ROOT = Path(site.__file__).parent
NOTES = {
    "lai-kep": {"title": "Lãi kép", "preview": "Tiền đẻ ra tiền <b>", "url": "/vuon/lai-kep"},
}


class MarkupTests(unittest.TestCase):
    def test_slug_drops_vietnamese_marks(self):
        self.assertEqual(garden.slugify("Lãi kép và Thời gian"), "lai-kep-va-thoi-gian")
        self.assertEqual(garden.slugify("Đường đi của đồng tiền!"), "duong-di-cua-dong-tien")
        self.assertEqual(garden.slugify("???"), "")

    def test_everything_is_escaped(self):
        html = str(garden.render("a", '<script>alert(1)</script> "x" & y', NOTES))
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&amp; y", html)

    def test_wiki_links(self):
        html = str(garden.render("a", "Xem [[Lãi kép]] và [[lai kep|chỗ này]] và [[Chưa viết]].", NOTES))
        self.assertEqual(html.count('href="/vuon/lai-kep"'), 2)
        self.assertIn(">chỗ này</a>", html)
        self.assertIn('data-preview="Tiền đẻ ra tiền &lt;b&gt;"', html)
        self.assertIn('<span class="wiki-missing"', html)
        self.assertIn("Chưa viết", html)

    def test_sidenotes_are_numbered_and_unique(self):
        html = str(garden.render("ghi-chu", "Câu một ((chú thích một)). Câu hai ((chú thích [[Lãi kép]])).", NOTES))
        self.assertIn('id="sn-ghi-chu-1"', html)
        self.assertIn('id="sn-ghi-chu-2"', html)
        self.assertIn('for="sn-ghi-chu-2"', html)
        self.assertIn('href="/vuon/lai-kep"', html)

    def test_only_web_links_become_links(self):
        html = str(garden.render("a", "[bấm](javascript:alert(1)) [đọc](https://example.com/a)", NOTES))
        self.assertNotIn('href="javascript', html)
        self.assertIn('<a href="https://example.com/a" rel="noopener nofollow">đọc</a>', html)

    def test_blocks(self):
        html = str(garden.render("a", "## Tiêu đề\n\n- một\n- hai\n\nDòng 1\nDòng 2", NOTES))
        # Tiêu đề nhỏ có mã neo và link "#" để gửi đúng đoạn.
        self.assertIn('<h2 id="a-muc-tieu-de">Tiêu đề <a class="anchor" href="#a-muc-tieu-de"', html)
        self.assertIn("<ul><li>một</li><li>hai</li></ul>", html)
        self.assertIn("<p>Dòng 1<br>Dòng 2</p>", html)

    def test_outline_and_reading_time(self):
        body = "## Mở đầu\n\n" + "chữ " * 450 + "\n\n## Mở đầu\n\nĐoạn hai ((chú thích))"
        html, toc, minutes = garden.outline("ghi-chu", body, NOTES)
        # Hai tiêu đề trùng tên vẫn có mã neo khác nhau.
        self.assertEqual(toc, [("ghi-chu-muc-mo-dau", "Mở đầu"), ("ghi-chu-muc-mo-dau-2", "Mở đầu")])
        self.assertEqual(minutes, 2)
        self.assertIn('id="ghi-chu-muc-mo-dau-2"', str(html))
        self.assertEqual(garden.outline("x", "Ngắn", NOTES)[2], 1)

    def test_plain_text_and_targets(self):
        body = "Xem [[Lãi kép|chỗ này]] ((bỏ đi)) và [đọc](https://a.vn)."
        self.assertEqual(garden.plain_text(body), "Xem chỗ này và đọc.")
        self.assertEqual(garden.plain_text("Hết câu ((chú thích))."), "Hết câu.")
        self.assertEqual(garden.wiki_targets(body), {"lai-kep"})
        self.assertTrue(garden.preview("x" * 500).endswith("…"))


class FetchSafetyTests(unittest.TestCase):
    def test_only_plain_web_urls(self):
        for bad in ["ftp://a.vn", "https://user:pw@a.vn/", "https://a.vn:8080/", "javascript:alert(1)", "https://"]:
            with self.subTest(url=bad):
                self.assertIsNone(garden.public_web_url(bad))
        self.assertEqual(garden.public_web_url("https://a.vn/bai"), "https://a.vn/bai")

    def test_home_network_is_refused(self):
        for address in ["127.0.0.1", "192.168.1.10", "10.0.0.2", "100.64.0.10", "169.254.1.1", "::1"]:
            with self.subTest(address=address):
                info = [(0, 0, 0, "", (address, 80))]
                with mock.patch("garden.socket.getaddrinfo", return_value=info):
                    with self.assertRaises(garden.FetchError):
                        garden.public_address("tro-vao-nha.example", 80)

    def test_redirect_into_home_network_is_refused(self):
        info = [(0, 0, 0, "", ("127.0.0.1", 80))]
        with mock.patch("garden.socket.getaddrinfo", return_value=info):
            with self.assertRaises(garden.FetchError):
                garden.fetch("http://tro-vao-nha.example/")

    def test_https_uses_the_site_certificate_list(self):
        # Python trên Mac Mini không có sẵn danh sách chứng chỉ, nên phải dùng tls_context() như các nguồn khác.
        info = [(0, 0, 0, "", ("93.184.216.34", 443))]
        context = object()
        with mock.patch("garden.socket.getaddrinfo", return_value=info), \
                mock.patch("garden.tls_context", return_value=context), \
                mock.patch("garden.PinnedHTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b"<p>ok</p>"
            self.assertEqual(garden.fetch("https://a.vn/"), "<p>ok</p>")
        self.assertIs(connection.call_args.kwargs["context"], context)

    def test_links_to(self):
        target = "https://hoangphucle.com/vuon/lai-kep"
        self.assertTrue(garden.links_to('<a href="https://hoangphucle.com/vuon/lai-kep/">x</a>', target))
        self.assertTrue(garden.links_to("<a href='https://hoangphucle.com/vuon/lai-kep#a'>x</a>", target))
        self.assertFalse(garden.links_to("hoangphucle.com/vuon/lai-kep chỉ là chữ", target))
        self.assertFalse(garden.links_to('<a href="https://hoangphucle.com/vuon/lai-kep-2">x</a>', target))
        self.assertEqual(garden.page_title("<title> Bài  &amp; viết </title>", "x"), "Bài & viết")


TABLES = ("garden_notes", "webmentions", "uses_items", "neighbors", "books", "picks", "til", "settings")


class GardenCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        for table in TABLES:
            run_sql(f"DELETE FROM {table}")

    def tearDown(self):
        # Các bài kiểm thử khác không biết tới các bảng này, nên phải dọn sạch.
        for table in TABLES:
            run_sql(f"DELETE FROM {table}")
        super().tearDown()

    def as_admin(self):
        self.login()

    def post(self, path, **fields):
        return self.admin_post(path, **fields)

    def add_note(self, title, body, stage="seed", created=None):
        now = created or site.utc_now()
        run_sql(
            "INSERT INTO garden_notes (slug, title, body, stage, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            garden.slugify(title), title, body, stage, now, now,
        )


class GardenPageTests(GardenCase):
    def test_empty_garden(self):
        html = self.client.get("/vuon").get_data(as_text=True)
        self.assertIn("Vườn chưa có ghi chú nào", html)
        self.assertEqual(self.client.get("/vuon/khong-co").status_code, 404)

    def test_note_page(self):
        self.add_note("Lãi kép", "Tiền đẻ ra tiền ((theo năm)). Xem [[Thời gian]].", "evergreen")
        self.add_note("Thời gian", "Càng sớm càng tốt. Nối với [[Kỷ luật]].", "growing")
        self.add_note("Kỷ luật", "Góp đều mỗi tháng.")
        self.add_note("Lạc loài", "Không ai trỏ tới.")
        html = self.client.get("/vuon/thoi-gian").get_data(as_text=True)
        self.assertIn("<h1>Thời gian</h1>", html)
        self.assertIn("Đang lớn", html)
        self.assertIn("Ghi chú trỏ về đây", html)
        self.assertIn('href="/vuon/lai-kep" data-note="lai-kep"', html)
        # Ghi chú trỏ tới và trỏ về đều được nhúng sẵn để mở thành cột.
        self.assertIn('data-note-template="lai-kep"', html)
        self.assertIn('data-note-template="ky-luat"', html)
        self.assertNotIn('data-note-template="lac-loai"', html)
        self.assertNotIn('data-note-template="thoi-gian"', html)
        # Chú thích của ghi chú nhúng có mã riêng, không trùng với bài chính.
        self.assertIn('id="sn-lai-kep-1"', html)
        # Bản đồ liên kết hiện cả trên trang /vuon lẫn trong từng bài có liên kết.
        self.assertIn("data-garden-map=", html)
        garden_html = self.client.get("/vuon").get_data(as_text=True)
        self.assertIn("data-garden-map=", garden_html)
        self.assertIn("Bản đồ kết nối", garden_html)
        # Bài không nối với bài nào thì không hiện bản đồ con.
        self.assertNotIn("data-garden-map=", self.client.get("/vuon/lac-loai").get_data(as_text=True))

    def test_list_shows_stage_and_dates(self):
        self.add_note("Lãi kép", "Nội dung", "evergreen")
        html = self.client.get("/vuon").get_data(as_text=True)
        self.assertIn('class="stage stage-evergreen"', html)
        self.assertIn("Gieo ngày", html)
        self.assertIn("Đã chín", html)

    def test_notebook_hub_and_nav_show_garden(self):
        self.add_note("Lãi kép", "Nội dung")
        self.assertIn("Vườn ghi chú", self.client.get("/ghi-chep").get_data(as_text=True))
        self.assertIn('href="/ghi-chep"', self.client.get("/").get_data(as_text=True))

    def test_feed_and_sitemap_include_notes(self):
        self.add_note("Lãi kép", "Tiền [[Thời gian|theo thời gian]].", "growing")
        feed = self.client.get("/feed.xml").get_data(as_text=True)
        self.assertIn("Vườn ghi chú: Lãi kép", feed)
        self.assertIn("[Đang lớn] Tiền theo thời gian.", feed)
        self.assertIn("/vuon/lai-kep", self.client.get("/sitemap.xml").get_data(as_text=True))


class GardenAdminTests(GardenCase):
    def test_needs_login(self):
        for path in ["/admin/vuon", "/admin/dung-gi", "/admin/webring", "/admin/webmention/1"]:
            with self.subTest(path=path):
                response = self.post(path, title="A", body="B", section="S", name="N", url="https://a.vn")
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/admin"))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM garden_notes")[0][0], 0)
        self.assertEqual(self.client.get("/admin/vuon").status_code, 302)

    def test_write_edit_delete(self):
        self.as_admin()
        response = self.post("/admin/vuon", title="Lãi kép", body="Dòng một\r\n\r\n\r\n\r\nDòng hai", stage="growing")
        self.assertTrue(response.headers["Location"].endswith("/vuon/lai-kep"))
        note_id, body, stage = run_sql("SELECT id, body, stage FROM garden_notes")[0]
        self.assertEqual((body, stage), ("Dòng một\n\nDòng hai", "growing"))
        run_sql("UPDATE garden_notes SET created_at = '2026-01-01T00:00:00+00:00'")
        self.post("/admin/vuon", note_id=str(note_id), title="Lãi kép dài hạn", body="Mới", stage="evergreen")
        slug, created, updated = run_sql("SELECT slug, created_at, updated_at FROM garden_notes")[0]
        self.assertEqual(slug, "lai-kep-dai-han")
        self.assertEqual(created, "2026-01-01T00:00:00+00:00")
        self.assertNotEqual(updated, created)
        self.assertIn("Lãi kép dài hạn", self.client.get(f"/admin/vuon/{note_id}").get_data(as_text=True))
        self.post(f"/admin/vuon/{note_id}/xoa")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM garden_notes")[0][0], 0)

    def test_rejects_bad_input(self):
        self.as_admin()
        for fields in [
            {"title": "", "body": "B"},
            {"title": "???", "body": "B"},
            {"title": "A", "body": ""},
            {"title": "A", "body": "B", "stage": "chin-ep"},
            {"title": "A" * (trang.quan_tri.NOTE_TITLE_MAX + 1), "body": "B"},
        ]:
            with self.subTest(fields=fields):
                self.post("/admin/vuon", **fields)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM garden_notes")[0][0], 0)

    def test_same_title_without_marks_is_refused(self):
        self.as_admin()
        self.post("/admin/vuon", title="Lãi kép", body="A")
        response = self.client.post("/admin/vuon", data={
            "csrf_token": self.token("/admin"), "title": "Lai kep", "body": "B"}, follow_redirects=True)
        self.assertIn("cùng tên", response.get_data(as_text=True))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM garden_notes")[0][0], 1)


class WebmentionTests(GardenCase):
    def send(self, source, target, ip="198.51.100.7"):
        return self.client.post("/webmention", data={"source": source, "target": target},
                                headers={"CF-Connecting-IP": ip})

    def test_page_advertises_endpoint(self):
        self.assertIn('<link rel="webmention" href="/webmention">', self.client.get("/").get_data(as_text=True))

    def test_receive_needs_no_csrf_but_valid_target(self):
        self.add_note("Lãi kép", "A")
        self.assertEqual(self.send("https://ban.example/bai", "https://hoangphucle.com/vuon/lai-kep").status_code, 202)
        self.assertEqual(self.send("https://ban.example/bai", "https://hoangphucle.com/vuon/lai-kep").status_code, 202)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM webmentions")[0][0], 1)
        for source, target in [
            ("https://ban.example/bai", "https://hoangphucle.com/vuon/khong-co"),
            ("https://ban.example/bai", "https://khac.example/vuon/lai-kep"),
            ("https://ban.example/bai", "https://hoangphucle.com/so-luu-but"),
            ("ftp://ban.example/bai", "https://hoangphucle.com/vuon/lai-kep"),
            ("https://hoangphucle.com/vuon/lai-kep", "https://hoangphucle.com/vuon/lai-kep"),
        ]:
            with self.subTest(source=source, target=target):
                self.assertEqual(self.send(source, target).status_code, 400)

    def test_rate_limited(self):
        self.add_note("Lãi kép", "A")
        codes = [self.send(f"https://ban.example/{n}", "https://hoangphucle.com/vuon/lai-kep").status_code
                 for n in range(12)]
        self.assertIn(429, codes)

    def test_not_shown_until_checked(self):
        self.add_note("Lãi kép", "A")
        self.send("https://ban.example/bai", "https://hoangphucle.com/vuon/lai-kep")
        self.assertNotIn("ban.example", self.client.get("/vuon/lai-kep").get_data(as_text=True))
        mention_id = run_sql("SELECT id FROM webmentions")[0][0]
        self.as_admin()
        with mock.patch("garden.fetch", return_value="<title>Bài của bạn</title><p>không có link</p>"):
            self.post(f"/admin/webmention/{mention_id}")
        self.assertEqual(run_sql("SELECT status FROM webmentions")[0][0], "pending")
        page = '<title>Bài của bạn</title><a href="https://hoangphucle.com/vuon/lai-kep">đọc</a>'
        with mock.patch("garden.fetch", return_value=page):
            self.post(f"/admin/webmention/{mention_id}")
        self.assertEqual(run_sql("SELECT status, title FROM webmentions")[0], ("approved", "Bài của bạn"))
        html = self.client.get("/vuon/lai-kep").get_data(as_text=True)
        self.assertIn("Trang khác nhắc tới bài này", html)
        self.assertIn('rel="noopener nofollow ugc"', html)
        self.post(f"/admin/webmention/{mention_id}", doi="an")
        self.assertEqual(run_sql("SELECT status FROM webmentions")[0][0], "pending")

    def test_fetch_error_is_reported(self):
        self.add_note("Lãi kép", "A")
        self.send("https://ban.example/bai", "https://hoangphucle.com/vuon/lai-kep")
        mention_id = run_sql("SELECT id FROM webmentions")[0][0]
        self.as_admin()
        with mock.patch("garden.fetch", side_effect=garden.FetchError("Link trỏ vào mạng nội bộ, không được phép.")):
            response = self.client.post(f"/admin/webmention/{mention_id}",
                                        data={"csrf_token": self.token("/admin")}, follow_redirects=True)
        self.assertIn("mạng nội bộ", response.get_data(as_text=True))

    def test_deleting_note_removes_mentions(self):
        self.add_note("Lãi kép", "A")
        self.send("https://ban.example/bai", "https://hoangphucle.com/vuon/lai-kep")
        self.as_admin()
        note_id = run_sql("SELECT id FROM garden_notes")[0][0]
        self.post(f"/admin/vuon/{note_id}/xoa")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM webmentions")[0][0], 0)


class SmallPagesTests(GardenCase):
    def test_pages_index_hides_empty_pages(self):
        html = self.client.get("/trang").get_data(as_text=True)
        self.assertIn("Mọi trang", html)
        self.assertIn('href="/so-luu-but"', html)
        self.assertNotIn('href="/hang-xom"', html)
        self.assertNotIn('href="/dung-gi"', html)
        self.assertNotIn('href="/vuon"', html)
        run_sql("INSERT INTO uses_items (section, name) VALUES ('Máy', 'Mac Mini')")
        self.assertIn('href="/dung-gi"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn('href="/trang"', self.client.get("/").get_data(as_text=True))

    def test_uses_page(self):
        self.assertIn("Mình đang liệt kê", self.client.get("/dung-gi").get_data(as_text=True))
        self.as_admin()
        self.post("/admin/dung-gi", section="Máy", name="Mac Mini", note="Chạy trang này", link="https://apple.com")
        self.post("/admin/dung-gi", section="Máy", name="Bàn phím", link="javascript:alert(1)")
        self.post("/admin/dung-gi", section="", name="Thiếu nhóm")
        rows = run_sql("SELECT section, name, link FROM uses_items")
        self.assertEqual(rows, [("Máy", "Mac Mini", "https://apple.com")])
        html = self.client.get("/dung-gi").get_data(as_text=True)
        self.assertIn("<h2>Máy</h2>", html)
        self.assertIn("Chạy trang này", html)

    def test_on_this_day(self):
        html = self.client.get("/ngay-nay").get_data(as_text=True)
        self.assertIn("chưa có gì", html)
        fixed = datetime(2028, 3, 15).date()
        last_year = datetime(2027, 3, 15, 9, tzinfo=site.TIMEZONE).isoformat()
        # 23:30 giờ UTC ngày 14 là 6:30 sáng ngày 15 ở Việt Nam.
        late_utc = datetime(2026, 3, 14, 23, 30, tzinfo=timezone.utc).isoformat()
        run_sql("INSERT INTO questions (body, created_at) VALUES ('Năm ngoái học được', ?)", last_year)
        run_sql("INSERT INTO questions (body, created_at) VALUES ('Theo giờ Việt Nam', ?)", late_utc)
        run_sql("INSERT INTO questions (body, created_at) VALUES ('Năm nay rồi', ?)", datetime(2028, 3, 15, 9, tzinfo=site.TIMEZONE).isoformat())
        run_sql("INSERT INTO questions (body, created_at) VALUES ('Khác ngày', ?)", datetime(2027, 3, 16, 9, tzinfo=site.TIMEZONE).isoformat())
        with patch_site("today_vn", return_value=fixed):
            html = self.client.get("/ngay-nay").get_data(as_text=True)
        self.assertIn("Năm ngoái học được", html)
        self.assertIn("Theo giờ Việt Nam", html)
        self.assertNotIn("Năm nay rồi", html)
        self.assertNotIn("Khác ngày", html)
        self.assertLess(html.index("2027"), html.index("2026"))

    def test_site_button_stays_for_old_links(self):
        # Trang Hàng xóm đã bỏ, nhưng trang khác có thể vẫn gắn nút 88x31 của trang.
        data = (ROOT / "static" / "88x31.png").read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", data[16:24]), (88, 31))

    def test_webring(self):
        self.assertNotIn('class="ring"', self.client.get("/").get_data(as_text=True))
        self.as_admin()
        self.post("/admin/webring", name="Vòng thử", home="https://ring.example", prev="javascript:x")
        self.assertEqual(site.get_setting.__name__, "get_setting")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM settings WHERE key LIKE 'webring_%'")[0][0], 0)
        self.post("/admin/webring", name="Vòng thử", home="https://ring.example", next="https://sau.example")
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('class="ring"', html)
        self.assertIn('href="https://sau.example"', html)
        self.post("/admin/webring", name="", home="", prev="", next="")
        self.assertNotIn('class="ring"', self.client.get("/").get_data(as_text=True))

    def test_design_archive(self):
        html = self.client.get("/luu-tru").get_data(as_text=True)
        self.assertIn("đang dùng", html)
        self.assertEqual(self.client.get("/luu-tru/1999").status_code, 404)
        with mock.patch.dict(site.DESIGNS, {"2025": "Bản thử"}):
            css = ROOT / "static" / "luu-tru" / "2025.css"
            css.parent.mkdir(exist_ok=True)
            css.write_text("body{}", encoding="utf-8")
            try:
                self.client.get("/luu-tru/2025")
                self.assertIn("/static/luu-tru/2025.css", self.client.get("/").get_data(as_text=True))
                self.client.get("/luu-tru/hien-tai")
                self.assertIn("/static/style.css", self.client.get("/").get_data(as_text=True))
            finally:
                css.unlink()
                if not any(css.parent.iterdir()):
                    css.parent.rmdir()


class BooksAndPicksTests(GardenCase):
    def test_book_score_sorts_and_shows(self):
        self.as_admin()
        self.post("/admin/tu-sach", title="Sách thường")
        self.post("/admin/tu-sach", title="Sách hay", score="9")
        self.post("/admin/tu-sach", title="Sách vừa", score="6")
        self.post("/admin/tu-sach", title="Sai điểm", score="11")
        self.post("/admin/tu-sach", title="Sai điểm 2", score="-1")
        titles = [row["title"] for row in site.load_books(sqlite3_rows())[1]]
        self.assertEqual(titles, ["Sách hay", "Sách vừa", "Sách thường"])
        html = self.client.get("/tu-sach").get_data(as_text=True)
        self.assertIn("9/10", html)
        book_id = run_sql("SELECT id FROM books WHERE title = 'Sách thường'")[0][0]
        self.post(f"/admin/tu-sach/{book_id}/sua", doi="diem", score="10")
        self.assertEqual(run_sql("SELECT score FROM books WHERE id = ?", book_id)[0][0], 10)
        self.post(f"/admin/tu-sach/{book_id}/sua", doi="diem", score="")
        self.assertIsNone(run_sql("SELECT score FROM books WHERE id = ?", book_id)[0][0])




def sqlite3_rows():
    db = sqlite3.connect(site.DB_PATH)
    db.row_factory = sqlite3.Row
    return db


class MigrationTests(unittest.TestCase):
    def test_old_database_gets_new_columns(self):
        path = Path(site.DB_PATH).with_name("cu.db")
        old = sqlite3.connect(path)
        old.executescript(
            "CREATE TABLE books (id INTEGER PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL DEFAULT '',"
            " note TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'read', favorite INTEGER NOT NULL DEFAULT 0,"
            " created_at TEXT NOT NULL);"
            "INSERT INTO books (title, created_at) VALUES ('Giữ nguyên', '2026-10-30T00:00:00+00:00');"
            "CREATE TABLE picks (id INTEGER PRIMARY KEY, title TEXT NOT NULL, link TEXT NOT NULL UNIQUE,"
            " source TEXT NOT NULL DEFAULT '', comment TEXT NOT NULL, created_at TEXT NOT NULL);"
        )
        old.commit()
        old.close()
        try:
            with patch_site("DB_PATH", path):
                site.init_db()
                site.init_db()  # Chạy lần hai không lỗi.
            db = sqlite3.connect(path)
            columns = {row[1] for row in db.execute("PRAGMA table_info(books)")}
            self.assertIn("score", columns)
            self.assertIn("via", {row[1] for row in db.execute("PRAGMA table_info(picks)")})
            self.assertEqual(db.execute("SELECT title, score FROM books").fetchall(), [("Giữ nguyên", None)])
            db.close()
        finally:
            for suffix in ("", "-wal", "-shm"):
                Path(str(path) + suffix).unlink(missing_ok=True)


class BrowserScriptTests(unittest.TestCase):
    def test_reader_mode_and_sound_are_wired(self):
        code = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
        self.assertIn('document.documentElement.classList.add("reader")', code)
        self.assertIn("reader: function", code)
        self.assertIn("sound: function", code)
        # Âm thanh mặc định tắt: chỉ phát khi đã lưu "1".
        self.assertIn('return recall(SOUND_KEY) === "1";', code)
        self.assertIn("data-reader-toggle", (ROOT / "templates" / "base.html").read_text(encoding="utf-8"))
        self.assertIn('classList.contains("reader")', (ROOT / "static" / "rain.js").read_text(encoding="utf-8"))

    def test_new_text_has_no_long_dash(self):
        for path in [ROOT / "garden.py", *(ROOT / "templates").glob("*.html")]:
            with self.subTest(path=path.name):
                self.assertNotIn("—", path.read_text(encoding="utf-8"))
