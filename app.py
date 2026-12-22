"""Trang web cá nhân hoangphucle.com: Flask + SQLite.

File này là lõi: cấu hình, cơ sở dữ liệu, giới hạn số lần gửi, kiểm tra nội dung, các lớp bảo vệ chung, trang 404,
các bộ lọc của template và những hàm nhiều khu cùng dùng. Các trang nằm trong thư mục trang/, mỗi khu một module.
Các đối tượng gọi dịch vụ ngoài (Spotify, giá thị trường, bảng giá, Telegram) ở dich_vu.py.
"""
import hashlib
import hmac
import html
import ipaddress
import json
import logging
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import unicodedata
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, Response, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.routing import IntegerConverter

import alerts
import asean
import ban_chu
import bang_chay
import dich_vu
import dien_nang
import google_ve
import hop_thu
import ip_nguon
import library
import lich
import lich_su_thi_truong
import lich_su_view
import loc_bot
import loi_404
import market
import nguon_ngoai
import nhan_bai
import noi_da_di
import og_image
import phan_tich
import prices
import san_ao
import san_ve_theo_doi
import server_status
import telegram
import terminal_card
import the_nhung
import the_so_lieu
import tro_choi
import tuong_pixel
import ve_re
import vi_mo
from gio import TIMEZONE, today_vn

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def require_secret(name, min_length):
    """Không có bí mật đủ mạnh trong .env thì không cho chạy."""
    value = os.environ.get(name, "")
    if len(value) < min_length:
        sys.exit(f"Thiếu {name} trong file .env (cần ít nhất {min_length} ký tự).")
    return value


SECRET_KEY = require_secret("SECRET_KEY", 32)
ADMIN_PASSWORD = require_secret("ADMIN_PASSWORD", 16)
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "1") != "0"
DB_PATH = Path(os.environ.get("SITE_DB_PATH", BASE_DIR / "data" / "site.db"))
# File duy nhất của app RSS mà trang này được đọc. Chỉ đọc, không bao giờ ghi hay xoá.
PUBLIC_READING_PATH = Path(
    os.environ.get("PUBLIC_READING_PATH") or Path.home() / "rss-reader" / "data" / "public_reading.json"
).expanduser()

NAME_MAX = 40
MESSAGE_MAX = 500
NOW_VALUE_MAX = 200
NOW_LOG_MAX = 100
APPROVED_SHOWN = 200
# Phiên admin hết hạn sau 8 tiếng không bấm gì (PERMANENT_SESSION_LIFETIME), và dù có bấm liên tục
# thì cũng chỉ dùng được tối đa ngần này giây kể từ lúc nhập mật khẩu.
ADMIN_SESSION_MAX = 12 * 3600
ATTEMPT_RETENTION = 2 * 86400
NOW_FIELDS = {"listening": "Đang nghe", "reading": "Đang đọc", "working_on": "Đang làm"}
READING_FILE_MAX = 4 * 1024 * 1024
# Khớp với MAX_ITEMS trong public_export.py của app RSS. Nhỏ hơn thì tin cũ của báo quốc tế bị cắt mất.
READING_ITEMS_MAX = 450
READING_TITLE_MAX = 500
READING_SOURCE_MAX = 200
READING_TOPIC_MAX = 100
READING_SNIPPET_MAX = 200
READING_LINK_MAX = 2000
READING_THUMB_NAME = re.compile(r"[0-9a-f]{32}\.jpg")
# Bài bạn gắn sao trong app RSS. Chỉ trang /admin đọc file này, không hiện công khai.
SITE_URL = terminal_card.SITE_URL
# Bảng tin thế giới: bản tự chạy của World Monitor trên Mac mini, tên miền riêng (thư mục the-gioi/).
THE_GIOI_URL = os.environ.get("THE_GIOI_URL", "https://the-gioi.hoangphucle.com/")
TERMINAL_CLIENT = re.compile(r"^(curl|wget|httpie|xh)/", re.IGNORECASE)
CHANGELOG = json.loads((BASE_DIR / "changelog.json").read_text(encoding="utf-8"))
# Danh sách nguồn do app RSS xuất ra. Trang chỉ đọc.
FEEDS_FILE = "public_feeds.json"
FEEDS_FILE_MAX = 256 * 1024
FEEDS_MAX = 200
SITE_LAUNCH = date(2026, 10, 30)
GRADUATION = (2027, 7)
ENROLMENT = (2027, 9)
HEARTBEAT_SECONDS = 300
HEARTBEATS_PER_DAY = 86400 // HEARTBEAT_SECONDS
UPTIME_DAYS = 90
REPLY_TO_MAX = 200
PRIVATE_KEPT_MAX = 200
USES_SECTION_MAX = 60
USES_NAME_MAX = 120
USES_NOTE_MAX = 300
# Giao diện đang dùng. Trước khi đổi giao diện lớn, chép static/style.css thành static/luu-tru/<năm>.css
# và thêm một dòng vào DESIGNS, để khách xem lại được giao diện cũ.
# Thư viện tài liệu. Cloudflare gói miễn phí nhận tối đa 100 MB mỗi lần gửi, nên giữ dưới mức đó.
LIBRARY_DIR = DB_PATH.parent / "thu-vien"
# Trang HTML do lễ tân AI làm cho người thân của Phúc và chọn đăng công khai (~/tro-ly/le-tan-sdk ghi vào đây).
TRANG_KHACH_DIR = DB_PATH.parent / "trang-khach"
# LaTeX Editor: file ảnh, PDF của các dự án (tep/), thư mục dịch (dich/). Xem trang/latex.py.
LATEX_DIR = DB_PATH.parent / "latex"
LIBRARY_MAX_BYTES = min(int(os.environ.get("LIBRARY_MAX_MB", "50") or 50), 95) * 1024 * 1024
# Vốn ban đầu mặc định của danh mục mô phỏng, đồng. Đổi được trong /admin.
PORTFOLIO_CAPITAL = 100_000_000
# Nhật ký truy cập (IP, trang, trang dẫn tới, loại máy) cho trang Thống kê. Trang Quyền riêng tư hứa xoá sau 30 ngày.
VISITS_KEEP_DAYS = 30
# Máy của chủ trang: đăng nhập quản trị một lần thì máy đó không bị đếm nữa, kể cả khi đã đăng xuất.
OWNER_COOKIE = "khong-dem"
# Trình canh gác (canh_gac.py) mở trang 2 phút một lần, cả trong máy lẫn qua Internet. Không ghi vào nhật ký,
# kẻo mỗi ngày thêm khoảng 1.440 dòng "máy" lấn hết lượt thật.
SELF_CHECK_AGENT = "hoangphucle-canh-gac"


def visit_mark():
    """Mã ngẫu nhiên của lần mở trang này, cài vào trang để nhịp /hien-dien.json chỉ đúng lượt đó trong nhật ký
    (loc_bot.confirm). Không phải cookie. So bằng IP hay hụt: Chrome hay mở trang qua HTTP/2 bằng IPv6 rồi gửi nhịp
    qua HTTP/3 bằng IPv4, hai địa chỉ khác nhau."""
    if "visit_mark" not in g:
        g.visit_mark = secrets.token_urlsafe(9)
    return g.visit_mark
# File tra IP nằm cạnh cơ sở dữ liệu (data/geoip trên Mac Mini). Kiểm thử dùng thư mục tạm nên không có file.
ip_nguon.use_dir(os.environ.get("GEOIP_DIR") or DB_PATH.parent / "geoip")
# Số lấy từ API ngoài (máy bay, bão, ISS, ảnh Trái Đất, Polymarket, Cloudflare Radar): bản gần nhất ở data/ngoai/.
nguon_ngoai.use_dir(DB_PATH.parent / "ngoai")
CV_SECTIONS = ("Học vấn", "Kinh nghiệm", "Nghiên cứu", "Hoạt động", "Giải thưởng", "Chứng chỉ", "Kỹ năng")
# Đường dẫn mà curl nhận được bản chữ (ban_chu.py) thay cho trang HTML.
TEXT_PATHS = ("/thi-truong", "/phan-tich", "/nhat-ky-may", "/vi-mo", "/lich/phan-ung", "/ve-re",
              "/hop-thu-thoi-gian", "/tuong-pixel", "/lich-am", "/khach-ghe-tham", "/noi-da-di")
DESIGNS = {
    "2026-terminal": "Terminal đen xanh nguyên bản (tháng 10/2026)",
    "2026-11-terminal": "Terminal đen xanh nâng cấp có mưa ký tự, kèm Studio sáng (đến 16/11/2026)",
}

CSP = (
    # connect-src 'self': trang Thị trường hỏi số mới từ chính máy chủ này, không gọi được nơi nào khác.
    # frame-src: trình phát chính thức của Spotify, chỉ hiện khi khách bấm "Nghe bài này".
    # manifest-src, worker-src: cài trang như ứng dụng (PWA), chỉ từ chính trang này.
    # font-src 'self': font chữ Be Vietnam Pro và JetBrains Mono tải trực tiếp từ máy chủ.
    "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; "
    "manifest-src 'self'; worker-src 'self'; "
    "frame-src https://open.spotify.com; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)
ERROR_MESSAGES = {
    400: "Yêu cầu không hợp lệ. Có thể trang đã để quá lâu, bạn tải lại rồi thử lại nhé.",
    404: "Không tìm thấy trang này.",
    405: "Trang này không nhận kiểu yêu cầu đó.",
    413: "Nội dung gửi lên quá dài.",
    429: "Bạn thao tác hơi nhanh. Nghỉ một lát rồi thử lại nhé.",
    500: "Máy chủ gặp lỗi. Bạn thử lại sau nhé.",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved')),
    created_at TEXT NOT NULL,
    likes INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS messages_by_status ON messages (status, created_at);
CREATE TABLE IF NOT EXISTS now_fields (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS now_log (
    id INTEGER PRIMARY KEY,
    listening TEXT NOT NULL DEFAULT '',
    reading TEXT NOT NULL DEFAULT '',
    working_on TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    scope TEXT NOT NULL,
    visitor TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS attempts_lookup ON attempts (scope, visitor, at);
CREATE TABLE IF NOT EXISTS picks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    link TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS til (
    id INTEGER PRIMARY KEY,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'read' CHECK (status IN ('reading', 'read')),
    favorite INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS predictions (
    id INTEGER PRIMARY KEY,
    claim TEXT NOT NULL,
    confidence INTEGER NOT NULL CHECK (confidence BETWEEN 50 AND 99),
    due_on TEXT NOT NULL,
    outcome INTEGER CHECK (outcome IN (0, 1)),
    review TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS heartbeats (
    slot INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS prediction_votes (
    prediction_id INTEGER NOT NULL,
    visitor TEXT NOT NULL,
    prob INTEGER NOT NULL CHECK (prob BETWEEN 1 AND 99),
    created_at TEXT NOT NULL,
    PRIMARY KEY (prediction_id, visitor)
);
CREATE TABLE IF NOT EXISTS game_days (
    day TEXT PRIMARY KEY,
    plays INTEGER NOT NULL DEFAULT 0,
    hits INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS daily_log (
    day TEXT PRIMARY KEY,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    body TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS papers (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contact_links (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL,
    url TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS private_messages (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    reply_to TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS life_marks (
    id INTEGER PRIMARY KEY,
    on_date TEXT NOT NULL,
    label TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS garden_notes (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'seed' CHECK (stage IN ('seed', 'growing', 'evergreen')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS uses_items (
    id INTEGER PRIMARY KEY,
    section TEXT NOT NULL,
    name TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS neighbors (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS paper_trades (
    id INTEGER PRIMARY KEY,
    traded_on TEXT NOT NULL,
    code TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    qty INTEGER NOT NULL CHECK (qty > 0),
    price REAL NOT NULL CHECK (price > 0),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY,
    spent_on TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount > 0),
    kind TEXT NOT NULL CHECK (kind IN ('chi', 'thu')),
    category TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS expenses_by_day ON expenses (spent_on);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY,
    school TEXT NOT NULL,
    program TEXT NOT NULL DEFAULT '',
    deadline TEXT,
    status TEXT NOT NULL DEFAULT 'chuan-bi',
    link TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_items (
    id INTEGER PRIMARY KEY,
    app_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS page_views (
    day TEXT NOT NULL,
    path TEXT NOT NULL,
    views INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, path)
);
CREATE TABLE IF NOT EXISTS visits (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    ip TEXT NOT NULL,
    path TEXT NOT NULL,
    referrer TEXT NOT NULL DEFAULT '',
    device TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS visits_at ON visits (at);
CREATE INDEX IF NOT EXISTS visits_ip ON visits (ip, at);
CREATE TABLE IF NOT EXISTS meeting_slots (
    id INTEGER PRIMARY KEY,
    starts_at TEXT NOT NULL,
    minutes INTEGER NOT NULL CHECK (minutes BETWEEN 10 AND 240),
    place TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'held', 'booked')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meeting_requests (
    id INTEGER PRIMARY KEY,
    slot_id INTEGER NOT NULL,
    token TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    contact TEXT NOT NULL,
    topic TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined')),
    reply TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE TABLE IF NOT EXISTS portfolio_daily (
    day TEXT PRIMARY KEY,
    total REAL NOT NULL,
    vn30 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS price_alerts (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('stock', 'index', 'gold', 'fx', 'crypto')),
    symbol TEXT NOT NULL DEFAULT '',
    op TEXT NOT NULL CHECK (op IN ('above', 'below')),
    threshold REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    fired_at TEXT,
    fired_value REAL
);
CREATE TABLE IF NOT EXISTS cv_entries (
    id INTEGER PRIMARY KEY,
    section TEXT NOT NULL,
    title TEXT NOT NULL,
    org TEXT NOT NULL DEFAULT '',
    period TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS board_messages (
    id INTEGER PRIMARY KEY,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT
);
CREATE TABLE IF NOT EXISTS library_files (
    id INTEGER PRIMARY KEY,
    token TEXT NOT NULL UNIQUE,
    stored TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    ext TEXT NOT NULL,
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    visibility TEXT NOT NULL DEFAULT 'public' CHECK (visibility IN ('public', 'link')),
    downloads INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS webmentions (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    note_id INTEGER NOT NULL REFERENCES garden_notes (id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved')),
    created_at TEXT NOT NULL,
    UNIQUE (source, note_id)
);
-- Hỏi trợ lý AI (/tro-ly, trang/hoi_tro_ly.py). ai: khach (khách nhắn), tro-ly (lễ tân AI), phuc (Phúc trả lời
-- ở /admin/tro-ly). phien là mã ngẫu nhiên trong cookie phiên của khách. Tự xoá sau 30 ngày.
CREATE TABLE IF NOT EXISTS tro_ly_tin (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    phien TEXT NOT NULL,
    ai TEXT NOT NULL CHECK (ai IN ('khach', 'tro-ly', 'phuc')),
    noi_dung TEXT NOT NULL,
    luc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tro_ly_tin_phien ON tro_ly_tin (phien, id);
-- LaTeX Editor (/latex, trang/latex.py). Ai cũng tự tạo tài khoản; muc là mức giới hạn (latex_du_lieu.MUC).
-- Tài liệu tham khảo (/tham-khao): dự án của một tài khoản LaTeX Editor (chu), mỗi nguồn một dòng CSL-JSON,
-- thành viên được mời theo tên đăng nhập với quyền sua hay xem.
CREATE TABLE IF NOT EXISTS tk_du_an (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chu INTEGER NOT NULL,
    ten TEXT NOT NULL,
    kieu TEXT NOT NULL DEFAULT 'harvard',
    tao TEXT NOT NULL,
    sua TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tk_du_an_chu ON tk_du_an (chu);
CREATE TABLE IF NOT EXISTS tk_nguon (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    du_an INTEGER NOT NULL,
    du_lieu TEXT NOT NULL,
    nguoi INTEGER NOT NULL,
    tao TEXT NOT NULL,
    sua TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tk_nguon_du_an ON tk_nguon (du_an);
CREATE TABLE IF NOT EXISTS tk_thanh_vien (
    du_an INTEGER NOT NULL,
    nguoi INTEGER NOT NULL,
    quyen TEXT NOT NULL DEFAULT 'sua',
    PRIMARY KEY (du_an, nguoi)
);
CREATE TABLE IF NOT EXISTS latex_nguoi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ten_dang_nhap TEXT NOT NULL UNIQUE COLLATE NOCASE,
    ten_hien TEXT NOT NULL,
    mat_khau TEXT NOT NULL,
    muc TEXT NOT NULL DEFAULT 'co-ban',
    ma_nhan TEXT NOT NULL DEFAULT '',
    khoa INTEGER NOT NULL DEFAULT 0,
    tao TEXT NOT NULL,
    lan_cuoi TEXT NOT NULL DEFAULT ''
);
-- Phiên đăng nhập: chỉ giữ mã băm của cookie. Đăng xuất hay bị khoá thì xoá dòng.
CREATE TABLE IF NOT EXISTS latex_phien (
    ma_bam TEXT PRIMARY KEY,
    nguoi INTEGER NOT NULL,
    tao TEXT NOT NULL,
    het_han REAL NOT NULL
);
-- Bảng tin thế giới (trang/the_gioi.py): phiên đăng nhập riêng của the-gioi.hoangphucle.com bằng tài khoản LaTeX (chỉ
-- giữ mã băm của cookie; xoá dòng là thu hồi), dấu các mã một lần đã dùng, và số lượt mỗi ngày (WM Analyst, và các API Pro gọi AI).
CREATE TABLE IF NOT EXISTS the_gioi_phien (
    ma_bam TEXT PRIMARY KEY,
    nguoi INTEGER NOT NULL,
    tao TEXT NOT NULL,
    het_han REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS the_gioi_ve (
    dau TEXT PRIMARY KEY,
    het_han REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS the_gioi_luot (
    nguoi INTEGER NOT NULL,
    ngay TEXT NOT NULL,
    so INTEGER NOT NULL DEFAULT 0,
    pro INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (nguoi, ngay)
);
-- Nước người dùng theo dõi ở Bảng tin thế giới (nút Follow) và các tuần đã gửi bản tin tuần (the_gioi_tuan.py).
CREATE TABLE IF NOT EXISTS the_gioi_theo_doi (
    nguoi INTEGER NOT NULL,
    nuoc TEXT NOT NULL,
    tao TEXT NOT NULL,
    PRIMARY KEY (nguoi, nuoc)
);
CREATE TABLE IF NOT EXISTS the_gioi_tin_tuan (
    nguoi INTEGER NOT NULL,
    tuan TEXT NOT NULL,
    kenh TEXT NOT NULL DEFAULT '',
    ok INTEGER NOT NULL DEFAULT 0,
    lan INTEGER NOT NULL DEFAULT 0,
    luc REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (nguoi, tuan)
);
-- Mã nhãn: lễ tân phát cho người Phúc đã gắn nhãn trong danh bạ trợ lý (than, tin-cay, gia-dinh). Nhập mã ở web
-- thì web biết người đó có nhãn gì. Dùng chung cho mọi trang (đầu tiên là LaTeX Editor). dung_cho: nơi đã dùng mã,
-- ví dụ "latex:12". Thu hồi ở /admin/latex thì nơi đã dùng mất quyền mở rộng.
CREATE TABLE IF NOT EXISTS ma_nhan (
    ma_bam TEXT PRIMARY KEY,
    nhan TEXT NOT NULL,
    ten TEXT NOT NULL DEFAULT '',
    kenh TEXT NOT NULL DEFAULT '',
    nguoi_gui_id TEXT NOT NULL DEFAULT '',
    tao TEXT NOT NULL,
    het_han REAL NOT NULL,
    thu_hoi INTEGER NOT NULL DEFAULT 0,
    dung_cho TEXT NOT NULL DEFAULT '',
    dung_luc TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS latex_du_an (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ten TEXT NOT NULL,
    chu INTEGER NOT NULL,
    trinh TEXT NOT NULL DEFAULT 'pdflatex',
    tep_chinh TEXT NOT NULL DEFAULT 'main.tex',
    tao TEXT NOT NULL,
    sua TEXT NOT NULL,
    xoa_luc TEXT NOT NULL DEFAULT '',
    ma_xem TEXT NOT NULL DEFAULT '',
    ma_sua TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS latex_thanh_vien (
    du_an INTEGER NOT NULL,
    nguoi INTEGER NOT NULL,
    quyen TEXT NOT NULL CHECK (quyen IN ('sua', 'xem')),
    them_luc TEXT NOT NULL,
    PRIMARY KEY (du_an, nguoi)
);
-- File chữ giữ nội dung ở đây; file ảnh, PDF nằm ở data/latex/tep/<id>.
CREATE TABLE IF NOT EXISTS latex_tep (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    du_an INTEGER NOT NULL,
    duong_dan TEXT NOT NULL,
    la_chu INTEGER NOT NULL,
    noi_dung TEXT NOT NULL DEFAULT '',
    phien_ban INTEGER NOT NULL DEFAULT 0,
    kich_thuoc INTEGER NOT NULL DEFAULT 0,
    sua TEXT NOT NULL,
    nguoi_sua INTEGER,
    UNIQUE (du_an, duong_dan)
);
-- Các bước sửa gần nhất của từng file, để người đang mở lấy về (latex_du_lieu.py).
CREATE TABLE IF NOT EXISTS latex_buoc (
    tep INTEGER NOT NULL,
    phien_ban INTEGER NOT NULL,
    ma_may TEXT NOT NULL,
    buoc TEXT NOT NULL,
    PRIMARY KEY (tep, phien_ban)
);
CREATE TABLE IF NOT EXISTS latex_lich_su (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    du_an INTEGER NOT NULL,
    tep INTEGER NOT NULL,
    duong_dan TEXT NOT NULL,
    noi_dung TEXT NOT NULL,
    nguoi INTEGER,
    luc TEXT NOT NULL,
    nhan TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS latex_lich_su_tep ON latex_lich_su (tep, id);
CREATE TABLE IF NOT EXISTS latex_binh_luan (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    du_an INTEGER NOT NULL,
    tep INTEGER NOT NULL,
    tu INTEGER NOT NULL,
    den INTEGER NOT NULL,
    trich TEXT NOT NULL DEFAULT '',
    nguoi INTEGER NOT NULL,
    noi_dung TEXT NOT NULL,
    luc TEXT NOT NULL,
    cha INTEGER,
    xong INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS latex_tro_chuyen (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    du_an INTEGER NOT NULL,
    nguoi INTEGER NOT NULL,
    noi_dung TEXT NOT NULL,
    luc TEXT NOT NULL
);
-- Nhật ký thông báo nhắc tên đã gửi, để giới hạn số tin mỗi giờ. Giữ 7 ngày.
CREATE TABLE IF NOT EXISTS latex_thong_bao (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nguoi INTEGER NOT NULL,
    luc REAL NOT NULL,
    kenh TEXT NOT NULL,
    ok INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS latex_thong_bao_nguoi ON latex_thong_bao (nguoi, luc);
CREATE TABLE IF NOT EXISTS latex_dich (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    du_an INTEGER NOT NULL,
    nguoi INTEGER NOT NULL,
    luc REAL NOT NULL,
    giay REAL NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 0
);
"""
# Cột thêm sau khi trang đã chạy thật. Chỉ thêm khi chưa có, không đụng dữ liệu cũ.
MIGRATIONS = (
    # Lượt mỗi ngày của các API Pro gọi AI (trang/the_gioi.py); so là lượt WM Analyst.
    ("the_gioi_luot", "pro", "INTEGER NOT NULL DEFAULT 0"),
    ("books", "score", "INTEGER CHECK (score BETWEEN 0 AND 10)"),
    ("picks", "via", "TEXT NOT NULL DEFAULT ''"),
    ("picks", "via_link", "TEXT NOT NULL DEFAULT ''"),
    # Bản tiếng Anh cho CV và Nghiên cứu. Bỏ trống thì trang tiếng Anh hiện bản tiếng Việt.
    ("cv_entries", "title_en", "TEXT NOT NULL DEFAULT ''"),
    ("cv_entries", "org_en", "TEXT NOT NULL DEFAULT ''"),
    ("cv_entries", "period_en", "TEXT NOT NULL DEFAULT ''"),
    ("cv_entries", "detail_en", "TEXT NOT NULL DEFAULT ''"),
    ("papers", "title_en", "TEXT NOT NULL DEFAULT ''"),
    ("papers", "role_en", "TEXT NOT NULL DEFAULT ''"),
    ("papers", "summary_en", "TEXT NOT NULL DEFAULT ''"),
    # Khách tự chọn giờ trên tờ lịch, nên giờ hẹn nằm ngay trong yêu cầu, không cần khung giờ mở sẵn.
    ("meeting_requests", "starts_at", "TEXT NOT NULL DEFAULT ''"),
    ("meeting_requests", "minutes", "INTEGER NOT NULL DEFAULT 0"),
    ("meeting_requests", "place", "TEXT NOT NULL DEFAULT ''"),
    ("messages", "likes", "INTEGER NOT NULL DEFAULT 0"),
    # Thư gửi tương lai: ngày mở (YYYY-MM-DD). Bỏ trống là lời nhắn thường, hiện ngay sau khi duyệt.
    ("messages", "open_on", "TEXT NOT NULL DEFAULT ''"),
    # Lọc bot (loc_bot.py): lý do coi là máy ("" là người), và đã xác nhận là người vì trang đã chạy JavaScript.
    ("visits", "ly_do", "TEXT NOT NULL DEFAULT ''"),
    ("visits", "nguoi", "INTEGER NOT NULL DEFAULT 0"),
    ("visits", "ma", "TEXT NOT NULL DEFAULT ''"),
    # Trang /du-hoc công khai: học bổng đã được cấp, và có hiện trường này ra trang công khai hay không.
    ("applications", "scholarship", "TEXT NOT NULL DEFAULT ''"),
    ("applications", "hien", "INTEGER NOT NULL DEFAULT 1"),
    # LaTeX Editor: lần dịch tự chạy khi gõ (dịch liên tục) tính riêng, không ăn vào số lần bấm Dịch mỗi giờ.
    ("latex_dich", "tu_dong", "INTEGER NOT NULL DEFAULT 0"),
    # Thông báo khi được nhắc (@tên): kênh mỗi tài khoản tự cài ở trang Tài khoản (thong_bao.py).
    ("latex_nguoi", "tb_discord", "TEXT NOT NULL DEFAULT ''"),
    ("latex_nguoi", "tb_telegram", "TEXT NOT NULL DEFAULT ''"),
    ("latex_nguoi", "tb_ma_tg", "TEXT NOT NULL DEFAULT ''"),
    ("latex_nguoi", "tb_ma_tg_han", "REAL NOT NULL DEFAULT 0"),
    ("latex_nguoi", "tb_email", "TEXT NOT NULL DEFAULT ''"),
    ("latex_nguoi", "tb_email_cho", "TEXT NOT NULL DEFAULT ''"),
    ("latex_nguoi", "tb_email_ma", "TEXT NOT NULL DEFAULT ''"),
    ("latex_nguoi", "tb_tat", "INTEGER NOT NULL DEFAULT 0"),
    # Bản kiểm mật khẩu PBKDF2 để trang dự phòng trên Cloudflare cho người dùng LaTeX tải file khi cả hai máy tắt
    # (latex_du_phong.py). Chỉ có sau lần đăng nhập, đăng ký hay đổi mật khẩu gần nhất.
    ("latex_nguoi", "mat_khau_du_phong", "TEXT NOT NULL DEFAULT ''"),
    # Phiên Bảng tin thế giới gắn với phiên hoangphucle.com đã cấp vé (mã băm latex_phien): đăng xuất một bên là
    # đăng xuất bên kia (trang/the_gioi.py). '' khi vé cấp cho chủ trang qua phiên quản trị; NULL là phiên cũ, hết hiệu lực.
    ("the_gioi_phien", "phien_chinh", "TEXT"),
)

class SqliteInt(IntegerConverter):
    """Số trong đường dẫn (/du-doan/<số>/doan...) không vượt quá số nguyên lớn nhất SQLite nhận được.
    Số dài hơn thì coi như không có trang đó (404), thay vì làm máy chủ báo lỗi 500."""

    def __init__(self, map, *args, **kwargs):
        kwargs.setdefault("max", 2**63 - 1)
        super().__init__(map, *args, **kwargs)


app = Flask(__name__)
app.url_map.converters["int"] = SqliteInt
app.config.update(
    SECRET_KEY=SECRET_KEY,
    SESSION_COOKIE_NAME="site_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=COOKIE_SECURE,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=16 * 1024,
    TRUSTED_HOSTS=["hoangphucle.com", "www.hoangphucle.com", "the-gioi.hoangphucle.com", "127.0.0.1", "localhost"],
    SEND_FILE_MAX_AGE_DEFAULT=3600,
)


# --- Cơ sở dữ liệu ---


def init_db():
    os.umask(0o077)  # File mới tạo ra chỉ tài khoản này đọc được.
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        db.executescript(vi_mo.SCHEMA)
        db.executescript(asean.SCHEMA)
        db.executescript(lich.SCHEMA)
        db.executescript(lich_su_thi_truong.SCHEMA)
        db.executescript(san_ve_theo_doi.SCHEMA)
        db.executescript(dien_nang.SCHEMA)
        db.executescript(hop_thu.SCHEMA)
        db.executescript(tuong_pixel.SCHEMA)
        db.executescript(noi_da_di.SCHEMA)
        db.executescript(tro_choi.SCHEMA)
        db.executescript(san_ao.SCHEMA)
        db.executescript(nhan_bai.SCHEMA)
        for table, column, kind in MIGRATIONS:
            have = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
            if column not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        # Yêu cầu cũ (đặt theo khung giờ mở sẵn): chép giờ hẹn sang. Viết kiểu này để chạy được cả với SQLite cũ.
        for column in ("minutes", "place", "starts_at"):  # starts_at sau cùng, vì điều kiện dựa vào nó.
            db.execute(
                f"UPDATE meeting_requests SET {column} = (SELECT {column} FROM meeting_slots "
                "WHERE meeting_slots.id = meeting_requests.slot_id) "
                "WHERE starts_at = '' AND slot_id IN (SELECT id FROM meeting_slots)"
            )
        db.executemany(
            "INSERT OR IGNORE INTO now_fields (key) VALUES (?)",
            [(key,) for key in NOW_FIELDS],
        )
        lich.seed(db, utc_now())
        db.commit()
    finally:
        db.close()


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, timeout=5, isolation_level=None)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def transaction():
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except Exception:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_setting(key):
    row = get_db().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else ""


def set_setting(key, value):
    """Chuỗi rỗng nghĩa là bỏ giá trị đó."""
    if value:
        get_db().execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
    else:
        get_db().execute("DELETE FROM settings WHERE key = ?", (key,))


# --- Giới hạn số lần gửi ---


def visitor_ip():
    """IP thật của khách. Trang chỉ nghe trong máy, mọi lượt đều qua tunnel, nên header của Cloudflare đáng tin."""
    try:
        return ipaddress.ip_address(request.headers.get("CF-Connecting-IP", "").strip())
    except ValueError:
        return ipaddress.ip_address(request.remote_addr or "127.0.0.1")


def visitor_id():
    """Mã hoá địa chỉ IP của khách, dùng để đếm số lần gửi mà không cần giữ IP."""
    ip = visitor_ip()
    if ip.version == 6:
        # Một người thường giữ cả dải /64, nên tính chung một khách.
        ip = ip.ipv4_mapped or ipaddress.ip_network(f"{ip}/64", strict=False).network_address
    return hmac.new(SECRET_KEY.encode(), str(ip).encode(), hashlib.sha256).hexdigest()[:32]


def take_slot(scope, limits):
    """Ghi nhận một lần thử. Trả về False nếu khách đã dùng hết lượt."""
    visitor = visitor_id()
    now = time.time()
    with transaction() as db:
        db.execute("DELETE FROM attempts WHERE at < ?", (now - ATTEMPT_RETENTION,))
        for max_count, window in limits:
            used = db.execute(
                "SELECT COUNT(*) FROM attempts WHERE scope = ? AND visitor = ? AND at > ?",
                (scope, visitor, now - window),
            ).fetchone()[0]
            if used >= max_count:
                return False
        db.execute(
            "INSERT INTO attempts (scope, visitor, at) VALUES (?, ?, ?)",
            (scope, visitor, now),
        )
    return True


# --- Kiểm tra nội dung ---

COMMON_TLDS = (
    "com|net|org|info|biz|xyz|top|site|online|shop|store|club|vip|live|link|click|icu"
    "|vn|ru|cn|tk|ml|ga|cf|gq|io|ly|gg|edu|gov|app|dev"
)
LINK_PATTERN = re.compile(
    r"[a-z][a-z0-9+.-]*://"  # http://, hxxp://, ftp://
    r"|\bwww\s*\."
    r"|\b(?:mailto|javascript):"
    r"|<\s*a\b|\bhref\s*="
    r"|\]\s*\("  # [chữ](link) kiểu Markdown
    rf"|[\w-]\.(?:{COMMON_TLDS})\b"  # ten.com
    r"|[\w-]\s*(?:\.|\[\.\]|\(\.\)|\[dot\]|\(dot\)|\bdot\b)\s*(?:com|net|org)\b"  # ten . com
    r"|\b[\w-]+\.[^\W\d_][\w-]+/\S"  # t.co/abc
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b",  # 1.2.3.4
    re.IGNORECASE,
)
# "TP.HCM" trông giống tên miền nhưng là chữ Việt bình thường.
VIETNAMESE_ABBREVIATIONS = re.compile(r"\btp\.\s?(?:hcm|hn|dn)\b", re.IGNORECASE)


def clean_text(text):
    """Chuẩn hoá chữ Việt và bỏ ký tự điều khiển, ký tự vô hình."""
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    kept = (
        char
        for char in text
        # U+200D nối các emoji ghép lại với nhau nên được giữ.
        if char in "\n‍" or unicodedata.category(char) not in ("Cc", "Cf", "Cs", "Co")
    )
    return "".join(kept).strip()


def clean_line(text):
    return " ".join(clean_text(text).split())


def has_link(text):
    probe = unicodedata.normalize("NFKC", text).replace("‍", "").replace("。", ".")
    probe = VIETNAMESE_ABBREVIATIONS.sub("tp", probe)
    return bool(LINK_PATTERN.search(probe))


# --- Bảo vệ chung ---


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


@app.before_request
def block_disguised_admin_path():
    # Cloudflare Access khoá /admin theo chữ viết thẳng. Đường dẫn viết lách như /%61dmin
    # có thể lọt qua đó, nên trang web không nhận chúng.
    raw_path = request.environ.get("REQUEST_URI", request.path).split("?", 1)[0]
    if request.path.startswith("/admin") and not raw_path.startswith("/admin"):
        abort(404)


@app.before_request
def redirect_www():
    if request.host == "www.hoangphucle.com":
        # request.url đã mã hoá đường dẫn (%0D%0A...), nên link lạ không làm hỏng header Location và không gây lỗi 500.
        return redirect("https://hoangphucle.com" + request.url[len(request.host_url) - 1:], code=301)


def is_terminal_client():
    """Khách gõ curl hay wget trong Terminal, chứ không phải trình duyệt."""
    return bool(TERMINAL_CLIENT.match(request.headers.get("User-Agent", ""))) and (
        "text/html" not in request.headers.get("Accept", "")
    )


@app.before_request
def force_https():
    # curl không tự đi theo lệnh chuyển trang, nên `curl hoangphucle.com` phải trả lời được ngay.
    # Địa chỉ không có cũng vậy: curl nhận ngay bản chữ 404 có gợi ý (loi_404.py), không phải một lệnh chuyển trống.
    if is_terminal_client() and (request.path == "/" or request.path.startswith(TEXT_PATHS)
                                 or getattr(request.routing_exception, "code", None) == 404):
        return None
    # Cloudflare dùng header này để báo khách đang vào bằng http hay https.
    if '"scheme":"http"' in request.headers.get("CF-Visitor", ""):
        return redirect(request.url.replace("http://", "https://", 1), code=301)


@app.before_request
def allow_library_upload():
    """Chỉ trang tải tài liệu lên mới nhận file lớn, và chỉ khi đã đăng nhập.
    Kiểm tra đăng nhập trước khi đọc nội dung gửi lên, để người lạ không đẩy được file lớn vào máy."""
    if request.method == "POST" and request.path == "/admin/thu-vien/tai-len":
        if not is_admin():
            return redirect(url_for("admin"))
        request.max_content_length = LIBRARY_MAX_BYTES + 64 * 1024


@app.before_request
def allow_long_letter():
    """Thư ở Hộp thư thời gian dài tới hop_thu.BODY_MAX ký tự. Chữ có dấu hay biểu tượng cảm xúc gửi qua form
    có thể chiếm tới 12 byte mỗi ký tự, nên trang này nhận nhiều hơn mức chung một chút."""
    if request.method == "POST" and request.path == "/hop-thu-thoi-gian":
        request.max_content_length = 32 * 1024


@app.before_request
def check_csrf():
    # Trò đoán ở trang chủ không dùng mã CSRF, để trang chủ không phải đặt cookie. Ván nào cũng có vé đã ký,
    # và việc duy nhất nó làm là cộng một vào tổng số ván của mọi khách.
    # /con-tro.json (con trỏ của mọi người) cũng không dùng mã CSRF để trang chủ khỏi đặt cookie; nó chỉ ghi vị trí chuột
    # vào bộ nhớ vài giây, không lưu gì.
    # /noi-bo/tro-ly/* là lễ tân AI và bưu tá gọi thẳng trong máy, có token riêng (trang/hoi_tro_ly.py), không có phiên.
    # /noi-bo/ma-nhan cũng vậy: lễ tân xin mã nhãn cho người quen (trang/latex.py).
    # Nút "Huỷ đăng ký" của Gmail, Apple Mail (RFC 8058) gửi POST thẳng tới link huỷ trong thư, không có phiên. Mã bí mật
    # trong đường dẫn đã đủ, và việc duy nhất nó làm là huỷ nhận bài của chính email đó (trang/nhan_bai.py).
    one_click = request.path.startswith("/nhan-bai/huy/") and request.form.get("List-Unsubscribe") == "One-Click"
    if request.method == "POST" and not one_click and request.path not in (
            "/webmention", "/tro-doan.json", "/con-tro.json", "/noi-bo/tro-ly/tra", "/noi-bo/tro-ly/phuc-tra",
            "/noi-bo/tro-ly/hen/dat", "/noi-bo/ma-nhan"):
        sent = request.form.get("csrf_token", "")
        saved = session.get("csrf", "")
        if not saved or not hmac.compare_digest(sent.encode(), saved.encode()):
            abort(400)


# --- Máy dự phòng (may_du_phong.py) ---
# MacBook chạy một bản sao của trang khi Mac Mini mất điện hay mất mạng. Bản đó chỉ đọc: dữ liệu là bản chép từ R2,
# sẽ bị bỏ đi khi Mac Mini chạy lại, nên không nhận gì cần lưu lâu (lời nhắn, sửa LaTeX, quản trị).
STANDBY = os.environ.get("CHE_DO_DU_PHONG", "").strip() == "1"
# Vẫn cho: đăng nhập LaTeX để tải zip và PDF của mình, tra nguồn và xuất Word ở Tài liệu tham khảo (không lưu gì).
STANDBY_POST_OK = ("/latex/dang-nhap", "/latex/dang-xuat", "/tham-khao/tra", "/tham-khao/word")
STANDBY_NOTE = ("Máy chủ chính đang tạm nghỉ, trang đang chạy bằng máy dự phòng và chỉ cho xem. Bạn vẫn đọc bài, "
                "tải dự án LaTeX (zip, PDF) và danh sách tham khảo của mình được. Gửi lời nhắn, sửa bài và quản trị "
                "sẽ mở lại khi máy chính chạy.")


@app.before_request
def standby_read_only():
    if not STANDBY:
        return None
    if request.path.startswith("/admin") or (
            request.method not in ("GET", "HEAD", "OPTIONS") and request.path not in STANDBY_POST_OK):
        if request.path.startswith("/latex/api/") or request.accept_mimetypes.best == "application/json":
            response = jsonify({"loi": STANDBY_NOTE})
        else:
            response = Response(
                '<!doctype html><html lang="vi"><meta charset="utf-8"><title>Đang chạy máy dự phòng</title>'
                f'<body><p>{html.escape(STANDBY_NOTE)}</p><p><a href="/">Về trang chủ</a></p></body></html>',
                mimetype="text/html")
        response.status_code = 503
        response.headers["Retry-After"] = "600"
        return response
    return None


# Chạy trước mọi kiểm tra khác, để bản chỉ đọc không đọc nội dung gửi lên.
app.before_request_funcs[None].remove(standby_read_only)
app.before_request_funcs[None].insert(0, standby_read_only)


@app.after_request
def standby_banner(response):
    """Dòng báo ở đầu mỗi trang khi chạy bằng máy dự phòng (cùng kiểu với trang dự phòng trên Cloudflare)."""
    if (STANDBY and response.mimetype == "text/html" and response.status_code == 200
            and not response.direct_passthrough and not response.is_streamed):
        page = response.get_data(as_text=True)
        note = f'<div class="du-phong" role="status">{html.escape(STANDBY_NOTE)}</div>'
        response.set_data(re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + note, page, count=1))
    if STANDBY:
        response.headers["X-May-Du-Phong"] = "1"
    return response


DEVICES = (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("CrOS", "Chromebook"),
           ("Macintosh", "Mac"), ("Windows", "Windows"), ("Linux", "Linux"))
# Xét theo thứ tự: trình duyệt trong app (Zalo, Facebook) và Cốc Cốc, Edge đều có chữ Chrome hay Safari trong tên.
BROWSERS = (("Zalo", "Zalo"), ("FBAN", "Facebook"), ("FBAV", "Facebook"), ("Instagram", "Instagram"),
            ("coc_coc", "Cốc Cốc"), ("Edg", "Edge"), ("OPR", "Opera"), ("SamsungBrowser", "Samsung Internet"),
            ("CriOS", "Chrome"), ("FxiOS", "Firefox"), ("Firefox", "Firefox"), ("Chrome", "Chrome"), ("Safari", "Safari"))


def device_summary(agent):
    """Loại máy và trình duyệt, ví dụ "iPhone · Safari". Trang chỉ lưu dòng tóm tắt này, không lưu nguyên User-Agent."""
    agent = agent or ""
    device = next((name for mark, name in DEVICES if mark in agent), "Máy khác")
    browser = next((name for mark, name in BROWSERS if mark in agent), "")
    return f"{device} · {browser}" if browser else device


def referrer_host(referrer):
    """Trang đã dẫn khách tới, chỉ giữ tên miền (google.com, facebook.com), bỏ phần đường dẫn có thể chứa từ khoá tìm."""
    try:
        host = (urlsplit(referrer or "").hostname or "").lower()
    except ValueError:
        return ""
    host = host.removeprefix("www.")
    if host in ("", "hoangphucle.com", "localhost", "127.0.0.1"):
        return ""
    return host[:100]


@app.after_request
def count_view(response):
    """Ghi nhật ký truy cập cho trang Thống kê: lúc nào, IP, trang nào, trang nào dẫn tới, loại máy, và lý do nếu là
    máy (loc_bot.py). Nhật ký tự xoá sau VISITS_KEEP_DAYS ngày. Không cookie với khách.
    Số lượt xem (page_views) không cộng ở đây: chỉ cộng khi trang đã chạy JavaScript và báo về (presence_live),
    và lượt đó không bị coi là máy. Bỏ qua trang quản trị, file tĩnh, và máy của chính bạn."""
    try:
        if (
            request.method == "GET" and response.status_code == 200 and response.mimetype == "text/html"
            and not request.path.startswith(("/admin", "/static", "/hen/", "/thu-vien/", "/offline",
                                             "/hop-thu-thoi-gian/thu/", "/trang-khach/luyen-code/hop-cat"))
            and not is_admin() and not request.cookies.get(OWNER_COOKIE)
        ):
            agent = request.headers.get("User-Agent", "") or ""
            if agent.startswith(SELF_CHECK_AGENT):
                return response
            ip = str(visitor_ip())
            why = loc_bot.reason(agent, request.headers, ip_nguon.lookup(ip), request.path)
            get_db().execute(
                "INSERT INTO visits (at, ip, path, referrer, device, ly_do, ma) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (utc_now(), ip, request.path[:200], referrer_host(request.referrer), device_summary(agent), why,
                 g.get("visit_mark", "")),
            )
    except sqlite3.Error:
        pass  # Đếm hỏng thì thôi, trang vẫn trả lời bình thường.
    return response


@app.after_request
def add_security_headers(response):
    # File trong Thư viện mở thẳng trong trình duyệt (PDF, ảnh, chữ) thì bị khoá như trang lạ: không chạy được gì.
    response.headers["Content-Security-Policy"] = CSP + "; sandbox" if g.get("sandbox") else CSP
    if g.get("the_nhung"):
        # Ảnh SVG ở /the/<tên>.svg: CSP riêng cho ảnh, chỉ cho CSS viết trong file (lý do ở the_nhung.CSP).
        response.headers["Content-Security-Policy"] = the_nhung.CSP
    if g.get("csp_rieng"):
        # Trang khách nhờ lễ tân làm (/trang-khach/...): CSP riêng có sandbox, lý do ở trang/trang_khach.py.
        response.headers["Content-Security-Policy"] = g.csp_rieng
    try:
        # Trang chủ trang đang đăng nhập xem (có bài nháp, nút quản trị) cũng gắn noindex: service worker (sw.js)
        # thấy dấu này thì không giữ bản đọc khi mất mạng, nên đăng xuất rồi máy đó không còn lưu gì riêng.
        private_view = response.mimetype == "text/html" and is_admin()
    except sqlite3.Error:
        private_view = False
    if g.get("noindex") or private_view:
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Chỉ khung hộp cát của /trang-khach/luyen-code/ được nhúng, và chỉ trong chính trang này.
    response.headers["X-Frame-Options"] = "SAMEORIGIN" if g.get("khung_cung_nguon") else "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(self)"
    if COOKIE_SECURE:
        response.headers["Strict-Transport-Security"] = "max-age=15552000"
    if g.get("sw_nocache"):
        response.headers["Cache-Control"] = "no-cache"
    elif g.get("cache_seconds"):
        # Số đã chốt theo phiên (/thi-truong/lich-su.json): trình duyệt và Cloudflare giữ lại vài phút.
        response.headers["Cache-Control"] = f"public, max-age={g.cache_seconds}"
    elif g.get("the_nhung"):
        response.headers["Cache-Control"] = g.the_nhung
    elif g.get("cache_control"):  # Trang tự chọn cách lưu.
        response.headers["Cache-Control"] = g.cache_control
    elif g.get("og_cache") or request.path == "/favicon.ico":
        # Ảnh xem trước và biểu tượng: Facebook, Zalo và Cloudflare giữ lại một ngày, Mac Mini không phải vẽ lại.
        response.headers["Cache-Control"] = "public, max-age=86400"
    elif request.path in ("/feed.xml", "/sitemap.xml", "/robots.txt", "/nguon-tin.opml", "/phan-tich/feed.xml"):
        response.headers["Cache-Control"] = "public, max-age=600"
    elif not request.path.startswith(("/static/", "/doc-tin/anh/")):
        response.headers["Cache-Control"] = "no-store"
    if request.path == "/" or request.path.startswith(TEXT_PATHS):
        response.headers.add("Vary", "User-Agent")
    if request.path.startswith("/admin"):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@app.errorhandler(HTTPException)
def handle_http_error(error):
    code = error.code or 500
    if code == 413 and request.path == "/admin/thu-vien/tai-len" and is_admin():
        flash(f"File lớn quá. Tối đa {library.human_size(LIBRARY_MAX_BYTES)}. Chưa lưu gì cả.", "error")
        return redirect(url_for("admin_library"))
    message = ERROR_MESSAGES.get(code, "Có lỗi xảy ra.")
    try:
        return render_template("error.html", code=code, message=message), code
    except Exception:
        # Tên miền lạ làm Flask không dựng được liên kết. Trang báo lỗi không được phép
        # hỏng theo, nên trả lời bằng chữ thường.
        return message, code


def lost_page_candidates():
    """Những gì trang 404 được phép gợi ý: trang công khai, bài Phân tích đã đăng (không có bản nháp, kể cả khi
    bạn đang đăng nhập) và ghi chú trong Vườn. Không có gì riêng tư, nên ai gõ bừa cũng chỉ thấy thứ đã công khai."""
    found = [{"url": page["url"], "title": page["name"], "kind": "Trang"} for page in all_pages()]
    found += [{"url": url, "title": name, "kind": "Trang"} for name, url in EXTRA_DIRECTORY.values()
              if url != "/ngau-nhien"]
    found += [{"url": url_for("phan_tich_post", slug=post["slug"]), "title": post["title"], "kind": "Phân tích"}
              for post in phan_tich.posts()]
    found += [{"url": url_for("garden_note", slug=row["slug"]), "title": row["title"], "kind": "Vườn"}
              for row in get_db().execute("SELECT slug, title FROM garden_notes ORDER BY updated_at DESC")]
    return found


@app.errorhandler(404)
def handle_not_found(error):
    """Chỉ lỗi 404 vào đây (Flask chọn trình xử lý theo mã trước), các lỗi khác vẫn qua handle_http_error."""
    try:
        try:
            found = loi_404.suggest(request.path, lost_page_candidates())
        except (sqlite3.Error, OSError):
            found = {"best": None, "items": []}  # Cơ sở dữ liệu hay thư mục bài hỏng: vẫn hiện trang 404 trơn.
        g.noindex = True
        if is_terminal_client():
            response = terminal_text(loi_404.text(terminal_pen(), request.path, found, TEXT_PATHS))
        else:
            targets = [loi_404.game_word(request.path)] + [
                loi_404.game_word(item["url"]) for item in ([found["best"]] if found["best"] else []) + found["items"]
            ]
            response = Response(render_template(
                "loi_404.html", lost=loi_404.shown_path(request.path), best=found["best"], items=found["items"],
                words=loi_404.search_words(request.path), targets=list(dict.fromkeys(targets))[:4],
            ), content_type="text/html; charset=utf-8")
        response.status_code = 404
        # Cùng một địa chỉ mà curl nhận chữ, trình duyệt nhận HTML. Không lưu ở đâu cả, kể cả file tĩnh không có.
        response.headers["Cache-Control"] = "no-store"
        if not (request.path == "/" or request.path.startswith(TEXT_PATHS)):
            response.headers.add("Vary", "User-Agent")
        return response
    except Exception:
        return handle_http_error(error)


@app.url_defaults
def add_static_version(endpoint, values):
    # Thêm ?v=<giờ sửa file> để Cloudflare và trình duyệt lấy file mới ngay sau khi cập nhật.
    if endpoint == "static" and "filename" in values:
        try:
            values["v"] = int(Path(app.static_folder, values["filename"]).stat().st_mtime)
        except OSError:
            pass


STATIC_IMMUTABLE = "public, max-age=31536000, immutable"


@app.after_request
def cache_versioned_static(response):
    """File tĩnh gọi kèm ?v=<giờ sửa file> không bao giờ đổi nội dung dưới cùng một địa chỉ (sửa file thì v đổi),
    nên trình duyệt và Cloudflare giữ một năm, không phải hỏi lại Mac Mini. Chỉ khi v khớp đúng file đang có."""
    version = request.args.get("v")
    if request.endpoint != "static" or not version or response.status_code not in (200, 304):
        return response
    try:
        current = str(int(Path(app.static_folder, (request.view_args or {}).get("filename", "")).stat().st_mtime))
    except (OSError, ValueError):
        return response
    if version == current:
        response.headers["Cache-Control"] = STATIC_IMMUTABLE
    return response


def page_about():
    """Mô tả ngắn của trang đang xem, lấy từ danh sách Mọi trang, để mỗi trang có thẻ mô tả (meta description) riêng.
    Trang không có trong danh sách thì trả chuỗi rỗng, và base.html dùng mô tả chung."""
    try:
        if request.endpoint == "home":
            return ""  # Trang chủ giữ mô tả chung của cả trang.
        return next((page["about"] for page in all_pages() if page["endpoint"] == request.endpoint), "")
    except Exception:
        return ""


@app.context_processor
def template_helpers():
    return {
        "page_about": page_about,
        "csrf_token": csrf_token,
        "NAME_MAX": NAME_MAX,
        "MESSAGE_MAX": MESSAGE_MAX,
        "NOW_VALUE_MAX": NOW_VALUE_MAX,
        "has_notebook": has_notebook,
        "has_analysis": has_analysis,
        "has_rows": has_rows,
        "birth_year": birth_year,
        # Mã Google đưa để xác nhận bạn là chủ trang. Không phải bí mật, vì nó hiện công khai trong trang.
        "google_verification": os.environ.get("GOOGLE_SITE_VERIFICATION", ""),
        "server_uptime": server_status.uptime_text,
        "chosen_design": chosen_design,
        "corner_links": corner_links,
        "site_directory": site_directory,
        "owner_logged_in": is_admin,
        "shortcut_links": shortcut_links,
        "og_image_url": og_image_url,
        "has_public_files": has_public_files,
        "webring": webring,
        "visit_mark": visit_mark,
        "the_gioi_url": THE_GIOI_URL,
    }


# Mạng xã hội có nút riêng kèm biểu tượng. Chỉ nhận link đúng tên miền của mạng đó.
SOCIAL = {
    "facebook": ("Facebook", ("facebook.com", "fb.com")),
    "github": ("GitHub", ("github.com",)),
    "linkedin": ("LinkedIn", ("linkedin.com",)),
}


def social_of(url):
    """ "github" nếu là link GitHub, ... Không phải mạng nào trong SOCIAL thì trả về chuỗi rỗng."""
    host = (urlsplit(url).hostname or "").lower() if url.startswith("https://") else ""
    for key, (_, domains) in SOCIAL.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return key
    return ""


def shortcut_links():
    """Phím tắt "g" rồi một chữ: nhảy tới trang. Dùng chung cho site.js và bảng phím tắt."""
    return {
        "h": [url_for("home"), "Trang chủ"], "n": [url_for("now"), "Đang diễn ra"], "d": [url_for("reading"), "Đọc tin"],
        "t": [url_for("market_page"), "Thị trường"], "v": [url_for("garden_page"), "Vườn ghi chú"],
        "l": [url_for("library_page"), "Thư viện"], "c": [url_for("cv_page"), "CV"], "s": [url_for("search_page"), "Tìm kiếm"],
        "b": [url_for("guestbook"), "Sổ lưu bút"], "m": [url_for("meeting_page"), "Đặt lịch gặp"],
        "r": [url_for("random_page"), "Đi dạo ngẫu nhiên"], "p": [url_for("phan_tich_page"), "Phân tích"],
    }


def corner_links():
    """Link liên hệ cho nút nhỏ ở góc màn hình. Lấy từ /admin, mục Hồ sơ, phần Liên hệ."""
    try:
        rows = get_db().execute("SELECT label, url FROM contact_links ORDER BY id").fetchall()
    except sqlite3.Error:
        return []
    return [{"label": row["label"], "url": row["url"], "mail": row["url"].startswith("mailto:"),
             "social": social_of(row["url"])} for row in rows]


def has_public_files():
    try:
        return bool(get_db().execute("SELECT 1 FROM library_files WHERE visibility = 'public' LIMIT 1").fetchone())
    except sqlite3.Error:
        return False


def has_rows(table):
    """Trang báo lỗi cũng dùng hàm này, nên cơ sở dữ liệu hỏng thì không được ném lỗi tiếp."""
    try:
        return bool(get_db().execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone())
    except sqlite3.Error:
        return False


def has_notebook():
    """Mục Ghi chép chỉ hiện trên thanh điều hướng khi đã có nội dung."""
    return any(has_rows(table) for table in ("books", "predictions", "questions", "garden_notes"))


def birth_year():
    """Bạn chưa điền thì trang Đời theo tuần ẩn đi."""
    try:
        value = get_setting("birth_year")
    except sqlite3.Error:
        return None
    return int(value) if value else None


@app.template_filter("vn_time")
def vn_time(value):
    return datetime.fromisoformat(value).astimezone(TIMEZONE).strftime("%H:%M, %d/%m/%Y")


@app.template_filter("gio_vn")
def gio_vn(value):
    """Giờ Việt Nam (HH:MM) của một datetime có múi giờ, dùng cho dòng "số lúc..." của các nguồn ngoài."""
    return value.astimezone(TIMEZONE).strftime("%H:%M") if value else ""


@app.template_filter("vn_date")
def vn_date(value):
    return datetime.fromisoformat(value).strftime("%d/%m/%Y")


SPOTIFY_TRACK = re.compile(r"https://open\.spotify\.com/(?:intl-[a-z]{2}(?:-[a-z]{2})?/)?track/([A-Za-z0-9]{22})(?:\?.*)?")


@app.template_filter("spotify_embed")
def spotify_embed(url):
    """Link trình phát chính thức của Spotify cho một bài. Link lạ thì trả về chuỗi rỗng, nút không hiện."""
    match = SPOTIFY_TRACK.fullmatch(url or "")
    return f"https://open.spotify.com/embed/track/{match.group(1)}?theme=0" if match else ""


@app.template_filter("time_ago")
def time_ago(value):
    """Ví dụ "12 phút trước". Dùng cho bài vừa nghe."""
    seconds = (datetime.now(timezone.utc) - datetime.fromisoformat(value)).total_seconds()
    if seconds < 60:
        return "vừa xong"
    if seconds < 3600:
        return f"{int(seconds // 60)} phút trước"
    if seconds < 86400:
        return f"{int(seconds // 3600)} giờ trước"
    return f"{int(seconds // 86400)} ngày trước"


# --- Dùng chung: Đang làm gì, ngày hôm nay, tin đã đọc, link ---


def load_now_fields():
    rows = {row["key"]: row for row in get_db().execute("SELECT * FROM now_fields")}
    fields = [
        {"key": key, "label": label, "value": rows[key]["value"]}
        for key, label in NOW_FIELDS.items()
    ]
    updated = [rows[key]["updated_at"] for key in NOW_FIELDS if rows[key]["updated_at"]]
    return fields, max(updated) if updated else None


def days_online_text(today):
    days = (today - SITE_LAUNCH).days
    return f"{days} ngày" if days > 0 else "hôm nay"


def latest(db, table, count):
    return db.execute(
        f"SELECT * FROM {table} ORDER BY created_at DESC, id DESC LIMIT ?", (count,)
    ).fetchall()


def pick_varied_news(items, count):
    """Lấy tin đầu danh sách, mỗi nguồn một tin. Thiếu thì lấy thêm tin còn lại theo thứ tự."""
    sources = set()
    varied = []
    for item in items:
        if item.get("source") not in sources:
            sources.add(item.get("source"))
            varied.append(item)
        if len(varied) == count:
            return varied
    return varied + [item for item in items if item not in varied][: count - len(varied)]


# Tài khoản và danh sách công khai chủ trang điền ở /admin/ho-so, lưu trong bảng settings.
APP_ACCOUNTS = {"duolingo": "duolingo_username", "youtube": "youtube_playlist"}


def load_now_history(db, current_fields=None):
    """Nhật ký các lần cập nhật trang Đang diễn ra. Nếu truyền current_fields thì ẩn bản trùng với hiện tại."""
    rows = [dict(row) for row in db.execute("SELECT * FROM now_log ORDER BY created_at DESC, id DESC")]
    if current_fields and rows:
        current = tuple(next((f["value"] for f in current_fields if f["key"] == key), "")
                        for key in ("listening", "reading", "working_on"))
        first = (rows[0]["listening"], rows[0]["reading"], rows[0]["working_on"])
        if first == current:
            rows = rows[1:]
    return rows


def save_now_fields(db, values, stamp):
    """Cập nhật các ô Đang diễn ra và ghi lại vào nhật ký nếu có thay đổi."""
    old_rows = {row["key"]: row for row in db.execute("SELECT * FROM now_fields")}
    old_tuple = tuple(old_rows.get(key, {"value": ""})["value"] for key in ("listening", "reading", "working_on"))
    new_tuple = tuple(values.get(key, "") for key in ("listening", "reading", "working_on"))
    for key, value in values.items():
        db.execute("UPDATE now_fields SET value = ?, updated_at = ? WHERE key = ?", (value, stamp, key))
    if any(old_tuple) and old_tuple != new_tuple:
        has_log = db.execute("SELECT 1 FROM now_log LIMIT 1").fetchone()
        if not has_log:
            old_times = [old_rows[k]["updated_at"] for k in old_rows if old_rows[k]["updated_at"]]
            old_stamp = max(old_times) if old_times else stamp
            db.execute(
                "INSERT INTO now_log (listening, reading, working_on, created_at) VALUES (?, ?, ?, ?)",
                (*old_tuple, old_stamp),
            )
    if any(new_tuple):
        last = db.execute("SELECT listening, reading, working_on FROM now_log ORDER BY id DESC LIMIT 1").fetchone()
        if not last or (last["listening"], last["reading"], last["working_on"]) != new_tuple:
            db.execute(
                "INSERT INTO now_log (listening, reading, working_on, created_at) VALUES (?, ?, ?, ?)",
                (*new_tuple, stamp),
            )
            db.execute(
                "DELETE FROM now_log WHERE id NOT IN (SELECT id FROM now_log ORDER BY id DESC LIMIT ?)",
                (NOW_LOG_MAX,),
            )


def link_text(url):
    """Địa chỉ để hiện cho dễ đọc, bỏ phần đầu như https://."""
    return re.sub(r"^(https?://(www\.)?|mailto:)", "", url, flags=re.IGNORECASE).rstrip("/")


def parse_iso_time(value):
    """Đổi chuỗi ISO 8601 thành giờ có múi giờ. Sai định dạng thì trả về None."""
    if not isinstance(value, str) or not value or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def safe_web_link(value):
    """Chỉ nhận địa chỉ http và https có tên máy chủ. Không đạt thì trả về chuỗi rỗng."""
    if not isinstance(value, str) or not value or len(value) > READING_LINK_MAX:
        return ""
    if any(char.isspace() or unicodedata.category(char) == "Cc" for char in value):
        return ""
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            return ""
    except ValueError:
        return ""
    return value


def clean_reading_item(raw):
    """Kiểm tra một tin. Trả về None nếu tin hỏng, để bỏ riêng tin đó chứ không hỏng cả trang."""
    if not isinstance(raw, dict):
        return None
    texts = {}
    for key, limit in (
        ("title", READING_TITLE_MAX),
        ("source", READING_SOURCE_MAX),
        ("topic", READING_TOPIC_MAX),
        ("snippet", READING_SNIPPET_MAX),
    ):
        value = raw.get(key)
        if not isinstance(value, str):
            return None
        texts[key] = clean_line(value)
        if len(texts[key]) > limit:
            return None
    date = parse_iso_time(raw.get("date"))
    link = safe_web_link(raw.get("link"))
    if not texts["title"] or date is None or not link:
        return None
    thumb = raw.get("thumb")
    return {
        **texts,
        "date": date.isoformat(),
        "sort_key": date,
        "link": link,
        "priority": raw.get("priority") is True,
        # Tên ảnh sai dạng thì bỏ riêng ảnh, tin vẫn hiện.
        "thumb": thumb if isinstance(thumb, str) and READING_THUMB_NAME.fullmatch(thumb) else "",
    }


def read_reading_file(path, size):
    """Đọc và kiểm tra file. Thiếu, rỗng hay hỏng đều coi như chưa có tin."""
    empty = ([], None)
    if size > READING_FILE_MAX:
        return empty
    try:
        with open(path, "rb") as source:
            data = json.loads(source.read(READING_FILE_MAX + 1))
    except (OSError, ValueError, RecursionError):
        return empty
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return empty
    items = [item for item in map(clean_reading_item, data["items"]) if item]
    # Nguồn ưu tiên lên trước, trong từng nhóm thì tin mới nhất lên trước.
    items.sort(key=lambda item: (item["priority"], item["sort_key"]), reverse=True)
    generated_at = parse_iso_time(data.get("generated_at"))
    return items[:READING_ITEMS_MAX], generated_at.isoformat() if generated_at else None


# Kết quả đọc gần nhất. Chỉ đọc lại khi file đổi, nhận biết bằng giờ sửa và kích thước.
_reading_cache = (None, ([], None))


def load_reading():
    global _reading_cache
    path = PUBLIC_READING_PATH
    try:
        info = path.stat()
    except OSError:
        return [], None
    stamp = (str(path), info.st_mtime_ns, info.st_size)
    cached_stamp, cached_value = _reading_cache
    if stamp == cached_stamp:
        return cached_value
    value = read_reading_file(path, info.st_size)
    _reading_cache = (stamp, value)
    return value


# --- Dùng chung: dự đoán, tủ sách, trang đã gỡ ---


def load_predictions(db):
    rows = db.execute(
        "SELECT * FROM predictions ORDER BY outcome IS NOT NULL, due_on, id"
    ).fetchall()
    today = datetime.now(TIMEZONE).date().isoformat()
    open_items = [{**row, "overdue": row["due_on"] < today} for row in map(dict, rows) if row["outcome"] is None]
    done = sorted((dict(row) for row in rows if row["outcome"] is not None),
                  key=lambda row: row["resolved_at"] or "", reverse=True)
    score = None
    if done:
        hits = sum(row["outcome"] for row in done)
        # Điểm Brier: càng gần 0 càng tốt. Luôn đoán 50% thì được 0,25.
        brier = sum((row["confidence"] / 100 - row["outcome"]) ** 2 for row in done) / len(done)
        score = {"count": len(done), "hits": hits, "brier": market.vn_number(brier)}
    return open_items, done, score


def load_books(db):
    # Sách có điểm khuyên đọc đứng trước, điểm cao lên đầu. Sách chưa chấm điểm xếp sau.
    rows = db.execute(
        "SELECT * FROM books ORDER BY score IS NULL, score DESC, favorite DESC, created_at DESC, id DESC"
    ).fetchall()
    return [row for row in rows if row["status"] == "reading"], [row for row in rows if row["status"] == "read"]


# Tính năng đã bỏ ngày 19/11/2026 (Khuyên đọc, Học được, Câu hay Kindle, Máy tính tài chính, Hàng xóm): link cũ
# chuyển hẳn (301) sang trang gần nhất thay vì báo lỗi. Dữ liệu cũ vẫn nằm trong cơ sở dữ liệu, không hiện ra nữa.
REMOVED_PAGES = {"/khuyen-doc": "notebook", "/hoc-duoc": "notebook", "/trich-dan": "books_page",
                 "/trich-dan/ngau-nhien": "books_page", "/trich-dan/<int:quote_id>": "books_page",
                 "/may-tinh": "market_page", "/hang-xom": "home"}


def removed_page(target, **_):
    return redirect(url_for(target), 301)


for removed_path, removed_target in REMOVED_PAGES.items():
    app.add_url_rule(removed_path, "da_bo_" + removed_path.strip("/").replace("/", "_").replace("<int:", "").replace(">", ""),
                     removed_page, defaults={"target": removed_target})


# --- Dùng chung: nguồn tin mình đọc ---


# Kết quả đọc danh sách nguồn gần nhất. Chân trang cần nó ở mọi trang, nên chỉ đọc lại khi file đổi.
_feeds_cache = (None, [])


def load_feeds():
    """Danh sách nguồn, đọc lại chỉ khi file đổi (giờ sửa, kích thước). Trả về bản chép, người gọi sửa thoải mái."""
    global _feeds_cache
    path = PUBLIC_READING_PATH.parent / FEEDS_FILE
    try:
        info = path.stat()
    except OSError:
        return []
    stamp = (str(path), info.st_mtime_ns, info.st_size)
    if _feeds_cache[0] != stamp:
        _feeds_cache = (stamp, read_feeds(path, info.st_size))
    return [dict(feed) for feed in _feeds_cache[1]]


def read_feeds(path, size):
    """Đọc danh sách nguồn. Thiếu file, file hỏng hay mục sai dạng thì bỏ qua, không làm hỏng trang."""
    try:
        if size > FEEDS_FILE_MAX:
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return []
    raw = data.get("feeds") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    feeds = []
    for item in raw[:FEEDS_MAX]:
        if not isinstance(item, dict):
            continue
        title, topic = item.get("title"), item.get("topic")
        url = safe_web_link(item.get("url"))
        if not isinstance(title, str) or not isinstance(topic, str) or not url:
            continue
        title, topic = clean_line(title), clean_line(topic)
        if not title or len(title) > READING_SOURCE_MAX or len(topic) > READING_TOPIC_MAX:
            continue
        feeds.append({
            "title": title,
            "topic": topic,
            "url": url,
            "site_url": safe_web_link(item.get("site_url")),
            "priority": item.get("priority") is True,
        })
    return feeds


# --- Dùng chung: bài phân tích (phan_tich.py), ngày và thứ của bài, chữ cho cửa sổ dòng lệnh ---


def public_posts():
    """phan_tich.listed() tính một lần cho mỗi lượt xem. Thanh điều hướng, chân trang và Nhật ký máy đều cần nó,
    mà mỗi lần tính phải xem lại từng file bài và thư mục ảnh."""
    if "public_posts" not in g:
        g.public_posts = phan_tich.listed()
    return g.public_posts


def has_analysis():
    return bool(public_posts())


WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December")


@app.template_filter("ngay_bai")
def analysis_date(day, lang="vi"):
    if lang == "en":
        return f"{WEEKDAYS_EN[day.weekday()]}, {day.day} {MONTHS_EN[day.month - 1]} {day.year}"
    return f"{WEEKDAYS[day.weekday()]}, {day.strftime('%d/%m/%Y')}"


@app.template_filter("thu")
def weekday_name(day, short=False):
    return (WEEKDAYS_SHORT if short else WEEKDAYS)[day.weekday()]


def terminal_text(text):
    return Response(text, content_type="text/plain; charset=utf-8")


def terminal_pen():
    return ban_chu.Pen(request.headers.get("User-Agent", ""))


@app.template_global()
def the_so_lieu_links(post):
    """Link ảnh số liệu cho trang bài: nút tải về và og:image (khổ ngang, nền tối). Thiếu Pillow thì None."""
    if not the_so_lieu.available():
        return None
    version = the_so_lieu.version(post)

    def link(kieu, giao_dien="toi"):
        extra = {"giao-dien": giao_dien} if giao_dien != "toi" else {}
        return url_for("phan_tich_the", slug=post["slug"], kieu=kieu, v=version, **extra)

    ui = the_so_lieu.UI.get(post.get("lang"), the_so_lieu.UI["vi"])
    sizes = {kieu: "×".join(map(str, size)) for kieu, size in the_so_lieu.KIEU.items()}
    return {
        "ui": ui, "og": SITE_URL + link("ngang"), "og_size": the_so_lieu.KIEU["ngang"],
        "main": [{"href": link(kieu), "file": f"{post['slug']}-{kieu}.png", "label": ui[kieu], "size": sizes[kieu]}
                 for kieu in ("doc", "ngang")],
        "light": [{"href": link(kieu, "sang"), "file": f"{post['slug']}-{kieu}-sang.png", "label": ui[f"{kieu}_short"],
                   "size": sizes[kieu]} for kieu in ("doc", "ngang")],
    }


def has_glossary():
    entries = phan_tich.glossary()
    return bool(entries["vi"] or entries["en"])


# --- Dùng chung: danh mục mọi trang, mã chứng khoán theo dõi, lịch sự kiện ---


def all_pages():
    """Danh sách cho trang Mọi trang. Trang nào chưa có nội dung thì chưa hiện.
    Chân trang và ảnh xem trước đều cần danh sách này, nên mỗi lượt xem chỉ dựng một lần."""
    if "all_pages" not in g:
        g.all_pages = build_all_pages()
    return g.all_pages


def build_all_pages():
    pages = [
        ("home", "Trang chủ", "Mình là ai, và cửa sổ dòng lệnh gõ được.", True),
        ("now", "Đang diễn ra", "Mình đang nghe, đọc và làm gì lúc này.", True),
        ("reading", "Đọc tin", "Tin mình theo dõi, cập nhật khoảng 30 phút một lần.", True),
        ("phan_tich_page", "Phân tích", "Bài phân tích vĩ mô và chứng khoán hằng tuần.", has_analysis()),
        ("glossary_page", "Thuật ngữ", "Khái niệm kinh tế, tài chính gom từ các bài phân tích, có ví dụ.", has_glossary()),
        ("market_page", "Thị trường", "VN30, giá vàng, tỷ giá Vietcombank và tiền điện tử.", True),
        ("market_history_page", "Thị trường theo ngày", "Khối ngoại, độ rộng và nhóm ngành qua 20 hay 60 phiên đã lưu.",
         has_rows(lich_su_view.TABLE)),
        ("stock_screen", "Bộ lọc cổ phiếu", "Lọc mọi mã theo P/E, P/B, ROE, cổ tức và vốn hoá.", True),
        ("macro_page", "Bảng vĩ mô", "Tỷ giá trung tâm, lãi suất Mỹ, dầu, vàng, mỗi số có ngày và nguồn.", True),
        ("mo_hinh_page", "Phòng mô hình", "Ngang giá lãi suất, lãi suất thực, định giá trái phiếu, chạy bằng số thật.", True),
        ("asean_page", "Việt Nam và ASEAN", "Tăng trưởng, lạm phát, nợ công, FDI của Việt Nam đặt cạnh các nước láng giềng.", True),
        ("lich_page", "Lịch sự kiện", "Cổ tức, đại hội cổ đông của các mã mình theo dõi, Fed họp, ngày công bố CPI.", True),
        ("phan_ung_page", "Thị trường phản ứng với sự kiện", "VN-Index quanh các lần Fed họp và Việt Nam công bố CPI.", True),
        ("ve_re_page", "Vé máy bay rẻ", "Vé rẻ nhất từ Hà Nội, TP.HCM, Đà Nẵng đi trong nước và nước ngoài, có lịch giá theo ngày.",
         ve_re.available()),
        ("choi_page", "Góc trò chơi", "Sàn ảo giá thật, đoán chữ kinh tế, đoán VN-Index, đánh bại thị trường, làm Thống đốc, gõ phím, Tết.", True),
        ("tham_khao_page", "Tài liệu tham khảo", "Dán DOI, ISBN, link hay tên sách, ra trích dẫn Harvard, APA, MLA, Chicago, "
         "IEEE; xuất Word, BibTeX.", True),
        ("on_thi_page", "Góc ôn thi", "Lộ trình ôn IELTS 4 tuần và sơ đồ kiến thức CFA Level I, tiến độ lưu trên máy bạn.", True),
        ("tim_ve_page", "Tìm chuyến bay", "Mọi chuyến một chiều của một ngày trên Google Flights, giá đã gồm thuế phí, và nơi bán.",
         google_ve.enabled()),
        ("lich_am_page", "Lịch âm", "Ngày âm, Can Chi, 24 tiết khí, ngày lễ và đếm ngược tới Tết, tính theo giờ Việt Nam.",
         True),
        ("bau_troi_page", "Bầu trời Sài Gòn", "Máy bay quanh Tân Sơn Nhất lúc này, bão gần Việt Nam, giờ thấy trạm vũ trụ ISS, "
         "ảnh Trái Đất từ vũ trụ.", True),
        ("sources_page", "Nguồn tin", "Các trang mình theo dõi, tải được file OPML.", bool(load_feeds())),
        ("places_page", "Nơi mình đã đến", "Bản đồ các tỉnh thành, các nước mình từng ghé, chỉ ghi năm.", has_places()),
        ("visitor_map", "Khách ghé thăm", "Bản đồ khách ghé trang trong 24 giờ và 7 ngày qua, gộp theo thành phố.", True),
        ("notebook", "Ghi chép", "Vườn ghi chú, tủ sách, dự đoán, câu hỏi.", has_notebook()),
        ("garden_page", "Vườn ghi chú", "Ghi chú dài, trỏ qua lại nhau, có nhãn độ chín.", has_rows("garden_notes")),
        ("books_page", "Tủ sách", "Sách mình đọc, có điểm khuyên đọc.", has_rows("books")),
        ("predictions_page", "Dự đoán", "Mình đoán trước, bạn đoán cùng, rồi chấm xem ai sát hơn.", has_rows("predictions")),
        ("questions_page", "Câu hỏi", "Những câu mình đang tìm lời giải.", has_rows("questions")),
        ("research_page", "Nghiên cứu", "Bài nghiên cứu mình tham gia.", has_rows("papers")),
        ("library_page", "Thư viện", "Tài liệu mình chia sẻ, tải về được.", has_public_files()),
        ("cv_page", "CV", "Học vấn, kinh nghiệm, nghiên cứu, kỹ năng. In ra giấy được.", has_rows("cv_entries")),
        ("portfolio_page", "Danh mục mô phỏng", "Mua bán thử cổ phiếu, lãi lỗ theo giá thật.", has_rows("paper_trades")),
        ("search_page", "Tìm kiếm", "Tìm trong ghi chú, tủ sách, thư viện, không cần gõ dấu.", True),
        ("meeting_page", "Đặt lịch gặp", "Chọn khung giờ trống để nói chuyện với mình.", True),
        ("uses_page", "Mình dùng gì", "Máy, phần mềm và công cụ hằng ngày.", has_rows("uses_items")),
        ("on_this_day", "Ngày này năm trước", "Những gì mình viết đúng ngày này ở các năm trước.", True),
        ("year_page", "Tổng kết năm", "Một năm của mình qua những con số.", True),
        ("weeks_page", "Đời theo tuần", "Một đời người vẽ thành các ô tuần.", bool(birth_year())),
        ("embed_page", "Thẻ nhúng", "Ảnh VN-Index và bài phân tích mới tự cập nhật, gắn vào README GitHub hay trang khác.",
         True),
        ("guestbook", "Sổ lưu bút", "Để lại lời nhắn công khai.", True),
        ("hop_thu_page", "Hộp thư thời gian", "Viết thư niêm lại, tới ngày hẹn mới mở cho mọi người đọc.", True),
        ("tuong_pixel_page", "Tường pixel", "Tấm tường 48 x 48 ô mọi người cùng tô, mỗi người một ô mỗi phút.", True),
        ("contact", "Liên hệ", "Gửi lời nhắn riêng cho mình.", True),
        ("nhan_bai_page", "Nhận bài qua email", "Mỗi sáng Chủ nhật một thư tóm tắt bài phân tích mới trong tuần.",
         nhan_bai.enabled()),
        ("tro_ly_page", "Hỏi trợ lý AI", "Nhắn với trợ lý AI của mình: hỏi chung, để lại lời nhắn, báo việc gấp.", True),
        ("design_archive", "Lưu trữ giao diện", "Các giao diện trang đã từng dùng.", True),
        ("server_page", "Máy chủ", "Tình trạng chiếc Mac Mini chạy trang này.", True),
        ("diary_page", "Nhật ký máy", "Chiếc Mac Mini tự kể mỗi ngày của nó, lùi về từng ngày được.", True),
        ("privacy", "Quyền riêng tư", "Trang lưu gì về bạn, và không lưu gì.", True),
        ("terms", "Điều khoản sử dụng", "Những điều cần biết khi đọc trang và dùng các công cụ trên trang.", True),
    ]
    return [
        {"url": url_for(endpoint), "path": url_for(endpoint), "name": name, "about": about, "endpoint": endpoint}
        for endpoint, name, about, shown in pages if shown
    ] + [{"url": url_for("feed"), "path": "/feed.xml", "name": "RSS", "about": "Theo dõi Ghi chép bằng app đọc tin.",
          "endpoint": "feed"}]


# Chân trang dạng sơ đồ trang, học từ Apple.com: chia nhóm theo cột, điện thoại thì thu gọn từng nhóm.
DIRECTORY = (
    ("Về mình", ("now", "cv_page", "research_page", "uses_page", "weeks_page", "places_page", "en_home")),
    ("Viết và đọc", ("garden_page", "notebook", "on_thi_page", "tham_khao_page", "books_page",
                     "questions_page", "predictions_page", "on_this_day", "library_page")),
    ("Tài chính", ("phan_tich_page", "market_page", "stock_screen", "macro_page", "lich_page", "portfolio_page", "reading",
                   "sources_page", "ve_re_page")),
    ("Kết nối", ("nhan_bai_page", "guestbook", "choi_page", "hop_thu_page", "tuong_pixel_page", "contact", "meeting_page", "feed")),
    ("Trang này", ("pages_index", "random_page", "search_page", "year_page", "visitor_map", "server_page", "diary_page",
                   "design_archive", "privacy", "terms")),
)
EXTRA_DIRECTORY = {"en_home": ("English", "/en"), "pages_index": ("Mọi trang", "/trang"),
                   "random_page": ("Đi dạo ngẫu nhiên", "/ngau-nhien")}


def site_directory():
    """Các nhóm link cho chân trang. Chỉ có trang đang có nội dung. Tính một lần cho mỗi lượt xem."""
    if "directory" in g:
        return g.directory
    try:
        shown = {page["endpoint"]: page for page in all_pages()}
    except sqlite3.Error:
        shown = {}
    groups = []
    for title, endpoints in DIRECTORY:
        links = []
        for endpoint in endpoints:
            if endpoint in shown:
                links.append({"name": shown[endpoint]["name"], "url": shown[endpoint]["url"]})
            elif endpoint in EXTRA_DIRECTORY:
                name, url = EXTRA_DIRECTORY[endpoint]
                links.append({"name": name, "url": url})
        if links:
            groups.append({"title": title, "links": links})
    g.directory = groups
    return groups


def extra_codes(db):
    """Mã ngoài VN30 cần lấy giá. Dùng được cả trong trang lẫn ở luồng nền (db là kết nối sqlite)."""
    held = [row[0] for row in db.execute("SELECT DISTINCT code FROM paper_trades")]
    return list(dict.fromkeys(held + alerts.stock_codes(db)))


def vn30_codes():
    saved = prices.clean_codes(get_setting("vn30_codes"))
    return saved or list(prices.DEFAULT_VN30)


def followed_codes(db):
    """(mã khách thấy, mọi mã) cho Lịch sự kiện. Khách thấy VN30 và mã trong danh mục mô phỏng (cả hai đã công khai).
    Mã đặt báo giá là việc riêng của bạn: chỉ hiện khi bạn đăng nhập, và trong bản tin sáng gửi riêng cho bạn."""
    vn30 = prices.clean_codes(raw_setting(db, "vn30_codes")) or list(prices.DEFAULT_VN30)
    held = [row[0] for row in db.execute("SELECT DISTINCT code FROM paper_trades")]
    public = list(dict.fromkeys(vn30 + held))
    return public, list(dict.fromkeys(public + alerts.stock_codes(db)))


def calendar_groups(db, today, days, private=False):
    """Sự kiện doanh nghiệp (VNDirect, lấy chung một lần cho mọi mã) và lịch vĩ mô, gom theo ngày.
    Trả về (các ngày, đã lấy được lịch doanh nghiệp chưa)."""
    public, every = followed_codes(db)
    events = lich.corporate(every, today)
    items = lich.entries(events, today, days, set(every if private else public))
    return lich.calendar(items, lich.macro_rows(db, today, today + timedelta(days=days)), today), events is not None


@app.template_global()
def market_history_box():
    """Ô dẫn sang /thi-truong/lich-su dưới mục Khối ngoại ở trang Thị trường. Chưa lưu phiên nào thì None (ẩn ô)."""
    return lich_su_view.latest_info(get_db())


# --- Dùng chung: nơi mình đã đến (noi_da_di.py) ---


def has_places():
    """Trang Nơi mình đã đến chỉ vào sơ đồ trang, /trang, Ctrl+K khi có ít nhất một nơi đang hiện công khai."""
    if "has_places" not in g:
        try:
            g.has_places = noi_da_di.has_public(get_db(), today_vn())
        except sqlite3.Error:
            g.has_places = False
    return g.has_places


# --- Dùng chung: danh mục đầu tư mô phỏng ---


def portfolio_capital():
    value = get_setting("portfolio_capital")
    return int(value) if value.isdigit() else PORTFOLIO_CAPITAL


def load_trades(db):
    return [dict(row) for row in db.execute("SELECT * FROM paper_trades ORDER BY traded_on, id")]


# --- Dùng chung: thứ trong tuần, giờ hẹn, nhắn chủ trang qua Telegram, ảnh xem trước ---

WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
WEEKDAYS_SHORT = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")


def slot_time(value):
    return datetime.fromisoformat(value).replace(tzinfo=TIMEZONE)


def slot_label(row):
    start = slot_time(row["starts_at"])
    end = start + timedelta(minutes=row["minutes"])
    return f"{WEEKDAYS[start.weekday()]} {start:%d/%m}, {start:%H:%M} đến {end:%H:%M}"


def send_owner(text, buttons=None):
    """Nhắn riêng cho bạn qua Telegram, ở luồng nền để khách không phải chờ. Gửi chữ thường, không HTML.
    Tắt xem trước link, để Telegram không tự mở link khách viết trong nội dung.
    buttons: [(chữ trên nút, dữ liệu gửi về)], hiện thành nút bấm ngay dưới tin."""
    if not dich_vu.telegram_client.enabled:
        return
    params = {"chat_id": dich_vu.telegram_client.chat_id, "text": text, "disable_web_page_preview": True}
    if buttons:
        params["reply_markup"] = {"inline_keyboard": [[{"text": label, "callback_data": data} for label, data in buttons]]}

    def work():
        try:
            telegram.call(dich_vu.telegram_client.token, "sendMessage", params)
        except telegram.TelegramError as error:
            logging.getLogger("site.meeting").warning("Không báo được lịch hẹn: %s", error)

    threading.Thread(target=work, daemon=True).start()


def raw_setting(db, key):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else ""


def og_image_url():
    """Ảnh xem trước cho trang đang mở. Trang không có ảnh riêng thì dùng ảnh chung."""
    default = SITE_URL + url_for("static", filename="og.png")
    if not og_image.available() or not request.endpoint:
        return default
    args = request.view_args or {}
    if request.endpoint == "garden_note":
        return f"{SITE_URL}/og/vuon/{args.get('slug')}.png"
    if request.endpoint == "library_item":
        return f"{SITE_URL}/og/thu-vien/{args.get('token')}.png"
    if request.endpoint == "phan_tich_post":
        return f"{SITE_URL}/og/phan-tich/{args.get('slug')}.png"
    if request.endpoint in {page["endpoint"] for page in all_pages()} and request.endpoint != "home":
        return f"{SITE_URL}/og/trang/{request.endpoint}.png"
    return default


# --- Dùng chung: thư viện, webring, giao diện đang chọn ---


def library_row(row):
    kind = library.TYPES[row["ext"]]
    return {**dict(row), "size_text": library.human_size(row["size"]), "label": kind[3], "viewable": kind[2]}


def webring():
    ring = {key: get_setting(f"webring_{key}") for key in ("name", "home", "prev", "next")}
    return ring if ring["name"] and ring["home"] else None


def chosen_design():
    """Giao diện cũ khách đang xem thử, nếu có. Lưu trong cookie phiên, đóng trình duyệt là hết."""
    year = session.get("design")
    return year if year in DESIGNS and Path(app.static_folder, "luu-tru", f"{year}.css").is_file() else None


# --- Dùng chung: link tuyệt đối, trả JSON ---


def absolute_url(endpoint, **values):
    return SITE_URL + url_for(endpoint, **values)


def json_response(payload, status=200):
    return Response(json.dumps(payload, ensure_ascii=False), status=status, content_type="application/json; charset=utf-8")


# --- Dùng chung: quyền quản trị, kiểm tra độ dài, tên khách trong trò chơi, duyệt lịch hẹn ---


def password_tag():
    """Dấu đăng nhập. Đổi mật khẩu trong .env thì mọi phiên cũ tự mất hiệu lực."""
    return hmac.new(SECRET_KEY.encode(), ADMIN_PASSWORD.encode(), hashlib.sha256).hexdigest()


def is_admin():
    if not session.get("admin"):
        return False
    since = session.get("admin_since")
    if not isinstance(since, (int, float)) or not 0 <= time.time() - since < ADMIN_SESSION_MAX:
        return False
    # Bấm Đăng xuất ở một máy là mọi phiên đăng nhập trước đó đều hết hiệu lực, kể cả cookie bị ai chép mất.
    try:
        logged_out = float(get_setting("admin_logout_at") or 0)
    except ValueError:
        logged_out = 0
    if since <= logged_out:
        return False
    return hmac.compare_digest(session["admin"], password_tag())


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not is_admin():
            return redirect(url_for("admin"))
        return view(*args, **kwargs)

    return wrapped


def too_long(*checks):
    return any(len(text) > limit for text, limit in checks)


def game_name():
    """Tên khách đã dùng lần trước (giữ trong phiên), để khỏi gõ lại."""
    return session.get("ten_choi", "")


def remember_name(name):
    name = tro_choi.clean_name(name)
    if name != tro_choi.DEFAULT_NAME:
        session["ten_choi"] = name
    return name


def game_json(data, status=200):
    response = jsonify(data)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def decide_meeting(db, request_id, accept, reply=""):
    """Nhận hoặc từ chối một yêu cầu. Dùng chung cho /admin, lệnh và nút bấm trên Telegram. Trả về câu trả lời."""
    row = db.execute("SELECT * FROM meeting_requests WHERE id = ?", (request_id,)).fetchone()
    if not row:
        return "Không có yêu cầu này."
    if row["status"] != "pending":
        return f"Yêu cầu số {request_id} đã {'nhận' if row['status'] == 'accepted' else 'từ chối'} rồi."
    db.execute("UPDATE meeting_requests SET status = ?, reply = ?, decided_at = ? WHERE id = ?",
               ("accepted" if accept else "declined", reply, utc_now(), request_id))
    when = slot_label(row) if row["starts_at"] else ""
    return f"Đã {'nhận' if accept else 'từ chối'} yêu cầu hẹn số {request_id} ({when}). Khách xem được ở link của họ."


# --- Dùng chung: biểu đồ cột nhỏ ---


def bars(values, width=600, height=120, gap=2):
    """Cột cho biểu đồ SVG. values: danh sách số. Trả về [(x, y, w, h, giá trị)]."""
    if not values:
        return []
    top = max(values) or 1
    step = width / len(values)
    out = []
    for index, value in enumerate(values):
        h = value / top * (height - 4)
        out.append((round(index * step + gap / 2, 1), round(height - h, 1), round(max(step - gap, 1), 1), round(h, 1), value))
    return out


init_db()
dich_vu.market_client = market.from_env()
dich_vu.price_board = prices.from_env(os.environ.get("MARKET_ENABLED", "1") != "0")
dich_vu.telegram_client = telegram.from_env()
# Bảng giá chạy dưới thanh menu (bang_chay.py): /bang-chay.json và bang_chay() cho base.html. Chỉ đọc số đã có.
bang_chay_ticker = bang_chay.init_app(app, lambda: dich_vu.price_board, lambda: dich_vu.market_client, lambda: vn30_codes(), get_db)


# Các trang theo từng khu, mỗi khu một module trong trang/. Nhập sau cùng vì các module này dùng app và các hàm ở trên.
import trang  # noqa: E402

trang.nap_het()
