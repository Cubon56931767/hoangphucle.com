"""Tải bộ Python chạy trong trình duyệt (Pyodide) cho trang /trang-khach/luyen-code/ (trang/luyen_code.py).

    .venv/bin/python lay_pyodide.py                 # tải bản phát hành trên GitHub (khoảng 410 MB, không ghi cả file ra đĩa)
    .venv/bin/python lay_pyodide.py <file.tar.bz2>  # dùng file đã tải sẵn

Chỉ giữ phần trang cần (khoảng 45 MB) trong data/pyodide/<bản>/: lõi Pyodide, numpy, pandas, matplotlib, scikit-learn và
các gói chúng dựa vào, kèm goi.json liệt kê file. Mã SHA-256 của file phát hành phải khớp SHA256, từng gói phải khớp mã
trong pyodide-lock.json. Chạy lại thì thay cả thư mục bản đó một lượt. Muốn lên bản mới: đổi BAN và SHA256, chạy lại.
"""
import gzip
import hashlib
import json
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

BAN = "0.29.5"
SHA256 = "7ae170fe06a68d11f15cbf77fc78488b4712cfbfade81c87e9b4010973cd67c8"
NGUON = f"https://github.com/pyodide/pyodide/releases/download/{BAN}/pyodide-{BAN}.tar.bz2"
RA = Path(__file__).resolve().parent / "data" / "pyodide"
LOI = ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")
# Nhóm gói: "nen" tải ngay khi mở trang, "sklearn" chỉ tải khi code có dùng tới.
NHOM = {"nen": ("numpy", "pandas", "matplotlib"), "sklearn": ("scikit-learn",)}
# File nén được thì nén gzip sẵn, trình duyệt tự giải nén (DecompressionStream). Gói .whl và .zip vốn đã nén.
NEN = {".js", ".wasm", ".json"}


class DocKemMa:
    """Đọc luồng và tính SHA-256 cùng lúc."""

    def __init__(self, luong):
        self.luong, self.ma = luong, hashlib.sha256()

    def read(self, n=-1):
        khoi = self.luong.read(n)
        self.ma.update(khoi)
        return khoi


def can_goi(goi, ten, da_co):
    if ten not in da_co:
        da_co.append(ten)
        for t in goi[ten]["depends"]:
            can_goi(goi, t, da_co)
    return da_co


def lay(luong, tam):
    """Giải nén những file có thể cần vào tam, trả về mã SHA-256 của cả luồng."""
    doc = DocKemMa(luong)
    with tarfile.open(fileobj=doc, mode="r|bz2") as tar:
        for muc in tar:
            ten = Path(muc.name).name
            if muc.isfile() and (ten in LOI or ten.endswith(".whl")):
                with open(tam / ten, "wb") as f:
                    shutil.copyfileobj(tar.extractfile(muc), f)
    while doc.read(1 << 20):
        pass
    return doc.ma.hexdigest()


def dung(tam, ra, ban=BAN):
    """Từ các file đã giải nén, chép phần cần vào ra/ và ghi goi.json."""
    goi = json.loads((tam / "pyodide-lock.json").read_text("utf-8"))["packages"]
    da_co, nhom = [], {}
    for ten_nhom, goc in NHOM.items():
        truoc = list(da_co)
        for g in goc:
            can_goi(goi, g, da_co)
        nhom[ten_nhom] = []
        for ten in da_co:
            if ten in truoc:
                continue
            tep = goi[ten]["file_name"]
            if hashlib.sha256((tam / tep).read_bytes()).hexdigest() != goi[ten]["sha256"]:
                raise SystemExit(f"SAI: {tep} không khớp mã SHA-256 trong pyodide-lock.json.")
            nhom[ten_nhom].append(tep)
    nhom["nen"] = list(LOI) + nhom["nen"]
    ra.mkdir(parents=True)
    ke = {"ban": ban, "nhom": {}}
    for ten_nhom, ds in nhom.items():
        ke["nhom"][ten_nhom] = []
        for ten in ds:
            du_lieu = (tam / ten).read_bytes()
            nen = Path(ten).suffix in NEN
            if nen:
                du_lieu = gzip.compress(du_lieu, 9, mtime=0)
            tep = ten + (".gz.bin" if nen else ".bin")
            (ra / tep).write_bytes(du_lieu)
            ke["nhom"][ten_nhom].append({"ten": ten, "tep": tep, "byte": len(du_lieu), "gz": nen})
    (ra / "goi.json").write_text(json.dumps(ke, ensure_ascii=False, indent=1), "utf-8")


def main():
    RA.mkdir(parents=True, exist_ok=True)
    tam, moi, dich = RA / ".tam", RA / ".moi", RA / BAN
    for thu_muc in (tam, moi):
        shutil.rmtree(thu_muc, ignore_errors=True)
    tam.mkdir()
    try:
        if len(sys.argv) > 1:
            with open(sys.argv[1], "rb") as f:
                ma = lay(f, tam)
        else:
            print(f"Đang tải {NGUON} ...", flush=True)
            with urllib.request.urlopen(NGUON, timeout=60) as f:
                ma = lay(f, tam)
        if ma != SHA256:
            raise SystemExit(f"SAI: file phát hành có mã {ma}, không khớp. Chưa đổi gì.")
        dung(tam, moi)
        shutil.rmtree(dich, ignore_errors=True)
        moi.rename(dich)
    finally:
        shutil.rmtree(tam, ignore_errors=True)
        shutil.rmtree(moi, ignore_errors=True)
    tong = sum(p.stat().st_size for p in dich.iterdir())
    print(f"Xong: {dich} ({tong / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
