"""Phần không dính tới Flask của LaTeX Editor: đường dẫn file, các bước sửa chung, mức tài khoản, mẫu tài liệu.

Sửa chung (nhiều người cùng gõ một file): trình soạn trong trình duyệt (CodeMirror, gói @codemirror/collab) gửi
từng "bước" là một ChangeSet dạng JSON. Máy chủ chỉ nhận bước dựa trên phiên bản mới nhất; người gửi chậm hơn thì
lấy các bước mới về, tự xếp lại phần của mình rồi gửi lại. Nên máy chủ không cần tự gộp, chỉ cần áp bước vào chữ.

ChangeSet JSON: danh sách phần tử, số n là giữ nguyên n ký tự, [n, "dòng 1", "dòng 2"...] là thay n ký tự bằng các
dòng nối bằng xuống dòng. Độ dài tính theo đơn vị UTF-16 như JavaScript, nên emoji chiếm 2.
"""
import posixpath
import re
import unicodedata

# --- Mức tài khoản ---
# co-ban: ai tự đăng ký cũng có. ban, than-thiet: nhập mã lễ tân phát cho người Phúc đã gắn nhãn (than, tin-cay,
# gia-dinh). chu: Phúc.
MUC = {
    "co-ban": {"ten": "Cơ bản", "du_an": 5, "mb": 50, "giay": 40, "dich_gio": 30},
    "ban": {"ten": "Bạn bè", "du_an": 30, "mb": 300, "giay": 90, "dich_gio": 120},
    "than-thiet": {"ten": "Thân thiết", "du_an": 100, "mb": 1000, "giay": 180, "dich_gio": 300},
    "chu": {"ten": "Chủ trang", "du_an": 1000, "mb": 5000, "giay": 300, "dich_gio": 1000},
    # Chỉ chủ trang phát, bằng mã ở /admin/latex. Số rất lớn thay cho "không giới hạn"; giây dịch vẫn chặn ở 600
    # (latex_dich.so_giay) để một tài liệu lỗi không giữ bộ dịch mãi.
    "khong-gioi-han": {"ten": "Không giới hạn", "du_an": 100000, "mb": 1000000, "giay": 600, "dich_gio": 100000,
                       "vo_han": True},
}
MUC_THEO_NHAN = {"than": "ban", "tin-cay": "than-thiet", "gia-dinh": "than-thiet"}
THU_TU_MUC = ("co-ban", "ban", "than-thiet", "chu", "khong-gioi-han")
# Mã chủ trang tự phát ở /admin/latex ghi nhãn dạng "muc:<mức>" (khác nhãn danh bạ của lễ tân).
MUC_PHAT_TAY = ("ban", "than-thiet", "khong-gioi-han")


def muc_cua_ma(nhan):
    """Mức mà một mã mở ra: theo nhãn danh bạ, hay theo mức chủ trang chọn khi phát tay."""
    if nhan and nhan.startswith("muc:") and nhan[4:] in MUC_PHAT_TAY:
        return nhan[4:]
    return MUC_THEO_NHAN.get(nhan, "co-ban")


def muc_cao_hon(a, b):
    return THU_TU_MUC.index(a) > THU_TU_MUC.index(b)


# --- File trong dự án ---

DUOI_CHU = {"tex", "bib", "cls", "sty", "bst", "bbx", "cbx", "lbx", "def", "cfg", "clo", "ltx", "dtx", "ins", "txt",
            "md", "csv", "dat", "tikz", "pgf", "asy", "gp", "ist", "mtx", "Rnw", "json", "yaml", "yml", "xml", "lua",
            # Mã nguồn để \lstinputlisting, \inputminted đọc (chỉ là chữ, không bao giờ được chạy).
            "py", "r", "m", "jl", "sql", "c", "cpp", "h", "java", "js", "ts", "go", "rs"}
DUOI_NHI_PHAN = {"png", "jpg", "jpeg", "pdf", "eps", "gif", "bmp", "tif", "tiff", "otf", "ttf", "woff", "woff2", "svg"}
TEP_CHU_TOI_DA = 2 * 1024 * 1024
TEP_TOI_DA = 25 * 1024 * 1024
SO_TEP_TOI_DA = 400
_PHAN = re.compile(r"^[\w\-.+()@ ,]+$", re.UNICODE)


def duoi(duong_dan):
    return duong_dan.rsplit(".", 1)[-1].lower() if "." in posixpath.basename(duong_dan) else ""


def la_tep_chu(duong_dan):
    d = duoi(duong_dan)
    return d in {x.lower() for x in DUOI_CHU} or d == ""


def sach_duong_dan(duong_dan):
    """Chuẩn hoá đường dẫn file trong dự án. Trả về chuỗi sạch, hay "" nếu không hợp lệ."""
    if not isinstance(duong_dan, str):
        return ""
    duong_dan = unicodedata.normalize("NFC", duong_dan).replace("\\", "/").strip().strip("/")
    if not duong_dan or len(duong_dan) > 180:
        return ""
    phan = duong_dan.split("/")
    if len(phan) > 6:
        return ""
    for p in phan:
        p2 = p.strip()
        if not p2 or p2 != p or p2.startswith(".") or p2 in ("..", ".") or not _PHAN.fullmatch(p2) or len(p2) > 80:
            return ""
    d = duoi(duong_dan)
    if d and d not in {x.lower() for x in DUOI_CHU} | DUOI_NHI_PHAN:
        return ""
    if not d and phan[-1].lower() in ("latexmkrc", "makefile"):
        return ""
    return "/".join(phan)


# --- Bước sửa (ChangeSet) ---


class BuocLoi(ValueError):
    pass


def _u16(text):
    return text.encode("utf-16-le")


def do_dai(text):
    """Độ dài theo đơn vị UTF-16 như JavaScript."""
    return len(_u16(text)) // 2


def ap_buoc(text, buoc):
    """Áp một ChangeSet JSON vào chữ. Sai độ dài thì báo BuocLoi (không đoán)."""
    if not isinstance(buoc, list):
        raise BuocLoi("bước không phải danh sách")
    goc = _u16(text)
    tong = len(goc) // 2
    ra = []
    vi_tri = 0
    for phan in buoc:
        if isinstance(phan, bool):
            raise BuocLoi("phần tử sai")
        if isinstance(phan, int):
            if phan < 0 or vi_tri + phan > tong:
                raise BuocLoi("giữ quá độ dài")
            ra.append(goc[vi_tri * 2:(vi_tri + phan) * 2])
            vi_tri += phan
        elif isinstance(phan, list) and phan and isinstance(phan[0], int) and not isinstance(phan[0], bool):
            xoa = phan[0]
            dong = phan[1:]
            if xoa < 0 or vi_tri + xoa > tong or not all(isinstance(d, str) for d in dong):
                raise BuocLoi("xoá quá độ dài")
            vi_tri += xoa
            if dong:
                ra.append(_u16("\n".join(dong)))
        else:
            raise BuocLoi("phần tử sai")
    if vi_tri != tong:
        raise BuocLoi("bước không phủ hết chữ")
    return b"".join(ra).decode("utf-16-le", "surrogatepass")


def buoc_thay_het(cu, moi):
    """Bước thay toàn bộ chữ cũ bằng chữ mới (khôi phục lịch sử, tải file lên đè)."""
    n = do_dai(cu)
    if cu == moi:
        return [n] if n else []
    return [[n, *moi.split("\n")]]


def doi_vi_tri(buoc, pos, assoc=-1):
    """Vị trí pos trong chữ cũ ứng với vị trí nào trong chữ mới (để dời bình luận theo chữ)."""
    cu = moi = 0
    for phan in buoc:
        if isinstance(phan, int):
            if pos < cu + phan:
                return moi + (pos - cu)
            cu += phan
            moi += phan
        else:
            xoa = phan[0]
            them = do_dai("\n".join(phan[1:])) if len(phan) > 1 else 0
            if pos < cu + xoa or (xoa == 0 and pos == cu):
                return moi + (them if assoc > 0 else 0)
            cu += xoa
            moi += them
    return moi + (pos - cu)


# --- Mẫu tài liệu ---

_VN_PDF = r"""\usepackage[utf8]{inputenc}
\usepackage[T5]{fontenc}
\usepackage[vietnamese]{babel}"""
_VN_XE = r"""\usepackage{fontspec}
\usepackage[vietnamese]{babel}"""

MAU = {
    "trong": {
        "ten": "Tài liệu trống",
        "mo_ta": "Một trang trắng có sẵn khung, gõ tiếng Việt được ngay.",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[12pt]{article}
\usepackage{fontspec}
\usepackage[vietnamese]{babel}
\usepackage{amsmath, amssymb}
\usepackage{graphicx}
\usepackage[margin=2.5cm]{geometry}
\usepackage{hyperref}

\title{Tiêu đề tài liệu}
\author{Tên của bạn}
\date{\today}

\begin{document}
\maketitle

\section{Mở đầu}
Viết nội dung ở đây. Công thức trong dòng: $E = mc^2$.

\begin{equation}
  \int_0^1 x^2 \, dx = \frac{1}{3}
  \label{eq:tich-phan}
\end{equation}

Xem lại phương trình~\eqref{eq:tich-phan}.

\end{document}
"""},
    },
    "bai-tap": {
        "ten": "Bài tập, bài thu hoạch",
        "mo_ta": "Tên môn, mã sinh viên, đánh số câu hỏi và lời giải.",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[12pt]{article}
\usepackage{fontspec}
\usepackage[vietnamese]{babel}
\usepackage{amsmath, amssymb, amsthm}
\usepackage[margin=2.2cm]{geometry}
\usepackage{enumitem}
\usepackage{fancyhdr}

\newcommand{\monhoc}{Tên môn học}
\newcommand{\sinhvien}{Họ và tên, mã sinh viên}

\pagestyle{fancy}
\fancyhf{}
\lhead{\monhoc}
\rhead{\sinhvien}
\cfoot{\thepage}

\newtheorem*{loigiai}{Lời giải}
\newcounter{cau}
\newcommand{\cau}[1]{\stepcounter{cau}\section*{Câu \thecau. #1}}

\begin{document}
\begin{center}
  {\Large\bfseries Bài tập số 1}\\[4pt]
  \monhoc \quad\textbullet\quad \sinhvien
\end{center}

\cau{Tính đạo hàm}
Cho $f(x) = x^3 - 2x + 1$. Tính $f'(x)$.

\begin{loigiai}
$f'(x) = 3x^2 - 2$.
\end{loigiai}

\cau{Chứng minh}
\begin{enumerate}[label=(\alph*)]
  \item Ý thứ nhất.
  \item Ý thứ hai.
\end{enumerate}

\end{document}
"""},
    },
    "bao-cao": {
        "ten": "Báo cáo, tiểu luận",
        "mo_ta": "Trang bìa, mục lục, chương, hình, bảng và tài liệu tham khảo kiểu tác giả năm.",
        "trinh": "xelatex",
        "tep": {
            "main.tex": r"""\documentclass[12pt,a4paper]{report}
\usepackage{fontspec}
\usepackage[vietnamese]{babel}
\usepackage{amsmath}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage[margin=2.5cm]{geometry}
\usepackage[authoryear,round]{natbib}
\usepackage{hyperref}

\begin{document}

\begin{titlepage}
  \centering
  {\large TRƯỜNG ĐẠI HỌC ...\par}
  \vspace{3cm}
  {\Huge\bfseries Tên báo cáo\par}
  \vspace{1cm}
  {\Large Môn: ...\par}
  \vfill
  {\large Sinh viên thực hiện: ...\par}
  {\large \today\par}
\end{titlepage}

\tableofcontents

\input{chuong/mo-dau}

\chapter{Kết quả}
\begin{table}[h]
  \centering
  \begin{tabular}{lrr}
    \toprule
    Năm & Doanh thu & Lợi nhuận \\
    \midrule
    2025 & 120 & 15 \\
    2026 & 150 & 21 \\
    \bottomrule
  \end{tabular}
  \caption{Một bảng mẫu}
  \label{tab:mau}
\end{table}

Theo \citet{fama1970}, giá phản ánh mọi thông tin sẵn có (xem Bảng~\ref{tab:mau}).

\bibliographystyle{plainnat}
\bibliography{tai-lieu}

\end{document}
""",
            "chuong/mo-dau.tex": r"""\chapter{Mở đầu}
\section{Lý do chọn đề tài}
Viết phần mở đầu ở đây. Mỗi chương nên để một file riêng cho dễ sửa chung.
""",
            "tai-lieu.bib": r"""@article{fama1970,
  author  = {Fama, Eugene F.},
  title   = {Efficient Capital Markets: A Review of Theory and Empirical Work},
  journal = {The Journal of Finance},
  year    = {1970},
  volume  = {25},
  number  = {2},
  pages   = {383--417},
  doi     = {10.2307/2325486}
}
""",
        },
    },
    "bai-bao": {
        "ten": "Bài báo khoa học",
        "mo_ta": "Hai cột, tóm tắt, từ khoá, trích dẫn. Hợp để nộp hội thảo.",
        "trinh": "pdflatex",
        "tep": {
            "main.tex": r"""\documentclass[10pt,twocolumn]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{amsmath, amssymb}
\usepackage{graphicx}
\usepackage[margin=2cm]{geometry}
\usepackage[authoryear,round]{natbib}
\usepackage{hyperref}

\title{A Short Title for the Paper}
\author{First Author \and Second Author}
\date{}

\begin{document}
\twocolumn[
  \maketitle
  \begin{abstract}
  Write a 150 to 250 word abstract here.
  \end{abstract}
  \vspace{1em}
]

\section{Introduction}
Prior work \citep{fama1970} shows \dots

\section{Method}
\begin{equation}
  r_{t} = \alpha + \beta\, r_{m,t} + \varepsilon_{t}
\end{equation}

\section{Conclusion}

\bibliographystyle{plainnat}
\bibliography{refs}
\end{document}
""",
            "refs.bib": r"""@article{fama1970,
  author  = {Fama, Eugene F.},
  title   = {Efficient Capital Markets: A Review of Theory and Empirical Work},
  journal = {The Journal of Finance},
  year    = {1970},
  volume  = {25},
  number  = {2},
  pages   = {383--417},
  doi     = {10.2307/2325486}
}
""",
        },
    },
    "trinh-chieu": {
        "ten": "Trình chiếu (Beamer)",
        "mo_ta": "Slide thuyết trình gọn, có trang tiêu đề và mục lục.",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[aspectratio=169]{beamer}
\usepackage{fontspec}
\usepackage[vietnamese]{babel}
\usetheme{metropolis}

\title{Tên bài thuyết trình}
\author{Tên của bạn}
\date{\today}

\begin{document}

\begin{frame}
  \titlepage
\end{frame}

\begin{frame}{Nội dung}
  \tableofcontents
\end{frame}

\section{Phần một}
\begin{frame}{Ý chính}
  \begin{itemize}
    \item<1-> Ý thứ nhất
    \item<2-> Ý thứ hai hiện sau
  \end{itemize}
\end{frame}

\begin{frame}{Công thức}
  \[ \text{NPV} = \sum_{t=0}^{T} \frac{CF_t}{(1+r)^t} \]
\end{frame}

\end{document}
"""},
    },
    "cv": {
        "ten": "CV một trang",
        "mo_ta": "Sơ yếu lý lịch gọn, dễ đọc với máy lọc hồ sơ.",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[10.5pt]{article}
\usepackage{fontspec}
\usepackage[margin=1.6cm]{geometry}
\usepackage{enumitem}
\usepackage{titlesec}
\usepackage[hidelinks]{hyperref}
\setlist{nosep, leftmargin=1.2em}
\titleformat{\section}{\large\bfseries}{}{0em}{}[\titlerule]
\titlespacing{\section}{0pt}{10pt}{6pt}
\pagestyle{empty}

\newcommand{\muc}[4]{\textbf{#1} \hfill #2\\ \textit{#3} \hfill \textit{#4}\par}

\begin{document}
\begin{center}
  {\LARGE\bfseries Your Name}\\[3pt]
  City \textbullet{} email@example.com \textbullet{} +84 000 000 000
\end{center}

\section{Education}
\muc{University Name}{2024 -- 2028}{Bachelor of Business}{GPA 3.8/4.0}

\section{Experience}
\muc{Company}{06/2026 -- 08/2026}{Intern}{Ho Chi Minh City}
\begin{itemize}
  \item Built a model that cut reporting time by 30\%.
\end{itemize}

\section{Skills}
Excel, Python, LaTeX, English (IELTS 8.0).
\end{document}
"""},
    },
    "thu": {
        "ten": "Thư",
        "mo_ta": "Thư xin việc, thư giới thiệu hay thư trang trọng.",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[12pt]{letter}
\usepackage{fontspec}
\usepackage[vietnamese]{babel}
\usepackage[margin=2.5cm]{geometry}
\signature{Tên của bạn}
\address{Địa chỉ của bạn \\ Thành phố}

\begin{document}
\begin{letter}{Người nhận \\ Đơn vị \\ Địa chỉ}
\opening{Kính gửi Anh/Chị,}

Nội dung thư ở đây.

\closing{Trân trọng,}
\end{letter}
\end{document}
"""},
    },
}

# Thư viện mẫu thêm (latex_mau.py) và nhóm để lọc ở trang tạo dự án.
from latex_mau import MAU_THEM, NHOM  # noqa: E402

for _khoa, _nhom in {"trong": "khac", "bai-tap": "hoc-tap", "bao-cao": "hoc-tap", "bai-bao": "nghien-cuu",
                     "trinh-chieu": "trinh-bay", "cv": "cong-viec", "thu": "cong-viec"}.items():
    MAU[_khoa].setdefault("nhom", _nhom)
MAU.update(MAU_THEM)
