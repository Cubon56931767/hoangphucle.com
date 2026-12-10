"""Kiểm tra Thư viện tài liệu: tải lên trong /admin, bạn bè xem và tải về."""
import hashlib
import io
import re
import shutil
import unittest

import library
from test_app import SiteTestCase, patch_site, run_sql, site

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
DOCX = b"PK\x03\x04" + b"\x00" * 200


def upload(client, token, data, filename, **fields):
    form = {"csrf_token": token, "file": (io.BytesIO(data), filename), **fields}
    return client.post("/admin/thu-vien/tai-len", data=form, content_type="multipart/form-data")


class LibraryCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.clear()

    def tearDown(self):
        self.clear()
        super().tearDown()

    def clear(self):
        run_sql("DELETE FROM library_files")
        shutil.rmtree(site.LIBRARY_DIR, ignore_errors=True)

    def send(self, data=PDF, filename="Bài giảng.pdf", **fields):
        return upload(self.client, self.token("/admin"), data, filename, **fields)

    def only(self):
        rows = run_sql("SELECT token, stored, filename, title, visibility, downloads, sha256 FROM library_files")
        self.assertEqual(len(rows), 1)
        return dict(zip(("token", "stored", "filename", "title", "visibility", "downloads", "sha256"), rows[0]))


class UploadTests(LibraryCase):
    def test_stranger_cannot_upload_even_a_big_file(self):
        big = PDF + b"0" * (2 * 1024 * 1024)
        response = upload(self.client, self.token("/admin"), big, "a.pdf")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin"))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM library_files")[0][0], 0)
        self.assertFalse(site.LIBRARY_DIR.exists() and any(site.LIBRARY_DIR.iterdir()))

    def test_upload_and_share(self):
        self.login()
        response = self.send(note="Tài liệu ôn thi")
        self.assertEqual(response.status_code, 302)
        item = self.only()
        self.assertEqual((item["filename"], item["title"], item["visibility"]), ("Bài giảng.pdf", "Bài giảng", "public"))
        stored = site.LIBRARY_DIR / item["stored"]
        self.assertEqual(stored.read_bytes(), PDF)
        self.assertEqual(item["sha256"], hashlib.sha256(PDF).hexdigest())
        self.assertRegex(item["stored"], r"^[0-9a-f]{32}$")
        html = self.client.get("/thu-vien").get_data(as_text=True)
        self.assertIn("Bài giảng", html)
        self.assertIn("Tài liệu ôn thi", html)
        self.assertIn("Xem trong trình duyệt", html)
        self.assertIn('href="/thu-vien"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn(f"https://hoangphucle.com/thu-vien/{item['token']}",
                      self.client.get("/admin/thu-vien").get_data(as_text=True))

    def test_rejects_wrong_or_dangerous_files(self):
        self.login()
        for data, name in [
            (b"<html><script>alert(1)</script></html>", "trang.html"),
            (b"<svg onload=alert(1)>", "anh.svg"),
            (b"<html>gia dang pdf</html>", "gia.pdf"),
            (b"MZ\x90\x00", "chuong-trinh.exe"),
            (PDF, "khong-co-duoi"),
            (b"", "rong.pdf"),
            (b"\xff\xfe\x00b\x00\xe1\x00", "chu.txt"),
            (b"PK\x03\x04", "gia.doc"),
        ]:
            with self.subTest(name=name):
                self.send(data, name)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM library_files")[0][0], 0)
        self.assertEqual([path.name for path in site.LIBRARY_DIR.iterdir()] if site.LIBRARY_DIR.exists() else [], [])

    def test_text_and_office_files(self):
        self.login()
        self.send("Ghi chú tiếng Việt\n".encode(), "ghi-chu.txt")
        self.send(DOCX, "Luận văn.docx")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM library_files")[0][0], 2)

    def test_too_big(self):
        self.login()
        with patch_site("LIBRARY_MAX_BYTES", 1024):
            response = self.client.post(
                "/admin/thu-vien/tai-len", content_type="multipart/form-data", follow_redirects=True,
                data={"csrf_token": self.token("/admin"), "file": (io.BytesIO(PDF + b"0" * 200_000), "lon.pdf")},
            )
        self.assertIn("File lớn quá", response.get_data(as_text=True))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM library_files")[0][0], 0)

    def test_filename_cannot_escape(self):
        self.assertEqual(library.clean_filename("../../etc/Báo cáo\x00.pdf"), "Báo cáo.pdf")
        self.assertEqual(library.clean_filename("C:\\Users\\a\\x.pdf"), "x.pdf")
        long_name = library.clean_filename("a" * 400 + ".pdf")
        self.assertTrue(long_name.endswith(".pdf"))
        self.assertLessEqual(len(long_name), library.NAME_MAX)
        library.remove(site.LIBRARY_DIR, "../../app.py")
        self.assertTrue((site.BASE_DIR / "app.py").exists())

    def test_human_size(self):
        self.assertEqual(library.human_size(512), "512 byte")
        self.assertEqual(library.human_size(1536), "1,5 KB")
        self.assertEqual(library.human_size(50 * 1024 * 1024), "50 MB")


class DownloadTests(LibraryCase):
    def setUp(self):
        super().setUp()
        self.login()
        self.send()
        self.item = self.only()

    def test_download_is_an_attachment_with_the_real_name(self):
        response = self.client.get(f"/thu-vien/{self.item['token']}/tai")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(), PDF)
        disposition = response.headers["Content-Disposition"]
        self.assertTrue(disposition.startswith("attachment"))
        self.assertIn("filename*=UTF-8''B%C3%A0i%20gi%E1%BA%A3ng.pdf", disposition)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("noindex", response.headers["X-Robots-Tag"])
        self.assertNotIn("sandbox", response.headers["Content-Security-Policy"])
        response.close()
        self.assertEqual(self.only()["downloads"], 1)

    def test_view_in_browser_is_sandboxed(self):
        response = self.client.get(f"/thu-vien/{self.item['token']}/tai?xem=1")
        self.assertTrue(response.headers["Content-Disposition"].startswith("inline"))
        self.assertTrue(response.headers["Content-Security-Policy"].endswith("; sandbox"))
        self.assertEqual(response.mimetype, "application/pdf")
        response.close()

    def test_resumed_download_counts_once(self):
        url = f"/thu-vien/{self.item['token']}/tai"
        self.client.get(url, headers={"Range": "bytes=0-9"}).close()
        self.client.get(url, headers={"Range": "bytes=10-"}).close()
        self.assertEqual(self.only()["downloads"], 1)

    def test_rate_limited(self):
        url = f"/thu-vien/{self.item['token']}/tai"
        codes = []
        for _ in range(62):
            response = self.client.get(url, headers={"CF-Connecting-IP": "198.51.100.20"})
            codes.append(response.status_code)
            response.close()
        self.assertIn(429, codes)

    def test_unknown_token(self):
        for token in ["khong-co", "..%2F..%2Fapp.py", self.item["stored"]]:
            with self.subTest(token=token):
                self.assertEqual(self.client.get(f"/thu-vien/{token}").status_code, 404)
                self.assertEqual(self.client.get(f"/thu-vien/{token}/tai").status_code, 404)

    def test_missing_file_on_disk_is_404(self):
        (site.LIBRARY_DIR / self.item["stored"]).unlink()
        self.assertEqual(self.client.get(f"/thu-vien/{self.item['token']}").status_code, 404)


class SharingTests(LibraryCase):
    def setUp(self):
        super().setUp()
        self.login()

    def file_id(self):
        return run_sql("SELECT id FROM library_files")[0][0]

    def test_link_only_file(self):
        self.send(visibility="link")
        item = self.only()
        self.assertEqual(item["visibility"], "link")
        self.assertIn("chưa có tài liệu", self.client.get("/thu-vien").get_data(as_text=True))
        self.assertNotIn('href="/thu-vien"', self.client.get("/trang").get_data(as_text=True))
        response = self.client.get(f"/thu-vien/{item['token']}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("noindex", response.headers["X-Robots-Tag"])
        self.assertIn("chỉ mở được bằng link", response.get_data(as_text=True))

    def test_new_link_kills_old_one(self):
        self.send()
        old = self.only()["token"]
        self.admin_post(f"/admin/thu-vien/{self.file_id()}/sua", doi="link-moi")
        new = self.only()["token"]
        self.assertNotEqual(old, new)
        self.assertEqual(self.client.get(f"/thu-vien/{old}").status_code, 404)
        self.assertEqual(self.client.get(f"/thu-vien/{new}").status_code, 200)

    def test_edit_and_delete(self):
        self.send()
        self.admin_post(f"/admin/thu-vien/{self.file_id()}/sua", title="Tên mới", note="Ghi chú", visibility="link")
        item = self.only()
        self.assertEqual((item["title"], item["visibility"]), ("Tên mới", "link"))
        stored = site.LIBRARY_DIR / item["stored"]
        self.admin_post(f"/admin/thu-vien/{self.file_id()}/bo")
        self.assertEqual(run_sql("SELECT COUNT(*) FROM library_files")[0][0], 0)
        self.assertFalse(stored.exists())

    def test_admin_actions_need_login(self):
        self.send()
        file_id = self.file_id()
        self.client.post("/admin/logout", data={"csrf_token": self.token("/admin")})
        for path in [f"/admin/thu-vien/{file_id}/sua", f"/admin/thu-vien/{file_id}/bo"]:
            with self.subTest(path=path):
                response = self.admin_post(path, title="X", doi="link-moi")
                self.assertTrue(response.headers["Location"].endswith("/admin"))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM library_files")[0][0], 1)
        self.assertEqual(self.client.get("/admin/thu-vien").status_code, 302)


if __name__ == "__main__":
    unittest.main()
