"""Bản chữ của trang chủ, dành cho người gõ `curl hoangphucle.com` trong Terminal.

Tiêu đề tin và chữ gõ trong /admin có thể chứa ký tự điều khiển. In thẳng ra thì chúng có thể
ra lệnh cho Terminal của khách, nên mọi chữ đều phải đi qua plain().

Không in tên bài từ Spotify ở đây: quy định của họ bắt buộc phải có logo, mà bản chữ thì không có hình.
"""
import re
import unicodedata

SITE_URL = "https://hoangphucle.com"
# Chỉ tô màu cho chương trình in ra màn hình. wget lưu thành file nên không cần màu.
COLOR_CLIENTS = re.compile(r"^(curl|httpie|xh)/", re.IGNORECASE)
GREEN = "\033[32m"
RESET = "\033[0m"

BANNER = """\
                   ██╗                                  ██╗
                   ╚██╗                                ██╔╝
                    ╚═╝                                ╚═╝
██╗  ██╗ ██████╗  █████╗ ███╗   ██╗ ██████╗    ██████╗ ██╗  ██╗██╗   ██╗ ██████╗
██║  ██║██╔═══██╗██╔══██╗████╗  ██║██╔════╝    ██╔══██╗██║  ██║██║   ██║██╔════╝
███████║██║   ██║███████║██╔██╗ ██║██║  ███╗   ██████╔╝███████║██║   ██║██║
██╔══██║██║   ██║██╔══██║██║╚██╗██║██║   ██║   ██╔═══╝ ██╔══██║██║   ██║██║
██║  ██║╚██████╔╝██║  ██║██║ ╚████║╚██████╔╝   ██║     ██║  ██║╚██████╔╝╚██████╗
╚═╝  ╚═╝ ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═══╝ ╚═════╝    ╚═╝     ╚═╝  ╚═╝ ╚═════╝  ╚═════╝"""
TAGLINE = "Học kinh doanh, quan tâm tới tài chính và thị trường, thích tự dựng những món nhỏ chạy trên một chiếc Mac Mini ở nhà."


def plain(text):
    """Bỏ mọi ký tự điều khiển và gom khoảng trắng."""
    kept = "".join(" " if char.isspace() else char for char in unicodedata.normalize("NFC", text)
                   if char.isspace() or unicodedata.category(char)[0] != "C")
    return " ".join(kept.split())


def wrap(text, width=72, indent=""):
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    if line:
        lines.append(line)
    return f"\n{indent}".join(lines)


def render(user_agent, fields, news, status, market, posts=()):
    color = bool(COLOR_CLIENTS.match(user_agent or ""))
    green = (lambda text: f"{GREEN}{text}{RESET}") if color else (lambda text: text)
    label_width = 11

    def row(label, text):
        return f"{green(label.ljust(label_width))}{wrap(plain(text), 68, ' ' * label_width)}"

    out = [green(BANNER), "", wrap(TAGLINE), ""]
    for field in fields:
        if field["key"] == "listening":
            # Chữ bạn tự gõ thì in được. Bài từ Spotify phải xem trên trang web, nơi có logo của họ.
            text = field["value"] or f"xem tại {SITE_URL}/dang-dien-ra"
        elif field["value"]:
            text = field["value"]
        else:
            continue
        out.append(row(field["label"], text))
    if market:
        out.append(row("VN-Index", f"{market['value']} ({market['change']}), phiên {market['date']}. Nguồn: VNDirect"))
        out.append(" " * label_width + market["spark"])
    out.append(row("Máy chủ", f"{status['hardware']}, đã chạy {status['uptime']}, đang bận {status['busy']}%"))
    if posts:
        # Bài phân tích mới nhất (app.home_analysis): như trang web, đặt cao, ngay sau phần trạng thái.
        out += ["", green("Phân tích mới")]
        for post in posts:
            facts = [post["kind_name"], post["date"].strftime("%d/%m/%Y"), f"đọc khoảng {post['minutes']} phút"]
            out += [f"  {wrap(plain(post['title']), 70, '  ')}", f"  {plain(' · '.join(facts))}",
                    f"  {SITE_URL}/phan-tich/{plain(post['slug'])}"]
    if news:
        out += ["", green("Tin mới nhất")]
        for item in news:
            out += [f"  {wrap(plain(item['title']), 70, '  ')}", f"  {plain(item['link'])}"]
    out += [
        "",
        row("Trang web", SITE_URL),
        row("Lời nhắn", f"{SITE_URL}/so-luu-but"),
        row("Liên hệ", f"{SITE_URL}/lien-he"),
        row("Theo dõi", f"{SITE_URL}/feed.xml"),
        "",
    ]
    return "\n".join(out)
