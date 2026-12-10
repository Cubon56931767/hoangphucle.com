"""Lọc lượt xem của máy (bot) khỏi số lượt xem và nhật ký truy cập.

Bot ngày nay hay giả làm Chrome hay Safari, nên chỉ xem tên trình duyệt là không đủ. Mỗi lượt mở trang được xét:
1. Tên trình duyệt tự xưng là máy (bot, crawl, curl, headless...).
2. Đến từ mạng máy chủ đám mây (Tencent, Alibaba, Amazon, Google, Microsoft, OVH, Censys...), tra bằng file DB-IP
   ngay trên máy (ip_nguon.py). Không tính Akamai, Cloudflare, Fastly: Chuyển tiếp riêng tư của iCloud và WARP của
   người thật đi qua các mạng đó.
3. Không gửi Accept-Language: trình duyệt thật luôn gửi ngôn ngữ, công cụ tự động thường không.
4. Dò đường dẫn lạ (.php, .env, wp-...).
Lượt nào qua cả bốn lớp vẫn chỉ được cộng vào số lượt xem khi trang đã chạy JavaScript: nhịp báo "đang xem"
(/hien-dien.json) gửi ngay lúc mở trang sẽ xác nhận lượt đó (cột nguoi = 1). Bot thường không chạy JavaScript.
Nhịp gửi kèm mã ngẫu nhiên của lần mở trang (cột ma, app.visit_mark) để khớp đúng lượt kể cả khi IP đổi.

Nhật ký có IP (bảng visits) vẫn tự xoá sau 30 ngày như trang Quyền riêng tư hứa. Lượt bị loại vẫn nằm trong nhật ký,
cột ly_do ghi lý do, để trang Thống kê cho xem riêng người thật và bot.

Dọn lại số liệu cũ (chạy một lần trên Mac Mini, sau khi sao lưu): .venv/bin/python loc_bot.py don-lai
Đã chạy trên Mac Mini ngày 17/11/2026; file data/loc-bot-da-don-lai chặn chạy lại.
"""
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))
CONFIRM_MINUTES = 30
# File trong data/ ghi lúc đã chạy don-lai. Lệnh này chỉ chạy một lần: lần sau nó không phân biệt được lượt cũ
# (trước khi lọc bot) với lượt mới chưa chạy JavaScript.
DONE_MARK = "loc-bot-da-don-lai"

AGENT = re.compile(r"bot|crawl|spider|slurp|preview|monitor|curl|wget|python|httpx|headless|scrapy|go-http|java/|"
                   r"okhttp|axios|node-fetch|libwww|lighthouse|pingdom|uptime|scan", re.IGNORECASE)
PROBE = re.compile(r"\.(php|env|asp|aspx|jsp|cgi|ini|bak|sql)$|/wp-|/\.git|/cgi-bin|/phpmyadmin", re.IGNORECASE)

# Mạng máy chủ đám mây và dịch vụ quét Internet, theo số AS và theo tên trong file DB-IP.
CLOUD_ASNS = {
    45090, 132203, 132591, 133478,  # Tencent
    45102, 37963, 24429, 134963,  # Alibaba
    16509, 14618, 8987,  # Amazon
    15169, 396982, 19527,  # Google
    8075, 8068,  # Microsoft
    16276, 14061, 24940, 63949, 20473, 31898, 9009, 60068, 212238, 136907, 51167, 135377,
    398324, 398705, 398722, 202425, 211298, 208843, 211680,
}
CLOUD_WORDS = (
    "tencent", "alibaba", "aliyun", "amazon", "aws", "google", "microsoft", "azure", "ovh", "digitalocean", "hetzner",
    "linode", "vultr", "choopa", "constant company", "oracle", "m247", "datacamp", "cdn77", "contabo", "huawei cloud",
    "censys", "shodan", "driftnet", "internet vikings", "hydra communications", "ucloud", "serv.host", "custodiandc",
    "leaseweb", "scaleway", "online s.a.s", "ionos", "netcup", "hostinger", "hosting", "data center", "datacenter",
    "colocation", "dedicated", "vps", "server", "cloud computing", "byteplus", "bytedance", "kamatera", "zenlayer",
    "psychz", "quadranet", "packet host", "ipxo", "stark industries", "pfcloud", "aeza",
)
# Chuyển tiếp riêng tư iCloud, WARP, CDN: người thật đi qua, không coi là máy chủ.
PERSON_WORDS = ("akamai", "cloudflare", "fastly", "apple", "zscaler", "google fiber")

REASONS = {
    "ten": "Tự xưng là máy",
    "may-chu": "Mạng máy chủ đám mây",
    "thieu-ngon-ngu": "Không gửi ngôn ngữ trình duyệt",
    "do-tim": "Dò đường dẫn lạ",
}


def cloud_network(info):
    """Mạng này là máy chủ đám mây hay dịch vụ quét (không phải nhà mạng của người dùng)."""
    info = info or {}
    name = str(info.get("network") or "").lower()
    if any(word in name for word in PERSON_WORDS):
        return False
    return info.get("asn") in CLOUD_ASNS or any(word in name for word in CLOUD_WORDS)


def reason(agent, headers, info, path):
    """Lý do coi lượt này là máy, hoặc "" nếu trông như người thật."""
    if not agent or AGENT.search(agent):
        return "ten"
    if PROBE.search(path or ""):
        return "do-tim"
    if cloud_network(info):
        return "may-chu"
    if not (headers.get("Accept-Language") or "").strip():
        return "thieu-ngon-ngu"
    return ""


def vn_day(at):
    """Ngày giờ Việt Nam của một mốc UTC dạng ISO trong bảng visits."""
    try:
        moment = datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return datetime.now(VN).date().isoformat()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(VN).date().isoformat()


def confirm(db, ip, path, mark="", now=None):
    """Trang đã chạy JavaScript: xác nhận lượt mở trang này (trong 30 phút qua, chưa bị loại, chưa xác nhận) và cộng
    một vào số lượt xem của ngày đó. Tìm theo mã ngẫu nhiên trang cài sẵn (mark, app.visit_mark) trước, vì trình duyệt
    hay gửi nhịp bằng IP khác lúc mở trang; không có thì tìm lượt gần nhất cùng IP. Mỗi lần chỉ xác nhận một lượt
    đã ghi, nên số lượt xem không bao giờ vượt số lần mở trang thật. Trả về True nếu có lượt được xác nhận."""
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(minutes=CONFIRM_MINUTES)).isoformat(timespec="seconds")
    path = (path or "/")[:200]
    open_row = "path = ? AND at >= ? AND nguoi = 0 AND ly_do = '' ORDER BY id DESC LIMIT 1"
    row = None
    if mark:
        row = db.execute("SELECT id, at FROM visits WHERE ma = ? AND " + open_row, (mark, path, since)).fetchone()
    if row is None:
        row = db.execute("SELECT id, at FROM visits WHERE ip = ? AND " + open_row, (ip, path, since)).fetchone()
    if row is None:
        return False
    db.execute("UPDATE visits SET nguoi = 1 WHERE id = ?", (row[0],))
    db.execute(
        "INSERT INTO page_views (day, path, views) VALUES (?, ?, 1) ON CONFLICT (day, path) DO UPDATE SET views = views + 1",
        (vn_day(row[1]), path),
    )
    return True


def summary(db, since):
    """Số lượt theo loại từ một mốc: người thật (đã chạy JavaScript), chưa xác nhận, và máy theo từng lý do."""
    rows = db.execute("SELECT ly_do, nguoi, COUNT(*) FROM visits WHERE at >= ? GROUP BY ly_do, nguoi", (since,)).fetchall()
    out = {"nguoi": 0, "chua": 0, "may": 0, "ly_do": {key: 0 for key in REASONS}}
    for why, person, count in rows:
        if why:
            out["may"] += count
            out["ly_do"][why] = out["ly_do"].get(why, 0) + count
        elif person:
            out["nguoi"] += count
        else:
            out["chua"] += count
    return out


def clean_up(db, lookup, now=None):
    """Dọn lại số liệu cũ: chấm lại mọi lượt còn trong nhật ký theo mạng (lượt cũ không còn header nên chỉ xét được
    mạng và đường dẫn), coi lượt cũ không bị loại là người thật, rồi tính lại số lượt xem cho những ngày nhật ký còn
    đủ từ đầu ngày. Trả về (số lượt bị loại, số ngày được tính lại)."""
    rows = db.execute("SELECT id, ip, path, at, ly_do FROM visits").fetchall()
    removed = 0
    for visit_id, ip, path, _, known in rows:
        # Lượt trang mới đã chấm (đủ cả tên trình duyệt và ngôn ngữ) thì giữ lý do đó, đừng chấm lại thô hơn.
        why = known or ("do-tim" if PROBE.search(path or "") else "may-chu" if cloud_network(lookup(ip)) else "")
        db.execute("UPDATE visits SET ly_do = ?, nguoi = ? WHERE id = ?", (why, 0 if why else 1, visit_id))
        removed += bool(why)
    days = sorted({vn_day(at) for _, _, _, at, _ in rows})
    full = days[1:]  # Ngày đầu tiên có thể đã bị xoá một phần sau 30 ngày, giữ nguyên số cũ của ngày đó.
    for day in full:
        start = datetime.fromisoformat(day).replace(tzinfo=VN).astimezone(timezone.utc).isoformat(timespec="seconds")
        end = (datetime.fromisoformat(day).replace(tzinfo=VN) + timedelta(days=1)).astimezone(timezone.utc)
        counts = db.execute(
            "SELECT path, COUNT(*) FROM visits WHERE at >= ? AND at < ? AND ly_do = '' GROUP BY path",
            (start, end.isoformat(timespec="seconds")),
        ).fetchall()
        db.execute("DELETE FROM page_views WHERE day = ?", (day,))
        db.executemany("INSERT INTO page_views (day, path, views) VALUES (?, ?, ?)", [(day, p, c) for p, c in counts])
    return removed, len(full)


def main(argv):
    if argv[1:2] != ["don-lai"]:
        print("Cách dùng: .venv/bin/python loc_bot.py don-lai   (chạy trên Mac Mini, sau khi sao lưu data/site.db)")
        return 2
    import ip_nguon
    from pathlib import Path
    base = Path(__file__).resolve().parent
    done = base / "data" / DONE_MARK
    if done.exists():
        # Chạy lại sẽ coi mọi lượt mới chưa chạy JavaScript là người thật, làm sai số lượt xem.
        print(f"Đã dọn một lần rồi ({done.read_text(encoding='utf-8').strip()}). Không chạy lại.")
        return 1
    ip_nguon.use_dir(base / "data" / "geoip")
    db = sqlite3.connect(base / "data" / "site.db")
    try:
        cols = {row[1] for row in db.execute("PRAGMA table_info(visits)")}
        if not {"ly_do", "nguoi"} <= cols:
            print("Bảng visits chưa có cột ly_do, nguoi: khởi động lại trang một lần cho nó tự thêm cột rồi chạy lại.")
            return 1
        with db:
            removed, days = clean_up(db, ip_nguon.lookup)
        done.write_text(datetime.now(VN).isoformat(timespec="seconds") + "\n", encoding="utf-8")
        print(f"Đã đánh dấu {removed} lượt là máy và tính lại số lượt xem của {days} ngày.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
