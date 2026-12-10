"""Thị trường phản ứng với sự kiện (/lich/phan-ung, phan_ung.py). Chuỗi giá giả, không gọi mạng."""
import math
import os
import re
import unittest
from datetime import date, timedelta
from unittest import mock

import co_phieu
import lich
import phan_ung
import phan_ung_su_kien as su_kien
from test_app import SiteTestCase, patch_site, run_sql, site

TODAY = date(2026, 11, 16)


def sessions(start, count, price=lambda index: 100.0, end=None):
    """count phiên giả (hay tới ngày end) từ ngày start, bỏ thứ Bảy, Chủ nhật. price(i) là giá đóng cửa phiên thứ i."""
    rows, day = [], start
    while (len(rows) < count) if end is None else (day <= end):
        if day.weekday() < 5:
            rows.append((day, price(len(rows)), 1000.0))
        day += timedelta(days=1)
    return rows


def wavy(index):
    """Giá lên xuống đều đặn quanh xu hướng tăng nhẹ, để mọi khoảng đều khác nhau."""
    return 1000 * (1.0004 ** index) * (1 + 0.02 * math.sin(index / 3))


def market():
    # Tới 13/11/2026, trước hôm nay, vì co_phieu.parse_history bỏ cả chuỗi nếu có ngày ở tương lai.
    rows = sessions(date(2017, 8, 24), 0, wavy, end=date(2026, 11, 13))
    return {"VNINDEX": rows, "VN30": [(day, close * 1.05, volume) for day, close, volume in rows]}


class EventListTests(unittest.TestCase):
    def test_fomc_list_is_sorted_and_checked(self):
        days = [day for day, _ in su_kien.FOMC]
        self.assertEqual(days, sorted(days))
        self.assertEqual(len(days), len(set(days)))
        self.assertEqual(days[0], "2017-09-20")
        self.assertEqual(len(days), 75)  # 73 kỳ theo lịch và 2 kỳ bất thường tháng 3/2020.
        self.assertLessEqual(su_kien.BAT_THUONG, set(days))
        changes = dict(su_kien.FOMC)
        # Đối chiếu vài mốc với bảng thay đổi lãi suất của Fed (openmarket.htm).
        self.assertEqual(changes["2020-03-15"], -100)
        self.assertEqual(changes["2022-06-15"], 75)
        self.assertEqual(changes["2024-09-18"], -50)
        self.assertEqual(changes["2026-09-16"], 25)
        self.assertEqual(changes["2026-10-28"], 0)
        self.assertEqual(sum(1 for change in changes.values() if change > 0), 17)
        self.assertEqual(sum(1 for change in changes.values() if change < 0), 11)
        for day in days:
            if day != "2020-03-15":  # Kỳ bất thường duy nhất rơi vào Chủ nhật.
                self.assertLess(date.fromisoformat(day).weekday(), 5, day)

    def test_cpi_list_follows_the_release_rules(self):
        months = [month for month, _, _ in su_kien.CPI]
        self.assertEqual(months, sorted(months))
        self.assertEqual((months[0], months[-1], len(months)), ("2019-11", "2026-10", 84))
        for month, posted, clock in su_kien.CPI:
            year, number = map(int, month.split("-"))
            day = date.fromisoformat(posted)
            self.assertRegex(clock, r"^\d{2}:\d{2}$")
            if posted >= "2026-05-01":
                self.assertEqual(day.day, 3, month)  # Nghị định 13/2026: ngày 03 tháng sau.
            elif "2024-09-01" <= posted < "2026-05-01":
                self.assertIn(day.day, (4, 5, 6), month)  # Nghị định 62/2024: ngày 06 tháng sau, có lần sớm hơn.
            else:
                # Trước 8/2024: ngày 29 của tháng báo cáo (tháng 2 là ngày cuối tháng), có lần sớm hơn vài ngày.
                self.assertEqual((day.year, day.month), (year, number), month)
                self.assertGreaterEqual(day.day, 27, month)

    def test_events_have_vietnamese_labels(self):
        fomc = phan_ung.fomc_events()
        self.assertEqual(fomc[2]["detail"], "Tăng 0,25 điểm %")
        self.assertEqual(fomc[0]["detail"], "Giữ nguyên lãi suất")
        self.assertTrue(all(event["after"] for event in fomc))
        cut = next(event for event in fomc if event["key"] == "2020-03-15")
        self.assertEqual((cut["outcome"], cut["unscheduled"], cut["detail"]), ("giam", True, "Giảm 1,00 điểm %"))
        cpi = {event["key"]: event for event in phan_ung.cpi_events()}
        self.assertEqual(cpi["2026-10"]["label"], "CPI tháng 10/2026")
        self.assertEqual(cpi["2026-10"]["detail"], "Đăng 03/11/2026 lúc 9 giờ 00")
        self.assertFalse(cpi["2026-10"]["after"])
        self.assertTrue(cpi["2025-12"]["after"])  # Đăng 14:59, sau giờ khớp lệnh liên tục.
        self.assertFalse(cpi["2023-02"]["after"])  # 14:12, còn trong giờ khớp lệnh.


class MathTests(unittest.TestCase):
    def test_day_zero(self):
        days = [date(2026, 10, 27), date(2026, 10, 28), date(2026, 10, 29), date(2026, 10, 30), date(2026, 11, 2)]
        # Fed công bố 28/10 giờ Mỹ: phiên 0 ở Việt Nam là 29/10.
        self.assertEqual(phan_ung.day0_index(days, date(2026, 10, 28), True), 2)
        # CPI đăng sáng 28/10: phiên 0 là chính 28/10. Đăng Thứ Bảy 31/10: phiên 0 là Thứ Hai 2/11.
        self.assertEqual(phan_ung.day0_index(days, date(2026, 10, 28), False), 1)
        self.assertEqual(phan_ung.day0_index(days, date(2026, 10, 31), False), 4)
        self.assertIsNone(phan_ung.day0_index(days, date(2026, 11, 2), True))

    def test_path_is_relative_to_day_minus_one(self):
        closes = [100, 101, 102, 103, 104, 100, 110, 99, 100, 105, 120, 90]
        path = phan_ung.event_path(closes, 6)
        self.assertEqual(len(path), 11)
        self.assertAlmostEqual(path[phan_ung.DAYS.index(-1)], 0)
        self.assertAlmostEqual(path[phan_ung.DAYS.index(0)], 0.10)
        self.assertAlmostEqual(path[phan_ung.DAYS.index(-5)], 0.01)
        self.assertAlmostEqual(phan_ung.at(path, 5), -0.10)
        self.assertIsNone(phan_ung.event_path(closes, 4))  # Thiếu phiên -5.
        partial = phan_ung.event_path(closes, 8)
        self.assertIsNone(partial[-1])
        self.assertAlmostEqual(partial[phan_ung.DAYS.index(3)], 90 / 99 - 1)

    def test_percentile_and_window_stats(self):
        self.assertEqual(phan_ung.percentile([4, 1, 3, 2], 0.5), 2.5)
        self.assertAlmostEqual(phan_ung.percentile([1, 2, 3, 4, 5], 0.25), 2.0)
        self.assertAlmostEqual(phan_ung.percentile([10, 20], 0.75), 17.5)
        self.assertIsNone(phan_ung.percentile([], 0.5))
        stats = phan_ung.window_stats([0.02, -0.01, 0.03, 0.0])
        self.assertEqual((stats["n"], stats["ups"]), (4, 2))
        self.assertAlmostEqual(stats["mean"], 0.01)
        self.assertAlmostEqual(stats["hit"], 0.5)
        self.assertAlmostEqual(stats["median"], 0.01)
        self.assertIsNone(phan_ung.window_stats([]))

    def test_compare_gives_rough_t(self):
        event = phan_ung.window_stats([0.01, 0.03, 0.02, 0.04])
        result = phan_ung.compare(event, {"mean": 0.005})
        self.assertAlmostEqual(result["diff"], 0.02)
        self.assertAlmostEqual(result["t"], 0.02 / (event["sd"] / 2))
        flat = phan_ung.window_stats([0.01, 0.01])
        self.assertIsNone(phan_ung.compare(flat, {"mean": 0})["t"])

    def test_study_on_a_known_jump(self):
        # Giá đứng yên, riêng ngày có tin thì nhảy 1%, 2%, 3% rồi giữ: trung bình phiên 0 đến +5 đúng 2%.
        rows = sessions(date(2026, 1, 5), 80)
        days = [row[0] for row in rows]
        closes = [100.0] * len(rows)
        events = []
        for start, jump in ((10, 0.01), (30, 0.02), (50, 0.03)):
            for index in range(start, len(closes)):
                closes[index] *= 1 + jump
            events.append({"kind": "cpi", "key": str(start), "when": days[start], "after": False, "change": None,
                           "outcome": "", "unscheduled": False, "label": "x", "detail": ""})
        rows = [(day, close, 0) for day, close in zip(days, closes)]
        result = phan_ung.study(rows, events)
        self.assertEqual(result["n"], 3)
        self.assertAlmostEqual(result["r5"]["mean"], 0.02)
        self.assertAlmostEqual(result["r0"]["mean"], 0.02)
        self.assertEqual(result["r5"]["ups"], 3)
        self.assertAlmostEqual(result["mean"][phan_ung.DAYS.index(-2)], 0)
        self.assertAlmostEqual(result["p75"][-1], 0.025)
        self.assertAlmostEqual(result["p25"][-1], 0.015)
        # Mọi phiên: mỗi bước nhảy nằm trong 6 khoảng (phiên 0 đến +5), trên 70 khoảng có thể.
        normal = 6 * (0.01 + 0.02 + 0.03) / len(range(5, 75))
        self.assertAlmostEqual(result["normal"]["r5"]["mean"], normal)
        self.assertAlmostEqual(result["vs5"]["diff"], 0.02 - normal)
        self.assertAlmostEqual(result["vs5"]["t"], (0.02 - normal) / (0.01 / math.sqrt(3)))

    def test_events_too_early_or_too_late_are_skipped_or_partial(self):
        rows = sessions(date(2026, 1, 5), 30, lambda index: 100 + index)
        days = [row[0] for row in rows]

        def event(day, after=False):
            return {"kind": "cpi", "key": str(day), "when": day, "after": after, "change": None, "outcome": "",
                    "unscheduled": False, "label": "x", "detail": ""}

        result = phan_ung.study(rows, [event(days[2]), event(days[10]), event(days[27]), event(days[-1], True)])
        self.assertEqual([item["day0"] for item in result["events"]], [days[10], days[27]])
        self.assertEqual(result["n"], 1)
        self.assertFalse(result["events"][1]["complete"])
        self.assertIsNone(result["events"][1]["r5"])


class AnalyseTests(unittest.TestCase):
    def test_analyse_and_view_on_synthetic_market(self):
        data = phan_ung.analyse(market())
        fomc = data["fomc"]["VNINDEX"]
        self.assertEqual(fomc["n"], 73)  # Kỳ bất thường không vào trung bình.
        self.assertEqual(sum(1 for item in fomc["all"] if item["unscheduled"]), 2)
        self.assertEqual([group["key"] for group in fomc["split"]], ["tang", "giu", "giam"])
        self.assertEqual(sum(group["r5"]["n"] for group in fomc["split"]), 73)
        self.assertEqual([group["r5"]["n"] for group in fomc["split"]], [17, 47, 9])
        self.assertEqual(data["cpi"]["VNINDEX"]["n"], 84)
        self.assertIn("VN30", data["cpi"])
        # Phiên 0 của kỳ Fed 28/10/2026 (Thứ Tư) là Thứ Năm 29/10/2026.
        last = fomc["all"][-1]
        self.assertEqual((last["key"], last["day0"]), ("2026-10-28", date(2026, 10, 29)))
        # CPI tháng 3/2026 đăng Thứ Bảy 4/4/2026: phiên 0 là Thứ Hai 6/4 (chuỗi giả không có ngày lễ).
        cpi = {item["key"]: item for item in data["cpi"]["VNINDEX"]["all"]}
        self.assertEqual(cpi["2026-03"]["day0"], date(2026, 4, 6))
        self.assertEqual(cpi["2025-12"]["day0"], date(2026, 1, 6))

        page = phan_ung.view(data)
        self.assertEqual([section["key"] for section in page["sections"]], ["fomc", "cpi"])
        fomc_view = page["sections"][0]
        self.assertRegex(page["notes"]["fomc"],
                         r"^Các lần Fed họp trước, 5 phiên sau đó VN-Index trung bình [+−]?\d+,\d% "
                         r"\(tăng \d+/73 lần\)\.$")
        self.assertEqual(len(fomc_view["recent"]), 10)
        self.assertEqual(fomc_view["recent"][0]["label"], "28/10/2026")
        self.assertEqual(fomc_view["stats"]["heads"], ["VN-Index", "VN30"])
        self.assertEqual(len(fomc_view["paths"]), 11)
        self.assertEqual(len(fomc_view["unscheduled"]), 2)
        svg = str(fomc_view["chart"])
        self.assertEqual(svg.count("<svg"), 2)  # Bản rộng và bản hẹp.
        for part in ('class="pu-dai"', 'class="pu-tb"', 'class="pu-goc"', 'class="pu-thuong"', ">−5<", ">+5<",
                     "<title", "<desc"):
            self.assertIn(part, svg)
        self.assertNotIn("style=", svg)
        self.assertNotIn("\u2014", repr(page))
        lines = phan_ung.text_lines(page)
        self.assertIn("Phiên 0 đến +5", "\n".join(lines))
        self.assertEqual(phan_ung.text_lines(None)[-1], "Chưa lấy được giá VN-Index từ VNDirect. Thử lại sau ít phút.")

    def test_formatting(self):
        self.assertEqual(phan_ung.pct(0.0123), "+1,2%")
        self.assertEqual(phan_ung.pct(-0.0123, 2), "−1,23%")
        self.assertEqual(phan_ung.pct(-0.0004), "0,0%")
        self.assertEqual(phan_ung.pct(None), "")
        self.assertEqual(phan_ung.day_label(-3), "−3")
        self.assertEqual(phan_ung.day_label(0), "0")
        self.assertEqual(phan_ung.direction(0.01), "pu-tang")
        self.assertEqual(phan_ung.direction(-0.01), "pu-giam")
        self.assertEqual(phan_ung.direction(0.0001), "")
        self.assertEqual(phan_ung.note("fomc", {}), "")


class LoadTests(unittest.TestCase):
    def setUp(self):
        phan_ung.reset()
        self.addCleanup(phan_ung.reset)
        with co_phieu._lock:
            co_phieu._spent.clear()

    def test_no_network_when_market_is_off(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "0"}), \
                mock.patch.object(co_phieu, "_get_json", side_effect=AssertionError("không được gọi mạng")):
            self.assertIsNone(phan_ung.load(TODAY))
            self.assertIsNone(phan_ung.load(TODAY, wait=False))

    def fake_json(self, url):
        code = re.search(r"symbol=(\w+)", url).group(1)
        rows = market()[code]
        stamps = [int(site.datetime(day.year, day.month, day.day, tzinfo=site.timezone.utc).timestamp()) for day, _, _ in rows]
        return {"s": "ok", "t": stamps, "c": [close for _, close, _ in rows], "v": [0] * len(rows)}

    def test_fetch_once_per_day_from_2017(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "1"}), \
                mock.patch.object(co_phieu, "_get_json", side_effect=self.fake_json) as fetch:
            first = phan_ung.load(TODAY)
            second = phan_ung.load(TODAY)
        self.assertEqual(fetch.call_count, 2)  # VN-Index và VN30, một lần cho cả ngày.
        url = fetch.call_args_list[0].args[0]
        self.assertTrue(url.startswith("https://dchart-api.vndirect.com.vn/dchart/history?symbol=VNINDEX&resolution=D"))
        self.assertIn("from=1483228800&", url)  # 1/1/2017.
        self.assertIs(first, second)
        self.assertEqual(first["sections"][0]["n"], 73)

    def test_failure_keeps_old_numbers_and_waits_before_retry(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "1"}):
            with mock.patch.object(co_phieu, "_get_json", side_effect=OSError("mạng lỗi")) as fetch, \
                    self.assertLogs("site.phan_ung", "WARNING"):
                self.assertIsNone(phan_ung.load(TODAY))
                self.assertIsNone(phan_ung.load(TODAY))
            self.assertEqual(fetch.call_count, 1)  # Lỗi thì chờ FAIL_RETRY rồi mới thử lại.
            phan_ung.reset()
            with mock.patch.object(co_phieu, "_get_json", side_effect=self.fake_json):
                page = phan_ung.load(TODAY)
            # Sang ngày mới: trả số cũ ngay, lấy lại ở nền.
            with mock.patch.object(co_phieu, "_get_json", side_effect=OSError("mạng lỗi")), \
                    mock.patch.object(phan_ung.threading, "Thread") as thread:
                self.assertIs(phan_ung.load(TODAY + timedelta(days=1), wait=False), page)
            thread.assert_called_once()

    def test_soft_load_never_waits(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "1"}), \
                mock.patch.object(phan_ung.threading, "Thread") as thread, \
                mock.patch.object(co_phieu, "_get_json", side_effect=AssertionError("không được gọi ngay")):
            self.assertIsNone(phan_ung.load(TODAY, wait=False))
        thread.assert_called_once()


class PageTests(SiteTestCase):
    def setUp(self):
        super().setUp()
        phan_ung.reset()
        self.addCleanup(phan_ung.reset)
        self.page = phan_ung.view(phan_ung.analyse(market()))
        for patcher in (patch_site("today_vn", return_value=TODAY),
                        mock.patch.object(lich, "corporate", return_value=[])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_page_without_inline_code_or_long_dash(self):
        with mock.patch.object(phan_ung, "load", return_value=self.page):
            response = self.client.get("/lich/phan-ung")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for text in ("Thị trường phản ứng với sự kiện", 'id="fomc"', 'id="cpi"', "Theo quyết định của Fed",
                     "Fed tăng lãi suất", "10 lần gần nhất", "28/10/2026", "CPI tháng 10/2026", "t thô",
                     "không phải lời khuyên đầu tư", 'class="pu-svg pu-rong"', "USD/VND",
                     'href="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"', 'href="/lich"'):
            self.assertIn(text, html)
        self.assertNotIn("style=", html)
        self.assertIsNone(re.search(r"<script[^>]*>[^<]+</script>", html))
        self.assertNotIn("\u2014", html)

    def test_missing_prices_are_said_plainly(self):
        with mock.patch.object(phan_ung, "load", return_value=None):
            html = self.client.get("/lich/phan-ung").get_data(as_text=True)
        self.assertIn("Chưa lấy được giá VN-Index từ VNDirect", html)
        self.assertIn("Cách tính", html)

    def test_text_version_for_curl(self):
        with mock.patch.object(phan_ung, "load", return_value=self.page):
            response = self.client.get("/lich/phan-ung", headers={"User-Agent": "curl/8.7.1", "Accept": "*/*"})
        self.assertTrue(response.content_type.startswith("text/plain"))
        self.assertIn("Các lần Fed họp trước, 5 phiên sau đó", response.get_data(as_text=True))

    def test_calendar_shows_the_sentence_next_to_fed_and_cpi(self):
        run_sql("DELETE FROM macro_events")
        run_sql("INSERT INTO macro_events (starts_on, ends_on, title, note, source, link, created_at) VALUES "
                "('2026-12-08', '2026-12-09', 'Fed họp chính sách tiền tệ (FOMC)', '', 'Fed', '', 'x'), "
                "('2026-12-03', '', 'Cục Thống kê công bố CPI tháng 11/2026', '', 'Cục Thống kê', '', 'x'), "
                "('2026-12-10', '', 'Hội nghị khác', '', '', '', 'x')")
        with mock.patch.object(phan_ung, "load", return_value=self.page) as load:
            html = self.client.get("/lich").get_data(as_text=True)
        self.assertEqual(load.call_args.kwargs, {"wait": False})  # Trang Lịch không bao giờ chờ lấy giá.
        self.assertEqual(html.count('class="lich-phan-ung"'), 2)
        self.assertIn(f'href="/lich/phan-ung#fomc">{self.page["notes"]["fomc"]}</a>', html)
        self.assertIn('href="/lich/phan-ung#cpi">Các lần công bố CPI trước', html)
        self.assertIn('href="/lich/phan-ung">Thị trường phản ứng với sự kiện</a>', html)
        with mock.patch.object(phan_ung, "load", return_value=None):
            html = self.client.get("/lich").get_data(as_text=True)
        self.assertNotIn('class="lich-phan-ung"', html)
        self.assertIn("Fed họp chính sách tiền tệ (FOMC)", html)

    def test_listed_in_sitemap_pages_and_macro(self):
        with mock.patch.object(phan_ung, "load", return_value=None):
            self.assertIn("https://hoangphucle.com/lich/phan-ung<", self.client.get("/sitemap.xml").get_data(as_text=True))
            self.assertIn('href="/lich/phan-ung"', self.client.get("/trang").get_data(as_text=True))
            self.assertIn('href="/lich/phan-ung"', self.client.get("/vi-mo").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
