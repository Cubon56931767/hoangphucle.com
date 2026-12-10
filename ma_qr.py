"""Mã QR viết bằng Python thuần, dựng thành SVG trên máy chủ, không cần thư viện ngoài.

Dùng cho trang trình chiếu bài phân tích: trang cuối có mã QR dẫn tới bài, để người ngồi dưới lớp quét bằng điện thoại.
Chỉ làm đúng phần cần: chế độ byte (UTF-8), phiên bản 1 đến 10 (tối đa 271 byte ở mức sửa lỗi L), mức sửa lỗi M
(chịu được khoảng 15% hỏng) và L khi chuỗi quá dài cho M. Chuỗi dài hơn nữa thì trả None, trang hiện địa chỉ chữ to.

Các bước theo chuẩn ISO/IEC 18004: mã hoá dữ liệu, thêm mã sửa lỗi Reed-Solomon theo từng khối rồi xen kẽ các khối,
đặt các mẫu cố định (ô định vị, ô căn chỉnh, đường nhịp), đặt dữ liệu theo đường zíc zắc, thử 8 mặt nạ và chọn mặt nạ
có điểm phạt thấp nhất, sau cùng ghi thông tin định dạng (và thông tin phiên bản từ phiên bản 7).
"""
from markupsafe import Markup, escape

# Mức sửa lỗi: bit định dạng theo chuẩn.
LEVEL_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}
# Bảng khối Reed-Solomon theo phiên bản và mức: (số mã sửa lỗi mỗi khối, [(số khối, số mã dữ liệu mỗi khối), ...]).
BLOCKS = {
    1: {"L": (7, [(1, 19)]), "M": (10, [(1, 16)])},
    2: {"L": (10, [(1, 34)]), "M": (16, [(1, 28)])},
    3: {"L": (15, [(1, 55)]), "M": (26, [(1, 44)])},
    4: {"L": (20, [(1, 80)]), "M": (18, [(2, 32)])},
    5: {"L": (26, [(1, 108)]), "M": (24, [(2, 43)])},
    6: {"L": (18, [(2, 68)]), "M": (16, [(4, 27)])},
    7: {"L": (20, [(2, 78)]), "M": (18, [(4, 31)])},
    8: {"L": (24, [(2, 97)]), "M": (22, [(2, 38), (2, 39)])},
    9: {"L": (30, [(2, 116)]), "M": (22, [(3, 36), (2, 37)])},
    10: {"L": (18, [(2, 68), (2, 69)]), "M": (26, [(4, 43), (1, 44)])},
}
VERSION_MAX = max(BLOCKS)
QUIET = 4  # Lề trắng quanh mã, 4 ô theo chuẩn: thiếu lề thì nhiều máy quét không nhận.

# Bảng mũ và logarit trong trường GF(256), đa thức nguyên thuỷ x^8 + x^4 + x^3 + x^2 + 1 (0x11D).
_EXP = [0] * 512
_LOG = [0] * 256
_value = 1
for _power in range(255):
    _EXP[_power] = _value
    _LOG[_value] = _power
    _value <<= 1
    if _value & 0x100:
        _value ^= 0x11D
for _power in range(255, 512):
    _EXP[_power] = _EXP[_power - 255]


def _multiply(a, b):
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _generator(degree):
    """Đa thức sinh (x - a^0)(x - a^1)...(x - a^(degree-1)), hệ số bậc cao trước."""
    poly = [1]
    for power in range(degree):
        poly = [a ^ _multiply(b, _EXP[power]) for a, b in zip(poly + [0], [0] + poly)]
    return poly


def reed_solomon(data, degree):
    """Mã sửa lỗi của một khối: phần dư khi chia data * x^degree cho đa thức sinh."""
    generator = _generator(degree)
    rest = list(data) + [0] * degree
    for index in range(len(data)):
        factor = rest[index]
        if factor:
            for offset in range(1, degree + 1):
                rest[index + offset] ^= _multiply(generator[offset], factor)
    return rest[len(data):]


def size_of(version):
    return version * 4 + 17


def capacity(version, level):
    """Số byte dữ liệu tối đa ở chế độ byte."""
    _, groups = BLOCKS[version][level]
    data_bits = sum(count * words for count, words in groups) * 8
    count_bits = 8 if version < 10 else 16
    return (data_bits - 4 - count_bits) // 8


def _alignment_positions(version):
    if version == 1:
        return []
    count = version // 7 + 2
    step = (version * 8 + count * 3 + 5) // (count * 4 - 4) * 2
    size = size_of(version)
    return [6] + sorted(size - 7 - index * step for index in range(count - 1))


def _bch(value, generator, width):
    """Phần dư BCH: value dịch trái width bit rồi chia cho generator."""
    rest = value << width
    top = generator.bit_length() - 1
    for shift in range(rest.bit_length() - 1, top - 1, -1):
        if rest >> shift & 1:
            rest ^= generator << (shift - top)
    return rest


def format_bits(level, mask):
    data = LEVEL_BITS[level] << 3 | mask
    return (data << 10 | _bch(data, 0x537, 10)) ^ 0x5412


def version_bits(version):
    return version << 12 | _bch(version, 0x1F25, 12)


def _codewords(data, version, level):
    """Dữ liệu đã mã hoá, cộng mã sửa lỗi, xen kẽ theo khối như chuẩn quy định."""
    ec_words, groups = BLOCKS[version][level]
    total = sum(count * words for count, words in groups)
    bits = [0, 1, 0, 0]  # Chế độ byte.
    count_bits = 8 if version < 10 else 16
    bits += [len(data) >> shift & 1 for shift in range(count_bits - 1, -1, -1)]
    for byte in data:
        bits += [byte >> shift & 1 for shift in range(7, -1, -1)]
    bits += [0] * min(4, total * 8 - len(bits))  # Ký hiệu kết thúc.
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[index:index + 8])), 2) for index in range(0, len(bits), 8)]
    pad = 0
    while len(words) < total:
        words.append((0xEC, 0x11)[pad % 2])
        pad += 1
    blocks, start = [], 0
    for count, size in groups:
        for _ in range(count):
            blocks.append(words[start:start + size])
            start += size
    corrections = [reed_solomon(block, ec_words) for block in blocks]
    result = []
    for index in range(max(len(block) for block in blocks)):
        result += [block[index] for block in blocks if index < len(block)]
    for index in range(ec_words):
        result += [correction[index] for correction in corrections]
    return result


class _Grid:
    def __init__(self, version):
        self.version = version
        self.size = size_of(version)
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.fixed = [[False] * self.size for _ in range(self.size)]

    def put(self, row, column, dark):
        self.dark[row][column] = bool(dark)
        self.fixed[row][column] = True

    def patterns(self):
        size = self.size
        for index in range(size):  # Đường nhịp.
            self.put(6, index, index % 2 == 0)
            self.put(index, 6, index % 2 == 0)
        for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):  # Ba ô định vị kèm viền trắng.
            for row in range(-1, 8):
                for column in range(-1, 8):
                    y, x = top + row, left + column
                    if 0 <= y < size and 0 <= x < size:
                        ring = max(abs(row - 3), abs(column - 3))
                        self.put(y, x, ring != 2 and ring != 4)
        spots = _alignment_positions(self.version)
        last = len(spots) - 1
        for i, y in enumerate(spots):
            for j, x in enumerate(spots):
                if (i, j) in ((0, 0), (0, last), (last, 0)):
                    continue  # Ba góc trùng ô định vị.
                for row in range(-2, 3):
                    for column in range(-2, 3):
                        self.put(y + row, x + column, max(abs(row), abs(column)) != 1)
        self.format_area(0)
        if self.version >= 7:
            bits = version_bits(self.version)
            for index in range(18):
                dark = bits >> index & 1
                a, b = size - 11 + index % 3, index // 3
                self.put(b, a, dark)
                self.put(a, b, dark)

    def format_area(self, bits):
        """Ghi 15 bit định dạng vào hai chỗ (lúc đầu ghi 0 để giữ chỗ), cộng ô tối cố định."""
        size = self.size
        for index in range(6):
            self.put(index, 8, bits >> index & 1)
        self.put(7, 8, bits >> 6 & 1)
        self.put(8, 8, bits >> 7 & 1)
        self.put(8, 7, bits >> 8 & 1)
        for index in range(9, 15):
            self.put(8, 14 - index, bits >> index & 1)
        for index in range(8):
            self.put(8, size - 1 - index, bits >> index & 1)
        for index in range(8, 15):
            self.put(size - 15 + index, 8, bits >> index & 1)
        self.put(size - 8, 8, True)

    def place(self, words):
        size, bit = self.size, 0
        total = len(words) * 8
        right = size - 1
        while right >= 1:
            if right == 6:
                right = 5  # Bỏ qua cột của đường nhịp dọc.
            upward = (right + 1) & 2 == 0
            for step in range(size):
                row = size - 1 - step if upward else step
                for column in (right, right - 1):
                    if not self.fixed[row][column]:
                        if bit < total:
                            self.dark[row][column] = bool(words[bit >> 3] >> (7 - (bit & 7)) & 1)
                        bit += 1
            right -= 2


MASKS = (
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: r * c % 2 + r * c % 3 == 0,
    lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0,
)


def _masked(grid, mask):
    rule = MASKS[mask]
    return [[grid.dark[row][column] ^ (not grid.fixed[row][column] and rule(row, column))
             for column in range(grid.size)] for row in range(grid.size)]


def penalty(matrix):
    """Điểm phạt theo bốn luật của chuẩn: dãy cùng màu dài, khối 2x2, mẫu giống ô định vị, tỷ lệ ô tối lệch 50%."""
    size = len(matrix)
    score = 0
    lines = matrix + [list(column) for column in zip(*matrix)]
    for line in lines:
        run, previous = 0, None
        for cell in line:
            if cell == previous:
                run += 1
            else:
                if run >= 5:
                    score += run - 2
                run, previous = 1, cell
        if run >= 5:
            score += run - 2
        text = "".join("1" if cell else "0" for cell in line)
        for pattern in ("10111010000", "00001011101"):
            start = text.find(pattern)
            while start != -1:
                score += 40
                start = text.find(pattern, start + 1)
    for row in range(size - 1):
        for column in range(size - 1):
            cell = matrix[row][column]
            if cell == matrix[row][column + 1] == matrix[row + 1][column] == matrix[row + 1][column + 1]:
                score += 3
    dark = sum(map(sum, matrix))
    score += abs(dark * 20 - size * size * 10) // (size * size) * 10
    return score


def encode(text, levels=("M", "L")):
    """Ma trận ô (True là ô tối) của mã QR chứa text. Quá dài thì None."""
    data = text.encode("utf-8")
    for level in levels:
        for version in range(1, VERSION_MAX + 1):
            if len(data) <= capacity(version, level):
                return _build(data, version, level)
    return None


def _build(data, version, level):
    grid = _Grid(version)
    grid.patterns()
    grid.place(_codewords(data, version, level))
    best = None
    for mask in range(8):
        grid.format_area(format_bits(level, mask))
        matrix = _masked(grid, mask)
        score = penalty(matrix)
        if best is None or score < best[0]:
            best = (score, mask, matrix)
    return best[2]


def svg(text, label=""):
    """Mã QR dạng SVG: nền trắng, ô đen (máy quét đọc kém mã đảo màu, nên giao diện tối cũng giữ nền trắng).
    Mỗi dãy ô tối liền nhau trên một hàng là một nét trong cùng một path. Chuỗi quá dài thì None."""
    matrix = encode(text)
    if matrix is None:
        return None
    size = len(matrix)
    full = size + QUIET * 2
    strokes = []
    for row, cells in enumerate(matrix):
        column = 0
        while column < size:
            if cells[column]:
                start = column
                while column < size and cells[column]:
                    column += 1
                strokes.append(f"M{start + QUIET},{row + QUIET}h{column - start}v1h-{column - start}z")
            else:
                column += 1
    named = f' aria-label="{escape(label)}"' if label else ' aria-hidden="true"'
    return Markup(
        f'<svg class="ma-qr" viewBox="0 0 {full} {full}" xmlns="http://www.w3.org/2000/svg" role="img"{named} '
        f'shape-rendering="crispEdges"><rect width="{full}" height="{full}" fill="#ffffff"/>'
        f'<path d="{"".join(strokes)}" fill="#000000"/></svg>'
    )
