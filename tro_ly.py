"""Trợ lý riêng qua Telegram: chi tiêu, hồ sơ du học, bản tin buổi sáng.

Mọi thứ ở đây chỉ bạn xem (qua bot hoặc /admin), không bao giờ hiện công khai.

Chi tiêu:
    /chi 45k ăn trưa          ghi một khoản chi 45.000 đồng
    /chi 1,2tr học phí IELTS  1.200.000 đồng (tr, triệu, k, nghìn, hoặc số đầy đủ)
    /thu 3tr lương thêm       ghi một khoản thu
    /chitieu                  tổng tháng này theo loại
    /xoachi                   xoá khoản vừa ghi
Hồ sơ du học:
    /hoso                     các trường đang theo dõi và hạn nộp
"""
import math
import re
import time
import unicodedata
from datetime import date, datetime, timedelta

from gio import TIMEZONE

AMOUNT_MAX = 10_000_000_000
NOTE_MAX = 200
BRIEF_AT = (7, 0)
# Trang chạy lại sau 7 giờ mà hôm nay chưa gửi bản tin thì gửi bù, nhưng chỉ trước giờ này.
CATCH_UP_UNTIL = (11, 0)
REMIND_DAYS = (7, 3, 1, 0)

# Loại chi tiêu, đoán theo chữ trong ghi chú (không dấu). Không khớp thì là "Khác".
CATEGORIES = (
    ("Ăn uống", ("an ", "an sang", "an trua", "an toi", "com", "pho", "bun", "banh", "ca phe", "cafe", "tra sua",
                 "nuoc", "do an", "an vat", "nha hang", "lau", "nuong", "highlands", "starbucks", "trua", "toi")),
    ("Đi lại", ("grab", "xang", "taxi", "xe", "be ", "gojek", "gui xe", "ve may bay", "tau", "bus", "uber")),
    ("Học tập", ("sach", "hoc", "ielts", "khoa hoc", "giao trinh", "photo", "in an", "le phi", "thi ")),
    ("Nhà ở", ("tien nha", "thue nha", "dien", "nuoc sinh hoat", "internet", "wifi", "gas")),
    ("Mua sắm", ("ao", "quan", "giay", "shopee", "lazada", "tiki", "mua ", "do dung")),
    ("Giải trí", ("phim", "netflix", "spotify", "game", "concert", "du lich", "choi")),
    ("Sức khoẻ", ("thuoc", "kham", "gym", "benh vien", "nha khoa")),
)

APP_STATUSES = {
    "chuan-bi": "Đang chuẩn bị",
    "da-nop": "Đã nộp",
    "bo-sung": "Trường hỏi thêm",
    "phong-van": "Phỏng vấn",
    "offer-dk": "Offer có điều kiện",
    "trung-tuyen": "Trúng tuyển",
    "tu-choi": "Bị từ chối",
    "rut": "Đã rút",
}
OPEN_STATUSES = ("chuan-bi",)


def fold(text):
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(char for char in text if unicodedata.category(char) != "Mn").lower()


def money(value):
    return f"{value:,.0f}".replace(",", ".") + " đ"


# --- Chi tiêu ---


def parse_amount(token):
    """ "45k" 45.000, "1,2tr" 1.200.000, "1.5 triệu" (đã nối), "150.000" 150.000, "150000". None nếu sai."""
    token = fold(token.strip())
    match = re.fullmatch(r"(\d+(?:[.,]\d+)*)\s*(k|nghin|ngan|tr|trieu|m|d|dong|vnd)?", token)
    if not match:
        return None
    number, unit = match.group(1), match.group(2) or ""
    # "1.200k" là một nghìn hai trăm nghìn: dấu chấm ngăn hàng nghìn, không phải dấu thập phân.
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", number):
        number = number.replace(".", "")
    # "1,2,3k" hay "1.2,3k" khớp mẫu trên nhưng không phải số, còn chuỗi số quá dài thành vô cực: đều trả None,
    # không ném lỗi (lỗi ở đây từng làm hỏng lệnh /chi trên Telegram và trang /admin/chi-tieu).
    try:
        if unit in ("k", "nghin", "ngan", "tr", "trieu", "m"):
            value = float(number.replace(".", "").replace(",", ".") if number.count(",") == 1 and "." not in number
                          else number.replace(",", "."))
            value *= 1000 if unit in ("k", "nghin", "ngan") else 1_000_000
        else:
            value = float(number.replace(".", "").replace(",", ""))
        if not math.isfinite(value):
            return None
        value = round(value)
    except (ValueError, OverflowError):
        return None
    return value if 0 < value <= AMOUNT_MAX else None


def guess_category(note):
    text = " " + fold(note) + " "
    for name, words in CATEGORIES:
        if any((" " + word) in text for word in words):
            return name
    return "Khác"


def add_entry(db, kind, rest, now):
    parts = rest.split(None, 1)
    amount = parse_amount(parts[0]) if parts else None
    note = " ".join(parts[1].split())[:NOTE_MAX] if len(parts) > 1 else ""
    if not amount:
        return f"Cách dùng: /{kind} 45k ăn trưa (k là nghìn, tr là triệu)."
    category = guess_category(note) if kind == "chi" else "Thu nhập"
    day = now.astimezone(TIMEZONE).date().isoformat()
    cursor = db.execute(
        "INSERT INTO expenses (spent_on, amount, kind, category, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (day, amount, kind, category, note, now.isoformat(timespec="seconds")),
    )
    total = month_total(db, now.astimezone(TIMEZONE).date(), "chi")
    word = "chi" if kind == "chi" else "thu"
    return f"Đã ghi {word} {money(amount)} ({category}){', ' + note if note else ''}. Số {cursor.lastrowid}. Tháng này đã chi {money(total)}."


def month_range(day):
    first = day.replace(day=1)
    following = (first + timedelta(days=32)).replace(day=1)
    return first.isoformat(), following.isoformat()


def month_total(db, day, kind):
    start, end = month_range(day)
    return db.execute("SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE kind = ? AND spent_on >= ? AND spent_on < ?",
                      (kind, start, end)).fetchone()[0]


def month_summary(db, day):
    start, end = month_range(day)
    rows = db.execute(
        "SELECT category, SUM(amount) AS total, COUNT(*) AS count FROM expenses "
        "WHERE kind = 'chi' AND spent_on >= ? AND spent_on < ? GROUP BY category ORDER BY total DESC",
        (start, end),
    ).fetchall()
    return {
        "categories": [{"name": row["category"], "total": row["total"], "count": row["count"]} for row in rows],
        "spent": month_total(db, day, "chi"),
        "earned": month_total(db, day, "thu"),
    }


def summary_text(db, rest, now):
    day = now.astimezone(TIMEZONE).date()
    data = month_summary(db, day)
    if not data["spent"] and not data["earned"]:
        return f"Tháng {day:%m/%Y} chưa ghi khoản nào."
    lines = [f"Tháng {day:%m/%Y}: chi {money(data['spent'])}, thu {money(data['earned'])}."]
    for item in data["categories"]:
        share = item["total"] / data["spent"] * 100 if data["spent"] else 0
        lines.append(f"- {item['name']}: {money(item['total'])} ({share:.0f}%, {item['count']} lần)")
    return "\n".join(lines)


def delete_last(db, rest, now):
    row = db.execute("SELECT * FROM expenses ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return "Chưa có khoản nào."
    db.execute("DELETE FROM expenses WHERE id = ?", (row["id"],))
    return f"Đã xoá khoản {money(row['amount'])}{', ' + row['note'] if row['note'] else ''}."


# --- Hồ sơ du học ---


def upcoming_deadlines(db, today, within=30):
    rows = db.execute(
        "SELECT * FROM applications WHERE deadline IS NOT NULL AND deadline >= ? AND deadline <= ? "
        "AND status IN ({}) ORDER BY deadline".format(",".join("?" * len(OPEN_STATUSES))),
        (today.isoformat(), (today + timedelta(days=within)).isoformat(), *OPEN_STATUSES),
    ).fetchall()
    result = []
    for row in rows:
        left = (date.fromisoformat(row["deadline"]) - today).days
        missing = db.execute("SELECT COUNT(*) FROM app_items WHERE app_id = ? AND done = 0", (row["id"],)).fetchone()[0]
        result.append({**dict(row), "left": left, "missing": missing})
    return result


def deadline_line(item):
    when = "hôm nay" if item["left"] == 0 else f"còn {item['left']} ngày"
    extra = f", thiếu {item['missing']} giấy tờ" if item["missing"] else ""
    return f"{item['school']} ({item['program']}): hạn {date.fromisoformat(item['deadline']):%d/%m}, {when}{extra}"


def reminders(db, today):
    """Chỉ nhắc đúng các mốc 7, 3, 1 và 0 ngày trước hạn, để không nhắc mỗi ngày."""
    return [deadline_line(item) for item in upcoming_deadlines(db, today, max(REMIND_DAYS)) if item["left"] in REMIND_DAYS]


def applications_text(db, rest, now):
    rows = db.execute("SELECT * FROM applications ORDER BY deadline IS NULL, deadline, id").fetchall()
    if not rows:
        return "Chưa có trường nào. Thêm ở /admin/du-hoc."
    lines = []
    for row in rows:
        missing = db.execute("SELECT COUNT(*) FROM app_items WHERE app_id = ? AND done = 0", (row["id"],)).fetchone()[0]
        deadline = f", hạn {date.fromisoformat(row['deadline']):%d/%m/%Y}" if row["deadline"] else ""
        extra = f", thiếu {missing}" if missing else ""
        lines.append(f"- {row['school']} ({row['program']}): {APP_STATUSES[row['status']]}{deadline}{extra}")
    return "\n".join(lines)


# --- Chạy theo giờ ---


def next_time(now, hour, minute):
    moment = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return moment if moment > now else moment + timedelta(days=1)


def morning_loop(send, compose, prepare, stop=None, last_sent=None, remember=None):
    """Mỗi sáng: 6:58 gọi prepare() để bảng giá lấy số mới, 7:00 gửi compose().

    last_sent() trả về ngày gần nhất đã gửi (lưu trong cơ sở dữ liệu), remember(ngày) ghi lại sau khi gửi được.
    Có hai hàm này thì mỗi ngày gửi đúng một lần dù trang khởi động lại, và máy chạy lại sau 7 giờ (mất điện,
    khởi động lại đúng lúc 7 giờ) thì gửi bù trước CATCH_UP_UNTIL. Gửi lỗi thì vài phút sau thử lại, tới CATCH_UP_UNTIL.
    Chưa từng ghi ngày gửi (lần đầu chạy bản có ghi nhớ) thì không gửi bù, kẻo trùng bản tin đã gửi sáng đó."""
    import logging

    log = logging.getLogger("site.brief")
    sent_day = None  # Nhớ cả trong bộ nhớ, phòng khi ghi vào cơ sở dữ liệu bị lỗi: không gửi hai lần.

    def recorded():
        if last_sent is None:
            return None
        try:
            return last_sent()
        except Exception as error:
            log.warning("Không đọc được ngày gửi bản tin: %s", type(error).__name__)
            return None

    def already_sent(day):
        return sent_day == day or recorded() == day

    while not (stop and stop.is_set()):
        now = datetime.now(TIMEZONE)
        target = next_time(now, *BRIEF_AT)
        if last_sent is not None and target.date() > now.date() and (now.hour, now.minute) < CATCH_UP_UNTIL:
            previous = sent_day or recorded()
            if previous is not None and previous < now.date():
                target = now + timedelta(minutes=2)  # Gửi bù, chừa 2 phút cho bảng giá lấy số mới như mọi sáng.
        warm = target - timedelta(minutes=2)
        for moment, action in ((warm, prepare), (target, None)):
            wait = (moment - datetime.now(TIMEZONE)).total_seconds()
            if wait > 0:
                if stop:
                    if stop.wait(wait):
                        return
                else:
                    time.sleep(wait)
            if action:
                try:
                    action()
                except Exception:  # Lấy số trước không được thì bản tin vẫn gửi, phần thiếu ghi "chưa có".
                    pass
        day = target.date()
        if not already_sent(day):
            try:
                send(compose())
            except Exception as error:  # Vòng nền không được chết.
                log.warning("Không gửi được bản tin: %s", type(error).__name__)
            else:
                sent_day = day
                if remember is not None:
                    try:
                        remember(day)
                    except Exception as error:
                        log.warning("Không ghi được ngày gửi bản tin: %s", type(error).__name__)
        if stop is None:
            time.sleep(61)
