"""Góc trò chơi (/choi): phần dùng chung (tên hiển thị, bảng xếp hạng) và các trò không cần mạng.

- Đoán chữ kinh tế mỗi ngày (/choi/doan-chu): mỗi ngày một thuật ngữ, đoán trong 6 lần kiểu Wordle, chạy hẳn trong
  trình duyệt. Thuật ngữ lấy từ danh sách TERMS ở dưới (mình tự soạn) cộng các thuật ngữ trong bài phân tích.
- Đoán VN-Index (/choi/doan-vn-index): khách đoán giá đóng cửa của phiên tới; điểm chấm khi có giá thật (co_phieu).
- Bảng xếp hạng: mỗi khách (mã khách rút từ IP, không lưu IP) giữ một điểm tốt nhất mỗi kỳ cho mỗi trò.
"""
import base64
import json
import re
import unicodedata
from datetime import date, datetime, time as day_time, timedelta, timezone

from gio import TIMEZONE

NAME_MAX = 24
DEFAULT_NAME = "Khách ẩn danh"
BOARD_SIZE = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS bang_xep_hang (
    tro TEXT NOT NULL,
    ky TEXT NOT NULL,
    khach TEXT NOT NULL,
    ten TEXT NOT NULL,
    diem REAL NOT NULL,
    chi_tiet TEXT NOT NULL DEFAULT '',
    luc TEXT NOT NULL,
    PRIMARY KEY (tro, ky, khach)
);
CREATE TABLE IF NOT EXISTS du_doan_vni (
    phien TEXT NOT NULL,
    khach TEXT NOT NULL,
    ten TEXT NOT NULL,
    gia_tri REAL NOT NULL,
    luc TEXT NOT NULL,
    PRIMARY KEY (phien, khach)
);
"""


def clean_name(text):
    """Tên hiển thị trên bảng xếp hạng: chữ (có dấu), số, dấu cách và . _ - ; tối đa NAME_MAX ký tự; không có link."""
    text = unicodedata.normalize("NFC", " ".join(str(text or "").split()))[:NAME_MAX]
    text = "".join(ch for ch in text if ch.isalnum() or ch in " ._-").strip(" ._-")
    if not text or re.search(r"(?i)https?|www|\.(com|vn|net|org)\b", text):
        return DEFAULT_NAME
    return text


def week_key(day):
    year, week, _ = day.isocalendar()
    return f"{year}-T{week:02d}"


def save_score(db, game, period, visitor, name, score, detail="", now=None, higher_is_better=True):
    """Ghi điểm; khách đã có điểm trong kỳ thì chỉ giữ điểm tốt hơn. Trả True nếu là điểm tốt nhất mới của khách."""
    now = now or datetime.now(timezone.utc)
    row = db.execute("SELECT diem FROM bang_xep_hang WHERE tro = ? AND ky = ? AND khach = ?",
                     (game, period, visitor)).fetchone()
    if row is not None and (score <= row[0] if higher_is_better else score >= row[0]):
        return False
    db.execute("INSERT OR REPLACE INTO bang_xep_hang (tro, ky, khach, ten, diem, chi_tiet, luc) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (game, period, visitor, clean_name(name), float(score), str(detail)[:200], now.isoformat(timespec="seconds")))
    return True


def board(db, game, period, visitor=None, higher_is_better=True, limit=BOARD_SIZE):
    order = "DESC" if higher_is_better else "ASC"
    rows = db.execute(f"SELECT khach, ten, diem, chi_tiet FROM bang_xep_hang WHERE tro = ? AND ky = ? "
                      f"ORDER BY diem {order}, luc ASC LIMIT ?", (game, period, limit)).fetchall()
    return [{"rank": index + 1, "name": row[1], "score": row[2], "detail": row[3], "mine": visitor is not None and row[0] == visitor}
            for index, row in enumerate(rows)]


# --- Đoán chữ kinh tế mỗi ngày ---

# (thuật ngữ, gợi ý). Gợi ý là một câu, không nhắc lại chữ của thuật ngữ.
TERMS = (
    ("lạm phát", "Mặt bằng giá cả tăng lên, cùng một số tiền mua được ít hàng hơn."),
    ("giảm phát", "Mặt bằng giá chung đi xuống kéo dài, người mua có lý do để chờ."),
    ("đình lạm", "Kinh tế đứng yên hay đi xuống mà giá cả vẫn tăng."),
    ("lãi suất", "Giá của việc đi vay tiền, tính theo phần trăm mỗi năm."),
    ("tỷ giá", "Một đồng tiền đổi được bao nhiêu đồng tiền khác."),
    ("trái phiếu", "Giấy nợ: người mua cho bên phát hành vay và nhận lãi định kỳ."),
    ("cổ tức", "Phần lợi nhuận công ty chia lại cho cổ đông."),
    ("thanh khoản", "Mức dễ dàng đổi một tài sản ra tiền mà không mất giá nhiều."),
    ("suy thoái", "Sản lượng của cả nền kinh tế giảm trong nhiều quý liền."),
    ("nợ công", "Tổng số tiền khu vực nhà nước đang đi vay."),
    ("tín dụng", "Tiền ngân hàng cho doanh nghiệp và người dân vay."),
    ("cung tiền", "Lượng tiền đang lưu hành trong nền kinh tế, gồm tiền gửi."),
    ("vốn hóa", "Giá một cổ phiếu nhân với số cổ phiếu đang lưu hành."),
    ("đòn bẩy", "Dùng tiền vay để tăng quy mô đầu tư, lãi lỗ đều phóng to."),
    ("phái sinh", "Hợp đồng có giá trị dựa trên giá của một tài sản khác."),
    ("đáo hạn", "Ngày khoản vay hay trái phiếu phải trả đủ gốc."),
    ("lợi suất", "Tiền lời nhận được so với số tiền bỏ ra, tính theo năm."),
    ("chiết khấu", "Quy tiền của tương lai về giá trị hôm nay."),
    ("tín phiếu", "Giấy nợ ngắn hạn, ngân hàng trung ương dùng để hút tiền về."),
    ("kiều hối", "Tiền người ở nước ngoài gửi về cho gia đình."),
    ("xuất siêu", "Bán ra nước ngoài nhiều hơn mua vào."),
    ("nhập siêu", "Mua hàng của nước ngoài nhiều hơn bán ra."),
    ("ngân sách", "Bảng thu và chi của nhà nước trong một năm."),
    ("thuế quan", "Khoản thu đánh lên hàng hóa khi đi qua biên giới."),
    ("độc quyền", "Thị trường chỉ có một người bán, tự đặt được giá."),
    ("chi phí cơ hội", "Giá trị của lựa chọn tốt nhất mà bạn phải bỏ qua."),
    ("lợi thế so sánh", "Làm một việc với chi phí cơ hội thấp hơn người khác."),
    ("bong bóng", "Giá tài sản bị đẩy lên xa giá trị thật nhờ kỳ vọng."),
    ("phá sản", "Doanh nghiệp không trả nổi nợ và phải giải thể hay tái cơ cấu."),
    ("sáp nhập", "Hai công ty gộp lại thành một."),
    ("thâu tóm", "Một công ty mua đủ cổ phần để nắm quyền công ty khác."),
    ("cổ phiếu quỹ", "Cổ phiếu do chính công ty mua lại và đang giữ."),
    ("bán khống", "Bán thứ mình chưa có, đặt cược giá sẽ giảm để mua lại rẻ hơn."),
    ("ký quỹ", "Vay tiền công ty chứng khoán để mua thêm cổ phiếu."),
    ("nợ xấu", "Khoản vay quá hạn lâu, khó đòi lại được."),
    ("dự phòng", "Khoản ngân hàng trích trước để bù cho các khoản vay có thể mất."),
    ("lãi kép", "Tiền lãi được cộng vào gốc để tiếp tục sinh lãi."),
    ("dòng tiền", "Tiền thật sự chảy vào và chảy ra khỏi doanh nghiệp."),
    ("hàng tồn kho", "Hàng làm ra hay mua về mà chưa bán được."),
    ("doanh thu", "Tổng số tiền bán hàng thu được trước khi trừ chi phí."),
    ("biên lợi nhuận", "Phần trăm doanh thu còn lại thành lãi."),
    ("khấu hao", "Chia giá mua máy móc, nhà xưởng ra thành chi phí qua nhiều năm."),
    ("thất nghiệp", "Người muốn đi làm mà chưa tìm được việc."),
    ("năng suất", "Làm ra được bao nhiêu với cùng một giờ công hay đồng vốn."),
    ("đa dạng hóa", "Chia tiền vào nhiều tài sản để một chỗ lỗ không làm hỏng cả danh mục."),
    ("danh mục", "Tập hợp các khoản đầu tư một người đang nắm giữ."),
    ("phòng ngừa", "Mở một vị thế ngược để bớt rủi ro của vị thế chính."),
    ("tài khóa", "Chính sách dùng thuế và chi tiêu của nhà nước."),
    ("tiền tệ", "Chính sách dùng lãi suất và lượng tiền của ngân hàng trung ương."),
    ("thặng dư", "Phần thu nhiều hơn chi."),
    ("thâm hụt", "Phần chi nhiều hơn thu."),
    ("cổ phiếu", "Giấy chứng nhận bạn sở hữu một phần công ty."),
    ("chỉ số giá", "Con số theo dõi giá của một giỏ hàng hóa qua thời gian."),
    ("tăng trưởng", "Sản lượng của nền kinh tế năm nay lớn hơn năm trước bao nhiêu."),
    ("hoán đổi", "Hai bên đổi dòng tiền cho nhau, ví dụ đổi lãi cố định lấy lãi thả nổi."),
    ("tái cấp vốn", "Ngân hàng trung ương cho các ngân hàng thương mại vay lại."),
    ("dự trữ ngoại hối", "Ngoại tệ và vàng ngân hàng trung ương cất giữ."),
    ("định giá", "Ước tính một tài sản hay một công ty đáng giá bao nhiêu."),
    ("rủi ro", "Khả năng kết quả lệch khỏi điều mình mong đợi."),
    ("thị giá", "Giá đang giao dịch trên thị trường lúc này."),
    ("mệnh giá", "Giá ghi trên tờ cổ phiếu hay trái phiếu khi phát hành."),
    ("lướt sóng", "Mua bán nhanh trong vài ngày để ăn chênh lệch giá."),
    ("chốt lời", "Bán ra để giữ lại phần lãi đã có."),
    ("cắt lỗ", "Bán ra chịu lỗ một phần để tránh lỗ nhiều hơn."),
    ("vùng đáy", "Mức giá thấp mà người mua tin là khó giảm thêm."),
    ("khối ngoại", "Nhà đầu tư nước ngoài trên thị trường chứng khoán Việt Nam."),
    ("giải ngân", "Đưa tiền vay hay vốn đầu tư ra sử dụng thật."),
    ("lãi suất thực", "Lãi suất danh nghĩa trừ đi lạm phát."),
)
WORD_LETTERS = re.compile(r"[a-z]+")


def fold_letters(text):
    """ "Lãi suất" thành ["lai", "suat"]: bỏ dấu, đ thành d, chỉ giữ chữ a tới z, tách theo từ."""
    text = unicodedata.normalize("NFD", str(text).lower().replace("đ", "d"))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return WORD_LETTERS.findall(text)


def puzzle_terms(glossary=()):
    """Danh sách thuật ngữ dùng cho trò đoán chữ: TERMS cộng thuật ngữ tiếng Việt trong bài phân tích có dạng hợp lệ."""
    seen, items = set(), []
    extra = [(entry.get("term", ""), entry.get("definition", "")) for entry in glossary if isinstance(entry, dict)]
    for term, hint in list(TERMS) + extra:
        words = fold_letters(term)
        letters = sum(len(word) for word in words)
        if not (1 <= len(words) <= 3 and 4 <= letters <= 14) or not hint:
            continue
        key = " ".join(words)
        if key in seen:
            continue
        seen.add(key)
        hint = " ".join(str(hint).split())
        if len(hint) > 160:
            hint = hint[:157].rsplit(" ", 1)[0] + "..."
        items.append({"term": " ".join(term.split()), "words": words, "hint": hint})
    return items


def puzzle_number(day):
    return (day - date(2026, 11, 19)).days + 1


def daily_puzzle(day, glossary=()):
    """Câu đố của một ngày: cùng ngày thì mọi người cùng một chữ. Đáp án chỉ mã hoá nhẹ (base64) để không lộ ngay
    khi xem nguồn; đây là trò vui, không phải đề thi."""
    items = puzzle_terms(glossary)
    number = puzzle_number(day)
    item = items[(number * 7919 + 13) % len(items)]
    payload = json.dumps({"words": item["words"], "term": item["term"]}, ensure_ascii=False)
    return {"number": number, "pattern": [len(word) for word in item["words"]], "hint": item["hint"],
            "secret": base64.b64encode(payload.encode("utf-8")).decode("ascii"), "day": day.isoformat()}


# --- Đoán VN-Index phiên tới ---

GUESS_MIN, GUESS_MAX = 100.0, 10000.0
OPEN_HOUR = 9  # Phiên mở cửa 9 giờ sáng: từ đó không đoán phiên đó nữa.


def next_weekday(day):
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def open_session(last_close_day, now):
    """Phiên còn nhận dự đoán: ngày làm việc sau phiên đã có giá; quá 9 giờ sáng ngày đó thì sang phiên kế."""
    target = next_weekday(last_close_day)
    local = now.astimezone(TIMEZONE)
    while local >= datetime.combine(target, day_time(OPEN_HOUR), TIMEZONE):
        target = next_weekday(target)
    return target


def points(guess, close):
    """100 điểm nếu trúng, mỗi điểm VN-Index lệch trừ 1, thấp nhất 0."""
    return max(0.0, round(100.0 - abs(guess - close), 1))


def save_guess(db, session_day, visitor, name, value, now=None):
    now = now or datetime.now(timezone.utc)
    db.execute("INSERT OR REPLACE INTO du_doan_vni (phien, khach, ten, gia_tri, luc) VALUES (?, ?, ?, ?, ?)",
               (session_day.isoformat(), visitor, clean_name(name), float(value), now.isoformat(timespec="seconds")))


def session_results(db, session_day, close, visitor=None, limit=BOARD_SIZE):
    rows = db.execute("SELECT khach, ten, gia_tri FROM du_doan_vni WHERE phien = ?", (session_day.isoformat(),)).fetchall()
    scored = sorted(({"name": row[1], "guess": row[2], "error": round(abs(row[2] - close), 2), "points": points(row[2], close),
                      "mine": visitor is not None and row[0] == visitor} for row in rows), key=lambda item: item["error"])
    for index, item in enumerate(scored):
        item["rank"] = index + 1
    return scored[:limit], len(scored)


def week_board(db, closes, week_days, visitor=None, limit=BOARD_SIZE):
    """Tổng điểm tuần: cộng điểm các phiên đã có giá trong tuần. closes: {ngày: giá đóng cửa}."""
    totals = {}
    for day in week_days:
        if day not in closes:
            continue
        for khach, ten, value in db.execute("SELECT khach, ten, gia_tri FROM du_doan_vni WHERE phien = ?", (day.isoformat(),)):
            item = totals.setdefault(khach, {"name": ten, "points": 0.0, "sessions": 0, "mine": khach == visitor})
            item["name"] = ten
            item["points"] = round(item["points"] + points(value, closes[day]), 1)
            item["sessions"] += 1
    ranked = sorted(totals.values(), key=lambda item: (-item["points"], item["name"]))
    for index, item in enumerate(ranked):
        item["rank"] = index + 1
    return ranked[:limit]


# --- Đánh bại thị trường: một mã VN30 giấu tên, giấu năm; trạng thái ván giữ ở máy chủ để không ai xem trước ---

import secrets  # noqa: E402
import threading  # noqa: E402
from collections import OrderedDict  # noqa: E402

CONTEXT_DAYS = 60
PLAY_DAYS = 40
ROUND_TTL = 2 * 3600
ROUNDS_MAX = 2000
_rounds = OrderedDict()
_rounds_lock = threading.Lock()


def _forget_old(now):
    while _rounds:
        token, item = next(iter(_rounds.items()))
        if now - item["started"] < ROUND_TTL and len(_rounds) <= ROUNDS_MAX:
            break
        _rounds.popitem(last=False)


def new_round(code, rows, rng, now):
    """Mở một ván từ lịch sử giá [(ngày, giá, khối lượng)]. Trả (mã ván, giá ngữ cảnh đã quy về 100) hay None."""
    need = CONTEXT_DAYS + PLAY_DAYS + 1
    if not rows or len(rows) < need + 5:
        return None
    start = rng.randrange(0, len(rows) - need)
    window = rows[start:start + need]
    base = window[0][1]
    closes = [round(row[1] / base * 100, 2) for row in window]
    token = secrets.token_urlsafe(16)
    with _rounds_lock:
        _forget_old(now)
        _rounds[token] = {"code": code, "days": [row[0] for row in window], "closes": closes, "decisions": [],
                          "started": now, "saved": False}
    return token, closes[:CONTEXT_DAYS]


def round_step(token, hold):
    """Khách chọn giữ cổ phiếu (hold) hay giữ tiền cho phiên kế; trả giá phiên đó và kết quả tạm. None nếu ván không còn."""
    with _rounds_lock:
        item = _rounds.get(token)
        if item is None or len(item["decisions"]) >= PLAY_DAYS:
            return None
        item["decisions"].append(bool(hold))
        return round_view(item)


def round_view(item):
    closes, decisions = item["closes"], item["decisions"]
    start = CONTEXT_DAYS - 1
    value = 100.0
    for step, hold in enumerate(decisions):
        if hold:
            value *= closes[start + step + 1] / closes[start + step]
    shown = start + len(decisions)
    view = {"step": len(decisions), "close": closes[shown], "value": round(value, 2),
            "hold_value": round(closes[shown] / closes[start] * 100, 2), "done": len(decisions) >= PLAY_DAYS}
    if view["done"]:
        view.update(code=item["code"], first=item["days"][start].isoformat(), last=item["days"][-1].isoformat(),
                    edge=round(view["value"] - view["hold_value"], 2))
    return view


def round_result(token):
    with _rounds_lock:
        item = _rounds.get(token)
        if item is None or len(item["decisions"]) < PLAY_DAYS:
            return None
        return dict(round_view(item), saved=item["saved"], days=item["days"])


def mark_saved(token):
    with _rounds_lock:
        item = _rounds.get(token)
        if item is None or item["saved"]:
            return False
        item["saved"] = True
        return True


def change_between(rows, first, last):
    """Phần trăm thay đổi giá từ ngày first tới ngày last trong lịch sử, hay None."""
    by_day = {row[0]: row[1] for row in rows or ()}
    if first not in by_day or last not in by_day:
        return None
    return round((by_day[last] / by_day[first] - 1) * 100, 2)


# --- Cỗ máy thời gian đầu tư ---

SAVING_RATE = 0.06  # Lãi tiết kiệm giả định 6%/năm, ghép theo năm (gần mức lãi 12 tháng bình quân nhiều năm qua).


def time_machine(rows_by_name, start_day, money, today):
    """rows_by_name: {tên: [(ngày, giá)]}. Mỗi dòng tiền bỏ vào ngày giao dịch đầu tiên từ start_day.
    Trả {"series": {tên: [(ngày, giá trị)]}, "summary": [...]} hay None khi thiếu dữ liệu."""
    series, summary = {}, []
    for name, rows in rows_by_name.items():
        rows = [row for row in rows if row[0] >= start_day]
        if len(rows) < 20:
            return None
        base = rows[0][1]
        points_ = [(day, money * price / base) for day, price, *_ in rows]
        peak, worst = points_[0][1], 0.0
        for _, value in points_:
            peak = max(peak, value)
            worst = min(worst, value / peak - 1)
        years = max((points_[-1][0] - points_[0][0]).days / 365.25, 0.01)
        end = points_[-1][1]
        summary.append({"name": name, "end": end, "gain": (end / money - 1) * 100,
                        "cagr": ((end / money) ** (1 / years) - 1) * 100, "drawdown": worst * 100})
        series[name] = points_
    first = min(points_[0][0] for points_ in series.values())
    years = (today - first).days / 365.25
    saving_end = money * (1 + SAVING_RATE) ** years
    summary.append({"name": "Gửi tiết kiệm 6%/năm", "end": saving_end, "gain": (saving_end / money - 1) * 100,
                    "cagr": SAVING_RATE * 100, "drawdown": 0.0})
    days = sorted({day for points_ in series.values() for day, _ in points_})
    series["Gửi tiết kiệm 6%/năm"] = [(day, money * (1 + SAVING_RATE) ** ((day - first).days / 365.25)) for day in days]
    summary.sort(key=lambda item: -item["end"])
    return {"series": series, "summary": summary, "first": first, "years": years}


# --- Gõ tiếng Việt nhanh ---

SENTENCE_MIN, SENTENCE_MAX = 50, 150
FALLBACK_SENTENCES = (
    "Lãi suất là giá của tiền, và giá ấy đổi theo cung cầu vốn trong nền kinh tế.",
    "Khi lạm phát tăng nhanh, ngân hàng trung ương thường nâng lãi suất để giữ giá trị đồng tiền.",
    "Tỷ giá không chỉ là con số trên bảng điện tử mà còn là chi phí của hàng nhập khẩu.",
    "Nhà đầu tư dài hạn quan tâm tới dòng tiền của doanh nghiệp hơn là biến động của một phiên.",
    "Đa dạng hóa danh mục giúp một khoản lỗ không kéo theo cả kế hoạch tài chính.",
    "Thị trường chứng khoán phản ánh kỳ vọng về tương lai nhiều hơn là chuyện đã qua.",
)


def sentences(texts, limit=200):
    """Câu dài vừa phải từ chữ của các bài phân tích, bỏ câu có số liệu dày đặc hay ký tự lạ."""
    found = []
    for text in texts:
        for part in re.split(r"(?<=[.!?])\s+", " ".join(str(text).split())):
            part = part.strip()
            if not SENTENCE_MIN <= len(part) <= SENTENCE_MAX or not part[0].isupper() or part[-1] not in ".!?":
                continue
            if sum(ch.isdigit() for ch in part) > 6 or re.search(r"[|*#_\[\]{}<>/\\=]", part):
                continue
            found.append(part)
            if len(found) >= limit:
                return found
    return found or list(FALLBACK_SENTENCES)
