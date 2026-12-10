"""Kiểm thử các tính năng thêm ngày 10/11/2026: bài kiến thức, bài tự chấm, trò đoán, đoán cùng,
thư gửi tương lai, số người đang xem, nhật ký máy, cỗ máy thời gian và bản chữ cho curl."""
import json
import os
import random
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import ban_chu
import cham_bai
import hien_dien
import nhat_ky
import phan_tich
import tro_doan
from test_app import IP, SiteTestCase, run_sql, site, token_from
import co_phieu
import viec_nen

CURL = {"User-Agent": "curl/8.7.1", "Accept": "*/*"}
POST = """---
tieu_de: "{title}"
slug: {slug}
loai: {kind}
ngay: {day}
{extra}tom_tat: "Tóm tắt ngắn của bài."
the: [NHNN]
---
Đoạn mở đầu của bài.

## 1. Mục đầu

| Chỉ tiêu | Mức |
| --- | --- |
| Lãi suất | +4,50% |

- Một gạch đầu dòng có [link](/thi-truong).
"""


def rows_from(start, closes):
    """Lịch sử giá giả: mỗi ngày một phiên, bắt đầu từ start."""
    return [(start + timedelta(days=index), close, 1000.0) for index, close in enumerate(closes)]


class PostFiles(SiteTestCase):
    def setUp(self):
        super().setUp()
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patcher = mock.patch.dict(os.environ, {"PHAN_TICH_DIR": self.folder.name,
                                               "PHAN_TICH_ANH_DIR": str(Path(self.folder.name) / "anh")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, slug, kind="tuan", extra='so_lieu_den: "hết 5/11"\n', title="Bài thử"):
        text = POST.format(title=title, slug=slug, kind=kind, day=slug[:10], extra=extra)
        (Path(self.folder.name) / f"{slug}.md").write_text(text, encoding="utf-8")


class KnowledgePosts(PostFiles):
    def test_knowledge_post_needs_no_data_date(self):
        self.write("2026-11-10-swap-la-gi", kind="kien-thuc", extra="")
        post = phan_tich.find("2026-11-10-swap-la-gi")
        self.assertEqual((post["kind_name"], post["data_until"]), ("Kiến thức", ""))
        page = self.client.get("/phan-tich/2026-11-10-swap-la-gi").get_data(as_text=True)
        self.assertIn("Kiến thức", page)
        self.assertNotIn("Số liệu tính đến", page)
        listing = self.client.get("/phan-tich?loai=kien-thuc").get_data(as_text=True)
        self.assertIn("Bài thử", listing)

    def test_weekly_post_still_needs_data_date(self):
        self.write("2026-11-10-bai-tuan", extra="")
        self.assertIsNone(phan_tich.find("2026-11-10-bai-tuan"))

    def test_claim_field_is_checked(self):
        self.assertEqual(phan_tich.parse_claim("VNINDEX >= 1.750,5 den 2026-11-30"),
                         {"code": "VNINDEX", "op": ">=", "level": 1750.5, "due": date(2026, 11, 30)})
        self.assertIsNone(phan_tich.parse_claim("VNINDEX tang manh"))
        self.write("2026-11-10-sai", extra='so_lieu_den: "x"\nkiem_chung: "tang manh"\n')
        self.assertIsNone(phan_tich.find("2026-11-10-sai"))


class SelfScoring(PostFiles):
    def test_change_since_post_day(self):
        rows = rows_from(date(2026, 11, 5), [1700.0, 1710.0, 1727.1])
        moved = cham_bai.since(date(2026, 11, 6), rows)
        self.assertEqual((moved["base"], moved["now"], moved["change"], moved["sessions"]), ("1.710,00", "1.727,10", "+1,00%", 1))
        self.assertIsNone(cham_bai.since(date(2026, 11, 7), rows))  # Chưa có phiên nào sau ngày đăng.
        self.assertIsNone(cham_bai.since(date(2026, 11, 1), rows))  # Bài đăng trước khi có số.

    def test_claim_waits_then_is_judged(self):
        claim = phan_tich.parse_claim("VNINDEX >= 1720 den 2026-11-07")
        self.assertEqual(cham_bai.judge(claim, rows_from(date(2026, 11, 5), [1700.0, 1710.0]))["state"], "cho")
        self.assertEqual(cham_bai.judge(claim, rows_from(date(2026, 11, 5), [1700.0, 1710.0, 1727.0]))["state"], "dung")
        # Sau hạn giá có lên thì cũng không cứu được: chỉ tính phiên cuối cùng tính tới ngày hạn.
        self.assertEqual(cham_bai.judge(claim, rows_from(date(2026, 11, 5), [1700.0, 1710.0, 1715.0, 1800.0]))["state"], "sai")

    def test_post_page_shows_the_box(self):
        self.write("2026-11-06-bai-co-nhan-dinh", extra='so_lieu_den: "x"\nkiem_chung: "VNINDEX >= 1720 den 2026-11-07"\n')
        rows = rows_from(date(2026, 11, 5), [1700.0, 1710.0, 1727.0])
        with mock.patch.object(co_phieu, "history_soft", return_value=rows):
            page = self.client.get("/phan-tich/2026-11-06-bai-co-nhan-dinh").get_data(as_text=True)
        self.assertIn("Từ lúc đăng tới nay", page)
        self.assertIn("+0,99%", page)
        self.assertIn(">đúng<", page)

    def test_no_prices_no_box(self):
        self.write("2026-11-06-bai-thuong")
        page = self.client.get("/phan-tich/2026-11-06-bai-thuong").get_data(as_text=True)
        self.assertNotIn("Từ lúc đăng tới nay", page)


class GuessGame(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM game_days")
        closes = [100.0 + index for index in range(200)]  # Giá chỉ đi lên, nên đáp án luôn là "len".
        self.rows = rows_from(date(2025, 1, 1), closes)
        patcher = mock.patch.object(co_phieu, "history", return_value=self.rows)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_round_hides_the_code_and_prices(self):
        game = tro_doan.new_round(["VCB"], lambda code: self.rows, "khoa", random.Random(1))
        self.assertEqual(len(game["points"]), tro_doan.LOOK)
        self.assertEqual(game["points"][0], 100.0)
        self.assertIsNone(tro_doan.answer(game["token"].replace("VCB", "FPT"), "len", lambda code: self.rows, "khoa"))
        self.assertTrue(tro_doan.answer(game["token"], "len", lambda code: self.rows, "khoa")["right"])

    def test_play_through_the_site(self):
        headers = {"CF-Connecting-IP": IP}
        game = self.client.get("/tro-doan.json", headers=headers).get_json()
        self.assertNotIn("code", game)
        result = self.client.post("/tro-doan.json", data={"token": game["token"], "guess": "xuong"}, headers=headers).get_json()
        self.assertFalse(result["right"])
        self.assertEqual(result["totals"], {"plays": 1, "hits": 0, "rate": 0})
        self.assertEqual(len(result["after"]), tro_doan.AHEAD)
        bad = self.client.post("/tro-doan.json", data={"token": "VCB.2025-03-01." + "0" * 20, "guess": "len"}, headers=headers)
        self.assertEqual(bad.status_code, 400)
        self.assertNotIn("Set-Cookie", self.client.get("/tro-doan.json", headers=headers).headers)


class GuestForecasts(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM predictions")
        run_sql("DELETE FROM prediction_votes")
        due = (date.today() + timedelta(days=30)).isoformat()
        run_sql("INSERT INTO predictions (id, claim, confidence, due_on, created_at) VALUES (1, 'Câu mở', 70, ?, ?)",
                due, "2026-11-01T00:00:00+00:00")

    def vote(self, prob, ip=IP):
        token = self.token()
        return self.client.post("/du-doan/1/doan", data={"csrf_token": token, "prob": prob}, headers={"CF-Connecting-IP": ip})

    def test_one_vote_per_visitor_and_no_ip_stored(self):
        self.assertEqual(self.vote("30").status_code, 302)
        self.vote("90")  # Phiếu thứ hai của cùng một người không được tính.
        self.vote("50", ip="203.0.113.77")
        rows = run_sql("SELECT visitor, prob FROM prediction_votes ORDER BY prob")
        self.assertEqual([row[1] for row in rows], [30, 50])
        self.assertTrue(all(IP not in row[0] and len(row[0]) == 32 for row in rows))
        page = self.client.get("/du-doan", headers={"CF-Connecting-IP": IP}).get_data(as_text=True)
        self.assertIn("Bạn đã đoán 30%", page)

    def test_bad_numbers_are_refused(self):
        for prob in ("0", "100", "abc", ""):
            self.vote(prob)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM prediction_votes")[0][0], 0)

    def test_scores_compare_after_resolution(self):
        self.vote("40")
        run_sql("UPDATE predictions SET outcome = 1, resolved_at = '2026-11-09T00:00:00+00:00'")
        page = self.client.get("/du-doan", headers={"CF-Connecting-IP": IP}).get_data(as_text=True)
        self.assertIn("Mình đấu với khách", page)
        self.assertIn("0,09", page)  # Chủ trang: (0,7 - 1)^2
        self.assertIn("0,36", page)  # Khách: (0,4 - 1)^2
        self.assertEqual(self.vote("60").status_code, 302)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM prediction_votes")[0][0], 1)


class FutureLetters(SiteTestCase):
    def approve_all(self):
        run_sql("UPDATE messages SET status = 'approved'")

    def test_letter_stays_sealed_until_its_day(self):
        opens = (site.today_vn() + timedelta(days=12)).isoformat()
        self.assertEqual(self.post_entry(message="Thư cho năm sau", open_on=opens).status_code, 302)
        self.post_entry(name="Minh", message="Lời nhắn thường")
        self.approve_all()
        page = self.client.get("/so-luu-but").get_data(as_text=True)
        self.assertNotIn("Thư cho năm sau", page)
        self.assertIn("Lời nhắn thường", page)
        self.assertIn("Còn 1 lá thư chưa mở", page)
        self.assertIn("sau 12 ngày", page)
        self.assertNotIn("Thư cho năm sau", self.client.get("/").get_data(as_text=True))
        run_sql("UPDATE messages SET open_on = ? WHERE open_on != ''", site.today_vn().isoformat())
        page = self.client.get("/so-luu-but").get_data(as_text=True)
        self.assertIn("Thư cho năm sau", page)
        self.assertIn("thư gửi tương lai", page)

    def test_bad_open_day_is_refused(self):
        for value in (site.today_vn().isoformat(), "2020-01-01", "khong-phai-ngay", (site.today_vn() + timedelta(days=4000)).isoformat()):
            self.assertEqual(self.post_entry(message="Thử", open_on=value).status_code, 400)
        self.assertEqual(run_sql("SELECT COUNT(*) FROM messages")[0][0], 0)


class Presence(SiteTestCase):
    def setUp(self):
        super().setUp()
        hien_dien.reset()

    def test_counts_people_by_section_only(self):
        browser = {"User-Agent": "Mozilla/5.0 (Macintosh) Safari/605"}
        self.client.get("/hien-dien.json?o=/phan-tich/2026-11-06-bai", headers={**browser, "CF-Connecting-IP": IP})
        self.client.get("/hien-dien.json?o=/duong-dan-la/<script>", headers={**browser, "CF-Connecting-IP": "203.0.113.50"})
        data = self.client.get("/hien-dien.json?o=/", headers={**CURL, "CF-Connecting-IP": "203.0.113.51"}).get_json()
        self.assertEqual(data["count"], 2)  # curl là máy, không tính.
        self.assertEqual(sorted(data["pages"]), [["phân tích", 1], ["trang khác", 1]])
        self.assertNotIn("203.0.113", json.dumps(data))

    def test_visitors_expire(self):
        hien_dien.touch("a", "/", now=0)
        hien_dien.touch("b", "/thi-truong", now=40)
        self.assertEqual(hien_dien.snapshot(now=44)["count"], 2)
        self.assertEqual(hien_dien.snapshot(now=50), {"count": 1, "pages": [["thị trường", 1]]})


class MachineDiary(SiteTestCase):
    def setUp(self):
        super().setUp()
        for table in ("heartbeats", "page_views", "daily_log"):
            run_sql(f"DELETE FROM {table}")

    def test_naps_are_found(self):
        slots = [0, 1, 2, 6, 7]
        self.assertEqual(nhat_ky.find_naps(slots, 0, 8), [(15, 15)])
        self.assertEqual(nhat_ky.find_naps([0, 1, 3], 0, 4), [])  # Vắng một nhịp thì chưa tính là ngủ.

    def test_diary_sentences_come_from_data(self):
        found = {"expected": 288, "beats": 280, "naps": [(190, 25)], "views": 132, "top": ("/phan-tich", 40), "notes": 2}
        live = {"index": {"value": "1.712,34", "change": "+0,52%"}, "temp_min": 26.5, "temp_max": 33.0, "sky": "Mưa rào", "busy_max": 12}
        text = " ".join(nhat_ky.diary(found, live, [{"title": "Bài mới"}], False))
        for part in ("ngủ gật một lần (lúc 03:10, khoảng 25 phút)", "132 lượt xem", "/phan-tich (40 lượt)",
                     "VN-Index đóng cửa ở 1.712,34 (+0,52%)", "từ 26,5 đến 33,0 độ, mưa rào", "Bài mới", "thêm 2 lời nhắn"):
            self.assertIn(part, text)
        empty = {"expected": 0, "beats": 0, "naps": [], "views": 0, "top": None, "notes": 0}
        self.assertEqual(nhat_ky.diary(empty, {}, [], True), [])

    def test_pages_render_and_time_machine_has_limits(self):
        today = site.today_vn()
        yesterday = today - timedelta(days=1)
        run_sql("INSERT INTO page_views (day, path, views) VALUES (?, '/phan-tich', 7)", yesterday.isoformat())
        run_sql("INSERT INTO daily_log (day, data) VALUES (?, ?)", yesterday.isoformat(),
                json.dumps({"index": {"value": "1.700,00", "change": "-0,10%"}}))
        viec_nen.record_heartbeat(now=time.time() - 600)
        page = self.client.get("/nhat-ky-may").get_data(as_text=True)
        self.assertIn("Nhật ký của Mac Mini", page)
        self.assertIn("Có 7 lượt xem trang", page)
        day_page = self.client.get(f"/ngay/{yesterday.isoformat()}")
        self.assertEqual(day_page.status_code, 200)
        self.assertIn("1.700,00", day_page.get_data(as_text=True))
        tomorrow = (today + timedelta(days=1)).isoformat()
        for bad in (tomorrow, "2020-01-01", "hom-qua", yesterday.strftime("%Y-%-m-%-d") + "x"):
            self.assertEqual(self.client.get(f"/ngay/{bad}").status_code, 404)

    def test_live_numbers_are_merged(self):
        import sqlite3
        db = sqlite3.connect(site.DB_PATH)
        day = date(2026, 11, 10)
        quote = {"date": "10/11/2026", "value": "1.720,00", "change": "+0,30%"}
        nhat_ky.record_live(db, day, quote, {"live": True, "temp_c": 30.0, "desc": "Ít mây"}, {"busy": 5, "disk": 40})
        data = nhat_ky.record_live(db, day, {**quote, "date": "07/11/2026"}, {"live": True, "temp_c": 27.0, "desc": "Mưa nhỏ"}, {"busy": 3, "disk": 40})
        db.commit()
        db.close()
        self.assertEqual((data["temp_min"], data["temp_max"], data["busy_max"], data["index"]["value"]), (27.0, 30.0, 5, "1.720,00"))


class TerminalPages(PostFiles):
    def test_post_reads_in_a_terminal(self):
        self.write("2026-11-06-bai-cho-curl", title="Bài \x1b[31mcho curl")
        text = self.client.get("/phan-tich/2026-11-06-bai-cho-curl", headers=CURL)
        self.assertEqual(text.mimetype, "text/plain")
        body = text.get_data(as_text=True)
        self.assertIn("Bài [31mcho curl", body)  # Ký tự điều khiển trong tiêu đề bị bỏ, chỉ còn chữ.
        self.assertIn("\x1b[32m", body)  # Màu do chính trang thêm.
        self.assertIn("Lãi suất", body)
        self.assertIn("link (https://hoangphucle.com/thi-truong)", body)
        plain = self.client.get("/phan-tich/2026-11-06-bai-cho-curl", headers={"User-Agent": "Wget/1.21", "Accept": "*/*"})
        self.assertNotIn("\x1b", plain.get_data(as_text=True))
        listing = self.client.get("/phan-tich", headers=CURL).get_data(as_text=True)
        self.assertIn("curl hoangphucle.com/phan-tich/2026-11-06-bai-cho-curl", listing)

    def test_browsers_still_get_html(self):
        self.write("2026-11-06-bai-cho-curl")
        page = self.client.get("/phan-tich/2026-11-06-bai-cho-curl", headers={"User-Agent": "Mozilla/5.0"})
        self.assertEqual(page.mimetype, "text/html")

    def test_market_and_diary_and_home_hint(self):
        for path, word in (("/thi-truong", "Thị trường"), ("/nhat-ky-may", "Nhật ký của Mac Mini")):
            reply = self.client.get(path, headers=CURL)
            self.assertEqual(reply.mimetype, "text/plain")
            self.assertIn(word, reply.get_data(as_text=True))
            self.assertIn("User-Agent", reply.headers.get("Vary", ""))
        self.assertIn("curl hoangphucle.com/thi-truong", self.client.get("/", headers=CURL).get_data(as_text=True))

    def test_table_columns_line_up(self):
        lines = ban_chu.table([["Mã", "Giá"], ["VCB", "61,50"], ["FPT", "118,20"]])
        self.assertEqual(lines, ["Mã      Giá", "VCB   61,50", "FPT  118,20"])


if __name__ == "__main__":
    unittest.main()
