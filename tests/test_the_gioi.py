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
    <script data-wm-prepaint>(function(){try{var h=location.hostname;var v;if(h.startsWith('tech.'))v='tech';if(!v&&(h==='localhost'||h==='127.0.0.1'||'__TAURI_INTERNALS__' in window))v=localStorage.getItem('worldmonitor-variant');}catch(e){}})()</script>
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
import tempfile  # noqa: E402

import dich_vi  # noqa: E402
import bam_ten  # noqa: E402
import dich_insights  # noqa: E402
import va_bootstrap  # noqa: E402
import va_llm  # noqa: E402
import va_tieu_de  # noqa: E402
import va_bien_the  # noqa: E402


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

    def test_thay_literal_nhay_don(self):
        goc = """x={t:'"{{term}}" Xu hướng',u:'khác'}"""
        moi, trung = dich_vi.sua(goc, {'"{{term}}" Xu hướng': '"{{term}}" đang nổi lên'})
        self.assertEqual(trung, 1)
        self.assertEqual(moi, """x={t:'"{{term}}" đang nổi lên',u:'khác'}""")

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
        mac_dinh = self.out.index("hpl-mac-dinh-v2")
        self.assertLess(mac_dinh, self.out.index('src="/assets/main.js"'))
        self.assertEqual(self.out.count('<script nonce="wm-static-bootstrap">'), 7)
        self.assertIn("q.get('lang')==='en'", self.out)

    def test_an_quang_cao_pro_va_giu_ten_tab(self):
        self.assertIn(".pro-banner,.pro-banner-slot,", self.out)
        self.assertIn(".auth-widget-mount", self.out)
        self.assertIn(".analyst-hud-dock", self.out)
        self.assertIn("{display:none!important}", self.out)
        self.assertIn("MutationObserver(ten)", self.out)

    def test_bien_the_chon_bang_tham_so_va_prepaint(self):
        self.assertIn("get('variant')", self.out)
        self.assertIn("window.hplBienThe", self.out)
        # prepaint của bản gốc phải đọc biến thể đã chọn trước khi đọc tên miền localhost
        self.assertLess(self.out.index("v=window.hplBienThe"), self.out.index("h==='localhost'"))
        # mặc định bố cục tài chính chỉ áp cho bản chính
        self.assertIn("window.hplBienThe==='full'&&!L.getItem('hpl-mac-dinh-v2')", self.out)

    def test_dai_ghi_cong_nam_ngoai_app(self):
        self.assertIn("--hpl-dai-h", self.out)
        self.assertIn("#app{top:0!important;bottom:var(--hpl-dai-h)", self.out)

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


class VaBienTheTest(unittest.TestCase):
    CHUNK_VARIANT = ('const ve=(()=>{var t;const e=(t=window.location)==null?void 0:t.hostname;if(!e)return U;'
                     'if(e.startsWith("tech."))return"tech";return"full"})();')
    CHUNK_URL = ('hP={full:"https://www.worldmonitor.app/dashboard",tech:"https://tech.worldmonitor.app/dashboard",'
                 'finance:"https://finance.worldmonitor.app/dashboard",commodity:"https://commodity.worldmonitor.app/dashboard",'
                 'energy:"https://energy.worldmonitor.app/dashboard",happy:"https://happy.worldmonitor.app/dashboard"};')

    CHUNK_NAV = 'const s=t.href||((a=Iy[e])==null?void 0:a.url);if(!s)return"blocked";'

    def test_va_menu_dien_thoai(self):
        b, n = va_bien_the.va(self.CHUNK_NAV)
        self.assertEqual(n, 1)
        self.assertEqual(b, 'const s=t.href||"/?variant="+e;if(!s)return"blocked";')

    def test_va_hai_chunk(self):
        a, n = va_bien_the.va(self.CHUNK_VARIANT)
        self.assertEqual(n, 1)
        self.assertLess(a.index("window.hplBienThe"), a.index('startsWith("tech.")'))
        b, n = va_bien_the.va(self.CHUNK_URL)
        self.assertEqual(n, 1)
        self.assertIn('tech:"/?variant=tech"', b)
        self.assertNotIn("worldmonitor.app", b)
        self.assertEqual(va_bien_the.va(a)[1], 0)

    def test_thieu_mau_thi_dung(self):
        import io
        import contextlib
        with tempfile.TemporaryDirectory() as t:
            goc = Path(t) / "goc"
            goc.mkdir()
            (goc / "theme-colors-AB.js").write_text(self.CHUNK_VARIANT, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(va_bien_the.main(["x", str(goc), str(Path(t) / "ra")]), 1)
            (goc / "App-AB.js").write_text(self.CHUNK_URL + self.CHUNK_NAV, encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(va_bien_the.main(["x", str(goc), str(Path(t) / "ra")]), 0)
            self.assertTrue((Path(t) / "ra" / "App-AB.js").exists())


import va_dang_nhap  # noqa: E402
import va_khach  # noqa: E402

APP_MAU = ('x;gateReasonFor(e,t,s){const a=WEB.has(e)||this.ctx.isDesktopApp&&e==="telegram-intel";let i=wy(t,a);'
           'return i===he.NONE&&dP.has(e)?1:0};y=new u({getVariant:()=>N,isPro:()=>te(Z()),getTier:()=>1});')


class VaDangNhapTest(unittest.TestCase):
    def test_va_hai_cho_va_khong_va_hai_lan(self):
        moi, dem = va_dang_nhap.va(APP_MAU)
        self.assertEqual(dem, 2)
        self.assertIn('let i=wy(t,a);if(e==="chat-analyst"&&window.hplAnalyst===!0)i="none";', moi)
        self.assertIn("isPro:()=>te(Z())||window.hplAnalyst===!0,getTier:", moi)
        self.assertEqual(va_dang_nhap.va(moi), (moi, 0))

    def test_va_len_ban_da_va_bien_the_va_loi_khi_thieu_mau(self):
        with tempfile.TemporaryDirectory() as t:
            goc, ra = Path(t) / "goc", Path(t) / "ra"
            goc.mkdir()
            ra.mkdir()
            (goc / "App-abc.js").write_text(APP_MAU, encoding="utf-8")
            (ra / "App-abc.js").write_text("/*bien the*/" + APP_MAU, encoding="utf-8")
            self.assertEqual(va_dang_nhap.main(["x", str(goc), str(ra)]), 0)
            ket = (ra / "App-abc.js").read_text(encoding="utf-8")
            self.assertTrue(ket.startswith("/*bien the*/"))
            self.assertIn("hplAnalyst", ket)
            (goc / "App-abc.js").write_text(APP_MAU.replace("isPro:", "laPro:"), encoding="utf-8")
            (ra / "App-abc.js").unlink()
            self.assertEqual(va_dang_nhap.main(["x", str(goc), str(ra)]), 1)


class VaKhachTest(unittest.TestCase):
    CLERK = 'function Ne(e){if(!i&&!h){typeof document<"u"&&j("Sign-in is not available in this build.",6e3);return}const t=1}'
    CLERK2 = 'function Be(e){if(!a&&!b)return typeof document<"u"&&J("Sign-in is not available in this build.",6e3),Promise.resolve();const t=1}'
    INTEL = 'a.catch(()=>{window.open("https://worldmonitor.app/pro","_blank","noopener,noreferrer")});b.catch(()=>{window.open("https://worldmonitor.app/pro","_blank","noopener,noreferrer")})'
    APP = 'typeof window<"u"?(window.open("https://www.worldmonitor.app/pro#pricing","_blank","noopener,noreferrer"),!0):!1'

    def test_va_ba_mau(self):
        moi, n = va_khach.va(self.CLERK)
        self.assertEqual(n, 1)
        self.assertIn('location.href="/hpl/dang-nhap";return}', moi)
        self.assertNotIn("not available", moi)
        moi, n = va_khach.va(self.CLERK2)  # dạng của bản gốc mới: tên hàm khác, kết bằng Promise.resolve()
        self.assertEqual(n, 1)
        self.assertIn('return location.href="/hpl/dang-nhap",Promise.resolve();', moi)
        moi, n = va_khach.va(self.INTEL)
        self.assertEqual((n, "worldmonitor" in moi), (2, False))
        moi, n = va_khach.va(self.APP)
        self.assertEqual((n, "worldmonitor" in moi), (1, False))
        self.assertEqual(va_khach.va(moi)[1], 0)  # vá rồi thì không vá nữa

    def test_nang_tran_theo_doi_va_lien_ket_chia_se(self):
        sao = 'x={},Ds=3,Gn="wm-followed-countries-v1",y=3'
        moi, n = va_khach.va(sao)
        self.assertEqual((n, moi), (1, 'x={},Ds=1000,Gn="wm-followed-countries-v1",y=3'))
        self.assertEqual(va_khach.va(moi)[1], 0)
        chia = 'return i,`${M()}/api/story?${l.toString()}`}'
        moi, n = va_khach.va(chia)
        self.assertEqual((n, moi), (1, 'return i,location.origin+"/?country="+l.get("c")}'))

    def test_main_dem_cho_va_va_tiep_len_file_da_co(self):
        with tempfile.TemporaryDirectory() as t:
            goc, ra = Path(t) / "goc", Path(t) / "ra"
            goc.mkdir()
            ra.mkdir()
            (goc / "clerk-a.js").write_text(self.CLERK, encoding="utf-8")
            (goc / "panels-intel-a.js").write_text(self.INTEL, encoding="utf-8")
            (goc / "App-a.js").write_text("x=1;" + self.APP, encoding="utf-8")
            (ra / "App-a.js").write_text("/*bien the*/" + self.APP, encoding="utf-8")  # va_bien_the đã ghi trước
            self.assertEqual(va_khach.main(["x", str(goc), str(ra), "4"]), 0)
            self.assertTrue((ra / "App-a.js").read_text(encoding="utf-8").startswith("/*bien the*/"))
            self.assertNotIn("worldmonitor", (ra / "App-a.js").read_text(encoding="utf-8"))
            self.assertIn("/hpl/dang-nhap", (ra / "clerk-a.js").read_text(encoding="utf-8"))
            (goc / "clerk-a.js").write_text(self.CLERK.replace("Sign-in is not", "Sign-in may not"), encoding="utf-8")
            (ra / "clerk-a.js").unlink()
            self.assertEqual(va_khach.main(["x", str(goc), str(ra), "4"]), 1)  # bản gốc đổi: dừng
            # Đủ số chỗ nhờ chỗ khác nhưng hộp Clerk không vá được thì vẫn dừng (số chỗ trùng không che lỗi này).
            (goc / "panels-b.js").write_text(self.APP, encoding="utf-8")
            self.assertEqual(va_khach.main(["x", str(goc), str(ra), "4"]), 1)


class DangNhapClientTest(unittest.TestCase):
    """Chạy script đăng nhập và script dịch thêm của tuy_bien.py trong node với DOM giả tối thiểu."""

    DOM = r"""
class Cls{constructor(){this.s=new Set()}add(c){this.s.add(c)}remove(c){this.s.delete(c)}toggle(c,on){on?this.s.add(c):this.s.delete(c)}contains(c){return this.s.has(c)}}
class El{constructor(tag,id){this.tagName=tag;this.id=id||'';this.children=[];this.classList=new Cls();this.dataset={};this.textContent='';this.parentNode=null;this.ls={}}
 set className(v){String(v).split(' ').forEach(c=>this.classList.add(c))}get className(){return [...this.classList.s].join(' ')}
 appendChild(c){c.parentNode=this;this.children.push(c);return c}insertBefore(c,ref){c.parentNode=this;this.children.push(c);return c}
 setAttribute(k,v){this.at=this.at||{};this.at[k]=v}getAttribute(k){return (this.at||{})[k]}querySelector(sel){const w=(e)=>{for(const c of e.children){if(c.matches(sel))return c;const r=w(c);if(r)return r}return null};return w(this)}
 contains(t){let e=t;while(e){if(e===this)return true;e=e.parentNode}return false}
 addEventListener(k,f){this.ls[k]=f}closest(sel){let e=this;while(e){if(e.matches(sel))return e;e=e.parentNode}return null}
 matches(sel){return sel.split(',').some(s=>s.startsWith('#')?this.id===s.slice(1):s.startsWith('.')?this.classList.contains(s.slice(1)):s.startsWith('[')?this.dataset.softWallAction===s.split('"')[1]:false)}}
const bars=[];
const all={};const head=new El('DIV','hdr');
const auth=new El('SPAN','authWidgetMount');head.appendChild(auth);const mb=new El('DIV','');mb.classList.add('mobile-menu-account');
const body=new El('BODY');body.appendChild(head);body.appendChild(mb);
const listeners={};
globalThis.document={cookie:COOKIE,readyState:'complete',documentElement:new El('HTML'),body,
 addEventListener:(k,f)=>{listeners[k]=f},
 getElementById:(id)=>{const walk=(e)=>{if(e.id===id)return e;for(const c of e.children){const r=walk(c);if(r)return r}return null};return walk(body)},
 querySelector:(s)=>s==='.mobile-menu-account'?mb:s.startsWith('.cdp-follow-btn-host')?(globalThis.host||null):null,
 querySelectorAll:(s)=>s==='.cdp-follow-capture-bar'?bars:[],
 createElement:(t)=>new El(t.toUpperCase())};
globalThis.MutationObserver=class{observe(){}disconnect(){}};
globalThis.location={search:'',href:'/',reload(){}};
globalThis.localStorage={getItem:()=>null};
globalThis.window=globalThis;
const calls=[];globalThis.sessionStorage={d:{},getItem(k){return this.d[k]||null},setItem(k,v){this.d[k]=String(v)},removeItem(k){delete this.d[k]}};
globalThis.fetch=async(u,o)=>{calls.push([String(u),o&&o.method||'GET',o&&o.headers||{}]);
 if(u==='/hpl/toi')return new Response(JSON.stringify(TOI),{status:200});
 if(u==='/hpl/theo-doi'){const b=JSON.parse(o.body);if(globalThis.TD_FAIL)return new Response(JSON.stringify({loi:'Bạn đang theo dõi tối đa 10 nước.'}),{status:409});
  const l=globalThis.tdl=globalThis.tdl||(TOI.theo_doi||[]).slice();const i=l.indexOf(b.nuoc);if(b.theo&&i<0)l.push(b.nuoc);if(!b.theo&&i>=0)l.splice(i,1);
  return new Response(JSON.stringify({ok:true,theo_doi:l,kenh_tin:TOI.kenh_tin}),{status:200})}
 if(u==='/api/chat-analyst')return new Response(JSON.stringify({error:'QUOTA',loi:'Bạn đã dùng hết 5 lượt'}),{status:429});
 return new Response('{}',{status:200})};
"""

    BAR = r"""
globalThis.host=new El('SPAN');host.classList.add('cdp-follow-btn-host');host.dataset.country='MM';
const bar=new El('DIV');bar.classList.add('cdp-follow-capture-bar');const copy=new El('DIV');
const nm=new El('SPAN');nm.classList.add('wm-follow-prompt-name');nm.textContent='Myanmar';
const tg=new El('SPAN');tg.classList.add('wm-follow-prompt-tag');tg.textContent='Free';
const me=new El('DIV');me.classList.add('wm-follow-prompt-meta');me.textContent='Weekly updates by email';
const cta=new El('BUTTON');cta.dataset.softWallAction='cta';cta.textContent='Follow';
copy.appendChild(nm);copy.appendChild(tg);copy.appendChild(me);bar.appendChild(copy);bar.appendChild(cta);bars.push(bar);
const nhan=()=>({cta:cta.textContent,meta:me.textContent,tag:tg.textContent,lbl:cta.getAttribute('aria-label')});
const bam=()=>listeners.click({target:cta,preventDefault(){},stopImmediatePropagation(){}});
const cho=(ms=30)=>new Promise(r=>setTimeout(r,ms));
"""

    def chay(self, cookie, toi, sau="", truoc=""):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        ma = (self.DOM.replace("COOKIE", json.dumps(cookie)).replace("TOI", json.dumps(toi)) + truoc + tuy_bien.DANG_NHAP + sau)
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "t.mjs"
            f.write_text(ma, encoding="utf-8")
            return subprocess.run([node, str(f)], capture_output=True, text=True, check=True).stdout

    NHO_CHO = r"""
const nghe={};globalThis.addEventListener=(k,f)=>{nghe[k]=f};let thay=null;
location.pathname='/';location.replace=(u)=>{thay=u};
"""

    def test_nho_cho_dang_xem_khi_roi_trang_luc_chua_dang_nhap(self):
        ra = self.chay("", {"dang_nhap": False}, r"""
location.search='?variant=finance&country=VN';nghe.pagehide();
console.log(JSON.stringify({luu:JSON.parse(sessionStorage.getItem('hpl-ve')).u,thay}));""", truoc=self.NHO_CHO)
        self.assertEqual(json.loads(ra), {"luu": "?variant=finance&country=VN", "thay": None})

    def test_dang_nhap_xong_mo_lai_cho_cu_mot_lan(self):
        for u, mong in (("?country=VN", "/?country=VN"), ("?x=<script>", None)):
            truoc = self.NHO_CHO + f"sessionStorage.setItem('hpl-ve',JSON.stringify({{u:{json.dumps(u)},t:Date.now()}}));\n"
            ra = self.chay("hpl_tg_dn=a", {"dang_nhap": False}, r"""
console.log(JSON.stringify({thay,con:sessionStorage.getItem('hpl-ve')}));""", truoc=truoc)
            self.assertEqual(json.loads(ra), {"thay": mong, "con": None})

    ANALYST = r"""
const thu=(lop,con)=>{const d=new El('DIV');d.classList.add(lop);const b=new El('BUTTON');if(con)b.classList.add(con);d.appendChild(b);
location.href='/';let chan=false;listeners.click({target:b,preventDefault(){},stopImmediatePropagation(){chan=true}});return [location.href,chan]};
"""

    def test_nut_analyst_khi_chua_dang_nhap_dan_toi_dang_nhap(self):
        ra = self.chay("", {"dang_nhap": False}, self.ANALYST + r"""
console.log(JSON.stringify([thu('analyst-hud-dock'),thu('analyst-mobile-strip'),thu('analyst-hud-dock','analyst-hud-tuck')]));""")
        self.assertEqual(json.loads(ra), [["/hpl/dang-nhap", True], ["/hpl/dang-nhap", True], ["/", False]])

    def test_nut_analyst_khi_da_dang_nhap_giu_nhu_cu(self):
        ra = self.chay("hpl_tg_dn=a", {"dang_nhap": False}, self.ANALYST + r"""
window.hplAnalyst=true;console.log(JSON.stringify(thu('analyst-hud-dock')));""")
        self.assertEqual(json.loads(ra), ["/", False])

    TOM_TAT = r"""
const nut=new El('BUTTON');nut.classList.add('panel-summarize-btn');let chan=false;
const bamTT=()=>listeners.click({target:nut,preventDefault(){},stopImmediatePropagation(){chan=true}});
const goiTT=(mode,u='/api/news/v1/summarize-article')=>fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode})});
const dau=()=>calls.filter(c=>c[0].includes('summarize')).map(c=>c[2].get?c[2].get('x-hpl-tom-tat'):null);
"""

    def test_nut_tom_tat_khach_thi_toi_dang_nhap(self):
        ra = self.chay("", {"dang_nhap": False}, self.TOM_TAT + r"""
bamTT();console.log(JSON.stringify([location.href,chan]));""")
        self.assertEqual(json.loads(ra), ["/hpl/dang-nhap", True])

    def test_nut_tom_tat_hang_thap_thi_bao(self):
        ra = self.chay("hpl_tg_dn=a", {"dang_nhap": False}, self.TOM_TAT + r"""
window.hplAnalyst=true;bamTT();console.log(JSON.stringify([location.href,chan,document.getElementById('hpl-bao').textContent]));""")
        d = json.loads(ra)
        self.assertEqual(d[:2], ["/", True])
        self.assertIn("Thân thiết", d[2])

    def test_chi_loi_goi_sau_khi_bam_nut_mang_dau(self):
        ra = self.chay("hpl_tg_dn=p", {"dang_nhap": False}, self.TOM_TAT + r"""
(async()=>{await goiTT('brief');bamTT();await goiTT('article');await goiTT('brief','/api/news/v1/summarize-article-cache?k=1');
await goiTT('brief');await goiTT('brief');console.log(JSON.stringify([chan,dau()]))})();""")
        self.assertEqual(json.loads(ra), [False, [None, None, None, "1", None]])

    def test_chua_dang_nhap_nut_sign_in_dan_toi_hpl(self):
        ra = self.chay("", {"dang_nhap": False}, r"""
const b=new El('BUTTON');b.classList.add('auth-signin-btn');let chan=false;
listeners.click({target:b,preventDefault(){},stopImmediatePropagation(){chan=true}});
setTimeout(()=>console.log(JSON.stringify({href:location.href,chan,an:window.hplAnalyst,calls:calls.map(c=>c[0])})),20);""")
        d = json.loads(ra)
        self.assertEqual((d["href"], d["chan"], d["an"]), ("/hpl/dang-nhap", True, False))
        self.assertNotIn("/hpl/toi", d["calls"])  # không có cookie dấu thì không hỏi

    def test_chua_dang_nhap_tu_ve_nut_dang_nhap_o_khung_tai_khoan(self):
        ra = self.chay("", {"dang_nhap": False}, r"""
const b=document.getElementById('hpl-vao'),b2=document.getElementById('hpl-vao-dt');let chan=false;
listeners.click({target:b2,preventDefault(){},stopImmediatePropagation(){chan=true}});
console.log(JSON.stringify({ten:b.textContent,ten2:b2.textContent,lop:b.className,
 cha2:[...b2.parentNode.classList.s],href:location.href,chan}));""")
        d = json.loads(ra)
        self.assertEqual((d["ten"], d["ten2"]), ("Đăng nhập", "Đăng nhập"))
        self.assertIn("auth-signin-btn", d["lop"])  # cùng kiểu nút gốc, và bộ bắt click dẫn tới /hpl/dang-nhap
        self.assertEqual((d["href"], d["chan"]), ("/hpl/dang-nhap", True))
        self.assertEqual(d["cha2"], ["mobile-menu-account"])

    def test_nut_dang_nhap_tieng_anh_la_sign_in(self):
        ra = self.chay("", {"dang_nhap": False}, r"""
console.log(document.getElementById('hpl-vao').textContent+'|'+document.getElementById('hpl-vao-dt').textContent)""",
                       truoc="location.search='?lang=en';")
        self.assertEqual(ra.strip(), "Sign in|Sign in")

    def test_da_dang_nhap_khong_ve_nut_dang_nhap(self):
        toi = {"dang_nhap": True, "ten": "A", "hang": "ban", "ten_hang": "Bạn bè", "pro": False, "luot_ngay": 20,
               "con_luot": 7, "csrf": "abc"}
        ra = self.chay("hpl_tg_dn=a", toi, r"""
setTimeout(()=>console.log(JSON.stringify({vao:!!document.getElementById('hpl-vao'),tk:!!document.getElementById('hpl-tk')})),20);""")
        self.assertEqual(json.loads(ra), {"vao": False, "tk": True})

    def test_cookie_het_han_thi_ve_lai_nut_dang_nhap(self):
        ra = self.chay("hpl_tg_dn=a", {"dang_nhap": False}, r"""
setTimeout(()=>console.log(JSON.stringify({vao:!!document.getElementById('hpl-vao'),lop:[...document.documentElement.classList.s]})),20);""")
        self.assertEqual(json.loads(ra), {"vao": True, "lop": []})

    def test_da_dang_nhap_ve_o_tai_khoan_va_dang_xuat_co_csrf(self):
        toi = {"dang_nhap": True, "ten": "<b>An</b>", "hang": "ban", "ten_hang": "Bạn bè", "pro": False,
               "luot_ngay": 20, "con_luot": 7, "csrf": "abc"}
        ra = self.chay("x=1; hpl_tg_dn=a", toi, r"""
setTimeout(async()=>{const tk=document.getElementById('hpl-tk');
 const r=await fetch('/api/chat-analyst',{method:'POST'});await new Promise(s=>setTimeout(s,20));
 const bao=document.getElementById('hpl-bao');
 const cta=new El('BUTTON');cta.classList.add('panel-locked-cta');
 listeners.click({target:cta,preventDefault(){},stopImmediatePropagation(){}});
 const mn=tk.children[1];mn.children[2].ls.click();await new Promise(s=>setTimeout(s,20));
 console.log(JSON.stringify({an:window.hplAnalyst,lop:[...document.documentElement.classList.s],ten:mn.children[0].textContent,
  hang:mn.children[1].textContent,chu:tk.children[0].textContent,dt:!!document.getElementById('hpl-tk-dt'),status:r.status,bao:bao.textContent,
  href:location.href,ra:calls.find(c=>c[0]==='/hpl/dang-xuat')}))},20);""")
        d = json.loads(ra)
        self.assertTrue(d["an"])
        self.assertEqual(d["lop"], ["hpl-dn"])
        self.assertEqual(d["ten"], "<b>An</b>")  # gán bằng textContent
        self.assertEqual(d["hang"], "Bạn bè · còn 7/20 lượt Analyst")
        self.assertEqual(d["chu"], "<")  # ô trên thanh chỉ là chữ cái đầu, tên và hạng nằm trong menu nhỏ
        self.assertTrue(d["dt"])
        self.assertEqual(d["status"], 429)
        self.assertEqual(d["bao"], "Bảng này dành cho hạng Thân thiết trở lên.")  # thông báo mới nhất đè lên
        self.assertEqual(d["href"], "/")  # nút mở khoá không đưa người đã đăng nhập đi đăng nhập lại
        self.assertEqual(d["ra"][1:], ["POST", {"X-HPL-CSRF": "abc"}])

    def test_hang_pro_dat_lop_ngay_tu_cookie(self):
        ra = self.chay("hpl_tg_dn=p", {"dang_nhap": True, "ten": "P", "hang": "chu", "ten_hang": "Chủ trang",
                                       "pro": True, "luot_ngay": None, "con_luot": None, "csrf": "c"}, r"""
const truoc=[...document.documentElement.classList.s];
setTimeout(()=>console.log(JSON.stringify({truoc,hang:document.getElementById('hpl-tk').children[1].children[1].textContent})),20);""")
        d = json.loads(ra)
        self.assertEqual(sorted(d["truoc"]), ["hpl-dn", "hpl-pro"])
        self.assertEqual(d["hang"], "Chủ trang · không giới hạn lượt")

    def test_follow_chua_dang_nhap_dan_toi_dang_nhap_va_nho_nuoc_dang_chon(self):
        ra = self.chay("", {"dang_nhap": False}, r"""
(async()=>{const truoc=nhan();bam();await cho();
console.log(JSON.stringify({truoc,href:location.href,cho:sessionStorage.getItem('hpl-theo-doi-cho'),
 post:calls.filter(c=>c[0]==='/hpl/theo-doi').length}))})();""", truoc=self.BAR)
        d = json.loads(ra)
        self.assertEqual((d["truoc"]["cta"], d["truoc"]["meta"], d["truoc"]["tag"]),
                         ("Theo dõi", "Bản tin tuần qua email", "Miễn phí"))
        self.assertEqual((d["href"], d["cho"], d["post"]), ("/hpl/dang-nhap", "MM", 0))

    def test_follow_da_dang_nhap_theo_doi_roi_bo_theo_doi_co_csrf(self):
        toi = {"dang_nhap": True, "ten": "A", "hang": "ban", "ten_hang": "Bạn bè", "pro": False, "luot_ngay": 20,
               "con_luot": 7, "csrf": "tok", "theo_doi": [], "kenh_tin": "cho-bat-email"}
        ra = self.chay("hpl_tg_dn=a", toi, r"""
(async()=>{await cho();const a=nhan();bam();await cho();const b=nhan();const bao=document.getElementById('hpl-bao').textContent;
bam();await cho();const c=nhan();
console.log(JSON.stringify({a,b,c,bao,href:location.href,posts:calls.filter(x=>x[0]==='/hpl/theo-doi').map(x=>x[2]['X-HPL-CSRF'])}))})();""", truoc=self.BAR)
        d = json.loads(ra)
        self.assertEqual(d["a"]["cta"], "Theo dõi")
        self.assertIn("Sẽ gửi khi bật email", d["a"]["meta"])
        self.assertEqual(d["b"]["cta"], "Bỏ theo dõi")
        self.assertTrue(d["b"]["meta"].startswith("Đang theo dõi · "))
        self.assertEqual(d["b"]["lbl"], "Bỏ theo dõi Myanmar")
        self.assertIn("Đã theo dõi Myanmar", d["bao"])
        self.assertEqual(d["c"]["cta"], "Theo dõi")
        self.assertEqual(d["posts"], ["tok", "tok"])
        self.assertEqual(d["href"], "/")  # đã đăng nhập thì không bị đẩy đi đăng nhập lại

    def test_follow_kenh_telegram_va_email_ghi_ro_trong_nut(self):
        for kenh, mong in (("telegram", "Telegram"), ("email", "email")):
            toi = {"dang_nhap": True, "ten": "A", "hang": "ban", "ten_hang": "Bạn bè", "pro": False, "luot_ngay": 20,
                   "con_luot": 7, "csrf": "tok", "theo_doi": ["MM"], "kenh_tin": kenh}
            ra = self.chay("hpl_tg_dn=a", toi, r"""
(async()=>{await cho();console.log(JSON.stringify(nhan()))})();""", truoc=self.BAR)
            d = json.loads(ra)
            self.assertEqual(d["cta"], "Bỏ theo dõi")
            self.assertIn(mong, d["meta"])

    def test_follow_loi_tu_may_chu_hien_thanh_thong_bao(self):
        toi = {"dang_nhap": True, "ten": "A", "hang": "ban", "ten_hang": "Bạn bè", "pro": False, "luot_ngay": 20,
               "con_luot": 7, "csrf": "tok", "theo_doi": [], "kenh_tin": "tat"}
        ra = self.chay("hpl_tg_dn=a", toi, r"""
(async()=>{await cho();globalThis.TD_FAIL=1;bam();await cho();
console.log(JSON.stringify({bao:document.getElementById('hpl-bao').textContent,cta:nhan().cta}))})();""", truoc=self.BAR)
        d = json.loads(ra)
        self.assertEqual(d, {"bao": "Bạn đang theo dõi tối đa 10 nước.", "cta": "Theo dõi"})

    def test_follow_ghi_nho_tu_truoc_khi_dang_nhap_duoc_ap_sau_khi_vao(self):
        toi = {"dang_nhap": True, "ten": "A", "hang": "ban", "ten_hang": "Bạn bè", "pro": False, "luot_ngay": 20,
               "con_luot": 7, "csrf": "tok", "theo_doi": [], "kenh_tin": "email"}
        ra = self.chay("hpl_tg_dn=a", toi, r"""
(async()=>{await cho(60);console.log(JSON.stringify({cta:nhan().cta,left:sessionStorage.getItem('hpl-theo-doi-cho'),
 body:calls.filter(x=>x[0]==='/hpl/theo-doi').length}))})();""", truoc=self.BAR + "sessionStorage.setItem('hpl-theo-doi-cho','MM');")
        d = json.loads(ra)
        self.assertEqual((d["cta"], d["left"], d["body"]), ("Bỏ theo dõi", None, 1))

    def test_follow_tieng_anh(self):
        ra = self.chay("", {"dang_nhap": False}, r"""
console.log(JSON.stringify(nhan()))""", truoc="location.search='?lang=en';" + self.BAR)
        d = json.loads(ra)
        self.assertEqual((d["cta"], d["tag"], d["meta"]), ("Follow", "Free", "Weekly updates by email"))

    def test_o_tai_khoan_gon_chu_cai_dau_va_menu(self):
        toi = {"dang_nhap": True, "ten": "Hoàng Phúc", "hang": "chu", "ten_hang": "Không giới hạn", "pro": True,
               "luot_ngay": None, "con_luot": None, "csrf": "c"}
        ra = self.chay("hpl_tg_dn=p", toi, r"""
setTimeout(()=>{const tk=document.getElementById('hpl-tk');const av=tk.children[0];
 av.ls.click({stopPropagation(){}});const mo1=tk.classList.contains('mo');
 listeners.click({target:{closest:()=>null},preventDefault(){}});const mo2=tk.classList.contains('mo');
 console.log(JSON.stringify({chu:av.textContent,title:av.title,mo1,mo2,dt:document.getElementById('hpl-tk-dt').children.length}))},20);""")
        d = json.loads(ra)
        self.assertEqual(d["chu"], "H")
        self.assertIn("Hoàng Phúc", d["title"])
        self.assertIn("Không giới hạn", d["title"])
        self.assertEqual((d["mo1"], d["mo2"]), (True, False))  # bấm mở menu, bấm ra ngoài thì đóng
        self.assertEqual(d["dt"], 3)  # menu điện thoại vẫn hiện đủ tên, hạng, Đăng xuất

    def test_thanh_tren_co_gian_va_an_nut_chet(self):
        css = tuy_bien.TAI_KHOAN_CSS
        for mau in (".header-right{min-width:0;flex:1 1 0;justify-content:flex-end;flex-wrap:nowrap}",
                    ".header-right>*{flex:0 0 auto}", ".search-btn-placeholder{overflow:hidden;text-overflow:ellipsis",
                    ".header-left{min-width:0"):
            self.assertIn(mau, css)
        an = tuy_bien.AN_DANG_NHAP
        for mau in ('a[href*="worldmonitor.app"]', ".site-footer-download-link", '.layer-toggle[data-layer="outages"]',
                    ".cdp-follow-btn-host", "html.hpl-dn .cdp-third-brief-banner"):
            self.assertIn(mau, an)
        self.assertNotIn("\u2014", tuy_bien.DANG_NHAP)

    def test_chan_ngoai_vercel_va_ranh_gioi(self):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        ma = r"""
const gan={};globalThis.HTMLScriptElement=class{};
Object.defineProperty(HTMLScriptElement.prototype,'src',{configurable:true,get(){return this._s},set(v){this._s=v}});
const goi=[];globalThis.window=globalThis;globalThis.fetch=async(u)=>{goi.push(String(u));return 1};
""" + tuy_bien.chan_ngoai() + r"""
const a=new HTMLScriptElement(),b=new HTMLScriptElement();a.src='/_vercel/insights/script.js';b.src='/assets/x.js';
await fetch('https://maps.worldmonitor.app/country-boundary-overrides.geojson');await fetch('/api/x');
console.log(JSON.stringify({a:a.src,b:b.src,goi}));"""
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "t.mjs"
            f.write_text(ma, encoding="utf-8")
            d = json.loads(subprocess.run([node, str(f)], capture_output=True, text=True, check=True).stdout)
        self.assertEqual((d["a"], d["b"]), ("data:text/javascript,", "/assets/x.js"))
        self.assertEqual(d["goi"], ["/data/country-boundary-overrides.geojson", "/api/x"])

    def test_lop_da_an_tra_rong_khong_goi_api(self):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        ma = r"""
globalThis.HTMLScriptElement=class{};Object.defineProperty(HTMLScriptElement.prototype,'src',{configurable:true,get(){return this._s},set(v){this._s=v}});
const goi=[];globalThis.window=globalThis;globalThis.fetch=async(u)=>{goi.push(String(u));return new Response('{"that":1}')};
""" + tuy_bien.chan_ngoai() + r"""
const ra={};
for(const u of ['/api/infrastructure/v1/list-internet-outages?page=1','/api/infrastructure/v1/list-internet-traffic-anomalies',
 '/api/infrastructure/v1/list-internet-ddos-attacks?x=1','/api/climate/v1/list-climate-anomalies','/api/gpsjam','/api/market/v1/list-x']){
 const r=await fetch(u);ra[u]=[r.status,await r.json()]}
console.log(JSON.stringify({ra,goi}));"""
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "t.mjs"
            f.write_text(ma, encoding="utf-8")
            d = json.loads(subprocess.run([node, str(f)], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(d["goi"], ["/api/market/v1/list-x"])  # năm API của lớp đã ẩn không ra khỏi trình duyệt
        ra = d["ra"]
        self.assertEqual(ra["/api/infrastructure/v1/list-internet-outages?page=1"][1]["outages"], [])
        self.assertEqual(ra["/api/infrastructure/v1/list-internet-traffic-anomalies"][1], {"anomalies": [], "totalCount": 0})
        ddos = ra["/api/infrastructure/v1/list-internet-ddos-attacks?x=1"][1]
        self.assertEqual((ddos["protocol"], ddos["vector"], ddos["topTargetLocations"]), ([], [], []))
        self.assertEqual(ra["/api/climate/v1/list-climate-anomalies"][1], {"anomalies": []})
        self.assertEqual(ra["/api/gpsjam"][1]["hexes"], [])
        self.assertTrue(all(v[0] == 200 for v in ra.values()))

    def test_css_an_o_internet_va_hang_cai_dat_cua_ban_goc(self):
        an = tuy_bien.AN_DANG_NHAP
        for o in ("internet-disruptions", "aaii-sentiment", "cot-positioning", "consumer-prices", "airline-intel", "climate", "fuel-prices", "reservoir-levels"):  # không có nguồn dữ liệu trên bản tự chạy
            self.assertIn(f'[data-panel="{o}"]', an)
        self.assertIn('.us-group:has(.us-row[data-settings-nav="mcp-clients"])', an)
        self.assertIn('.us-row[data-settings-nav="notifications"]', an)
        self.assertIn('.layer-toggle[data-layer="reservoirLevels"]', an)
        for lop in ("ais", "liveTankers", "ucdpEvents", "canadaRoads"):
            self.assertIn(f'.layer-toggle[data-layer="{lop}"]', an)
        self.assertNotIn(".panel-summarize-btn", an)  # nút tóm tắt hiện, xem test ở DangNhapClientTest
        for the in ("factors", "activity"):  # chỉ ẩn khi đang lỗi (unavailable)
            self.assertIn(f'#cdp-section-{the}[data-load-state="unavailable"]', an)
        self.assertIn("#cdp-section-history:has(.cdp-action-btn)", an)
        for trang in ("countries", "chokepoints", "crises", "tools", "accuracy"):  # link tới trang tĩnh chỉ có ở bản gốc
            self.assertIn(f'[href$="/{trang}/"]', an)

    def test_css_an_dung_cho(self):
        an = tuy_bien.AN_DANG_NHAP
        self.assertNotIn(".auth-widget-mount,", an.split("html.hpl-dn")[0])  # khách chưa đăng nhập thấy nút Sign in
        self.assertIn("html.hpl-dn .auth-widget-mount", an)
        self.assertIn("html.hpl-dn .hpl-vao", an)  # đã đăng nhập thì nút Đăng nhập tự vẽ nhường chỗ cho ô tài khoản
        self.assertNotIn(".analyst-hud-dock", an)  # khách chưa đăng nhập cũng thấy nút WM Analyst
        self.assertNotIn(".analyst-mobile-strip", an)
        self.assertIn("html:not(.hpl-dn) .analyst-floating-window", an)
        self.assertIn("html:not(.hpl-pro) .export-panel-container", an)
        self.assertIn('[data-panel="latest-brief"]', an)
        self.assertNotIn(".panel-is-locked", an)  # bảng còn khoá hiện nút mở khoá
        out = tuy_bien.tuy_bien(GOC, "abc")
        self.assertLess(out.index("hpl_tg_dn"), out.index('src="/assets/main.js"'))


class AnCoDieuKienTest(unittest.TestCase):
    """Ô và lớp thiếu nguồn mặc định ẩn, tự hiện khi dữ liệu có (tuy_bien.CO_DIEU_KIEN)."""

    def chay(self, health, vessel=None, nho=None, ma_health=200):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        truoc = f'kho["hpl-co2"]={json.dumps(json.dumps(nho))};' if nho is not None else ""
        ma = f"""
const lop=new Set(),kho={{}};{truoc}
globalThis.window=globalThis;globalThis.HTMLScriptElement=class{{}};
globalThis.document={{documentElement:{{classList:{{add:(c)=>lop.add(c),toggle:(c,v)=>v?lop.add(c):lop.delete(c)}}}}}};
Object.defineProperty(globalThis,'localStorage',{{value:{{getItem:(k)=>kho[k]||null,setItem:(k,v)=>{{kho[k]=v}}}}}});
let tai=null;globalThis.addEventListener=(k,f)=>{{tai=f}};
globalThis.fetch=async(u)=>{{if(u.startsWith('/api/health'))return new Response({json.dumps(health)},{{status:{ma_health}}});
 if(u.includes('vessel'))return new Response({json.dumps(json.dumps(vessel or {}))},{{status:200}});return new Response('{{"that":1}}')}};
const st=setTimeout;globalThis.setTimeout=(f)=>st(f,0);
{tuy_bien.chan_ngoai()}
(async()=>{{const truoc=[...lop].sort();tai();await new Promise(r=>st(r,50));
const out=await (await fetch('/api/infrastructure/v1/list-internet-outages')).json();
console.log(JSON.stringify({{truoc,sau:[...lop].sort(),outages:out,nho:JSON.parse(kho['hpl-co2']||'null')}}))}})();
"""
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "t.mjs"
            f.write_text(ma, encoding="utf-8")
            return json.loads(subprocess.run([node, str(f)], capture_output=True, text=True, check=True).stdout)

    def test_thieu_du_lieu_thi_van_an(self):
        health = json.dumps({"status": "UNHEALTHY", "problems": {k: {"status": "EMPTY", "records": 0}
                             for khoa, _, _ in tuy_bien.CO_DIEU_KIEN.values() for k in khoa}})
        d = self.chay(health, {"snapshot": {"status": {"connected": False, "vessels": 0}}})
        self.assertEqual((d["truoc"], d["sau"]), ([], []))
        self.assertEqual(d["outages"], {"outages": [], "fetchedAt": 0})

    def test_co_du_lieu_thi_hien_va_het_tra_rong(self):
        health = json.dumps({"status": "WARNING", "problems": {"webcams": {"status": "EMPTY", "records": 0},
                                                               "fuelPrices": {"status": "STALE_SEED", "records": 46}}})
        d = self.chay(health, {"snapshot": {"status": {"connected": True, "vessels": 12}}})
        for co in ("internet", "no2", "ucdp", "xang", "ais"):
            self.assertIn(f"hpl-co-{co}", d["sau"])
        self.assertNotIn("hpl-co-webcam", d["sau"])
        self.assertEqual(d["outages"], {"that": 1})
        self.assertTrue(d["nho"]["ais"])

    def test_nho_lan_truoc_va_health_hong_thi_giu_nguyen(self):
        d = self.chay("khong phai json", nho={"internet": True, "xang": False})
        self.assertEqual((d["truoc"], d["sau"]), (["hpl-co-internet"], ["hpl-co-internet"]))

    def test_health_dang_tinh_lai_thi_khong_hien_gi(self):
        health = json.dumps({"status": "REFRESH_PENDING", "error": "Health refresh is pending.", "retryAfterSeconds": 3})
        d = self.chay(health, ma_health=503)
        self.assertEqual((d["truoc"], d["sau"]), ([], []))
        self.assertEqual(d["outages"], {"outages": [], "fetchedAt": 0})

    def test_moi_co_co_luat_an_va_khong_trung(self):
        an = tuy_bien.AN_DANG_NHAP
        for co, (_, lop, o) in tuy_bien.CO_DIEU_KIEN.items():
            for x in [f'.layer-toggle[data-layer="{l}"]' for l in lop] + [f'[data-panel="{y}"]' for y in o]:
                self.assertIn(f"html:not(.hpl-co-{co}) {x}", an)
                self.assertEqual(an.count(x), 1, x)


class DichThemTest(unittest.TestCase):
    def test_chu_thich_do_phu(self):
        ra = self.chay("", ["Macro: 95% coverage, observed | Fresh (within 1.5x cadence)", "Fuel: no data"])
        self.assertEqual(ra, ["Vĩ mô: phủ 95%, có quan sát | Mới (trong 1,5 lần chu kỳ)", "Nhiên liệu: không có dữ liệu"])

    def test_dong_co_so_va_loi_moi_dang_nhap(self):
        ra = self.chay("", ["Sign in free", "52 events \u00b7 32 ongoing", "\U0001F6A8 Critical headlines in scope: 2"])
        self.assertEqual(ra, ["Đăng nhập miễn phí", "52 sự kiện \u00b7 32 đang diễn ra", "\U0001F6A8 Tin nghiêm trọng liên quan: 2"])

    def chay(self, query, chu, thuoc_tinh=None):
        """chu: danh sách chữ của các nút văn bản; thuoc_tinh: danh sách {thuộc tính: giá trị} của các phần tử (trả về sau khi dịch)."""
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("không có node")
        script = (tuy_bien.DICH_THEM_SCRIPT.replace("__D__", json.dumps(tuy_bien.TU_DIEN, ensure_ascii=False))
                  .replace("__M__", json.dumps(tuy_bien.MAU_DICH, ensure_ascii=False)))
        ma = f"""
const nodes={json.dumps(chu, ensure_ascii=False)}.map(v=>({{nodeType:3,nodeValue:v}}));
const els={json.dumps(thuoc_tinh or [], ensure_ascii=False)}.map(a=>({{nodeType:1,tagName:'BUTTON',at:a,getAttribute(k){{return this.at[k]===undefined?null:this.at[k]}},setAttribute(k,v){{this.at[k]=v}}}}));
const all=[...nodes,...els];
const body={{nodeType:1,tagName:'BODY'}};
globalThis.location={{search:{json.dumps(query)}}};globalThis.localStorage={{getItem:()=>null}};
globalThis.window=globalThis;globalThis.MutationObserver=class{{observe(){{}}}};globalThis.requestAnimationFrame=f=>setTimeout(f,0);
globalThis.document={{readyState:'complete',body,createTreeWalker:()=>{{let i=0;return {{nextNode:()=>all[i++]||null}}}}}};
{script}
console.log(JSON.stringify(thuoc_tinh_hay_chu));
""".replace("thuoc_tinh_hay_chu", "{t:nodes.map(n=>n.nodeValue),a:els.map(e=>e.at)}")
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "t.mjs"
            f.write_text(ma, encoding="utf-8")
            d = json.loads(subprocess.run([node, str(f)], capture_output=True, text=True, check=True).stdout)
        return d if thuoc_tinh is not None else d["t"]

    def test_dich_thanh_tab_sang_toi_va_tin_vui(self):
        ra = self.chay("", ["Today", " Map ", "More", "Light Mode", "Good News Feed", "Science & Health",
                            "Data from 2024", "Tin trong nước Today"])
        self.assertEqual(ra, ["Hôm nay", " Bản đồ ", "Thêm", "Giao diện sáng", "Dòng tin vui", "Khoa học và sức khoẻ",
                              "Số liệu năm 2024", "Tin trong nước Today"])

    def test_ten_o_cua_so_mission_khoa_tho_va_thuoc_tinh(self):
        d = self.chay("", ["World Clock", "Forex & Currencies", "Yield Curve & Rates", "Economic Calendar", "Macro Indicators",
                           "components.centralBankWatch.infoTooltip", "Keep default view", "More views (7)", "Mission: Energy Security",
                           "constructor", "Tin trong nước"],
                      [{"title": "What do you want to watch?", "aria-label": "Close mission presets"},
                       {"aria-label": "Open Israel Country Brief", "placeholder": "Search"}, {"title": "Chưa dịch ở đây"}])
        self.assertEqual(d["t"][:5], ["Đồng hồ thế giới", "Ngoại hối và tiền tệ", "Đường cong lợi suất và lãi suất", "Lịch kinh tế",
                                      "Chỉ báo vĩ mô"])
        self.assertTrue(d["t"][5].startswith("Theo dõi ngân hàng trung ương"))
        self.assertEqual(d["t"][6:], ["Giữ giao diện mặc định", "Thêm góc nhìn (7)", "Góc nhìn: An ninh năng lượng", "constructor",
                                      "Tin trong nước"])
        self.assertEqual(d["a"], [{"title": "Bạn muốn theo dõi gì?", "aria-label": "Đóng"},
                                  {"aria-label": "Mở bản tin quốc gia Israel", "placeholder": "Tìm kiếm"}, {"title": "Chưa dịch ở đây"}])

    def test_nhan_o_khung_cho_va_dong_trang_thai_quoc_gia(self):
        d = self.chay("", ["Performance", "Con. Staples", "SOYBEANS", "Dashboard is loading", "8 sections ready \u00b7 5 unavailable \u00b7 13 Pro",
                           "3 sections ready", "Updated Dec 17, 12:07 PM", "Read all 5 headlines \u2197", "IEA Oil Stocks \u2014 Days of Cover"])
        self.assertEqual(d, ["Hiệu suất", "Tiêu dùng thiết yếu", "ĐẬU TƯƠNG", "Bảng tin đang tải",
                             "8 mục sẵn sàng \u00b7 5 chưa có dữ liệu \u00b7 13 cần Pro", "3 mục sẵn sàng", "Cập nhật Dec 17, 12:07 PM",
                             "Đọc cả 5 tin \u2197", "Dự trữ dầu IEA, số ngày đáp ứng"])

    def test_dong_pham_vi_tin(self):
        d = self.chay("", ["News coverage: partial \u2014 242 publishers, 1,076 stories reviewed, top 336 shown, feeds 248/956, categories 18/18",
                           "News coverage: complete - 146 publishers, 330 stories reviewed, top 330 shown",
                           ". Every configured category was covered; 708 feeds did not complete."])
        self.assertEqual(d, ["Độ phủ tin: một phần, 242 nhà xuất bản, 1,076 bài đã xét, hiện 336 bài đầu, nguồn cấp 248/956, nhóm 18/18",
                             "Độ phủ tin: đầy đủ, 146 nhà xuất bản, 330 bài đã xét, hiện 330 bài đầu",
                             ". Mọi nhóm đã cấu hình đều được phủ; 708 nguồn cấp chưa hoàn tất."])

    def test_tieng_anh_giu_nguyen_thuoc_tinh(self):
        d = self.chay("?lang=en", ["World Clock"], [{"title": "Close mission presets"}])
        self.assertEqual(d, {"t": ["World Clock"], "a": [{"title": "Close mission presets"}]})

    def test_tieng_anh_giu_nguyen(self):
        self.assertEqual(self.chay("?lang=en", ["Today", "Dark Mode"]), ["Today", "Dark Mode"])

    def test_tu_dien_khong_gach_dai(self):
        self.assertFalse([v for v in tuy_bien.TU_DIEN.values() if "\u2014" in v])
        self.assertFalse([v for v in tuy_bien.TU_DIEN.values() if v.startswith("Theo dõi ngân") and "<" in v])
        self.assertEqual(set(tuy_bien.DICH_THEM) >= {"Today", "Map", "Search", "Alerts", "More", "Light Mode",
                                                    "Dark Mode", "Good News Feed"}, True)
