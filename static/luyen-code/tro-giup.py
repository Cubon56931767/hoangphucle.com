"""Phần Python chạy trong hộp cát của /trang-khach/luyen-code/: chạy code người học, vẽ hình, chấm bài."""
import ast
import base64
import builtins
import io
import json
import linecache
import re
import sys
import tokenize
import traceback
import warnings
from contextlib import redirect_stderr, redirect_stdout

import matplotlib

matplotlib.use("AGG")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Rectangle, Wedge

TEP = "bai_lam.py"
CHU_TOI_DA = 40_000
HINH_TOI_DA = 8
HANG_TOI_DA, COT_TOI_DA = 100, 30
pd.set_option("display.width", 200, "display.max_columns", 30)
_hinh = []


def _giu_hinh(*a, **k):
    for n in plt.get_fignums():
        f = plt.figure(n)
        if f not in _hinh and len(_hinh) < HINH_TOI_DA:
            _hinh.append(f)
    plt.close("all")


plt.show = _giu_hinh
_boxplot_goc = plt.boxplot


def _boxplot(*a, **k):
    # Matplotlib 3.9 đổi tên labels thành tick_labels. Nhận cả hai cách viết.
    if "tick_labels" in k:
        k["labels"] = k.pop("tick_labels")
    return _boxplot_goc(*a, **k)


if tuple(int(x) for x in matplotlib.__version__.split(".")[:2]) < (3, 9):
    plt.boxplot = _boxplot


def _khong_nhap(*a):
    raise RuntimeError("Trang này không có ô nhập cho input(). Gán thẳng giá trị vào biến nhé.")


builtins.input = _khong_nhap


class _Ra(io.StringIO):
    """Giữ phần in ra, quá dài thì cắt để không đầy bộ nhớ."""

    da_cat = False

    def write(self, s):
        con = CHU_TOI_DA - self.tell()
        if len(s) > con:
            if not self.da_cat:
                super().write(s[: max(con, 0)] + "\n... (in ra dài quá, đã cắt bớt)")
                self.da_cat = True
            return len(s)
        return super().write(s)


def _giai_thich(loi):
    """Nói lỗi hay gặp bằng tiếng Việt. Không nhận ra thì trả về chuỗi rỗng."""
    chu = str(loi)
    if isinstance(loi, IndentationError):
        return "Thụt lề chưa đúng. Các dòng cùng một khối phải thụt vào bằng nhau, sau dấu : phải thụt vào 4 dấu cách."
    if isinstance(loi, SyntaxError):
        if "was never closed" in chu:
            return "Có một dấu ngoặc mở mà chưa đóng. Đếm lại các dấu ( [ { ở dòng được chỉ."
        if "unterminated string" in chu:
            return "Có một chuỗi chữ thiếu dấu nháy đóng."
        if "forgot a comma" in chu:
            return "Có thể thiếu dấu phẩy giữa hai phần tử."
        return "Python không hiểu cách viết ở dòng này. Xem lại dấu ngoặc, dấu phẩy, dấu : và dấu nháy, ở cả dòng ngay trên."
    if isinstance(loi, NameError):
        ten = re.search(r"name '(.+?)' is not defined", chu)
        ten = ten.group(1) if ten else ""
        thu_vien = {"pd": "import pandas as pd", "np": "import numpy as np", "plt": "import matplotlib.pyplot as plt",
                    "MinMaxScaler": "from sklearn.preprocessing import MinMaxScaler",
                    "StandardScaler": "from sklearn.preprocessing import StandardScaler"}
        if ten in thu_vien:
            return f"Chưa nhập thư viện. Thêm dòng này ở đầu: {thu_vien[ten]}"
        return f"Chưa có biến hay hàm tên {ten}. Xem lại chính tả, chữ hoa chữ thường, và biến đã được tạo ở dòng trên chưa."
    if isinstance(loi, ModuleNotFoundError):
        return "Trang này có sẵn numpy, pandas, matplotlib, scipy và scikit-learn. Thư viện khác thì không cài thêm được."
    if isinstance(loi, KeyError):
        return f"Không có cột hay khóa tên {chu}. Tên phải giống hệt, kể cả dấu, dấu cách và chữ hoa. In df.columns để xem tên đúng."
    if isinstance(loi, AttributeError):
        return "Đối tượng này không có hàm hay thuộc tính đó. Xem lại chính tả tên sau dấu chấm."
    if isinstance(loi, IndexError):
        return "Vị trí vượt quá số phần tử đang có. Nhớ là Python đếm từ 0."
    if isinstance(loi, TypeError) and "not callable" in chu:
        return "Có dấu () sau một thứ không phải hàm. Ví dụ df.shape là thuộc tính, viết không có dấu ()."
    if isinstance(loi, TypeError) and "not subscriptable" in chu:
        return "Dùng dấu [] cho một thứ không lấy phần tử được. Có thể bạn cần dấu () để gọi hàm."
    if isinstance(loi, ValueError) and "Expected 2D array" in chu:
        return "Scikit-learn cần bảng 2 chiều. Dùng hai cặp ngoặc vuông: df[['Tên cột']]."
    if isinstance(loi, ValueError) and "same length" in chu:
        return "Các cột trong DataFrame phải có cùng số phần tử."
    return ""


def _loi_ra_chu(loi):
    if isinstance(loi, SyntaxError):
        return "".join(traceback.format_exception_only(type(loi), loi)), loi.lineno
    te = traceback.TracebackException.from_exception(loi)
    khung = [f for f in te.stack if f.filename == TEP]
    te.stack = traceback.StackSummary.from_list(khung)
    te.__cause__ = te.__context__ = None
    return "".join(te.format())[-6000:], khung[-1].lineno if khung else None


def chay(code):
    global _hinh
    _hinh = []
    plt.close("all")
    matplotlib.rcdefaults()
    ns = {"__name__": "__main__"}
    ra, cuoi, loi, dong, meo = _Ra(), None, None, None, ""
    linecache.cache[TEP] = (len(code), None, code.splitlines(True), TEP)
    try:
        with redirect_stdout(ra), redirect_stderr(ra), warnings.catch_warnings():
            cay = ast.parse(code, TEP)
            duoi = None
            if cay.body and isinstance(cay.body[-1], ast.Expr):
                duoi = ast.Expression(cay.body.pop().value)
            exec(compile(cay, TEP, "exec"), ns)
            if duoi is not None:
                cuoi = eval(compile(duoi, TEP, "eval"), ns)
    except BaseException as e:  # kể cả exit() và KeyboardInterrupt: không để hỏng worker
        loi, dong = _loi_ra_chu(e)
        meo = _giai_thich(e)
    anh = []
    try:
        _giu_hinh()
        for f in _hinh:
            b = io.BytesIO()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                f.savefig(b, format="png", dpi=110, bbox_inches="tight")
            anh.append(base64.b64encode(b.getvalue()).decode())
    except Exception as e:
        loi = loi or f"Không vẽ được hình: {type(e).__name__}: {e}"
    # plt.plot(...) ở dòng cuối trả về danh sách nét vẽ: không có ích cho người học.
    cuoi_hien = None if anh and "matplotlib" in _chu(cuoi, 400) else cuoi
    return dict(ns=ns, cuoi=cuoi, cuoi_hien=cuoi_hien, ra=ra.getvalue(), hinh=list(_hinh), anh=anh, loi=loi, dong=dong,
                meo=meo, code=code)


def _chu(v, toi_da=CHU_TOI_DA):
    if v is None:
        return ""
    try:
        s = v.to_string(max_rows=200) if isinstance(v, (pd.DataFrame, pd.Series)) else repr(v)
    except Exception as e:
        s = f"(không hiện được giá trị: {type(e).__name__})"
    return s if len(s) <= toi_da else s[:toi_da] + "\n... (đã cắt bớt)"


def _bang(v):
    """DataFrame một tầng tên cột thì gửi dạng bảng để trang vẽ cho dễ đọc."""
    if not isinstance(v, pd.DataFrame) or v.columns.nlevels > 1 or v.index.nlevels > 1:
        return None
    nho = v.iloc[:HANG_TOI_DA, :COT_TOI_DA]
    chu_o = nho.map(lambda x: x if isinstance(x, str) else pd.io.formats.format.format_array(np.array([x]), None)[0].strip()
                    if isinstance(x, (float, np.floating)) else str(x))
    return dict(cot=[str(c) for c in nho.columns], chi_so=[str(i) for i in nho.index], o=chu_o.values.tolist(),
                so=[bool(pd.api.types.is_numeric_dtype(t)) for t in nho.dtypes], hang=len(v), so_cot=len(v.columns))


def _goi(r):
    bang = None
    try:
        bang = _bang(r["cuoi_hien"])
    except Exception:
        pass
    return dict(ra=r["ra"], cuoi="" if bang else _chu(r["cuoi_hien"]), bang=bang, anh=r["anh"], loi=r["loi"],
                dong=r["dong"], meo=r["meo"])


def chay_js(code):
    return json.dumps(_goi(chay(code)))


# ---------- Chấm bài ----------
def _bo_ghi_chu(code):
    """Code bỏ ghi chú và dấu cách, để chữ nằm trong ghi chú không được tính là đã dùng."""
    try:
        bo = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT}
        return "".join(t.string.replace(" ", "") for t in tokenize.generate_tokens(io.StringIO(code).readline)
                       if t.type not in bo)
    except (tokenize.TokenError, SyntaxError):
        return code.replace(" ", "")


def bang_nhau(a, b):
    try:
        if isinstance(b, pd.DataFrame):
            if not isinstance(a, pd.DataFrame):
                return False
            pd.testing.assert_frame_equal(a, b, check_dtype=False, check_names=False)
            return True
        if isinstance(b, pd.Series):
            if not isinstance(a, pd.Series):
                return False
            pd.testing.assert_series_equal(a, b, check_dtype=False, check_names=False)
            return True
        if isinstance(a, (pd.DataFrame, pd.Series, np.ndarray)):
            return False
        return bool(a == b)
    except Exception:
        return False


def _co(u, dich):
    if dich is None:
        return False
    if bang_nhau(u["cuoi"], dich) or any(bang_nhau(v, dich) for k, v in u["ns"].items() if not k.startswith("_")):
        return True
    return _chu(dich) in u["ra"] or (not isinstance(dich, str) and str(dich) in u["ra"])


def _truc(u):
    return [ax for f in u["hinh"] for ax in f.axes]


def _nhan(u, can_truc=True):
    truc, thieu = _truc(u), []
    if not any(ax.get_title() for ax in truc):
        thieu.append((False, "Biểu đồ chưa có tiêu đề (plt.title)."))
    if can_truc and not any(ax.get_xlabel() for ax in truc):
        thieu.append((False, "Chưa có nhãn trục x (plt.xlabel)."))
    if can_truc and not any(ax.get_ylabel() for ax in truc):
        thieu.append((False, "Chưa có nhãn trục y (plt.ylabel)."))
    return thieu


def _gan(a, b):
    try:
        a, b = np.asarray(a, float), np.asarray(b, float)
        return a.shape == b.shape and np.allclose(a, b)
    except (TypeError, ValueError):
        return False


def _y_duong(u):
    return [d.get_ydata() for ax in _truc(u) for d in ax.get_lines()]


def _cao_cot(u):
    return [p.get_height() for ax in _truc(u) for p in ax.patches if isinstance(p, Rectangle)]


def _goc_mieng(u):
    return [p.theta2 - p.theta1 for ax in _truc(u) for p in ax.patches if isinstance(p, Wedge)]


def _diem(u):
    return [np.asarray(c.get_offsets()) for ax in _truc(u) for c in ax.collections]


def _y(ok, dung, sai):
    return bool(ok), dung if ok else sai


def kiem(kieu, u, s):
    loai, _, ten = kieu.partition(":")
    if loai == "last":
        return [_y(_co(u, s["cuoi"]), "Kết quả hiển thị đúng.",
                   "Kết quả chưa giống đáp án. Xem lại dòng cuối, đó phải là thứ đề bài cần hiện ra.")]
    if loai == "out":
        return [_y(ten in u["ra"], "Đã in đúng thông tin.", "Chưa thấy phần thông tin cần in ra.")]
    if loai == "var":
        return [_y(_co(u, s["ns"].get(ten)), "Dữ liệu kết quả khớp với đáp án.",
                   "Dữ liệu kết quả chưa khớp đáp án. So bảng in ra với yêu cầu của đề.")]
    if loai == "count2":
        so = [v for k, v in u["ns"].items() if not k.startswith("_") and isinstance(v, (int, np.integer))
              and not isinstance(v, (bool, np.bool_)) and v == 1]
        ok = len(so) >= 2 or len(re.findall(r"(?<![\d.])1(?![\d.])", u["ra"])) >= 2
        return [_y(ok, "Đếm đúng: cả hai cách đều ra 1 hàng trùng.", "Kết quả đếm chưa đúng. Cả hai cách đều phải ra 1.")]
    if loai == "plot":
        if not _truc(u):
            return [(False, "Chưa thấy biểu đồ nào. Nhớ gọi hàm vẽ rồi plt.show() ở cuối.")]
        if ten == "line":
            y = _y_duong(s)[0]
            return [_y(any(_gan(d, y) for d in _y_duong(u)), "Đường vẽ đúng số liệu.",
                       "Chưa thấy đường vẽ đúng số liệu.")] + _nhan(u)
        if ten == "bar":
            return [_y(_gan(sorted(_cao_cot(u)), sorted(_cao_cot(s))), "Các cột có chiều cao đúng.",
                       "Các cột chưa đúng số liệu.")] + _nhan(u)
        if ten == "pie":
            chu = [t.get_text() for ax in _truc(u) for t in ax.texts]
            return [_y(np.allclose(sorted(_goc_mieng(u)), sorted(_goc_mieng(s)), atol=0.1)
                       if len(_goc_mieng(u)) == len(_goc_mieng(s)) else False,
                       "Các phần của biểu đồ tròn đúng tỷ lệ.", "Biểu đồ tròn chưa đủ phần hoặc chưa đúng tỷ lệ."),
                    _y(any("%" in c for c in chu), "Có hiện phần trăm.", "Chưa hiện phần trăm (autopct).")] + _nhan(u, False)
        if ten == "scatter":
            d = _diem(s)[0]
            return [_y(any(_gan(c, d) for c in _diem(u)), f"Đủ {len(d)} điểm, đúng vị trí.",
                       "Các điểm chưa đúng. Trục x và trục y có bị đổi chỗ không?")] + _nhan(u)
        if ten == "box":
            return [_y(any(len(ax.lines) >= 15 for ax in _truc(u)), "Có biểu đồ hộp cho 3 nhóm.",
                       "Chưa thấy đủ 3 hộp.")] + _nhan(u)
    return [(False, "Không chấm được bài này.")]


def cham_js(code, dap_an, kieu, phai_co):
    u = chay(code)
    if u["loi"]:
        y = [(False, "Code đang bị lỗi, sửa lỗi trước rồi chấm lại.")]
    else:
        gon, y = _bo_ghi_chu(code), []
        for m in json.loads(phai_co):
            cach = m.split("|")
            ok = any(c.replace(" ", "") in gon for c in cach)
            y.append(_y(ok, "Có dùng " + " hoặc ".join(cach), "Chưa dùng " + " hoặc ".join(cach)))
        y += kiem(kieu, u, chay(dap_an))
    return json.dumps(dict(_goi(u), y=y, dat=all(ok for ok, _ in y)))
