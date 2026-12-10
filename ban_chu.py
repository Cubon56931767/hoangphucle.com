"""Bản chữ của các trang, cho người gõ curl trong Terminal (curl hoangphucle.com/thi-truong, /phan-tich/<bài>...).

Giống terminal_card.py: mọi chữ lấy từ bên ngoài (tên bài, nội dung, tên công ty) đều đi qua plain() để bỏ ký tự
điều khiển, rồi trang mới tự thêm mã màu của mình. wget lưu thành file nên không tô màu.
"""
import re

import ban_do_nhiet
from terminal_card import COLOR_CLIENTS, SITE_URL, plain, wrap

WIDTH = 78
GREEN, RED, BOLD, DIM, RESET = "\033[32m", "\033[31m", "\033[1m", "\033[2m", "\033[0m"
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
RULE = re.compile(r":?-{3,}:?")


class Pen:
    """Tô màu khi chương trình của khách in ra màn hình, còn không thì trả chữ trơn."""

    def __init__(self, user_agent):
        self.on = bool(COLOR_CLIENTS.match(user_agent or ""))

    def paint(self, code, text):
        return f"{code}{text}{RESET}" if self.on else text

    def green(self, text):
        return self.paint(GREEN, text)

    def red(self, text):
        return self.paint(RED, text)

    def bold(self, text):
        return self.paint(BOLD, text)

    def dim(self, text):
        return self.paint(DIM, text)

    def signed(self, text):
        """Số có dấu + thì xanh, dấu - thì đỏ. Dấu "-" đứng một mình (mã chưa khớp lệnh) không phải số âm, để nguyên."""
        stripped = text.lstrip("▲▼■ ")
        if not any(char.isdigit() for char in stripped):
            return text
        if stripped.startswith("+"):
            return self.green(text)
        if stripped[:1] in "-−":
            return self.red(text)
        return text


def _inline(text):
    text = IMAGE.sub(lambda match: f"[Hình: {match.group(1)}]", text)
    text = LINK.sub(lambda match: f"{match.group(1)} ({match.group(2) if '://' in match.group(2) else SITE_URL + match.group(2)})", text)
    return plain(text.replace("**", "").replace("`", ""))


def table(rows, pen=None, numeric_from=1):
    """Xếp các dòng thành cột thẳng hàng. Cột đầu canh trái, các cột số canh phải."""
    if not rows:
        return []
    count = max(len(row) for row in rows)
    rows = [list(row) + [""] * (count - len(row)) for row in rows]
    widths = [max(len(row[index]) for row in rows) for index in range(count)]
    out = []
    for number, row in enumerate(rows):
        cells = []
        for index, cell in enumerate(row):
            padded = cell.ljust(widths[index]) if index < numeric_from else cell.rjust(widths[index])
            if pen and number:
                padded = pen.signed(padded) if cell.strip() and cell.strip()[0] in "+-−▲▼" else padded
            cells.append(padded)
        line = "  ".join(cells).rstrip()
        out.append(pen.bold(line) if pen and number == 0 else line)
    return out


def _markdown_table(lines, pen):
    rows = []
    for line in lines:
        cells = [_inline(cell.strip()) for cell in line.strip().strip("|").split("|")]
        if all(RULE.fullmatch(cell.replace(" ", "")) for cell in cells if cell) and any(cells):
            continue
        rows.append(cells)
    return table(rows, pen, numeric_from=len(rows[0]) if rows else 1)


def markdown(body, pen):
    """Markdown của một bài thành chữ đọc được trong Terminal: tiêu đề tô màu, bảng thẳng cột, đoạn văn xuống dòng ở 78 cột."""
    out, paragraph, rows = [], [], []

    def flush():
        if paragraph:
            out.extend([wrap(_inline(" ".join(paragraph)), WIDTH), ""])
            paragraph.clear()
        if rows:
            out.extend(_markdown_table(rows, pen) + [""])
            rows.clear()

    for raw in body.split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("|"):
            if paragraph:
                flush()
            rows.append(stripped)
            continue
        if rows:
            flush()
        if not stripped:
            flush()
            if out and out[-1] != "":
                out.append("")  # Dòng trống sau danh sách hay câu trích.
        elif stripped.startswith("#"):
            flush()
            text = _inline(stripped.lstrip("#").strip())
            out.extend([pen.green(pen.bold(text)), ""])
        elif stripped.startswith(("- ", "* ")):
            flush()
            out.append("  • " + wrap(_inline(stripped[2:]), WIDTH - 4, "    "))
        elif re.match(r"\d+\. ", stripped):
            flush()
            number, _, rest = stripped.partition(". ")
            out.append(f"  {number}. " + wrap(_inline(rest), WIDTH - 5, "     "))
        elif stripped.startswith(">"):
            flush()
            out.append("  │ " + wrap(_inline(stripped.lstrip("> ")), WIDTH - 4, "  │ "))
        elif stripped == "---":
            flush()
            out.extend([pen.dim("─" * 40), ""])
        else:
            paragraph.append(stripped)
    flush()
    return out


def page(pen, title, lines, hints=()):
    """Khung chung: tiêu đề, nội dung, rồi vài gợi ý gõ tiếp."""
    out = [pen.green(pen.bold(plain(title))), ""] + list(lines)
    if hints:
        out += ["", pen.dim("Gõ tiếp:")] + [pen.dim(f"  curl {SITE_URL.removeprefix('https://')}{hint}") for hint in hints]
    return "\n".join(out).rstrip() + "\n"


def post(pen, item, body):
    head = [wrap(plain(item["summary"]), WIDTH), "",
            pen.dim(plain(f"{item['kind_name']} · {item['date'].strftime('%d/%m/%Y')} · đọc khoảng {item['minutes']} phút")), ""]
    tail = [pen.dim("Bài viết để tự học, không phải khuyến nghị đầu tư."), pen.dim(f"{SITE_URL}/phan-tich/{item['slug']}")]
    return page(pen, item["title"], head + markdown(body, pen) + tail, ("/phan-tich", "/thi-truong"))


def post_list(pen, items):
    lines = []
    for item in items:
        lines.append(pen.bold(plain(item["title"])))
        lines.append(pen.dim(plain(f"{item['kind_name']} · {item['date'].strftime('%d/%m/%Y')}")))
        lines.append(wrap(plain(item["summary"]), WIDTH))
        lines.append(f"curl {SITE_URL.removeprefix('https://')}/phan-tich/{item['slug']}")
        lines.append("")
    if not items:
        lines.append("Chưa có bài phân tích nào.")
    return page(pen, "Phân tích", lines, ("/thi-truong", "/nhat-ky-may"))


def market_page(pen, board, view, heat=None):
    """Bảng giá: bốn chỉ số, bản đồ nhiệt (bằng chữ), rổ VN30, vàng, tỷ giá. Lấy đúng chữ của trang /thi-truong
    (prices.view, ban_do_nhiet.page)."""
    cells, lines = view["cells"], []
    indices = ban_do_nhiet.index_text(view, pen)
    if indices:
        lines += indices + [pen.dim("So với phiên trước. " + cells.get("m:chi-so", "")), ""]
    if heat:
        lines += ban_do_nhiet.text_lines(heat, pen) + [""]
    stocks = (board.get("stocks") or {}).get("data") or []
    if stocks:
        rows = [["Mã", "Giá", "+/-", "%", "KL"]]
        for row in stocks:
            key = f"s:{plain(row['code'])}"
            rows.append([plain(row["code"]), cells.get(f"{key}:price", ""), cells.get(f"{key}:change", ""),
                         cells.get(f"{key}:percent", ""), cells.get(f"{key}:volume", "")])
        lines += table(rows, pen) + [pen.dim("Giá nghìn đồng. " + cells.get("m:vn30", "")), ""]
    gold = ((board.get("gold") or {}).get("data") or {}).get("rows") or []
    if gold:
        rows = [["Vàng (đồng/lượng)", "Mua", "Bán"]]
        rows += [[plain(row["name"]), cells.get(f"g:{number}:buy", ""), cells.get(f"g:{number}:sell", "")]
                 for number, row in enumerate(gold)]
        lines += table(rows, pen) + [""]
    rates = ((board.get("fx") or {}).get("data") or {}).get("rates") or []
    if rates:
        rows = [["Tỷ giá Vietcombank", "Mua", "Chuyển khoản", "Bán"]]
        rows += [[plain(rate["code"]), cells.get(f"f:{rate['code']}:buy", ""), cells.get(f"f:{rate['code']}:transfer", ""),
                  cells.get(f"f:{rate['code']}:sell", "")] for rate in rates]
        lines += table(rows, pen) + [""]
    if not lines:
        lines = ["Chưa lấy được số liệu thị trường. Bạn thử lại sau một lát nhé.", ""]
    lines.append(pen.dim("Nguồn: VNDirect, VPS, PNJ, Vietcombank. Không phải lời khuyên đầu tư."))
    return page(pen, "Thị trường", lines, ("/vi-mo", "/phan-tich"))


def macro_page(pen, sections):
    """Bảng vĩ mô: mỗi phần một bảng nhỏ, số quá hạn có chữ "số cũ"."""
    lines = []
    for section in sections:
        rows = [[section["title"], "Mức", "Thay đổi", "Ngày"]]
        for row in section["rows"]:
            rows.append([plain(row["name"]), plain(row["value"]), row["change"],
                         row["day"] + (" (số cũ)" if row["stale"] else "")])
        lines += table(rows, pen) + [""]
    if not lines:
        lines = ["Chưa lấy được số liệu. Bạn thử lại sau ít phút nhé.", ""]
    lines.append(pen.dim("Nguồn: Ngân hàng Nhà nước, Fed New York, Bộ Tài chính Mỹ, VNDirect. Không phải lời khuyên đầu tư."))
    return page(pen, "Bảng vĩ mô", lines, ("/thi-truong", "/phan-tich"))


def diary_page(pen, days):
    lines = []
    for item in days:
        lines.append(pen.bold(item["day"].strftime("%d/%m/%Y") + (" (hôm nay)" if item["is_today"] else "")))
        lines += [wrap(plain(" ".join(item["lines"])), WIDTH) if item["lines"] else "Chưa có gì để kể.", ""]
    return page(pen, "Nhật ký của Mac Mini", lines, ("/thi-truong", "/phan-tich"))
