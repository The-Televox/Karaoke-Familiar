"""Pure-Python QR Code SVG generator (ISO/IEC 18004, Byte mode, ECC Level M, Versions 1-6).

Zero external dependencies. Supports UTF-8 strings up to 106 bytes (more than enough
for local LAN URLs like http://192.168.1.20:8000/mobile).
"""

from __future__ import annotations

# Version parameters for ECC Level M:
# (version, total_codewords, ec_codewords_per_block, num_blocks, data_capacity_bytes, alignment_centers)
_VERSION_TABLE = [
    (1, 26, 10, 1, 14, []),
    (2, 44, 16, 1, 26, [6, 18]),
    (3, 70, 26, 1, 42, [6, 22]),
    (4, 100, 18, 2, 62, [6, 26]),
    (5, 134, 24, 2, 84, [6, 30]),
    (6, 172, 16, 4, 106, [6, 34]),
]

# Precompute GF(256) log/exp tables with primitive polynomial 0x11D
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        next_poly = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coeff in enumerate(poly):
            next_poly[j] ^= coeff
            next_poly[j + 1] ^= _gf_mul(coeff, root)
        poly = next_poly
    return poly


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator_poly(ec_len)
    msg = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = msg[i]
        if coef != 0:
            for j in range(1, len(gen)):
                msg[i + j] ^= _gf_mul(gen[j], coef)
    return msg[len(data) :]


def _encode_data(payload: bytes) -> tuple[int, list[int], list[int]]:
    for version, total_cw, ec_per_block, num_blocks, cap_bytes, align in _VERSION_TABLE:
        if len(payload) <= cap_bytes:
            data_cw = total_cw - ec_per_block * num_blocks
            bits: list[int] = []

            def add_bits(val: int, length: int) -> None:
                for shift in range(length - 1, -1, -1):
                    bits.append((val >> shift) & 1)

            # Mode indicator: Byte mode = 0100
            add_bits(0b0100, 4)
            # Character count indicator (8 bits for versions 1-9)
            add_bits(len(payload), 8)
            for b in payload:
                add_bits(b, 8)

            max_bits = data_cw * 8
            # Terminator (up to 4 zero bits)
            term = min(4, max_bits - len(bits))
            add_bits(0, term)
            # Pad to byte boundary
            while len(bits) % 8 != 0:
                bits.append(0)

            codewords = []
            for i in range(0, len(bits), 8):
                byte = 0
                for b in bits[i : i + 8]:
                    byte = (byte << 1) | b
                codewords.append(byte)

            # Pad codewords alternating 0xEC, 0x11
            pad_bytes = (0xEC, 0x11)
            pad_idx = 0
            while len(codewords) < data_cw:
                codewords.append(pad_bytes[pad_idx % 2])
                pad_idx += 1

            # Split into blocks and compute Reed-Solomon ECC
            block_size = data_cw // num_blocks
            data_blocks: list[list[int]] = []
            ec_blocks: list[list[int]] = []
            offset = 0
            for _ in range(num_blocks):
                blk = codewords[offset : offset + block_size]
                offset += block_size
                data_blocks.append(blk)
                ec_blocks.append(_rs_encode(blk, ec_per_block))

            # Interleave data blocks then EC blocks
            final_cw: list[int] = []
            for i in range(block_size):
                for blk in data_blocks:
                    final_cw.append(blk[i])
            for i in range(ec_per_block):
                for blk in ec_blocks:
                    final_cw.append(blk[i])

            return version, final_cw, align

    raise ValueError("Payload too long for QR versions 1-6")


def _build_matrix(version: int, codewords: list[int], align_centers: list[int]) -> list[list[int]]:
    size = 17 + 4 * version
    # None = empty, 0 = light, 1 = dark
    matrix: list[list[int | None]] = [[None] * size for _ in range(size)]
    is_func: list[list[bool]] = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            matrix[r][c] = val
            is_func[r][c] = True

    # Finder patterns + separators
    def draw_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if 0 <= r < size and 0 <= c < size:
                    if 0 <= dr <= 6 and 0 <= dc <= 6:
                        if (
                            dr in (0, 6)
                            or dc in (0, 6)
                            or (2 <= dr <= 4 and 2 <= dc <= 4)
                        ):
                            set_func(r, c, 1)
                        else:
                            set_func(r, c, 0)
                    else:
                        set_func(r, c, 0)

    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)

    # Alignment patterns
    for r_c in align_centers:
        for c_c in align_centers:
            if (r_c == 6 and c_c == 6) or (r_c == 6 and c_c == size - 7) or (r_c == size - 7 and c_c == 6):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)) else 0
                    set_func(r_c + dr, c_c + dc, val)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        if not is_func[6][i]:
            set_func(6, i, val)
        if not is_func[i][6]:
            set_func(i, 6, val)

    # Reserve format info areas
    for i in range(9):
        if i != 6:
            if not is_func[8][i]:
                set_func(8, i, 0)
            if not is_func[i][8]:
                set_func(i, 8, 0)
    for i in range(8):
        set_func(8, size - 1 - i, 0)
        set_func(size - 1 - i, 8, 0)

    # Dark module
    set_func(4 * version + 9, 8, 1)

    # Place data bits in zigzag columns right-to-left
    data_bits: list[int] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            data_bits.append((cw >> shift) & 1)

    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    bit = data_bits[bit_idx] if bit_idx < len(data_bits) else 0
                    bit_idx += 1
                    matrix[row][c] = bit
        col -= 2
        upward = not upward

    # Evaluate masks 0..7 and pick lowest penalty
    mask_fns = [
        lambda r, c: (r + c) % 2 == 0,
        lambda r, c: r % 2 == 0,
        lambda r, c: c % 3 == 0,
        lambda r, c: (r + c) % 3 == 0,
        lambda r, c: ((r // 2) + (c // 3)) % 2 == 0,
        lambda r, c: ((r * c) % 2) + ((r * c) % 3) == 0,
        lambda r, c: (((r * c) % 2) + ((r * c) % 3)) % 2 == 0,
        lambda r, c: (((r + c) % 2) + ((r * c) % 3)) % 2 == 0,
    ]

    best_grid: list[list[int]] = []
    best_penalty = 10**9

    for mask_id, mask_fn in enumerate(mask_fns):
        grid = [[int(matrix[r][c] or 0) for c in range(size)] for r in range(size)]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and mask_fn(r, c):
                    grid[r][c] ^= 1
        _write_format_info(grid, mask_id)
        pen = _penalty_score(grid)
        if pen < best_penalty:
            best_penalty = pen
            best_grid = grid

    return best_grid


def _write_format_info(grid: list[list[int]], mask_id: int) -> None:
    # ECC Level M = 00 (2 bits), followed by 3-bit mask_id
    data = (0b00 << 3) | mask_id
    rem = data << 10
    for shift in range(14, 9, -1):
        if rem & (1 << shift):
            rem ^= 0b10100110111 << (shift - 10)
    fmt = ((data << 10) | rem) ^ 0b101010000010010

    size = len(grid)
    # Bit 0 is LSB, Bit 14 is MSB
    bits = [(fmt >> i) & 1 for i in range(15)]

    # Around top-left finder
    coords_a = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    for idx, (r, c) in enumerate(coords_a):
        grid[r][c] = bits[14 - idx]

    # Split between bottom-left (bits 14..8) and top-right (bits 7..0)
    for i in range(7):
        grid[size - 1 - i][8] = bits[14 - i]
    for i in range(8):
        grid[8][size - 8 + i] = bits[7 - i]


def _penalty_score(grid: list[list[int]]) -> int:
    size = len(grid)
    penalty = 0
    # Rule 1: adjacent modules in row/col
    for r in range(size):
        run_color = grid[r][0]
        run_len = 1
        for c in range(1, size):
            if grid[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = grid[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    for c in range(size):
        run_color = grid[0][c]
        run_len = 1
        for r in range(1, size):
            if grid[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = grid[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                penalty += 3

    return penalty


def generate_qr_svg(text: str, quiet_zone: int = 3) -> str:
    """Return a crisp, scannable SVG string for the given text."""
    version, codewords, align = _encode_data(text.encode("utf-8"))
    grid = _build_matrix(version, codewords, align)
    size = len(grid)
    total = size + 2 * quiet_zone

    rects = []
    for r, row in enumerate(grid):
        for c, val in enumerate(row):
            if val:
                rects.append(f'<rect x="{c + quiet_zone}" y="{r + quiet_zone}" width="1" height="1"/>')

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="#ffffff"/>'
        f'<g fill="#111827">{"".join(rects)}</g>'
        f"</svg>"
    )
