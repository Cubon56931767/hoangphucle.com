#!/usr/bin/env python3
"""Nhập khoá API miễn phí cho Bảng tin thế giới. Chạy bằng: bash the-gioi/nhap-khoa.sh (trên MacBook).

Trên MacBook: hỏi từng khoá (gõ vào không hiện), bỏ trống thì giữ khoá cũ, kiểm định dạng, rồi gửi qua SSH (stdin) cho
chính file này trên Mac mini (--ghi). Trên Mac mini: sao lưu .env (quyền 600), ghi khoá, khởi động lại container, chạy
ngay seeder tương ứng ở nền, rồi gọi thử từng dịch vụ một lần để báo khoá hợp lệ hay không. Không in giá trị khoá ở đâu.
Mã nguồn tuân theo AGPL-3.0 như phần còn lại của thư mục này.
"""
import argparse
import base64
import getpass
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MINI = "chumay@may-chu"
SSH_KEY = "~/.ssh/khoa_may_chu"
XA = "python3 ~/personal-site/the-gioi/nhap_khoa.py"
CHUNG = r"[A-Za-z0-9._~+/=:-]{8,}"
UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
HEX32 = r"[0-9a-fA-F]{32}"


def K(ten, dich_vu, link, mo, mau=CHUNG, seeder=(), kiem=None):
    return {"ten": ten, "dich_vu": dich_vu, "link": link, "mo": mo, "mau": mau, "seeder": tuple(seeder), "kiem": kiem}


# Chỉ khoá MIỄN PHÍ (khoá trả phí ghi ở README, mục Đăng ký khoá miễn phí). Thứ tự: khoá mở phần đang ẩn hay trống lên trước.
KHOA = [
    K("AISSTREAM_API_KEY", "AISStream", "https://aisstream.io/apikeys", "lớp AIS và tàu chở dầu trực tiếp", r"[0-9a-fA-F]{40}|" + CHUNG, (), "ais"),
    K("UCDP_ACCESS_TOKEN", "UCDP (Đại học Uppsala)", "https://ucdp.uu.se/apidocs/ (xin qua email)", "lớp Xung đột vũ trang",
      seeder=("ucdp-events",), kiem="ucdp"),
    K("EIA_API_KEY", "EIA (Mỹ)", "https://www.eia.gov/opendata/register.php", "ô Giá nhiên liệu, tồn kho dầu khí",
      r"[A-Za-z0-9]{30,50}", ("eia-petroleum", "fuel-prices", "oil-trade-series", "electricity-prices", "economy"), "eia"),
    K("CLOUDFLARE_API_TOKEN", "Cloudflare Radar (token quyền Account > Radar > Read)", "https://dash.cloudflare.com/profile/api-tokens",
      "ô và lớp Gián đoạn internet", r"[A-Za-z0-9_-]{30,80}", ("internet-outages",), "cloudflare"),
    K("CDSE_CLIENT_ID", "Copernicus Data Space (OAuth client)", "https://dataspace.copernicus.eu",
      "lớp và thẻ Hoạt động công nghiệp (NO2)", r"[A-Za-z0-9._-]{8,}", ("no2-activity",), "cdse"),
    K("CDSE_CLIENT_SECRET", "Copernicus Data Space (secret của client trên)", "https://dataspace.copernicus.eu",
      "đi cùng CDSE_CLIENT_ID", seeder=("no2-activity",)),
    K("WINDY_API_KEY", "Windy Webcams", "https://api.windy.com/keys", "lớp Webcam", seeder=("webcams",), kiem="windy"),
    K("USDA_FAS_PSD_API_KEY", "USDA FAS (khoá api.data.gov)", "https://api.data.gov/signup/",
      "dự trữ lương thực, thẻ Bảng điểm 5 yếu tố", r"[A-Za-z0-9]{30,50}", ("food-stocks",), "usda"),
    K("OPENAQ_API_KEY", "OpenAQ", "https://explore.openaq.org/register", "chất lượng không khí", HEX32 + r"[0-9a-fA-F]*|" + CHUNG,
      ("health-air-quality",), "openaq"),
    K("WAQI_API_KEY", "World Air Quality Index", "https://aqicn.org/data-platform/token/", "chất lượng không khí (nguồn bổ sung)",
      r"[A-Za-z0-9]{20,60}", ("health-air-quality",), "waqi"),
    K("DTM_API_KEY", "IOM DTM", "https://dtm.iom.int/data-and-analysis/dtm-api", "số liệu di dời dân", HEX32,
      ("dtm-displacement",), "dtm"),
    K("ENTSO_E_TOKEN", "ENTSO-E (đăng ký rồi email xin quyền API)", "https://transparency.entsoe.eu/", "giá điện châu Âu", UUID,
      ("electricity-prices",), "entsoe"),
    K("ACLED_EMAIL", "ACLED (email tài khoản myACLED)", "https://acleddata.com/user/register", "biểu tình, xung đột chi tiết",
      r"[^@\s'\"]+@[^@\s'\"]+\.[^@\s'\"]+", ("conflict-intel",), "acled"),
    K("ACLED_PASSWORD", "ACLED (mật khẩu tài khoản đó)", "https://acleddata.com/user/register", "đi cùng ACLED_EMAIL",
      r"[^'\r\n]{8,}", ("conflict-intel",)),
    K("GIE_API_KEY", "GIE AGSI", "https://agsi.gie.eu/account", "kho khí đốt châu Âu theo nước", r"[A-Za-z0-9]{20,60}",
      ("gie-gas-storage", "gas-storage-countries"), "gie"),
    K("WTO_API_KEY", "WTO", "https://apiportal.wto.org/", "chính sách và dòng chảy thương mại", HEX32, ("supply-chain-trade",), "wto"),
    K("COMTRADE_API_KEYS", "UN Comtrade", "https://comtradedeveloper.un.org/", "thương mại song phương, nhập khẩu theo sản phẩm",
      r"[0-9a-fA-F]{32}(,[0-9a-fA-F]{32})*", ("comtrade-bilateral-hs4",), "comtrade"),
    K("FRED_API_KEY", "FRED (đã có)", "https://fred.stlouisfed.org/docs/api/api_key.html", "số liệu kinh tế Mỹ",
      r"[0-9a-z]{32}", ("economy",), "fred"),
    K("FINNHUB_API_KEY", "Finnhub (đã có)", "https://finnhub.io/register", "giá cổ phiếu", r"[a-z0-9]{20,60}", ("market-quotes",), "finnhub"),
    K("NASA_FIRMS_API_KEY", "NASA FIRMS (đã có)", "https://firms.modaps.eosdis.nasa.gov/api/map_key/", "cháy rừng", HEX32),
    K("ALPHA_VANTAGE_API_KEY", "Alpha Vantage (gói miễn phí 25 lượt/ngày)", "https://www.alphavantage.co/support/#api-key",
      "nguồn giá dự phòng", r"[A-Za-z0-9]{10,30}", ("commodity-quotes",)),
    K("COINGECKO_DEMO_API_KEY", "CoinGecko Demo", "https://www.coingecko.com/en/api/pricing", "giá tiền mã hoá ổn định hơn",
      r"CG-[A-Za-z0-9]{10,}"),
    K("OPENSKY_CLIENT_ID", "OpenSky (OAuth client)", "https://opensky-network.org/", "chuyến bay quân sự (nguồn bổ sung)",
      r"[A-Za-z0-9._-]{5,}", ("military-flights",)),
    K("OPENSKY_CLIENT_SECRET", "OpenSky (secret)", "https://opensky-network.org/", "đi cùng OPENSKY_CLIENT_ID",
      seeder=("military-flights",)),
    K("ESTAT_APPID", "e-Stat Nhật Bản", "https://www.e-stat.go.jp/api/", "CPI Nhật Bản", r"[0-9a-fA-F]{30,60}", ("world-cpi-estat",)),
    K("IMF_API_KEY", "IMF Data", "https://portal.api.imf.org/", "số liệu IMF ít bị giới hạn hơn", HEX32, ("gold-cb-reserves",)),
    K("SAM_GOV_API_KEY", "SAM.gov", "https://open.gsa.gov/api/get-opportunities-public-api/", "mua sắm công của Mỹ (ô Pro)",
      r"[A-Za-z0-9-]{30,60}", ("global-tenders",)),
    K("MANITOBA_511_KEY", "Manitoba 511", "https://www.manitoba511.ca/developers/doc", "lớp Đường bộ Canada",
      seeder=("provincial-511",)),
    K("RELIEFWEB_APPNAME", "ReliefWeb (tên ứng dụng được duyệt)", "https://apidoc.reliefweb.int/", "tin thảm hoạ khí hậu",
      r"[A-Za-z0-9._-]{3,}", ("climate-disasters",)),
    K("NVD_API_KEY", "NVD", "https://nvd.nist.gov/developers/request-an-api-key", "tra cứu lỗ hổng CVE", UUID, ("cve-reference",)),
    K("OTX_API_KEY", "AlienVault OTX", "https://otx.alienvault.com/api", "mối đe doạ mạng", HEX32 + r"[0-9a-fA-F]*", ("cyber-threats",)),
    K("ABUSEIPDB_API_KEY", "AbuseIPDB", "https://www.abuseipdb.com/account/api", "mối đe doạ mạng", r"[0-9a-fA-F]{60,100}", ("cyber-threats",)),
    K("URLHAUS_AUTH_KEY", "abuse.ch URLhaus", "https://auth.abuse.ch/", "mối đe doạ mạng", r"[0-9a-fA-F]{30,60}", ("cyber-threats",)),
    K("NOTAM_KEY", "FAA NOTAM API (phải được FAA duyệt)", "https://api.faa.gov/", "đóng không phận (NOTAM)", seeder=("notam-nms",)),
    K("NOTAM_SECRET", "FAA NOTAM API (secret)", "https://api.faa.gov/", "đi cùng NOTAM_KEY", seeder=("notam-nms",)),
]
# Khoá trả phí, chỉ hỏi khi chạy với --claude.
CLAUDE = K("ANTHROPIC_API_KEY", "Claude (TRẢ PHÍ)", "https://console.anthropic.com/", "mọi phân tích AI", r"sk-ant-[A-Za-z0-9_-]{20,}")


def bang(claude=False):
    return {k["ten"]: k for k in KHOA + ([CLAUDE] if claude else [])}


def hop_le_dang(k, gia):
    return bool(gia) and "'" not in gia and "\n" not in gia and re.fullmatch(k["mau"], gia) is not None


# --- .env -------------------------------------------------------------------


def doc_env(chu):
    ra = {}
    for dong in chu.splitlines():
        m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$", dong)
        if m:
            v = m.group(2).strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            ra[m.group(1)] = v
    return ra


def dong_env(ten, gia):
    """Giá trị có ký tự đặc biệt thì bọc nháy đơn: cả compose lẫn sh (run-seeders.sh nạp .env) hiểu nguyên văn."""
    return f"{ten}={gia}" if re.fullmatch(r"[A-Za-z0-9_.:/@+=,~-]*", gia) else f"{ten}='{gia}'"


def va_env(chu, moi):
    moi = dict(moi)
    if "ANTHROPIC_API_KEY" in moi:
        # Khoá Claude dùng cho cả nhà cung cấp kiểu OpenAI (Sonnet) và bước nạp Phân tích AI trên máy (Opus).
        k = moi["ANTHROPIC_API_KEY"]
        moi.update({"LLM_API_URL": "https://api.anthropic.com/v1/chat/completions", "LLM_API_KEY": k,
                    "LLM_MODEL": "claude-sonnet-5-5", "OLLAMA_API_URL": "https://api.anthropic.com",
                    "OLLAMA_API_KEY": k, "OLLAMA_MODEL": "claude-opus-5-5"})
    giu = [d for d in chu.splitlines() if d.split("=", 1)[0].strip() not in moi]
    return "\n".join(giu + [dong_env(t, v) for t, v in moi.items()]) + "\n"


def ghi_rieng(duong, chu):
    fd = os.open(duong, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, chu.encode())
    finally:
        os.close(fd)


def ghi_env(wm, moi):
    """Sao lưu rồi thay .env (ghi file tạm, đổi tên). Trả đường bản sao lưu."""
    env = wm / ".env"
    cu = env.read_text(encoding="utf-8")
    sao = wm / f".env.truoc-khoa-{time.strftime('%Y%m%d-%H%M%S')}"
    ghi_rieng(sao, cu)
    tam = wm / ".env.moi"
    ghi_rieng(tam, va_env(cu, moi))
    os.replace(tam, env)
    return sao


# --- Gọi thử từng dịch vụ ----------------------------------------------------


def goi(url, headers=None, data=None, mo=urllib.request.urlopen):
    """(mã HTTP, thân) hoặc (None, b'') khi không nối được. Không ném lỗi có URL (URL có thể chứa khoá)."""
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "worldmonitor-khoa/1.0", "Accept": "application/json",
                                                           **(headers or {})})
    try:
        with mo(req, timeout=25) as r:
            return r.status, r.read(65536)
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read(65536)
        except OSError:
            return e.code, b""
    except Exception:  # noqa: BLE001
        return None, b""


def ket_luan(ma, tu_choi=(401, 403)):
    if ma == 200:
        return True
    if ma in tu_choi:
        return False
    return None


def kiem_ais(moi, mo, node):
    ma = ("const ws=new WebSocket('wss://stream.aisstream.io/v0/stream');const t=setTimeout(()=>process.exit(2),12000);"
          "ws.onopen=()=>ws.send(JSON.stringify({APIKey:process.env.K,BoundingBoxes:[[[-90,-180],[90,180]]]}));"
          "ws.onmessage=async(e)=>{const s=typeof e.data==='string'?e.data:await e.data.text();process.exit(/\"error\"/i.test(s)?1:0)};"
          "ws.onclose=()=>process.exit(1);ws.onerror=()=>process.exit(2);")
    try:
        rc = subprocess.run([node, "-e", ma], env={**os.environ, "K": moi["AISSTREAM_API_KEY"]}, timeout=20,
                            capture_output=True).returncode
    except (OSError, subprocess.SubprocessError):
        return None
    return {0: True, 1: False}.get(rc)


def kiem_khoa(ten, moi, mo=urllib.request.urlopen, node="node"):
    """True hợp lệ, False bị từ chối, None không kiểm được."""
    k = moi.get(ten, "")
    q = urllib.parse.quote(k, safe="")
    loai = bang(True)[ten]["kiem"]
    if loai == "ais":
        return kiem_ais(moi, mo, node)
    if loai == "ucdp":
        return ket_luan(goi("https://ucdpapi.pcr.uu.se/api/gedevents/26.1?pagesize=1", {"x-ucdp-access-token": k}, mo=mo)[0])
    if loai == "eia":
        return ket_luan(goi(f"https://api.eia.gov/v2/?api_key={q}", mo=mo)[0])
    if loai == "cloudflare":
        return ket_luan(goi("https://api.cloudflare.com/client/v4/radar/annotations/outages?limit=1",
                            {"Authorization": f"Bearer {k}"}, mo=mo)[0], (400, 401, 403))
    if loai == "cdse":
        if not moi.get("CDSE_CLIENT_SECRET"):
            return None
        than = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": k,
                                       "client_secret": moi["CDSE_CLIENT_SECRET"]}).encode()
        return ket_luan(goi("https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",
                            {"Content-Type": "application/x-www-form-urlencoded"}, than, mo)[0], (400, 401, 403))
    if loai == "windy":
        return ket_luan(goi("https://api.windy.com/webcams/api/v3/webcams?limit=1", {"x-windy-api-key": k}, mo=mo)[0])
    if loai == "usda":
        return ket_luan(goi("https://api.fas.usda.gov/api/psd/commodities", {"X-Api-Key": k}, mo=mo)[0])
    if loai == "openaq":
        return ket_luan(goi("https://api.openaq.org/v3/locations?limit=1", {"X-API-Key": k}, mo=mo)[0])
    if loai == "waqi":
        ma, than = goi(f"https://api.waqi.info/feed/shanghai/?token={q}", mo=mo)
        if ma != 200:
            return None
        return b'"status":"ok"' in than.replace(b" ", b"") or (False if b"Invalid key" in than else None)
    if loai == "dtm":
        return ket_luan(goi("https://dtmapi.iom.int/v3/displacement/country-list", {"Ocp-Apim-Subscription-Key": k}, mo=mo)[0])
    if loai == "entsoe":
        ma, _ = goi(f"https://web-api.tp.entsoe.eu/api?securityToken={q}&documentType=A44&in_Domain=10YNL----------L"
                    "&out_Domain=10YNL----------L&periodStart=202601010000&periodEnd=202601020000", mo=mo)
        return None if ma is None or ma >= 500 else ma != 401
    if loai == "acled":
        if not moi.get("ACLED_PASSWORD"):
            return None
        than = urllib.parse.urlencode({"username": k, "password": moi["ACLED_PASSWORD"], "grant_type": "password",
                                       "client_id": "acled"}).encode()
        return ket_luan(goi("https://acleddata.com/oauth/token", {"Content-Type": "application/x-www-form-urlencoded"}, than, mo)[0],
                        (400, 401, 403))
    if loai == "gie":
        ma, than = goi("https://agsi.gie.eu/api?size=1", {"x-key": k}, mo=mo)
        if ma == 200:
            return b"access denied" not in than.lower() and b"invalid" not in than.lower()
        return ket_luan(ma)
    if loai == "wto":
        return ket_luan(goi(f"https://api.wto.org/timeseries/v1/topics?subscription-key={q}", mo=mo)[0])
    if loai == "comtrade":
        return ket_luan(goi("https://comtradeapi.un.org/data/v1/get/C/A/HS?reporterCode=704&period=2023&cmdCode=TOTAL&flowCode=M"
                            "&maxRecords=1", {"Ocp-Apim-Subscription-Key": k.split(",")[0]}, mo=mo)[0])
    if loai == "fred":
        return ket_luan(goi(f"https://api.stlouisfed.org/fred/series?series_id=GDP&file_type=json&api_key={q}", mo=mo)[0], (400, 401, 403))
    if loai == "finnhub":
        return ket_luan(goi("https://finnhub.io/api/v1/quote?symbol=AAPL", {"X-Finnhub-Token": k}, mo=mo)[0])
    return None


# --- Trên Mac mini -----------------------------------------------------------


def thu_muc_wm():
    return Path.home() / "the-gioi" / "worldmonitor"


def moi_truong_mini():
    nha = Path.home()
    duong = [nha / ".local/bin", nha / "bin", nha / "the-gioi/lima/bin", nha / "the-gioi/node/bin"]
    return {**os.environ, "PATH": ":".join(map(str, duong)) + ":/usr/bin:/bin:/usr/sbin:/sbin",
            "DOCKER_HOST": f"unix://{nha}/.colima/the-gioi/docker.sock"}


def chay_seeder(wm, ten):
    """Chạy lần lượt các seeder (tiến trình con tách rời gọi qua --nap), in kết quả ngắn ra nhật ký."""
    env = {**moi_truong_mini(), **doc_env((wm / ".env").read_text(encoding="utf-8"))}
    env["UPSTASH_REDIS_REST_URL"] = "http://localhost:8079"
    env["UPSTASH_REDIS_REST_TOKEN"] = env.get("REDIS_TOKEN", "")
    for s in ten:
        f = wm / "scripts" / f"seed-{s}.mjs"
        if not f.is_file():
            print(f"{s}: không có seeder", flush=True)
            continue
        try:
            rc = subprocess.run(["node", str(f)], cwd=wm, env=env, timeout=1800, capture_output=True).returncode
            print(f"{s}: {'xong' if rc == 0 else f'lỗi (mã {rc})'}", flush=True)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"{s}: không chạy được ({type(e).__name__})", flush=True)


def ghi(du_lieu, mo=urllib.request.urlopen):
    """du_lieu: các dòng TEN=gia từ stdin. Trả mã thoát."""
    wm = thu_muc_wm()
    cac = bang(True)
    moi = {}
    for dong in du_lieu.splitlines():
        ten, _, gia = dong.partition("=")
        if not ten:
            continue
        if ten not in cac or not hop_le_dang(cac[ten], gia):
            print(f"Bỏ qua một dòng không hợp lệ ({ten if ten in cac else 'tên lạ'}).")
            continue
        moi[ten] = gia
    if not moi:
        print("Không có khoá nào, không làm gì.")
        return 0
    if not (wm / ".env").is_file():
        print(f"Không thấy {wm}/.env, dừng.")
        return 1
    sao = ghi_env(wm, moi)
    print("Đã ghi:", ", ".join(moi))
    print("Bản .env cũ:", sao.name)
    env = moi_truong_mini()
    os.environ["PATH"] = env["PATH"]
    loi = 0
    if subprocess.run(["docker", "compose", "up", "-d"], cwd=wm, env=env, capture_output=True).returncode == 0:
        print("Đã khởi động lại container.")
    else:
        loi = 1
        print("KHÔNG khởi động lại được container. Khoá đã ghi; chạy tay: docker compose up -d (đúng DOCKER_HOST the-gioi).")
    seeder = sorted({s for t in moi for s in cac[t]["seeder"]})
    if seeder:
        log = wm.parent / "khoa-nap.log"
        with open(log, "ab") as ra:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--nap", ",".join(seeder)], env=env,
                             stdin=subprocess.DEVNULL, stdout=ra, stderr=subprocess.STDOUT, start_new_session=True)
        print(f"Đang nạp dữ liệu ở nền ({', '.join(seeder)}); xem ~/the-gioi/khoa-nap.log.")
    if os.environ.get("NHAP_KHOA_KHONG_KIEM"):
        return loi
    tat_ca = doc_env((wm / ".env").read_text(encoding="utf-8"))
    can = [t for t, k in cac.items() if k["kiem"] and (t in moi or any(x in moi for x in cung_cap(t)))]
    print("\nKiểm khoá (gọi thử một lần):")
    for t in can:
        kq = kiem_khoa(t, tat_ca, mo)
        print(f"  {t}: {'HỢP LỆ' if kq else 'BỊ TỪ CHỐI' if kq is False else 'chưa kiểm được (dịch vụ không trả lời rõ)'}")
    con = [t for t in moi if not cac[t]["kiem"] and not any(t in cung_cap(x) for x in can)]
    if con:
        print("  Không có cách kiểm tự động:", ", ".join(con))
    return loi


def cung_cap(ten):
    """Biến đi cùng biến được kiểm (đổi mật khẩu thì kiểm lại cả cặp)."""
    return {"CDSE_CLIENT_ID": ("CDSE_CLIENT_SECRET",), "ACLED_EMAIL": ("ACLED_PASSWORD",)}.get(ten, ())


def co_san():
    env = thu_muc_wm() / ".env"
    da = doc_env(env.read_text(encoding="utf-8")) if env.is_file() else {}
    return [t for t in bang(True) if da.get(t)]


# --- Trên MacBook ------------------------------------------------------------


def ssh(tham_so, du_lieu=None, bat=False):
    lenh = ["ssh", "-i", os.path.expanduser(SSH_KEY), "-o", "ConnectTimeout=20", MINI, f"{XA} {shlex.join(tham_so)}"]
    return subprocess.run(lenh, input=du_lieu, text=True, capture_output=bat)


def hoi(claude, chi_ten, nhap=getpass.getpass, da_co=()):
    """Hỏi từng khoá, trả dict các khoá đã nhập đúng dạng."""
    moi = {}
    for k in ([CLAUDE] if claude else []) + KHOA:
        if chi_ten and k["ten"] not in chi_ten:
            continue
        print(f"\n{k['ten']}  [{'đang có' if k['ten'] in da_co else 'chưa có'}]\n  {k['dich_vu']}: {k['mo']}\n  {k['link']}")
        while True:
            gia = nhap("  Dán rồi Enter (Enter trống: bỏ qua): ").strip("\r\n")
            if k["ten"] != "ACLED_PASSWORD":
                gia = "".join(gia.split())
            if not gia or hop_le_dang(k, gia):
                break
            print("  Không đúng dạng khoá của dịch vụ này (dán thiếu, dán nhầm hay có ký tự lạ). Dán lại.")
        if gia:
            moi[k["ten"]] = gia
    return moi


def main(argv=None):
    p = argparse.ArgumentParser(description="Nhập khoá API cho Bảng tin thế giới")
    p.add_argument("ten", nargs="*", help="chỉ hỏi các biến này")
    p.add_argument("--claude", action="store_true", help="hỏi thêm khoá Claude (trả phí)")
    p.add_argument("--ghi", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--co-san", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--nap", help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    if a.ghi:
        return ghi(sys.stdin.read())
    if a.co_san:
        print(" ".join(co_san()))
        return 0
    if a.nap:
        print(time.strftime("--- %d/%m %H:%M"), flush=True)
        chay_seeder(thu_muc_wm(), [s for s in a.nap.split(",") if re.fullmatch(r"[a-z0-9-]+", s)])
        return 0
    la = ssh(["--co-san"], bat=True)
    if la.returncode != 0:
        print("Chưa nối được Mac mini, hay bản nhap_khoa.py chưa có trên đó (triển khai trước). Dừng.")
        return 1
    moi = hoi(a.claude, set(a.ten), da_co=la.stdout.split())
    if not moi:
        print("\nKhông có khoá nào, không làm gì.")
        return 0
    print()
    return ssh(["--ghi"], "".join(f"{t}={v}\n" for t, v in moi.items())).returncode


if __name__ == "__main__":
    sys.exit(main())
