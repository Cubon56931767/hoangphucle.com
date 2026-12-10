"""Lưu số liệu toàn thị trường mỗi phiên (độ rộng, nhóm ngành, khối ngoại, VN-Index) để vẽ biểu đồ theo thời gian.

- Bảng thi_truong_ngay: mỗi phiên một dòng. day là ngày giao dịch 'YYYY-MM-DD', data là JSON số thô (đồng, phần trăm).
  Số tính bằng đúng hàm của trang Thị trường (co_phieu.market_numbers), nên số lưu và số trên trang không bao giờ lệch.
- loop() chạy trong serve.py. Ngày thường, sau giờ đóng cửa (giờ Việt Nam): ghi lúc 15:15, rồi ghi đè lúc 15:45 để có
  đủ số về muộn. Máy khởi động lại sau 15:15 mà chưa có phiên hôm nay thì ghi luôn. Ngày lễ, VNDirect vẫn báo phiên
  trước đó, nên chỉ ghi phiên nào dưới đúng ngày của phiên đó, không bao giờ dưới ngày khác.
- Bù phiên cũ: VNDirect nhận cả ngày đã qua. Ngày nào có phiên thì xem biểu đồ ngày của VN-Index (dchart).
  Chạy tay: `.venv/bin/python lich_su_thi_truong.py bu 90`. Không chạy tay thì loop() tự bù chậm, 4 phiên một giờ,
  tới khi đủ 90 phiên gần nhất.
- Giữ hết, không xoá. Mỗi phiên khoảng 9 KB (đo tháng 11/2026), một năm khoảng 250 phiên, tức chừng 2 MB.
- MARKET_ENABLED=0 (kiểm thử) thì không gọi mạng, không ghi gì.
"""
import json
import logging
import os
import re
import sqlite3
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import co_phieu
from gio import TIMEZONE

log = logging.getLogger("site.lich_su_thi_truong")

BASE_DIR = Path(__file__).resolve().parent
SCHEMA = """
CREATE TABLE IF NOT EXISTS thi_truong_ngay (day TEXT PRIMARY KEY, saved_at TEXT NOT NULL, data TEXT NOT NULL);
"""
INDEX = "VNINDEX"
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# Hai lượt ghi mỗi ngày giao dịch (giờ Việt Nam). Lượt sau ghi đè lượt trước, để có cả số khối ngoại về muộn.
PASSES = ((15, 15), (15, 45))
CHECK_SECONDS = 60
RETRY_SECONDS = 5 * 60
RETRY_MAX = 60 * 60
TARGET_SESSIONS = 90
MAX_SESSIONS = 250
DEFAULT_DAYS = 60
# loop() bù một phiên cũ mỗi 15 phút (4 phiên một giờ). Chạy tay thì nhanh hơn, nhưng không quá một phiên mỗi 3 giây.
BACKFILL_EVERY = 15 * 60
PACE_SECONDS = 3
FAILS_IN_ROW = 3
FAILED_DAY_WAIT = 6 * 3600
LIVE_CALENDAR_DAYS = 30
CACHE_ENTRIES = 4

SAVED, OTHER_DAY, NO_SESSION, FAILED = "saved", "other_day", "no_session", "failed"

_payloads = {}


def enabled():
    return os.environ.get("MARKET_ENABLED", "1") != "0"


def default_db_path():
    return Path(os.environ.get("SITE_DB_PATH", BASE_DIR / "data" / "site.db"))


# --- Số của một phiên ---


def snapshot(market, sectors, index=None):
    """Bản lưu của một phiên, đúng các khoá: breadth, sectors, foreign và (nếu có) index. Thiếu số thì trả None.
    market và sectors là đúng thứ co_phieu.fetch_market_day và co_phieu._fetch_sectors trả về.
    index dạng {"VNINDEX": {"close": 1740.73, "pct": -0.12}}, không có thì bỏ khoá này."""
    numbers = co_phieu.market_numbers(market, sectors)
    if not numbers or not numbers["breadth"]:
        return None
    data = {"breadth": numbers["breadth"], "sectors": numbers["sectors"], "foreign": numbers["foreign"]}
    if index:
        data["index"] = index
    return data


def index_on(calendar, day):
    """VN-Index đóng cửa phiên `day` và % so với phiên liền trước, từ lịch phiên [(ngày, giá đóng cửa)] cũ tới mới."""
    for position, (when, close) in enumerate(calendar or ()):
        if when == day:
            if position == 0:
                return None
            previous = calendar[position - 1][1]
            return {INDEX: {"close": close, "pct": (close - previous) / previous * 100}}
    return None


# --- Bảng thi_truong_ngay ---


def ensure_table(db):
    db.executescript(SCHEMA)


def _check_day(day):
    if not isinstance(day, str) or not DAY.fullmatch(day):
        raise ValueError("Ngày phải có dạng YYYY-MM-DD")
    date.fromisoformat(day)
    return day


def _stamp(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")


def record(db, day, data, now=None):
    """Ghi (hay ghi đè) phiên `day`. Một câu lệnh duy nhất, nên hoặc ghi trọn, hoặc không ghi gì."""
    _check_day(day)
    if not isinstance(data, dict) or not data.get("breadth"):
        raise ValueError("Bản lưu thiếu số")
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    stamp = _stamp(now)
    with db:
        db.execute(
            "INSERT INTO thi_truong_ngay (day, saved_at, data) VALUES (?, ?, ?) "
            "ON CONFLICT (day) DO UPDATE SET saved_at = excluded.saved_at, data = excluded.data",
            (day, stamp, text),
        )
    _payloads.clear()


def load(db, days=DEFAULT_DAYS):
    """[(ngày, số)] của `days` phiên gần nhất đã lưu, cũ tới mới. Dòng hỏng (JSON lạ) thì bỏ qua."""
    rows = db.execute("SELECT day, data FROM thi_truong_ngay ORDER BY day DESC LIMIT ?", (max(int(days), 0),)).fetchall()
    found = []
    for day, text in reversed(rows):
        try:
            when = date.fromisoformat(_check_day(day))
            data = json.loads(text)
        except (TypeError, ValueError, RecursionError):
            continue
        if isinstance(data, dict):
            found.append((when, data))
    return found


def stored_days(db):
    return {row[0] for row in db.execute("SELECT day FROM thi_truong_ngay")}


def saved_at(db, day):
    """Lúc đã ghi phiên `day` (datetime có múi giờ), chưa ghi thì None."""
    row = db.execute("SELECT saved_at FROM thi_truong_ngay WHERE day = ?", (day,)).fetchone()
    if not row:
        return None
    try:
        stamp = datetime.fromisoformat(row[0])
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=timezone.utc)  # Lạ thì coi như ghi từ lâu, lượt sau ghi lại.
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def days_param(text):
    """Số phiên khách xin qua ?ngay=, từ 1 tới MAX_SESSIONS. Lạ thì lấy mặc định."""
    if isinstance(text, str) and text.isdigit() and len(text) <= 4:
        return max(1, min(int(text), MAX_SESSIONS))
    return DEFAULT_DAYS


def payload(db, days):
    """JSON cho /thi-truong/lich-su.json: {"days": [{"day": "YYYY-MM-DD", "breadth": ..., "sectors": ...,
    "foreign": ..., "index": ...}]}, cũ tới mới. Giữ sẵn bản đã dựng tới khi bảng có phiên mới, vì 250 phiên là vài MB."""
    stamp = tuple(db.execute("SELECT count(*), max(saved_at) FROM thi_truong_ngay").fetchone())
    key = (days, stamp)
    hit = _payloads.get(key)
    if hit is not None:
        return hit
    text = json.dumps({"days": [{"day": when.isoformat(), **data} for when, data in load(db, days)]},
                      ensure_ascii=False, separators=(",", ":"))
    if len(_payloads) >= CACHE_ENTRIES:
        _payloads.clear()
    _payloads[key] = text
    return text


# --- Lấy số từ VNDirect (chỉ máy chủ gọi; kiểm thử thay các hàm này) ---


def fetch_latest_day():
    return co_phieu.latest_market_day()


def fetch_day(day):
    return co_phieu.fetch_market_day(day)


def fetch_sectors():
    # Dùng chung bản nhóm ngành trang Thị trường đã giữ (7 ngày), trong giới hạn số lần gọi của co_phieu.
    return co_phieu._cached(("sectors",), co_phieu._fetch_sectors)


def fetch_calendar(days):
    """Lịch phiên [(ngày, VN-Index đóng cửa)] cũ tới mới trong `days` ngày gần nhất, từ biểu đồ ngày của dchart.
    Có cả phiên đang diễn ra, nên ai dùng phải tự bỏ phiên hôm nay khi chưa đóng cửa."""
    end = int(time.time())
    rows = co_phieu.parse_history(co_phieu._get_json(
        co_phieu.HISTORY_URL.format(code=INDEX, start=end - days * 86400, end=end)))
    return [(when, close) for when, close, _ in rows] if rows else None


def calendar_days(sessions):
    """Số ngày lịch cần xin để có đủ `sessions` phiên và một phiên trước đó (để tính % của VN-Index), kể cả Tết."""
    return sessions * 7 // 5 + 45


def collect(day, sectors, calendar=None):
    """Lấy số của phiên `day` (chuỗi YYYY-MM-DD) và dựng bản lưu. Thiếu số thì trả None."""
    market = fetch_day(day)
    if not market or market.get("day") != day:
        return None
    return snapshot(market, sectors, index_on(calendar, date.fromisoformat(day)))


def record_latest(db, now):
    """Lượt ghi sau giờ đóng cửa (now là giờ Việt Nam). Trả SAVED (đã ghi phiên hôm nay), OTHER_DAY (hôm nay không có
    phiên, đã ghi phiên trước đó còn thiếu dưới đúng ngày của nó), NO_SESSION (hôm nay không có phiên) hay FAILED."""
    today = now.date()
    day = fetch_latest_day()
    if not day or day > today.isoformat():
        return FAILED
    if day != today.isoformat() and saved_at(db, day) is not None:
        return NO_SESSION
    sectors = fetch_sectors()
    if not sectors:
        return FAILED  # Chưa có nhóm ngành thì chưa ghi. Phiên nào cũng lấy lại được sau.
    try:
        calendar = fetch_calendar(LIVE_CALENDAR_DAYS)
    except Exception as error:  # Thiếu VN-Index thì vẫn ghi phần còn lại, lượt 15:45 có thể ghi đủ.
        log.warning("Không lấy được VN-Index: %s", type(error).__name__)
        calendar = None
    data = collect(day, sectors, calendar)
    if not data:
        return FAILED
    record(db, day, data, now)
    return SAVED if day == today.isoformat() else OTHER_DAY


# --- Bù phiên cũ ---


def backfill(db, sessions=TARGET_SESSIONS, limit=None, now=None, calendar=None, skip=(), sleep=time.sleep,
             clock=time.monotonic, say=None):
    """Bù các phiên còn thiếu trong `sessions` phiên gần nhất trước hôm nay, phiên mới trước. Phiên đã có thì bỏ qua.
    Ghi từng phiên ngay khi lấy xong, nên dừng giữa chừng rồi chạy lại thì làm tiếp từ chỗ còn thiếu.
    Lịch sự với VNDirect: không quá một phiên (hai lần gọi) mỗi PACE_SECONDS giây, lỗi FAILS_IN_ROW phiên liền thì dừng.
    Trả {"missing": số phiên thiếu lúc bắt đầu, "saved": [ngày], "failed": [ngày], "stopped": lý do hay ""},
    hoặc None khi tắt phần thị trường hay chưa lấy được lịch phiên."""
    if not enabled():
        return None
    sessions = max(1, min(int(sessions), MAX_SESSIONS))
    now = (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE)
    today = now.date()
    if calendar is None:
        calendar = fetch_calendar(calendar_days(sessions))
    if not calendar:
        return None
    # Phiên hôm nay để loop() ghi sau giờ đóng cửa: lúc này số của nó có thể chưa chốt.
    past = [when for when, _ in calendar if when < today][-sessions:]
    have = stored_days(db)
    missing = [when for when in reversed(past) if when.isoformat() not in have]
    result = {"missing": len(missing), "saved": [], "failed": [], "stopped": ""}
    todo = [when for when in missing if when not in skip][:limit]
    if not todo:
        return result
    # Phiên cũ dùng cách phân ngành hiện tại của VNDirect (không có bản phân ngành theo từng ngày): mã nào đổi ngành
    # thì cả phiên cũ của nó cũng tính vào ngành mới.
    sectors = fetch_sectors()
    if not sectors:
        result["stopped"] = "chưa lấy được nhóm ngành"
        return result
    started, fails = None, 0
    for when in todo:
        if started is not None:
            wait = PACE_SECONDS - (clock() - started)
            if wait > 0:
                sleep(wait)
        started = clock()
        try:
            data = collect(when.isoformat(), sectors, calendar)
        except Exception as error:  # Nguồn không chính thức: lỗi kiểu gì cũng chỉ bỏ qua phiên này.
            log.warning("Không lấy được phiên %s: %s", when, type(error).__name__)
            data = None
        if data:
            record(db, when.isoformat(), data, now)
            result["saved"].append(when)
            fails = 0
        else:
            result["failed"].append(when)
            fails += 1
        if say:
            say(f"{when.strftime('%d/%m/%Y')}: {'đã lưu' if data else 'chưa lấy được'}")
        if fails >= FAILS_IN_ROW:
            result["stopped"] = f"lỗi {fails} phiên liền, dừng để không gọi VNDirect dồn dập"
            break
    return result


# --- Việc nền ---


def due_pass(now, saved):
    """Lượt ghi (1 hay 2) đang tới hạn cho phiên hôm nay, hay None. now là giờ Việt Nam, saved là lúc đã ghi hôm nay."""
    if now.weekday() >= 5 or (now.hour, now.minute) < PASSES[0]:
        return None
    second = (now.hour, now.minute) >= PASSES[1]
    if saved is None:
        return 2 if second else 1
    if second and saved < now.replace(hour=PASSES[1][0], minute=PASSES[1][1], second=0, microsecond=0):
        return 2
    return None


class State:
    """Những gì loop() nhớ giữa các vòng (chỉ trong bộ nhớ: khởi động lại thì xem lại từ bảng)."""

    def __init__(self):
        self.done = set()  # (ngày, lượt) đã xong
        self.fails = 0  # số lần lỗi liền nhau trong ngày fail_day, để chờ lâu dần (5 phút, 10 phút... tới 1 tiếng)
        self.fail_day = None
        self.retry_at = 0.0
        self.backfill_at = 0.0
        self.calendar = None
        self.calendar_key = None
        self.failed_days = {}  # ngày bù lỗi -> lúc lỗi, để không thử lại ngay một phiên hỏng

    def calendar_for(self, today):
        # Lấy lại mỗi ngày mới: lịch giữ từ hôm qua có thể còn giá giữa phiên của hôm qua.
        if self.calendar is None or self.calendar_key != today:
            try:
                self.calendar = fetch_calendar(calendar_days(TARGET_SESSIONS))
            except Exception as error:
                log.warning("Không lấy được lịch phiên: %s", type(error).__name__)
                self.calendar = None
            self.calendar_key = today if self.calendar else None
        return self.calendar


def tick(state, path, now=None, clock=time.monotonic):
    """Một vòng của loop(): ghi phiên hôm nay nếu tới hạn, không thì có lúc bù một phiên cũ.
    Trả việc đã làm (SAVED, OTHER_DAY, NO_SESSION, FAILED, "backfill") hay None."""
    if not enabled():
        return None
    now = (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE)
    today = now.date()
    in_window = now.weekday() < 5 and (now.hour, now.minute) >= PASSES[0] and (today, 2) not in state.done
    if not in_window and clock() < state.backfill_at:
        return None  # Không có gì tới hạn: khỏi mở cơ sở dữ liệu.
    db = sqlite3.connect(path, timeout=5)
    try:
        due = due_pass(now, saved_at(db, today.isoformat())) if in_window else None
        if in_window and due is None and (now.hour, now.minute) >= PASSES[1]:
            state.done.add((today, 2))  # Đã có bản ghi sau 15:45 (lần chạy trước của máy chủ).
        if due and (today, due) not in state.done:
            if clock() < state.retry_at:
                return None
            try:
                outcome = record_latest(db, now)
            except Exception as error:  # Hết giờ chờ, nguồn trả lạ...: như mọi lần lỗi khác, chờ rồi thử lại.
                log.warning("Lỗi khi lấy số thị trường: %s", type(error).__name__)
                outcome = FAILED
            if outcome == FAILED:
                state.fails = state.fails + 1 if state.fail_day == today else 1
                state.fail_day = today
                state.retry_at = clock() + min(RETRY_SECONDS * 2 ** (state.fails - 1), RETRY_MAX)
                log.warning("Chưa ghi được số thị trường phiên %s, sẽ thử lại", today)
            else:
                state.fails, state.retry_at = 0, 0.0
                state.done.add((today, due))
                state.done = {item for item in state.done if item[0] == today}
                if outcome != NO_SESSION:
                    log.info("Đã lưu số thị trường (%s, lượt %s)", outcome, due)
            return outcome
        if clock() < state.backfill_at:
            return None
        state.backfill_at = clock() + BACKFILL_EVERY
        calendar = state.calendar_for(today)
        if not calendar:
            return None
        skip = {day for day, at in state.failed_days.items() if clock() - at < FAILED_DAY_WAIT}
        result = backfill(db, TARGET_SESSIONS, limit=1, now=now, calendar=calendar, skip=skip)
        if not result:
            return None
        for day in result["failed"]:
            state.failed_days[day] = clock()
        for day in result["saved"]:
            state.failed_days.pop(day, None)
            log.info("Đã bù số thị trường phiên %s", day)
        return "backfill" if result["saved"] or result["failed"] else None
    finally:
        db.close()


def loop(path=None, sleep=time.sleep):
    """Chạy suốt trong serve.py, mỗi phút xem một lần. Lỗi kiểu gì cũng không làm dừng vòng lặp."""
    path = path or default_db_path()
    state = State()
    while True:
        try:
            if enabled():
                tick(state, path)
        except Exception as error:
            log.warning("Lỗi khi lưu số thị trường: %s", type(error).__name__)
        sleep(CHECK_SECONDS)


def main(argv):
    """Chạy tay trên máy chủ: `.venv/bin/python lich_su_thi_truong.py bu 90` bù 90 phiên gần nhất còn thiếu."""
    if len(argv) < 1 or argv[0] != "bu" or (len(argv) > 1 and not argv[1].isdigit()) or len(argv) > 2:
        print("Cách dùng: .venv/bin/python lich_su_thi_truong.py bu [số phiên, mặc định 90, tối đa 250]")
        return 2
    if not enabled():
        print("MARKET_ENABLED=0 nên không gọi VNDirect.")
        return 1
    sessions = max(1, min(int(argv[1]) if len(argv) > 1 else TARGET_SESSIONS, MAX_SESSIONS))
    db = sqlite3.connect(default_db_path(), timeout=30)
    try:
        ensure_table(db)
        result = backfill(db, sessions, say=print)
        if result is None:
            print("Chưa lấy được lịch phiên từ VNDirect, thử lại sau.")
            return 1
        if not result["missing"]:
            print(f"Đã có đủ {sessions} phiên gần nhất, không cần bù.")
        else:
            print(f"Thiếu {result['missing']} phiên: đã lưu {len(result['saved'])}, "
                  f"chưa lấy được {len(result['failed'])}.")
        if result["stopped"]:
            print(f"Dừng sớm: {result['stopped']}. Chạy lại lệnh này để làm tiếp.")
        rows = db.execute("SELECT count(*), min(day), max(day) FROM thi_truong_ngay").fetchone()
        if rows[0]:
            print(f"Bảng đang có {rows[0]} phiên, từ {rows[1]} tới {rows[2]}.")
        return 0 if not result["failed"] else 1
    finally:
        db.close()


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    sys.exit(main(sys.argv[1:]))
