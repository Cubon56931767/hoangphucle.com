"""Tài liệu tham khảo (/tham-khao): tạo trích dẫn và danh mục tài liệu theo Harvard, APA, MLA, Chicago, IEEE.

- Khách dán DOI, ISBN, đường link hay gõ tên bài, tên sách. Máy chủ tra ở Crossref, Open Library... (tra_nguon.py)
  và trả về CSL-JSON. Không bịa: thiếu trường nào thì trang báo để khách tự điền.
- Danh sách theo dự án lưu trên trình duyệt của khách (localStorage), máy chủ không giữ gì. Định dạng trích dẫn,
  xuất BibTeX, RIS, chữ thường làm ngay trên trình duyệt (static/tham-khao.js).
- Riêng file Word (.docx) dựng ở máy chủ từ các đoạn chữ trình duyệt đã định dạng (/tham-khao/word), không lưu lại.
"""
import io
import json
import logging
import re
import zipfile
from xml.sax.saxutils import escape

from flask import abort, g, render_template, request, send_file

import tra_nguon
from app import app, clean_text, game_json, get_db, take_slot, transaction, utc_now
from trang.latex import nguoi_hien_tai

log = logging.getLogger("site.tham_khao")

LUOT_TRA = ((40, 600), (400, 86400))
LUOT_WORD = ((30, 600), (200, 86400))
MUC_TOI_DA = 500
DOAN_TOI_DA = 60
CHU_TOI_DA = 3000
DU_AN_TOI_DA = 50
NGUON_TOI_DA = 500
NGUON_BYTE = 20 * 1024
THANH_VIEN_TOI_DA = 30
KIEU = {"harvard": "Harvard", "apa": "APA 7", "mla": "MLA 9", "chicago": "Chicago (tác giả, năm)", "ieee": "IEEE"}


@app.get("/tham-khao")
def tham_khao_page():
    nguoi = nguoi_hien_tai()
    if nguoi is not None:
        g.noindex = True
    return render_template("tham_khao.html", kieu=KIEU, nguoi=nguoi)


@app.post("/tham-khao/tra")
def tham_khao_tra():
    text = request.form.get("q", "")
    if not take_slot("tham-khao", LUOT_TRA):
        return game_json({"loi": "Bạn tra hơi nhiều. Nghỉ vài phút rồi thử lại nhé."}, 429)
    try:
        return game_json({"ok": True, **tra_nguon.tra(text)})
    except tra_nguon.LoiTra as error:
        return game_json({"loi": str(error)}, 400)
    except Exception:  # noqa: BLE001 - lỗi lạ thì báo chung, ghi nhật ký để xem sau.
        log.exception("Tra nguồn lỗi")
        return game_json({"loi": "Có lỗi khi tra. Bạn thử lại sau, hoặc nhập tay."}, 500)


# --- Lưu theo tài khoản (dùng chung tài khoản LaTeX Editor, trang/latex.py) ---
# Chủ dự án mời người khác theo tên đăng nhập: quyền "sua" (thêm, sửa, xoá nguồn) hay "xem". Mỗi nguồn một dòng, nên
# hai người cùng thêm một lúc không ghi đè nhau. Trình duyệt hỏi lại danh sách mỗi lúc quay lại trang và nửa phút một lần.


def _can_nguoi():
    nguoi = nguoi_hien_tai()
    if nguoi is None:
        abort(game_json({"loi": "Bạn cần đăng nhập lại."}, 401))
    return nguoi


def _quyen(db, du_an_id, nguoi_id):
    """('chu' | 'sua' | 'xem', dòng dự án) hay (None, None)."""
    row = db.execute("SELECT * FROM tk_du_an WHERE id = ?", (du_an_id,)).fetchone()
    if row is None:
        return None, None
    if row["chu"] == nguoi_id:
        return "chu", row
    tv = db.execute("SELECT quyen FROM tk_thanh_vien WHERE du_an = ? AND nguoi = ?", (du_an_id, nguoi_id)).fetchone()
    return (tv["quyen"], row) if tv else (None, None)


def _can_quyen(db, du_an_id, nguoi_id, can=("chu", "sua")):
    quyen, row = _quyen(db, du_an_id, nguoi_id)
    if quyen is None:
        abort(game_json({"loi": "Không thấy dự án này."}, 404))
    if quyen not in can:
        abort(game_json({"loi": "Bạn chỉ có quyền xem dự án này."}, 403))
    return quyen, row


def _mot_du_an(db, row, quyen):
    nguon = []
    for n in db.execute("SELECT id, du_lieu FROM tk_nguon WHERE du_an = ? ORDER BY id", (row["id"],)):
        try:
            c = json.loads(n["du_lieu"])
        except ValueError:
            continue
        c["_id"] = f"s{n['id']}"
        nguon.append(c)
    chu = db.execute("SELECT ten_dang_nhap, ten_hien FROM latex_nguoi WHERE id = ?", (row["chu"],)).fetchone()
    tv = db.execute("SELECT n.id, n.ten_dang_nhap, n.ten_hien, t.quyen FROM tk_thanh_vien t JOIN latex_nguoi n "
                    "ON n.id = t.nguoi WHERE t.du_an = ? ORDER BY n.ten_dang_nhap", (row["id"],)).fetchall()
    return {"id": str(row["id"]), "ten": row["ten"], "kieu": row["kieu"], "quyen": quyen, "sua": row["sua"],
            "chu": {"ten_dang_nhap": chu["ten_dang_nhap"], "ten_hien": chu["ten_hien"]} if chu else None,
            "thanh_vien": [dict(t) for t in tv], "nguon": nguon}


def _tra_du_an(db, du_an_id, nguoi_id):
    quyen, row = _quyen(db, du_an_id, nguoi_id)
    return game_json({"ok": True, "du_an": _mot_du_an(db, row, quyen)})


@app.get("/tham-khao/api/du-an")
def tham_khao_api_du_an():
    nguoi = _can_nguoi()
    db = get_db()
    rows = db.execute("SELECT d.*, COALESCE(t.quyen, 'chu') AS q FROM tk_du_an d LEFT JOIN tk_thanh_vien t "
                      "ON t.du_an = d.id AND t.nguoi = ? WHERE d.chu = ? OR t.nguoi IS NOT NULL ORDER BY d.id",
                      (nguoi["id"], nguoi["id"])).fetchall()
    return game_json({"ok": True, "du_an": [_mot_du_an(db, r, "chu" if r["chu"] == nguoi["id"] else r["q"]) for r in rows]})


def _ten_kieu():
    ten = clean_text(" ".join(request.form.get("ten", "").split()))[:80] or "Dự án"
    kieu = request.form.get("kieu", "harvard")
    return ten, kieu if kieu in KIEU else "harvard"


@app.post("/tham-khao/api/du-an/tao")
def tham_khao_api_tao():
    nguoi = _can_nguoi()
    ten, kieu = _ten_kieu()
    with transaction() as db:
        if db.execute("SELECT COUNT(*) FROM tk_du_an WHERE chu = ?", (nguoi["id"],)).fetchone()[0] >= DU_AN_TOI_DA:
            return game_json({"loi": f"Mỗi tài khoản tối đa {DU_AN_TOI_DA} dự án."}, 400)
        cur = db.execute("INSERT INTO tk_du_an (chu, ten, kieu, tao, sua) VALUES (?, ?, ?, ?, ?)",
                         (nguoi["id"], ten, kieu, utc_now(), utc_now()))
        return _tra_du_an(db, cur.lastrowid, nguoi["id"])


@app.post("/tham-khao/api/du-an/<int:du_an_id>/sua")
def tham_khao_api_sua(du_an_id):
    nguoi = _can_nguoi()
    with transaction() as db:
        _, row = _can_quyen(db, du_an_id, nguoi["id"])
        ten, kieu = _ten_kieu()
        if "ten" not in request.form:
            ten = row["ten"]
        db.execute("UPDATE tk_du_an SET ten = ?, kieu = ?, sua = ? WHERE id = ?", (ten, kieu, utc_now(), du_an_id))
        return _tra_du_an(db, du_an_id, nguoi["id"])


@app.post("/tham-khao/api/du-an/<int:du_an_id>/xoa")
def tham_khao_api_xoa(du_an_id):
    """Chủ xoá cả dự án. Thành viên bấm xoá thì chỉ rời dự án."""
    nguoi = _can_nguoi()
    with transaction() as db:
        quyen, _ = _can_quyen(db, du_an_id, nguoi["id"], ("chu", "sua", "xem"))
        if quyen == "chu":
            for table, col in (("tk_nguon", "du_an"), ("tk_thanh_vien", "du_an"), ("tk_du_an", "id")):
                db.execute(f"DELETE FROM {table} WHERE {col} = ?", (du_an_id,))
        else:
            db.execute("DELETE FROM tk_thanh_vien WHERE du_an = ? AND nguoi = ?", (du_an_id, nguoi["id"]))
    return game_json({"ok": True})


def _doc_nguon(raw):
    """Một nguồn hay danh sách nguồn (CSL-JSON) gửi lên. Bỏ trường của trang (_id), giữ _nguon, _luu_y."""
    data = json.loads(raw or "null")
    items = data if isinstance(data, list) else [data]
    if not items or len(items) > NGUON_TOI_DA or not all(isinstance(c, dict) and c.get("title") for c in items):
        raise ValueError("sai dạng")
    out = []
    for c in items:
        c = {k: v for k, v in c.items() if k != "_id"}
        text = json.dumps(c, ensure_ascii=False, separators=(",", ":"))
        if len(text.encode()) > NGUON_BYTE:
            raise ValueError("quá lớn")
        out.append(text)
    return out


@app.post("/tham-khao/api/du-an/<int:du_an_id>/nguon/them")
def tham_khao_api_them(du_an_id):
    nguoi = _can_nguoi()
    try:
        items = _doc_nguon(request.form.get("du_lieu"))
    except (ValueError, TypeError):
        return game_json({"loi": "Nguồn gửi lên chưa đúng dạng."}, 400)
    with transaction() as db:
        _can_quyen(db, du_an_id, nguoi["id"])
        dang_co = db.execute("SELECT COUNT(*) FROM tk_nguon WHERE du_an = ?", (du_an_id,)).fetchone()[0]
        if dang_co + len(items) > NGUON_TOI_DA:
            return game_json({"loi": f"Mỗi dự án tối đa {NGUON_TOI_DA} nguồn."}, 400)
        db.executemany("INSERT INTO tk_nguon (du_an, du_lieu, nguoi, tao, sua) VALUES (?, ?, ?, ?, ?)",
                       [(du_an_id, t, nguoi["id"], utc_now(), utc_now()) for t in items])
        db.execute("UPDATE tk_du_an SET sua = ? WHERE id = ?", (utc_now(), du_an_id))
        return _tra_du_an(db, du_an_id, nguoi["id"])


def _ma_nguon(ma):
    if not re.fullmatch(r"s\d{1,12}", ma or ""):
        abort(game_json({"loi": "Không thấy nguồn này."}, 404))
    return int(ma[1:])


@app.post("/tham-khao/api/du-an/<int:du_an_id>/nguon/<ma>/<viec>")
def tham_khao_api_nguon(du_an_id, ma, viec):
    nguoi = _can_nguoi()
    nguon_id = _ma_nguon(ma)
    if viec not in ("sua", "xoa"):
        return game_json({"loi": "Không rõ việc."}, 404)
    with transaction() as db:
        _can_quyen(db, du_an_id, nguoi["id"])
        if viec == "xoa":
            db.execute("DELETE FROM tk_nguon WHERE id = ? AND du_an = ?", (nguon_id, du_an_id))
        else:
            try:
                (text,) = _doc_nguon(request.form.get("du_lieu"))
            except (ValueError, TypeError):
                return game_json({"loi": "Nguồn gửi lên chưa đúng dạng."}, 400)
            db.execute("UPDATE tk_nguon SET du_lieu = ?, sua = ? WHERE id = ? AND du_an = ?",
                       (text, utc_now(), nguon_id, du_an_id))
        db.execute("UPDATE tk_du_an SET sua = ? WHERE id = ?", (utc_now(), du_an_id))
        return _tra_du_an(db, du_an_id, nguoi["id"])


@app.post("/tham-khao/api/du-an/<int:du_an_id>/chia-se")
def tham_khao_api_chia_se(du_an_id):
    """Chủ mời người khác theo tên đăng nhập, hay bỏ một người (bo=1)."""
    nguoi = _can_nguoi()
    ten = request.form.get("ten_dang_nhap", "").strip().lower()[:30]
    quyen = request.form.get("quyen", "sua")
    if quyen not in ("sua", "xem"):
        quyen = "sua"
    if not take_slot("tham-khao-moi", ((60, 3600),)):
        return game_json({"loi": "Bạn mời hơi nhiều. Đợi một lát nhé."}, 429)
    with transaction() as db:
        _can_quyen(db, du_an_id, nguoi["id"], ("chu",))
        ban = db.execute("SELECT id FROM latex_nguoi WHERE ten_dang_nhap = ?", (ten,)).fetchone()
        if ban is None:
            return game_json({"loi": "Không có tài khoản nào tên này. Người đó tạo tài khoản ở LaTeX Editor hay ngay trang này."}, 404)
        if ban["id"] == nguoi["id"]:
            return game_json({"loi": "Đây là tài khoản của bạn."}, 400)
        if request.form.get("bo"):
            db.execute("DELETE FROM tk_thanh_vien WHERE du_an = ? AND nguoi = ?", (du_an_id, ban["id"]))
        else:
            if db.execute("SELECT COUNT(*) FROM tk_thanh_vien WHERE du_an = ?", (du_an_id,)).fetchone()[0] >= THANH_VIEN_TOI_DA:
                return game_json({"loi": f"Mỗi dự án tối đa {THANH_VIEN_TOI_DA} người cùng làm."}, 400)
            db.execute("INSERT INTO tk_thanh_vien (du_an, nguoi, quyen) VALUES (?, ?, ?) "
                       "ON CONFLICT (du_an, nguoi) DO UPDATE SET quyen = excluded.quyen", (du_an_id, ban["id"], quyen))
        return _tra_du_an(db, du_an_id, nguoi["id"])


# --- File Word ---


@app.before_request
def tham_khao_cho_gui_dai():
    """Mức chung chỉ nhận 16 KB. File Word vài trăm tài liệu, hay một nguồn (tới 20 KB) gửi lên dự án, dài hơn thế."""
    if request.method == "POST" and (request.path == "/tham-khao/word" or request.path.startswith("/tham-khao/api/")):
        request.max_content_length = 1024 * 1024

_KHONG_HOP_LE_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def _run(text, nghieng):
    text = escape(_KHONG_HOP_LE_XML.sub("", text))
    props = "<w:rPr><w:i/></w:rPr>" if nghieng else ""
    return f'<w:r>{props}<w:t xml:space="preserve">{text}</w:t></w:r>'


def doc_muc(raw):
    """Kiểm tra dữ liệu gửi lên: {'tieu_de': str, 'treo': bool, 'muc': [[[chữ, nghiêng], ...], ...]}."""
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("muc"), list):
        raise ValueError("thiếu danh sách")
    title = str(data.get("tieu_de") or "Reference list")[:200]
    entries = []
    for item in data["muc"][:MUC_TOI_DA]:
        if not isinstance(item, list):
            raise ValueError("mục sai dạng")
        runs = []
        for seg in item[:DOAN_TOI_DA]:
            if not (isinstance(seg, list) and len(seg) == 2 and isinstance(seg[0], str)):
                raise ValueError("đoạn sai dạng")
            runs.append((seg[0][:CHU_TOI_DA], bool(seg[1])))
        if runs:
            entries.append(runs)
    return title, bool(data.get("treo", True)), entries


def tao_docx(title, entries, treo=True):
    """File .docx tối giản: một tiêu đề và mỗi tài liệu một đoạn, thụt dòng treo 1,27 cm, giãn dòng 1,5."""
    indent = '<w:ind w:left="720" w:hanging="720"/>' if treo else ""
    paras = [f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>{_run(title, False)}</w:p>']
    for runs in entries:
        paras.append(f'<w:p><w:pPr><w:spacing w:after="160" w:line="360" w:lineRule="auto"/>{indent}</w:pPr>'
                     + "".join(_run(t, i) for t, i in runs) + "</w:p>")
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {ns}><w:body>{"".join(paras)}'
                '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" '
                'w:left="1440" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>')
    styles = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {ns}><w:docDefaults><w:rPrDefault><w:rPr>'
              '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman" '
              'w:eastAsia="Times New Roman"/><w:sz w:val="24"/><w:szCs w:val="24"/><w:lang w:val="en-GB"/></w:rPr>'
              '</w:rPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
              '<w:name w:val="Normal"/></w:style><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
              '<w:basedOn w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="240"/>'
              '<w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr></w:style>'
              '</w:styles>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/word/document.xml" '
             'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
             '<Override PartName="/word/styles.xml" '
             'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/></Relationships>')
    doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                'styles" Target="styles.xml"/></Relationships>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", styles)
        z.writestr("word/_rels/document.xml.rels", doc_rels)
    out.seek(0)
    return out


@app.post("/tham-khao/word")
def tham_khao_word():
    if not take_slot("tham-khao-word", LUOT_WORD):
        return render_template("error.html", code=429, message="Bạn tải hơi nhiều. Nghỉ vài phút rồi thử lại nhé."), 429
    try:
        title, treo, entries = doc_muc(request.form.get("du_lieu", ""))
    except (ValueError, TypeError):
        return render_template("error.html", code=400, message="Danh sách gửi lên chưa đúng dạng."), 400
    ten = re.sub(r"[^a-z0-9-]+", "-", (request.form.get("ten") or "tai-lieu-tham-khao").lower()).strip("-")[:60]
    return send_file(tao_docx(title, entries, treo), as_attachment=True, download_name=f"{ten or 'tai-lieu'}.docx",
                     mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
