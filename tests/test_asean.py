"""Kiểm thử trang Việt Nam và ASEAN (/vi-mo/asean): đọc số IMF và Ngân hàng Thế giới, đánh dấu năm dự báo,
xếp hạng, thiếu số, lấy lại theo hạn tuần, và trang.

Fixture trong tests/fixtures là câu trả lời thật của hai API (16/11/2026): IMF (SDMX-ML 2.1, lạm phát của bảy nước)
chỉ cắt ngắn các ghi chú dài; Ngân hàng Thế giới (xuất khẩu % GDP) bớt bớt năm.
"""
import json
import os
import re
import sqlite3
import ssl
import unittest
from pathlib import Path
from unittest import mock

import asean
from test_app import SiteTestCase, run_sql

FIXTURES = Path(__file__).resolve().parent / "fixtures"
IMF_BODY = (FIXTURES / "asean_imf_inflation.xml").read_text(encoding="utf-8")
WB_BODY = (FIXTURES / "asean_wb_exports.json").read_text(encoding="utf-8")
LONG_DASH = chr(0x2014)
ALL = {"VNM", "THA", "IDN", "MYS", "PHL", "SGP", "CHN"}


def series(values, actual_until):
    return {"values": {str(year): value for year, value in values.items()}, "actual_until": actual_until}


def growth_data():
    """Tăng trưởng GDP giả, đủ bảy nước. Philippines mới có số thật tới 2024; Malaysia thiếu năm 2025."""
    years = range(2010, 2032)
    countries = {
        "VNM": series({year: 6.0 + (year % 3) for year in years}, 2025),
        "THA": series({year: 2.5 for year in years}, 2025),
        "IDN": series({year: 5.0 for year in years}, 2025),
        "MYS": series({year: 4.5 for year in years if year != 2025}, 2025),
        "PHL": series({year: 5.5 + (year == 2025) * 4 for year in years}, 2024),
        "SGP": series({year: 3.0 for year in years}, 2025),
        "CHN": series({year: 9.9 for year in years}, 2025),
    }
    return {"countries": countries, "published": "2026-10-13", "checked": "2026-11-16"}


def income_data():
    """GDP đầu người: Singapore lớn hơn hẳn, phải bị để ra ngoài biểu đồ."""
    years = range(2010, 2032)
    countries = {code: series({year: base + (year - 2010) * 500 for year in years}, 2025)
                 for code, base in (("VNM", 6000), ("THA", 13000), ("IDN", 7000), ("MYS", 19000), ("PHL", 5000),
                                    ("CHN", 8000), ("SGP", 70000))}
    return {"countries": countries, "published": "2026-10-13", "checked": "2026-11-16"}


def store(db_run, name, data, fetched_at=1.0):
    db_run("INSERT INTO asean_data (name, data, fetched_at, tried_at) VALUES (?, ?, ?, ?) "
           "ON CONFLICT (name) DO UPDATE SET data = excluded.data", name, json.dumps(data), fetched_at, fetched_at)


class ImfParser(unittest.TestCase):
    def test_real_response(self):
        found = asean.parse_imf(IMF_BODY, "PCPIPCH")
        self.assertEqual(found["published"], "2026-10-13")  # PUBLICATION_DATE của bộ WEO.
        self.assertEqual(set(found["countries"]), ALL)
        vietnam = found["countries"]["VNM"]
        self.assertEqual(vietnam["actual_until"], 2025)  # LATEST_ACTUAL_ANNUAL_DATA trong thẻ Group của Việt Nam.
        self.assertEqual((min(vietnam["values"]), max(vietnam["values"])), ("2010", "2031"))
        self.assertAlmostEqual(vietnam["values"]["2010"], 10.5242, places=3)
        self.assertAlmostEqual(vietnam["values"]["2025"], 3.3101, places=3)
        self.assertAlmostEqual(found["countries"]["THA"]["values"]["2025"], -0.1336, places=3)

    def test_each_country_has_its_own_last_actual_year(self):
        body = re.sub(r'(COUNTRY="PHL"[^>]*LATEST_ACTUAL_ANNUAL_DATA=")2025"', r'\g<1>2024"', IMF_BODY)
        self.assertNotEqual(body, IMF_BODY)
        found = asean.parse_imf(body, "PCPIPCH")
        self.assertEqual(found["countries"]["PHL"]["actual_until"], 2024)
        self.assertEqual(found["countries"]["VNM"]["actual_until"], 2025)

    def test_bad_cells_are_dropped(self):
        body = IMF_BODY.replace('TIME_PERIOD="2011" OBS_VALUE="', 'TIME_PERIOD="2011" OBS_VALUE="NaN', 1)
        body = re.sub(r'(TIME_PERIOD="2012" OBS_VALUE=")[^"]*"', r'\g<1>99999"', body, count=1)  # Vô lý: bỏ.
        body = re.sub(r'<Obs TIME_PERIOD="2013" OBS_VALUE="[^"]*"/>', '<Obs TIME_PERIOD="2013"/>', body, count=1)
        body = body.replace('TIME_PERIOD="2014"', 'TIME_PERIOD="nam"', 1)
        found = asean.parse_imf(body, "PCPIPCH")
        first = next(iter(found["countries"].values()))["values"]
        for year in ("2011", "2012", "2013", "2014"):
            self.assertNotIn(year, first)
        self.assertIn("2015", first)

    def test_missing_latest_actual_falls_back_to_edition_year(self):
        body = re.sub(r'<Group [^>]*GROUP_COUNTRY__INDICATOR[^>]*/>', "", IMF_BODY)
        self.assertNotIn("LATEST_ACTUAL_ANNUAL_DATA", body)
        self.assertIsNone(asean.parse_imf(body, "PCPIPCH")["countries"]["VNM"]["actual_until"])
        with mock.patch.object(asean, "_get", return_value=body):
            found, complete = asean.fetch_imf(asean.BY_CODE["PCPIPCH"], pause=0)
        self.assertTrue(complete)
        self.assertEqual(found["countries"]["VNM"]["actual_until"], 2025)  # WEO tháng 10/2026: số thật tới 2025.

    def test_broken_answers_give_none(self):
        error = json.dumps({"status": 500, "code": 50000, "message": "Internal Server Error"})
        bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
        for body in ("", "<HTML><TITLE>Access Denied</TITLE></HTML>", error, "<a><b></a>", bomb, None,
                     "<message:StructureSpecificData xmlns:message='m'/>"):
            self.assertIsNone(asean.parse_imf(body, "PCPIPCH"), body)
        self.assertIsNone(asean.parse_imf(IMF_BODY, "NGDP_RPCH"))  # Hỏi tăng trưởng mà API trả lạm phát.
        other = IMF_BODY.replace('COUNTRY="VNM"', 'COUNTRY="USA"')
        self.assertNotIn("VNM", asean.parse_imf(other, "PCPIPCH")["countries"])  # Nước lạ thì bỏ.


class WorldBankParser(unittest.TestCase):
    def test_real_response(self):
        found = asean.parse_wb(WB_BODY, "NE.EXP.GNFS.ZS")
        self.assertEqual(found["published"], "2026-11-11")
        self.assertEqual(set(found["countries"]), ALL)
        vietnam = found["countries"]["VNM"]
        self.assertEqual(vietnam["actual_until"], 2025)  # Ngân hàng Thế giới không có dự báo: năm cuối có số.
        self.assertAlmostEqual(vietnam["values"]["2025"], 98.2444, places=3)

    def test_nulls_other_countries_and_errors(self):
        data = json.loads(WB_BODY)
        rows = data[1]
        for row in rows:
            if row["countryiso3code"] == "VNM" and row["date"] == "2025":
                row["value"] = None
        rows.append(dict(rows[0], countryiso3code="WLD", value=29.0))
        rows.append(dict(rows[0], indicator={"id": "KHAC"}, value=1.0))
        found = asean.parse_wb(json.dumps(data), "NE.EXP.GNFS.ZS")
        self.assertNotIn("WLD", found["countries"])
        self.assertEqual(found["countries"]["VNM"]["actual_until"], 2024)  # Năm 2025 trống thì năm cuối là 2024.
        self.assertAlmostEqual(found["countries"]["CHN"]["values"]["2025"], 21.0712, places=3)
        error = json.dumps([{"message": [{"id": "120", "key": "Invalid value"}]}])
        for body in (error, "", "[{}, null]", json.dumps([data[0], []])):
            self.assertIsNone(asean.parse_wb(body, "NE.EXP.GNFS.ZS"), body)


class Fetching(unittest.TestCase):
    def test_imf_one_request_for_all_countries_and_retries(self):
        answers = [TimeoutError(), "<html>Lỗi</html>", IMF_BODY]
        with mock.patch.object(asean, "_get", side_effect=answers) as get:
            found, complete = asean.fetch_imf(asean.BY_CODE["PCPIPCH"], pause=0)
        self.assertEqual(get.call_count, 3)
        self.assertIn("/data/IMF.RES,WEO,~/VNM+THA+IDN+MYS+PHL+SGP+CHN.PCPIPCH.A?startPeriod=2010",
                      get.call_args.args[0])
        self.assertTrue(complete)
        self.assertEqual(set(found["countries"]), ALL)

    def test_imf_failure_keeps_nothing_new(self):
        with mock.patch.object(asean, "_get", side_effect=TimeoutError) as get, \
                self.assertLogs("site.asean", "WARNING") as logs:
            self.assertEqual(asean.fetch_imf(asean.BY_CODE["PCPIPCH"], pause=0), (None, False))
        self.assertEqual(get.call_count, asean.IMF_ATTEMPTS)
        self.assertIn("TimeoutError", logs.output[0])

    def test_missing_country_keeps_old_numbers(self):
        body = re.sub(r'<Series COUNTRY="SGP".*?</Series>', "", IMF_BODY, flags=re.S)
        previous = {"countries": {"SGP": series({2024: 2.4}, 2024)}}
        with mock.patch.object(asean, "_get", return_value=body):
            found, _ = asean.fetch_imf(asean.BY_CODE["PCPIPCH"], previous, pause=0)
        self.assertEqual(found["countries"]["SGP"], previous["countries"]["SGP"])

    def test_world_bank_asks_once_and_fills_gaps_from_old_data(self):
        data = json.loads(WB_BODY)
        data[1] = [row for row in data[1] if row["countryiso3code"] != "SGP"]
        previous = {"countries": {"SGP": series({2024: 174.7}, 2024)}}
        with mock.patch.object(asean, "_get", return_value=json.dumps(data)) as get:
            found, complete = asean.fetch_wb(asean.BY_CODE["NE.EXP.GNFS.ZS"], previous)
        self.assertEqual(get.call_count, 1)
        self.assertIn("VNM;THA;IDN;MYS;PHL;SGP;CHN/indicator/NE.EXP.GNFS.ZS", get.call_args.args[0])
        self.assertTrue(complete)
        self.assertEqual(found["countries"]["SGP"], previous["countries"]["SGP"])

    def test_tls_still_verifies(self):
        context = asean.tls()
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)


class Refresh(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(asean.SCHEMA)
        patcher = mock.patch.dict(os.environ, {"MARKET_ENABLED": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.calls = []
        self.complete = True
        self.broken = False

        def fetch(indicator, previous):
            self.calls.append(indicator["code"])
            if self.broken:
                raise TimeoutError
            return {"countries": {"VNM": series({2025: len(self.calls)}, 2025)}, "published": "2026-10-13"}, self.complete

        self.fetchers = {"imf": fetch, "wb": fetch}

    def stored(self, name):
        return asean.load(self.db)[name]["countries"]["VNM"]["values"]["2025"]

    def test_weekly_refresh_retry_and_keep_old_numbers(self):
        start = 50_000_000
        updated = asean.refresh(self.db, now=start, fetchers=self.fetchers)
        self.assertEqual(updated, [item["code"] for item in asean.INDICATORS])
        self.assertEqual(asean.load(self.db)["LUR"]["checked"], "1971-08-02")
        self.assertEqual(asean.refresh(self.db, now=start + 86400, fetchers=self.fetchers), [])  # Chưa tới tuần.
        self.assertEqual(len(self.calls), len(asean.INDICATORS))

        self.broken = True
        week = start + asean.REFRESH_SECONDS + 1
        with self.assertLogs("site.asean", "WARNING"):
            self.assertEqual(asean.refresh(self.db, now=week, fetchers=self.fetchers), [])
        self.assertEqual(self.stored("NGDP_RPCH"), 1)  # Lỗi thì giữ số cũ.
        calls = len(self.calls)
        self.assertEqual(asean.refresh(self.db, now=week + 60, fetchers=self.fetchers), [])
        self.assertEqual(len(self.calls), calls)  # Vừa lỗi thì chờ RETRY_SECONDS mới thử lại.

        self.broken, self.complete = False, False
        later = week + asean.RETRY_SECONDS + 1
        self.assertEqual(len(asean.refresh(self.db, now=later, fetchers=self.fetchers)), len(asean.INDICATORS))
        fetched = dict(self.db.execute("SELECT name, fetched_at FROM asean_data"))
        self.assertEqual(fetched["NGDP_RPCH"], start)  # Thiếu nước nào thì chưa tính là xong, ít giờ sau lấy lại.
        again = later + asean.RETRY_SECONDS + 1
        self.assertEqual(len(asean.refresh(self.db, now=again, fetchers=self.fetchers)), len(asean.INDICATORS))

    def test_switched_off_in_tests_and_previews(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "0"}):
            self.assertEqual(asean.refresh(self.db, fetchers=self.fetchers, force=True), [])
        self.assertEqual(self.calls, [])

    def test_real_fetchers_never_run_in_tests(self):
        with mock.patch.dict(os.environ, {"MARKET_ENABLED": "0"}), mock.patch.object(asean, "_get") as get:
            asean.refresh(self.db, force=True)
        get.assert_not_called()


class Ranking(unittest.TestCase):
    def test_rank_estimate_reference_and_missing(self):
        indicator = asean.BY_CODE["NGDP_RPCH"]
        table = asean.ranking(asean._series(growth_data(), indicator), indicator)
        self.assertEqual(table["year"], 2025)
        names = [row["code"] for row in table["rows"]]
        # Philippines 9,5 (ước tính) > Việt Nam 6,0 > Indonesia > Singapore > Thái Lan; Trung Quốc tham chiếu; Malaysia thiếu.
        self.assertEqual(names, ["PHL", "VNM", "IDN", "SGP", "THA", "CHN", "MYS"])
        rows = {row["code"]: row for row in table["rows"]}
        self.assertEqual(rows["VNM"]["rank"], 2)
        self.assertTrue(rows["PHL"]["estimate"])  # Số thật của Philippines mới tới 2024.
        self.assertFalse(rows["VNM"]["estimate"])
        self.assertNotIn("rank", rows["CHN"])
        self.assertIsNone(rows["MYS"]["value"])
        self.assertEqual(table["count"], 5)
        self.assertEqual(rows["VNM"]["next"], 7.0)  # Cột dự báo năm sau.
        self.assertEqual(asean.rank_sentence(table, indicator),
                         "Năm 2025, Việt Nam ở mức 6,0%, đứng thứ 2 trong 5 nước ASEAN có số (xếp từ cao xuống thấp).")

    def test_without_vietnam(self):
        data = growth_data()
        del data["countries"]["VNM"]
        indicator = asean.BY_CODE["NGDP_RPCH"]
        table = asean.ranking(asean._series(data, indicator), indicator)
        self.assertIsNone(table["home"])
        self.assertEqual(asean.rank_sentence(table, indicator), "Chưa có số của Việt Nam cho năm 2025.")

    def test_units_in_sentences(self):
        self.assertEqual(asean.with_unit(6.7069, asean.BY_CODE["BCA_NGDPD"]), "6,7% GDP")
        self.assertEqual(asean.with_unit(17962.1, asean.BY_CODE["PPPPC"]), "17.962 đô la quốc tế")
        self.assertEqual(asean.number(-0.1336, 1, "%"), "−0,1%")


class Chart(unittest.TestCase):
    def test_forecast_is_dashed_and_marked(self):
        indicator = asean.BY_CODE["NGDP_RPCH"]
        data = asean._series(growth_data(), indicator)
        drawn, left_out = asean._drawn(data, indicator)
        self.assertEqual(left_out, [])
        self.assertEqual(asean._forecast_start(data, drawn), 2026)
        drawing = asean.svg(data, drawn, indicator, "rong", "thu")
        vietnam = re.findall(r'<path class="as-duong as-vn (as-that|as-du-bao) as-n-VNM" d="([^"]+)"[^>]*>', drawing)
        self.assertEqual([kind for kind, _ in vietnam], ["as-that", "as-du-bao"])
        solid, dashed = vietnam[0][1], vietnam[1][1]
        self.assertEqual(solid.count("L"), 2025 - 2010)  # Nét liền: 2010 tới 2025.
        self.assertEqual(dashed.count("L"), 2031 - 2025)  # Nét đứt: nối từ 2025 tới 2031.
        self.assertIn(f'stroke-dasharray="{asean.DASH}"', re.search(r'<path[^>]*as-du-bao[^>]*>', drawing).group(0))
        self.assertIn("as-nen-du-bao", drawing)
        self.assertIn("<title>2026 (dự báo) · Việt Nam: 7,0%; Thái Lan: 2,5%;", drawing)
        # Philippines có số thật tới 2024: số năm 2025 là ước tính, nét đứt của nước này bắt đầu sớm hơn một năm.
        self.assertIn("<title>2025 · Việt Nam: 6,0%; Thái Lan: 2,5%; Indonesia: 5,0%; Philippines: 9,5% (ước tính);",
                      drawing)
        philippines = re.search(r'<path class="as-duong as-khac as-du-bao as-n-PHL" d="([^"]+)"', drawing).group(1)
        self.assertEqual(philippines.count("L"), 2031 - 2024)
        self.assertNotIn("style=", drawing)
        table = asean.data_table(data, drawn, indicator)
        self.assertIn("2026 (dự báo)", table)
        self.assertNotIn("2025 (dự báo)", table)

    def test_world_bank_lines_have_no_forecast(self):
        indicator = asean.BY_CODE["NE.EXP.GNFS.ZS"]
        data = asean._series(asean.parse_wb(WB_BODY, indicator["code"]), indicator)
        drawn, left_out = asean._drawn(data, indicator)
        self.assertEqual(left_out, ["SGP"])  # Singapore xuất khẩu gần 180% GDP: vẽ vào thì các nước khác dẹt lại.
        self.assertIsNone(asean._forecast_start(data, drawn))
        drawing = asean.svg(data, drawn, indicator, "hep", "thu")
        self.assertNotIn("stroke-dasharray", drawing)
        self.assertNotIn("as-nen-du-bao", drawing)

    def test_far_away_reference_is_left_out_with_a_note(self):
        found = asean.section(asean.BY_CODE["PPPPC"], income_data())
        self.assertEqual([code for code, _ in found["legend"]], ["VNM", "THA", "IDN", "MYS", "PHL", "CHN"])
        self.assertEqual(found["notes"], ["Singapore không vẽ trên biểu đồ vì số lớn hơn hẳn các nước còn lại "
                                          "(năm 2025: 77.500), xem ở bảng."])
        self.assertIn("SGP", [row["code"] for row in found["table"]["rows"]])
        self.assertEqual(found["table"]["rows"][0]["code"], "SGP")

    def test_missing_and_broken_data(self):
        empty = asean.section(asean.BY_CODE["LUR"], None)
        self.assertTrue(empty["empty"])
        self.assertEqual(empty["source"], "IMF, Triển vọng Kinh tế Thế giới (WEO)")
        junk = {"countries": {"VNM": {"values": {"năm": "x", "2020": "NaN"}}, "XYZ": series({2020: 1}, 2020)}}
        self.assertTrue(asean.section(asean.BY_CODE["LUR"], junk)["empty"])

    def test_sources_with_dates(self):
        self.assertEqual(asean.source_label(asean.BY_CODE["NGDP_RPCH"], {"published": "2026-10-13"}),
                         ("IMF, Triển vọng Kinh tế Thế giới (WEO) tháng 10/2026", asean.IMF_PAGE))
        self.assertEqual(asean.source_label(asean.BY_CODE["NE.EXP.GNFS.ZS"], {"published": "2026-11-11"})[0],
                         "Ngân hàng Thế giới, Chỉ số Phát triển Thế giới, cập nhật ngày 11/11/2026")


class AseanPage(SiteTestCase):
    def setUp(self):
        super().setUp()
        run_sql("DELETE FROM asean_data")

    def fill(self):
        store(run_sql, "NGDP_RPCH", growth_data())
        store(run_sql, "PPPPC", income_data())
        store(run_sql, "NE.EXP.GNFS.ZS", dict(asean.parse_wb(WB_BODY, "NE.EXP.GNFS.ZS"), checked="2026-11-15"))

    def test_empty_page_still_renders(self):
        response = self.client.get("/vi-mo/asean")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("Việt Nam và ASEAN", page)
        self.assertIn("Chưa lấy được số liệu", page)
        self.assertNotIn("<svg class=\"as-svg", page)

    def test_page_with_data(self):
        self.fill()
        page = self.client.get("/vi-mo/asean").get_data(as_text=True)
        for part in ("Tăng trưởng GDP thực", "đứng thứ 2 trong 5 nước ASEAN", "as-rong", "as-hep", "Dự báo 2026",
                     "IMF, Triển vọng Kinh tế Thế giới (WEO) tháng 10/2026", "cập nhật ngày 11/11/2026",
                     "Máy chủ lấy số ngày 16/11/2026", "tham chiếu", "ước tính", "chưa có số", "Singapore không vẽ",
                     "Chưa có số liệu cho chỉ tiêu này", 'href="#no-cong"'):
            self.assertIn(part, page)
        self.assertIn('<details class="pt-bd-so-lieu">', page)  # Bảng số liệu đầy đủ, không bị thoát thành chữ.
        self.assertNotIn("&lt;td", page)
        footer = page[page.index("Xếp hạng chỉ tính các nước ASEAN"):]
        self.assertEqual(footer.count("Ngân hàng Thế giới"), 1)  # Mỗi nguồn ghi một lần ở cuối trang.
        body = page[page.index('<div class="as-trang">'):]
        self.assertNotIn("style=", body)  # CSP: không có thuộc tính style viết thẳng.
        self.assertNotIn("<script", body)
        self.assertNotIn(LONG_DASH, page)

    def test_terminal_text(self):
        self.fill()
        response = self.client.get("/vi-mo/asean", headers={"User-Agent": "curl/8.7.1", "Accept": "*/*"})
        self.assertEqual(response.mimetype, "text/plain")
        text = response.get_data(as_text=True)
        self.assertIn("Việt Nam và ASEAN", text)
        self.assertIn("Philippines *", text)
        self.assertIn("tham chiếu", text)
        self.assertNotIn(LONG_DASH, text)
        browser = self.client.get("/vi-mo/asean", headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html"})
        self.assertEqual(browser.mimetype, "text/html")

    def test_linked_from_macro_board_pages_index_and_sitemap(self):
        self.assertIn('href="/vi-mo/asean"', self.client.get("/vi-mo").get_data(as_text=True))
        self.assertIn("Việt Nam và ASEAN", self.client.get("/trang").get_data(as_text=True))
        self.assertIn("/vi-mo/asean</loc>", self.client.get("/sitemap.xml").get_data(as_text=True))

    def test_page_never_fetches(self):
        self.fill()
        with mock.patch.object(asean, "_get", side_effect=AssertionError("không được gọi ra ngoài")):
            self.assertEqual(self.client.get("/vi-mo/asean").status_code, 200)


class NoLongDash(unittest.TestCase):
    def test_new_files(self):
        root = Path(__file__).resolve().parent.parent
        for name in ("asean.py", "templates/asean.html", "frontend/styles/pages/asean.css", "tests/test_asean.py"):
            self.assertNotIn(LONG_DASH, (root / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
