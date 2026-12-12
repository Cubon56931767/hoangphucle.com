"""Dịch LaTeX ra PDF cho LaTeX Editor (trang/latex.py), an toàn trên Mac Mini.

Ai có tài khoản cũng gửi được mã LaTeX tới đây, nên mỗi lần dịch bị khoá chặt:
- Chạy trong vùng cách ly của macOS (sandbox-exec): không có mạng, không ghi được ra ngoài thư mục dịch của dự án,
  không đọc được thư mục nhà (nơi có .env, dữ liệu trang), trừ thư mục dịch và bộ TeX. Trên Linux dùng bwrap nếu có.
  Không có cách ly thì không dịch, trừ khi .env ghi TEX_KHONG_CACH_LY=1 (chỉ để thử trên máy riêng).
- Lệnh shell trong LaTeX (\\write18) luôn tắt; openin_any=p và openout_any=p chặn đọc, ghi đường dẫn tuyệt đối.
- LuaLaTeX tắt mặc định (bật lại bằng TEX_CHO_LUA=1 trong .env): mã Lua trong tài liệu vẫn gọi được lfs.link, io.open
  dù đã tắt shell escape, tức là tạo được liên kết tượng trưng hay liên kết cứng trỏ ra ngoài thư mục dịch.
- Trước và sau mỗi lần dịch, mọi liên kết tượng trưng và file có liên kết cứng trong thư mục dịch bị xoá (don_lien_ket),
  để phần chạy ngoài vùng cách ly (trang web) không bao giờ đọc hay ghi xuyên qua chúng.
- latexmk chạy với -norc: không đọc file cấu hình latexmkrc (file đó là mã Perl, ai gửi cũng chạy được).
- Môi trường sạch: không truyền biến nào của trang (khoá, mật khẩu trong .env) sang tiến trình dịch.
- Giới hạn thời gian (TEX_GIAY, mặc định 60 giây), CPU, cỡ file ghi ra. Quá giờ thì giết cả nhóm tiến trình.

Bộ dịch: TeX Live (TinyTeX hay MacTeX, dùng latexmk với pdfLaTeX, XeLaTeX, LuaLaTeX) hoặc Tectonic.
TEX_TRINH=auto (mặc định) chọn latexmk nếu có, không thì tectonic.

Phần còn lại của file đọc kết quả: nhật ký dịch ra danh sách lỗi có gợi ý tiếng Việt, và file SyncTeX để nhảy qua lại
giữa dòng mã và vị trí trên PDF.
"""
import gzip
import os
import posixpath
import re
import resource
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

TRINH_BIEN = {"pdflatex": "pdfLaTeX", "xelatex": "XeLaTeX", "lualatex": "LuaLaTeX"}
GIAY_MAC_DINH = 60
GHI_TOI_DA = 200 * 1024 * 1024
PDF_TOI_DA = 60 * 1024 * 1024
LOG_TOI_DA = 2 * 1024 * 1024
# Nơi các bộ TeX hay nằm trên Mac (TinyTeX, MacTeX) và Linux. PATH của dịch vụ launchd rất ngắn nên phải tự tìm.
THU_MUC_TEX = (
    "~/Library/TinyTeX/bin/universal-darwin", "~/Library/TinyTeX/bin/x86_64-darwin", "~/.TinyTeX/bin/x86_64-linux",
    "/Library/TeX/texbin", "/usr/local/texlive/2026/bin/universal-darwin", "/usr/local/bin", "/opt/homebrew/bin",
    "~/bin", "~/.local/bin", "/usr/bin",
)


class LoiDich(Exception):
    """Lý do không dịch được, bằng tiếng Việt, hiện cho người dùng."""


def _tim(ten, environ=None):
    environ = os.environ if environ is None else environ
    rieng = environ.get("TEX_BIN", "").strip()
    cho = [rieng] if rieng else []
    cho += [os.path.expanduser(p) for p in THU_MUC_TEX]
    for thu_muc in cho:
        duong = Path(thu_muc) / ten
        if duong.is_file() and os.access(duong, os.X_OK):
            return str(duong)
    return shutil.which(ten)


def trinh_dang_co(environ=None):
    """("latexmk", đường dẫn) hay ("tectonic", đường dẫn) hay (None, None)."""
    environ = os.environ if environ is None else environ
    muon = environ.get("TEX_TRINH", "auto").strip().lower() or "auto"
    for ten in (("latexmk", "tectonic") if muon == "auto" else (muon,)):
        duong = _tim(ten, environ)
        if duong:
            return ten, duong
    return None, None


def so_giay(environ=None):
    environ = os.environ if environ is None else environ
    try:
        return max(5, min(600, int(environ.get("TEX_GIAY", GIAY_MAC_DINH))))
    except ValueError:
        return GIAY_MAC_DINH


# --- Cách ly ---


def _sbpl_chuoi(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def ho_so_macos(thu_muc_dich, goc_tex, nha, cho_mang=False):
    """Hồ sơ sandbox-exec. Luật sau thắng luật trước, nên chặn rộng trước rồi mở hẹp sau."""
    thu_muc_dich = os.path.realpath(thu_muc_dich)
    doc_them = [os.path.realpath(p) for p in goc_tex]
    dong = [
        "(version 1)",
        "(allow default)",
        "(deny network*)" if not cho_mang else "",
        # Không ghi gì ngoài thư mục dịch (và thiết bị rỗng, thư mục tạm riêng của tiến trình).
        "(deny file-write*)",
        f"(allow file-write* (subpath {_sbpl_chuoi(thu_muc_dich)}) (literal \"/dev/null\") (literal \"/dev/tty\")"
        " (subpath \"/private/var/folders\"))",
        # Không đọc thư mục nhà (.env, dữ liệu trang, khoá SSH) và thư mục /Users nói chung.
        f"(deny file-read* (subpath \"/Users\") (subpath {_sbpl_chuoi(os.path.realpath(nha))})"
        " (subpath \"/private/etc/ssh\") (subpath \"/Volumes\"))",
        # ... trừ thư mục dịch và bộ TeX (TinyTeX nằm trong ~/Library, bộ nhớ đệm của Tectonic cũng vậy).
        "(allow file-read* " + " ".join(f"(subpath {_sbpl_chuoi(p)})" for p in [thu_muc_dich, *doc_them]) + ")",
        # Đọc thuộc tính các thư mục cha để kpathsea, perl tìm đường được (chỉ thuộc tính, không đọc nội dung).
        "(allow file-read-metadata)",
    ]
    return "\n".join(d for d in dong if d)


def _goc_tex(duong_trinh):
    """Thư mục gốc của bộ TeX (đọc được trong vùng cách ly)."""
    that = Path(os.path.realpath(duong_trinh))
    goc = [str(that.parent.parent.parent)]  # .../TinyTeX/bin/<arch>/latexmk -> .../TinyTeX
    for p in ("~/Library/TinyTeX", "~/.TinyTeX", "~/Library/Caches/Tectonic", "~/.cache/Tectonic",
              "~/Library/Application Support/Tectonic", "/Library/TeX", "/usr/local/texlive"):
        p = os.path.expanduser(p)
        if os.path.exists(p):
            goc.append(p)
    return goc


def lenh_cach_ly(lenh, thu_muc_dich, duong_trinh, environ=None):
    """Bọc lệnh trong vùng cách ly của hệ điều hành. Không có cách nào thì báo lỗi (trừ khi .env cho phép)."""
    environ = os.environ if environ is None else environ
    cho_mang = environ.get("TEX_CHO_MANG", "") == "1"
    if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").exists():
        ho_so = ho_so_macos(thu_muc_dich, _goc_tex(duong_trinh), os.path.expanduser("~"), cho_mang)
        return ["/usr/bin/sandbox-exec", "-p", ho_so, *lenh]
    bwrap = shutil.which("bwrap")
    if bwrap and environ.get("TEX_KHONG_BWRAP", "") != "1":
        that = os.path.realpath(thu_muc_dich)
        cac_goc = [g for g in _goc_tex(duong_trinh) if os.path.exists(g)]
        bo = [bwrap, "--die-with-parent", "--new-session", "--unshare-all", "--proc", "/proc", "--dev", "/dev",
              "--tmpfs", "/tmp"]
        if cho_mang:
            bo.append("--share-net")
        for p in ("/usr", "/bin", "/lib", "/lib64", "/etc/alternatives", "/etc/texmf", "/var/lib/texmf",
                  "/etc/fonts", *cac_goc):
            if os.path.exists(p):
                bo += ["--ro-bind", p, p]
        bo += ["--bind", that, that, "--chdir", that]
        return [*bo, *lenh]
    if environ.get("TEX_KHONG_CACH_LY", "") == "1":
        return lenh
    raise LoiDich("Máy chủ chưa có vùng cách ly để dịch an toàn, nên tạm chưa dịch được.")


def _gioi_han(giay):
    def dat():
        os.setsid()
        for loai, muc in ((resource.RLIMIT_CPU, giay + 5), (resource.RLIMIT_FSIZE, GHI_TOI_DA),
                          (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 512)):
            try:
                resource.setrlimit(loai, (muc, muc))
            except (ValueError, OSError):
                pass
    return dat


def moi_truong_sach(thu_muc_dich, duong_trinh, environ=None):
    """Chỉ những biến TeX cần. Không có khoá, mật khẩu nào của trang."""
    environ = os.environ if environ is None else environ
    thu_muc_bin = str(Path(duong_trinh).parent)
    sach = {
        "PATH": f"{thu_muc_bin}:/usr/bin:/bin",
        "HOME": os.path.expanduser("~"),
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
        "TMPDIR": str(thu_muc_dich),
        # kpathsea đọc các biến này thay cho texmf.cnf.
        "openin_any": "p",
        "openout_any": "p",
        "shell_escape": "f",
        "TEXMFVAR": str(Path(thu_muc_dich) / ".texmf-var"),
        "TEXMFCONFIG": str(Path(thu_muc_dich) / ".texmf-config"),
        "SOURCE_DATE_EPOCH": str(int(time.time())),
        "max_print_line": "1000",
        "error_line": "254",
        "half_error_line": "238",
    }
    return sach


def cho_lua(environ=None):
    environ = os.environ if environ is None else environ
    return environ.get("TEX_CHO_LUA", "") == "1"


def don_lien_ket(thu_muc):
    """Xoá mọi liên kết tượng trưng và file có hơn một liên kết cứng trong thu_muc (không đi theo liên kết).
    Trả về số mục đã xoá."""
    so = 0
    for goc, cac_thu_muc, cac_tep in os.walk(thu_muc, followlinks=False):
        for ten in list(cac_thu_muc) + cac_tep:
            duong = os.path.join(goc, ten)
            try:
                st = os.lstat(duong)
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_nlink > 1) or not (
                    stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)):
                try:
                    os.unlink(duong)
                    so += 1
                except OSError:
                    pass
                if ten in cac_thu_muc:
                    cac_thu_muc.remove(ten)
    return so


def la_tep_thuong(duong):
    """File thường, không phải liên kết tượng trưng, chỉ một liên kết cứng."""
    try:
        st = os.lstat(duong)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and st.st_nlink == 1


def lenh_dich(trinh, duong_trinh, tep_chinh, trinh_bien):
    if trinh == "latexmk":
        co = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}.get(trinh_bien, "-pdf")
        # -cd: chạy trong thư mục của file chính, nên \\input{...} tính từ đó (như Overleaf, VS Code LaTeX Workshop).
        return [duong_trinh, "-norc", "-cd", co, "-interaction=nonstopmode", "-file-line-error", "-synctex=1",
                "-no-shell-escape", "-f", "-silent", tep_chinh]
    if trinh == "tectonic":
        return [duong_trinh, "--synctex", "--keep-logs", "--keep-intermediates", "--untrusted",
                "--chatter", "minimal", tep_chinh]
    raise LoiDich("Máy chủ chưa cài bộ dịch LaTeX.")


def noi_ra(thu_muc_dich, tep_chinh):
    """Thư mục có PDF, log, SyncTeX: thư mục của file chính (latexmk -cd và Tectonic đều ghi ra cạnh file chính)."""
    return Path(thu_muc_dich) / Path(tep_chinh).parent


def dich(thu_muc_dich, tep_chinh, trinh_bien="pdflatex", giay=None, environ=None, khi_bat_dau=None):
    """Dịch tep_chinh trong thu_muc_dich. Trả về dict: ok, pdf (Path hay None), log (chữ), giay, het_gio, trinh."""
    environ = os.environ if environ is None else environ
    giay = giay or so_giay(environ)
    trinh, duong_trinh = trinh_dang_co(environ)
    if not trinh:
        raise LoiDich("Máy chủ chưa cài bộ dịch LaTeX.")
    if trinh == "latexmk" and trinh_bien == "lualatex" and not cho_lua(environ):
        raise LoiDich("LuaLaTeX đang tạm tắt trên máy chủ vì lý do an toàn. Chọn XeLaTeX (cũng hỗ trợ fontspec, "
                      "tiếng Việt) trong Cài đặt rồi dịch lại nhé.")
    thu_muc_dich = Path(thu_muc_dich)
    don_lien_ket(thu_muc_dich)
    goc = Path(tep_chinh).stem
    thu_muc_ra = noi_ra(thu_muc_dich, tep_chinh)
    for cu in (f"{goc}.pdf",):
        (thu_muc_ra / cu).unlink(missing_ok=True)
    lenh = lenh_cach_ly(lenh_dich(trinh, duong_trinh, tep_chinh, trinh_bien), thu_muc_dich, duong_trinh, environ)
    bat_dau = time.monotonic()
    het_gio = False
    tien_trinh = subprocess.Popen(
        lenh, cwd=thu_muc_dich, env=moi_truong_sach(thu_muc_dich, duong_trinh, environ),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        preexec_fn=_gioi_han(giay), close_fds=True,
    )
    if khi_bat_dau:
        khi_bat_dau(tien_trinh)
    try:
        ra, _ = tien_trinh.communicate(timeout=giay)
    except subprocess.TimeoutExpired:
        het_gio = True
        giet(tien_trinh)
        ra, _ = tien_trinh.communicate()
    da_chay = round(time.monotonic() - bat_dau, 2)
    # Tiến trình dịch đã dừng hẳn: dọn liên kết nó có thể đã tạo trước khi trang đọc bất cứ thứ gì trong thư mục.
    don_lien_ket(thu_muc_dich)
    log_tep = thu_muc_ra / f"{goc}.log"
    log = ""
    if la_tep_thuong(log_tep):
        with open(log_tep, "rb") as f:
            log = f.read(LOG_TOI_DA).decode("utf-8", "replace")
    if not log:
        log = (ra or b"")[:LOG_TOI_DA].decode("utf-8", "replace")
    elif trinh == "tectonic" and ra:
        log = ra[:20000].decode("utf-8", "replace") + "\n" + log
    pdf = thu_muc_ra / f"{goc}.pdf"
    co_pdf = la_tep_thuong(pdf) and 0 < pdf.stat().st_size <= PDF_TOI_DA
    return {
        "ok": co_pdf and not het_gio,
        "pdf": pdf if co_pdf and not het_gio else None,
        "log": log,
        "giay": da_chay,
        "het_gio": het_gio,
        "trinh": trinh,
        "ma_thoat": tien_trinh.returncode,
    }


def giet(tien_trinh):
    try:
        os.killpg(tien_trinh.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            tien_trinh.kill()
        except OSError:
            pass


# --- Đọc nhật ký dịch ---

GOI_Y = (
    ("Undefined control sequence", "Lệnh này không tồn tại. Kiểm tra chính tả, hoặc thiếu \\usepackage cho gói có lệnh đó."),
    ("Missing $ inserted", "Ký hiệu toán (như _, ^, \\alpha) phải nằm trong $...$ hoặc môi trường toán."),
    ("Missing } inserted", "Thiếu dấu } đóng. Đếm lại các cặp ngoặc nhọn quanh dòng này."),
    ("Extra }, or forgotten", "Thừa dấu } hoặc thiếu dấu { mở."),
    ("Extra alignment tab", "Dòng trong bảng có nhiều dấu & hơn số cột đã khai báo."),
    ("Misplaced alignment tab", "Dấu & chỉ dùng trong bảng hay môi trường căn lề. Muốn in dấu & thì viết \\&."),
    ("File `", "Không tìm thấy file. Kiểm tra tên file (phân biệt hoa thường) và đường dẫn trong dự án."),
    ("not found", "Không tìm thấy file hay gói này. Có thể máy chủ chưa cài gói đó."),
    ("Environment", "Môi trường chưa được định nghĩa. Thường là thiếu \\usepackage (ví dụ amsmath cho align)."),
    ("\\begin{document} ended by", "Một \\begin{...} chưa có \\end{...} tương ứng."),
    ("ended by \\end", "\\begin và \\end không khớp tên. Kiểm tra lại cặp môi trường."),
    ("Too many }'s", "Thừa dấu } đóng."),
    ("Paragraph ended before", "Đoạn văn kết thúc khi lệnh chưa đóng ngoặc. Thường là thiếu dấu }."),
    ("Double superscript", "Hai dấu ^ liền nhau. Dùng ngoặc nhọn: x^{a^b}."),
    ("Double subscript", "Hai dấu _ liền nhau. Dùng ngoặc nhọn: x_{a_b}."),
    ("There's no line here to end", "\\\\ đặt ở chỗ không có dòng để ngắt. Bỏ đi hoặc dùng dòng trống để sang đoạn mới."),
    ("Citation", "Trích dẫn chưa có trong file .bib, hoặc cần dịch thêm một lần nữa."),
    ("Reference", "Nhãn \\ref chưa có \\label tương ứng, hoặc cần dịch thêm một lần nữa."),
    ("Overfull \\hbox", "Dòng tràn ra lề phải. Thường do từ dài, đường link hay bảng rộng."),
    ("Underfull \\hbox", "Dòng thưa chữ quá. Thường vô hại."),
    ("Unicode character", "Ký tự này pdfLaTeX chưa hiểu. Thử đổi bộ dịch sang XeLaTeX trong phần Cài đặt."),
    ("Emergency stop", "Dịch dừng giữa chừng vì lỗi ở trên. Sửa lỗi đầu tiên trước."),
    ("cannot be found", "Máy chủ không tìm thấy phông này theo tên. Với XeLaTeX, gọi theo tên file "
                        "(ví dụ \\setmainfont{texgyretermes-regular.otf}) hay dùng phông hệ thống như Times New Roman, "
                        "Arial. Hoặc đổi bộ dịch sang LuaLaTeX."),
    ("Font", "Thiếu phông chữ trên máy chủ. Thử phông khác."),
)
_LOI_FLE = re.compile(r"^(\.?/?[^:\n]+\.(?:tex|sty|cls|bib|bbl|ltx|def|clo|aux)):(\d+): (.+)$", re.MULTILINE)
_LOI_BANG = re.compile(r"^! (.+)$", re.MULTILINE)
_DONG_L = re.compile(r"^l\.(\d+)", re.MULTILINE)
_CANH_BAO = re.compile(
    r"^((?:LaTeX|Package [\w-]+|Class [\w-]+|pdfTeX|LaTeX Font) Warning: .+?)(?:\n\n|\n(?=\S)|\Z)",
    re.MULTILINE | re.DOTALL)
_HOP = re.compile(r"^((?:Over|Under)full \\[hv]box .+?) (?:in paragraph at lines|detected at line|has occurred while"
                  r" \\output is active|in alignment at lines) ?(\d+)?", re.MULTILINE)
_TREN_DONG = re.compile(r"on input line (\d+)")


def goi_y(tin):
    for mau, cau in GOI_Y:
        if mau in tin:
            return cau
    return ""


def _sach_ten(ten):
    ten = ten.strip()
    if ten.startswith("./"):
        ten = ten[2:]
    return ten


def _tep_dang_doc(log, vi_tri, cac_tep, chuan=_sach_ten):
    """Đoán file đang dịch ở vị trí vi_tri trong nhật ký, theo dấu ( và ) mà TeX ghi khi mở, đóng file."""
    chong = []
    for m in re.finditer(r"\((\.?/?[^\s()]+\.(?:tex|ltx))|\)", log[:vi_tri]):
        if m.group(0) == ")":
            if chong:
                chong.pop()
        else:
            chong.append(chuan(m.group(1)))
    for ten in reversed(chong):
        if ten in cac_tep:
            return ten
    return ""


def doc_log(log, cac_tep=(), tep_chinh="main.tex"):
    """Danh sách lỗi, cảnh báo, hộp tràn: {loai, tep, dong, tin, chi_tiet, goi_y}. Lỗi trước, tối đa 200 mục."""
    cac_tep = set(cac_tep)
    ra = []
    da_thay = set()
    # TeX ghi tên file tính từ thư mục của file chính (latexmk -cd). Đổi về đường dẫn trong dự án.
    tien_to = posixpath.dirname(tep_chinh)

    def chuan(ten):
        ten = _sach_ten(ten)
        if not tien_to or ten.startswith("/"):
            return ten
        return posixpath.normpath(posixpath.join(tien_to, ten))

    def them(loai, tep, dong, tin, chi_tiet=""):
        khoa = (loai, tep, dong, tin[:120])
        if khoa in da_thay:
            return
        da_thay.add(khoa)
        ra.append({"loai": loai, "tep": tep, "dong": dong, "tin": tin.strip()[:400], "chi_tiet": chi_tiet.strip()[:800],
                   "goi_y": goi_y(tin)})

    for m in _LOI_FLE.finditer(log):
        tep = chuan(m.group(1))
        dong = int(m.group(2))
        chi_tiet = log[m.end():m.end() + 400].split("\n\n")[0]
        if cac_tep and tep not in cac_tep:
            # Lỗi báo trong file của gói (babel.sty...): dòng "l.NN" phía sau chỉ chỗ gọi trong file của dự án.
            dl = _DONG_L.search(log[m.end():m.end() + 1200])
            chi_tiet = f"(trong {Path(tep).name}) " + chi_tiet
            tep, dong = _tep_dang_doc(log, m.start(), cac_tep, chuan) or tep_chinh, int(dl.group(1)) if dl else 0
        them("loi", tep, dong, m.group(3), chi_tiet)
    for m in _LOI_BANG.finditer(log):
        sau = log[m.end():m.end() + 1200]
        dl = _DONG_L.search(sau)
        dong = int(dl.group(1)) if dl else 0
        tep = _tep_dang_doc(log, m.start(), cac_tep, chuan) or tep_chinh
        if any(r["loai"] == "loi" and r["tin"] == m.group(1).strip() for r in ra):
            continue
        them("loi", tep, dong, m.group(1), sau.split("\n\n")[0])
    for m in _CANH_BAO.finditer(log):
        tin = " ".join(m.group(1).split())
        dl = _TREN_DONG.search(tin)
        them("canh-bao", _tep_dang_doc(log, m.start(), cac_tep, chuan) or tep_chinh, int(dl.group(1)) if dl else 0, tin)
    for m in _HOP.finditer(log):
        them("hop", _tep_dang_doc(log, m.start(), cac_tep, chuan) or tep_chinh, int(m.group(2) or 0), m.group(1))
    if "Fatal error occurred, no output PDF file produced" in log and not any(r["loai"] == "loi" for r in ra):
        them("loi", tep_chinh, 0, "Không tạo được PDF.")
    thu_tu = {"loi": 0, "canh-bao": 1, "hop": 2}
    ra.sort(key=lambda r: thu_tu[r["loai"]])
    return ra[:200]


# --- SyncTeX: nhảy giữa mã và PDF ---

BP = 65781.76  # sp trong một điểm PDF (bp)
_BAN_GHI = re.compile(r"^([\[(vhxkg$])(\d+),(\d+):(-?\d+),(-?\d+)(?::(-?\d+),(-?\d+),(-?\d+))?")


class SyncTex:
    """Đọc file .synctex(.gz). Toạ độ trả ra theo điểm PDF, gốc ở góc trên bên trái trang."""

    def __init__(self, duong, thu_muc_dich):
        duong = Path(duong)
        mo = gzip.open if duong.suffix == ".gz" else open
        with mo(duong, "rt", encoding="utf-8", errors="replace") as f:
            chu = f.read(40 * 1024 * 1024)
        self.goc = os.path.realpath(thu_muc_dich)
        self.tep = {}
        self.don_vi = 1.0
        self.lech_x = self.lech_y = 0.0
        self.trang = {}
        trang = 0
        for dong in chu.split("\n"):
            if not dong:
                continue
            if dong.startswith("Input:"):
                _, so, duong_tep = dong.split(":", 2)
                self.tep[int(so)] = self._ten(duong_tep)
            elif dong.startswith("Unit:"):
                self.don_vi = float(dong[5:] or 1)
            elif dong.startswith("X Offset:"):
                self.lech_x = float(dong[9:] or 0)
            elif dong.startswith("Y Offset:"):
                self.lech_y = float(dong[9:] or 0)
            elif dong[0] == "{":
                try:
                    trang = int(dong[1:])
                except ValueError:
                    trang = 0
                self.trang.setdefault(trang, [])
            elif trang and dong[0] in "[(vhxkg$":
                m = _BAN_GHI.match(dong)
                if not m:
                    continue
                loai, tag, so_dong, x, y = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5))
                w = int(m.group(6) or 0)
                h = int(m.group(7) or 0)
                d = int(m.group(8) or 0)
                self.trang[trang].append((loai, tag, so_dong, self._x(x), self._y(y), w * self.don_vi / BP,
                                          h * self.don_vi / BP, d * self.don_vi / BP))

    def _ten(self, duong_tep):
        that = os.path.normpath(duong_tep)
        if that.startswith(self.goc + os.sep):
            return that[len(self.goc) + 1:]
        return ""

    def _x(self, x):
        return (x * self.don_vi + self.lech_x) / BP

    def _y(self, y):
        return (y * self.don_vi + self.lech_y) / BP

    def nguoc(self, trang, x, y):
        """Bấm vào điểm (x, y) trên trang: trả (tên file, dòng) gần nhất, hay None."""
        tot = None
        for loai, tag, so_dong, bx, by, w, h, d in self.trang.get(trang, ()):
            ten = self.tep.get(tag)
            if not ten or so_dong <= 0:
                continue
            if loai in "[(vh" and w > 0:
                if bx <= x <= bx + w and by - h <= y <= by + d:
                    diem = (0, w * (h + d))  # Hộp nhỏ nhất chứa điểm bấm.
                else:
                    continue
            else:
                diem = (1, abs(by - y) * 4 + abs(bx - x))
            if tot is None or diem < tot[0]:
                tot = (diem, ten, so_dong)
        # Hộp chứa điểm nhưng là hộp lớn (cả trang) thì ưu tiên dòng chữ gần nhất.
        gan = None
        for loai, tag, so_dong, bx, by, w, h, d in self.trang.get(trang, ()):
            ten = self.tep.get(tag)
            if not ten or so_dong <= 0 or loai not in "xkgh$":
                continue
            diem = abs(by - y) * 4 + abs(bx - x)
            if gan is None or diem < gan[0]:
                gan = (diem, ten, so_dong)
        if gan and (tot is None or tot[0][0] == 1 or tot[0][1] > 300 * 300):
            return gan[1], gan[2]
        return (tot[1], tot[2]) if tot else None

    def xuoi(self, ten_tep, dong):
        """Dòng mã: trả {trang, x, y, w, h} của chỗ đầu tiên trên PDF, hay None."""
        tags = {t for t, ten in self.tep.items() if ten == ten_tep}
        if not tags:
            return None
        tot = None
        for trang, ban_ghi in self.trang.items():
            for loai, tag, so_dong, bx, by, w, h, d in ban_ghi:
                if tag not in tags or so_dong <= 0:
                    continue
                lech = abs(so_dong - dong) + (0 if so_dong >= dong else 0.5)
                diem = (lech, trang, by)
                if tot is None or diem < tot[0]:
                    tot = (diem, trang, bx, by, w, h, d)
        if not tot:
            return None
        _, trang, bx, by, w, h, d = tot
        return {"trang": trang, "x": round(bx, 1), "y": round(by - max(h, 8), 1), "w": round(max(w, 40), 1),
                "h": round(max(h + d, 10), 1)}
