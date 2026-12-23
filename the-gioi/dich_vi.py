"""Sửa chữ tiếng Việt của Bảng tin thế giới mà không build lại World Monitor.

Bản dịch tiếng Việt gốc (src/locales/vi.json) được dịch máy, nghe cứng. vi-sua.json ghi cặp
"chữ đang có" -> "chữ sửa lại" cho vài trăm chữ hay gặp nhất (tên bảng, lớp bản đồ, nút, trạng thái), theo cách báo
tài chính và thời sự Việt hay viết. Script tìm file JS của gói tiếng Việt trong thư mục assets lấy từ image gốc,
thay đúng từng chuỗi (so trọn chuỗi kèm dấu ngoặc kép, nên không đụng chuỗi khác chứa nó), rồi ghi bản sửa ra thư mục khác.

Cách dùng:  python3 dich_vi.py <thư mục assets gốc> <vi-sua.json> <thư mục ra>
"""
import json
import sys
from pathlib import Path

# Một chuỗi chắc chắn chỉ có trong gói tiếng Việt, để nhận ra file đó.
DAU_HIEU = ("Tin tức Trực tiếp", "Bất ổn Quốc gia")


def bien_the(text):
    """Chuỗi JSON có thể nằm trong JS dưới ba dạng: "..." thường, bên trong JSON.parse('...') (gạch chéo nhân đôi), hay literal
    nháy đơn '...' (bộ nén dùng khi chuỗi có dấu ngoặc kép). Luôn trả đủ ba dạng để cặp chữ cũ, mới khớp theo vị trí."""
    thuong = json.dumps(text, ensure_ascii=False)
    trong_parse = thuong.replace("\\", "\\\\").replace("'", "\\'")
    nhay_don = "'" + thuong[1:-1].replace('\\"', '"').replace("'", "\\'") + "'"
    return [thuong, trong_parse, nhay_don]


def sua(noi_dung, cap):
    trung = 0
    for cu, moi in cap.items():
        for a, b in zip(bien_the(cu), bien_the(moi)):
            if a in noi_dung:
                noi_dung = noi_dung.replace(a, b)
                trung += 1
                break
    return noi_dung, trung


def main(argv):
    if len(argv) != 4:
        raise SystemExit(__doc__)
    goc, ra = Path(argv[1]), Path(argv[3])
    cap = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
    ra.mkdir(parents=True, exist_ok=True)
    tim_thay = 0
    for path in sorted(goc.rglob("*.js")):
        text = path.read_text(encoding="utf-8", errors="strict")
        if not any(json.dumps(d, ensure_ascii=False) in text for d in DAU_HIEU):
            continue
        moi, trung = sua(text, cap)
        print(f"{path.name}: thay {trung}/{len(cap)} chuỗi")
        if trung < len(cap) // 2:
            raise SystemExit("Khớp quá ít, có thể gói tiếng Việt đã đổi dạng; không ghi gì.")
        dich = ra / path.relative_to(goc)
        dich.parent.mkdir(parents=True, exist_ok=True)
        dich.write_text(moi, encoding="utf-8")
        tim_thay += 1
    if not tim_thay:
        raise SystemExit("Không tìm thấy file gói tiếng Việt trong assets.")


if __name__ == "__main__":
    main(sys.argv)
