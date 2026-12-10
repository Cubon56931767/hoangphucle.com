"""Kiểm tra mục Ghi chép: tủ sách, dự đoán, câu hỏi, và link cũ của các mục đã bỏ."""
import json
import re
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

from test_app import SiteTestCase, TEST_PASSWORD, run_sql, site

ATOM = "{http://www.w3.org/2005/Atom}"


class NotebookCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        for table in ("picks", "til", "books", "predictions", "questions"):
            run_sql(f"DELETE FROM {table}")

    def token(self):
        html = self.client.get("/so-luu-but").get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def login(self):
        self.client.post("/admin/login", data={"csrf_token": self.token(), "password": TEST_PASSWORD})

    def post(self, path, **fields):
        return self.client.post(path, data={"csrf_token": self.token(), **fields}, follow_redirects=True)

    def future(self, days=30):
        return (datetime.now(site.TIMEZONE).date() + timedelta(days=days)).isoformat()


class AccessTests(NotebookCase):
    def test_every_write_needs_login(self):
        run_sql("INSERT INTO questions (body, created_at) VALUES ('giu lai', ?)", site.utc_now())
        for path, fields in [
            ("/admin/tu-sach", {"title": "Sách"}),
            ("/admin/tu-sach/1/sua", {"doi": "da-doc"}),
            ("/admin/du-doan", {"claim": "A", "confidence": "70", "due_on": self.future()}),
            ("/admin/du-doan/1/cham", {"outcome": "dung"}),
            ("/admin/cau-hoi/1/xoa", {}),
        ]:
            with self.subTest(path=path):
                response = self.client.post(path, data={"csrf_token": self.token(), **fields})
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/admin"))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM questions")[0][0], 1)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM books")[0][0], 0)

    def test_admin_page_needs_login(self):
        self.assertEqual(self.client.get("/admin/ghi-chep").status_code, 302)

    def test_writes_need_the_form_token(self):
        self.login()
        self.assertEqual(self.client.post("/admin/tu-sach", data={"title": "Sách"}).status_code, 400)

    def test_unknown_kind_cannot_delete(self):
        self.login()
        self.assertEqual(self.post("/admin/messages/1/xoa").status_code, 404)


class NavigationTests(NotebookCase):
    def test_menu_item_appears_only_with_content(self):
        self.assertNotIn('href="/ghi-chep"', self.client.get("/").get_data(as_text=True))
        run_sql("INSERT INTO questions (body, created_at) VALUES ('Câu đầu', ?)", site.utc_now())
        self.assertIn('href="/ghi-chep"', self.client.get("/").get_data(as_text=True))

    def test_empty_pages_still_open_politely(self):
        for path in ["/ghi-chep", "/tu-sach", "/du-doan"]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn("quay lại sau", response.get_data(as_text=True))


class RemovedPagesTests(NotebookCase):
    """Khuyên đọc, Học được, Câu hay Kindle, Máy tính tài chính, Hàng xóm đã bỏ ngày 19/11/2026: link cũ chuyển hẳn."""

    def test_old_links_move_permanently(self):
        for path, target in (("/khuyen-doc", "/ghi-chep"), ("/hoc-duoc", "/ghi-chep"), ("/trich-dan", "/tu-sach"),
                             ("/trich-dan/12", "/tu-sach"), ("/trich-dan/ngau-nhien", "/tu-sach"),
                             ("/may-tinh", "/thi-truong"), ("/hang-xom", "/")):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response.headers["Location"], target)

    def test_old_data_never_shows(self):
        now = site.utc_now()
        run_sql("INSERT INTO picks (title, link, comment, created_at) VALUES ('Bài cũ', 'https://a.vn', 'C', ?)", now)
        run_sql("INSERT INTO til (body, created_at) VALUES ('Ghi cũ', ?)", now)
        for path in ("/", "/doc-tin", "/ghi-chep", "/feed.xml", "/tim?q=cu"):
            with self.subTest(path=path):
                html = self.client.get(path).get_data(as_text=True)
                self.assertNotIn("Bài cũ", html)
                self.assertNotIn("Ghi cũ", html)


class BookTests(NotebookCase):
    def test_books_group_and_change(self):
        self.login()
        self.post("/admin/tu-sach", title="Sách A", author="Tác giả", status="reading")
        self.post("/admin/tu-sach", title="Sách B", favorite="1", note="Nên đọc")
        html = self.client.get("/tu-sach").get_data(as_text=True)
        self.assertLess(html.index("Đang đọc"), html.index("Sách A"))
        self.assertLess(html.index("Sách A"), html.index("Đã đọc</h2>"))
        self.assertLess(html.index("Đã đọc</h2>"), html.index("Sách B"))
        self.assertIn(">rất hay<", html)
        book_id = run_sql("SELECT id FROM books WHERE title = 'Sách A'")[0][0]
        self.post(f"/admin/tu-sach/{book_id}/sua", doi="da-doc")
        self.post(f"/admin/tu-sach/{book_id}/sua", doi="rat-hay")
        self.assertEqual(run_sql("SELECT status, favorite FROM books WHERE id = ?", book_id)[0], ("read", 1))
        self.assertEqual(self.post(f"/admin/tu-sach/{book_id}/sua", doi="la").status_code, 400)


class PredictionTests(NotebookCase):
    def add(self, claim="VN-Index trên 2.000", confidence="70", due=None):
        return self.post("/admin/du-doan", claim=claim, confidence=confidence, due_on=due or self.future())

    def test_page_always_says_not_investment_advice(self):
        self.assertIn("không phải lời khuyên đầu tư", self.client.get("/du-doan").get_data(as_text=True))

    def test_bad_values_are_refused(self):
        self.login()
        for args in [
            {"confidence": "49"}, {"confidence": "100"}, {"confidence": "abc"},
            {"due": "2020-01-01"}, {"due": "khong-phai-ngay"}, {"claim": ""}, {"claim": "x" * 301},
        ]:
            with self.subTest(args=args):
                self.add(**args)
                self.assertEqual(run_sql("SELECT COUNT(*) FROM predictions")[0][0], 0)

    def test_scoring_and_brier(self):
        self.login()
        self.add("Đúng", "80")
        self.add("Sai", "60")
        rows = dict(run_sql("SELECT claim, id FROM predictions"))
        self.post(f"/admin/du-doan/{rows['Đúng']}/cham", outcome="dung", review="Trúng")
        self.post(f"/admin/du-doan/{rows['Sai']}/cham", outcome="sai")
        html = self.client.get("/du-doan").get_data(as_text=True)
        # ((0,8 - 1)^2 + (0,6 - 0)^2) / 2 = 0,20
        self.assertIn("<dd>0,20</dd>", html)
        self.assertIn("<dd>2</dd>", html)
        self.assertIn("Trúng", html)

    def test_a_scored_prediction_cannot_be_scored_again(self):
        self.login()
        self.add()
        item = run_sql("SELECT id FROM predictions")[0][0]
        self.post(f"/admin/du-doan/{item}/cham", outcome="dung")
        self.post(f"/admin/du-doan/{item}/cham", outcome="sai")
        self.assertEqual(run_sql("SELECT outcome FROM predictions")[0][0], 1)

    def test_overdue_is_marked(self):
        run_sql("INSERT INTO predictions (claim, confidence, due_on, created_at) VALUES ('Quá hạn', 70, '2020-01-01', ?)",
                site.utc_now())
        self.assertIn("đến hạn, chờ chấm", self.client.get("/du-doan").get_data(as_text=True))


class FeedTests(NotebookCase):
    def entries(self):
        response = self.client.get("/feed.xml")
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/atom+xml", response.headers["Content-Type"])
        return ET.fromstring(response.get_data()).findall(f"{ATOM}entry")

    def test_empty_feed_is_valid(self):
        self.assertEqual(self.entries(), [])

    def test_feed_has_all_kinds_and_escapes_text(self):
        now = site.utc_now()
        run_sql("INSERT INTO predictions (claim, confidence, due_on, created_at) VALUES ('Đoán A & <b>', 70, '2030-01-01', ?)", now)
        run_sql("INSERT INTO predictions (claim, confidence, due_on, created_at) VALUES ('Đoán hai', 60, '2030-01-01', ?)", now)
        entries = self.entries()
        self.assertEqual(len(entries), 2)
        titles = [entry.find(f"{ATOM}title").text for entry in entries]
        self.assertIn("Dự đoán: Đoán A & <b>", titles)
        self.assertTrue(all(entry.find(f"{ATOM}link").attrib["href"].startswith("https://hoangphucle.com/du-doan#d")
                            for entry in entries))
        self.assertEqual(len({entry.find(f"{ATOM}id").text for entry in entries}), 2)

    def test_pages_point_to_the_feed(self):
        self.assertIn('type="application/atom+xml"', self.client.get("/").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
