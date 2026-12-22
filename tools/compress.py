"""Turns PNG textures into BC7 .dds files that the graphics card can use as they are.

    python compress.py <characters folder> <output folder> [--opaque]

or, from another script:  compress(png_path, output_folder, keep_alpha=True) -> file name

--opaque / keep_alpha=False stores alpha as 255 everywhere, for materials that ignore alpha (as the
mod's do). It leaves more bits for the colours, which shows most in the small mipmaps of the eyes.

A BC7 texture takes a quarter of the memory of the PNG's pixels and needs no work in the game
except reading the file. Files are named by a hash of the picture, so outfits that share a
texture share one file. mods/StandardUmacedures/textures.gd is the reader.
Needs only numpy (Blender's Python has it).
"""
import hashlib, os, struct, sys, time, zlib
from pathlib import Path

if __name__ in ("__main__", "__mp_main__"):
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # we already use one process per picture
import numpy as np

VERSION = 1  # part of the hash: raise it when the output changes, so old files are not reused


# ---------------------------------------------------------------- PNG

def read_png(path):
    """8-bit RGB or RGBA PNG -> uint8 array [height, width, 4]."""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: not a PNG")
    pos, packed, kinds = 8, [], set()
    while pos < len(data):
        size, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + size]
        kinds.add(kind)
        if kind == b"IHDR":
            w, h, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            packed.append(body)
        pos += 12 + size
    if depth != 8 or interlace or colour not in (2, 6) or b"tRNS" in kinds:
        raise ValueError(f"{path}: only plain 8-bit RGB and RGBA PNGs are supported")
    c = 3 if colour == 2 else 4
    raw = np.frombuffer(zlib.decompress(b"".join(packed)), np.uint8).reshape(h, 1 + w * c)
    filters, delta = raw[:, 0], raw[:, 1:].reshape(h, w, c).astype(np.int16)
    # Every pixel needs its left, upper and upper-left neighbours, so go diagonal by diagonal.
    out = np.zeros((h + 1, w + 1, c), np.int16)
    rows = np.arange(h)
    for t in range(h + w - 1):
        y = rows[max(0, t - w + 1):min(h, t + 1)]
        x = t - y
        left, up, corner = out[y + 1, x], out[y, x + 1], out[y, x]
        guess = left + up - corner
        dl, du, dc = abs(guess - left), abs(guess - up), abs(guess - corner)
        paeth = np.where((dl <= du) & (dl <= dc), left, np.where(du <= dc, up, corner))
        f = filters[y][:, None]
        out[y + 1, x + 1] = (delta[y, x] + np.select([f == 1, f == 2, f == 3, f == 4], [left, up, (left + up) >> 1, paeth], 0)) & 255
    rgba = np.full((h, w, 4), 255, np.uint8)
    rgba[..., :c] = out[1:, 1:]
    return rgba


# ---------------------------------------------------------------- mipmaps

def _to_linear(v):
    v = v / 255.0
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def _to_srgb(v):
    return 255.0 * np.where(v <= 0.0031308, v * 12.92, 1.055 * np.maximum(v, 0.0031308) ** (1 / 2.4) - 0.055)


def _halve(a):
    """Average pairs of rows and columns; a side of 1 stays 1, an odd last line is dropped (as the hardware does)."""
    h, w = a.shape[:2]
    if h > 1: a = (a[0:h // 2 * 2:2] + a[1:h // 2 * 2:2]) / 2
    if w > 1: a = (a[:, 0:w // 2 * 2:2] + a[:, 1:w // 2 * 2:2]) / 2
    return a


def make_mips(rgba, keep_alpha=True):
    """All levels down to 1x1, averaged in linear light (averaging the sRGB numbers darkens fine detail)."""
    alpha = rgba[..., 3:].astype(np.float64) / 255
    colour = _to_linear(rgba[..., :3].astype(np.float64))
    empty = rgba[..., 3] == 0
    # The mod's materials ignore alpha. If the area outside the picture has one filler colour (black
    # around the eyes), keep it from bleeding in: weight by alpha, and put nearby colours there.
    # If there are different colours under alpha 0, alpha is just data; then leave the colours alone.
    filler = empty.any() and not empty.all() and (rgba[empty][:, :3] == rgba[empty][0, :3]).all()
    weight = alpha if filler else np.ones_like(alpha)
    levels = [(colour * weight, weight, alpha)]
    while levels[-1][0].shape[:2] != (1, 1):
        levels.append(tuple(_halve(a) for a in levels[-1]))
    mips, below = [], None
    for cw, wt, al in reversed(levels):
        c = cw / np.maximum(wt, 1e-9)
        if below is not None and filler:
            rows = np.minimum(np.arange(c.shape[0]) // 2, below.shape[0] - 1)
            cols = np.minimum(np.arange(c.shape[1]) // 2, below.shape[1] - 1)
            c = np.where(wt > 0, c, below[rows][:, cols])
        below = c
        if not keep_alpha: al = np.ones_like(al)
        mips.append(np.concatenate([_to_srgb(c), al * 255], -1).round().clip(0, 255).astype(np.uint8))
    return mips[::-1]


# ---------------------------------------------------------------- BC7
# A BC7 block is 4x4 pixels in 16 bytes. The pixels are split into 1 to 3 groups; each group has two end
# colours, and each pixel says how far it lies between them. The modes divide the bits differently.

# mode: (groups, partitions, colour bits, alpha bits, low bits "each"/"shared" by the two ends/None, index bits)
MODES = {
    0: (3, 16, 4, 0, "each", 3),
    1: (2, 64, 6, 0, "shared", 3),
    2: (3, 64, 5, 0, None, 2),
    3: (2, 64, 7, 0, "each", 2),
    6: (1, 1, 7, 7, "each", 4),
    7: (2, 64, 5, 5, "each", 2),
}
WEIGHTS = {2: np.array([0, 21, 43, 64], np.int16), 3: np.array([0, 9, 18, 27, 37, 46, 55, 64], np.int16),
           4: np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64], np.int16)}
# Which pixel is in which group, and which pixel of a group has the short index (fixed by the format).
_P2 = "cccc8888eeeeecc8c880feecfec8ec80c800ffecfe80e800ffe8ff00fff0f000f710008e710008ce008c731031008cce088c31106666366c17e80ff0718e399caaaaf0f05a5a33cc3c3c55aa9696a55a73ce13c8324c3bdc6996c33c99660660027204e44e402720c936936c39c6639c93369cc6817ee718ccf00fcc7744ee22"
_P3 = "aa6850506a5a50405a5a42005450a0a8a5a50000a0a050505555a0a05a5a5050aa550000aa555500aaaa55009090909094949494a4a4a4a4a9a594502a0a4250a59450400a425054a5a5a50055a0a0a0a8a854546a6a4040a4a450001a1a05000050a4a4aaa590901469691469691400a08585a0aa82141450a4a4506a5a0200a9a580005090a0a8a8a090502424242400aa5500249249242449922450a50a50500aa550aaaa444466660000a5a0a5a050a050a06928692844aaaa4466666600aa44444454a854a89580958096969600a85454a880959580aa14141496960000aaaa1414a05050a0a0a5a5a09600000040804080a9a8a9a8aaaaaa442a4a5254"
_A2 = "fffffffffffffffff282288f28228822ff6828ff28222ff66268ff22fffff22f"
_A3 = ("33ff83ff88666533338f336a588685ff8f356a8ff3f5ffff3f55585a5a8dfc33",
       "f883ff38fffffff8f8f3f8f83f6affa8f3faa89a6f8f3668f3ffffffffff3ff8")


def _unpack(text, digits, bits):
    return np.array([[int(text[p * digits:(p + 1) * digits], 16) >> (bits * i) & (1 << bits) - 1 for i in range(16)] for p in range(64)])


GROUPS = {1: np.zeros((1, 16), int), 2: _unpack(_P2, 4, 1), 3: _unpack(_P3, 8, 2)}
ANCHORS = {1: np.zeros((1, 1), int), 2: np.array([[0, int(a, 16)] for a in _A2]),
           3: np.array([[0, int(a, 16), int(b, 16)] for a, b in zip(*_A3)])}


def _expand(q, bits):
    """The 8-bit value the hardware makes of an end colour stored with this many bits."""
    q = q << (8 - bits)
    return q | (q >> bits)


def _blend(e0, e1, w):
    """What the hardware shows for a pixel at weight w. 64 * 255 still fits in int16, which is much faster here."""
    return ((64 - w) * e0 + w * e1 + 32) >> 6


def _nearest_table(bits, low):
    """For each 8-bit value the best stored number, given the low bit (None: there is no low bit)."""
    full = np.arange(1 << bits) if low is None else np.arange(1 << bits) * 2 + low
    values = _expand(full, bits + (low is not None)).astype(np.int16)
    return np.abs(np.arange(256)[:, None] - values[None]).argmin(1), values


def _fit(x, mask, bits, low_kind, index_bits, opaque_low=False):
    """Best end colours and indices for each row of pixels x [n, 16, channels]; only those in mask count.
    Returns (squared error [n], stored ends [n, 2, channels], low bits [n, 2], indices [n, 16])."""
    size = 1 << 12
    if len(x) > size:
        parts = [_fit(x[i:i + size], mask[i:i + size], bits, low_kind, index_bits, opaque_low) for i in range(0, len(x), size)]
        return tuple(np.concatenate(p) for p in zip(*parts))
    n, _, channels = x.shape
    x = x.astype(np.float32)
    m = mask.astype(np.float32)
    weights = WEIGHTS[index_bits]
    top = len(weights) - 1
    # Start with the line through the pixels, then alternate between indices and least-squares ends.
    mean = np.einsum("nic,ni->nc", x, m) / m.sum(1)[:, None]
    d = (x - mean[:, None]) * m[..., None]
    axis = np.linalg.eigh(np.einsum("nic,nid->ncd", d, d))[1][..., -1]
    t = np.einsum("nic,nc->ni", d, axis)
    e0, e1 = mean + t.min(1)[:, None] * axis, mean + t.max(1)[:, None] * axis
    ws = (weights / 64).astype(np.float32)

    def solve(idx, e0, e1):
        b = ws[idx]
        a = 1 - b
        aa, bb, ab = (a * a * m).sum(1), (b * b * m).sum(1), (a * b * m).sum(1)
        ax, bx = np.einsum("nic,ni->nc", x, a * m), np.einsum("nic,ni->nc", x, b * m)
        det = aa * bb - ab * ab
        ok = det > 1e-3
        det = np.where(ok, det, 1)[:, None]
        n0 = (bb[:, None] * ax - ab[:, None] * bx) / det
        n1 = (aa[:, None] * bx - ab[:, None] * ax) / det
        ok = ok[:, None]
        return np.where(ok, n0, e0).clip(0, 255), np.where(ok, n1, e1).clip(0, 255)

    for _ in range(3):
        span = e1 - e0
        s = np.einsum("nic,nc->ni", x - e0[:, None], span) / np.maximum((span * span).sum(1), 1e-6)[:, None]
        e0, e1 = solve((s.clip(0, 1) * top).round().astype(int), e0, e1)

    lows = {"each": [(0, 0), (0, 1), (1, 0), (1, 1)], "shared": [(0, 0), (1, 1)], None: [(None, None)]}[low_kind]
    if opaque_low:
        lows = [(1, 1)]  # mode 6 reaches alpha 255 only with both low bits set
    best = None
    flat = np.arange(n)

    def assign(v0, v1):
        palette = _blend(v0[:, None], v1[:, None], weights[None, :, None]).astype(np.float32)  # [n, levels, channels]
        dist = (x * x).sum(2)[:, :, None] - 2 * (x @ palette.transpose(0, 2, 1)) + (palette * palette).sum(2)[:, None]
        idx = dist.argmin(2)
        diff = x - palette[flat[:, None], idx]
        return idx, ((diff * diff).sum(2) * m).sum(1)

    for l0, l1 in lows:
        (near0, val0), (near1, val1) = _nearest_table(bits, l0), _nearest_table(bits, l1)
        q0, q1 = near0[e0.round().astype(int)], near1[e1.round().astype(int)]
        idx, err = assign(val0[q0], val1[q1])
        for _ in range(2):
            # Rounding both ends to the nearest is not always best: with the indices fixed, every channel
            # is independent, so try the neighbours of both ends per channel.
            f0, f1 = solve(idx, e0, e1)
            b0, b1 = near0[f0.round().astype(int)], near1[f1.round().astype(int)]
            w = weights[idx][:, :, None]
            low_err, c0, c1 = np.full((n, channels), np.inf), b0, b1
            for s0 in (0, -1, 1):
                for s1 in (0, -1, 1):
                    t0, t1 = (b0 + s0).clip(0, len(val0) - 1), (b1 + s1).clip(0, len(val1) - 1)
                    diff = x - _blend(val0[t0][:, None], val1[t1][:, None], w)
                    e = np.einsum("nic,ni->nc", diff * diff, m)
                    better = e < low_err
                    low_err, c0, c1 = np.where(better, e, low_err), np.where(better, t0, c0), np.where(better, t1, c1)
            new_idx, new_err = assign(val0[c0], val1[c1])
            better = new_err < err
            if not better.any(): break
            err = np.where(better, new_err, err)
            idx, q0, q1 = np.where(better[:, None], new_idx, idx), np.where(better[:, None], c0, q0), np.where(better[:, None], c1, q1)
        now = (err, np.stack([q0, q1], 1), np.tile([l0 or 0, l1 or 0], (n, 1)), idx)
        if best is None:
            best = now
        else:
            better = now[0] < best[0]
            best = tuple(np.where(better.reshape((-1,) + (1,) * (a.ndim - 1)), a, b) for a, b in zip(now, best))
    return best


def _largest_eigenvalue(c):
    """Of symmetric matrices [..., k, k]; a formula for 3x3 because there are millions of them."""
    if c.shape[-1] != 3:
        return np.linalg.eigvalsh(c)[..., -1]
    xx, yy, zz, xy, xz, yz = c[..., 0, 0], c[..., 1, 1], c[..., 2, 2], c[..., 0, 1], c[..., 0, 2], c[..., 1, 2]
    q = (xx + yy + zz) / 3
    a, b, d = xx - q, yy - q, zz - q
    p = np.sqrt((a * a + b * b + d * d + 2 * (xy * xy + xz * xz + yz * yz)) / 6)
    det = a * (b * d - yz * yz) - xy * (xy * d - yz * xz) + xz * (xy * yz - b * xz)
    r = (det / np.maximum(2 * p * p * p, 1e-12)).clip(-1, 1)
    return q + 2 * p * np.cos(np.arccos(r) / 3)


def _rank_partitions(x, groups, count, index_bits, keep):
    """The partitions whose groups lie closest to straight lines, best first: [n, keep]."""
    size = 1 << 11
    if len(x) > size:
        return np.concatenate([_rank_partitions(x[i:i + size], groups, count, index_bits, keep) for i in range(0, len(x), size)])
    n, _, k = x.shape
    d = (x - x.mean(1, keepdims=True)).astype(np.float32)
    member = np.stack([GROUPS[groups][:count] == g for g in range(groups)], 1).reshape(-1, 16).T.astype(np.float32)  # [16, count * groups]
    size_of = member.sum(0)
    first = np.einsum("nic->nci", d) @ member
    second = np.einsum("nic,nid->ncdi", d, d).reshape(n, k * k, 16) @ member
    cov = second.reshape(n, k, k, -1) - first[:, :, None] * first[:, None] / size_of
    cov = np.moveaxis(cov, 3, 1)
    big = _largest_eigenvalue(cov)
    # Distance from the line, plus roughly what the coarse steps along the line cost.
    cost = np.trace(cov, axis1=2, axis2=3) - big + big * 0.5 / ((1 << index_bits) - 1) ** 2
    return np.argsort(cost.reshape(n, count, groups).sum(2), 1)[:, :keep]


class _Bits:
    """Writes numbers into 128-bit blocks, lowest bit first, for many blocks at once."""
    def __init__(self, n):
        self.bits, self.pos = np.zeros((n, 128), np.uint8), 0

    def put(self, values, count):
        values = np.broadcast_to(values, len(self.bits))
        for i in range(count):
            self.bits[:, self.pos + i] = values >> i & 1
        self.pos += count

    def done(self):
        assert self.pos == 128
        return np.packbits(self.bits, 1, bitorder="little")


def _pack_mode(mode, part, ends, lows, idx):
    """ends [n, groups, 2, channels], lows [n, groups, 2], idx [n, 16]"""
    groups, count, cbits, abits, low_kind, ibits = MODES[mode]
    ends, lows, idx = ends.copy(), lows.copy(), idx.copy()
    where, anchors = GROUPS[groups][part], ANCHORS[groups][part]
    row = np.arange(len(part))
    for g in range(groups):
        # The first bit of a group's anchor index is not stored and must be 0: swap the ends if it is 1.
        swap = idx[row, anchors[:, g]] >> (ibits - 1) == 1
        ends[swap, g] = ends[swap, g][:, ::-1]
        lows[swap, g] = lows[swap, g][:, ::-1]
        idx = np.where(swap[:, None] & (where == g), (1 << ibits) - 1 - idx, idx)
    out = _Bits(len(part))
    out.put(1 << mode, mode + 1)
    out.put(part, {1: 0, 16: 4, 64: 6}[count])
    for c in range(4 if abits else 3):
        for g in range(groups):
            for e in range(2):
                out.put(ends[:, g, e, c], abits if c == 3 else cbits)
    if low_kind:
        for g in range(groups):
            for e in range(2 if low_kind == "each" else 1):
                out.put(lows[:, g, e], 1)
    is_anchor = np.zeros(idx.shape, bool)
    for g in range(groups): is_anchor[row, anchors[:, g]] = True
    # Anchors differ per block, so gather the index bits of a block in order and drop the unused ones.
    stream = np.stack([idx >> b & 1 for b in range(ibits)], 2)
    keep = np.ones(stream.shape, bool)
    keep[..., ibits - 1] = ~is_anchor
    left = 16 * ibits - groups
    out.bits[:, out.pos:out.pos + left] = stream[keep].reshape(-1, left)
    out.pos += left
    return out.done()


def _pack_mode5(rot, ends, idx, a_ends, a_idx):
    ends, idx, a_ends, a_idx = ends.copy(), idx.copy(), a_ends.copy(), a_idx.copy()
    for e, i in ((ends, idx), (a_ends, a_idx)):
        swap = i[:, 0] >= 2
        e[swap] = e[swap][:, ::-1]
        i[swap] = 3 - i[swap]
    out = _Bits(len(ends))
    out.put(1 << 5, 6)
    out.put(rot, 2)
    for c in range(3):
        for e in range(2): out.put(ends[:, e, c], 7)
    for e in range(2): out.put(a_ends[:, e], 8)
    for i in (idx, a_idx):
        for p in range(16): out.put(i[:, p], 1 if p == 0 else 2)
    return out.done()


def _flat_table():
    """7-bit ends that give each 8-bit value exactly at index 1 of mode 5."""
    v = _expand(np.arange(128), 7)
    made = _blend(v[:, None], v[None, :], 21)
    table = np.zeros((256, 2), int)
    for value in range(256):
        a, b = np.nonzero(made == value)
        table[value] = min(zip(abs(a - b), a, b))[1:]
    return table


def encode_blocks(blocks):
    """uint8 [n, 16, 4] -> (BC7 blocks uint8 [n, 16], squared error [n], mode [n])"""
    n = len(blocks)
    out, error, used = np.zeros((n, 16), np.uint8), np.full(n, np.inf), np.zeros(n, int)

    def offer(rows, err, mode, pack):
        better = err < error[rows]
        if better.any():
            out[rows[better]], error[rows[better]], used[rows[better]] = pack(better), err[better], mode

    flat = (blocks == blocks[:, :1]).all((1, 2))
    rows = np.flatnonzero(flat)
    if len(rows):
        c = blocks[rows, 0].astype(int)
        ends = _flat_table()[c[:, :3]].transpose(0, 2, 1)
        one = np.ones((len(rows), 16), int)
        offer(rows, np.zeros(len(rows)), 5, lambda b: _pack_mode5(0, ends, one, np.stack([c[:, 3]] * 2, 1), one))

    def grouped(rows, mode, keep):
        groups, count, cbits, abits, low_kind, ibits = MODES[mode]
        if not len(rows): return
        x = blocks[rows][..., :4 if abits else 3].astype(np.float32)
        k = x.shape[2]
        for part in _rank_partitions(x, groups, count, ibits, keep).T:
            where = GROUPS[groups][part]
            mask = np.stack([where == g for g in range(groups)], 1)
            fits = _fit(np.repeat(x, groups, 0), mask.reshape(-1, 16), cbits, low_kind, ibits)
            err, ends, lows, idx = (a.reshape((len(rows), groups) + a.shape[1:]) for a in fits)
            idx = np.take_along_axis(idx, where[:, None], 1)[:, 0]
            offer(rows, err.sum(1), mode, lambda b: _pack_mode(mode, part[b], ends[b], lows[b], idx[b]))

    def separate(rows, rot):
        """Mode 5: one channel (alpha, or the one swapped with it) gets its own ends and indices."""
        if not len(rows): return
        x = blocks[rows].copy()
        if rot: x[..., [rot - 1, 3]] = x[..., [3, rot - 1]]
        all_in = np.ones((len(rows), 16), bool)
        err, ends, _, idx = _fit(x[..., :3], all_in, 7, None, 2)
        a_err, a_ends, _, a_idx = _fit(x[..., 3:], all_in, 8, None, 2)
        offer(rows, err + a_err, 5, lambda b: _pack_mode5(rot, ends[b], idx[b], a_ends[b][..., 0], a_idx[b]))

    solid = (blocks[..., 3] == 255).all(1)
    rows = np.flatnonzero(~flat & solid)
    if len(rows):
        err, ends, lows, idx = _fit(blocks[rows][..., :3], np.ones((len(rows), 16), bool), 7, "each", 4, True)
        ends = np.concatenate([ends, np.full(ends.shape[:2] + (1,), 127)], 2)
        offer(rows, err, 6, lambda b: _pack_mode(6, np.zeros(b.sum(), int), ends[b][:, None], lows[b][:, None], idx[b]))
        # More groups, but only where one line through all colours is not nearly perfect already (an error
        # of 12 over 48 numbers is half a step each), and a wider search only for the few bad blocks.
        for limit, mode, keep in ((12, 3, 2), (24, 1, 2), (96, 2, 2), (200, 0, 2), (600, 1, 8), (600, 2, 8), (600, 0, 6)):
            grouped(rows[error[rows] > limit], mode, keep)
        for rot in range(4):
            separate(rows[error[rows] > 96], rot)
    rows = np.flatnonzero(~flat & ~solid)
    if len(rows):
        grouped(rows, 6, 1)
        grouped(rows, 7, 8)
        for rot in range(4): separate(rows, rot)
    return out, error, used


def encode_level(rgba):
    """One mip level -> BC7 bytes. Sides below 4 are filled up by repeating the edge."""
    h, w = rgba.shape[:2]
    a = np.pad(rgba, ((0, -h % 4), (0, -w % 4), (0, 0)), "edge")
    blocks = a.reshape(a.shape[0] // 4, 4, a.shape[1] // 4, 4, 4).swapaxes(1, 2).reshape(-1, 64)
    unique, back = np.unique(blocks, axis=0, return_inverse=True)  # flat art repeats many blocks
    return encode_blocks(unique.reshape(-1, 16, 4))[0][back.reshape(-1)].tobytes()


# ---------------------------------------------------------------- files

def _dds_header(w, h, mips):
    caps = 0x1000 | (0x400008 if mips > 1 else 0)
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000 | (0x20000 if mips > 1 else 0)
    head = struct.pack("<4s7I44x", b"DDS ", 124, flags, h, w, ((w + 3) // 4) * ((h + 3) // 4) * 16, 0, mips)
    head += struct.pack("<2I4s5I", 32, 0x4, b"DX10", 0, 0, 0, 0, 0)
    head += struct.pack("<5I", caps, 0, 0, 0, 0)
    return head + struct.pack("<5I", 99, 3, 0, 1, 0)  # DXGI_FORMAT_BC7_UNORM_SRGB, 2D, one texture


def compress(png_path, output_folder, keep_alpha=True):
    """Writes the .dds for a PNG into output_folder (unless it is there already) and returns its file name."""
    rgba = read_png(png_path)
    h, w = rgba.shape[:2]
    if w % 4 or h % 4:
        raise ValueError(f"{png_path}: {w}x{h}, but both sides must be multiples of 4")
    keep_alpha = keep_alpha or bool((rgba[..., 3] == 255).all())  # nothing to drop: same file either way
    key = hashlib.sha256(struct.pack("<4I", VERSION, w, h, keep_alpha) + rgba.tobytes()).hexdigest()
    path = Path(output_folder) / (key[:32] + ".dds")
    mips = max(w, h).bit_length()
    size = 148 + sum(((max(w >> i, 1) + 3) // 4) * ((max(h >> i, 1) + 3) // 4) * 16 for i in range(mips))
    if path.is_file() and path.stat().st_size == size:
        return path.name
    data = _dds_header(w, h, mips) + b"".join(encode_level(m) for m in make_mips(rgba, keep_alpha))
    assert len(data) == size
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{os.getpid()}.part")  # so that a stopped run leaves no half file
    part.write_bytes(data)
    os.replace(part, path)
    return path.name


def _job(args):
    start = time.time()
    return compress(*args), time.time() - start


def main():
    args = [a for a in sys.argv[1:] if a != "--opaque"]
    keep_alpha = len(args) == len(sys.argv) - 1
    if len(args) != 2:
        sys.exit(__doc__)
    from concurrent.futures import ProcessPoolExecutor
    source, out = Path(args[0]), Path(args[1])
    same = {}
    for png in sorted(source.rglob("*.png")):
        same.setdefault(hashlib.sha256(png.read_bytes()).digest(), []).append(png)
    with ProcessPoolExecutor(4) as pool:
        for pngs, (name, seconds) in zip(same.values(), pool.map(_job, [(p[0], out, keep_alpha) for p in same.values()])):
            for i, png in enumerate(pngs):
                print(f"{png.relative_to(source).as_posix()} -> {name}" + ("" if i else f"  ({seconds:.1f} s)"), flush=True)


if __name__ == "__main__":
    main()
