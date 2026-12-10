"""Thư viện mẫu thêm cho LaTeX Editor (ngoài 7 mẫu gốc trong latex_du_lieu.MAU).

Mỗi mẫu: ten, mo_ta, nhom (một trong NHOM), trinh (pdflatex, xelatex, lualatex), tep {đường dẫn: chữ}.
Mọi mẫu phải dịch được bằng TinyTeX trên Mac Mini (gói cần cài: xem README, mục LaTeX Editor).
Kiểm thử tests/test_latex.py dịch thật từng mẫu khi máy có bộ dịch.
"""

NHOM = {
    "hoc-tap": "Học tập",
    "nghien-cuu": "Nghiên cứu",
    "trinh-bay": "Trình chiếu, poster",
    "cong-viec": "Công việc, hồ sơ",
    "khac": "Khác",
}

_DAU_XE = r"""\usepackage{fontspec}
\usepackage[vietnamese]{babel}"""

_BIB_MAU = r"""@article{fama1970,
  author  = {Fama, Eugene F.},
  title   = {Efficient Capital Markets: A Review of Theory and Empirical Work},
  journal = {The Journal of Finance},
  year    = {1970},
  volume  = {25},
  number  = {2},
  pages   = {383--417},
  doi     = {10.2307/2325486}
}

@book{wooldridge2019,
  author    = {Wooldridge, Jeffrey M.},
  title     = {Introductory Econometrics: A Modern Approach},
  edition   = {7},
  publisher = {Cengage},
  address   = {Boston},
  year      = {2019}
}
"""

MAU_THEM = {
    "khoa-luan": {
        "ten": "Khoá luận, luận văn",
        "mo_ta": "Bìa trường, lời cam đoan, lời cảm ơn, mục lục, danh mục bảng và hình, mỗi chương một file.",
        "nhom": "nghien-cuu",
        "trinh": "xelatex",
        "tep": {
            "main.tex": r"""\documentclass[12pt,a4paper,oneside]{report}
\usepackage{fontspec}
\usepackage[vietnamese]{babel}
\usepackage[left=3.5cm,right=2cm,top=2.5cm,bottom=2.5cm]{geometry}
\usepackage{setspace}
\usepackage{amsmath, amssymb}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage[authoryear,round]{natbib}
\usepackage[hidelinks]{hyperref}
\onehalfspacing

\begin{document}
\input{phan/bia}

\pagenumbering{roman}
\chapter*{Lời cam đoan}
\addcontentsline{toc}{chapter}{Lời cam đoan}
Tôi xin cam đoan đây là công trình nghiên cứu của riêng tôi. Các số liệu và kết quả trong khoá luận là trung thực.

\chapter*{Lời cảm ơn}
\addcontentsline{toc}{chapter}{Lời cảm ơn}
Viết lời cảm ơn ở đây.

\tableofcontents
\listoftables
\listoffigures

\clearpage
\pagenumbering{arabic}
\include{chuong/1-mo-dau}
\include{chuong/2-co-so-ly-thuyet}
\include{chuong/3-ket-qua}

\bibliographystyle{plainnat}
\bibliography{tai-lieu}
\end{document}
""",
            "phan/bia.tex": r"""\begin{titlepage}
\begin{center}
  {\large\bfseries BỘ GIÁO DỤC VÀ ĐÀO TẠO}\\
  {\large\bfseries TRƯỜNG ĐẠI HỌC ...}\\[2cm]
  {\large HỌ VÀ TÊN SINH VIÊN}\\[3cm]
  {\LARGE\bfseries TÊN ĐỀ TÀI KHOÁ LUẬN}\\[1.5cm]
  {\large KHOÁ LUẬN TỐT NGHIỆP}\\
  Ngành: ...\\[2cm]
  Giảng viên hướng dẫn: ...
  \vfill
  {\large Thành phố ..., năm 2027}
\end{center}
\end{titlepage}
""",
            "chuong/1-mo-dau.tex": r"""\chapter{Mở đầu}
\section{Lý do chọn đề tài}
Trình bày bối cảnh và vấn đề nghiên cứu \citep{fama1970}.

\section{Mục tiêu nghiên cứu}
\begin{itemize}
  \item Mục tiêu thứ nhất.
  \item Mục tiêu thứ hai.
\end{itemize}
""",
            "chuong/2-co-so-ly-thuyet.tex": r"""\chapter{Cơ sở lý thuyết}
Mô hình hồi quy tuyến tính \citep{wooldridge2019}:
\begin{equation}
  y_i = \beta_0 + \beta_1 x_i + \varepsilon_i
  \label{eq:hoi-quy}
\end{equation}
""",
            "chuong/3-ket-qua.tex": r"""\chapter{Kết quả nghiên cứu}
\begin{table}[h]
  \centering
  \caption{Thống kê mô tả}
  \begin{tabular}{lrr}
    \toprule
    Biến & Trung bình & Độ lệch chuẩn \\
    \midrule
    Lợi nhuận & 0,12 & 0,05 \\
    Quy mô & 8,40 & 1,20 \\
    \bottomrule
  \end{tabular}
\end{table}

Kết quả ước lượng phương trình~\eqref{eq:hoi-quy} cho thấy ...
""",
            "tai-lieu.bib": _BIB_MAU,
        },
    },
    "de-cuong": {
        "ten": "Đề cương nghiên cứu",
        "mo_ta": "Đặt vấn đề, câu hỏi nghiên cứu, phương pháp, kế hoạch thực hiện dạng bảng.",
        "nhom": "nghien-cuu",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[12pt,a4paper]{article}
""" + _DAU_XE + r"""
\usepackage[margin=2.5cm]{geometry}
\usepackage{booktabs, tabularx}
\usepackage{enumitem}
\usepackage[hidelinks]{hyperref}

\title{Đề cương nghiên cứu:\\ Tên đề tài}
\author{Người thực hiện \and Người hướng dẫn}
\date{\today}

\begin{document}
\maketitle

\section{Đặt vấn đề}
Vì sao vấn đề này quan trọng, khoảng trống trong các nghiên cứu trước.

\section{Câu hỏi nghiên cứu}
\begin{enumerate}[label=Q\arabic*.]
  \item Câu hỏi thứ nhất?
  \item Câu hỏi thứ hai?
\end{enumerate}

\section{Phương pháp}
Dữ liệu, mẫu, mô hình và cách kiểm định.

\section{Kế hoạch thực hiện}
\begin{tabularx}{\linewidth}{lXr}
  \toprule
  Giai đoạn & Công việc & Thời gian \\
  \midrule
  1 & Tổng quan tài liệu & 4 tuần \\
  2 & Thu thập và làm sạch dữ liệu & 6 tuần \\
  3 & Phân tích, viết báo cáo & 6 tuần \\
  \bottomrule
\end{tabularx}

\section{Kết quả dự kiến}
Những gì nghiên cứu sẽ đóng góp.
\end{document}
"""},
    },
    "bai-bao-hai-cot": {
        "ten": "Bài báo hai cột",
        "mo_ta": "Kiểu hội nghị: tóm tắt, từ khoá, hai cột, hình và bảng trải hết trang.",
        "nhom": "nghien-cuu",
        "trinh": "pdflatex",
        "tep": {
            "main.tex": r"""\documentclass[10pt,twocolumn,a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[margin=1.8cm]{geometry}
\usepackage{amsmath, amssymb}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage[numbers]{natbib}
\usepackage[hidelinks]{hyperref}

\title{\bfseries A Short Title for Your Paper}
\author{First Author\thanks{University. Email: first@example.com} \and Second Author}
\date{}

\begin{document}
\twocolumn[
  \maketitle
  \begin{abstract}
  One paragraph that states the question, the method, the main result and why it matters.
  \end{abstract}
  \noindent\textbf{Keywords:} market efficiency, event study, Vietnam
  \vspace{1em}
]

\section{Introduction}
Prior work \cite{fama1970} shows that ...

\section{Method}
We estimate
\begin{equation}
  r_{it} = \alpha_i + \beta_i r_{mt} + \varepsilon_{it}.
\end{equation}

\begin{table*}[t]
  \centering
  \caption{A wide table spanning both columns.}
  \begin{tabular}{lrrrr}
    \toprule
    Model & $\alpha$ & $\beta$ & $R^2$ & $N$ \\
    \midrule
    (1) & 0.01 & 0.95 & 0.42 & 1{,}200 \\
    (2) & 0.02 & 1.05 & 0.47 & 1{,}200 \\
    \bottomrule
  \end{tabular}
\end{table*}

\section{Results}
Results are in Table~1.

\section{Conclusion}
What we found and what comes next.

\bibliographystyle{plainnat}
\bibliography{refs}
\end{document}
""",
            "refs.bib": _BIB_MAU,
        },
    },
    "tieu-luan-tieng-anh": {
        "ten": "Essay tiếng Anh",
        "mo_ta": "Bài luận tiếng Anh giãn dòng đôi, trích dẫn tác giả năm, danh sách tài liệu kiểu APA.",
        "nhom": "hoc-tap",
        "trinh": "pdflatex",
        "tep": {
            "main.tex": r"""\documentclass[12pt,a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{mathptmx}
\usepackage[margin=2.54cm]{geometry}
\usepackage{setspace}
\usepackage[authoryear,round]{natbib}
\usepackage[hidelinks]{hyperref}
\doublespacing
\setlength{\parindent}{1.27cm}

\begin{document}
\begin{center}
  \textbf{The Title of Your Essay}\\[1em]
  Your Name\\
  Course Code: Course Name\\
  Lecturer Name\\
  \today
\end{center}

\section*{Introduction}
Markets are said to be efficient when prices reflect all available information \citep{fama1970}.
State your argument in one sentence at the end of this paragraph.

\section*{Discussion}
Develop each point with evidence. \citet{wooldridge2019} explains how to test it.

\section*{Conclusion}
Summarise the argument and its implications.

\bibliographystyle{apalike}
\bibliography{references}
\end{document}
""",
            "references.bib": _BIB_MAU,
        },
    },
    "de-thi": {
        "ten": "Đề thi, đề kiểm tra",
        "mo_ta": "Lớp exam: điểm từng câu, bảng điểm, bật tắt đáp án bằng một dòng.",
        "nhom": "hoc-tap",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""% Bỏ dấu % ở dòng dưới để in kèm đáp án.
%\def\coDapAn{}
\ifdefined\coDapAn
  \documentclass[12pt,answers]{exam}
\else
  \documentclass[12pt]{exam}
\fi
""" + _DAU_XE + r"""
\usepackage[margin=2cm]{geometry}
\usepackage{amsmath, amssymb}

\pointpoints{điểm}{điểm}
\renewcommand{\solutiontitle}{\noindent\textbf{Đáp án:}\enspace}
\hqword{Câu}
\hpword{Điểm}
\hsword{Được}
\htword{Tổng}
\firstpageheader{Môn: ...}{}{Thời gian: 60 phút}
\runningheader{}{}{Trang \thepage/\numpages}
\cfoot{}

\begin{document}
\addpoints
\begin{center}
  {\Large\bfseries ĐỀ KIỂM TRA GIỮA KỲ}\\[4pt]
  Họ và tên: \makebox[6cm]{\hrulefill} \quad Lớp: \makebox[3cm]{\hrulefill}
\end{center}

\begin{center}
  \gradetable[h][questions]
\end{center}

\begin{questions}
\question[2] Tính $\displaystyle\lim_{x\to 0}\frac{\sin x}{x}$.
\begin{solution}
Bằng 1.
\end{solution}

\question[3] Chọn đáp án đúng: đạo hàm của $e^{2x}$ là
\begin{choices}
  \choice $e^{2x}$
  \CorrectChoice $2e^{2x}$
  \choice $2xe^{2x}$
  \choice $e^{x}$
\end{choices}

\question[5] Trả lời các ý sau.
\begin{parts}
  \part[2] Định nghĩa giá trị hiện tại ròng (NPV).
  \begin{solution}NPV là tổng giá trị hiện tại của các dòng tiền trừ vốn đầu tư ban đầu.\end{solution}
  \part[3] Tính NPV khi dòng tiền 100 mỗi năm trong 3 năm, lãi suất 10\%, vốn đầu tư 240.
  \begin{solution}$100/1{,}1 + 100/1{,}1^2 + 100/1{,}1^3 - 240 \approx 8{,}69$.\end{solution}
\end{parts}
\end{questions}
\end{document}
"""},
    },
    "ghi-chu-bai-giang": {
        "ten": "Ghi chép bài giảng",
        "mo_ta": "Hộp màu cho định nghĩa, định lý, ví dụ, lưu ý. Hợp để ôn thi.",
        "nhom": "hoc-tap",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[11pt,a4paper]{article}
""" + _DAU_XE + r"""
\usepackage[margin=2cm]{geometry}
\usepackage{amsmath, amssymb}
\usepackage[most]{tcolorbox}
\usepackage[hidelinks]{hyperref}

\newtcolorbox{dinhnghia}[1]{colback=blue!4, colframe=blue!50!black, fonttitle=\bfseries, title={Định nghĩa: #1}}
\newtcolorbox{dinhly}[1]{colback=green!4, colframe=green!40!black, fonttitle=\bfseries, title={Định lý: #1}}
\newtcolorbox{vidu}{colback=orange!5, colframe=orange!70!black, fonttitle=\bfseries, title={Ví dụ}}
\newtcolorbox{luuy}{colback=red!4, colframe=red!60!black, fonttitle=\bfseries, title={Lưu ý}, breakable}

\title{Ghi chép: Tên môn học}
\author{Tên của bạn}
\date{Buổi 1, \today}

\begin{document}
\maketitle
\tableofcontents

\section{Giá trị thời gian của tiền}
\begin{dinhnghia}{Giá trị hiện tại}
Giá trị hôm nay của một khoản tiền nhận được trong tương lai:
\[ PV = \frac{FV}{(1+r)^n}. \]
\end{dinhnghia}

\begin{vidu}
Nhận 110 triệu sau 1 năm, lãi suất 10\%: $PV = 110/1{,}1 = 100$ triệu.
\end{vidu}

\begin{dinhly}{Niên kim}
\[ PV = C \cdot \frac{1 - (1+r)^{-n}}{r}. \]
\end{dinhly}

\begin{luuy}
Lãi suất và kỳ hạn phải cùng đơn vị (năm với năm, tháng với tháng).
\end{luuy}
\end{document}
"""},
    },
    "tom-tat-cong-thuc": {
        "ten": "Tờ tóm tắt công thức",
        "mo_ta": "Ba cột, chữ nhỏ, khổ ngang: gom công thức vào một trang để mang vào phòng thi (nếu được phép).",
        "nhom": "hoc-tap",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[9pt,landscape]{extarticle}
""" + _DAU_XE + r"""
\usepackage[landscape,margin=1cm]{geometry}
\usepackage{amsmath, amssymb}
\usepackage{multicol}
\usepackage{titlesec}
\titleformat{\section}{\normalsize\bfseries}{}{0em}{}[\vspace{-0.6em}\rule{\linewidth}{0.4pt}]
\titlespacing{\section}{0pt}{4pt}{2pt}
\setlength{\parindent}{0pt}
\pagestyle{empty}

\begin{document}
\begin{multicols*}{3}
\section{Đạo hàm}
$(x^n)' = n x^{n-1}$ \quad $(e^x)' = e^x$ \quad $(\ln x)' = 1/x$\\
$(uv)' = u'v + uv'$ \quad $\left(\frac{u}{v}\right)' = \frac{u'v - uv'}{v^2}$

\section{Tích phân}
$\int x^n dx = \frac{x^{n+1}}{n+1} + C$ \quad $\int e^x dx = e^x + C$

\section{Xác suất}
$E[aX+b] = aE[X]+b$\\
$\mathrm{Var}(X) = E[X^2] - E[X]^2$\\
$\mathrm{Cov}(X,Y) = E[XY] - E[X]E[Y]$

\section{Tài chính}
$FV = PV(1+r)^n$\\
$\text{NPV} = \sum_{t=0}^{T} \frac{CF_t}{(1+r)^t}$\\
CAPM: $E[R_i] = R_f + \beta_i (E[R_m] - R_f)$

\section{Thống kê}
$\bar x = \frac{1}{n}\sum x_i$ \quad $s^2 = \frac{1}{n-1}\sum (x_i - \bar x)^2$\\
Khoảng tin cậy: $\bar x \pm z_{\alpha/2}\, s/\sqrt{n}$
\end{multicols*}
\end{document}
"""},
    },
    "bao-cao-thi-nghiem": {
        "ten": "Báo cáo thí nghiệm",
        "mo_ta": "Mục tiêu, dụng cụ, số liệu đo có đơn vị (siunitx), đồ thị vẽ thẳng từ số liệu (pgfplots).",
        "nhom": "hoc-tap",
        "trinh": "xelatex",
        "tep": {
            "main.tex": r"""\documentclass[12pt,a4paper]{article}
""" + _DAU_XE + r"""
\usepackage[margin=2.2cm]{geometry}
\usepackage{amsmath}
\usepackage{siunitx}
\sisetup{output-decimal-marker={,}}
\usepackage{booktabs}
\usepackage{pgfplots}
\pgfplotsset{compat=1.18}

\title{Báo cáo thí nghiệm: Định luật Ohm}
\author{Nhóm 1}
\date{\today}

\begin{document}
\maketitle

\section{Mục tiêu}
Kiểm tra quan hệ tuyến tính giữa hiệu điện thế $U$ và cường độ dòng điện $I$.

\section{Số liệu}
\begin{table}[h]
  \centering
  \begin{tabular}{S[table-format=1.1] S[table-format=1.3]}
    \toprule
    {$U$ (\si{\volt})} & {$I$ (\si{\ampere})} \\
    \midrule
    1.0 & 0.098 \\
    2.0 & 0.201 \\
    3.0 & 0.302 \\
    4.0 & 0.399 \\
    \bottomrule
  \end{tabular}
  \caption{Kết quả đo}
\end{table}

\section{Đồ thị}
\begin{figure}[h]
  \centering
  \begin{tikzpicture}
    \begin{axis}[xlabel={$U$ (V)}, ylabel={$I$ (A)}, grid=major, width=0.7\linewidth]
      \addplot[only marks, mark=*] table {so-lieu.dat};
      \addplot[domain=0:4.5, dashed] {0.1*x};
    \end{axis}
  \end{tikzpicture}
  \caption{$I$ theo $U$, đường nét đứt là $I = U/R$ với $R = \SI{10}{\ohm}$}
\end{figure}

\section{Kết luận}
Điện trở đo được xấp xỉ \SI{10}{\ohm}.
\end{document}
""",
            "so-lieu.dat": "U I\n1.0 0.098\n2.0 0.201\n3.0 0.302\n4.0 0.399\n",
        },
    },
    "bao-cao-phan-tich": {
        "ten": "Báo cáo phân tích cổ phiếu",
        "mo_ta": "Trang đầu có khuyến nghị và giá mục tiêu, bảng tài chính, biểu đồ giá, định giá.",
        "nhom": "cong-viec",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[10.5pt,a4paper]{article}
""" + _DAU_XE + r"""
\usepackage[margin=1.8cm]{geometry}
\usepackage{booktabs, tabularx}
\usepackage{xcolor}
\usepackage[most]{tcolorbox}
\usepackage{pgfplots}
\pgfplotsset{compat=1.18}
\usepackage[hidelinks]{hyperref}
\definecolor{chinh}{HTML}{0B6E4F}

\begin{document}
\noindent{\Huge\bfseries\color{chinh} CÔNG TY ABC (HOSE: ABC)}\\[2pt]
{\large Báo cáo cập nhật \textbullet{} \today}

\vspace{1em}
\begin{tcolorbox}[colback=chinh!6, colframe=chinh, title=Khuyến nghị: MUA \hfill Giá mục tiêu: 45.000 đồng]
\begin{itemize}
  \item Doanh thu quý 3 tăng 18\% so với cùng kỳ nhờ mảng bán lẻ.
  \item Biên lợi nhuận gộp cải thiện lên 24\%.
  \item Định giá P/E dự phóng 9 lần, thấp hơn trung bình ngành.
\end{itemize}
\end{tcolorbox}

\section*{Kết quả kinh doanh}
\begin{tabularx}{\linewidth}{Xrrrr}
  \toprule
  Tỷ đồng & 2024 & 2025 & 2026F & 2027F \\
  \midrule
  Doanh thu & 10.200 & 11.800 & 13.600 & 15.100 \\
  Lợi nhuận gộp & 2.240 & 2.700 & 3.260 & 3.620 \\
  Lợi nhuận sau thuế & 820 & 1.010 & 1.240 & 1.390 \\
  EPS (đồng) & 2.730 & 3.370 & 4.130 & 4.630 \\
  \bottomrule
\end{tabularx}

\section*{Diễn biến giá}
\begin{tikzpicture}
  \begin{axis}[width=\linewidth, height=5cm, xlabel={Tháng}, ylabel={Giá (nghìn đồng)}, grid=major,
               xtick={1,...,12}]
    \addplot[thick, color=chinh] coordinates {(1,30) (2,31) (3,33) (4,32) (5,34) (6,35) (7,34) (8,36) (9,37) (10,36) (11,38) (12,39)};
  \end{axis}
\end{tikzpicture}

\section*{Định giá}
Giá mục tiêu dựa trên bình quân P/E (50\%) và chiết khấu dòng tiền (50\%).

\vfill
\footnotesize\textit{Báo cáo chỉ nhằm mục đích tham khảo, không phải lời khuyên đầu tư.}
\end{document}
"""},
    },
    "trinh-chieu-don-gian": {
        "ten": "Trình chiếu Beamer cơ bản",
        "mo_ta": "Theme mặc định, mục lục tự động, hai cột, khối, hiện dần từng ý.",
        "nhom": "trinh-bay",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[aspectratio=169]{beamer}
""" + _DAU_XE + r"""
\usetheme{Madrid}
\usecolortheme{beaver}

\title{Tên bài thuyết trình}
\subtitle{Môn học hay hội thảo}
\author{Tên của bạn}
\institute{Trường, khoa}
\date{\today}

\begin{document}
\frame{\titlepage}

\begin{frame}{Nội dung}
  \tableofcontents
\end{frame}

\section{Bối cảnh}
\begin{frame}{Bối cảnh}
  \begin{itemize}
    \item<1-> Ý thứ nhất hiện trước.
    \item<2-> Ý thứ hai hiện sau một lần bấm.
    \item<3-> Ý thứ ba.
  \end{itemize}
\end{frame}

\section{Kết quả}
\begin{frame}{Hai cột}
  \begin{columns}
    \column{0.5\textwidth}
    \begin{block}{Điểm chính}
      Lợi nhuận tăng 18\%.
    \end{block}
    \column{0.5\textwidth}
    \begin{alertblock}{Rủi ro}
      Lãi suất có thể tăng.
    \end{alertblock}
  \end{columns}
\end{frame}

\begin{frame}
  \centering\Huge Cảm ơn đã lắng nghe!
\end{frame}
\end{document}
"""},
    },
    "poster": {
        "ten": "Poster khoa học",
        "mo_ta": "Khổ A1 dọc bằng tikzposter: tiêu đề, khối nội dung hai cột, hình và công thức.",
        "nhom": "trinh-bay",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[24pt, a1paper, portrait]{tikzposter}
""" + _DAU_XE + r"""
\usepackage{amsmath}
\usetheme{Simple}

\title{Tên đề tài nghiên cứu}
\author{Tác giả 1, Tác giả 2}
\institute{Trường Đại học ...}

\begin{document}
\maketitle

\begin{columns}
  \column{0.5}
  \block{Giới thiệu}{
    Vấn đề nghiên cứu và vì sao nó quan trọng.
  }
  \block{Phương pháp}{
    \[ y_i = \beta_0 + \beta_1 x_i + \varepsilon_i \]
    Dữ liệu 500 doanh nghiệp niêm yết, giai đoạn 2015--2025.
  }

  \column{0.5}
  \block{Kết quả}{
    \begin{itemize}
      \item Kết quả thứ nhất.
      \item Kết quả thứ hai.
    \end{itemize}
  }
  \block{Kết luận}{
    Thông điệp chính trong một câu.
  }
\end{columns}

\note[targetoffsetx=8cm, targetoffsety=-4cm]{Liên hệ: email@example.com}
\end{document}
"""},
    },
    "so-do-tikz": {
        "ten": "Sơ đồ TikZ",
        "mo_ta": "Lưu đồ các bước có mũi tên, xuất ra một hình PDF vừa khít để chèn vào bài khác.",
        "nhom": "khac",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[border=8pt]{standalone}
\usepackage{fontspec}
\usepackage{tikz}
\usetikzlibrary{positioning, arrows.meta, shapes.geometric}

\begin{document}
\begin{tikzpicture}[
  node distance=10mm and 16mm,
  buoc/.style={rectangle, rounded corners, draw, fill=blue!8, minimum width=34mm, minimum height=9mm, align=center},
  hoi/.style={diamond, aspect=2, draw, fill=orange!12, align=center, inner sep=1pt},
  >={Stealth[length=3mm]}
]
  \node[buoc] (dau) {Thu thập dữ liệu};
  \node[buoc, below=of dau] (sach) {Làm sạch dữ liệu};
  \node[hoi, below=of sach] (du) {Đủ quan sát?};
  \node[buoc, below=of du] (mo) {Ước lượng mô hình};
  \node[buoc, right=of du] (them) {Thu thập thêm};

  \draw[->] (dau) -- (sach);
  \draw[->] (sach) -- (du);
  \draw[->] (du) -- node[left] {Có} (mo);
  \draw[->] (du) -- node[above] {Không} (them);
  \draw[->] (them) |- (dau);
\end{tikzpicture}
\end{document}
"""},
    },
    "ma-nguon-thuat-toan": {
        "ten": "Mã nguồn và thuật toán",
        "mo_ta": "Tô màu mã Python, mã giả đánh số dòng, hợp cho bài tập lập trình.",
        "nhom": "hoc-tap",
        "trinh": "xelatex",
        "tep": {
            "main.tex": r"""\documentclass[11pt,a4paper]{article}
""" + _DAU_XE + r"""
\usepackage[margin=2cm]{geometry}
\usepackage{xcolor}
\usepackage{listings}
\usepackage{algorithm}
\usepackage{algpseudocode}

\lstset{
  language=Python, basicstyle=\ttfamily\small, numbers=left, numberstyle=\tiny\color{gray},
  keywordstyle=\color{blue!70!black}\bfseries, commentstyle=\color{green!50!black}\itshape,
  stringstyle=\color{red!60!black}, frame=single, breaklines=true, showstringspaces=false
}
\floatname{algorithm}{Thuật toán}
\renewcommand{\lstlistingname}{Mã}

\begin{document}
\section{Mã giả}
\begin{algorithm}[h]
\caption{Tìm kiếm nhị phân}
\begin{algorithmic}[1]
\Function{TimKiem}{$A, x$}
  \State $trai \gets 0$, $phai \gets |A| - 1$
  \While{$trai \le phai$}
    \State $giua \gets \lfloor (trai + phai)/2 \rfloor$
    \If{$A[giua] = x$} \State \Return $giua$
    \ElsIf{$A[giua] < x$} \State $trai \gets giua + 1$
    \Else \State $phai \gets giua - 1$
    \EndIf
  \EndWhile
  \State \Return $-1$
\EndFunction
\end{algorithmic}
\end{algorithm}

\section{Mã Python}
\lstinputlisting[caption={Tìm kiếm nhị phân}]{tim_kiem.py}
\end{document}
""",
            "tim_kiem.py": """def tim_kiem(a, x):
    # Trả về vị trí của x trong danh sách đã sắp xếp a, hoặc -1.
    trai, phai = 0, len(a) - 1
    while trai <= phai:
        giua = (trai + phai) // 2
        if a[giua] == x:
            return giua
        if a[giua] < x:
            trai = giua + 1
        else:
            phai = giua - 1
    return -1


print(tim_kiem([1, 3, 5, 7, 9], 7))
""",
        },
    },
    "sach": {
        "ten": "Sách, giáo trình",
        "mo_ta": "Lớp book: phần, chương, lời nói đầu, phụ lục, mục lục và chỉ mục chương ở đầu trang.",
        "nhom": "khac",
        "trinh": "xelatex",
        "tep": {
            "main.tex": r"""\documentclass[11pt,a4paper]{book}
""" + _DAU_XE + r"""
\usepackage[margin=2.5cm]{geometry}
\usepackage{amsmath}
\usepackage[hidelinks]{hyperref}

\title{Tên cuốn sách}
\author{Tác giả}
\date{2027}

\begin{document}
\frontmatter
\maketitle
\chapter{Lời nói đầu}
Cuốn sách dành cho ai và đọc thế nào.
\tableofcontents

\mainmatter
\part{Nền tảng}
\include{chuong/1}
\include{chuong/2}

\appendix
\chapter{Bảng tra}
Nội dung phụ lục.

\backmatter
\end{document}
""",
            "chuong/1.tex": r"""\chapter{Chương mở đầu}
\section{Một mục}
Nội dung chương 1.
""",
            "chuong/2.tex": r"""\chapter{Chương tiếp theo}
\section{Một mục khác}
Nội dung chương 2.
""",
        },
    },
    "cv-hai-cot": {
        "ten": "CV hai cột",
        "mo_ta": "Cột trái kỹ năng và liên hệ có nền màu, cột phải kinh nghiệm và học vấn.",
        "nhom": "cong-viec",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[10pt,a4paper]{article}
\usepackage{fontspec}
\usepackage[margin=0cm]{geometry}
\usepackage{xcolor}
\usepackage{tikz}
\usepackage{enumitem}
\usepackage[hidelinks]{hyperref}
\definecolor{nen}{HTML}{1F3A5F}
\setlist{nosep, leftmargin=1em}
\pagestyle{empty}
\setlength{\parindent}{0pt}

\newcommand{\tieude}[1]{\vspace{10pt}{\large\bfseries #1}\par\vspace{2pt}\hrule\vspace{6pt}}
\newcommand{\viec}[4]{\textbf{#1} \hfill {\small #2}\par\textit{#3}\par\vspace{2pt}#4\par\vspace{6pt}}

\begin{document}
\begin{tikzpicture}[remember picture, overlay]
  \fill[nen] (current page.north west) rectangle ([xshift=6.6cm]current page.south west);
\end{tikzpicture}
\begin{minipage}[t][\paperheight][t]{6.6cm}
  \vspace{1.4cm}
  \hspace{0.8cm}\begin{minipage}{5cm}
  \color{white}
  {\huge\bfseries Your Name}\par\vspace{4pt}
  Business Student\par
  \tieude{Contact}
  email@example.com\par +84 000 000 000\par Ho Chi Minh City
  \tieude{Skills}
  \begin{itemize}
    \item Financial modelling
    \item Python, SQL, Excel
    \item \LaTeX
  \end{itemize}
  \tieude{Languages}
  Vietnamese (native)\par English (IELTS 8.0)
  \end{minipage}
\end{minipage}%
\hspace{0.8cm}%
\begin{minipage}[t]{12.4cm}
  \vspace{1.4cm}
  \tieude{Experience}
  \viec{Investment Analyst Intern}{06/2026 -- 08/2026}{ABC Securities}{
    \begin{itemize}
      \item Built a valuation model for 12 listed retailers.
      \item Wrote three equity research notes.
    \end{itemize}}
  \tieude{Education}
  \viec{Bachelor of Business}{2024 -- 2028}{University Name}{GPA 3.8/4.0}
  \tieude{Projects}
  \viec{Market efficiency study}{2026}{Research assistant}{Event study on 300 Vietnamese stocks.}
\end{minipage}
\end{document}
"""},
    },
    "thu-xin-viec": {
        "ten": "Cover letter",
        "mo_ta": "Thư xin việc tiếng Anh một trang, có khối thông tin người gửi và người nhận.",
        "nhom": "cong-viec",
        "trinh": "pdflatex",
        "tep": {"main.tex": r"""\documentclass[11pt,a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[margin=2.5cm]{geometry}
\usepackage[hidelinks]{hyperref}
\setlength{\parindent}{0pt}
\setlength{\parskip}{8pt}
\pagestyle{empty}

\begin{document}
\textbf{Your Name}\\
Ho Chi Minh City \textbullet{} email@example.com \textbullet{} +84 000 000 000

\today

Hiring Manager\\
Company Name\\
Address

Dear Hiring Manager,

I am applying for the \textbf{Analyst Intern} position at Company Name. Say in one sentence why you fit.

In my internship at ABC Securities, I built a valuation model for 12 listed retailers. Give one or two concrete results.

I would welcome the chance to discuss how I can contribute. Thank you for your time.

Sincerely,\\[2em]
Your Name
\end{document}
"""},
    },
    "don-hanh-chinh": {
        "ten": "Đơn, văn bản hành chính",
        "mo_ta": "Quốc hiệu, tiêu ngữ, kính gửi, nội dung và chữ ký. Dùng cho đơn xin phép, đơn đề nghị.",
        "nhom": "cong-viec",
        "trinh": "xelatex",
        "tep": {"main.tex": r"""\documentclass[12pt,a4paper]{article}
\usepackage{fontspec}
\usepackage[vietnamese]{babel}
\usepackage[left=3cm,right=2cm,top=2cm,bottom=2cm]{geometry}
% Phông Times kiểu văn bản hành chính. Gọi theo tên file để máy chủ nào cũng tìm thấy.
\setmainfont{texgyretermes}[Extension=.otf, UprightFont=*-regular, BoldFont=*-bold,
  ItalicFont=*-italic, BoldItalicFont=*-bolditalic]
\setlength{\parindent}{1cm}
\pagestyle{empty}

\begin{document}
\fontsize{13pt}{19pt}\selectfont
\begin{center}
  \textbf{CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM}\\
  \textbf{Độc lập -- Tự do -- Hạnh phúc}\\[-6pt]
  \rule{5.5cm}{0.5pt}
\end{center}

\hfill\textit{Thành phố ..., ngày \the\day{} tháng \the\month{} năm \the\year}

\begin{center}
  {\large\bfseries ĐƠN XIN PHÉP}
\end{center}

\noindent\hspace{2cm}Kính gửi: Ban Giám hiệu Trường ...

Tôi tên là: ..., sinh ngày ..., mã số sinh viên: ..., lớp: ...

Nay tôi làm đơn này kính xin ... với lý do: ...

Tôi xin cam đoan thực hiện đúng quy định của nhà trường. Kính mong Ban Giám hiệu xem xét và chấp thuận.

\vspace{1cm}
\hfill\begin{minipage}{7cm}
  \centering
  \textbf{Người làm đơn}\\
  \textit{(Ký và ghi rõ họ tên)}\\[2.5cm]
  Nguyễn Văn A
\end{minipage}
\end{document}
"""},
    },
}
