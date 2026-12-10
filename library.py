"""Thư viện tài liệu: bạn tải lên trong /admin, bạn bè xem và tải về.

File nằm trong data/thu-vien/ trên Mac Mini, đặt tên ngẫu nhiên. Tên gốc chỉ lưu trong cơ sở dữ liệu
để đặt tên lúc tải về. Chỉ nhận vài loại tài liệu quen thuộc, và kiểm tra cả nội dung đầu file chứ không
chỉ tin vào đuôi file. Không nhận HTML, SVG hay file chạy được, vì những file đó có thể chứa mã độc.
"""
import hashlib
import os
import secrets
import shutil
import unicodedata
from pathlib import Path

ZIP = b"PK\x03\x04"
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # Định dạng Office cũ: .doc, .xls, .ppt

# Đuôi file: (kiểu MIME, dấu hiệu ở đầu file hoặc None nếu là chữ, xem được ngay trong trình duyệt không, nhãn)
TYPES = {
    "pdf": ("application/pdf", b"%PDF-", True, "PDF"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ZIP, False, "Word"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ZIP, False, "Excel"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ZIP, False, "PowerPoint"),
    "doc": ("application/msword", OLE, False, "Word"),
    "xls": ("application/vnd.ms-excel", OLE, False, "Excel"),
    "ppt": ("application/vnd.ms-powerpoint", OLE, False, "PowerPoint"),
    "odt": ("application/vnd.oasis.opendocument.text", ZIP, False, "OpenDocument"),
    "ods": ("application/vnd.oasis.opendocument.spreadsheet", ZIP, False, "OpenDocument"),
    "odp": ("application/vnd.oasis.opendocument.presentation", ZIP, False, "OpenDocument"),
    "epub": ("application/epub+zip", ZIP, False, "EPUB"),
    "zip": ("application/zip", ZIP, False, "ZIP"),
    "rtf": ("application/rtf", b"{\\rtf", False, "RTF"),
    "txt": ("text/plain; charset=utf-8", None, True, "Văn bản"),
    "md": ("text/plain; charset=utf-8", None, True, "Markdown"),
    "csv": ("text/csv; charset=utf-8", None, False, "CSV"),
    "jpg": ("image/jpeg", b"\xff\xd8\xff", True, "Ảnh"),
    "jpeg": ("image/jpeg", b"\xff\xd8\xff", True, "Ảnh"),
    "png": ("image/png", b"\x89PNG\r\n\x1a\n", True, "Ảnh"),
}
NAME_MAX = 150
CHUNK = 1024 * 1024
# Chừa lại ít nhất chừng này dung lượng ổ đĩa cho máy và cơ sở dữ liệu.
DISK_RESERVE = 2 * 1024 ** 3


class UploadError(Exception):
    """Lý do bằng tiếng Việt, hiện thẳng cho bạn trong /admin."""


def extension(filename):
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def clean_filename(raw):
    """Tên để hiện và đặt lúc tải về. Bỏ đường dẫn, ký tự điều khiển, giữ đuôi file."""
    name = unicodedata.normalize("NFC", raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if unicodedata.category(char) not in ("Cc", "Cf", "Cs", "Co"))
    name = " ".join(name.split()).strip(" .")
    if len(name) > NAME_MAX:
        ext = extension(name)
        name = name[: NAME_MAX - len(ext) - 1].rstrip() + "." + ext
    return name


def looks_right(ext, head):
    """Đầu file có đúng dấu hiệu của loại file đó không."""
    magic = TYPES[ext][1]
    if magic is not None:
        return head.startswith(magic)
    # File chữ: phải đọc được bằng UTF-8, và không có byte 0 như file nhị phân.
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as error:
        # Có thể chỉ cắt ngang một chữ ở cuối đoạn đầu file.
        return error.start >= len(head) - 3
    return True


def new_token():
    """Mã trong đường link tải. 96 bit ngẫu nhiên, không đoán được."""
    return secrets.token_urlsafe(12)


def save(storage, folder, max_bytes):
    """Lưu file vừa tải lên. Trả về (tên lưu trên đĩa, tên hiện, đuôi, số byte, mã sha256). Sai thì UploadError."""
    filename = clean_filename(storage.filename)
    ext = extension(filename)
    if not filename or ext not in TYPES:
        allowed = ", ".join(sorted({key for key in TYPES}))
        raise UploadError(f"Chỉ nhận các loại file: {allowed}.")
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < DISK_RESERVE + max_bytes:
        raise UploadError("Ổ đĩa Mac Mini sắp đầy. Xoá bớt file rồi thử lại.")
    stored = secrets.token_hex(16)
    temp = folder / f".{stored}.dang-tai"
    digest = hashlib.sha256()
    size = 0
    head = b""
    try:
        with open(temp, "xb") as out:
            while True:
                chunk = storage.stream.read(CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise UploadError(f"File lớn quá. Tối đa {human_size(max_bytes)}.")
                if len(head) < 65536:
                    head += chunk[: 65536 - len(head)]
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise UploadError("File rỗng.")
        if not looks_right(ext, head):
            raise UploadError(f"Nội dung file không giống file .{ext} thật. Chưa lưu gì cả.")
        os.replace(temp, folder / stored)
    finally:
        temp.unlink(missing_ok=True)
    return stored, filename, ext, size, digest.hexdigest()


def remove(folder, stored):
    """Xoá file trên đĩa. Tên lưu luôn là 32 chữ số hex, nên không thể trỏ ra ngoài thư mục."""
    if len(stored) == 32 and all(char in "0123456789abcdef" for char in stored):
        (Path(folder) / stored).unlink(missing_ok=True)


def human_size(size):
    for unit, step in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if size >= step:
            value = size / step
            text = f"{value:.1f}".rstrip("0").rstrip(".")
            return f"{text.replace('.', ',')} {unit}"
    return f"{size} byte"
