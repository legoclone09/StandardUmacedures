"""The mod's own model format, one file per uma with all her outfits: most of the head is the same in each, so they compress
much better together. "UMR3", then four uint32 (packed and real size of the header, packed and real size of the arrays), then
both parts compressed with zstd. The header is JSON, {id: header of that outfit}; the arrays are what the engine takes as they are.
Godot axes (y up, z forward), clockwise faces. Loading takes a few milliseconds and can happen on another thread.

Numbers are rounded to steps nobody can see, because round numbers compress to half the size. Hair is stored as a
mesh of its own: the engine keeps a copy of every vertex for every facial expression, and hair needs none of them.
read() puts it back into the head, so the other tools never notice."""
import json, re, struct
from pathlib import Path
import numpy as np, zstandard

STEPS = {"pos": 32768, "nor": 512, "uv": 32768, "weights": 4096}  # 0.03 mm, 0.1 degrees, 1/32 of a pixel


def uma_of(outfit): return re.sub("_(casual|racewear)$", "", outfit)


def _round(kind, a):
    a = np.round(np.asarray(a, np.float64) * STEPS[kind])
    if kind == "weights":  # must still add up to exactly 1; the biggest one takes the difference
        a[np.arange(len(a)), a.argmax(1)] += STEPS[kind] - a.sum(1)
    return a / STEPS[kind]


def write(path, outfits):
    """outfits: {id: (header, meshes)}, meshes: {slot: [surface]}, surface = dict(name, pos, nor, uv, bones, weights, index,
    shapes={track: offsets}). Shapes are stored as whole positions, because the engine can only store whole normals next to them."""
    spots = {k: {} for k in (*STEPS, "bones", "index")}  # what is alike lies together, and what is the same is stored once
    def put(kind, a, form):
        a = np.ascontiguousarray(a, form).tobytes(); return spots[kind].setdefault(a, [0, len(a)])
    def surface(s, moved):
        weights = _round("weights", s["weights"]); index = np.asarray(s["index"]).reshape(-1, 3); first = index.argmin(1)[:, None]
        return {"name": s["name"], "vertices": len(s["pos"]), **{k: put(k, _round(k, s[k]), "<f4") for k in STEPS}, **({"uv2": put("uv", _round("uv", s["uv2"]), "<f4")} if "uv2" in s else {}),
            "bones": put("bones", np.where(weights > 0, s["bones"], 0), "<i4"),
            "index": put("index", np.take_along_axis(index, (first + [0, 1, 2]) % 3, 1), "<i4"),  # each triangle starts at its lowest vertex
            "shapes": {k: put("pos", _round("pos", s["pos"] + v), "<f4") for k, v in moved.items()}}
    headers = {}
    for outfit, (header, meshes) in outfits.items():
        slots = {}
        for slot, surfaces in meshes.items():
            for s in surfaces:
                moved = {k: v for k, v in s.get("shapes", {}).items() if np.abs(v).max(initial=0) > 1e-6}
                slots.setdefault("uma_hair" if slot == "uma_head" and "hair" in s["name"] and not moved else slot, []).append(surface(s, moved))
        headers[outfit] = {**header, "meshes": slots}
    blob = bytearray()
    for kind in spots.values():
        for data, spot in kind.items(): spot[0] = len(blob); blob += data
    head = json.dumps(headers, separators=(",", ":")).encode()
    pack = zstandard.ZstdCompressor(level=22).compress; a, b = pack(head), pack(bytes(blob))
    Path(path).write_bytes(b"UMR3" + struct.pack("<4I", len(a), len(head), len(b), len(blob)) + a + b)


def read(path):
    """{id: (header, meshes)}, as write() takes them"""
    d = Path(path).read_bytes(); assert d[:4] == b"UMR3", f"{path} is not a UMR3 file"
    a, head_size, b, size = struct.unpack_from("<4I", d, 4); unpack = zstandard.ZstdDecompressor().decompress
    headers, d = json.loads(unpack(d[20:20 + a], head_size)), unpack(d[20 + a:20 + a + b], size); outfits = {}
    def get(r, kind, width): return np.frombuffer(d, kind, r[1] // 4, r[0]).reshape(-1, width)
    for outfit, header in headers.items():
        meshes = {slot: [{
            "name": s["name"], "pos": get(s["pos"], "<f4", 3), "nor": get(s["nor"], "<f4", 3), "uv": get(s["uv"], "<f4", 2), **({"uv2": get(s["uv2"], "<f4", 2)} if "uv2" in s else {}),
            "bones": get(s["bones"], "<i4", 4), "weights": get(s["weights"], "<f4", 4), "index": get(s["index"], "<i4", 3),
            "shapes": {k: get(v, "<f4", 3) - get(s["pos"], "<f4", 3) for k, v in s["shapes"].items()}} for s in ss] for slot, ss in header.pop("meshes").items()}
        if "uma_hair" in meshes: meshes["uma_head"] += meshes.pop("uma_hair")
        outfits[outfit] = header, meshes
    return outfits
