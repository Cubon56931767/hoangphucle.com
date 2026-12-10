"""Nền bản đồ và bảng thành phố (ban_do.py): giải mã TopoJSON, phép chiếu, làm gọn đường, tra thành phố trên máy.
Không gọi mạng; TopoJSON ở đây là dữ liệu giả rất nhỏ."""
import json
import math
import re
import unittest
from pathlib import Path

import ban_do

ROOT = Path(ban_do.__file__).resolve().parent


def tiny_topology():
    """Hai "nước" vuông dùng chung một cạnh, toạ độ lượng tử hoá và mã hoá chênh lệch, thêm một đảo nằm ở Hoàng Sa
    (ghi là của nước khác) và một đảo của Việt Nam."""
    return {
        "type": "Topology",
        "transform": {"scale": [0.5, 0.25], "translate": [100, 10]},
        "arcs": [
            [[0, 0], [0, 40]],                       # 0: cạnh chung, (100,10) -> (100,20)
            [[0, 40], [-10, 0], [0, -40], [10, 0]],  # 1: phần còn lại của nước A (vòng về điểm đầu)
            [[0, 0], [10, 0], [0, 40], [-10, 0]],    # 2: phần còn lại của nước B
            [[24, 25], [1, 0], [0, 1], [-1, 0], [0, -1]],  # 3: đảo nhỏ ở (112, 16.25)
            [[14, 0], [2, 0], [0, 2], [-2, 0], [0, -2]],   # 4: đảo của Việt Nam ở (107, 10)
        ],
        "objects": {"countries": {"type": "GeometryCollection", "geometries": [
            {"type": "Polygon", "id": "704", "properties": {"name": "Vietnam"}, "arcs": [[0, 1]]},
            {"type": "MultiPolygon", "id": "156", "properties": {"name": "China"}, "arcs": [[[2, ~0]], [[3]]]},
            {"type": "Polygon", "id": "704", "properties": {"name": "Vietnam"}, "arcs": [[4]]},
            {"type": "Polygon", "id": "010", "properties": {"name": "Antarctica"}, "arcs": [[4]]},
        ]}},
    }


class TopoJsonTests(unittest.TestCase):
    def test_delta_decoding_and_transform(self):
        arcs = ban_do.decode_arcs(tiny_topology())
        self.assertEqual(arcs[0], [(100.0, 10.0), (100.0, 20.0)])
        self.assertEqual(arcs[1], [(100.0, 20.0), (95.0, 20.0), (95.0, 10.0), (100.0, 10.0)])

    def test_untransformed_arcs_are_kept(self):
        self.assertEqual(ban_do.decode_arcs({"arcs": [[[1.5, 2.5], [3, 4]]]}), [[(1.5, 2.5), (3.0, 4.0)]])

    def test_ring_from_arcs_with_reversed_arc(self):
        arcs = ban_do.decode_arcs(tiny_topology())
        ring = ban_do.ring_points([2, ~0], arcs)
        # Cung 2 đi xuôi, cung 0 đi ngược; điểm nối chỉ giữ một lần, vòng khép kín.
        self.assertEqual(ring, [(100.0, 10.0), (105.0, 10.0), (105.0, 20.0), (100.0, 20.0), (100.0, 10.0)])

    def test_geometry_kinds(self):
        geometries = tiny_topology()["objects"]["countries"]["geometries"]
        self.assertEqual(ban_do.geometry_polygons(geometries[0]), [[[0, 1]]])
        self.assertEqual(len(ban_do.geometry_polygons(geometries[1])), 2)
        self.assertEqual(ban_do.geometry_polygons({"type": "Point"}), [])

    def test_build_drops_other_islands_in_paracel_and_spratly_and_antarctica(self):
        report = []
        views = ban_do.build_views(tiny_topology(), {"704": "VN", "156": "CN", "010": "AQ"}, report)
        world = views["the-gioi"]["nuoc"]
        self.assertIn("VN", world)
        self.assertIn("CN", world)
        self.assertNotIn("AQ", world)
        self.assertTrue(any("Hoàng Sa" in line for line in report))
        # Nước B chỉ còn đúng một vòng (đảo ở Hoàng Sa bị bỏ), ở cả hai khung. Việt Nam giữ đảo của mình.
        self.assertEqual(world["CN"].count("M"), 1)
        self.assertEqual(world["VN"].count("M"), 2)
        self.assertEqual(views["viet-nam"]["nuoc"]["CN"].count("M"), 1)
        # Phần đất liền giả của Việt Nam (kinh độ 95 tới 100) nằm ngoài khung Việt Nam nên bị cắt, đảo thì còn.
        self.assertEqual(views["viet-nam"]["nuoc"]["VN"].count("M"), 1)
        for path in world.values():
            self.assertRegex(path, r"^(M-?\d+ -?\d+l[-\d ]+z)+$")


class ProjectionTests(unittest.TestCase):
    def test_equal_earth_known_values(self):
        self.assertEqual(ban_do.equal_earth(0, 0), (0.0, 0.0))
        x, y = ban_do.equal_earth(180, 0)
        self.assertAlmostEqual(x, math.pi / (ban_do.EE_M * ban_do.A1), places=9)
        self.assertEqual(y, 0.0)
        # Ở cực, theta = asin(sqrt(3)/2) = pi/3.
        theta = math.pi / 3
        expected = theta * (ban_do.A1 + ban_do.A2 * theta ** 2 + theta ** 6 * (ban_do.A3 + ban_do.A4 * theta ** 2))
        self.assertAlmostEqual(ban_do.equal_earth(0, 90)[1], expected, places=9)
        self.assertAlmostEqual(ban_do.equal_earth(0, 90)[1], 1.31737, places=4)

    def test_symmetry_and_monotonic(self):
        for lon, lat in ((30, 40), (105.8, 21), (-70, -33)):
            x, y = ban_do.equal_earth(lon, lat)
            self.assertAlmostEqual(ban_do.equal_earth(-lon, lat)[0], -x)
            self.assertAlmostEqual(ban_do.equal_earth(lon, -lat)[1], -y)
        ys = [ban_do.equal_earth(0, lat)[1] for lat in range(-80, 81, 10)]
        self.assertEqual(ys, sorted(ys))

    def test_central_meridian_and_antimeridian(self):
        self.assertAlmostEqual(ban_do.equal_earth(108, 15, lon0=108)[0], 0.0)
        # 180 và -180 ở hai mép, không bị cuộn sang cùng một phía.
        self.assertGreater(ban_do.equal_earth(180, 60)[0], 0)
        self.assertLess(ban_do.equal_earth(-180, 60)[0], 0)
        self.assertAlmostEqual(ban_do.equal_earth(-100, 0, lon0=108)[0], ban_do.equal_earth(152, 0)[0])

    def test_points_land_inside_the_right_frames(self):
        world, vn = ban_do.frame("the-gioi"), ban_do.frame("viet-nam")
        for lat, lon in ((21.03, 105.85), (10.78, 106.70), (16.5, 112.0), (8.64, 111.92)):
            self.assertTrue(ban_do.inside(vn, *ban_do.project(vn, lat, lon)), (lat, lon))
            self.assertTrue(ban_do.inside(world, *ban_do.project(world, lat, lon)), (lat, lon))
        self.assertFalse(ban_do.inside(vn, *ban_do.project(vn, 51.5, -0.13)))
        self.assertTrue(ban_do.inside(world, *ban_do.project(world, 51.5, -0.13)))
        # Hà Nội ở phía bắc (y nhỏ hơn) và phía tây của TP.HCM.
        hn, sg = ban_do.project(vn, 21.03, 105.85), ban_do.project(vn, 10.78, 106.70)
        self.assertLess(hn[1], sg[1])
        self.assertLess(hn[0], sg[0])

    def test_distance(self):
        self.assertAlmostEqual(ban_do.distance_km(21.03, 105.85, 10.78, 106.70), 1140, delta=15)
        self.assertEqual(ban_do.distance_km(1, 2, 1, 2), 0)


class GeometryTests(unittest.TestCase):
    def test_simplify_keeps_ends_and_drops_straight_points(self):
        line = [(0, 0), (1, 0.01), (2, 0), (3, 5), (4, 0)]
        self.assertEqual(ban_do.simplify(line, 0.5), [(0, 0), (2, 0), (3, 5), (4, 0)])
        self.assertEqual(ban_do.simplify([(0, 0), (1, 1)], 5), [(0, 0), (1, 1)])

    def test_clip_ring_to_rectangle(self):
        square = [(-5, -5), (5, -5), (5, 5), (-5, 5)]
        clipped = ban_do.clip_ring(square, 0, 0, 10, 10)
        self.assertEqual(sorted(set(clipped)), [(0, 0), (0, 5), (5, 0), (5, 5)])
        self.assertEqual(ban_do.clip_ring([(20, 20), (30, 20), (30, 30)], 0, 0, 10, 10), [])

    def test_ring_path_is_compact_and_relative(self):
        self.assertEqual(ban_do.ring_path([(0, 0), (10.4, 0), (10, 5.6), (0, 0)]), "M0 0l10 0 0 6z")
        self.assertEqual(ban_do.ring_path([(0, 0), (0.2, 0.1), (0, 0)]), "")

    def test_split_ring_across_antimeridian(self):
        ring = [(170, 60), (-170, 60), (-170, 70), (170, 70), (170, 60)]
        halves = ban_do.split_antimeridian(ring)
        self.assertEqual(len(halves), 2)
        self.assertTrue(all(170 <= lon <= 180 for lon, _ in halves[0]))
        self.assertTrue(all(-180 <= lon <= -170 for lon, _ in halves[1]))


class CommittedFilesTests(unittest.TestCase):
    def test_files_are_small(self):
        total = ban_do.NEN_FILE.stat().st_size + ban_do.CITY_FILE.stat().st_size
        self.assertLess(total, 300 * 1024)

    def test_base_map_has_both_views_and_vietnam(self):
        data = json.loads(ban_do.NEN_FILE.read_text(encoding="utf-8"))["khung"]
        self.assertEqual(set(data), {"the-gioi", "viet-nam"})
        for view in data.values():
            self.assertIn("VN", view["nuoc"])
            self.assertTrue(set(view) >= {"w", "h", "k", "x0", "y0", "lon0", "nuoc"})
        self.assertNotIn("AQ", data["the-gioi"]["nuoc"])
        self.assertGreater(len(data["the-gioi"]["nuoc"]), 150)

    def test_vietnam_view_labels_the_two_archipelagos_as_vietnamese(self):
        view = ban_do.map_view("viet-nam")
        texts = [label["text"] for label in view["labels"]]
        self.assertIn("Quần đảo Hoàng Sa", texts)
        self.assertIn("Quần đảo Trường Sa", texts)
        self.assertEqual(texts.count("(Việt Nam)"), 2)
        self.assertIn("Biển Đông", texts)
        self.assertEqual(len(view["islands"]), len(ban_do.HOANG_SA) + len(ban_do.TRUONG_SA))
        box = ban_do.frame("viet-nam")
        self.assertTrue(all(ban_do.inside(box, x, y) for x, y in view["islands"]))

    def test_map_view_dots_and_highlight(self):
        dots = [{"lat": 21.03, "lon": 105.85, "level": 3, "kind": "a", "label": "Hà Nội"},
                {"lat": 51.5, "lon": -0.13, "level": 1, "kind": "a", "label": "London"}]
        world = ban_do.map_view("the-gioi", dots, highlight=("VN",))
        self.assertEqual(len(world["dots"]), 2)
        self.assertEqual(world["dots"][0]["label"], "Hà Nội")  # Chấm lớn vẽ trước.
        self.assertTrue(world["marked"].startswith("M"))
        self.assertTrue(world["vn_marked"])
        vn = ban_do.map_view("viet-nam", dots)
        self.assertEqual([dot["label"] for dot in vn["dots"]], ["Hà Nội"])
        self.assertEqual(vn["outside"], 1)
        self.assertEqual(vn["marked"], "")
        self.assertLess(ban_do.dot_radius("the-gioi", 1), ban_do.dot_radius("the-gioi", 3))


class CityTableTests(unittest.TestCase):
    def test_search_without_diacritics(self):
        for query, name in (("da lat", "Đà Lạt"), ("Đà Lạt", "Đà Lạt"), ("dalat", "Đà Lạt"), ("sai gon", "TP. Hồ Chí Minh"),
                            ("tphcm", "TP. Hồ Chí Minh"), ("hanoi", "Hà Nội"), ("hoi an", "Hội An"), ("bac kinh", "Bắc Kinh"),
                            ("sa pa", "Sa Pa"), ("oxford", "Oxford"), ("tokyo", "Tokyo")):
            with self.subTest(query=query):
                self.assertEqual(ban_do.search(query)[0].name, name)
        self.assertEqual(ban_do.search(""), [])
        self.assertEqual(ban_do.search("x" * 200), [])

    def test_vietnam_uses_the_34_provinces_from_july_2025(self):
        regions = {city.region for city in ban_do.cities() if city.country == "VN"}
        self.assertEqual(regions, set(ban_do.VN_PROVINCES.values()))
        self.assertEqual(len(ban_do.VN_PROVINCES), 34)
        by_name = {city.name: city for city in ban_do.cities() if city.country == "VN"}
        self.assertEqual(by_name["Vũng Tàu"].region, "TP. Hồ Chí Minh")
        self.assertEqual(by_name["Đà Lạt"].region, "Lâm Đồng")
        self.assertEqual(by_name["Hội An"].region, "Đà Nẵng")
        self.assertEqual(by_name["Quy Nhơn"].region, "Gia Lai")
        # Không còn tiền tố đơn vị hành chính hay chữ Ð (eth).
        for name in by_name:
            self.assertNotRegex(name, r"^(Thị Trấn|Thành [Pp]hố|Huyện|Xã|Quận) ")
            self.assertNotIn("Ð", name)

    def test_offline_reverse_geocoding(self):
        for (lat, lon), name in (((21.0285, 105.8542), "Hà Nội"), ((10.7769, 106.7009), "TP. Hồ Chí Minh"),
                                 ((11.94, 108.44), "Đà Lạt"), ((35.68, 139.76), "Tokyo"), ((51.75, -1.26), "Oxford")):
            city, km = ban_do.nearest(lat, lon)
            self.assertEqual(city.name, name)
            self.assertLess(km, 15)
        self.assertEqual(ban_do.nearest(16.0, 113.0), (None, None))  # Giữa biển.
        self.assertEqual(ban_do.nearest("x", None), (None, None))
        self.assertEqual(ban_do.nearest(95, 0), (None, None))
        self.assertEqual(ban_do.nearest(21.03, 105.85, country="JP"), (None, None))

    def test_find_named_and_labels(self):
        self.assertEqual(ban_do.find_named("Ho Chi Minh City", "VN", 10.8, 106.7).name, "TP. Hồ Chí Minh")
        self.assertEqual(ban_do.find_named("Hanoi", "VN").name, "Hà Nội")
        self.assertIsNone(ban_do.find_named("Hanoi", "JP"))
        self.assertEqual(ban_do.place_label("Hà Nội", "Hà Nội"), "Hà Nội")
        self.assertEqual(ban_do.place_label("Vũng Tàu", "TP. Hồ Chí Minh"), "Vũng Tàu, TP. Hồ Chí Minh")
        self.assertEqual(ban_do.short_name("TP. Hồ Chí Minh"), "TP.HCM")
        self.assertEqual(ban_do.country_name("VN"), "Việt Nam")
        self.assertEqual(ban_do.country_name("GB"), "Anh")
        self.assertEqual(ban_do.country_name("ZZ", "Nơi lạ"), "Nơi lạ")
        self.assertEqual(ban_do.fold("Ðà Lạt"), "da lat")

    def test_table_mentions_its_source(self):
        head = " ".join(ban_do.CITY_FILE.read_text(encoding="utf-8").splitlines()[:3])
        self.assertIn("GeoNames", head)
        self.assertIn("CC BY 4.0", head)

    def test_no_long_dash_in_new_files(self):
        for name in ("ban_do.py", "khach_ghe_tham.py", "noi_da_di.py", "static/ban-do.js",
                     "frontend/styles/pages/ban-do.css", "static/ban-do/thanh-pho.tsv"):
            self.assertNotIn("—", (ROOT / name).read_text(encoding="utf-8"), name)
        self.assertIsNone(re.search(r"style\s*=", (ROOT / "static" / "ban-do.js").read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
