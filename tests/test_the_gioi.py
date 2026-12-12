"""Bảng tin thế giới: script tùy biến dashboard.html (the-gioi/tuy_bien.py) và liên kết từ các trang."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "the-gioi"))
import tuy_bien  # noqa: E402

GOC = """<!DOCTYPE html>
<html lang="en">
  <head>
    <title>Live World Map | World Monitor</title>
    <meta name="robots" content="index, follow" />
    <meta name="application-name" content="World Monitor" />
    <meta property="og:site_name" content="World Monitor" />
  </head>
  <body>
    <div id="app"></div>
    <script type="module" src="/assets/main.js" nonce="wm-static-bootstrap"></script>
  </body>
</html>"""


import json  # noqa: E402

import dich_vi  # noqa: E402
import bam_ten  # noqa: E402
import dich_insights  # noqa: E402
import va_bootstrap  # noqa: E402
import va_llm  # noqa: E402
import va_tieu_de  # noqa: E402


class DichViTest(unittest.TestCase):
    def test_thay_tron_chuoi_ca_hai_dang(self):
        cap = {"Tin tức Trực tiếp": "Tin trực tiếp", 'Nói "a"': 'Nói "b"'}
        goc = 'x={"a":"Tin tức Trực tiếp","b":"Tin tức Trực tiếp hôm nay","c":"Nói \\"a\\""}'
        moi, trung = dich_vi.sua(goc, cap)
        self.assertEqual(trung, 2)
        self.assertIn('"Tin trực tiếp"', moi)
        self.assertIn('"Tin tức Trực tiếp hôm nay"', moi)
        parse = "JSON.parse('" + json.dumps({"a": 'Nói "a"'}, ensure_ascii=False).replace("\\", "\\\\") + "')"
        self.assertIn('Nói \\\\"b\\\\"', dich_vi.sua(parse, cap)[0])

    def test_file_sua_hop_le(self):
        cap = json.loads((ROOT / "the-gioi" / "vi-sua.json").read_text(encoding="utf-8"))
        self.assertGreater(len(cap), 100)
        self.assertFalse([v for v in cap.values() if "\u2014" in v])


class TuyBienTest(unittest.TestCase):
    def setUp(self):
        self.out = tuy_bien.tuy_bien(GOC, "abc123")

    def test_doi_ten_va_chan_lap_chi_muc(self):
        self.assertIn("<title>Bảng tin thế giới | hoangphucle.com (dựa trên World Monitor)</title>", self.out)
        self.assertIn('content="noindex, nofollow"', self.out)
        self.assertIn('og:site_name" content="Bảng tin thế giới"', self.out)

    def test_ghi_nguon_agpl_commit_va_chu_quyen(self):
        self.assertIn("commit gốc abc123", self.out)
        self.assertIn("AGPL-3.0", self.out)
        self.assertIn(tuy_bien.MA_NGUON, self.out)
        self.assertIn("Hoàng Sa và quần đảo Trường Sa là của Việt Nam", self.out)

    def test_script_mac_dinh_chay_truoc_app_va_co_nonce(self):
        mac_dinh = self.out.index("hpl-mac-dinh-v1")
        self.assertLess(mac_dinh, self.out.index('src="/assets/main.js"'))
        self.assertEqual(self.out.count('<script nonce="wm-static-bootstrap">'), 3)
        self.assertIn("q.get('lang')==='en'", self.out)

    def test_an_quang_cao_pro_va_giu_ten_tab(self):
        self.assertIn(".pro-banner,.pro-banner-slot{display:none!important}", self.out)
        self.assertIn("MutationObserver(ten)", self.out)

    def test_khong_tuy_bien_hai_lan(self):
        with self.assertRaises(SystemExit):
            tuy_bien.tuy_bien(self.out, "abc123")

    def test_thieu_nonce_thi_dung(self):
        with self.assertRaises(SystemExit):
            tuy_bien.tuy_bien(GOC.replace('nonce="wm-static-bootstrap"', ""), "abc123")

    def test_khong_co_gach_dai(self):
        for path in (ROOT / "the-gioi").iterdir():
            # vi-sua.json giữ nguyên chữ gốc (có thể có gạch dài) làm khoá để tìm; giá trị mới được soát ở DichViTest.
            if path.is_file() and path.name != "vi-sua.json":
                self.assertNotIn("—", path.read_text(encoding="utf-8"), path.name)


if __name__ == "__main__":
    unittest.main()


class VaLlmTest(unittest.TestCase):
    MAU = (
        'const r = await fetch(u, { body: JSON.stringify({ ...x, model: creds.model, '
        'messages, temperature, max_tokens: 5 }), signal: s });\n'
        'fetch(u, { body: JSON.stringify({ model, messages: [{ content: "a ) { temperature: 1" }], '
        'temperature: 0.3, top_p: 0.9 }) });\n'
        'JSON.stringify({ a: 1 });\n'
    )

    def test_va_dung_cho_co_temperature(self):
        moi, dem = va_llm.va(self.MAU)
        self.assertEqual(dem, 2)
        self.assertEqual(moi.count("JSON.stringify(hplBoNhiet({"), 2)
        self.assertIn("JSON.stringify({ a: 1 })", moi)
        self.assertIn("function hplBoNhiet", moi)
        self.assertEqual(va_llm.va(moi)[1], 0)

    def test_nang_tran_token_tom_tat(self):
        moi, dem = va_llm.va("var SUMMARY_MAX_TOKENS = 100;\nx();")
        self.assertEqual(dem, 1)
        self.assertIn("? 300 : 100;", moi)
        self.assertNotIn("function hplBoNhiet", moi)
        self.assertEqual(va_llm.va(moi)[1], 0)

    def test_bo_nhiet_chi_voi_claude(self):
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        moi, _ = va_llm.va(self.MAU)
        ham = moi[moi.index("function hplBoNhiet"):]
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "t.mjs"
            f.write_text(ham + 'console.log(JSON.stringify([hplBoNhiet({model:"claude-sonnet-5-5",temperature:1,top_p:1,a:2}),'
                         'hplBoNhiet({model:"gpt-5",temperature:1,top_p:1})]))', encoding="utf-8")
            ra = subprocess.run([node, str(f)], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(ra), [{"model": "claude-sonnet-5-5", "a": 2}, {"model": "gpt-5", "temperature": 1, "top_p": 1}])

    def test_khong_co_mau_thi_loi(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "a.js").write_text("const x = JSON.stringify({ a: 1 });", encoding="utf-8")
            self.assertEqual(va_llm.main(["va_llm.py", t, t + "/ra"]), 1)
            (Path(t) / "b.js").write_text(self.MAU, encoding="utf-8")
            self.assertEqual(va_llm.main(["va_llm.py", t, t + "/ra"]), 1)
            self.assertEqual(va_llm.main(["va_llm.py", t, t + "/ra", "2"]), 0)
            self.assertIn("hplBoNhiet", (Path(t) / "ra" / "b.js").read_text(encoding="utf-8"))


class VaNgonNguAiTest(unittest.TestCase):
    MAU = (
        'const langInstruction = x ? `\nIMPORTANT: Write the summary in ${translateLanguageName(opts.lang)}.` : "";\n'
        'const p = `- No speculation.${lang === "fr" ? "\\n- IMPORTANT: You MUST respond ENTIRELY in French language." : ""}`;\n'
        'const version2 = opts.lang === "en" ? "v13" : "v10";\n'
        'const premiumVersion = opts.lang === "en" ? "v14" : "v11";\n'
        'const a = `x\n- Lead with the insight, no filler or elaboration`;\n'
        'const c = `x\n- If intelligence context is provided, use it only if it relates to your chosen headline`;\n'
        'x({ temperature: 0.4,\n        maxTokens: 1100,\n        timeoutMs: UPSTREAM_TIMEOUT_MS,\n        systemAppend: frameworkRaw || void 0 });\n'
        'f(JSON.stringify(hplBoNhiet({ model: m,\n              temperature,\n              max_tokens: maxTokens\n            })));\n'
        'var CACHE_VERSION = "v13";\nvar K = `summary:${CACHE_VERSION}:x`;\n'
        'const b = { messages: m, max_tokens: SUMMARY_MAX_TOKENS,\n  top_p: 0.9 };\n'
    )

    def test_va_du_bon_cho_va_khong_va_hai_lan(self):
        moi, dem = va_llm.va(self.MAU)
        self.assertEqual(dem, 10)
        self.assertIn('opts.stage === "country-intel-brief" ? hplTomTatKhongNghi()', moi)
        self.assertIn('? 4000 : 1100,', moi)
        self.assertIn('var CACHE_VERSION = "v13vi";', moi)
        self.assertEqual(moi.count("elaboration${langInstruction}`;"), 1)
        self.assertEqual(moi.count("chosen headline${langInstruction}`;"), 1)
        self.assertIn("max_tokens: SUMMARY_MAX_TOKENS, ...hplTomTatKhongNghi(),", moi)
        self.assertEqual(moi.count("function hplTomTatKhongNghi"), 1)
        self.assertIn("${hplPhongVan(opts.lang)}", moi)
        self.assertIn('hplPhongVan(lang, "\\n- IMPORTANT: ")', moi)
        self.assertIn('"v10vi2"', moi)
        self.assertIn('"v11vi2"', moi)
        self.assertEqual(moi.count("function hplPhongVan"), 1)
        self.assertEqual(moi.count("function hplTieuDeVi"), 1)
        self.assertIn('+ hplTieuDeVi(lang)}', moi)
        self.assertEqual(va_llm.va(moi)[1], 0)

    def test_van_phong_chi_ap_cho_tieng_viet_va_khong_gach_dai(self):
        import shutil
        import subprocess
        import tempfile
        self.assertNotIn("\u2014", va_llm.PHONG_VAN)
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        moi, _ = va_llm.va(self.MAU)
        ham = moi[moi.index("function hplPhongVan"):]
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "t.mjs"
            f.write_text(ham + 'console.log(JSON.stringify([hplPhongVan("vi"),hplPhongVan("en"),hplPhongVan("fr"),'
                         'hplPhongVan("vi","\\n- X: ")]))', encoding="utf-8")
            ra = json.loads(subprocess.run([node, str(f)], capture_output=True, text=True, check=True).stdout)
        self.assertIn("Vietnamese", ra[0])
        self.assertEqual(ra[1:3], ["", ""])
        self.assertTrue(ra[3].startswith("\n- X: Write entirely in natural Vietnamese"))


class BamTenTest(unittest.TestCase):
    HTML = '<html><head><title>x</title></head><body><script type="module" src="/assets/main.js"></script></body></html>'

    def dung(self, t, tham_chieu=True):
        t = Path(t)
        (t / "da").mkdir()
        (t / "goc").mkdir()
        (t / "da" / "locale-vi-AB.js").write_text("export default {a:1}", encoding="utf-8")
        (t / "goc" / "i18n-CD.js").write_text('import("./locale-vi-AB.js")' if tham_chieu else "x", encoding="utf-8")
        return t / "da", t / "goc"

    def test_chep_ten_moi_giu_ten_cu_va_chen_import_map(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            da, goc = self.dung(t)
            html, ds = bam_ten.lam(self.HTML, da, goc)
            cu, moi = ds[0]
            self.assertRegex(moi, r"^locale-vi-AB\.hpl-[0-9a-f]{8}\.js$")
            self.assertTrue((da / cu).exists())
            self.assertEqual((da / moi).read_bytes(), (da / cu).read_bytes())
            im = html.index('type="importmap"')
            self.assertLess(im, html.index('type="module"'))
            self.assertIn('nonce="wm-static-bootstrap"', html[im - 10: im + 60])
            self.assertIn(f'"/assets/{cu}":"/assets/{moi}"', html)

    def test_ten_doi_theo_noi_dung(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            da, goc = self.dung(t)
            m1 = bam_ten.ten_moi(da / "locale-vi-AB.js")
            (da / "locale-vi-AB.js").write_text("export default {a:2}", encoding="utf-8")
            self.assertNotEqual(m1, bam_ten.ten_moi(da / "locale-vi-AB.js"))

    def test_loi_khi_khong_co_tham_chieu_hoac_da_co_import_map(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            da, goc = self.dung(t, tham_chieu=False)
            with self.assertRaises(SystemExit):
                bam_ten.lam(self.HTML, da, goc)
        with tempfile.TemporaryDirectory() as t:
            da, goc = self.dung(t)
            with self.assertRaises(SystemExit):
                bam_ten.lam(self.HTML.replace("<head>", '<head><script type="importmap">{}</script>'), da, goc)
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "da").mkdir()
            with self.assertRaises(SystemExit):
                bam_ten.lam(self.HTML, Path(t) / "da", Path(t))


class VaBootstrapTest(unittest.TestCase):
    MAU = (
        'var BOOTSTRAP_CACHE_KEYS2 = {\n  flightDelays: "x",\n  insights: "news:insights:v1",\n  predictions: "y"\n};\n'
        'var ON_DEMAND_KEY_NAMES = /* @__PURE__ */ new Set([\n  "gridDisruptionClock",\n  "a"\n]);\n'
        'var ON_DEMAND_CACHE_PROFILES = {\n  gridDisruptionClock: {\n    browser: "b"\n  }\n};\n'
    )

    def test_va_ba_cho_va_khong_va_hai_lan(self):
        moi, dem = va_bootstrap.va(self.MAU)
        self.assertEqual(dem, 3)
        self.assertIn('insightsVi: "news:insights:v1:vi",', moi)
        self.assertIn('new Set([\n  "insightsVi",\n  "gridDisruptionClock"', moi)
        self.assertIn("ON_DEMAND_CACHE_PROFILES = {\n  insightsVi: {", moi)
        self.assertEqual(va_bootstrap.va(moi)[1], 0)

    def test_so_cho_sai_thi_loi_va_khong_ghi(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "bootstrap.js").write_text("var x = 1;", encoding="utf-8")
            self.assertEqual(va_bootstrap.main(["x", t, t + "/ra"]), 1)
            self.assertFalse((Path(t) / "ra").exists())
            (Path(t) / "bootstrap.js").write_text(self.MAU, encoding="utf-8")
            self.assertEqual(va_bootstrap.main(["x", t, t + "/ra"]), 0)
            self.assertIn("insightsVi", (Path(t) / "ra" / "bootstrap.js").read_text(encoding="utf-8"))
            self.assertEqual(va_bootstrap.main(["x", t + "/ra", t + "/ra2"]), 1)


class DichInsightsTest(unittest.TestCase):
    GOC = {"_seed": {"state": "OK"}, "data": {
        "worldBrief": "Brent rose 4.2% to $84.10 [1][2]. The Fed held rates [3].",
        "briefStoryLines": [{"n": 1, "text": "Oil jumped 4.2%. [1]"}, {"n": 2, "text": "The Fed held. [3]"}],
        "generatedAt": "2026-12-13T01:00:00.000Z", "topStories": [{"primaryTitle": "Keep me"}]}}
    DONG = ["Oil jumped 4.2%. [1]", "The Fed held. [3]"]

    def ra_tot(self):
        return {"worldBrief": "Giá dầu Brent tăng 4,2% lên 84,10 USD [1][2]. Fed giữ nguyên lãi suất [3].",
                "lines": ["Giá dầu tăng 4,2%. [1]", "Fed giữ lãi suất. [3]"]}

    def test_ban_dich_tot_qua_kiem(self):
        brief, dong = dich_insights.kiem_ban_dich(self.GOC["data"]["worldBrief"], self.DONG, self.ra_tot())
        self.assertIn("4,2%", brief)
        self.assertEqual(len(dong), 2)

    def test_ban_dich_hong_bi_tu_choi(self):
        goc = self.GOC["data"]["worldBrief"]
        xau = [
            dict(self.ra_tot(), worldBrief="Giá dầu tăng 5% lên 84,10 USD [1][2]. Fed giữ lãi suất [3]."),
            dict(self.ra_tot(), worldBrief="Giá dầu tăng 4,2% lên 84,10 USD [1]. Fed giữ lãi suất [3]."),
            dict(self.ra_tot(), lines=["chỉ một dòng. [1]"]),
            dict(self.ra_tot(), lines=["", "Fed giữ lãi suất. [3]"]),
            {"worldBrief": 5, "lines": []},
        ]
        for ra in xau:
            with self.assertRaises(ValueError):
                dich_insights.kiem_ban_dich(goc, self.DONG, ra)

    def test_bo_gach_dai(self):
        ra = self.ra_tot()
        ra["worldBrief"] = ra["worldBrief"].replace("Fed", "Fed \u2014 ngân hàng trung ương Mỹ \u2014")
        brief, _ = dich_insights.kiem_ban_dich(self.GOC["data"]["worldBrief"], self.DONG, ra)
        self.assertNotIn("\u2014", brief)

    def test_lap_ban_vi_giu_phan_con_lai_va_khong_sua_goc(self):
        goc = json.loads(json.dumps(self.GOC))
        ban = dich_insights.lap_ban_vi(self.GOC, "Tóm tắt", ["Một. [1]", "Hai. [3]"])
        self.assertEqual(self.GOC, goc)
        self.assertEqual(ban["data"]["worldBrief"], "Tóm tắt")
        self.assertEqual(ban["data"]["briefStoryLines"][1], {"n": 2, "text": "Hai. [3]"})
        self.assertEqual(ban["data"]["generatedAt"], self.GOC["data"]["generatedAt"])
        self.assertEqual(ban["data"]["topStories"], self.GOC["data"]["topStories"])
        self.assertEqual(ban["_seed"], self.GOC["_seed"])

    def chay(self, ban_dich, co_vi=None):
        """Chạy dich_insights.chay với Redis và API giả; trả về (mã, các lệnh Redis đã gửi)."""
        lenh = []

        def redis(cmd, token):
            lenh.append(cmd)
            if cmd[0] == "GET":
                return json.dumps(self.GOC) if cmd[1] == dich_insights.KHOA_GOC else co_vi
            return "OK"

        goc_redis, goc_dich, goc_ngu = dich_insights.goi_redis, dich_insights.dich, dich_insights.time.sleep
        dich_insights.goi_redis, dich_insights.dich = redis, ban_dich
        dich_insights.time.sleep = lambda s: None
        try:
            ma = dich_insights.chay({"REDIS_TOKEN": "t", "ANTHROPIC_API_KEY": "k"})
        finally:
            dich_insights.goi_redis, dich_insights.dich, dich_insights.time.sleep = goc_redis, goc_dich, goc_ngu
        return ma, lenh

    def test_chay_ghi_khoa_rieng_va_khong_dong_khoa_goc(self):
        ma, lenh = self.chay(lambda *a: self.ra_tot())
        self.assertEqual(ma, 0)
        ghi = [c for c in lenh if c[0] != "GET"]
        self.assertEqual(len(ghi), 1)
        self.assertEqual(ghi[0][:2], ["SET", dich_insights.KHOA_VI])
        self.assertEqual(ghi[0][3:], ["EX", dich_insights.SONG])
        self.assertIn("4,2%", ghi[0][2])

    def test_loi_dich_thi_bo_qua_khong_ghi(self):
        def hong(*a):
            raise OSError("mất mạng")
        ma, lenh = self.chay(hong)
        self.assertEqual(ma, 0)
        self.assertEqual([c for c in lenh if c[0] != "GET"], [])
        ma, lenh = self.chay(lambda *a: dict(self.ra_tot(), worldBrief="sai số 99 [1][2]. [3]"))
        self.assertEqual([c for c in lenh if c[0] != "GET"], [])

    def test_da_khop_generated_at_thi_khong_dich_lai(self):
        khop = json.dumps({"data": {"generatedAt": self.GOC["data"]["generatedAt"]}})
        ma, lenh = self.chay(lambda *a: self.fail("không được gọi API"), co_vi=khop)
        self.assertEqual(ma, 0)
        self.assertEqual([c for c in lenh if c[0] != "GET"], [])

    def test_doc_env_khong_in_va_bo_ngoac(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / ".env"
            f.write_text('# x\nA=1\nB="hai ba"\nC=\n', encoding="utf-8")
            self.assertEqual(dich_insights.doc_env(str(f)), {"A": "1", "B": "hai ba", "C": ""})
            self.assertEqual(dich_insights.doc_env(t + "/khong-co"), {})


class InsightsViClientTest(unittest.TestCase):
    """Chạy đoạn script bọc fetch trong node với fetch, location, localStorage giả."""

    def chay(self, lang_query, luu, en_gen, vi_gen, vi_ok=True):
        import shutil
        import subprocess
        import tempfile
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        mo = {"loi": None}
        ma = f"""
const calls=[];
const body=(o)=>new Response(JSON.stringify(o),{{status:200,headers:{{'content-type':'application/json'}}}});
globalThis.location={{search:{json.dumps(lang_query)}}};
globalThis.localStorage={{getItem:(k)=>({json.dumps(luu)})}};
globalThis.fetch=async(u)=>{{calls.push(String(u));
 if(String(u).includes('insightsVi')) return {'body({"data":{"insightsVi":{"generatedAt":"%s","worldBrief":"VI"}}})' % vi_gen if vi_ok else 'new Response("",{status:503})'};
 return body({{data:{{insights:{{generatedAt:"{en_gen}",worldBrief:"EN"}},other:1}}}});}};
globalThis.window=globalThis;
{tuy_bien.INSIGHTS_VI}
(async()=>{{
 const r=await fetch('/api/bootstrap?tier=fast&public=1');const j=await r.json();
 const r2=await fetch('/api/news/v1/x');
 console.log(JSON.stringify({{brief:j.data.insights.worldBrief,other:j.data.other,calls}}));
}})();
"""
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "t.mjs"
            f.write_text(ma, encoding="utf-8")
            ra = subprocess.run([node, str(f)], capture_output=True, text=True, check=True).stdout
        return json.loads(ra)

    def test_vi_cung_generated_at_thi_thay_ban_viet(self):
        ra = self.chay("", None, "t1", "t1")
        self.assertEqual(ra["brief"], "VI")
        self.assertEqual(ra["other"], 1)
        self.assertTrue(any("insightsVi" in c for c in ra["calls"]))

    def test_lech_gio_hoac_loi_thi_giu_tieng_anh(self):
        self.assertEqual(self.chay("", None, "t1", "t0")["brief"], "EN")
        self.assertEqual(self.chay("", None, "t1", "t1", vi_ok=False)["brief"], "EN")

    def test_tieng_anh_khong_dung_vao_fetch(self):
        ra = self.chay("?lang=en", None, "t1", "t1")
        self.assertEqual(ra["brief"], "EN")
        self.assertFalse(any("insightsVi" in c for c in ra["calls"]))
        self.assertEqual(self.chay("", "en", "t1", "t1")["brief"], "EN")


class VaTieuDeTest(unittest.TestCase):
    MAU = (
        'import{e as l}from"./s.js";const T=new Set(["SITUATION NOW","KEY RISKS","OUTLOOK","WATCH ITEMS"]);'
        'function O(r){const e=r.replace(/:$/,"").trim();return T.has(e.toUpperCase())?!0:'
        '/^WHAT THIS MEANS FOR \\S/.test(e)&&e===e.toUpperCase()}'
        'function k(r,e){return e&&/^WHAT THIS MEANS FOR\\b/i.test(r)?`What this means for ${l(e)}`:u(r)}'
        'else if(n.startsWith("NEXT ")){const i=n.indexOf(":")}'
    )

    def test_va_bon_cho(self):
        moi, dem = va_tieu_de.va(self.MAU)
        self.assertEqual(dem, 4)
        for chu in ("TÌNH HÌNH HIỆN TẠI", "RỦI RO CHÍNH", "TRIỂN VỌNG", "ĐIỂM CẦN THEO DÕI", "TÁC ĐỘNG ĐỐI VỚI", "GIỜ TỚI"):
            self.assertIn(chu, moi)
        self.assertEqual(va_tieu_de.va(moi)[1], 0)

    def test_bo_tieu_de_trong_prompt_khop_voi_client(self):
        for chu in ("TÌNH HÌNH HIỆN TẠI", "RỦI RO CHÍNH", "TRIỂN VỌNG", "ĐIỂM CẦN THEO DÕI", "TÁC ĐỘNG ĐỐI VỚI X", "24 GIỜ TỚI:"):
            self.assertIn(chu, va_llm.TIEU_DE_VI)
        self.assertNotIn("\u2014", va_llm.TIEU_DE_VI)

    def test_loi_khi_so_cho_sai(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "format-intel-brief-AB.js").write_text("SITUATION NOW", encoding="utf-8")
            self.assertEqual(va_tieu_de.main(["x", t, t + "/ra"]), 1)
            self.assertFalse((Path(t) / "ra").exists())
            (Path(t) / "format-intel-brief-AB.js").write_text(self.MAU, encoding="utf-8")
            self.assertEqual(va_tieu_de.main(["x", t, t + "/ra"]), 0)
            self.assertTrue((Path(t) / "ra" / "format-intel-brief-AB.js").exists())
