"""Hộp thư thời gian (/hop-thu-thoi-gian): khách viết một lá thư, niêm lại, tới ngày hẹn mới mở cho mọi người đọc.

Quy tắc giữ kín, kiểm thử ở tests/test_hop_thu.py:
- Trước ngày mở, chữ trong thư không bao giờ được gửi tới trình duyệt của khách: không ở trang HTML, không ở bản chữ
  cho curl, không ở bản JSON. Mọi chỗ đưa thư ra cho khách đều đi qua card(), và chỉ card() được chép nội dung thư,
  khi thư đã duyệt, đã tới ngày mở và không phải thư riêng.
- Thư riêng ("chỉ chủ trang được đọc"): tới ngày mở thì trang chỉ ghi "thư riêng cho chủ trang đã mở".
- Chủ trang (đã đăng nhập) thấy hết, ở /admin/hop-thu và ngay trên trang (owner=True).

Thư mới nằm chờ duyệt. Thư bị từ chối thì xoá tên và nội dung ngay, chỉ giữ ngày để link riêng của khách báo kết quả.
Không xin email: sau khi gửi, khách nhận một link có mã ngẫu nhiên (/hop-thu-thoi-gian/thu/<mã>) để xem lại tình trạng.
File này không gọi mạng. app.py lo phần form, chống gửi tràn, báo Telegram và trang quản trị.
"""
import calendar
import re
import secrets
from datetime import date

import ban_chu
from terminal_card import SITE_URL, plain, wrap

NAME_MAX = 40
BODY_MAX = 2000
# Mỗi cặp là (số lần tối đa, trong bao nhiêu giây), như Sổ lưu bút nhưng chặt hơn vì thư dài hơn.
LIMITS = ((3, 600), (10, 86400))
PENDING_MAX = 200
SHOWN_MAX = 200
# Mốc có sẵn: (giá trị trong form, chữ hiện ra, số tháng).
PRESETS = (("3-thang", "3 tháng", 3), ("6-thang", "6 tháng", 6), ("1-nam", "1 năm", 12), ("2-nam", "2 năm", 24),
           ("5-nam", "5 năm", 60))
PRESET_MONTHS = {value: months for value, _, months in PRESETS}
CUSTOM = "ngay-khac"
DEFAULT_CHOICE = "1-nam"
# Ngày tự chọn: sớm nhất một tháng nữa, xa nhất mười năm nữa.
MIN_MONTHS = 1
MAX_MONTHS = 120
ANONYMOUS = "Người giấu tên"
TOKEN = re.compile(r"[A-Za-z0-9_-]{20,64}")
PRIVATE_OPENED = "Thư riêng cho chủ trang đã mở."
THANKS = ("Đã niêm thư. Mình sẽ đọc và duyệt sớm. Bạn lưu lại link của trang này nhé: trang không xin email, "
          "nên đây là cách duy nhất để xem lại lá thư.")
# Ô bẫy có chữ (robot): vẫn báo thành công, nhưng không có link riêng nào cả.
BOT_THANKS = "Đã niêm thư. Mình sẽ đọc và duyệt sớm."
# Việc chủ trang làm ở /admin/hop-thu, kèm lời báo sau khi làm xong.
ACTIONS = {
    "duyet": "Đã duyệt. Thư hiện thành phong bì niêm trên trang, tới ngày mới mở.",
    "tu-choi": "Đã từ chối, tên và nội dung thư đã xoá.",
    "xoa": "Đã xoá lá thư.",
}
ADMIN_SHOWN = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS time_letters (
    id INTEGER PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    private INTEGER NOT NULL DEFAULT 0 CHECK (private IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at TEXT NOT NULL,
    sent_on TEXT NOT NULL,
    open_on TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS time_letters_open ON time_letters (status, open_on);
"""


# --- Ngày mở ---


def add_months(day, months):
    """Cộng tháng, ngày lớn hơn số ngày của tháng đích thì lấy ngày cuối tháng (31/1 cộng 1 tháng là 28/2)."""
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def open_range(today):
    """Khoảng được chọn khi tự điền ngày: (sớm nhất, xa nhất), tính cả hai đầu."""
    return add_months(today, MIN_MONTHS), add_months(today, MAX_MONTHS)


def choose_open_date(choice, custom, today):
    """Ngày mở từ form: (date, None) hoặc (None, lời báo lỗi thân thiện)."""
    choice = choice if isinstance(choice, str) else ""
    custom = (custom if isinstance(custom, str) else "").strip()[:10]
    if choice in PRESET_MONTHS:
        if custom:
            return None, ("Bạn vừa chọn một mốc có sẵn vừa điền ngày. Muốn dùng ngày đã điền thì chọn \"Ngày khác\", "
                          "không thì xoá ngày đi nhé.")
        return add_months(today, PRESET_MONTHS[choice]), None
    if choice not in (CUSTOM, ""):
        return None, "Bạn chọn lại ngày mở thư nhé."
    if not custom:
        return None, "Bạn chọn ngày mở thư nhé."
    try:
        opens = date.fromisoformat(custom)
    except ValueError:
        return None, "Ngày mở thư chưa đúng. Bạn chọn lại trên lịch nhé."
    first, last = open_range(today)
    if not first <= opens <= last:
        return None, (f"Ngày mở phải từ {first:%d/%m/%Y} (một tháng nữa) tới {last:%d/%m/%Y} (mười năm nữa). "
                      "Bạn chọn lại nhé.")
    return opens, None


def check(name, body, choice, custom, today, has_link):
    """Kiểm tra thư đã làm sạch chữ. Trả về (ngày mở hoặc None, danh sách lỗi)."""
    errors = []
    if len(name) > NAME_MAX:
        errors.append(f"Tên dài tối đa {NAME_MAX} ký tự.")
    if not body:
        errors.append("Bạn nhớ viết thư nhé.")
    elif len(body) > BODY_MAX:
        errors.append(f"Thư dài tối đa {BODY_MAX} ký tự, thư của bạn đang có {len(body)} ký tự.")
    # Chỉ dò link khi độ dài đã hợp lệ, để chuỗi quá dài không làm máy phải tính lâu.
    if not errors and (has_link(name) or has_link(body)):
        errors.append("Thư không được chứa đường link.")
    opens, problem = choose_open_date(choice, custom, today)
    if problem:
        errors.append(problem)
    return opens, errors


# --- Ghi và duyệt ---


def new_token():
    """Mã trong link riêng của khách: 144 bit ngẫu nhiên, không đoán được."""
    return secrets.token_urlsafe(18)


def add(db, name, body, private, today, opens, stamp):
    """Lưu thư mới, chờ duyệt. Trả về mã link riêng, hoặc None khi đã có quá nhiều thư chờ duyệt.
    db phải đang trong một giao dịch (BEGIN IMMEDIATE) để hai người gửi cùng lúc không vượt PENDING_MAX."""
    pending = db.execute("SELECT COUNT(*) FROM time_letters WHERE status = 'pending'").fetchone()[0]
    if pending >= PENDING_MAX:
        return None
    token = new_token()
    db.execute(
        "INSERT INTO time_letters (token, name, body, private, created_at, sent_on, open_on) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (token, name, body, 1 if private else 0, stamp, today.isoformat(), opens.isoformat()),
    )
    return token


def decide(db, letter_id, action, stamp):
    """duyet, tu-choi (xoá luôn tên và nội dung), xoa. Trả về True nếu có đổi gì."""
    if action == "duyet":
        cursor = db.execute("UPDATE time_letters SET status = 'approved', decided_at = ? "
                            "WHERE id = ? AND status = 'pending'", (stamp, letter_id))
    elif action == "tu-choi":
        cursor = db.execute("UPDATE time_letters SET status = 'rejected', name = '', body = '', decided_at = ? "
                            "WHERE id = ? AND status = 'pending'", (stamp, letter_id))
    elif action == "xoa":
        cursor = db.execute("DELETE FROM time_letters WHERE id = ?", (letter_id,))
    else:
        return False
    return cursor.rowcount > 0


def find(db, token):
    """Thư theo mã link riêng. Mã sai dạng thì không hỏi cơ sở dữ liệu."""
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        return None
    return db.execute("SELECT * FROM time_letters WHERE token = ?", (token,)).fetchone()


# --- Chữ cho trang ---


def _day(value):
    return date.fromisoformat(value)


def countdown(opens, today):
    """"còn 1 năm 2 tháng", "còn 3 tháng 5 ngày", "còn 12 ngày", "mở vào ngày mai", "đã mở"."""
    days = (opens - today).days
    if days <= 0:
        return "đã mở"
    if days == 1:
        return "mở vào ngày mai"
    if days < 60:
        return f"còn {days} ngày"
    months = (opens.year - today.year) * 12 + opens.month - today.month
    if add_months(today, months) > opens:
        months -= 1
    years, rest = divmod(months, 12)
    parts = [f"{years} năm"] if years else []
    if rest:
        parts.append(f"{rest} tháng")
    if not years:
        left = (opens - add_months(today, months)).days
        if left:
            parts.append(f"{left} ngày")
    return "còn " + " ".join(parts)


def progress(sent, opens, today):
    """Phần trăm quãng đường từ ngày gửi tới ngày mở, từ 0 tới 100."""
    total = (opens - sent).days
    if total <= 0:
        return 100
    return max(0, min(100, round((today - sent).days * 100 / total)))


def card(row, today, owner=False):
    """Một lá thư đã sẵn để đưa ra trang. Đây là chỗ duy nhất chép nội dung thư:
    - text: chỉ khi thư đã duyệt, đã tới ngày mở và không phải thư riêng. Khách thấy đúng phần này.
    - owner_text: chỉ khi owner=True (chủ trang đã đăng nhập)."""
    sent, opens = _day(row["sent_on"]), _day(row["open_on"])
    opened = opens <= today
    private = bool(row["private"])
    public = row["status"] == "approved" and opened and not private
    return {
        "id": row["id"], "name": plain(row["name"]) or ANONYMOUS,
        "status": row["status"], "private": private, "opened": opened,
        "sent_iso": sent.isoformat(), "open_iso": opens.isoformat(),
        "sent_text": f"{sent:%d/%m/%Y}", "open_text": f"{opens:%d/%m/%Y}",
        "countdown": countdown(opens, today), "progress": progress(sent, opens, today),
        "text": row["body"] if public else "",
        "owner_text": row["body"] if owner else "",
    }


def board(db, today, owner=False):
    """Mọi thứ trang /hop-thu-thoi-gian cần. Thư đang niêm: mở sớm nhất trước. Thư đã mở: mở gần đây nhất trước."""
    day = today.isoformat()
    sealed = db.execute(
        "SELECT * FROM time_letters WHERE status = 'approved' AND open_on > ? ORDER BY open_on, id LIMIT ?",
        (day, SHOWN_MAX)).fetchall()
    opened = db.execute(
        "SELECT * FROM time_letters WHERE status = 'approved' AND open_on <= ? ORDER BY open_on DESC, id DESC LIMIT ?",
        (day, SHOWN_MAX)).fetchall()
    counts = db.execute(
        "SELECT COALESCE(SUM(status = 'approved' AND open_on > ?), 0), "
        "COALESCE(SUM(status = 'approved' AND open_on <= ?), 0), COALESCE(SUM(status = 'pending'), 0) "
        "FROM time_letters", (day, day)).fetchone()
    view = {
        "sealed": [card(row, today, owner) for row in sealed],
        "opened": [card(row, today, owner) for row in opened],
        "sealed_count": counts[0], "opened_count": counts[1],
        "pending_count": counts[2] if owner else 0, "owner": owner,
    }
    view["next"] = view["sealed"][0] if view["sealed"] else None
    return view


def admin_lists(db, today):
    """Cho /admin/hop-thu: chủ trang thấy hết nội dung (owner=True)."""
    day = today.isoformat()

    def cards(where, order, *params):
        rows = db.execute(f"SELECT * FROM time_letters WHERE {where} ORDER BY {order} LIMIT ?", (*params, ADMIN_SHOWN))
        return [card(row, today, owner=True) for row in rows]

    return {
        "pending": cards("status = 'pending'", "created_at, id"),
        "sealed": cards("status = 'approved' AND open_on > ?", "open_on, id", day),
        "opened": cards("status = 'approved' AND open_on <= ?", "open_on DESC, id DESC", day),
        "rejected": cards("status = 'rejected'", "created_at DESC, id DESC"),
    }


def form_options(today, chosen=DEFAULT_CHOICE):
    """Các mốc cho form, kèm ngày mở cụ thể để khách thấy trước."""
    options = [{"value": value, "label": label, "date": f"{add_months(today, months):%d/%m/%Y}",
                "checked": chosen == value} for value, label, months in PRESETS]
    first, last = open_range(today)
    return {"presets": options, "custom_checked": chosen == CUSTOM, "min": first.isoformat(), "max": last.isoformat(),
            "min_text": f"{first:%d/%m/%Y}", "max_text": f"{last:%d/%m/%Y}"}


STATUS_TEXT = {
    "pending": "Đang chờ mình đọc và duyệt",
    "sealed": "Đã duyệt, thư đang niêm",
    "opened": "Đã tới ngày, thư đã mở",
    "rejected": "Mình không đăng lá thư này",
}


def status(item):
    """pending, sealed, opened hoặc rejected cho trang link riêng."""
    if item["status"] == "approved":
        return "opened" if item["opened"] else "sealed"
    return item["status"]


# --- JSON và bản chữ cho curl: luôn là phần khách được xem, kể cả khi chủ trang đang đăng nhập ---


def as_json(view):
    def entry(item):
        return {"ten": item["name"], "gui_ngay": item["sent_iso"], "mo_ngay": item["open_iso"],
                "con_lai": item["countdown"], "thu_rieng": item["private"] if item["opened"] else None,
                "noi_dung": item["text"] or None}

    return {"dang_niem": [entry(item) for item in view["sealed"]], "da_mo": [entry(item) for item in view["opened"]],
            "so_dang_niem": view["sealed_count"], "so_da_mo": view["opened_count"]}


def text(pen, view):
    """curl hoangphucle.com/hop-thu-thoi-gian"""
    lines = [wrap("Thư khách gửi tương lai. Trước ngày mở, trang không gửi đi chữ nào của thư, kể cả cho curl.",
                  ban_chu.WIDTH), ""]
    lines.append(pen.bold(f"Đang niêm ({view['sealed_count']})"))
    if not view["sealed"]:
        lines.append("  Chưa có lá nào đang niêm.")
    # Tên một dòng, ngày một dòng: tên dài tới NAME_MAX ký tự vẫn vừa màn hình 80 cột.
    for item in view["sealed"]:
        lines += [f"  {item['name']}",
                  f"    gửi ngày {item['sent_text']}, mở ngày {item['open_text']} · {item['countdown']}"]
    lines += ["", pen.bold(f"Đã mở ({view['opened_count']})")]
    if not view["opened"]:
        lines.append("  Chưa có lá nào tới ngày mở.")
    for item in view["opened"]:
        lines += [f"  {pen.green(item['name'])}", f"    gửi ngày {item['sent_text']}, mở ngày {item['open_text']}"]
        lines += [f"    {PRIVATE_OPENED}"] if item["private"] else _indented(item["text"])
        lines.append("")
    if not view["opened"]:
        lines.append("")
    lines.append(pen.dim(f"Viết thư: mở {SITE_URL}/hop-thu-thoi-gian trong trình duyệt."))
    return ban_chu.page(pen, "Hộp thư thời gian", lines)


def _indented(body, indent="    "):
    """Nội dung thư cho curl: giữ xuống dòng của người viết, gói chữ cho vừa màn hình, bỏ ký tự điều khiển."""
    lines = []
    for paragraph in body.split("\n"):
        words = plain(paragraph)
        lines.append(indent + wrap(words, ban_chu.WIDTH - len(indent), indent) if words else "")
    return lines


def status_text(pen, item):
    """curl link riêng: tình trạng, không bao giờ kèm nội dung trước ngày mở."""
    state = status(item)
    lines = [f"Người gửi: {item['name']}", f"Gửi ngày: {item['sent_text']}", f"Mở ngày: {item['open_text']}",
             f"Tình trạng: {STATUS_TEXT[state]}"]
    if state in ("pending", "sealed"):
        lines.append(f"Còn lại: {item['countdown']}")
    if item["private"] and state != "rejected":
        lines.append("Thư riêng: chỉ chủ trang đọc.")
    if state == "opened":
        lines.append("")
        lines += [PRIVATE_OPENED] if item["private"] else _indented(item["text"], "")
    return ban_chu.page(pen, "Lá thư của bạn", lines)


# --- Báo chủ trang ---


def notify_text(db, site_url=SITE_URL):
    """Tin Telegram khi có thư mới: chỉ có số thư, không kèm tên hay nội dung của khách."""
    pending = db.execute("SELECT COUNT(*) FROM time_letters WHERE status = 'pending'").fetchone()[0]
    return f"Có thư mới ở Hộp thư thời gian. Chờ duyệt: {pending}. Đọc và duyệt ở {site_url}/admin/hop-thu"


def brief_lines(db, today, site_url=SITE_URL):
    """Dòng cho bản tin buổi sáng: hôm nay mở bao nhiêu lá, bao nhiêu lá chờ duyệt. Không có gì thì danh sách rỗng."""
    day = today.isoformat()
    opened, private = db.execute(
        "SELECT COUNT(*), COALESCE(SUM(private), 0) FROM time_letters WHERE status = 'approved' AND open_on = ?",
        (day,)).fetchone()
    pending = db.execute("SELECT COUNT(*) FROM time_letters WHERE status = 'pending'").fetchone()[0]
    lines = []
    if opened:
        extra = f", trong đó {private} lá chỉ gửi riêng cho bạn" if private else ""
        lines.append(f"Hộp thư thời gian: hôm nay mở {opened} lá thư{extra}. Đọc ở {site_url}/admin/hop-thu")
    if pending:
        lines.append(f"Hộp thư thời gian: {pending} lá đang chờ bạn duyệt.")
    return lines
