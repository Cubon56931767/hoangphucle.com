"""Săn vé máy bay (san_ve.py, san_bay.py): đọc câu trả lời Travelpayouts, đổi ra đồng, bộ nhớ đệm, giới hạn gọi,
chấm giá, link Aviasales, đọc tên sân bay. Không gọi mạng: mọi lần gọi API đều là giả."""
import gzip
import io
import os
import sys
import threading
import time
import unittest
import urllib.error
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import san_bay  # noqa: E402
import san_ve  # noqa: E402

TODAY = date(2026, 11, 16)
TOKEN = "token-chi-de-thu-0123456789abcdef"
ENV_ON = {"TRAVELPAYOUTS_TOKEN": TOKEN, "TRAVELPAYOUTS_MARKER": "", "SAN_VE_ENABLED": "1", "MARKET_ENABLED": "1"}
OFFER_KEYS = {"origin", "destination", "depart", "return", "price", "currency", "airline", "airline_name",
              "flight_number", "transfers", "duration_min", "found_at", "link", "source"}


def row(origin="HAN", destination="SGN", day="2026-12-12", price=1250000, airline="VJ", number="123", transfers=0,
        back="", **extra):
    """Một dòng của /aviasales/v3/prices_for_dates, theo ví dụ trong tài liệu Travelpayouts."""
    item = {
        "origin": origin, "destination": destination, "origin_airport": origin, "destination_airport": destination,
        "price": price, "airline": airline, "flight_number": number,
        "departure_at": f"{day}T07:00:00+07:00", "return_at": f"{back}T18:30:00+07:00" if back else "",
        "transfers": transfers, "return_transfers": 0, "duration": 125, "duration_to": 125, "duration_back": 0,
        "link": f"/search/{origin}{day[8:10]}{day[5:7]}{destination}1?t=VJ1765497600_{price}&search_date=16112026"
                f"&expected_price_currency=vnd",
    }
    item.update(extra)
    return item


# Câu trả lời mẫu của prices_for_dates (một chiều HAN-SGN, tháng 12/2026), bằng VND.
DATES_DEC = {"success": True, "currency": "vnd", "data": [
    row(day="2026-12-12", price=1250000, airline="VJ", number="123"),
    row(day="2026-12-20", price=2100000, airline="VN", number=213),
    row(day="2026-12-05", price=1650000, airline="QH", number="207", transfers=1),
    row(day="2026-12-28", price=890000, airline="VJ", number="133"),
    row(price="không phải số"),
    row(origin="HAN", destination="HAN"),
    "dòng lạ",
]}
DATES_JAN = {"success": True, "currency": "vnd", "data": [row(day="2027-01-03", price=990000, number="141")]}
# Ví dụ trong tài liệu (MOW-LED, giá bằng rúp), đổi ngày cho khỏi rơi vào quá khứ.
DOC_EXAMPLE_RUB = {"success": True, "currency": "rub", "data": [{
    "origin": "MOW", "destination": "LED", "origin_airport": "VKO", "destination_airport": "LED", "price": 2215,
    "airline": "UT", "flight_number": "369", "departure_at": "2027-01-14T21:20:00+03:00",
    "return_at": "2027-01-17T09:35:00+03:00", "transfers": 0, "return_transfers": 0, "duration": 170,
    "duration_to": 85, "duration_back": 85,
    "link": "/search/MOW1401LED17011?t=UT16106484001610653500000085VKOLED_b6d2c3e8_2215&search_date=12012021"
            "&expected_price_currency=rub",
}]}
ROUND_TRIP_USD = {"success": True, "currency": "usd", "data": [
    row(day="2026-12-12", back="2026-12-20", price=95, airline="VN", number="207"),
    row(day="2026-12-13", back="2027-01-05", price=80, airline="VJ", number="125"),
    row(day="2026-12-14", price=60, airline="VJ", number="127"),
]}
# grouped_prices: "data" là từ điển theo ngày đi.
GROUPED_DEC = {"success": True, "currency": "vnd", "data": {
    "2026-12-02": row(day="2026-12-02", price=1450000, number="121"),
    "2026-12-01": row(day="2026-12-01", price=1390000, number="119"),
    "2026-12-03": row(day="2026-12-03", price=1700000, airline="QH", number="203", transfers=1),
}}
# prices_for_dates chỉ có origin, unique=true: mỗi điểm đến một vé. Bangkok trả mã thành phố BKK, sân bay DMK;
# Nha Trang trả mã thành phố NHA, sân bay CXR.
POPULAR_NOV = {"success": True, "currency": "vnd", "data": [
    row(origin="SGN", destination="HAN", day="2026-11-20", price=890000),
    row(origin="SGN", destination="DAD", day="2026-11-25", price=650000),
    row(origin="SGN", destination="BKK", day="2026-11-28", price=1900000, airline="FD", destination_airport="DMK"),
    row(origin="SGN", destination="NHA", day="2026-11-29", price=720000, destination_airport="CXR"),
]}
POPULAR_DEC = {"success": True, "currency": "vnd", "data": [
    row(origin="SGN", destination="HAN", day="2026-12-10", price=790000),
    row(origin="SGN", destination="PQC", day="2026-12-30", price=500000),
    row(origin="SGN", destination="SIN", day="2026-12-05", price=2300000, airline="TR", number="303"),
]}


class FakeApi:
    """Thay _http_json: trả câu trả lời theo (đường dẫn, departure_at), ghi lại mọi lần gọi."""

    def __init__(self, answers=None, default=None):
        self.answers = answers or {}
        self.default = default if default is not None else {"success": True, "currency": "vnd", "data": []}
        self.calls = []
        self.lock = threading.Lock()

    def __call__(self, path, params):
        with self.lock:
            self.calls.append((path, dict(params)))
        answer = self.answers.get((path.rsplit("/", 1)[-1], params.get("departure_at")), self.default)
        if isinstance(answer, BaseException):
            raise answer
        if callable(answer):
            return answer(params)
        return answer, {}


class SanVeCase(unittest.TestCase):
    def setUp(self):
        san_ve._reset_for_tests()
        patches = [
            mock.patch.dict(os.environ, ENV_ON),
            mock.patch.object(san_ve, "_today", return_value=TODAY),
            mock.patch.object(san_ve, "_vnd_rates", return_value={"USD": 26500.0, "RUB": 330.0}),
            # Lưới an toàn: lỡ có chỗ gọi mạng thật thì hỏng ngay.
            mock.patch.object(san_ve, "_open", side_effect=AssertionError("không được gọi mạng")),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.drain)
        self.addCleanup(san_ve._reset_for_tests)

    def api(self, answers=None, default=None):
        fake = FakeApi(answers, default)
        patch = mock.patch.object(san_ve, "_http_json", fake)
        patch.start()
        self.addCleanup(patch.stop)
        return fake

    def drain(self, timeout=5):
        """Chờ mọi việc nền đang chạy xong."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with san_ve._lock:
                events = list(san_ve._running.values())
            if not events:
                return
            for event in events:
                event.wait(max(0.0, deadline - time.monotonic()))


class TestSanBay(unittest.TestCase):
    def test_viet_nam_list(self):
        self.assertEqual(len(san_bay.VIET_NAM), 22)
        self.assertEqual(len(set(san_bay.VIET_NAM)), 22)
        for code in ("HAN", "SGN", "DAD", "CXR", "PQC", "HPH", "VII", "HUI", "DLI", "UIH", "VCA", "VCS", "THD", "VDH",
                     "BMV", "PXU", "TBB", "VKG", "CAH", "DIN", "VCL", "VDO"):
            self.assertIn(code, san_bay.VIET_NAM)
            self.assertNotEqual(san_bay.thanh_pho(code), code, code)  # Sân bay nào cũng có tên tiếng Việt.

    def test_names(self):
        self.assertEqual(san_bay.ten("HAN"), "Hà Nội (HAN)")
        self.assertEqual(san_bay.thanh_pho("HAN"), "Hà Nội")
        self.assertEqual(san_bay.ten("cxr"), "Nha Trang (CXR)")
        self.assertEqual(san_bay.ten("NHA"), "Nha Trang (NHA)")  # Mã thành phố Travelpayouts dùng cho Cam Ranh.
        self.assertEqual(san_bay.ten("TYO"), "Tokyo (TYO)")
        self.assertEqual(san_bay.ten("ZZZ"), "ZZZ")
        self.assertEqual(san_bay.thanh_pho("ZZZ"), "ZZZ")
        self.assertEqual(san_bay.ten(None), "")
        self.assertEqual(san_bay.ten_san_bay("HAN"), "Nội Bài")
        for code in ("BKK", "DMK", "SIN", "KUL", "ICN", "PUS", "NRT", "HND", "KIX", "TPE", "HKG", "CAN", "PVG", "PEK",
                     "SYD", "MEL", "CDG", "LHR", "FRA", "DXB", "DOH", "LAX", "SFO"):
            self.assertNotEqual(san_bay.thanh_pho(code), code, code)

    def test_airlines(self):
        self.assertEqual(san_bay.hang_bay("VJ"), "Vietjet Air")
        self.assertEqual(san_bay.hang_bay("vn"), "Vietnam Airlines")
        self.assertEqual(san_bay.hang_bay("QH"), "Bamboo Airways")
        self.assertEqual(san_bay.hang_bay("VU"), "Vietravel Airlines")
        self.assertEqual(san_bay.hang_bay("BL"), "Pacific Airlines")
        self.assertEqual(san_bay.hang_bay("SQ"), "Singapore Airlines")
        self.assertEqual(san_bay.hang_bay("XX"), "XX")

    def test_ma_san_bay(self):
        cases = {
            "ha noi": "HAN", "Hà Nội": "HAN", "hn": "HAN", "HAN": "HAN", "han": "HAN", "  Nội Bài ": "HAN",
            "sai gon": "SGN", "Sài Gòn": "SGN", "tphcm": "SGN", "TP.HCM": "SGN", "TP. Hồ Chí Minh": "SGN",
            "thành phố Hồ Chí Minh": "SGN", "sân bay Tân Sơn Nhất": "SGN",
            "da nang": "DAD", "Đà Nẵng": "DAD", "phu quoc": "PQC", "Phú Quốc": "PQC", "Huế": "HUI", "hue": "HUI",
            "Nha Trang": "CXR", "cam ranh": "CXR", "Quy Nhơn": "UIH", "Buôn Ma Thuột": "BMV", "đà lạt": "DLI",
            "Côn Đảo": "VCS", "Hạ Long": "VDO", "Bangkok": "BKK", "Tokyo": "TYO", "Seoul": "SEL", "Đài Bắc": "TPE",
            "LAS": "LAS",  # Gõ đúng mã IATA viết hoa thì nhận cả mã trang chưa có tên.
        }
        for text, code in cases.items():
            self.assertEqual(san_bay.ma_san_bay(text), code, text)
        for text in ("", "   ", None, 123, "xyz", "las", "không có chỗ này", "x" * 200):
            self.assertIsNone(san_bay.ma_san_bay(text), text)

    def test_no_long_dash(self):
        root = Path(__file__).resolve().parent.parent
        for name in ("san_ve.py", "san_bay.py", "tests/test_san_ve.py"):
            self.assertNotIn("\u2014", (root / name).read_text(encoding="utf-8"), name)


class TestEnabled(SanVeCase):
    def test_switches(self):
        self.assertTrue(san_ve.enabled())
        for env in ({"TRAVELPAYOUTS_TOKEN": ""}, {"TRAVELPAYOUTS_TOKEN": "  "}, {"SAN_VE_ENABLED": "0"},
                    {"MARKET_ENABLED": "0"}, {"TRAVELPAYOUTS_TOKEN": "abc\r\nX-Evil: 1"}):
            with mock.patch.dict(os.environ, env):
                self.assertFalse(san_ve.enabled(), env)

    def test_no_network_when_off(self):
        fake = self.api(default=AssertionError("không được gọi"))
        for env in ({"MARKET_ENABLED": "0"}, {"TRAVELPAYOUTS_TOKEN": ""}, {"SAN_VE_ENABLED": "0"}):
            with mock.patch.dict(os.environ, env), \
                    mock.patch("urllib.request.urlopen", side_effect=AssertionError("không được gọi mạng")):
                self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 31), wait=2), [])
                self.assertEqual(san_ve.popular_from("SGN", wait=2), [])
                self.assertEqual(san_ve.lich_thang("HAN", "SGN", "2026-12", wait=2), [])
                self.assertFalse(san_ve.tinh_trang()["enabled"])
        self.assertEqual(fake.calls, [])
        self.assertEqual(san_ve.tinh_trang()["calls_last_hour"], 0)


class TestParse(SanVeCase):
    def test_prices_for_dates_shape(self):
        offers = san_ve.parse_offers(DATES_DEC, fetched_at="2026-11-16T05:00:00Z")
        self.assertEqual(len(offers), 4)  # Dòng giá lạ, đi và đến trùng nhau, dòng không phải từ điển bị bỏ.
        first = offers[0]
        self.assertEqual(set(first), OFFER_KEYS)
        self.assertEqual(first, {
            "origin": "HAN", "destination": "SGN", "depart": "2026-12-12", "return": None, "price": 1250000,
            "currency": "VND", "airline": "VJ", "airline_name": "Vietjet Air", "flight_number": "VJ123",
            "transfers": 0, "duration_min": 125, "found_at": "2026-11-16T05:00:00Z",
            "link": "https://www.aviasales.com/search/HAN1212SGN1?t=VJ1765497600_1250000&search_date=16112026"
                    "&expected_price_currency=vnd",
            "source": "travelpayouts",
        })
        self.assertEqual(offers[1]["flight_number"], "VN213")  # Số hiệu chuyến là số nguyên vẫn đọc được.

    def test_documented_example_rub(self):
        offers = san_ve.parse_offers(DOC_EXAMPLE_RUB, rates={"RUB": 330.0})
        self.assertEqual(len(offers), 1)
        offer = offers[0]
        self.assertEqual((offer["origin"], offer["destination"]), ("VKO", "LED"))  # Sân bay, không phải mã thành phố.
        self.assertEqual((offer["depart"], offer["return"]), ("2027-01-14", "2027-01-17"))
        self.assertEqual(offer["price"], 731000)  # 2215 rúp x 330 đồng, làm tròn nghìn đồng.
        self.assertEqual(offer["duration_min"], 85)  # Thời gian bay chiều đi.
        self.assertEqual(offer["airline_name"], "UT")  # Hãng trang chưa có tên thì giữ mã.
        self.assertRegex(offer["found_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        # Không có tỷ giá thì bỏ, không đoán.
        self.assertEqual(san_ve.parse_offers(DOC_EXAMPLE_RUB, rates={}), [])

    def test_grouped_prices_shape(self):
        offers = san_ve.parse_offers(GROUPED_DEC)
        self.assertEqual(sorted(offer["depart"] for offer in offers), ["2026-12-01", "2026-12-02", "2026-12-03"])

    def test_city_code_and_old_fields(self):
        nha = san_ve.parse_offers(POPULAR_NOV)[3]
        self.assertEqual(nha["destination"], "CXR")
        # Dạng cũ của /v2/prices/latest: value, depart_date, number_of_changes, found_at có múi giờ.
        old = {"success": True, "currency": "vnd", "data": [{
            "origin": "HAN", "destination": "BKK", "depart_date": "2026-12-07", "return_date": "2026-12-13",
            "number_of_changes": 1, "value": 3100000, "found_at": "2026-11-15T14:08:45+04:00"}]}
        offer = san_ve.parse_offers(old)[0]
        self.assertEqual((offer["depart"], offer["return"], offer["transfers"]), ("2026-12-07", "2026-12-13", 1))
        self.assertEqual(offer["found_at"], "2026-11-15T10:08:45Z")
        self.assertIsNone(offer["link"])
        self.assertIsNone(offer["flight_number"])

    def test_bad_shapes(self):
        for data in (None, [], "Unauthorized", {"success": False, "data": None, "error": "Unauthorized"},
                     {"success": True}, {"success": True, "data": "lạ"}):
            self.assertIsNone(san_ve.parse_offers(data), data)
        self.assertEqual(san_ve.parse_offers({"success": True, "data": []}), [])

    def test_weird_rows(self):
        bad_link = row(link="https://evil.example/x")
        protocol_link = row(link="//evil.example/x")
        back_before = row(day="2026-12-12", back="2026-12-01")
        long_flight = row(duration_to=99999, duration=99999)
        offers = san_ve.parse_offers({"success": True, "currency": "vnd",
                                      "data": [bad_link, protocol_link, back_before, long_flight]})
        self.assertEqual(len(offers), 3)
        self.assertIsNone(offers[0]["link"])
        self.assertIsNone(offers[1]["link"])
        self.assertIsNone(offers[2]["duration_min"])


class TestVnd(SanVeCase):
    def test_to_vnd(self):
        self.assertEqual(san_ve.to_vnd(1250000, "vnd"), 1250000)
        self.assertEqual(san_ve.to_vnd(1250000.4, "VND"), 1250000)
        self.assertEqual(san_ve.to_vnd(50, "usd", {"USD": 26500.0}), 1325000)
        self.assertEqual(san_ve.to_vnd(49.99, "USD", {"USD": 26512.0}), 1325000)
        for amount, currency, rates in ((50, "usd", None), (50, "usd", {"USD": 0}), (50, "eur", {"USD": 26500}),
                                        (500, "vnd", None), (True, "vnd", None), (float("nan"), "vnd", None),
                                        (-1, "vnd", None), ("1250000", "vnd", None), (10 ** 12, "vnd", None)):
            self.assertIsNone(san_ve.to_vnd(amount, currency, rates), (amount, currency))

    def test_switches_to_usd_when_vnd_ignored(self):
        fake = self.api({("prices_for_dates", "2026-12"): ROUND_TRIP_USD})
        offers = san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 31), wait=5)
        self.assertEqual([offer["price"] for offer in offers], [1590000])  # 60 USD x 26.500, vé một chiều.
        self.assertEqual(fake.calls[0][1]["currency"], "vnd")
        self.assertEqual(san_ve._currency["ask"], "usd")
        san_ve.cheapest("HAN", "DAD", date(2026, 12, 1), date(2026, 12, 31), wait=5)
        self.assertEqual(fake.calls[-1][1]["currency"], "usd")

    def test_400_about_currency_retries_in_usd(self):
        def answer(params):
            if params["currency"] == "vnd":
                raise san_ve._HttpError(400, None, '{"error":"invalid currency"}')
            return ROUND_TRIP_USD, {}

        fake = self.api(default=answer)
        offers = san_ve.cheapest("HAN", "SGN", date(2026, 12, 14), date(2026, 12, 14), wait=5)
        self.assertEqual([call[1]["currency"] for call in fake.calls], ["vnd", "usd"])
        self.assertEqual(len(offers), 1)


class TestCheapest(SanVeCase):
    def test_one_way_month(self):
        fake = self.api({("prices_for_dates", "2026-12"): DATES_DEC})
        offers = san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20), wait=5)
        self.assertEqual([offer["price"] for offer in offers], [1250000, 1650000, 2100000])  # 28/12 nằm ngoài.
        self.assertEqual(len(fake.calls), 1)
        path, params = fake.calls[0]
        self.assertEqual(path, "/aviasales/v3/prices_for_dates")
        self.assertEqual(params, {"origin": "HAN", "destination": "SGN", "departure_at": "2026-12", "one_way": "true",
                                  "direct": "false", "sorting": "price", "limit": san_ve.ROUTE_LIMIT, "page": 1,
                                  "currency": "vnd"})
        self.assertNotIn(TOKEN, repr(fake.calls))
        self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20), limit=1), offers[:1])
        self.assertEqual(len(fake.calls), 1)  # Lần hai lấy từ bộ nhớ đệm.

    def test_direct_and_transfers(self):
        fake = self.api({("prices_for_dates", "2026-12"): DATES_DEC})
        direct = san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 31), max_transfers=0, wait=5)
        self.assertEqual(fake.calls[0][1]["direct"], "true")
        self.assertTrue(all(offer["transfers"] == 0 for offer in direct))
        self.assertNotIn(1650000, [offer["price"] for offer in direct])
        one_stop = san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 31), max_transfers=1, wait=5)
        self.assertEqual(fake.calls[-1][1]["direct"], "false")
        self.assertIn(1650000, [offer["price"] for offer in one_stop])

    def test_single_day_and_two_months_and_text_input(self):
        fake = self.api({("prices_for_dates", "2026-12"): DATES_DEC, ("prices_for_dates", "2027-01"): DATES_JAN,
                         ("prices_for_dates", "2026-12-12"): DATES_DEC})
        day = san_ve.cheapest("ha noi", "Sài Gòn", date(2026, 12, 12), date(2026, 12, 12), wait=5)
        self.assertEqual([offer["depart"] for offer in day], ["2026-12-12"])
        self.assertEqual(fake.calls[0][1]["departure_at"], "2026-12-12")
        both = san_ve.cheapest("HAN", "SGN", date(2026, 12, 25), date(2027, 1, 10), wait=5)
        self.assertEqual([offer["price"] for offer in both], [890000, 990000])
        self.assertEqual(sorted(call[1]["departure_at"] for call in fake.calls[1:]), ["2026-12", "2027-01"])

    def test_round_trip(self):
        fake = self.api({("prices_for_dates", "2026-12"): ROUND_TRIP_USD})
        offers = san_ve.cheapest("HAN", "SGN", date(2026, 12, 10), date(2026, 12, 15),
                                 return_from=date(2026, 12, 18), return_to=date(2026, 12, 25), wait=5)
        self.assertEqual(len(offers), 1)
        self.assertEqual((offers[0]["depart"], offers[0]["return"], offers[0]["price"]),
                         ("2026-12-12", "2026-12-20", 2518000))
        params = fake.calls[0][1]
        self.assertEqual((params["one_way"], params["return_at"]), ("false", "2026-12"))

    def test_bad_input_never_raises(self):
        fake = self.api(default=RuntimeError("không được gọi"))
        bad = [
            (None, "SGN", date(2026, 12, 1), date(2026, 12, 2)),
            ("HAN", "HAN", date(2026, 12, 1), date(2026, 12, 2)),
            ("HAN", "nơi không có", date(2026, 12, 1), date(2026, 12, 2)),
            ("HAN", "SGN", "không phải ngày", date(2026, 12, 2)),
            ("HAN", "SGN", date(2026, 10, 1), date(2026, 11, 1)),  # Đã qua.
            ("HAN", "SGN", 12345, None),
        ]
        for args in bad:
            self.assertEqual(san_ve.cheapest(*args, wait=1), [], args)
        self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 2), limit="mười", wait=0), [])
        self.drain()
        self.assertEqual(len(fake.calls), 1)  # Chỉ lần cuối là hợp lệ (và lỗi của nó cũng không lọt ra ngoài).

    def test_crash_inside_is_swallowed(self):
        self.api({("prices_for_dates", "2026-12"): DATES_DEC})
        with mock.patch.object(san_ve, "_gather", side_effect=RuntimeError("hỏng")):
            self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20)), [])
            self.assertEqual(san_ve.popular_from("SGN"), [])
            self.assertEqual(san_ve.lich_thang("HAN", "SGN", "2026-12"), [])


class TestCache(SanVeCase):
    def test_cold_cache_does_not_block(self):
        gate = threading.Event()

        def slow(params):
            gate.wait(5)
            return DATES_DEC, {}

        fake = self.api(default=slow)
        started = time.monotonic()
        self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20)), [])
        self.assertLess(time.monotonic() - started, 1.6)
        gate.set()
        self.drain()
        self.assertEqual(len(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20))), 3)
        self.assertEqual(len(fake.calls), 1)

    def test_cold_keys_fetched_together(self):
        def slow(answer):
            def reply(params):
                time.sleep(0.6)
                return answer, {}
            return reply

        self.api({("prices_for_dates", "2026-11"): slow(POPULAR_NOV), ("prices_for_dates", "2026-12"): slow(POPULAR_DEC)})
        offers = san_ve.popular_from("SGN", wait=1.0)  # Lấy lần lượt thì mất 1,2 giây, lấy cùng lúc thì 0,6 giây.
        self.assertIn("SIN", [offer["destination"] for offer in offers])
        self.assertIn("DAD", [offer["destination"] for offer in offers])

    def test_stale_served_then_refreshed(self):
        fake = self.api({("prices_for_dates", "2026-12"): DATES_DEC})
        first = san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20), wait=5)
        with san_ve._lock:
            for entry in san_ve._store.values():
                entry[0] -= san_ve.TTL + 1  # Cũ hơn 3 giờ.
        fake.answers[("prices_for_dates", "2026-12")] = DATES_JAN  # Lần lấy lại trả số khác.
        again = san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20), wait=5)
        self.assertEqual(again, first)  # Trả ngay số cũ.
        self.drain()
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20)), [])

    def test_failure_keeps_old_numbers(self):
        fake = self.api({("prices_for_dates", "2026-12"): DATES_DEC})
        first = san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20), wait=5)
        with san_ve._lock:
            for entry in san_ve._store.values():
                entry[0] -= san_ve.TTL + 1
        fake.answers[("prices_for_dates", "2026-12")] = san_ve._HttpError(503)
        self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20)), first)
        self.drain()
        self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 20)), first)
        self.assertEqual(len(fake.calls), 2)  # Vừa lỗi thì chưa thử lại ngay.

    def test_lru_cap(self):
        self.api()
        with mock.patch.object(san_ve, "CACHE_MAX", 3):
            for day in range(1, 7):
                san_ve.cheapest("HAN", "SGN", date(2026, 12, day), date(2026, 12, day), wait=5)
            self.assertEqual(len(san_ve._store), 3)


class TestLimits(SanVeCase):
    def test_hourly_budget(self):
        fake = self.api({("prices_for_dates", "2026-12-0%d" % day): DATES_DEC for day in range(1, 4)})
        with mock.patch.object(san_ve, "CALLS_PER_HOUR", 2):
            for day in range(1, 4):
                san_ve.cheapest("HAN", "SGN", date(2026, 12, day), date(2026, 12, day), wait=5)
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(san_ve.tinh_trang()["calls_last_hour"], 2)

    def test_429_backs_off_with_reset(self):
        fake = self.api(default=san_ve._HttpError(429, 30.0))
        self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 2), wait=5), [])
        self.assertGreaterEqual(san_ve._pause["until"] - time.monotonic(), 59)  # Ít nhất 1 phút, và >= Reset.
        self.assertEqual(san_ve.cheapest("HAN", "DAD", date(2026, 12, 1), date(2026, 12, 2), wait=5), [])
        self.assertEqual(len(fake.calls), 1)  # Đang tạm ngừng: không gọi thêm.
        self.assertGreater(san_ve.tinh_trang()["paused_seconds"], 0)

    def test_5xx_and_network_errors_double_the_pause(self):
        fake = self.api(default=san_ve._HttpError(502))
        san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 2), wait=5)
        first = san_ve._pause["until"] - time.monotonic()
        san_ve._pause["until"] = 0.0
        fake.default = urllib.error.URLError("hết giờ")
        san_ve.cheapest("HAN", "DAD", date(2026, 12, 1), date(2026, 12, 2), wait=5)
        second = san_ve._pause["until"] - time.monotonic()
        self.assertAlmostEqual(first, 60, delta=2)
        self.assertAlmostEqual(second, 120, delta=2)
        san_ve._pause["until"] = 0.0
        fake.default = DATES_DEC
        san_ve.cheapest("HAN", "PQC", date(2026, 12, 1), date(2026, 12, 2), wait=5)
        self.assertEqual(san_ve._pause["step"], 0)  # Gọi được thì quay lại mức đầu.

    def test_rate_limit_headers(self):
        self.api(default=lambda params: (DATES_DEC, {"X-Rate-Limit-Remaining": "0", "X-Rate-Limit-Reset": "42"}))
        san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 2), wait=5)
        self.assertAlmostEqual(san_ve._pause["until"] - time.monotonic(), 42, delta=2)

    def test_bad_token_pauses_long_and_logs_without_token(self):
        fake = self.api(default=san_ve._HttpError(401, None, "Unauthorized"))
        with self.assertLogs("site.san_ve", level="WARNING") as logs:
            self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 2), wait=5), [])
        self.assertGreater(san_ve._pause["until"] - time.monotonic(), 5 * 3600)
        self.assertIn("401", "\n".join(logs.output))
        self.assertNotIn(TOKEN, "\n".join(logs.output))
        self.assertEqual(len(fake.calls), 1)

    def test_400_means_no_data(self):
        self.api(default=san_ve._HttpError(400, None, '{"error":"departure_at is in the past"}'))
        self.assertEqual(san_ve.cheapest("HAN", "SGN", date(2026, 12, 1), date(2026, 12, 2), wait=5), [])
        self.assertEqual(san_ve._pause["until"], 0.0)
        self.assertEqual(san_ve._currency["ask"], "vnd")


class FakeResponse(io.BytesIO):
    def __init__(self, body, headers):
        super().__init__(body)
        self.headers = headers


class TestHttp(SanVeCase):
    def test_token_in_header_not_url_and_gzip(self):
        seen = []
        body = gzip.compress(b'{"success": true, "currency": "vnd", "data": []}')

        def opener(request):
            seen.append(request)
            return FakeResponse(body, {"Content-Encoding": "gzip", "X-Rate-Limit-Remaining": "59"})

        with mock.patch.object(san_ve, "_open", opener):
            data, limits = san_ve._http_json(san_ve.PRICES_FOR_DATES, {"origin": "HAN", "currency": "vnd"})
        self.assertEqual(data, {"success": True, "currency": "vnd", "data": []})
        self.assertEqual(limits["X-Rate-Limit-Remaining"], "59")
        request = seen[0]
        self.assertTrue(request.full_url.startswith("https://api.travelpayouts.com/aviasales/v3/prices_for_dates?"))
        self.assertNotIn(TOKEN, request.full_url)
        self.assertNotIn("token", request.full_url)
        self.assertEqual(request.get_header("X-access-token"), TOKEN)
        self.assertEqual(request.get_header("Accept-encoding"), "gzip")

    def test_size_caps(self):
        with mock.patch.object(san_ve, "_open", lambda request: FakeResponse(b"x" * (san_ve.BODY_MAX + 10), {})):
            with self.assertRaises(ValueError):
                san_ve._http_json(san_ve.PRICES_FOR_DATES, {})
        bomb = gzip.compress(b" " * (san_ve.UNZIPPED_MAX + 10))
        with mock.patch.object(san_ve, "_open", lambda request: FakeResponse(bomb, {"Content-Encoding": "gzip"})):
            with self.assertRaises(ValueError):
                san_ve._http_json(san_ve.PRICES_FOR_DATES, {})

    def test_http_error_shape(self):
        # Gọi thật không token (16/11/2026): 401, text/plain, thân "Unauthorized".
        error = urllib.error.HTTPError("https://api.travelpayouts.com/x", 401, "Unauthorized",
                                       {"Content-Type": "text/plain", "X-Rate-Limit-Reset": "12"},
                                       io.BytesIO(b"Unauthorized"))
        with mock.patch.object(san_ve, "_open", side_effect=error):
            with self.assertRaises(san_ve._HttpError) as caught:
                san_ve._http_json(san_ve.PRICES_FOR_DATES, {})
        self.assertEqual((caught.exception.status, caught.exception.reset, caught.exception.body),
                         (401, 12.0, "Unauthorized"))

    def test_no_redirects(self):
        handler = san_ve._NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example/"))


class TestPopularAndCalendar(SanVeCase):
    def test_popular_next_30_days(self):
        fake = self.api({("prices_for_dates", "2026-11"): POPULAR_NOV, ("prices_for_dates", "2026-12"): POPULAR_DEC})
        offers = san_ve.popular_from("SGN", wait=5)
        self.assertEqual([(offer["destination"], offer["price"]) for offer in offers],
                         [("DAD", 650000), ("CXR", 720000), ("HAN", 790000), ("DMK", 1900000), ("SIN", 2300000)])
        self.assertEqual(sorted(call[1]["departure_at"] for call in fake.calls), ["2026-11", "2026-12"])
        params = fake.calls[0][1]
        self.assertEqual((params["unique"], params["one_way"], params["origin"]), ("true", "true", "SGN"))
        self.assertNotIn("destination", params)
        self.assertEqual(len(san_ve.popular_from("SGN", limit=2)), 2)

    def test_popular_month(self):
        fake = self.api({("prices_for_dates", "2026-12"): POPULAR_DEC})
        offers = san_ve.popular_from("sài gòn", month="2026-12", wait=5)
        self.assertEqual([offer["destination"] for offer in offers], ["PQC", "HAN", "SIN"])
        self.assertEqual(len(fake.calls), 1)
        for month in ("2026-10", "2026-13", "12/2026", 202612, "2030-01"):
            self.assertEqual(san_ve.popular_from("SGN", month=month, wait=1), [], month)
        self.assertEqual(len(fake.calls), 1)

    def test_calendar(self):
        fake = self.api({("grouped_prices", "2026-12"): GROUPED_DEC})
        days = san_ve.lich_thang("HAN", "SGN", "2026-12", wait=5)
        self.assertEqual([(offer["depart"], offer["price"]) for offer in days],
                         [("2026-12-01", 1390000), ("2026-12-02", 1450000), ("2026-12-03", 1700000)])
        path, params = fake.calls[0]
        self.assertEqual(path, "/aviasales/v3/grouped_prices")
        self.assertEqual((params["group_by"], params["departure_at"], params["direct"]), ("departure_at", "2026-12", "false"))
        self.assertEqual(len(san_ve.lich_thang("HAN", "SGN", "2026-12", direct=True, wait=5)), 2)
        self.assertEqual(san_ve.lich_thang("HAN", "SGN", "2026-10", wait=1), [])


def offer(price, depart="2026-12-12"):
    return {"price": price, "depart": depart, "origin": "HAN", "destination": "SGN"}


class TestScore(unittest.TestCase):
    def test_no_offers(self):
        result = san_ve.score([], [2000000] * 5)
        self.assertEqual((result["best"], result["is_deal"], result["level"]), (None, False, "khong-co"))
        self.assertEqual(result["median"], 2000000)
        self.assertIsNone(result["drop_pct"])
        self.assertEqual(san_ve.score(None, None)["level"], "khong-co")
        self.assertEqual(san_ve.score([{"price": "lạ"}], [])["level"], "khong-co")

    def test_levels(self):
        history = [2000000, 2100000, 1900000, 2000000, 2050000]
        cases = [
            # (giá, history, max_price, level)
            (1400000, history, None, "rat-tot"),  # Rẻ hơn 30%.
            (1400000, history, 1500000, "rat-tot"),  # Rẻ hơn 30% và dưới mức đặt.
            (1400000, history, 1000000, "tot"),  # Rẻ hơn 30% nhưng trên mức đặt: chỉ "tot".
            (1650000, history, None, "tot"),  # Rẻ hơn 17.5%.
            (1650000, history, 1500000, "tot"),  # Rẻ hơn 15% trở lên dù trên mức đặt.
            (1900000, history, 1950000, "tot"),  # Chỉ dưới mức đặt.
            (1900000, history, None, "binh-thuong"),
            (2300000, history, None, "binh-thuong"),
            (1000000, [2000000, 2000000], None, "binh-thuong"),  # Dưới 3 lần ghi nhận: không gọi là rẻ.
            (1000000, [2000000, 2000000], 1200000, "tot"),  # ... trừ khi dưới mức đặt.
            (1000000, [], None, "binh-thuong"),
            (1000000, [], 1000000, "tot"),  # Bằng mức đặt cũng tính.
        ]
        for price, past, limit, level in cases:
            result = san_ve.score([offer(price + 500000), offer(price)], past, limit)
            self.assertEqual(result["level"], level, (price, past, limit, result["reason"]))
            self.assertEqual(result["is_deal"], level in ("rat-tot", "tot"))
            self.assertEqual(result["best"]["price"], price)
            self.assertNotIn("\u2014", result["reason"])
            self.assertTrue(result["reason"][0].isupper(), result["reason"])

    def test_all_time_low(self):
        past = [2000000, 1950000, 1900000, 2100000, 2050000, 1980000, 2020000, 1990000, 2010000, 1960000]
        result = san_ve.score([offer(1850000)], past)  # Chỉ rẻ hơn khoảng 7%, nhưng thấp nhất trong 10 lần.
        self.assertEqual(result["level"], "rat-tot")
        self.assertIn("Thấp nhất trong 10 lần ghi nhận giá", result["reason"])
        self.assertEqual(san_ve.score([offer(1850000)], past[:9])["level"], "binh-thuong")  # 9 lần: chưa đủ.
        self.assertEqual(san_ve.score([offer(1850000)], past, 1800000)["level"], "binh-thuong")  # Trên mức đặt.

    def test_numbers_and_reason(self):
        result = san_ve.score([offer(1360000)], [2000000, 2000000, 2000000, 1900000, 2100000])
        self.assertEqual(result["median"], 2000000)
        self.assertEqual(result["drop_pct"], 32.0)
        self.assertEqual(result["reason"], "Rẻ hơn 32% so với giá thường thấy (khoảng 2.000.000 đ)")
        more = san_ve.score([offer(2300000)], [2000000] * 4)
        self.assertEqual(more["drop_pct"], -15.0)
        self.assertTrue(more["reason"].startswith("Đắt hơn 15%"))
        few = san_ve.score([offer(900000)], [2000000], 1000000)
        self.assertEqual(few["reason"], "Dưới mức giá bạn đặt (1.000.000 đ), mới có 1 lần ghi nhận giá, "
                                        "cần ít nhất 3 lần để so với giá thường thấy")
        even = san_ve.score([offer(1001000)], [1000000, 999000, 1001000], 900000)
        self.assertEqual(even["reason"], "Ngang giá thường thấy (khoảng 1.000.000 đ), cao hơn mức giá bạn đặt (900.000 đ)")
        self.assertEqual(san_ve.score([offer(2000000)], [3000000, 3000000])["median"], 3000000)
        self.assertEqual(san_ve.score([offer(2000000)], [1000000, 2000000])["median"], 1500000)


class TestBookingLink(SanVeCase):
    def test_links(self):
        one_way = {"origin": "HAN", "destination": "SGN", "depart": "2026-12-12", "return": None}
        self.assertEqual(san_ve.booking_link(one_way), "https://www.aviasales.com/search/HAN1212SGN1")
        round_trip = dict(one_way, **{"return": "2026-12-20"})
        self.assertEqual(san_ve.booking_link(round_trip), "https://www.aviasales.com/search/HAN1212SGN20121")
        self.assertEqual(san_ve.booking_link(dict(one_way, depart=date(2027, 1, 3))),
                         "https://www.aviasales.com/search/HAN0301SGN1")
        for bad in (None, {}, "HAN", dict(one_way, origin="hà nội"), dict(one_way, depart="lạ")):
            self.assertEqual(san_ve.booking_link(bad), "https://www.aviasales.com/", bad)

    def test_marker(self):
        one_way = {"origin": "HAN", "destination": "SGN", "depart": "2026-12-12", "return": None}
        with mock.patch.dict(os.environ, {"TRAVELPAYOUTS_MARKER": "123456"}):
            self.assertEqual(san_ve.booking_link(one_way), "https://www.aviasales.com/search/HAN1212SGN1?marker=123456")
            self.assertEqual(san_ve.booking_link(None), "https://www.aviasales.com/?marker=123456")
            ticket = san_ve.parse_offers(DATES_DEC)[0]["link"]
            self.assertTrue(ticket.startswith("https://www.aviasales.com/search/HAN1212SGN1?t="))
            self.assertTrue(ticket.endswith("&marker=123456"))
            self.assertTrue(san_ve.tinh_trang()["marker"])
        with mock.patch.dict(os.environ, {"TRAVELPAYOUTS_MARKER": "12 34&x=1"}):  # Marker lạ thì bỏ qua.
            self.assertEqual(san_ve.booking_link(one_way), "https://www.aviasales.com/search/HAN1212SGN1")
        self.assertEqual(san_ve.booking_link(one_way), "https://www.aviasales.com/search/HAN1212SGN1")


class TestRates(SanVeCase):
    real_rates = staticmethod(san_ve._vnd_rates)  # Hàm thật; setUp đã thay san_ve._vnd_rates bằng hàm giả.

    def test_vietcombank_rates_cached(self):
        xml = (b'<ExrateList><DateTime>11/16/2026 1:00:00 PM</DateTime>'
               b'<Exrate CurrencyCode="USD" CurrencyName="US DOLLAR" Buy="26,100.00" Transfer="26,130.00" '
               b'Sell="26,500.00"/></ExrateList>')
        with mock.patch("prices.http_get", return_value=xml) as fetch:
            self.assertEqual(self.real_rates(), {"USD": 26500.0})
            self.assertEqual(self.real_rates(), {"USD": 26500.0})
        self.assertEqual(fetch.call_count, 1)  # Lần hai lấy từ bộ nhớ.
        san_ve._reset_for_tests()
        with mock.patch("prices.http_get", side_effect=OSError("mạng hỏng")), \
                self.assertLogs("site.san_ve", level="WARNING"):
            self.assertEqual(self.real_rates(), {})


if __name__ == "__main__":
    unittest.main()
