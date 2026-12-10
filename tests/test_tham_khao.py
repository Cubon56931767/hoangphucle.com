"""Tài liệu tham khảo (/tham-khao): nhận dạng DOI, ISBN; đổi dữ liệu Crossref, Open Library, trang web sang CSL-JSON;
chặn địa chỉ nội bộ; file Word; định dạng trích dẫn (static/tham-khao.js, chạy bằng Node nếu có). Không gọi mạng thật."""
import io
import json
import shutil
import subprocess
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from test_app import SiteTestCase, token_from

import tra_nguon  # noqa: E402 - test_app đặt đường dẫn và .env thử trước.

ROOT = Path(__file__).resolve().parent.parent

# Dạng rút gọn đúng như api.crossref.org/works/10.1038/nature14539 trả về.
CROSSREF = {
    "DOI": "10.1038/nature14539", "type": "journal-article", "title": ["Deep learning"],
    "author": [{"given": "Yann", "family": "LeCun"}, {"given": "Yoshua", "family": "Bengio"},
               {"given": "Geoffrey", "family": "Hinton"}],
    "container-title": ["Nature"], "volume": "521", "issue": "7553", "page": "436-444", "publisher": "Springer Science and Business Media LLC",
    "issued": {"date-parts": [[2015, 5, 27]]}, "URL": "https://doi.org/10.1038/nature14539",
}
OPEN_LIBRARY = {"ISBN:9780262035613": {
    "title": "Deep Learning", "authors": [{"name": "Ian Goodfellow"}, {"name": "Yoshua Bengio"}, {"name": "Aaron Courville"}],
    "publishers": [{"name": "The MIT Press"}], "publish_places": [{"name": "Cambridge, Massachusetts"}],
    "publish_date": "November 18, 2016",
}}
TRANG = """<html><head><title>Ignore me</title>
<meta property="og:title" content="Inflation outlook for 2027">
<meta property="og:site_name" content="Example Economics">
<meta name="author" content="Jane Doe">
<meta property="article:published_time" content="2026-03-05T08:00:00Z">
</head><body></body></html>"""
TRANG_CO_DOI = '<html><head><meta name="citation_doi" content="10.1038/nature14539"><title>x</title></head></html>'


class NhanDangTests(unittest.TestCase):
    def test_doi(self):
        self.assertEqual(tra_nguon.nhan_dang("10.1038/NATURE14539"), ("doi", "10.1038/nature14539"))
        self.assertEqual(tra_nguon.nhan_dang("https://doi.org/10.1080/0960310042000187270."),
                         ("doi", "10.1080/0960310042000187270"))
        self.assertEqual(tra_nguon.nhan_dang("doi: 10.1016/j.jfineco.2020.01.001"), ("doi", "10.1016/j.jfineco.2020.01.001"))

    def test_arxiv(self):
        self.assertEqual(tra_nguon.nhan_dang("https://arxiv.org/abs/1706.03762v7"), ("doi", "10.48550/arxiv.1706.03762"))

    def test_isbn_dung_so_kiem_tra(self):
        self.assertEqual(tra_nguon.nhan_dang("978-0-262-03561-3"), ("isbn", "9780262035613"))
        self.assertEqual(tra_nguon.nhan_dang("ISBN 0-306-40615-2"), ("isbn", "0306406152"))
        self.assertEqual(tra_nguon.nhan_dang("9780262035614")[0], "tim")  # sai số kiểm tra
        self.assertEqual(tra_nguon.isbn13("0306406152"), "9780306406157")

    def test_url_va_tim(self):
        self.assertEqual(tra_nguon.nhan_dang("https://example.com/a"), ("url", "https://example.com/a"))
        self.assertEqual(tra_nguon.nhan_dang("www.example.com/a")[0], "url")
        self.assertEqual(tra_nguon.nhan_dang("Thinking, Fast and Slow"), ("tim", "Thinking, Fast and Slow"))
        with self.assertRaises(tra_nguon.LoiTra):
            tra_nguon.nhan_dang("   ")

    def test_ten_nguoi(self):
        self.assertEqual(tra_nguon.ten_nguoi("Ian Goodfellow"), {"given": "Ian", "family": "Goodfellow"})
        self.assertEqual(tra_nguon.ten_nguoi("Goodfellow, Ian J."), {"family": "Goodfellow", "given": "Ian J."})
        self.assertEqual(tra_nguon.ten_nguoi("Ludwig van Beethoven"), {"given": "Ludwig", "family": "van Beethoven"})
        self.assertEqual(tra_nguon.ten_nguoi("World Bank"), {"literal": "World Bank"})

    def test_ngay(self):
        self.assertEqual(tra_nguon.ngay_tu_chuoi("November 18, 2016"), [2016, 11, 18])
        self.assertEqual(tra_nguon.ngay_tu_chuoi("2026-03-05T08:00:00Z"), [2026, 3, 5])
        self.assertEqual(tra_nguon.ngay_tu_chuoi("c1999"), [1999])
        self.assertIsNone(tra_nguon.ngay_tu_chuoi("không rõ"))


class DoiDuLieuTests(unittest.TestCase):
    def setUp(self):
        tra_nguon.xoa_dem()

    def test_crossref(self):
        csl = tra_nguon.tu_crossref(CROSSREF)
        self.assertEqual(csl["type"], "article-journal")
        self.assertEqual(csl["author"][0], {"family": "LeCun", "given": "Yann"})
        self.assertEqual(csl["issued"], {"date-parts": [[2015, 5, 27]]})
        self.assertEqual(csl["URL"], "https://doi.org/10.1038/nature14539")
        self.assertEqual(csl["_nguon"], "Crossref")

    def test_crossref_bo_the_html(self):
        csl = tra_nguon.tu_crossref({**CROSSREF, "title": ["The <i>p</i>-value &amp; you"], "subtitle": ["A guide"]})
        self.assertEqual(csl["title"], "The p-value & you: A guide")

    def test_tra_doi_goi_crossref_va_nho(self):
        with mock.patch.object(tra_nguon, "_json", return_value={"message": CROSSREF}) as fake:
            self.assertEqual(tra_nguon.tra_doi("10.1038/nature14539")["title"], "Deep learning")
            tra_nguon.tra_doi("https://doi.org/10.1038/nature14539")
        fake.assert_called_once()
        self.assertIn("api.crossref.org/works/10.1038/nature14539", fake.call_args[0][0])

    def test_open_library(self):
        with mock.patch.object(tra_nguon, "_json", return_value=OPEN_LIBRARY):
            csl = tra_nguon.tra_isbn("978-0-262-03561-3")
        self.assertEqual(csl["type"], "book")
        self.assertEqual(csl["publisher"], "The MIT Press")
        self.assertEqual(csl["publisher-place"], "Cambridge, Massachusetts")
        self.assertEqual(csl["issued"], {"date-parts": [[2016]]})
        self.assertEqual(len(csl["author"]), 3)

    def test_isbn_khong_thay(self):
        with mock.patch.object(tra_nguon, "_json", return_value={}):
            with self.assertRaises(tra_nguon.LoiTra):
                tra_nguon.tra_isbn("9780262035613")

    def test_trang_web(self):
        csl = tra_nguon.tu_trang("https://example.com/a", TRANG)
        self.assertEqual(csl["type"], "webpage")
        self.assertEqual(csl["title"], "Inflation outlook for 2027")
        self.assertEqual(csl["container-title"], "Example Economics")
        self.assertEqual(csl["author"], [{"given": "Jane", "family": "Doe"}])
        self.assertEqual(csl["issued"], {"date-parts": [[2026, 3, 5]]})

    def test_trang_co_doi_thi_tra_doi(self):
        self.assertEqual(tra_nguon.tu_trang("https://x.org", TRANG_CO_DOI), ("doi", "10.1038/nature14539"))

    def test_bibtex(self):
        bib = tra_nguon.bibtex(tra_nguon.tu_crossref(CROSSREF))
        self.assertTrue(bib.startswith("@article{lecun2015deep,"))
        self.assertIn("journal = {Nature}", bib)
        self.assertIn("pages = {436--444}", bib)
        self.assertIn("author = {LeCun, Yann and Bengio, Yoshua and Hinton, Geoffrey}", bib)


class SuaSauKhiChayThatTests(unittest.TestCase):
    def test_wikipedia(self):
        page = ('<html><head><title>Deep learning - Wikipedia</title><meta property="og:title" content="Deep learning - Wikipedia">'
                '<meta property="og:site_name" content="Wikipedia"><script type="application/ld+json">{"@type":"Article",'
                '"headline":"subset of machine learning","author":{"@type":"Organization","name":"Contributors to Wikimedia '
                'projects"}}</script></head></html>')
        csl = tra_nguon.tu_trang("https://en.wikipedia.org/wiki/Deep_learning", page)
        self.assertEqual(csl["title"], "Deep learning")
        self.assertEqual(csl["author"], [{"literal": "Contributors to Wikimedia projects"}])

    def test_open_library_bo_nguoi_bien_tap_bo_sach(self):
        data = dict(OPEN_LIBRARY["ISBN:9780262035613"], authors=OPEN_LIBRARY["ISBN:9780262035613"]["authors"] + [
            {"name": "Francis Bach"}], by_statement="Ian Goodfellow, Yoshua Bengio, and Aaron Courville.")
        self.assertEqual([p["family"] for p in tra_nguon._tu_open_library(data, "9780262035613")["author"]],
                         ["Goodfellow", "Bengio", "Courville"])


class SuaLan2Tests(unittest.TestCase):
    def setUp(self):
        tra_nguon.xoa_dem()

    def test_bo_duoi_theo_ten_mien(self):
        page = ('<html><head><meta property="og:title" content="Deep learning - Wikipedia">'
                '<meta property="og:site_name" content="Wikimedia Foundation, Inc."><script type="application/ld+json">'
                '{"@type":"Article","headline":"x","datePublished":"2011-07-20","dateModified":"2026-11-30"}</script>'
                '</head></html>')
        csl = tra_nguon.tu_trang("https://en.wikipedia.org/wiki/Deep_learning", page)
        self.assertEqual(csl["title"], "Deep learning")
        self.assertEqual(csl["issued"], {"date-parts": [[2026, 11, 30]]})
        self.assertEqual(tra_nguon._bo_ten_trang("War and Peace - a novel", "Books", "example.com"), "War and Peace - a novel")

    def test_isbn_doi_chieu_google_books(self):
        ol = dict(OPEN_LIBRARY["ISBN:9780262035613"],
                  authors=OPEN_LIBRARY["ISBN:9780262035613"]["authors"] + [{"name": "Francis Bach"}])

        def gia(url, headers=None):
            if "openlibrary" in url:
                return {"ISBN:9780262035613": ol}
            return {"items": [{"volumeInfo": {"authors": ["Ian Goodfellow", "Yoshua Bengio", "Aaron Courville"]}}]}

        with mock.patch.object(tra_nguon, "_json", side_effect=gia):
            csl = tra_nguon.tra_isbn("9780262035613")
        self.assertEqual([p["family"] for p in csl["author"]], ["Goodfellow", "Bengio", "Courville"])

    def test_isbn_google_loi_thi_giu_nguyen(self):
        def gia(url, headers=None):
            if "openlibrary" in url:
                return OPEN_LIBRARY
            raise OSError("429")

        with mock.patch.object(tra_nguon, "_json", side_effect=gia):
            self.assertEqual(len(tra_nguon.tra_isbn("9780262035613")["author"]), 3)


class WikidataTacGiaTests(unittest.TestCase):
    """Dữ liệu thật 10/12: Open Library ghi Francis Bach là tác giả cuốn Deep Learning, không có by_statement,
    còn Google Books trả 429. Wikidata (Q27986935) chỉ ghi ba tác giả."""

    def _open_library_co_bach(self):
        return dict(OPEN_LIBRARY["ISBN:9780262035613"], authors=OPEN_LIBRARY["ISBN:9780262035613"]["authors"] + [
            {"name": "Francis Bach"}], identifiers={"wikidata": ["Q27986935"]})

    def test_open_library_hoi_wikidata(self):
        def fake(url, headers=None):
            if "Special:EntityData/Q27986935" in url:
                return {"entities": {"Q27986935": {"claims": {"P50": [
                    {"mainsnak": {"datavalue": {"value": {"id": q}}}} for q in ("Q1", "Q2", "Q3")]}}}}
            if "wbgetentities" in url:
                return {"entities": {q: {"labels": {"en": {"value": n}}} for q, n in
                                     (("Q1", "Ian Goodfellow"), ("Q2", "Yoshua Bengio"), ("Q3", "Aaron C. Courville"))}}
            raise AssertionError(url)

        with mock.patch.object(tra_nguon, "_json", side_effect=fake):
            csl = tra_nguon._tu_open_library(self._open_library_co_bach(), "9780262035613")
        self.assertEqual([p["family"] for p in csl["author"]], ["Goodfellow", "Bengio", "Courville"])

    def test_wikidata_loi_thi_giu_nguyen(self):
        with mock.patch.object(tra_nguon, "_json", side_effect=OSError("mạng")):
            csl = tra_nguon._tu_open_library(self._open_library_co_bach(), "9780262035613")
        self.assertEqual(len(csl["author"]), 4)

    def test_mot_tac_gia_khong_hoi_wikidata(self):
        data = dict(OPEN_LIBRARY["ISBN:9780262035613"], authors=[{"name": "Daniel Kahneman"}],
                    identifiers={"wikidata": ["Q1"]})
        with mock.patch.object(tra_nguon, "_json") as fake:
            tra_nguon._tu_open_library(data, "x")
        fake.assert_not_called()


class AnToanTests(unittest.TestCase):
    def test_chan_dia_chi_noi_bo(self):
        for host in ("localhost", "127.0.0.1", "192.168.1.5", "100.64.0.10", "10.0.0.1", "mac.local", "[::1]"):
            self.assertFalse(tra_nguon._host_an_toan(host.strip("[]")), host)

    def test_tai_trang_tu_choi_cong_la_va_giao_thuc_la(self):
        for url in ("http://example.com:8090/", "file:///etc/passwd", "ftp://example.com/", "http://127.0.0.1/"):
            with self.assertRaises(tra_nguon.LoiTra):
                tra_nguon.tai_trang(url)


class TrangTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        tra_nguon.xoa_dem()

    def test_trang_mo_duoc(self):
        page = self.client.get("/tham-khao")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("Tài liệu tham khảo", html)
        self.assertIn("tham-khao.js", html)
        self.assertNotIn("\u2014", html)

    def test_tra_can_csrf(self):
        self.assertEqual(self.client.post("/tham-khao/tra", data={"q": "10.1038/nature14539"}).status_code, 400)

    def test_tra_doi(self):
        token = token_from(self.client.get("/tham-khao").get_data(as_text=True))
        with mock.patch.object(tra_nguon, "_json", return_value={"message": CROSSREF}):
            r = self.client.post("/tham-khao/tra", data={"q": "10.1038/nature14539", "csrf_token": token})
        data = r.get_json()
        self.assertEqual(data["kieu"], "mot")
        self.assertEqual(data["nguon"]["container-title"], "Nature")

    def test_tra_loi_bao_tieng_viet(self):
        token = token_from(self.client.get("/tham-khao").get_data(as_text=True))
        with mock.patch.object(tra_nguon, "_json", side_effect=OSError("mạng")):
            r = self.client.post("/tham-khao/tra", data={"q": "10.1038/zzz", "csrf_token": token})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Không lấy được", r.get_json()["loi"])

    def test_word(self):
        token = token_from(self.client.get("/tham-khao").get_data(as_text=True))
        muc = [[["LeCun, Y. (2015) 'Deep learning', ", False], ["Nature", True], [", 521. <&>", False]]] * 120
        r = self.client.post("/tham-khao/word", data={"csrf_token": token, "ten": "Bài luận 1",
                                                      "du_lieu": json.dumps({"tieu_de": "Reference list", "muc": muc})})
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r.headers["Content-Disposition"])
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            doc = z.read("word/document.xml").decode()
            self.assertIn("[Content_Types].xml", z.namelist())
        self.assertIn("<w:i/></w:rPr><w:t xml:space=\"preserve\">Nature</w:t>", doc)
        self.assertIn("&lt;&amp;&gt;", doc)

    def test_word_sai_dang(self):
        token = token_from(self.client.get("/tham-khao").get_data(as_text=True))
        r = self.client.post("/tham-khao/word", data={"csrf_token": token, "du_lieu": "{\"muc\": [1]}"})
        self.assertEqual(r.status_code, 400)

    def test_co_trong_moi_trang(self):
        self.assertIn("/tham-khao", self.client.get("/trang").get_data(as_text=True))


NODE = shutil.which("node")
JS = """
const t = require(process.argv[1]);
const ds = JSON.parse(process.argv[2]);
const out = {};
for (const k of Object.keys(t.KIEU)) out[k] = t.dinhDangDanhSach(k, ds).map(x => [t.sangChu(x.doan), t.sangChu(x.trongBai), t.sangHtml(x.doan)]);
out.bib = t.bibtex(ds); out.ris = t.ris(ds); out.canh = ds.map(t.canhBao);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "cần Node để chạy static/tham-khao.js")
class DinhDangTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bai = tra_nguon.tu_crossref(CROSSREF)
        with mock.patch.object(tra_nguon, "_json", return_value=OPEN_LIBRARY):
            tra_nguon.xoa_dem()
            sach = tra_nguon.tra_isbn("9780262035613")
        web = {"type": "webpage", "title": "Inflation outlook", "container-title": "Example Economics",
               "author": [{"literal": "World Bank"}], "issued": {"date-parts": [[2026, 3, 5]]},
               "URL": "https://example.com/a", "accessed": {"date-parts": [[2026, 12, 10]]}}
        chuong = {"type": "chapter", "title": "Monetary policy", "container-title": "Handbook of Macroeconomics",
                  "author": [{"family": "Smith", "given": "John Andrew"}], "editor": [{"family": "Taylor", "given": "John B."},
                                                                                    {"family": "Uhlig", "given": "Harald"}],
                  "publisher": "Elsevier", "publisher-place": "Amsterdam", "page": "1-50", "issued": {"date-parts": [[2016]]}}
        cung = dict(chuong, title="Fiscal policy")
        cls.ds = [bai, sach, web, chuong, cung]
        run = subprocess.run([NODE, "-e", JS, str(ROOT / "static" / "tham-khao.js"), json.dumps(cls.ds)],
                             capture_output=True, text=True, timeout=30, check=True)
        cls.out = json.loads(run.stdout)

    def test_harvard(self):
        h = [x[0] for x in self.out["harvard"]]
        self.assertIn("Goodfellow, I., Bengio, Y. and Courville, A. (2016) Deep Learning. "
                      "Cambridge, Massachusetts: The MIT Press.", h)
        self.assertIn("LeCun, Y., Bengio, Y. and Hinton, G. (2015) 'Deep learning', Nature, 521(7553), pp. 436–444. "
                      "Available at: https://doi.org/10.1038/nature14539.", h)
        self.assertIn("World Bank (2026) Inflation outlook. Available at: https://example.com/a "
                      "(Accessed: 10 December 2026).", h)
        self.assertIn("Smith, J.A. (2016a) 'Fiscal policy', in Taylor, J.B. and Uhlig, H. (eds) Handbook of Macroeconomics. "
                      "Amsterdam: Elsevier, pp. 1–50.", h)
        trong = [x[1] for x in self.out["harvard"]]
        self.assertIn("(LeCun, Bengio and Hinton, 2015)", trong)
        self.assertIn("(Smith, 2016b)", trong)
        self.assertIn("<i>Nature</i>", "".join(x[2] for x in self.out["harvard"]))

    def test_apa(self):
        a = [x[0] for x in self.out["apa"]]
        self.assertIn("LeCun, Y., Bengio, Y., & Hinton, G. (2015). Deep learning. Nature, 521(7553), 436–444. "
                      "https://doi.org/10.1038/nature14539", a)
        self.assertIn("Goodfellow, I., Bengio, Y., & Courville, A. (2016). Deep Learning. The MIT Press.", a)
        self.assertIn("Smith, J. A. (2016a). Fiscal policy. In J. B. Taylor & H. Uhlig (Eds.), Handbook of Macroeconomics "
                      "(pp. 1–50). Elsevier.", a)
        self.assertIn("(LeCun et al., 2015)", [x[1] for x in self.out["apa"]])

    def test_mla_chicago_ieee(self):
        self.assertIn("LeCun, Yann, et al. “Deep Learning.”".replace("Learning", "learning"),
                      "".join(x[0] for x in self.out["mla"]))
        self.assertIn("Nature, vol. 521, no. 7553, 27 May 2015, pp. 436–444, https://doi.org/10.1038/nature14539.",
                      "".join(x[0] for x in self.out["mla"]))
        self.assertIn("LeCun, Yann, Yoshua Bengio, and Geoffrey Hinton. 2015. “Deep learning.” Nature 521 (7553): "
                      "436–444. https://doi.org/10.1038/nature14539.", [x[0] for x in self.out["chicago"]])
        self.assertIn("[1] Y. LeCun, Y. Bengio, and G. Hinton, “Deep learning,” Nature, vol. 521, no. 7553, "
                      "pp. 436–444, May 27, 2015, doi: 10.1038/nature14539.".replace("May 27", "May 27"),
                      [x[0] for x in self.out["ieee"]])

    def test_xuat_va_canh_bao(self):
        self.assertIn("@article{lecun2015deep,", self.out["bib"])
        self.assertIn("@incollection{smith2016monetary,", self.out["bib"])
        self.assertIn("TY  - JOUR", self.out["ris"])
        self.assertEqual(self.out["canh"][0], [])
        self.assertTrue(any("năm" in w for w in json.loads(subprocess.run(
            [NODE, "-e", "const t=require(process.argv[1]);console.log(JSON.stringify(t.canhBao({type:'book',title:'X'})))",
             str(ROOT / "static" / "tham-khao.js")], capture_output=True, text=True, check=True).stdout)))


class KhongGachDaiTests(unittest.TestCase):
    def test_khong_co_gach_dai(self):
        for path in ("tra_nguon.py", "trang/tham_khao.py", "static/tham-khao.js", "templates/tham_khao.html",
                     "frontend/styles/pages/tham-khao.css"):
            self.assertNotIn("\u2014", (ROOT / path).read_text(encoding="utf-8"), path)


if __name__ == "__main__":
    unittest.main()


class TaiKhoanTests(SiteTestCase):
    """Dự án lưu theo tài khoản LaTeX Editor, chia sẻ theo tên đăng nhập."""

    def setUp(self):
        super().setUp()
        from test_app import run_sql
        for bang in ("tk_nguon", "tk_thanh_vien", "tk_du_an", "latex_phien", "latex_nguoi"):
            run_sql(f"DELETE FROM {bang}")

    def khach(self, ten, ip):
        from test_app import site
        c = site.app.test_client()
        token = token_from(c.get("/tham-khao").get_data(as_text=True))
        r = c.post("/latex/dang-ky", data={"csrf_token": token, "ten_dang_nhap": ten, "ten_hien": ten.title(),
                                           "mat_khau": "matkhau123", "sau": "/tham-khao"},
                   headers={"CF-Connecting-IP": ip})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/tham-khao"), r.headers["Location"])
        c.token = token
        return c

    def post(self, c, path, **data):
        return c.post("/tham-khao/api/du-an" + path, data={"csrf_token": c.token, **data})

    def test_cookie_dung_chung_va_sau_hop_le(self):
        c = self.khach("minhanh", "203.0.113.40")
        cookie = c.get_cookie("latex_phien")
        self.assertIsNotNone(cookie)
        self.assertEqual(cookie.path, "/")
        self.assertTrue(cookie.http_only)
        html = c.get("/tham-khao").get_data(as_text=True)
        self.assertIn('data-dang-nhap="1"', html)
        self.assertIn("minhanh", html)
        self.assertNotIn("\u2014", html)
        r = c.post("/latex/dang-xuat", data={"csrf_token": c.token, "sau": "//evil.example/"})
        self.assertTrue(r.headers["Location"].endswith("/latex"), r.headers["Location"])
        self.assertIsNone(c.get_cookie("latex_phien"))
        self.assertIn('data-dang-nhap="0"', c.get("/tham-khao").get_data(as_text=True))
        self.assertEqual(c.get("/tham-khao/api/du-an").status_code, 401)

    def test_du_an_nguon_va_quyen(self):
        a = self.khach("minhanh", "203.0.113.41")
        b = self.khach("lan", "203.0.113.42")
        c = self.khach("hoa", "203.0.113.43")
        d = self.post(a, "/tao", ten="Bài luận kinh tế", kieu="apa").get_json()["du_an"]
        self.assertEqual((d["ten"], d["kieu"], d["quyen"]), ("Bài luận kinh tế", "apa", "chu"))
        bai = tra_nguon.tu_crossref(CROSSREF)
        d = self.post(a, f"/{d['id']}/nguon/them", du_lieu=json.dumps([bai, {**bai, "title": "Khác", "_id": "x"}])).get_json()["du_an"]
        self.assertEqual([n["title"] for n in d["nguon"]], ["Deep learning", "Khác"])
        ma = d["nguon"][1]["_id"]
        # Người ngoài không thấy, không sửa được.
        self.assertEqual(b.get("/tham-khao/api/du-an").get_json()["du_an"], [])
        self.assertEqual(self.post(b, f"/{d['id']}/nguon/{ma}/xoa").status_code, 404)
        # Mời lan được sửa, hoa chỉ xem.
        self.assertEqual(self.post(b, f"/{d['id']}/chia-se", ten_dang_nhap="hoa").status_code, 404)
        self.assertEqual(self.post(a, f"/{d['id']}/chia-se", ten_dang_nhap="khongco").status_code, 404)
        self.post(a, f"/{d['id']}/chia-se", ten_dang_nhap="Lan", quyen="sua")
        d = self.post(a, f"/{d['id']}/chia-se", ten_dang_nhap="hoa", quyen="xem").get_json()["du_an"]
        self.assertEqual([(t["ten_dang_nhap"], t["quyen"]) for t in d["thanh_vien"]], [("hoa", "xem"), ("lan", "sua")])
        cua_b = b.get("/tham-khao/api/du-an").get_json()["du_an"]
        self.assertEqual((len(cua_b), cua_b[0]["quyen"], cua_b[0]["chu"]["ten_dang_nhap"]), (1, "sua", "minhanh"))
        r = self.post(b, f"/{d['id']}/nguon/{ma}/sua", du_lieu=json.dumps({**bai, "title": "Đã sửa"}))
        self.assertEqual(r.get_json()["du_an"]["nguon"][1]["title"], "Đã sửa")
        self.assertEqual(self.post(b, f"/{d['id']}/chia-se", ten_dang_nhap="hoa", bo="1").status_code, 403)
        # hoa chỉ xem.
        self.assertEqual(self.post(c, f"/{d['id']}/nguon/them", du_lieu=json.dumps(bai)).status_code, 403)
        self.assertEqual(self.post(c, f"/{d['id']}/nguon/{ma}/xoa").status_code, 403)
        self.assertEqual(self.post(c, f"/{d['id']}/sua", kieu="mla").status_code, 403)
        # Sai dạng, mã nguồn lạ.
        self.assertEqual(self.post(a, f"/{d['id']}/nguon/them", du_lieu="{\"type\": \"book\"}").status_code, 400)
        self.assertEqual(self.post(a, f"/{d['id']}/nguon/1/xoa").status_code, 404)
        # lan rời dự án: dự án vẫn còn cho chủ.
        self.assertEqual(self.post(b, f"/{d['id']}/xoa").status_code, 200)
        self.assertEqual(b.get("/tham-khao/api/du-an").get_json()["du_an"], [])
        self.assertEqual(len(a.get("/tham-khao/api/du-an").get_json()["du_an"][0]["nguon"]), 2)
        # Chủ xoá: hoa cũng mất.
        self.assertEqual(self.post(a, f"/{d['id']}/xoa").status_code, 200)
        self.assertEqual(c.get("/tham-khao/api/du-an").get_json()["du_an"], [])

    def test_khach_chua_dang_nhap(self):
        token = token_from(self.client.get("/tham-khao").get_data(as_text=True))
        r = self.client.post("/tham-khao/api/du-an/tao", data={"csrf_token": token, "ten": "x"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(self.client.post("/tham-khao/api/du-an/tao", data={"ten": "x"}).status_code, 400)
