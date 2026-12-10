"""Internet Việt Nam nhìn từ Cloudflare Radar (thẻ ở /may-chu).

Cloudflare đứng trước khoảng một phần năm số trang web trên thế giới (cả trang này), nên thấy được nhịp truy cập
của từng nước. Radar công bố số đó qua API miễn phí, cần mã chỉ đọc (CLOUDFLARE_RADAR_TOKEN trong .env, quyền
"Account, Radar, Read"). Thiếu mã thì thẻ tự ẩn. Số liệu theo giấy phép CC BY-NC 4.0: ghi nguồn, không dùng thương mại.

Lấy 3 giờ một lần, ở nền (bau_troi.loop): lưu lượng web từng giờ trong 7 ngày (đã chuẩn hoá 0 tới 1, không phải số
lượt thật), tỉ lệ điện thoại và máy tính, tỉ lệ bot, tốc độ mạng trung vị, 10 tên miền được truy cập nhiều nhất,
và các lần mất mạng lớn (đứt cáp, mất điện...) trong 12 tháng.
"""
import os
from datetime import datetime, timedelta, timezone

import nguon_ngoai

BASE = "https://api.cloudflare.com/client/v4/radar/"
VN = timezone(timedelta(hours=7))
PATHS = {
    "traffic": "http/timeseries?location=VN&dateRange=7d&aggInterval=1h&format=json",
    "device": "http/summary/device_type?location=VN&dateRange=7d&format=json",
    "bot": "http/summary/bot_class?location=VN&dateRange=7d&format=json",
    "speed": "quality/speed/summary?location=VN&format=json",
    "top": "ranking/top?location=VN&limit=10&format=json",
    "outages": "annotations/outages?location=VN&dateRange=52w&limit=10&format=json",
}
CAUSES = {"CABLE_CUT": "Đứt cáp", "POWER_OUTAGE": "Mất điện", "GOVERNMENT_DIRECTED": "Chặn theo lệnh nhà nước",
          "WEATHER": "Thời tiết", "TECHNICAL_PROBLEM": "Sự cố kỹ thuật", "MAINTENANCE": "Bảo trì",
          "MILITARY_ACTION": "Xung đột", "EARTHQUAKE": "Động đất", "FIRE": "Hoả hoạn", "CYBERATTACK": "Tấn công mạng"}
# Tên miền chạy ngầm của ứng dụng (người dùng không gõ, nhưng điện thoại gọi tới liên tục).
BEHIND = {"googleapis.com": "Google", "gstatic.com": "Google", "zadn.vn": "Zalo", "zdn.vn": "Zalo",
          "akamai.net": "mạng phân phối Akamai", "akamaiedge.net": "mạng phân phối Akamai", "fbcdn.net": "Facebook",
          "cloudflare.com": "Cloudflare", "apple-dns.net": "Apple", "icloud.com": "Apple", "tiktokcdn.com": "TikTok",
          "ttlivecdn.com": "TikTok", "byteoversea.com": "TikTok", "doubleclick.net": "quảng cáo Google"}
WEEKDAYS = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")

# Biểu đồ lưu lượng: SVG 720 x 200 (viewBox), lề trái 8, đáy dành 22 cho nhãn ngày.
W, H, PAD, FOOT = 720, 200, 8, 22


def token():
    return os.environ.get("CLOUDFLARE_RADAR_TOKEN", "").strip()


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse(parts):
    """Gộp các phần đã hỏi thành một bản gọn để lưu. parts: {tên: result của Radar}."""
    out = {}
    serie = (parts.get("traffic") or {}).get("serie_0") or {}
    stamps, values = serie.get("timestamps") or [], serie.get("values") or []
    points = [(stamp, _num(value)) for stamp, value in zip(stamps, values) if _num(value) is not None]
    if points:
        out["traffic"] = [[stamp, round(value, 4)] for stamp, value in points]
    for name in ("device", "bot"):
        summary = (parts.get(name) or {}).get("summary_0") or {}
        if summary:
            out[name] = {key: round(_num(value) or 0, 1) for key, value in summary.items()}
    speed = (parts.get("speed") or {}).get("summary_0") or {}
    if speed:
        out["speed"] = {key: round(_num(speed.get(key)) or 0, 1)
                        for key in ("bandwidthDownload", "bandwidthUpload", "latencyIdle", "jitterIdle", "packetLoss")}
    top = (parts.get("top") or {}).get("top_0") or []
    if top:
        out["top"] = [str(item.get("domain") or "")[:60] for item in top if item.get("domain")][:10]
    if "outages" in parts:
        outages = []
        for item in (parts.get("outages") or {}).get("annotations") or []:
            info = item.get("outage") or {}
            outages.append({"start": str(item.get("startDate") or "")[:16], "end": str(item.get("endDate") or "")[:16],
                            "cause": CAUSES.get(str(info.get("outageCause") or ""), "Chưa rõ nguyên nhân"),
                            "scope": str(item.get("scope") or "")[:80]})
        out["outages"] = outages
    return out if "traffic" in out or "device" in out else None


def fetch():
    key = token()
    if not key:
        return None
    parts = {}
    for name, path in PATHS.items():
        try:
            data = nguon_ngoai.get_json(BASE + path, headers={"Authorization": f"Bearer {key}"}, timeout=30)
        except Exception:
            continue
        if isinstance(data, dict) and data.get("success"):
            parts[name] = data.get("result") or {}
    return parse(parts)


SOURCE = nguon_ngoai.Source("radar-vn", lambda: fetch(), ttl=3 * 3600, retry=1800, keep=7 * 86400)


def chart(traffic):
    """Đường lưu lượng 7 ngày (giờ Việt Nam): toạ độ, vạch ngày, điểm để rê chuột, giờ cao điểm và giờ vắng nhất."""
    rows = []
    for stamp, value in traffic:
        try:
            moment = datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(VN)
        except ValueError:
            continue
        rows.append((moment, value))
    if len(rows) < 24:
        return None
    top = max(value for _, value in rows) or 1
    inner_w, inner_h = W - 2 * PAD, H - FOOT - PAD
    step = inner_w / (len(rows) - 1)
    points, dots = [], []
    for index, (moment, value) in enumerate(rows):
        x = round(PAD + index * step, 1)
        y = round(PAD + inner_h * (1 - value / top), 1)
        points.append(f"{x},{y}")
        dots.append({"x": x, "y": y, "pct": round(value / top * 100),
                     "label": f"{WEEKDAYS[moment.weekday()]} {moment.strftime('%d/%m')}, {moment.strftime('%H')} giờ"})
    days = []
    for index, (moment, _) in enumerate(rows):
        if moment.hour == 0:
            days.append({"x": round(PAD + index * step, 1), "label": f"{WEEKDAYS[moment.weekday()]} {moment.strftime('%d/%m')}"})
    by_hour = {}
    for moment, value in rows:
        by_hour.setdefault(moment.hour, []).append(value)
    average = {hour: sum(values) / len(values) for hour, values in by_hour.items()}
    peak = max(average, key=average.get)
    low = min(average, key=average.get)
    base = H - FOOT
    return {"w": W, "h": H, "base": base, "line": " ".join(points),
            "area": f"{PAD},{base} " + " ".join(points) + f" {points[-1].split(',')[0]},{base}",
            "dots": dots[::2], "days": days, "peak": peak, "low": low,
            "low_pct": round(average[low] / average[peak] * 100)}


def view():
    """Thẻ Internet Việt Nam ở /may-chu, hay None khi chưa có mã hay chưa có số."""
    if not token() and SOURCE.updated() is None:
        return None
    data = SOURCE.get()
    if not data:
        return None
    speed = data.get("speed") or {}
    device = data.get("device") or {}
    bot = data.get("bot") or {}
    top = [{"domain": domain, "behind": BEHIND.get(domain)} for domain in data.get("top") or []]
    return {
        "chart": chart(data.get("traffic") or []),
        "mobile": device.get("mobile"),
        "desktop": device.get("desktop"),
        "bot": bot.get("bot"),
        "down": speed.get("bandwidthDownload"),
        "up": speed.get("bandwidthUpload"),
        "latency": speed.get("latencyIdle"),
        "top": top,
        "outages": data.get("outages"),
        "updated": SOURCE.updated(),
    }
