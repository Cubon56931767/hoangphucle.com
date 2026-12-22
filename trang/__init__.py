"""Các trang của hoangphucle.com, mỗi khu một module.

app.py là lõi (cấu hình, cơ sở dữ liệu, bảo vệ, hàm dùng chung) và gọi nap_het() ở cuối file. Mỗi module dùng
`from app import ...` cho những gì nhiều khu cùng dùng, và đăng ký đường dẫn bằng `@app.get` như cũ, nên tên trang trong
url_for (template) không đổi. Hàm chỉ một khu dùng thì nằm trong module của khu đó; hàm hai khu trở lên dùng thì ở app.py.
"""
import importlib

KHU = (
    "chinh",
    "choi",
    "choi_san_ao",
    "du_lich",
    "ghi_chep",
    "ho_so",
    "hoi_tro_ly",
    "khac",
    "latex",
    "quan_tri_latex",
    "lich_hen",
    "luyen_code",
    "may_doc",
    "nhan_bai",
    "phan_tich_bai",
    "quan_tri",
    "quan_tri_ho_so",
    "quan_tri_tai_chinh",
    "tham_khao",
    "tai_khoan",
    "the_gioi",
    "thi_truong",
    "thu_vien",
    "trang_khach",
    "quan_tri_trang_khach",
    "ve_may_bay",
)


def nap_het():
    """Nhập mọi module trang để chúng đăng ký đường dẫn với app. Trả về các module, theo thứ tự KHU."""
    return [importlib.import_module(f"trang.{name}") for name in KHU]
