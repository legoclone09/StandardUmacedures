"""The mod's own model format. "UMR2", then four uint32 (packed and real size of the header, packed and real size of
the arrays), then both parts compressed with zstd. The header is JSON; the arrays are what the engine takes as they are.
Godot axes (y up, z forward), clockwise faces. Loading takes a few milliseconds and can happen on another thread.

Numbers are rounded to steps nobody can see, because round numbers compress to half the size. Hair is stored as a
mesh of its own: the engine keeps a copy of every vertex for every facial expression, and hair needs none of them.
read() puts it back into the head, so the other tools never notice. It also reads the older, uncompressed "UMR1"."""
import json, struct
from pathlib import Path
import numpy as np, zstandard

STEPS = {"pos": 32768, "nor": 512, "uv": 32768, "weights": 4096}  # 0.03 mm, 0.1 degrees, 1/32 of a pixel


def _round(kind, a):
    a = np.round(np.asarray(a, np.float64) * STEPS[kind])
    if kind == "weights":  # must still add up to exactly 1; the biggest one takes the difference
        a[np.arange(len(a)), a.argmax(1)] += STEPS[kind] - a.sum(1)
    return a / STEPS[kind]


def write(path, header, meshes):
    """meshes: {slot: [surface]}, surface = dict(name, pos, nor, uv, bones, weights, index, shapes={track: offsets}).
    Shapes are stored as whole positions, because the engine can only store whole normals next to them."""
    blob = bytearray(); out = {}
    def put(a, kind):
        a = np.ascontiguousarray(a, kind); at = len(blob); blob.extend(a.tobytes()); return [at, a.nbytes]
    moved = lambda s: {k: v for k, v in s.get("shapes", {}).items() if np.abs(v).max(initial=0) > 1e-6}
    meshes = dict(meshes); head = meshes.get("uma_head", [])
    hair = [s for s in head if "hair" in s["name"] and not moved(s)]
    if hair:
        meshes["uma_head"] = [s for s in head if not any(s is h for h in hair)]; meshes["uma_hair"] = hair
    for slot, surfaces in meshes.items():
        out[slot] = [{
            "name": s["name"], "vertices": len(s["pos"]), **{k: put(_round(k, s[k]), "<f4") for k in STEPS}, **({"uv2": put(_round("uv", s["uv2"]), "<f4")} if "uv2" in s else {}),
            "bones": put(s["bones"], "<i4"), "index": put(s["index"], "<i4"),
            "shapes": {k: put(_round("pos", s["pos"] + v), "<f4") for k, v in moved(s).items()},
        } for s in surfaces]
    head = json.dumps({**header, "meshes": out}, separators=(",", ":")).encode()
    pack = zstandard.ZstdCompressor(level=22).compress; a, b = pack(head), pack(bytes(blob))
    Path(path).write_bytes(b"UMR2" + struct.pack("<4I", len(a), len(head), len(b), len(blob)) + a + b)


def read(path):
    d = Path(path).read_bytes()
    if d[:4] == b"UMR2":
        a, head_size, b, size = struct.unpack_from("<4I", d, 4); unpack = zstandard.ZstdDecompressor().decompress
        head, d, base = json.loads(unpack(d[20:20 + a], head_size)), unpack(d[20 + a:20 + a + b], size), 0
    elif d[:4] == b"UMR1":
        n, = struct.unpack_from("<I", d, 4); head = json.loads(d[8:8 + n]); base = 8 + n
    else:
        raise ValueError("not a UMR file")
    def get(r, kind, width): return np.frombuffer(d, kind, r[1] // 4, base + r[0]).reshape(-1, width)
    meshes = {slot: [{
        "name": s["name"], "pos": get(s["pos"], "<f4", 3), "nor": get(s["nor"], "<f4", 3), "uv": get(s["uv"], "<f4", 2), **({"uv2": get(s["uv2"], "<f4", 2)} if "uv2" in s else {}),
        "bones": get(s["bones"], "<i4", 4), "weights": get(s["weights"], "<f4", 4), "index": get(s["index"], "<i4", 3),
        "shapes": {k: get(v, "<f4", 3) - get(s["pos"], "<f4", 3) for k, v in s["shapes"].items()}} for s in ss] for slot, ss in head["meshes"].items()}
    if "uma_hair" in meshes: meshes["uma_head"] += meshes.pop("uma_hair")
    return head, meshes
