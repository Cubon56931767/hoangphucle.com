"""Trang chủ dẫn tới mục Phân tích: nút chính, khối "Phân tích mới", bản chữ cho curl, link ảnh ở "Tin mới nhất".

Bài, ảnh và bản nghe nằm trong thư mục tạm, không đụng content/ thật.
"""
import json
import os
import re
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from test_app import SiteTestCase, _tmp, patch_site

CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}


def front(slug, title, day, kind="tuan", summary="Tóm tắt ngắn của bài.", extra=""):
    return (f'---\ntieu_de: "{title}"\nslug: {slug}\nloai: {kind}\nngay: {day}\n'
            f'so_lieu_den: "hết phiên {day}"\ntom_tat: "{summary}"\nthe: [lãi suất]\n{extra}---\n\n'
            "## Phần một\n\nChữ của bài.\n")


class Anchors(HTMLParser):
    """Mọi thẻ <a> kèm thuộc tính và chữ bên trong."""

    def __init__(self):
        super().__init__()
        self.links, self._open = [], []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._open.append({"attrs": dict(attrs), "text": ""})

    def handle_data(self, data):
        for link in self._open:
            link["text"] += data

    def handle_endtag(self, tag):
        if tag == "a" and self._open:
            link = self._open.pop()
            link["text"] = " ".join(link["text"].split())
            self.links.append(link)


def anchors(html):
    parser = Anchors()
    parser.feed(html)
    return parser.links


class HomeAnalysisCase(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.posts = root / "phan-tich"
        self.posts.mkdir()
        patcher = mock.patch.dict(os.environ, {
            "PHAN_TICH_DIR": str(self.posts), "PHAN_TICH_ANH_DIR": str(root / "anh"),
        })
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, slug, title, day, **extra):
        (self.posts / f"{slug}.md").write_text(front(slug, title, day, **extra), encoding="utf-8")

    def four_posts_and_a_draft(self):
        self.write("2026-11-02-bai-mot", "Bài một", "2026-11-02", kind="kien-thuc")
        self.write("2026-11-05-bai-hai", "Bài hai", "2026-11-05", kind="cap-nhat")
        self.write("2026-11-09-bai-ba", "Bài ba", "2026-11-09")
        self.write("2026-11-12-bai-bon", "Bài bốn", "2026-11-12", summary="Fed sắp tăng, NHNN giữ đệm lãi suất.")
        self.write("2026-11-14-ban-nhap", "Bản nháp chưa đăng", "2026-11-14", extra="nhap: true\n")

    def home(self, headers=None):
        response = self.client.get("/", headers=headers or {})
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    @staticmethod
    def hero_actions(html):
        return re.search(r'<div class="hero-actions">(.*?)</div>', html, re.S).group(1)

    @staticmethod
    def section(html):
        match = re.search(r'<section class="home-pt".*?</section>', html, re.S)
        return match.group(0) if match else None


class HeroButtonTests(HomeAnalysisCase):
    def test_primary_button_opens_the_newest_public_post(self):
        self.four_posts_and_a_draft()
        buttons = anchors(self.hero_actions(self.home()))
        self.assertEqual(len(buttons), 2)
        self.assertEqual(buttons[0]["text"], "Đọc phân tích mới nhất")
        self.assertEqual(buttons[0]["attrs"]["class"], "btn")
        # Bản nháp mới hơn nhưng không bao giờ là đích của nút.
        self.assertEqual(buttons[0]["attrs"]["href"], "/phan-tich/2026-11-12-bai-bon")
        self.assertEqual((buttons[1]["text"], buttons[1]["attrs"]["class"]), ("Để lại lời nhắn", "btn btn-quiet"))

    def test_primary_button_falls_back_to_the_list_without_posts(self):
        html = self.home()
        buttons = anchors(self.hero_actions(html))
        self.assertEqual([(link["text"], link["attrs"]["href"]) for link in buttons],
                         [("Đọc phân tích mới nhất", "/phan-tich"), ("Để lại lời nhắn", "/so-luu-but")])

    def test_now_page_is_still_linked_as_small_text(self):
        html = self.home()
        self.assertIn('<p class="hero-them"><a href="/dang-dien-ra">Xem mình đang làm gì</a></p>', html)
        self.assertNotIn("Xem mình đang làm gì", self.hero_actions(html))


class SectionTests(HomeAnalysisCase):
    def test_newest_public_posts_no_draft(self):
        self.four_posts_and_a_draft()
        html = self.home()
        section = self.section(html)
        self.assertIsNotNone(section)
        self.assertIn('<h2 id="home-pt-ten">Phân tích mới</h2>', section)
        titles = [link["text"] for link in anchors(section) if "/phan-tich/" in link["attrs"]["href"]]
        self.assertEqual(titles, ["Bài bốn", "Bài ba", "Bài hai", "Bài một"])
        self.assertEqual(section.count('<li class="hub-card home-pt-the'), 4)
        self.assertIn('<p class="home-pt-so" aria-hidden="true">12.11</p>', section)
        self.assertNotIn("Bản nháp", html)
        self.assertNotIn("2026-11-14-ban-nhap", html)

    def test_card_shows_kind_date_summary_and_reading_time(self):
        self.four_posts_and_a_draft()
        section = self.section(self.home())
        self.assertIn('<span class="pt-nhan pt-nhan-tuan">Bài tuần</span>', section)
        self.assertIn('<span class="pt-nhan pt-nhan-cap-nhat">Cập nhật nhanh</span>', section)
        self.assertIn('<time class="home-pt-ngay" datetime="2026-11-12">12/11/2026</time>', section)
        self.assertIn('<p class="home-pt-tom-tat">Fed sắp tăng, NHNN giữ đệm lãi suất.</p>', section)
        self.assertIn("<span>Đọc khoảng 1 phút</span>", section)
        links = [(link["text"], link["attrs"]["href"]) for link in anchors(section)]
        self.assertIn(("Xem tất cả bài phân tích", "/phan-tich"), links)

    def test_section_sits_between_status_cards_and_about(self):
        self.four_posts_and_a_draft()
        html = self.home()
        self.assertLess(html.index('class="status-hub"'), html.index('<section class="home-pt"'))
        self.assertLess(html.index('<section class="home-pt"'), html.index("Vài điều về mình"))

    def test_section_hidden_without_public_posts(self):
        html = self.home()
        self.assertIsNone(self.section(html))
        self.assertNotIn("Phân tích mới", html)
        # Chỉ có bản nháp thì vẫn ẩn.
        self.write("2026-11-14-ban-nhap", "Bản nháp chưa đăng", "2026-11-14", extra="nhap: true\n")
        html = self.home()
        self.assertIsNone(self.section(html))
        self.assertNotIn("Bản nháp chưa đăng", html)

    def test_fewer_posts_show_what_exists(self):
        self.write("2026-11-12-bai-bon", "Bài bốn", "2026-11-12")
        section = self.section(self.home())
        self.assertEqual(section.count('<li class="hub-card home-pt-the'), 1)

    def test_english_post_with_vietnamese_version_is_left_out_like_the_list(self):
        self.write("2026-11-12-bai-bon", "Bài bốn", "2026-11-12", extra="ban_dich: 2026-11-12-post-four\n")
        self.write("2026-11-12-post-four", "Post four", "2026-11-12",
                   extra="ngon_ngu: en\nban_dich: 2026-11-12-bai-bon\n")
        self.write("2026-11-13-only-english", "Only in English", "2026-11-13", extra="ngon_ngu: en\n")
        section = self.section(self.home())
        titles = [link["text"] for link in anchors(section) if "/phan-tich/" in link["attrs"]["href"]]
        self.assertEqual(titles, ["Only in English", "Bài bốn"])
        self.assertIn('lang="en">Only in English</a>', section)


class TextVersionTests(HomeAnalysisCase):
    def test_curl_lists_the_three_newest_posts(self):
        self.four_posts_and_a_draft()
        text = self.home(CURL)
        self.assertIn("Phân tích mới", text)
        block = text[text.index("Phân tích mới"):]
        for slug in ("2026-11-12-bai-bon", "2026-11-09-bai-ba", "2026-11-05-bai-hai"):
            self.assertIn(f"https://hoangphucle.com/phan-tich/{slug}", block)
        self.assertNotIn("2026-11-02-bai-mot", text)
        self.assertNotIn("ban-nhap", text)
        self.assertIn("Bài tuần · 12/11/2026 · đọc khoảng 1 phút\n", text)
        self.assertIn("Cập nhật nhanh · 05/11/2026 · đọc khoảng 1 phút\n", text)
        self.assertLess(text.index("Bài bốn"), text.index("Bài ba"))

    def test_curl_without_posts_has_no_block(self):
        self.assertNotIn("Phân tích mới", self.home(CURL))


class ReadingThumbTests(SiteTestCase):
    def test_thumb_links_are_hidden_from_keyboard_and_screen_readers(self):
        path = Path(_tmp.name) / "tin-trang-chu-moi.json"
        items = [{"title": f"Tin {number}", "source": "VnExpress", "topic": "Tin tức" if number % 2 else "Kinh doanh",
                  "date": f"2026-10-30T0{number}:30:00+00:00", "link": f"https://vnexpress.net/tin-{number}",
                  "snippet": "Tóm tắt.", "thumb": "0123456789abcdef0123456789abcdef.jpg"} for number in range(3)]
        path.write_text(json.dumps({"generated_at": "2026-10-30T09:00:00+00:00", "items": items}, ensure_ascii=False),
                        encoding="utf-8")
        self.addCleanup(path.unlink)
        with patch_site("PUBLIC_READING_PATH", path):
            html = self.client.get("/").get_data(as_text=True)
        thumbs = [link for link in anchors(html) if "reading-thumb" in link["attrs"].get("class", "")]
        self.assertTrue(thumbs)
        for link in thumbs:
            # Cùng đích với tiêu đề ngay cạnh: vẫn bấm được bằng chuột, nhưng không thành điểm Tab thứ hai không tên.
            self.assertEqual(link["attrs"].get("tabindex"), "-1")
            self.assertEqual(link["attrs"].get("aria-hidden"), "true")
            self.assertEqual(link["text"], "")
            self.assertIn(f'class="reading-title" href="{link["attrs"]["href"]}"', html)
        self.assertNotRegex(html, r'<a class="reading-thumb"(?![^>]*aria-hidden="true")[^>]*>')
