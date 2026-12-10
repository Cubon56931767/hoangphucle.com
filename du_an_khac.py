"""Sao lưu dữ liệu các dự án khác trên Mac Mini (Đọc tin RSS, Nhịp, trợ lý) lên R2, đã mã hoá.

Mỗi ngày một lần, cùng lúc với bản sao lưu của trang. Mỗi dự án thành một file nén, mã hoá bằng R2_BACKUP_KEY,
đặt ở du-an-khac/<tên>/<tên>-YYYYMMDD.tar.gz.mahoa. Cơ sở dữ liệu SQLite được chụp bằng lệnh sao lưu của
SQLite, nên vẫn an toàn khi app kia đang ghi.

Bật bằng một dòng trong .env, các cặp tên=thư mục (hoặc file) cách nhau bằng dấu chấm phẩy:
    R2_DU_AN_KHAC=rss-reader=/Users/chumay/rss-reader/data;nhip=/Users/chumay/nhip/data

Không bao giờ gửi: file khoá và mật khẩu (device_key, .env, credentials...), file khoá tạm (*.lock) và file
phụ của SQLite (-wal, -shm, -journal; nội dung đã nằm trong bản chụp).
Cũng bỏ ảnh nhỏ của Đọc tin (public_thumbs) và file nhật ký *.log: tải lại hay sinh lại được.
Xoá bản cũ: thêm luật tự xoá cho tiền tố du-an-khac/ trên dashboard, như co-so-du-lieu/.
"""
import fnmatch
import io
import os
import sqlite3
import tarfile
import tempfile
from pathlib import Path

import r2

PREFIX = "du-an-khac/"
ENV_NAME = "R2_DU_AN_KHAC"
SKIP = ("device_key", "*.key", "*.pem", ".env", "*.env", ".env.*", "credentials*", "*secret*", "*token*",
        "*.lock", "*-wal", "*-shm", "*-journal", ".DS_Store",
        # Tải lại được, không cần sao lưu: ảnh nhỏ của Đọc tin (gần 90 MB, nén không nhỏ hơn) và nhật ký chạy.
        "public_thumbs", "*.log")
SQLITE_SUFFIXES = (".db", ".sqlite", ".sqlite3")
MAX_BYTES = 2 * 1024 ** 3  # Quá 2 GB thì báo lỗi, không gửi.


class ProjectError(ValueError):
    """Lý do bằng tiếng Việt."""


def sources(environ=None):
    """Danh sách (tên, đường dẫn) từ R2_DU_AN_KHAC."""
    environ = os.environ if environ is None else environ
    found = []
    for part in environ.get(ENV_NAME, "").split(";"):
        part = part.strip()
        if not part:
            continue
        name, sep, path = part.partition("=")
        name, path = name.strip(), path.strip()
        if not sep or not name or not path or not all(c.isalnum() or c in "-_" for c in name):
            raise ProjectError(f"{ENV_NAME} viết sai ở '{part}'. Dạng đúng: ten=/duong/dan;ten2=/duong/dan2")
        found.append((name, Path(path).expanduser()))
    return found


def skipped(name):
    return any(fnmatch.fnmatch(name.lower(), pattern.lower()) for pattern in SKIP)


def _is_sqlite(path):
    if path.suffix.lower() not in SQLITE_SUFFIXES:
        return False
    with open(path, "rb") as handle:
        return handle.read(16) == b"SQLite format 3\x00"


def _sqlite_snapshot(path, temp_dir):
    copy = Path(temp_dir) / (path.name + ".chup")
    source = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    try:
        target = sqlite3.connect(copy)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()
    return copy


def _files(root):
    """Các file sẽ đưa vào bản nén, kèm tên bên trong. Bỏ qua file bí mật, thư mục ẩn và liên kết."""
    if root.is_file():
        return [] if skipped(root.name) else [(root, root.name)]
    picked = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not skipped(d))
        for name in sorted(names):
            path = Path(folder) / name
            if skipped(name) or path.is_symlink() or not path.is_file():
                continue
            picked.append((path, str(path.relative_to(root))))
    return picked


def pack(root):
    """Nén một thư mục (hoặc một file) thành tar.gz trong bộ nhớ. Trả (dữ liệu, số file)."""
    root = Path(root)
    if not root.exists():
        raise ProjectError(f"Không thấy {root}.")
    picked = _files(root)
    total = sum(path.stat().st_size for path, _ in picked)
    if total > MAX_BYTES:
        raise ProjectError(f"{root} lớn quá ({total // 1024 ** 2} MB), không gửi.")
    buffer = io.BytesIO()
    with tempfile.TemporaryDirectory() as temp_dir, tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, inside in picked:
            source = _sqlite_snapshot(path, temp_dir) if _is_sqlite(path) else path
            archive.add(source, arcname=inside, recursive=False)
    return buffer.getvalue(), len(picked)


def object_key(name, now):
    return f"{PREFIX}{name}/{name}-{now:%Y%m%d}.tar.gz.mahoa"


def push(client, key, now, state, environ=None):
    """Gửi mỗi dự án chưa gửi hôm nay. Ghi ngày đã gửi vào state["du-an-khac"].
    Trả (câu tóm tắt, danh sách lỗi). Dự án này lỗi thì dự án khác vẫn gửi."""
    import sao_luu_r2

    done = state.setdefault("du-an-khac", {})
    today = now.strftime("%Y%m%d")
    sent, problems = [], []
    try:
        listed = sources(environ)
    except ProjectError as error:
        return "", [str(error)]
    for name, path in listed:
        if done.get(name) == today:
            continue
        try:
            data, count = pack(path)
            client.put(object_key(name, now), sao_luu_r2.encrypt(key, data))
        except (ProjectError, OSError, sqlite3.Error, r2.R2Error) as error:
            problems.append(f"{name}: {error}")
            continue
        done[name] = today
        sent.append(f"{name} ({count} file, {len(data) // 1024} KB)")
    return ("dự án khác: " + ", ".join(sent)) if sent else "", problems
