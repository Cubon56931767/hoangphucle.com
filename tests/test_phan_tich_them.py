"""Phần thêm của mục Phân tích: biểu đồ từ khối bieu-do (bieu_do.py), link mã cổ phiếu và trang Thuật ngữ
(phan_tich_them.py). Bài nằm trong thư mục tạm như tests/test_phan_tich.py, không đụng content/ thật."""
import os
import re
import time
from pathlib import Path
from unittest import mock

import bieu_do
import co_phieu
import phan_tich
import phan_tich_them
from test_phan_tich import AnalysisCase, InboxCase, front

EM_DASH = "—"
TICKERS = {"VCB": "Ngân hàng TMCP Ngoại thương Việt Nam", "HPG": "Tập đoàn Hòa Phát", "FPT": "Công ty Cổ phần FPT",
           "SSI": "Chứng khoán SSI", "VND": "Chứng khoán VNDIRECT", "USD": "Công trình Đô thị Sóc Trăng",
           "CPI": "Đầu tư Cảng Cái Lân", "BID": ""}

LINE = """```bieu-do
loai: duong
tieu_de: Lãi suất liên ngân hàng
don_vi: %
nguon: NHNN
Ngày;Qua đêm;1 tuần
3/11;3,70;4,10
4/11;4,20;
5/11;4,50;4,35
```
"""

BAR = """```bieu-do
loai: cot
tieu_de: Khối ngoại mua bán ròng
don_vi: tỷ đồng
nguon: HOSE
Phiên,Mua bán ròng
6/11,-412.5
7/11,1250
```
"""

CONCEPTS = """## Ôn lại khái niệm

| Khái niệm | Ý chính | Ví dụ trong bài |
| --- | --- | --- |
| Hoán đổi ngoại tệ (FX swap) | Đổi USD lấy VND rồi đổi ngược lại ở ngày sau, giá chốt trước | NHNN hoán đổi 2 tỷ USD |
| Nghiệp vụ thị trường mở (OMO) | NHNN mua bán giấy tờ có giá ngắn hạn để bơm hay hút tiền | Hút ròng trong tuần |
| Lãi suất thực | Lãi suất danh nghĩa trừ lạm phát | 4,85% − 3,2% |
"""

OTHER = "2026-11-12-bai-truoc"


def links(html):
    return re.findall(r'<a href="([^"]+)" class="(pt-ma|pt-thuat-ngu)"[^>]*>([^<]*)</a>', str(html))


class ChartParseTests(AnalysisCase):
    def test_vietnamese_and_dot_numbers_depend_on_the_separator(self):
        chart = bieu_do.parse(LINE.split("\n", 1)[1].rsplit("```", 1)[0])
        self.assertEqual((chart["kind"], chart["unit"], chart["series"]), ("duong", "%", ["Qua đêm", "1 tuần"]))
        self.assertEqual(chart["rows"][1], ("4/11", [4.2, None]))
        self.assertEqual(chart["places"], [2, 2])
        bar = bieu_do.parse(BAR.split("\n", 1)[1].rsplit("```", 1)[0])
        self.assertEqual([values[0] for _, values in bar["rows"]], [-412.5, 1250.0])
        thousands = bieu_do.parse("loai: cot\ntieu_de: A\nnguon: B\nNăm;Lãi\n2025;1.740,73\n2026;−12\n")
        self.assertEqual([values[0] for _, values in thousands["rows"]], [1740.73, -12.0])

    def test_number_text_and_ticks(self):
        self.assertEqual(bieu_do.number_text(1740.73, 2), "1.740,73")
        self.assertEqual(bieu_do.number_text(1740.73, 2, "en"), "1,740.73")
        self.assertEqual(bieu_do.number_text(-0.5, 1), "−0,5")
        self.assertEqual(bieu_do.ticks(3.7, 4.85, 5), ([3.5, 3.75, 4.0, 4.25, 4.5, 4.75, 5.0], 2))
        self.assertEqual(bieu_do.ticks(3.7, 5.2, 5), ([3.5, 4.0, 4.5, 5.0, 5.5], 1))
        self.assertEqual(bieu_do.ticks(-412.5, 1250, 4)[0], [-500.0, 0.0, 500.0, 1000.0, 1500.0])

    def test_bad_blocks_give_vietnamese_reasons(self):
        head = "loai: duong\ntieu_de: A\nnguon: B\n"
        cases = {
            "khoá lạ": ("loai: duong\nmau: do\ntieu_de: A\nnguon: B\nX;Y\n1;2\n2;3\n", "Dòng thông tin lạ"),
            "thiếu nguồn": ("loai: duong\ntieu_de: A\nX;Y\n1;2\n2;3\n", "Thiếu dòng nguon"),
            "loại sai": ("loai: tron\ntieu_de: A\nnguon: B\nX;Y\n1;2\n", "loai chỉ nhận"),
            "chữ trong ô số": (head + "X;Y\n1;2%\n2;3\n", 'Dòng số liệu 1, cột "Y": "2%" không phải số'),
            "dấu phẩy thập phân khi ngăn bằng phẩy": (head + "X,Y\n1,3,70\n2,4\n", "dấu chấm phẩy (;)"),
            "kiểu Việt Nam sai": (head + "X;Y\n1;3.70\n2;4\n", "kiểu Việt Nam"),
            "quá 4 chuỗi": (head + "X;A;B;C;D;E\n1;1;1;1;1;1\n2;1;1;1;1;1\n", "tối đa 4"),
            "quá nhiều dòng": (head + "X;Y\n" + "".join(f"{n};{n}\n" for n in range(90)), "tối đa 80 dòng"),
            "đường một dòng": (head + "X;Y\n1;2\n", "ít nhất 2 dòng"),
            "cột trống": (head + "X;Y;Z\n1;2;\n2;3;\n", 'Cột "Z" không có số nào'),
            "thiếu bảng": (head, "Thiếu bảng số liệu"),
        }
        for name, (text, expected) in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(bieu_do.ChartError) as caught:
                    bieu_do.parse(text)
                self.assertIn(expected, str(caught.exception))


class ChartRenderTests(AnalysisCase):
    def test_chart_becomes_accessible_svg_figure_with_table(self):
        result = phan_tich.render_post("2026-11-06-a", "Mở đầu.\n\n" + LINE + "\n" + BAR)
        html = str(result["html"])
        self.assertEqual((result["charts"], result["chart_errors"]), (2, []))
        self.assertEqual(html.count('<figure class="pt-hinh pt-bieu-do'), 2)
        self.assertIn('<figcaption><span class="pt-bd-tieu-de">Lãi suất liên ngân hàng</span> '
                      '<span class="pt-bd-phu">Đơn vị: %. Nguồn: NHNN.</span></figcaption>', html)
        # Hai bản vẽ (rộng và hẹp), mỗi bản có tên và mô tả riêng cho trình đọc màn hình.
        self.assertEqual(html.count('<svg class="pt-bd-svg pt-bd-rong"'), 2)
        self.assertEqual(html.count('<svg class="pt-bd-svg pt-bd-hep"'), 2)
        self.assertIn('role="img" aria-labelledby="pt-bd-1-rong-t pt-bd-1-rong-d"', html)
        self.assertIn("Qua đêm: đầu kỳ 3,70%, cuối kỳ 4,50%, thấp nhất 3,70%, cao nhất 4,50%.", html)
        ids = re.findall(r' id="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))
        # Chú giải chỉ có khi từ 2 chuỗi; ô thiếu số làm đường bị ngắt (bắt đầu lại bằng M).
        self.assertEqual(html.count('<ul class="pt-bd-chu-giai"'), 1)
        self.assertRegex(html, r'class="pt-bd-duong pt-bd-s2" d="M[^"]*M')
        self.assertIn("<title>4/11 · Qua đêm: 4,20%</title>", html)
        # Bảng số liệu gập lại, số viết kiểu Việt Nam.
        self.assertIn('<details class="pt-bd-so-lieu"><summary>Xem bảng số liệu</summary>', html)
        self.assertIn('<td class="so">1.250,0</td>', html)
        self.assertIn('<td class="so">−412,5</td>', html)
        self.assertIn('class="pt-bd-cot pt-bd-s1"', html)
        self.assertNotIn("style=", html)
        self.assertNotIn("<script", html)
        self.assertNotIn(EM_DASH, html)
        self.assertIn("Lãi suất liên ngân hàng", result["text"])

    def test_english_post_uses_english_words_and_numbers(self):
        html = str(phan_tich.render_post("2026-11-06-a", BAR, lang="en")["html"])
        self.assertIn("Unit: tỷ đồng. Source: HOSE.", html)
        self.assertIn("<summary>Show data table</summary>", html)
        self.assertIn('<td class="so">1,250.0</td>', html)

    def test_text_is_escaped(self):
        block = "```bieu-do\nloai: cot\ntieu_de: <script>x</script>\nnguon: \"a\" & b\nX;<b>Y</b>\n<i>1</i>;2\n```\n"
        html = str(phan_tich.render_post("2026-11-06-a", block)["html"])
        self.assertNotIn("<script>", html)
        self.assertNotIn("<b>", html)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", html)

    def test_bad_block_is_code_for_visitors_error_box_in_drafts_and_rejected_by_check(self):
        bad = "```bieu-do\nloai: duong\ntieu_de: A\nnguon: B\nX;Y\n1;abc\n2;3\n```\n"
        self.image()
        path = self.write(front() + "Mở đầu.\n\n" + bad)
        errors = phan_tich.kiem_tra(path)
        self.assertEqual(len(errors), 1)
        # 9 dòng khối thông tin, một dòng trống, "Mở đầu.", dòng trống, rồi dòng mở khối là dòng 13 của file.
        self.assertIn("Biểu đồ thứ 1 (khối bieu-do ở dòng 13)", errors[0])
        self.assertIn('"abc" không phải số', errors[0])
        page = self.client.get("/phan-tich/2026-11-06-nhnn-doi-tien").get_data(as_text=True)
        self.assertIn('<code class="language-bieu-do">', page)
        self.assertNotIn("pt-bd-loi", page)
        self.write(front(extra="nhap: true\n") + bad)
        later = time.time() + 5
        os.utime(path, (later, later))
        self.login()
        draft = self.client.get("/phan-tich/2026-11-06-nhnn-doi-tien").get_data(as_text=True)
        self.assertIn('<div class="pt-bd-loi" role="alert"><p><strong>Biểu đồ chưa vẽ được.</strong>', draft)

    def test_figures_count_includes_charts_and_post_page_shows_chart(self):
        self.image()
        self.write(front() + "![Hình](hinh-1.png)\n\n" + LINE)
        post = phan_tich.find("2026-11-06-nhnn-doi-tien")
        self.assertEqual((post["figures"], post["charts"]), (2, 1))
        page = self.client.get("/phan-tich/2026-11-06-nhnn-doi-tien").get_data(as_text=True)
        self.assertIn('<figure class="pt-hinh pt-bieu-do pt-bd-loai-duong">', page)
        self.assertNotIn("style=", page)


class ChartInboxTests(InboxCase):
    def test_inbox_rejects_post_with_broken_chart(self):
        self.drop(front() + "```bieu-do\nloai: duong\ntieu_de: A\nX;Y\n1;2\n2;3\n```\n")
        events = phan_tich.xu_ly_hop_cho()
        self.assertEqual(events[0][:2], ("loi", "2026-11-06-nhnn-doi-tien"))
        reason = (phan_tich.loi_dir() / "2026-11-06-nhnn-doi-tien" / "loi.txt").read_text(encoding="utf-8")
        self.assertIn("Thiếu dòng nguon", reason)


class TickerTests(AnalysisCase):
    def render(self, body, tickers=TICKERS):
        return str(phan_tich.render_post("2026-11-06-a", body, tickers=tickers)["html"])

    def test_first_mention_of_listed_codes_becomes_a_link(self):
        html = self.render("VCB tăng, VCB lại tăng. HPG và BID giảm; CPI, VND, USD và VN30 không phải mã ở đây.\n")
        self.assertEqual(links(html), [("/thi-truong/VCB", "pt-ma", "VCB"), ("/thi-truong/HPG", "pt-ma", "HPG"),
                                       ("/thi-truong/BID", "pt-ma", "BID")])
        self.assertIn('title="Ngân hàng TMCP Ngoại thương Việt Nam"', html)
        self.assertIn('<a href="/thi-truong/BID" class="pt-ma">BID</a>', html)  # Không có tên thì không có title.

    def test_codes_are_not_linked_in_headings_code_links_alt_and_table_headers(self):
        body = ("## VCB dẫn dắt\n\n`VCB` và [VCB](https://example.com) và ![VCB](hinh-1.png)\n\n"
                "| HPG | Giá |\n| --- | --- |\n| HPG | 27 |\n\nTP.HCM, USD/VND, HPG.HM, FPT-Telecom, SSIx, VCB.\n")
        html = self.render(body)
        self.assertEqual(links(html), [("/thi-truong/HPG", "pt-ma", "HPG"), ("/thi-truong/VCB", "pt-ma", "VCB")])
        self.assertIn("<th>HPG</th>", html)
        self.assertIn('<td><a href="/thi-truong/HPG"', html)
        self.assertIn("<h2", html)
        self.assertNotIn('<h2 id="vcb-dan-dat"><a href="/thi-truong', html)

    def test_manual_link_counts_as_first_mention(self):
        html = self.render("FPT tăng. Xem [FPT](/thi-truong/FPT).\n")
        self.assertEqual(html.count("/thi-truong/FPT"), 1)

    def test_no_listing_means_no_links_and_no_network(self):
        with mock.patch.object(co_phieu, "_fetch_listing") as fetch:
            self.assertEqual(phan_tich_them.ma_niem_yet(), {})  # MARKET_ENABLED=0 trong kiểm thử.
            fetch.assert_not_called()
        self.assertEqual(links(self.render("VCB tăng.\n", tickers={})), [])

    def test_same_listing_gives_same_dict_and_pages_are_not_rendered_again(self):
        listing = {"VCB": {"name": "Vietcombank", "floor": "HOSE"}}
        with mock.patch.object(co_phieu, "listing_soft", return_value=listing):
            first = phan_tich_them.ma_niem_yet()
            self.assertEqual(first, {"VCB": "Vietcombank"})
            self.assertIs(phan_tich_them.ma_niem_yet(), first)
            self.image()
            self.write(front() + "VCB tăng.\n")
            self.assertIn("/thi-truong/VCB", str(phan_tich.find("2026-11-06-nhnn-doi-tien")["html"]))
            with mock.patch.object(phan_tich, "render_post", wraps=phan_tich.render_post) as render:
                for _ in range(3):
                    phan_tich.find("2026-11-06-nhnn-doi-tien")
                    phan_tich.posts()
                render.assert_not_called()

    def test_stoplist_codes_are_never_linked(self):
        self.assertTrue({"VND", "USD", "CPI", "CEO", "SBV", "VIX"} <= phan_tich_them.STOPLIST)
        html = self.render("VND USD CPI\n", tickers={code: "" for code in ("VND", "USD", "CPI")})
        self.assertEqual(links(html), [])

    def test_post_page_links_codes_and_follows_listing_changes(self):
        self.image()
        self.write(front() + "VCB và SSI tăng.\n")
        with mock.patch.object(phan_tich_them, "ma_niem_yet", return_value={"VCB": "Vietcombank"}):
            page = self.client.get("/phan-tich/2026-11-06-nhnn-doi-tien").get_data(as_text=True)
            self.assertIn('<a href="/thi-truong/VCB" class="pt-ma" title="Vietcombank">VCB</a>', page)
            self.assertNotIn("/thi-truong/SSI", page)
        # Danh sách mã đổi (ví dụ vừa tải xong ở nền) thì bài dựng lại, dù file bài không đổi.
        with mock.patch.object(phan_tich_them, "ma_niem_yet", return_value={"VCB": "Vietcombank", "SSI": ""}):
            self.assertIn('href="/thi-truong/SSI"', str(phan_tich.find("2026-11-06-nhnn-doi-tien")["html"]))
        self.assertEqual(links(phan_tich.find("2026-11-06-nhnn-doi-tien")["html"]), [])


class GlossaryUnitTests(AnalysisCase):
    def test_split_term_and_concept_tables(self):
        self.assertEqual(phan_tich_them.split_term("Swap points (forward points)"), ("Swap points", ["forward points"]))
        self.assertEqual(phan_tich_them.split_term("Điểm kỳ hạn (forward points; swap points)"),
                         ("Điểm kỳ hạn", ["forward points", "swap points"]))
        self.assertEqual(phan_tich_them.split_term("Lãi suất thực"), ("Lãi suất thực", []))
        result = phan_tich.render_post("2026-11-06-a", CONCEPTS + "\n| Chỉ tiêu | Mức |\n| --- | --- |\n| A | 1 |\n")
        found = result["concepts"]
        self.assertEqual([item["term"] for item in found], ["Hoán đổi ngoại tệ", "Nghiệp vụ thị trường mở", "Lãi suất thực"])
        self.assertEqual(found[0]["aliases"], ["FX swap"])
        self.assertEqual(found[0]["example"], "NHNN hoán đổi 2 tỷ USD")
        self.assertEqual(found[0]["section"], "on-lai-khai-niem")
        english = phan_tich.render_post("2026-11-06-a", "| Concept | Key idea | Example |\n| --- | --- | --- |\n"
                                                        "| Swap points (forward points) | Gap | 120 |\n")["concepts"]
        self.assertEqual(english[0]["term"], "Swap points")

    def test_vietnamese_alphabetical_order_and_letters(self):
        words = ["Đáo hạn", "Ấn định", "an toàn", "Ăn chia", "Dư nợ", "bảo lãnh", "Ê kíp", "Ơ", "Ô", "o", "ưu đãi", "Uy tín",
                 "à", "á"]
        ordered = sorted(words, key=phan_tich_them.sort_key)
        self.assertEqual(ordered, ["à", "á", "an toàn", "Ăn chia", "Ấn định", "bảo lãnh", "Dư nợ", "Đáo hạn", "Ê kíp", "o",
                                   "Ô", "Ơ", "Uy tín", "ưu đãi"])
        self.assertEqual([phan_tich_them.initial(word) for word in ("Đáo hạn", "ấn", "ưu", "3 bên")], ["Đ", "Â", "Ư", "#"])

    def test_marking_rules(self):
        entries = phan_tich_them.build([{"lang": "vi", "slug": OTHER, "title": "Bài trước", "date": None,
                                         "concepts": phan_tich.render_post(OTHER, CONCEPTS)["concepts"]}])["vi"]
        matcher = phan_tich_them.Matcher(entries)
        body = ("## Hoán đổi ngoại tệ\n\nNHNN dùng FX swap, rồi Hoán Đổi Ngoại Tệ nữa; omo viết thường không khớp, OMO thì khớp. "
                "Lãi suất danh nghĩa và [lãi suất thực](https://example.com).\n\n- lãi suất thực dương\n\n"
                "| Chỉ tiêu | Ghi chú |\n| --- | --- |\n| OMO | x |\n")
        html = str(phan_tich.render_post("2026-11-06-a", body, matcher=matcher)["html"])
        self.assertEqual(links(html), [("/thuat-ngu#hoan-doi-ngoai-te", "pt-thuat-ngu", "FX swap"),
                                       ("/thuat-ngu#nghiep-vu-thi-truong-mo", "pt-thuat-ngu", "OMO"),
                                       ("/thuat-ngu#lai-suat-thuc", "pt-thuat-ngu", "lãi suất thực")])
        self.assertIn('title="Lãi suất danh nghĩa trừ lạm phát"', html)
        self.assertIn("<li><a href=\"/thuat-ngu#lai-suat-thuc\"", html)
        # Bài tự định nghĩa thuật ngữ trong bảng khái niệm của chính nó thì không gắn.
        own = str(phan_tich.render_post("2026-11-06-a", "Hoán đổi ngoại tệ và OMO.\n\n" + CONCEPTS, matcher=matcher)["html"])
        self.assertEqual(links(own), [])


class GlossaryPageTests(AnalysisCase):
    def publish_two(self):
        self.write(front(slug=OTHER, day="2026-11-12", title="Bài có bảng khái niệm") + "Mở đầu.\n\n" + CONCEPTS, slug=OTHER)
        self.image()
        self.write(front() + "Tuần này NHNN dùng hoán đổi ngoại tệ, còn OMO thì hút ròng.\n")

    def test_page_lists_terms_with_definition_example_and_source(self):
        self.publish_two()
        response = self.client.get("/thuat-ngu")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        for text in ('<div class="tn-muc" id="hoan-doi-ngoai-te">', "<dfn>Hoán đổi ngoại tệ</dfn>",
                     '<span class="tn-ten-khac">(FX swap)</span>', "Lãi suất danh nghĩa trừ lạm phát",
                     "NHNN hoán đổi 2 tỷ USD", f'href="/phan-tich/{OTHER}#on-lai-khai-niem">Bài có bảng khái niệm</a>',
                     'href="#chu-h">H</a>', 'id="chu-n"'):
            with self.subTest(text=text):
                self.assertIn(text, html)
        self.assertLess(html.index("Hoán đổi ngoại tệ</dfn>"), html.index("Lãi suất thực</dfn>"))
        self.assertLess(html.index("Lãi suất thực</dfn>"), html.index("Nghiệp vụ thị trường mở</dfn>"))
        self.assertNotIn("style=", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn(EM_DASH, html)

    def test_search_without_javascript(self):
        self.publish_two()
        html = self.client.get("/thuat-ngu", query_string={"q": "hoan doi"}).get_data(as_text=True)
        self.assertIn("1 thuật ngữ khớp", html)
        self.assertIn("<dfn>Hoán đổi ngoại tệ</dfn>", html)
        self.assertNotIn("<dfn>Lãi suất thực</dfn>", html)
        none = self.client.get("/thuat-ngu", query_string={"q": "khong co gi"}).get_data(as_text=True)
        self.assertIn("Chưa có thuật ngữ nào khớp", none)

    def test_other_posts_mark_terms_and_update_when_glossary_grows(self):
        self.image()
        self.write(front() + "Tuần này NHNN dùng hoán đổi ngoại tệ, còn OMO thì hút ròng.\n")
        self.assertEqual(links(phan_tich.find("2026-11-06-nhnn-doi-tien")["html"]), [])
        # Bài mới có bảng khái niệm: bài cũ tự có link thuật ngữ, không cần sửa file bài cũ.
        self.write(front(slug=OTHER, day="2026-11-12") + CONCEPTS, slug=OTHER)
        page = self.client.get("/phan-tich/2026-11-06-nhnn-doi-tien").get_data(as_text=True)
        self.assertIn('<a href="/thuat-ngu#hoan-doi-ngoai-te" class="pt-thuat-ngu" title="Đổi USD lấy VND rồi đổi ngược lại '
                      'ở ngày sau, giá chốt trước">hoán đổi ngoại tệ</a>', page)
        self.assertIn('href="/thuat-ngu#nghiep-vu-thi-truong-mo"', page)
        self.assertNotIn("/thuat-ngu#", self.client.get(f"/phan-tich/{OTHER}").get_data(as_text=True))

    def test_drafts_and_english_posts(self):
        self.write(front(slug=OTHER, day="2026-11-12", extra="nhap: true\n") + CONCEPTS, slug=OTHER)
        self.assertEqual(phan_tich.glossary(), {"vi": [], "en": []})
        self.assertIn("Chưa có thuật ngữ nào", self.client.get("/thuat-ngu").get_data(as_text=True))
        english = ("| Concept | Key idea | Example |\n| --- | --- | --- |\n"
                   "| Swap points (forward points) | The forward minus the spot rate | 318 dong |\n")
        self.write(front(slug="2026-11-13-swap-points", day="2026-11-13", extra="ngon_ngu: en\n") + english,
                   slug="2026-11-13-swap-points")
        entries = phan_tich.glossary()
        self.assertEqual([entry["anchor"] for entry in entries["en"]], ["en-swap-points"])
        html = self.client.get("/thuat-ngu").get_data(as_text=True)
        self.assertIn('<section class="tn-phan" lang="en" aria-label="English glossary">', html)
        self.assertIn("Example</span> 318 dong", html)

    def test_sitemap_pages_index_list_link_and_terminal_text(self):
        self.assertNotIn("/thuat-ngu", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertNotIn("/thuat-ngu", self.client.get("/trang").get_data(as_text=True))
        self.publish_two()
        self.assertIn("https://hoangphucle.com/thuat-ngu<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertIn('href="/thuat-ngu"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn('<a href="/thuat-ngu">Thuật ngữ</a>', self.client.get("/phan-tich").get_data(as_text=True))
        text = self.client.get("/thuat-ngu", headers={"User-Agent": "curl/8.7.1", "Accept": "*/*"})
        self.assertEqual(text.mimetype, "text/plain")
        self.assertIn("Hoán đổi ngoại tệ (FX swap)", text.get_data(as_text=True))


class SourceTests(AnalysisCase):
    def test_new_files_have_no_long_dash(self):
        root = Path(__file__).resolve().parent.parent
        for name in ("bieu_do.py", "phan_tich_them.py", "templates/thuat_ngu.html",
                     "frontend/styles/pages/phan-tich-them.css", "HUONG-DAN-PHAN-TICH.md"):
            with self.subTest(name=name):
                self.assertNotIn(EM_DASH, (root / name).read_text(encoding="utf-8"))
