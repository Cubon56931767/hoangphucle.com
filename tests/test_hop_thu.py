"""Hộp thư thời gian (/hop-thu-thoi-gian, hop_thu.py): ngày mở, giữ kín nội dung, duyệt thư, link riêng.

Không gọi mạng. Telegram luôn là đồ giả (FakeNotifier), không tin nào được gửi thật.
"""
import json
import re
import sqlite3
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import hop_thu
from test_app import IP, SiteTestCase, patch_site, run_sql, site, token_from
import dich_vu
import viec_nen

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 11, 16)
CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
SECRET = "Bí mật số bảy trong phong bì"


class FakeNotifier:
    enabled = True

    def __init__(self):
        self.sent = []

    def notify(self, text):
        self.sent.append(text)
        return True


def row(**values):
    """Một dòng time_letters giả cho các hàm không cần cơ sở dữ liệu."""
    base = {"id": 1, "token": "x" * 24, "name": "Lan", "body": SECRET, "private": 0, "status": "approved",
            "created_at": "2026-11-16T01:00:00+00:00", "sent_on": "2026-11-16", "open_on": "2027-11-16"}
    base.update(values)
    return base


# --- Quy tắc ngày mở, không cần cơ sở dữ liệu ---


class OpenDateTests(unittest.TestCase):
    def test_add_months_clamps_to_month_end(self):
        self.assertEqual(hop_thu.add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(hop_thu.add_months(date(2028, 1, 31), 1), date(2028, 2, 29))
        self.assertEqual(hop_thu.add_months(date(2026, 11, 16), 3), date(2027, 2, 16))
        self.assertEqual(hop_thu.add_months(date(2026, 12, 31), 6), date(2027, 6, 30))
        self.assertEqual(hop_thu.add_months(date(2026, 11, 16), 120), date(2036, 11, 16))

    def test_presets(self):
        expected = {"3-thang": date(2027, 2, 16), "6-thang": date(2027, 5, 16), "1-nam": date(2027, 11, 16),
                    "2-nam": date(2028, 11, 16), "5-nam": date(2031, 11, 16)}
        for choice, day in expected.items():
            with self.subTest(choice=choice):
                self.assertEqual(hop_thu.choose_open_date(choice, "", TODAY), (day, None))
        # 29/2 cộng một năm là 28/2.
        self.assertEqual(hop_thu.choose_open_date("1-nam", "", date(2028, 2, 29))[0], date(2029, 2, 28))

    def test_custom_date_between_one_month_and_ten_years(self):
        self.assertEqual(hop_thu.open_range(TODAY), (date(2026, 12, 16), date(2036, 11, 16)))
        for value in ("2026-12-16", "2030-05-01", "2036-11-16"):
            with self.subTest(value=value):
                self.assertEqual(hop_thu.choose_open_date("ngay-khac", value, TODAY), (date.fromisoformat(value), None))
        for value in ("2026-12-15", "2026-11-17", "2026-11-16", "2020-01-01", "2036-11-17", "2099-01-01"):
            with self.subTest(value=value):
                opens, problem = hop_thu.choose_open_date("ngay-khac", value, TODAY)
                self.assertIsNone(opens)
                self.assertIn("16/12/2026", problem)
                self.assertIn("16/11/2036", problem)
        # Không chọn ô nào mà có điền ngày thì dùng ngày đó.
        self.assertEqual(hop_thu.choose_open_date("", "2027-03-01", TODAY), (date(2027, 3, 1), None))

    def test_bad_choices_are_friendly_errors(self):
        for choice, custom, words in (("ngay-khac", "", "chọn ngày mở"), ("", "", "chọn ngày mở"),
                                      ("ngay-khac", "abc", "chưa đúng"), ("ngay-khac", "2027-02-30", "chưa đúng"),
                                      ("1-nam", "2027-03-01", "Ngày khác"), ("10-nam", "", "chọn lại"),
                                      (None, None, "chọn ngày mở")):
            with self.subTest(choice=choice, custom=custom):
                opens, problem = hop_thu.choose_open_date(choice, custom, TODAY)
                self.assertIsNone(opens)
                self.assertIn(words, problem)

    def test_check_limits(self):
        no_link = lambda text: "http" in text  # noqa: E731
        self.assertEqual(hop_thu.check("", "Chào", "1-nam", "", TODAY, no_link), (date(2027, 11, 16), []))
        self.assertEqual(hop_thu.check("L" * 40, "x" * 2000, "6-thang", "", TODAY, no_link)[1], [])
        cases = (("L" * 41, "Chào", "Tên dài tối đa 40"), ("", "", "nhớ viết thư"),
                 ("", "x" * 2001, "tối đa 2000 ký tự, thư của bạn đang có 2001"),
                 ("", "xem http://a.b", "đường link"))
        for name, body, words in cases:
            with self.subTest(words=words):
                self.assertIn(words, " ".join(hop_thu.check(name, body, "1-nam", "", TODAY, no_link)[1]))

    def test_countdown_and_progress(self):
        cases = ((date(2026, 11, 16), "đã mở"), (date(2026, 11, 1), "đã mở"), (date(2026, 11, 17), "mở vào ngày mai"),
                 (date(2026, 12, 16), "còn 30 ngày"), (date(2027, 2, 16), "còn 3 tháng"),
                 (date(2027, 2, 20), "còn 3 tháng 4 ngày"), (date(2027, 11, 16), "còn 1 năm"),
                 (date(2028, 1, 20), "còn 1 năm 2 tháng"), (date(2031, 11, 15), "còn 4 năm 11 tháng"))
        for opens, words in cases:
            with self.subTest(opens=opens):
                self.assertEqual(hop_thu.countdown(opens, TODAY), words)
        # Mốc "6 tháng" gửi ngày 31/8 mở ngày 28/2: đếm đúng 6 tháng như lúc chọn.
        self.assertEqual(hop_thu.countdown(date(2027, 2, 28), date(2026, 8, 31)), "còn 6 tháng")
        self.assertEqual(hop_thu.countdown(date(2027, 2, 27), date(2026, 8, 31)), "còn 5 tháng 27 ngày")
        self.assertEqual(hop_thu.progress(date(2026, 11, 16), date(2027, 11, 16), TODAY), 0)
        self.assertEqual(hop_thu.progress(date(2026, 1, 1), date(2027, 1, 1), date(2026, 7, 2)), 50)
        self.assertEqual(hop_thu.progress(date(2026, 1, 1), date(2026, 2, 1), date(2026, 5, 1)), 100)


class CardTests(unittest.TestCase):
    def test_text_only_for_approved_opened_public_letters(self):
        opened = {"open_on": "2026-11-16", "sent_on": "2026-10-01"}
        self.assertEqual(hop_thu.card(row(**opened), TODAY)["text"], SECRET)
        hidden = (row(), row(**opened, private=1), row(**opened, status="pending"), row(**opened, status="rejected"),
                  row(open_on="2026-11-17"))
        for item in hidden:
            with self.subTest(item=item):
                card = hop_thu.card(item, TODAY)
                self.assertEqual(card["text"], "")
                self.assertEqual(card["owner_text"], "")
                self.assertNotIn(SECRET, json.dumps(card, ensure_ascii=False))
        self.assertEqual(hop_thu.card(row(private=1), TODAY, owner=True)["owner_text"], SECRET)
        self.assertEqual(hop_thu.card(row(name=""), TODAY)["name"], hop_thu.ANONYMOUS)

    def test_status_names(self):
        self.assertEqual(hop_thu.status(hop_thu.card(row(status="pending"), TODAY)), "pending")
        self.assertEqual(hop_thu.status(hop_thu.card(row(), TODAY)), "sealed")
        self.assertEqual(hop_thu.status(hop_thu.card(row(open_on="2026-11-16"), TODAY)), "opened")
        self.assertEqual(hop_thu.status(hop_thu.card(row(status="rejected", body=""), TODAY)), "rejected")

    def test_curl_status_never_has_sealed_text(self):
        pen = hop_thu.ban_chu.Pen("curl/8")
        for item in (row(), row(private=1, open_on="2026-11-16"), row(status="pending", open_on="2026-11-16")):
            with self.subTest(item=item):
                self.assertNotIn(SECRET, hop_thu.status_text(pen, hop_thu.card(item, TODAY)))
        self.assertIn(SECRET, hop_thu.status_text(pen, hop_thu.card(row(open_on="2026-11-16"), TODAY)))


# --- Trang thật, cơ sở dữ liệu tạm ---


class Case(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM time_letters")
        self.today = TODAY
        patcher = patch_site("today_vn", side_effect=lambda: self.today)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.telegram = FakeNotifier()
        patcher = mock.patch.object(dich_vu, "telegram_client", self.telegram)
        patcher.start()
        self.addCleanup(patcher.stop)

    def send(self, client=None, ip=IP, **fields):
        client = client or self.client
        data = {"csrf_token": token_from(client.get("/hop-thu-thoi-gian").get_data(as_text=True)),
                "name": "Lan", "body": SECRET, "mo_sau": "1-nam", "ngay_mo": ""}
        data.update(fields)
        return client.post("/hop-thu-thoi-gian", data=data, headers={"CF-Connecting-IP": ip})

    def letter(self, open_on="2027-11-16", status="approved", private=0, name="Lan", body=SECRET, sent_on="2026-11-16"):
        token = hop_thu.new_token()
        run_sql("INSERT INTO time_letters (token, name, body, private, status, created_at, sent_on, open_on) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", token, name, body, private, status, "2026-11-16T01:00:00+00:00",
                sent_on, open_on)
        return token

    def letter_id(self, token):
        return run_sql("SELECT id FROM time_letters WHERE token = ?", token)[0][0]

    def everything_a_visitor_can_fetch(self, token=None):
        """Mọi chỗ khách (chưa đăng nhập) đọc được: HTML, bản chữ cho curl, JSON, và các trang chung."""
        client = site.app.test_client()
        bodies = {
            "html": client.get("/hop-thu-thoi-gian").get_data(as_text=True),
            "curl": client.get("/hop-thu-thoi-gian", headers=CURL).get_data(as_text=True),
            "json": client.get("/hop-thu-thoi-gian.json").get_data(as_text=True),
            "lenh": client.get("/lenh.json").get_data(as_text=True),
            "home": client.get("/").get_data(as_text=True),
            "trang": client.get("/trang").get_data(as_text=True),
            "tim": client.get("/tim?q=" + SECRET.split()[0]).get_data(as_text=True),
        }
        if token:
            bodies["token-html"] = client.get(f"/hop-thu-thoi-gian/thu/{token}").get_data(as_text=True)
            bodies["token-curl"] = client.get(f"/hop-thu-thoi-gian/thu/{token}", headers=CURL).get_data(as_text=True)
        return bodies


class SendTests(Case):
    def test_page_opens_without_inline_style_or_script(self):
        response = self.client.get("/hop-thu-thoi-gian")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("Hộp thư thời gian", 'name="mo_sau" value="1-nam" checked', "16/11/2027", 'name="rieng"',
                     'min="2026-12-16"', 'max="2036-11-16"', 'name="website"', "Niêm thư",
                     "Chưa có lá nào đang niêm", "Trang không xin email"):
            self.assertIn(text, html)
        self.assertNotIn("style=", html)
        self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
        self.assertNotIn("\u2014", html)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_send_makes_a_pending_letter_with_a_private_link(self):
        response = self.send(name="  Lan​ ", body="Chào\x00 năm sau\x07!\n\n\n\nHẹn gặp lại.")
        self.assertEqual(response.status_code, 302)
        token = re.search(r"/hop-thu-thoi-gian/thu/([A-Za-z0-9_-]{24})$", response.headers["Location"]).group(1)
        saved = run_sql("SELECT name, body, private, status, sent_on, open_on FROM time_letters")
        self.assertEqual(saved, [("Lan", "Chào năm sau!\n\nHẹn gặp lại.", 0, "pending", "2026-11-16", "2027-11-16")])
        page = self.client.get(f"/hop-thu-thoi-gian/thu/{token}")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["X-Robots-Tag"], "noindex, nofollow")
        html = page.get_data(as_text=True)
        for text in ("Lá thư của bạn", "chờ duyệt", "16/11/2027", "Đã niêm thư", "trang không xin email",
                     f"https://hoangphucle.com/hop-thu-thoi-gian/thu/{token}"):
            self.assertIn(text, html)
        self.assertNotIn("Hẹn gặp lại", html)
        self.assertNotIn("style=", html)
        # Báo Telegram: chỉ có số thư chờ, không kèm tên hay nội dung.
        self.assertEqual(len(self.telegram.sent), 1)
        self.assertIn("Chờ duyệt: 1", self.telegram.sent[0])
        self.assertIn("/admin/hop-thu", self.telegram.sent[0])
        self.assertNotIn("Lan", self.telegram.sent[0])
        self.assertNotIn("Hẹn gặp lại", self.telegram.sent[0])
        # Chưa duyệt thì trang chung chưa có gì.
        self.assertNotIn("Lan", self.client.get("/hop-thu-thoi-gian").get_data(as_text=True).split("Đang niêm", 1)[1])

    def test_private_and_custom_date(self):
        self.send(name="", mo_sau="ngay-khac", ngay_mo="2030-01-02", rieng="1")
        self.assertEqual(run_sql("SELECT name, private, open_on FROM time_letters"), [("", 1, "2030-01-02")])

    def test_errors_are_friendly_and_keep_what_was_written(self):
        cases = (
            ({"body": ""}, "Bạn nhớ viết thư nhé."),
            ({"body": "ạ" * 2001}, "Thư dài tối đa 2000 ký tự"),
            ({"body": "Ghé www.example.com nhé"}, "Thư không được chứa đường link."),
            ({"name": "N" * 41}, "Tên dài tối đa 40 ký tự."),
            ({"mo_sau": "ngay-khac", "ngay_mo": "2026-12-01"}, "Ngày mở phải từ 16/12/2026"),
            ({"mo_sau": "ngay-khac", "ngay_mo": "2040-01-01"}, "tới 16/11/2036"),
            ({"mo_sau": "2-nam", "ngay_mo": "2027-06-01"}, "Ngày khác"),
        )
        for fields, words in cases:
            with self.subTest(fields=fields):
                response = self.send(ip=f"198.51.100.{len(words)}", **fields)
                self.assertEqual(response.status_code, 400)
                html = response.get_data(as_text=True)
                self.assertIn(words, html)
                self.assertIn('role="alert"', html)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM time_letters")[0][0], 0)
        self.assertEqual(self.telegram.sent, [])
        html = self.send(ip="198.51.100.200", name="Mai", body="Giữ lại chữ này", mo_sau="ngay-khac",
                         ngay_mo="2026-11-20").get_data(as_text=True)
        self.assertIn("Giữ lại chữ này</textarea>", html)
        self.assertIn('value="Mai"', html)
        self.assertIn('value="2026-11-20"', html)
        self.assertIn('value="ngay-khac" checked', html)

    def test_long_vietnamese_letter_fits(self):
        response = self.send(body="Việt" * 500)
        self.assertEqual(response.status_code, 302)
        response = self.send(body="ệ" * 2000, ip="198.51.100.7")
        self.assertEqual(response.status_code, 302)
        response = self.send(body="\U0001F600" * 2000, ip="198.51.100.8")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM time_letters")[0][0], 3)

    def test_rate_limit_per_visitor(self):
        for _ in range(3):
            self.assertEqual(self.send().status_code, 302)
        response = self.send()
        self.assertEqual(response.status_code, 429)
        self.assertIn("Bạn gửi hơi nhiều rồi", response.get_data(as_text=True))
        self.assertEqual(self.send(ip="198.51.100.99").status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM time_letters")[0][0], 4)

    def test_csrf_is_required(self):
        bare = site.app.test_client()
        bare.get("/hop-thu-thoi-gian")
        for data in ({"body": SECRET, "mo_sau": "1-nam"}, {"body": SECRET, "mo_sau": "1-nam", "csrf_token": "sai"}):
            self.assertEqual(bare.post("/hop-thu-thoi-gian", data=data).status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM time_letters")[0][0], 0)

    def test_honeypot_pretends_but_saves_nothing(self):
        response = self.send(website="http://spam.example")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/hop-thu-thoi-gian"))
        self.assertEqual(run_sql("SELECT COUNT(*) FROM time_letters")[0][0], 0)
        self.assertEqual(self.telegram.sent, [])

    def test_too_many_pending_letters(self):
        with mock.patch.object(hop_thu, "PENDING_MAX", 1):
            self.assertEqual(self.send().status_code, 302)
            response = self.send()
        self.assertEqual(response.status_code, 400)
        self.assertIn("nhiều thư chờ duyệt", response.get_data(as_text=True))

    def test_token_page_rejects_unknown_tokens(self):
        for token in ("x" * 24, "ngan", "%3Cscript%3E" + "a" * 20, "a" * 65):
            with self.subTest(token=token):
                self.assertEqual(self.client.get(f"/hop-thu-thoi-gian/thu/{token}").status_code, 404)


class SecrecyTests(Case):
    def test_text_hidden_before_open_date_everywhere(self):
        token = self.letter(open_on="2027-02-16")
        for where, body in self.everything_a_visitor_can_fetch(token).items():
            with self.subTest(where=where):
                self.assertNotIn(SECRET, body)
        bodies = self.everything_a_visitor_can_fetch(token)
        self.assertIn("Gửi ngày <time datetime=\"2026-11-16\">16/11/2026</time>, mở ngày "
                      "<time datetime=\"2027-02-16\">16/02/2027</time>", bodies["html"])
        self.assertIn("còn 3 tháng", bodies["html"])
        self.assertIn("  Lan\n    gửi ngày 16/11/2026, mở ngày 16/02/2027 · còn 3 tháng", bodies["curl"])
        data = json.loads(bodies["json"])
        self.assertEqual(data["dang_niem"], [{"ten": "Lan", "gui_ngay": "2026-11-16", "mo_ngay": "2027-02-16",
                                              "con_lai": "còn 3 tháng", "thu_rieng": None, "noi_dung": None}])
        self.assertIn("đang niêm", bodies["token-html"])
        # Hôm trước ngày mở vẫn kín.
        self.today = date(2027, 2, 15)
        for where, body in self.everything_a_visitor_can_fetch(token).items():
            with self.subTest(where=where, day="hôm trước"):
                self.assertNotIn(SECRET, body)
        # Đúng ngày mở thì ai cũng đọc được.
        self.today = date(2027, 2, 16)
        bodies = self.everything_a_visitor_can_fetch(token)
        for where in ("html", "curl", "json", "token-html", "token-curl"):
            with self.subTest(where=where, day="ngày mở"):
                self.assertIn(SECRET, bodies[where])
        self.assertEqual(json.loads(bodies["json"])["da_mo"][0]["noi_dung"], SECRET)

    def test_pending_letter_stays_hidden_even_after_its_date(self):
        token = self.letter(open_on="2026-11-16", status="pending")
        for where, body in self.everything_a_visitor_can_fetch(token).items():
            with self.subTest(where=where):
                self.assertNotIn(SECRET, body)
        self.assertNotIn("Lan", self.everything_a_visitor_can_fetch()["json"])

    def test_private_letter_never_shows_its_text(self):
        token = self.letter(open_on="2027-02-16", private=1)
        for day in (TODAY, date(2027, 2, 16), date(2035, 1, 1)):
            self.today = day
            for where, body in self.everything_a_visitor_can_fetch(token).items():
                with self.subTest(where=where, day=day):
                    self.assertNotIn(SECRET, body)
        bodies = self.everything_a_visitor_can_fetch(token)
        for where in ("html", "curl", "token-html", "token-curl"):
            self.assertIn("Thư riêng cho chủ trang đã mở.", bodies[where])
        self.assertTrue(json.loads(bodies["json"])["da_mo"][0]["thu_rieng"])
        # Trước ngày mở, phong bì không cho biết là thư riêng.
        self.today = TODAY
        self.assertNotIn("thư riêng", self.everything_a_visitor_can_fetch()["html"].split('id="dang-niem"', 1)[1])

    def test_owner_sees_everything_but_json_stays_public(self):
        self.letter(open_on="2027-02-16", body="Thư đang niêm của Lan")
        self.letter(open_on="2026-11-01", private=1, body="Thư riêng đã mở", sent_on="2026-10-01")
        self.letter(status="pending", body="Thư chờ duyệt")
        self.login()
        response = self.client.get("/hop-thu-thoi-gian")
        html = response.get_data(as_text=True)
        self.assertIn("Thư đang niêm của Lan", html)
        self.assertIn("Thư riêng đã mở", html)
        self.assertIn("Có 1 lá đang chờ duyệt", html)
        self.assertEqual(response.headers["X-Robots-Tag"], "noindex, nofollow")
        data = self.client.get("/hop-thu-thoi-gian.json").get_data(as_text=True)
        self.assertNotIn("Thư đang niêm của Lan", data)
        self.assertNotIn("Thư riêng đã mở", data)
        self.assertNotIn("Thư đang niêm", self.client.get("/hop-thu-thoi-gian", headers=CURL).get_data(as_text=True))

    def test_sort_soonest_first_then_recently_opened(self):
        for name, opens in (("Xa", "2030-01-01"), ("Gan", "2026-12-20"), ("Vua", "2027-03-01"),
                            ("Cu", "2026-10-01"), ("Moi", "2026-11-16"), ("Giua", "2026-11-01")):
            self.letter(name=name, open_on=opens, sent_on="2026-09-01")
        html = site.app.test_client().get("/hop-thu-thoi-gian").get_data(as_text=True)
        names = re.findall(r'<p class="hop-thu-ten">(\w+)</p>', html)
        self.assertEqual(names, ["Gan", "Vua", "Xa", "Moi", "Giua", "Cu"])
        data = json.loads(site.app.test_client().get("/hop-thu-thoi-gian.json").get_data(as_text=True))
        self.assertEqual([item["ten"] for item in data["dang_niem"]], ["Gan", "Vua", "Xa"])
        self.assertEqual([item["ten"] for item in data["da_mo"]], ["Moi", "Giua", "Cu"])
        self.assertEqual((data["so_dang_niem"], data["so_da_mo"]), (3, 3))


class ModerationTests(Case):
    def test_admin_pages_need_login(self):
        token = self.letter(status="pending")
        letter_id = self.letter_id(token)
        response = self.client.get("/admin/hop-thu")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin"))
        csrf = token_from(self.client.get("/hop-thu-thoi-gian").get_data(as_text=True))
        for action in ("duyet", "tu-choi", "xoa"):
            response = self.client.post(f"/admin/hop-thu/{letter_id}/{action}", data={"csrf_token": csrf})
            self.assertEqual(response.status_code, 302)
        self.assertEqual(run_sql("SELECT status, body FROM time_letters"), [("pending", SECRET)])
        self.assertNotIn(SECRET, self.client.get("/admin/hop-thu", follow_redirects=True).get_data(as_text=True))

    def test_approve_reject_delete(self):
        first, second, third = (self.letter(status="pending", name=name, body=f"{SECRET} {name}")
                                for name in ("Anna", "Bella", "Cora"))
        self.login()
        html = self.client.get("/admin/hop-thu").get_data(as_text=True)
        self.assertIn("Chờ duyệt (3)", html)
        self.assertIn(f"{SECRET} Anna", html)
        self.assertIn(">Hộp thư thời gian<", self.client.get("/admin").get_data(as_text=True))
        self.admin_post(f"/admin/hop-thu/{self.letter_id(first)}/duyet")
        self.admin_post(f"/admin/hop-thu/{self.letter_id(second)}/tu-choi")
        self.assertEqual(run_sql("SELECT name, body, status FROM time_letters ORDER BY id"),
                         [("Anna", f"{SECRET} Anna", "approved"), ("", "", "rejected"), ("Cora", f"{SECRET} Cora", "pending")])
        # Đã từ chối thì không duyệt lại được nữa.
        response = self.admin_post(f"/admin/hop-thu/{self.letter_id(second)}/duyet")
        self.assertIn("đã được xử lý", self.client.get("/admin/hop-thu").get_data(as_text=True))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.admin_post(f"/admin/hop-thu/{self.letter_id(third)}/la").status_code, 404)
        visitor = site.app.test_client()
        public = visitor.get("/hop-thu-thoi-gian").get_data(as_text=True)
        self.assertIn('<p class="hop-thu-ten">Anna</p>', public)
        self.assertNotIn("Bella", public)
        self.assertNotIn("Cora", public)
        self.assertNotIn(SECRET, public)
        self.assertIn("Mình không đăng lá thư này", visitor.get(f"/hop-thu-thoi-gian/thu/{second}").get_data(as_text=True))
        self.assertIn("đang niêm", visitor.get(f"/hop-thu-thoi-gian/thu/{first}").get_data(as_text=True))
        self.admin_post(f"/admin/hop-thu/{self.letter_id(first)}/xoa")
        self.assertEqual(visitor.get(f"/hop-thu-thoi-gian/thu/{first}").status_code, 404)
        self.assertNotIn('<p class="hop-thu-ten">Anna</p>', visitor.get("/hop-thu-thoi-gian").get_data(as_text=True))


class ListingAndBriefTests(Case):
    def test_listed_everywhere_and_curl_home_points_to_it(self):
        self.assertIn('href="/hop-thu-thoi-gian"', self.client.get("/trang").get_data(as_text=True))
        self.assertIn('"/hop-thu-thoi-gian"', self.client.get("/lenh.json").get_data(as_text=True))
        self.assertIn("https://hoangphucle.com/hop-thu-thoi-gian<", self.client.get("/sitemap.xml").get_data(as_text=True))
        self.assertRegex(self.client.get("/").get_data(as_text=True),
                         r'<summary>Kết nối</summary>\s*<ul>.*href="/hop-thu-thoi-gian">Hộp thư thời gian</a>')
        self.assertIn("curl hoangphucle.com/hop-thu-thoi-gian", self.client.get("/", headers=CURL).get_data(as_text=True))

    def test_curl_gets_plain_text(self):
        self.letter(open_on="2026-11-10", body="Dòng một\nDòng hai " + "dài " * 40, sent_on="2026-09-01")
        self.letter(open_on="2031-11-15", name="Tên dài đúng bốn mươi ký tự cho vừa ô nhé")
        response = self.client.get("/hop-thu-thoi-gian", headers=CURL)
        self.assertEqual(response.mimetype, "text/plain")
        self.assertIn("User-Agent", response.headers.get("Vary", ""))
        text = response.get_data(as_text=True)
        self.assertIn("Hộp thư thời gian", text)
        self.assertIn("    Dòng một\n    Dòng hai", text)
        self.assertNotIn("\n\n\n", text)
        plain_text = re.sub(r"\x1b\[[0-9;]*m", "", text)
        self.assertTrue(all(len(line) <= 80 for line in plain_text.splitlines()))
        # Wget (hay curl gửi vào file) nhận chữ không màu.
        self.assertNotIn("\x1b", self.client.get("/hop-thu-thoi-gian", headers={"User-Agent": "Wget/1.21"})
                         .get_data(as_text=True))
        # curl không bị chuyển sang https (curl không tự đi theo).
        self.assertEqual(self.client.get("/hop-thu-thoi-gian", headers={**CURL, "CF-Visitor": '{"scheme":"http"}'})
                         .status_code, 200)

    def test_token_pages_are_not_counted_or_logged(self):
        token = self.letter()
        run_sql("DELETE FROM visits")
        site.app.test_client().get(f"/hop-thu-thoi-gian/thu/{token}", headers={"User-Agent": "Mozilla/5.0"})
        self.assertEqual(run_sql("SELECT COUNT(*) FROM visits WHERE path LIKE '/hop-thu-thoi-gian/thu/%'")[0][0], 0)

    def brief(self):
        db = sqlite3.connect(site.DB_PATH, isolation_level=None)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return viec_nen.compose_brief(db, now=datetime(2026, 11, 16, 7, 0, tzinfo=site.TIMEZONE))

    def test_morning_brief_line_on_opening_day(self):
        self.assertNotIn("Hộp thư thời gian", self.brief())
        self.letter(open_on="2026-11-16")
        self.letter(open_on="2026-11-16", private=1)
        self.letter(open_on="2026-11-17")
        self.letter(status="pending")
        text = self.brief()
        self.assertIn("Hộp thư thời gian: hôm nay mở 2 lá thư, trong đó 1 lá chỉ gửi riêng cho bạn. "
                      "Đọc ở https://hoangphucle.com/admin/hop-thu", text)
        self.assertIn("Hộp thư thời gian: 1 lá đang chờ bạn duyệt.", text)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("\u2014", text)
        with mock.patch.object(hop_thu, "brief_lines", side_effect=sqlite3.OperationalError("hỏng")):
            self.assertIn("Bản tin sáng", self.brief())

    def test_privacy_page_explains_the_letters(self):
        html = self.client.get("/rieng-tu").get_data(as_text=True)
        for text in ("Hộp thư thời gian", "không xin email", "kể cả thư riêng", "xoá tên và nội dung"):
            self.assertIn(text, html)


class SourceTests(unittest.TestCase):
    def test_no_long_dash_and_css_wired(self):
        for path in (ROOT / "hop_thu.py", ROOT / "templates" / "hop_thu.html", ROOT / "templates" / "hop_thu_thu.html",
                     ROOT / "templates" / "_hop_thu.html", ROOT / "templates" / "admin_hop_thu.html",
                     ROOT / "frontend" / "styles" / "pages" / "hop-thu.css"):
            with self.subTest(path=path.name):
                self.assertNotIn("\u2014", path.read_text(encoding="utf-8"))
        self.assertIn('@import "./pages/hop-thu.css";', (ROOT / "frontend" / "styles" / "index.css").read_text(encoding="utf-8"))

    def test_animation_only_without_reduced_motion(self):
        css = (ROOT / "frontend" / "styles" / "pages" / "hop-thu.css").read_text(encoding="utf-8")
        self.assertIn("@keyframes", css)
        start = css.index("@media (prefers-reduced-motion: no-preference)")
        # Mọi animation đều nằm trong khối chỉ chạy khi máy không xin giảm chuyển động.
        self.assertNotIn("animation", css[:start])
        self.assertIn('html:not([data-motion="reduce"])', css[start:])


if __name__ == "__main__":
    unittest.main()
