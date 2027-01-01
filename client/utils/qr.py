"""Makes one size of QR code (version 3, low error correction), which fits up to 53 bytes."""
SIZE = 29
DATA, CHECK = 55, 15  # codewords
FORMAT = 0b111011111000100  # low error correction, mask 0


def _multiply(a, b):
    """Multiplication in the number system QR codes use, GF(256)."""
    result = 0
    while b:
        if b & 1:
            result ^= a
        a = a << 1 ^ (0x11D if a & 0x80 else 0)
        b >>= 1
    return result


def _check_words(data):
    """Reed-Solomon error correction."""
    generator, root = [1], 1
    for _ in range(CHECK):
        shifted = generator + [0]
        for i, value in enumerate(generator):
            shifted[i + 1] ^= _multiply(value, root)
        generator, root = shifted, _multiply(root, 2)
    rest = list(data) + [0] * CHECK
    for i in range(len(data)):
        factor = rest[i]
        for j, value in enumerate(generator):
            rest[i + j] ^= _multiply(value, factor)
    return rest[-CHECK:]


def make(text):
    """Rows of True (dark) and False (light), without the white border."""
    data = text.encode()
    if len(data) > DATA - 2:
        raise ValueError("Too long for this QR code")
    bits = f"0100{len(data):08b}" + "".join(f"{byte:08b}" for byte in data) + "0000"
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += [(0xEC, 0x11)[i % 2] for i in range(DATA - len(words))]
    stream = "".join(f"{word:08b}" for word in words + _check_words(words))

    grid = [[None] * SIZE for _ in range(SIZE)]
    for top, left in ((0, 0), (0, SIZE - 7), (SIZE - 7, 0)):  # the three big corner squares
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= top + r < SIZE and 0 <= left + c < SIZE:
                    ring = max(abs(r - 3), abs(c - 3))
                    grid[top + r][left + c] = ring in (0, 1, 3)
    for r in range(-2, 3):  # the small square
        for c in range(-2, 3):
            grid[22 + r][22 + c] = max(abs(r), abs(c)) != 1
    for i in range(8, SIZE - 8):  # the dotted lines between corners
        grid[6][i] = grid[i][6] = i % 2 == 0
    grid[SIZE - 8][8] = True

    spots = ([(8, c) for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [(r, 8) for r in (7, 5, 4, 3, 2, 1, 0)],
             [(SIZE - 1 - i, 8) for i in range(7)] + [(8, SIZE - 8 + i) for i in range(8)])
    for places in spots:
        for i, (r, c) in enumerate(places):
            grid[r][c] = bool(FORMAT >> (14 - i) & 1)

    position, up = 0, True
    for right in (*range(SIZE - 1, 6, -2), 5, 3, 1):  # zigzags in pairs of columns, skipping column 6
        for r in (range(SIZE - 1, -1, -1) if up else range(SIZE)):
            for c in (right, right - 1):
                if grid[r][c] is None:
                    bit = position < len(stream) and stream[position] == "1"
                    grid[r][c] = bit != ((r + c) % 2 == 0)  # the mask
                    position += 1
        up = not up
    return grid