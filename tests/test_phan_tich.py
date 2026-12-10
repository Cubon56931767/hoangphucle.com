"""Mục Phân tích (phan_tich.py và /phan-tich). Bài và ảnh nằm trong thư mục tạm, không đụng tới content/ thật."""
import os
import re
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import phan_tich
from test_app import SiteTestCase, site
import viec_nen

SLUG = "2026-11-06-nhnn-doi-tien"
QUICK = "2026-11-04-ty-gia-ha-nhiet"


def front(slug=SLUG, kind="tuan", day="2026-11-06", title="Phân tích tuần: NHNN đổi tiền ngắn lấy tiền dài",
          summary="NHNN hút tiền ngắn qua OMO, mở kênh VND 6 tháng qua hoán đổi.", tags="[lãi suất, tỷ giá]", extra=""):
    return (f'---\ntieu_de: "{title}"\nslug: {slug}\nloai: {kind}\nngay: {day}\n'
            f'so_lieu_den: "hết phiên 5/11/2026"\ntom_tat: "{summary}"\nthe: {tags}\n{extra}---\n\n')


BODY = """## Số liệu tuần

| Chỉ tiêu | Mức | Thay đổi |
| --- | ---: | ---: |
| VN-Index | 1.640,5 | +12,3 điểm |
| Lãi suất qua đêm | 4,85% | -0,4 điểm % |

Chữ <script>alert(1)</script> và [link xấu](javascript:alert(1)) và [link tốt](https://sbv.gov.vn).

![Sơ đồ hoán đổi](hinh-1.png)

## Tuần tới

Theo dõi tỷ giá.
"""


class AnalysisCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.posts, self.images = root / "phan-tich", root / "anh"
        self.posts.mkdir()
        patcher = mock.patch.dict(os.environ, {"PHAN_TICH_DIR": str(self.posts), "PHAN_TICH_ANH_DIR": str(self.images)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def image(self, slug=SLUG, name="hinh-1.png", folder=None):
        from PIL import Image

        target = Path(folder) if folder else self.images / slug
        target.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (640, 320), "white").save(target / name)

    def write(self, text, slug=SLUG):
        path = self.posts / f"{slug}.md"
        path.write_text(text, encoding="utf-8")
        return path

    def publish(self):
        self.image()
        self.write(front() + BODY)
        self.write(front(slug=QUICK, kind="cap-nhat", day="2026-11-04", title="Cập nhật nhanh: tỷ giá hạ nhiệt",
                         summary="USD yếu giúp tỷ giá dịu lại.", tags="[tỷ giá, Fed]") + "## Tóm tắt\n\nNgắn gọn.\n",
                   slug=QUICK)


class RenderTests(AnalysisCase):
    def test_script_escaped_bad_link_dropped_and_no_inline_style(self):
        self.publish()
        post = phan_tich.find(SLUG)
        html = str(post["html"])
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script", html)
        # Link javascript: chỉ còn là chữ thường, không thành thẻ <a>.
        self.assertNotIn('href="javascript:', html)
        self.assertIn("[link xấu](javascript:alert(1))", html)
        self.assertIn('<a href="https://sbv.gov.vn" rel="noopener nofollow">link tốt</a>', html)
        self.assertNotIn("style=", html)

    def test_tables_figures_toc_and_number_cells(self):
        self.publish()
        post = phan_tich.find(SLUG)
        html = str(post["html"])
        self.assertIn('<div class="bang-cuon"', html)
        self.assertIn('<td class="can-phai so tang">+12,3 điểm</td>', html)
        self.assertIn('<td class="can-phai so giam">-0,4 điểm %</td>', html)
        # Cả cột toàn số nên tiêu đề cột cũng canh phải theo.
        self.assertIn('<th class="can-phai so">Mức</th>', html)
        self.assertIn(f'<figure class="pt-hinh"><a class="pt-hinh-mo" href="/static/phan-tich/{SLUG}/hinh-1.png?v=', html)
        self.assertIn('width="640" height="320"', html)
        self.assertIn("<figcaption>Sơ đồ hoán đổi</figcaption>", html)
        self.assertNotIn("<p><figure", html)
        self.assertEqual(post["toc"], [("so-lieu-tuan", "Số liệu tuần"), ("tuan-toi", "Tuần tới")])
        self.assertEqual((post["minutes"], post["figures"], post["tags"]), (1, 1, ["lãi suất", "tỷ giá"]))

    def test_column_with_words_is_aligned_as_one(self):
        # Cột có ô chữ lẫn ô số thì canh trái hết, không ô nào lệch sang phải.
        body = ("| Chỉ tiêu | Mức | Ghi chú |\n| --- | --- | --- |\n"
                "| Tỷ giá | 25.615 đ/USD | Giảm |\n| Qua đêm | 4,50% | Tăng |\n| VN-Index | 1.740,73 điểm | Đi ngang |\n\n"
                "| Chỉ tiêu | Mức |\n| --- | --- |\n| Qua đêm | 4,50% |\n| Thay đổi | +0,8 |\n| Trống | |\n")
        html = str(phan_tich.render(SLUG, body)[0])
        first, second = html.split("</table>")[:2]
        self.assertIn('<td class="lien">4,50%</td>', first)
        self.assertIn('<td class="lien">1.740,73 điểm</td>', first)
        self.assertIn("<td>25.615 đ/USD</td>", first)
        self.assertNotIn('class="so', first)
        self.assertIn('<th class="so">Mức</th>', second)
        self.assertIn('<td class="so">4,50%</td>', second)
        self.assertIn('<td class="so tang">+0,8</td>', second)
        self.assertIn('<td class="so"></td>', second)

    def test_check_reports_errors_and_bad_post_is_hidden(self):
        self.image()
        cases = {
            "thiếu trường": (front().replace('tom_tat: "NHNN hút tiền ngắn qua OMO, mở kênh VND 6 tháng qua hoán đổi."\n', ""), "Thiếu trường bắt buộc: tom_tat."),
            "dấu gạch dài": (front() + "Tỷ giá \u2014 lãi suất.\n", "dấu gạch dài"),
            "thiếu ảnh": (front() + "![Hình](hinh-9.png)\n", "Thiếu ảnh hinh-9.png"),
            "trường lạ": (front(extra="tac_gia: Phúc\n") + "Nội dung.\n", "Trường lạ ở dòng"),
            "loại sai": (front(kind="thang") + "Nội dung.\n", "loai chỉ nhận"),
            "ảnh ngoài": (front() + "![Ảnh](https://example.com/a.png)\n", "phải là tên file"),
        }
        for name, (text, expected) in cases.items():
            with self.subTest(name=name):
                path = self.write(text)
                errors = phan_tich.kiem_tra(path)
                self.assertTrue(any(expected in error for error in errors), errors)
                self.assertEqual(phan_tich.posts(), [])
                self.assertEqual(self.client.get(f"/phan-tich/{SLUG}").status_code, 404)
        path = self.write(front(slug="2026-11-06-ten-khac") + "Nội dung.\n")
        self.assertTrue(any("phải trùng tên file" in error for error in phan_tich.kiem_tra(path)))

    def test_inbox_post_uses_its_own_folder_and_refuses_duplicates(self):
        inbox = Path(self.tmp.name) / "cho" / "2026-11-08-bai-moi"
        self.image(folder=inbox)
        (inbox / "bai.md").write_text(front(slug="2026-11-08-bai-moi") + "![Hình](hinh-1.png)\n", encoding="utf-8")
        self.assertEqual(phan_tich.kiem_tra(inbox / "bai.md"), [])
        self.write(front(slug="2026-11-08-bai-moi") + "Bài cũ.\n", slug="2026-11-08-bai-moi")
        self.assertTrue(any("Đã có bài đăng" in error for error in phan_tich.kiem_tra(inbox / "bai.md")))

    def test_editing_a_file_shows_new_text_without_restart(self):
        self.publish()
        self.assertIn("Theo dõi tỷ giá.", self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True))
        path = self.posts / f"{SLUG}.md"
        path.write_text(front() + BODY.replace("Theo dõi tỷ giá.", "Theo dõi lãi suất liên ngân hàng."), encoding="utf-8")
        later = time.time() + 5
        os.utime(path, (later, later))
        self.assertIn("Theo dõi lãi suất liên ngân hàng.", self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True))


class PageTests(AnalysisCase):
    def test_list_and_post_pages(self):
        self.publish()
        listing = self.client.get("/phan-tich")
        html = listing.get_data(as_text=True)
        self.assertEqual(listing.status_code, 200)
        for text in ["Phân tích tuần: NHNN đổi tiền ngắn lấy tiền dài", "Cập nhật nhanh: tỷ giá hạ nhiệt", "Mới nhất",
                     "Bài tuần", "Cập nhật nhanh", "Tháng 11/2026", 'type="application/atom+xml" title="Phân tích của Hoàng Phúc"']:
            with self.subTest(text=text):
                self.assertIn(text, html)
        page = self.client.get(f"/phan-tich/{SLUG}")
        body = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        for text in ["<table>", '<figure class="pt-hinh">', f"/static/phan-tich/{SLUG}/hinh-1.png", "Số liệu tính đến",
                     "hết phiên 5/11/2026", "Trong bài này", "không phải khuyến nghị đầu tư", f"cat phan-tich/{SLUG}.md",
                     "← Bài trước", "Cập nhật nhanh: tỷ giá hạ nhiệt"]:
            with self.subTest(text=text):
                self.assertIn(text, body)
        self.assertNotIn("style=", body)

    def test_unknown_or_malformed_slug_is_404(self):
        self.publish()
        for path in ["/phan-tich/2026-01-01-khong-co", "/phan-tich/KHONG-HOP-LE", "/phan-tich/2026-01-01-khong-co.md"]:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_draft_is_hidden_from_visitors_but_shown_to_admin(self):
        self.image()
        self.write(front(extra="nhap: true\n") + BODY)
        self.assertEqual(self.client.get(f"/phan-tich/{SLUG}").status_code, 404)
        self.assertNotIn("NHNN đổi tiền", self.client.get("/phan-tich").get_data(as_text=True))
        self.login()
        response = self.client.get(f"/phan-tich/{SLUG}")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Bản nháp", response.get_data(as_text=True))
        self.assertIn("noindex", response.headers.get("X-Robots-Tag", ""))

    def test_filters(self):
        self.publish()
        quick = self.client.get("/phan-tich?loai=cap-nhat").get_data(as_text=True)
        self.assertIn("Cập nhật nhanh: tỷ giá hạ nhiệt", quick)
        self.assertNotIn("NHNN đổi tiền ngắn", quick)
        tagged = self.client.get("/phan-tich", query_string={"the": "lãi suất"}).get_data(as_text=True)
        self.assertIn("NHNN đổi tiền ngắn", tagged)
        self.assertNotIn("tỷ giá hạ nhiệt</a>", tagged)

    def test_feed_markdown_sitemap_search_and_market_box(self):
        self.publish()
        feed = self.client.get("/phan-tich/feed.xml")
        root = ET.fromstring(feed.get_data())
        titles = [entry.findtext("{http://www.w3.org/2005/Atom}title") for entry in root.iter("{http://www.w3.org/2005/Atom}entry")]
        self.assertEqual(titles[0], "Phân tích tuần: NHNN đổi tiền ngắn lấy tiền dài")
        self.assertIn("https://hoangphucle.com/static/phan-tich/", feed.get_data(as_text=True))
        raw = self.client.get(f"/phan-tich/{SLUG}.md")
        self.assertEqual(raw.mimetype, "text/markdown")
        self.assertIn("## Số liệu tuần", raw.get_data(as_text=True))
        sitemap = self.client.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn("https://hoangphucle.com/phan-tich<", sitemap)
        self.assertIn(f"https://hoangphucle.com/phan-tich/{SLUG}<", sitemap)
        found = self.client.get("/tim", query_string={"q": "ty gia"}).get_data(as_text=True)
        self.assertIn(f"/phan-tich/{SLUG}", found)
        self.assertIn("Phân tích", self.client.get("/trang").get_data(as_text=True))
        market = self.client.get("/thi-truong").get_data(as_text=True)
        self.assertIn("Bài phân tích mới nhất", market)
        self.assertIn(f'href="/phan-tich/{SLUG}"', market)

    def test_empty_section_stays_out_of_menus(self):
        self.assertIn("Chưa có bài phân tích nào", self.client.get("/phan-tich").get_data(as_text=True))
        self.assertNotIn("Bài phân tích mới nhất", self.client.get("/thi-truong").get_data(as_text=True))
        self.assertNotIn(">Phân tích<", self.client.get("/trang").get_data(as_text=True))


class InboxCase(AnalysisCase):
    """Hộp chờ tự đăng: Cowork chép thư mục <slug>/ gồm bai.md và hình, rồi tạo file XONG sau cùng."""

    def setUp(self):
        super().setUp()
        self.inbox = Path(self.tmp.name) / "content" / "phan-tich-cho"
        self.inbox.mkdir(parents=True)
        patcher = mock.patch.dict(os.environ, {"PHAN_TICH_CHO_DIR": str(self.inbox)})
        patcher.start()
        self.addCleanup(patcher.stop)
        from test_app import run_sql

        run_sql("DELETE FROM settings WHERE key = ?", viec_nen.ANALYSIS_NOTIFIED)

    def drop(self, text, slug=SLUG, done=True):
        folder = self.inbox / slug
        self.image(folder=folder)
        (folder / "bai.md").write_text(text, encoding="utf-8")
        if done:
            (folder / "XONG").write_text("", encoding="utf-8")
        return folder


class InboxTests(InboxCase):
    def test_waits_for_done_marker_then_publishes(self):
        folder = self.drop(front() + BODY, done=False)
        self.assertEqual(phan_tich.xu_ly_hop_cho(), [])
        self.assertEqual(self.client.get(f"/phan-tich/{SLUG}").status_code, 404)
        (folder / "XONG").write_text("", encoding="utf-8")
        self.assertEqual(phan_tich.xu_ly_hop_cho(), [("dang", SLUG, [])])
        self.assertEqual(self.client.get(f"/phan-tich/{SLUG}").status_code, 200)
        self.assertTrue((self.images / SLUG / "hinh-1.png").is_file())
        self.assertFalse(folder.exists())
        self.assertTrue((phan_tich.da_dang_dir() / SLUG / "XONG").is_file())

    def test_bad_post_moves_to_error_folder_with_reason(self):
        self.drop(front(kind="thang") + BODY)
        events = phan_tich.xu_ly_hop_cho()
        self.assertEqual(events[0][:2], ("loi", SLUG))
        reason = (phan_tich.loi_dir() / SLUG / "loi.txt").read_text(encoding="utf-8")
        self.assertIn("loai chỉ nhận", reason)
        self.assertFalse((self.inbox / SLUG).exists())
        self.assertEqual(self.client.get(f"/phan-tich/{SLUG}").status_code, 404)

    def test_sending_same_slug_again_updates_the_post(self):
        self.drop(front() + BODY)
        phan_tich.xu_ly_hop_cho()
        self.drop(front() + BODY.replace("Theo dõi tỷ giá.", "Theo dõi giá vàng."))
        self.assertEqual(phan_tich.xu_ly_hop_cho(), [("cap-nhat", SLUG, [])])
        self.assertIn("Theo dõi giá vàng.", self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True))
        self.assertEqual(len(list(phan_tich.da_dang_dir().iterdir())), 2)

    def test_telegram_announces_each_new_post_once(self):
        self.image(slug=QUICK)
        self.write(front(slug=QUICK, kind="cap-nhat", day="2026-11-04") + "Ngắn.\n", slug=QUICK)
        send = mock.Mock()
        db = viec_nen.raw_db()
        try:
            # Lần đầu chỉ ghi nhớ bài đang có, không báo lại bài cũ.
            self.assertEqual(viec_nen.announce_new_analysis(db, send), [])
            send.assert_not_called()
            self.drop(front() + BODY)
            phan_tich.xu_ly_hop_cho()
            self.assertEqual(viec_nen.announce_new_analysis(db, send), [SLUG])
            message = send.call_args.args[0]
            self.assertIn("Phân tích mới · Bài tuần", message)
            self.assertIn("Phân tích tuần: NHNN đổi tiền ngắn lấy tiền dài", message)
            self.assertIn(f"https://hoangphucle.com/phan-tich/{SLUG}", message)
            self.assertEqual(viec_nen.announce_new_analysis(db, send), [])
            self.assertEqual(send.call_count, 1)
        finally:
            db.close()

    def test_failed_telegram_send_is_retried_and_drafts_are_not_announced(self):
        db = viec_nen.raw_db()
        try:
            viec_nen.announce_new_analysis(db, mock.Mock())
            self.image()
            self.write(front(extra="nhap: true\n") + BODY)
            send = mock.Mock(side_effect=site.telegram.TelegramError("mất mạng"))
            self.assertEqual(viec_nen.announce_new_analysis(db, send), [])
            send.assert_not_called()
            self.write(front() + BODY)
            later = time.time() + 5
            os.utime(self.posts / f"{SLUG}.md", (later, later))
            self.assertEqual(viec_nen.announce_new_analysis(db, send), [])
            ok = mock.Mock()
            self.assertEqual(viec_nen.announce_new_analysis(db, ok), [SLUG])
        finally:
            db.close()

    def test_phantich_command_lists_posts_and_inbox(self):
        self.publish()
        self.drop(front(slug="2026-11-09-dang-cho") + "Chưa xong.\n", slug="2026-11-09-dang-cho", done=False)
        text = viec_nen.analysis_text(None, "", None)
        self.assertIn("2 bài phân tích mới nhất", text)
        self.assertIn(f"https://hoangphucle.com/phan-tich/{SLUG}", text)
        self.assertIn("2026-11-09-dang-cho", text)
        self.assertIn("phantich", viec_nen.owner_commands())


class MenuTests(AnalysisCase):
    def test_tab_appears_only_with_posts_and_marks_child_pages(self):
        home = self.client.get("/").get_data(as_text=True)
        self.assertNotIn('href="/phan-tich">Phân tích</a>', home)
        self.publish()
        home = self.client.get("/").get_data(as_text=True)
        self.assertIn('<a href="/phan-tich">Phân tích</a>', home)
        self.assertIn("site-header-hai-hang", home)
        post = self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True)
        self.assertIn('<a href="/phan-tich" aria-current="page">Phân tích</a>', post)
        self.assertIn('class="is-active" aria-current="page">Phân tích</a>', post)

    def test_shortcut_and_quick_palette(self):
        self.publish()
        self.assertIn('"p": ["/phan-tich", "Ph', self.client.get("/").get_data(as_text=True).replace("\\u00e2", "â"))
        palette = self.client.get("/lenh.json").get_json()
        kinds = {item["kind"] for item in palette["items"]}
        self.assertIn("Phân tích", kinds)
        self.assertIn(f"/phan-tich/{SLUG}", [item["url"] for item in palette["items"]])


EN_SLUG = "2026-11-06-sbv-swaps-short-money-for-long-money"


class BilingualAndUpdateTests(InboxCase):
    """Mục 10 của KE-HOACH-PHAN-TICH.md: bài song ngữ (ngon_ngu, ban_dich, cap_nhat) và cập nhật bài đã đăng."""

    def bilingual(self, en=True):
        self.image()
        self.write(front(extra=f"ngon_ngu: vi\nban_dich: {EN_SLUG}\n") + BODY)
        if en:
            self.image(slug=EN_SLUG)
            self.write(front(slug=EN_SLUG, title="Weekly Analysis: The SBV Swaps Short Money for Long Money",
                             summary="The SBV drained short-term liquidity.", tags="[SBV]",
                             extra=f"ngon_ngu: en\nban_dich: {SLUG}\ncap_nhat: 2026-11-07\n") + BODY, slug=EN_SLUG)

    def test_12_resending_same_slug_replaces_post_and_backs_up_old_version(self):
        self.drop(front() + BODY)
        phan_tich.xu_ly_hop_cho()
        self.drop(front(day="2026-11-09") + "## Tóm tắt nhanh\n\nBản mới.\n\n![Hình mới](hinh-1.png)\n")
        self.assertEqual(phan_tich.xu_ly_hop_cho(), [("cap-nhat", SLUG, [])])
        page = self.client.get(f"/phan-tich/{SLUG}")
        html = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        self.assertIn("Tóm tắt nhanh", html)
        self.assertNotIn("Theo dõi tỷ giá.", html)
        post = phan_tich.find(SLUG)
        self.assertEqual(post["date"].isoformat(), "2026-11-06")  # Giữ ngày đăng gốc.
        self.assertEqual(post["updated"], phan_tich.today_vn())  # Thiếu cap_nhat thì điền hôm nay.
        self.assertIn("Cập nhật lần cuối", html)
        backups = list((phan_tich.cu_dir() / SLUG).iterdir())
        self.assertEqual(len(backups), 1)
        self.assertIn("Theo dõi tỷ giá.", (backups[0] / f"{SLUG}.md").read_text(encoding="utf-8"))
        self.assertTrue((backups[0] / "hinh-1.png").is_file())
        self.assertEqual(len(phan_tich.posts()), 1)

    def test_12b_backups_keep_only_the_ten_newest(self):
        self.image()
        self.write(front() + BODY)
        from datetime import datetime as moment
        for minute in range(12):
            phan_tich.backup_current(SLUG, now=moment(2026, 11, 6, 9, minute, tzinfo=phan_tich.TIMEZONE))
        kept = sorted(path.name for path in (phan_tich.cu_dir() / SLUG).iterdir())
        self.assertEqual(len(kept), phan_tich.BACKUPS_KEPT)
        self.assertEqual(kept[0], "20261106-090200")

    def test_13_broken_update_keeps_the_running_post(self):
        self.drop(front() + BODY)
        phan_tich.xu_ly_hop_cho()
        self.drop(front(kind="thang") + "Bản lỗi.\n")
        self.assertEqual(phan_tich.xu_ly_hop_cho()[0][:2], ("loi", SLUG))
        self.assertIn("Theo dõi tỷ giá.", self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True))
        self.assertTrue((phan_tich.loi_dir() / SLUG / "loi.txt").is_file())
        self.assertFalse((phan_tich.cu_dir() / SLUG).exists())

    def test_14_translation_links_both_ways_and_missing_translation_is_fine(self):
        self.bilingual(en=False)
        self.assertEqual(phan_tich.kiem_tra(self.posts / f"{SLUG}.md"), [])
        html = self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True)
        self.assertNotIn("Read in English", html)
        self.bilingual()
        vi = self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True)
        en = self.client.get(f"/phan-tich/{EN_SLUG}").get_data(as_text=True)
        self.assertIn(f'href="/phan-tich/{EN_SLUG}" hreflang="en" lang="en">Read in English', vi)
        self.assertIn(f'href="/phan-tich/{SLUG}" hreflang="vi" lang="vi">Đọc bằng tiếng Việt', en)
        for html in (vi, en):
            self.assertIn(f'<link rel="alternate" hreflang="vi" href="https://hoangphucle.com/phan-tich/{SLUG}">', html)
            self.assertIn(f'<link rel="alternate" hreflang="en" href="https://hoangphucle.com/phan-tich/{EN_SLUG}">', html)
        bad = self.write(front(extra="ngon_ngu: fr\nban_dich: Khong Hop Le\ncap_nhat: 2026-11-01\n") + "Nội dung.\n")
        errors = " ".join(phan_tich.kiem_tra(bad))
        for expected in ("ngon_ngu chỉ nhận", "ban_dich phải là slug", "cap_nhat không được trước"):
            self.assertIn(expected, errors)

    def test_15_image_links_carry_a_version_that_changes_with_the_image(self):
        self.image()
        self.write(front() + BODY)
        first = re.search(r'hinh-1\.png\?v=(\d+)', str(phan_tich.find(SLUG)["html"])).group(1)
        picture = self.images / SLUG / "hinh-1.png"
        later = time.time() + 120
        os.utime(picture, (later, later))
        second = re.search(r'hinh-1\.png\?v=(\d+)', str(phan_tich.find(SLUG)["html"])).group(1)
        self.assertNotEqual(first, second)
        self.assertEqual(second, str(int(later)))

    def test_16_feed_and_sitemap_use_last_update(self):
        self.bilingual()
        feed = self.client.get("/phan-tich/feed.xml").get_data(as_text=True)
        root = ET.fromstring(feed.encode("utf-8"))
        atom = "{http://www.w3.org/2005/Atom}"
        entries = {entry.findtext(f"{atom}link") or entry.find(f"{atom}link").get("href"): entry for entry in root.iter(f"{atom}entry")}
        english = next(entry for href, entry in entries.items() if EN_SLUG in href)
        self.assertEqual(english.findtext(f"{atom}updated"), "2026-11-07T00:00:00+07:00")
        self.assertEqual(english.get("{http://www.w3.org/XML/1998/namespace}lang"), "en")
        vietnamese = next(entry for href, entry in entries.items() if EN_SLUG not in href)
        self.assertEqual(vietnamese.findtext(f"{atom}updated"), "2026-11-06T00:00:00+07:00")
        sitemap = self.client.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn(f"/phan-tich/{EN_SLUG}</loc><lastmod>2026-11-07</lastmod>", sitemap)
        self.assertIn(f"/phan-tich/{SLUG}</loc><lastmod>2026-11-06</lastmod>", sitemap)

    def test_17_english_post_has_english_html_lang_and_is_not_listed_twice(self):
        self.bilingual()
        en = self.client.get(f"/phan-tich/{EN_SLUG}").get_data(as_text=True)
        self.assertIn('<html lang="en">', en)
        for text in ("Data as of", "Last updated", "Weekly analysis", "In this article", "not investment advice"):
            self.assertIn(text, en)
        self.assertIn("<li><span>SBV</span></li>", en)
        self.assertNotIn("/phan-tich?the=SBV", en)
        self.assertIn('<header class="site-header', en)
        self.assertRegex(en, r'<header class="site-header[^"]*" lang="vi">')
        listing = self.client.get("/phan-tich").get_data(as_text=True)
        self.assertNotIn("Weekly Analysis: The SBV Swaps", listing)
        self.assertIn(f'href="/phan-tich/{EN_SLUG}" hreflang="en" lang="en" title="Read in English">EN</a>', listing)
        self.assertIn('<html lang="vi">', self.client.get(f"/phan-tich/{SLUG}").get_data(as_text=True))
        # Bản tiếng Anh chưa có bản tiếng Việt thì vẫn hiện trong danh sách, kèm nhãn EN.
        (self.posts / f"{SLUG}.md").unlink()
        listing = self.client.get("/phan-tich").get_data(as_text=True)
        self.assertIn("Weekly Analysis: The SBV Swaps", listing)


class TelegramReliabilityTests(InboxCase):
    def setUp(self):
        super().setUp()
        from test_app import run_sql

        run_sql("DELETE FROM settings WHERE key = ?", viec_nen.ANALYSIS_OUTBOX)

    def test_update_notice_waits_until_telegram_is_reachable(self):
        db = viec_nen.raw_db()
        try:
            viec_nen.queue_analysis_notice(db, "✏️ Đã cập nhật: A")
            viec_nen.queue_analysis_notice(db, "✏️ Đã cập nhật: B")
            down = mock.Mock(side_effect=site.telegram.TelegramError("không kết nối được tới Telegram"))
            self.assertEqual(viec_nen.flush_analysis_notices(db, down), 0)
            self.assertEqual(len(viec_nen._outbox(db)), 2)
            up = mock.Mock()
            self.assertEqual(viec_nen.flush_analysis_notices(db, up), 2)
            self.assertEqual([call.args[0] for call in up.call_args_list], ["✏️ Đã cập nhật: A", "✏️ Đã cập nhật: B"])
            self.assertEqual(viec_nen._outbox(db), [])
        finally:
            db.close()

    def test_outbox_keeps_only_the_newest_messages(self):
        db = viec_nen.raw_db()
        try:
            for number in range(viec_nen.ANALYSIS_OUTBOX_MAX + 5):
                viec_nen.queue_analysis_notice(db, f"tin {number}")
            pending = viec_nen._outbox(db)
            self.assertEqual(len(pending), viec_nen.ANALYSIS_OUTBOX_MAX)
            self.assertEqual(pending[-1], f"tin {viec_nen.ANALYSIS_OUTBOX_MAX + 4}")
        finally:
            db.close()


class TelegramLogTests(unittest.TestCase):
    def test_long_outage_is_logged_once_then_recovery_is_logged(self):
        import threading

        import bangtin

        stop = threading.Event()
        outcomes = [bangtin.telegram.TelegramError("không kết nối được tới Telegram")] * 3 + [[]]

        def fake_call(token, method, params=None, timeout=None):
            outcome = outcomes.pop(0)
            if not outcomes:
                stop.set()
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        notifier = mock.Mock(enabled=True, token="ma-thu", chat_id="1")
        with mock.patch.object(bangtin.telegram, "call", side_effect=fake_call), \
                mock.patch.object(bangtin.time, "sleep"), mock.patch.object(bangtin, "process_updates", return_value=None), \
                mock.patch.object(bangtin, "purge"), \
                self.assertLogs("site.bangtin", level="WARNING") as logs:
            bangtin.inbox_loop(str(site.DB_PATH), notifier, stop=stop)
        self.assertEqual(len(logs.output), 2)
        self.assertIn("lần 1 liên tiếp", logs.output[0])
        self.assertIn("Đã kết nối lại Telegram sau 3 lần lỗi", logs.output[1])
