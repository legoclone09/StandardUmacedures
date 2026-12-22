"""The same character's head without anything in the hair, from Models/bare_heads/<number>/model.glb."""
import json, re, struct
from pathlib import Path
import numpy as np
from faces import read

KINDS = {5126: "<f4", 5123: "<u2", 5121: "u1", 5125: "<u4", 5120: "i1", 5122: "<i2"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def load(path):
    d = Path(path).read_bytes(); n, = struct.unpack_from("<I", d, 12); j = json.loads(d[20:20 + n]); blob = d[28 + n:]
    def get(i):
        a = j["accessors"][i]; v = j["bufferViews"][a["bufferView"]]; t = np.dtype(KINDS[a["componentType"]]); w = WIDTH[a["type"]]
        o = v.get("byteOffset", 0) + a.get("byteOffset", 0); step = v.get("byteStride", t.itemsize * w)
        raw = np.lib.stride_tricks.as_strided(np.frombuffer(blob, "u1", offset=o), (a["count"], t.itemsize * w), (step, 1)).copy()
        out = raw.view(t).astype(float)
        return out / np.iinfo(t).max if a.get("normalized") else out
    return j, get


def placed_nodes(j):
    out = [None] * len(j["nodes"]); parent = {c: i for i, x in enumerate(j["nodes"]) for c in x.get("children", [])}
    def local(x):
        if "matrix" in x: return np.array(x["matrix"]).reshape(4, 4).T
        a, b, c, w = x.get("rotation", [0, 0, 0, 1]); m = np.eye(4)
        m[:3, :3] = np.array([[1 - 2 * (b * b + c * c), 2 * (a * b - c * w), 2 * (a * c + b * w)], [2 * (a * b + c * w), 1 - 2 * (a * a + c * c), 2 * (b * c - a * w)],
                              [2 * (a * c - b * w), 2 * (b * c + a * w), 1 - 2 * (a * a + b * b)]]) * np.array(x.get("scale", [1, 1, 1]))
        m[:3, 3] = x.get("translation", [0, 0, 0]); return m
    def at(i):
        if out[i] is None: out[i] = (at(parent[i]) if i in parent else np.eye(4)) @ local(j["nodes"][i])
        return out[i]
    for i in range(len(out)): at(i)
    return out, parent


def rest_mesh(j, get, places, name):
    """Skinned vertices in the resting pose."""
    m = next(i for i, x in enumerate(j["meshes"]) if x["name"] == name); node = next(i for i, x in enumerate(j["nodes"]) if x.get("mesh") == m)
    skin = j["skins"][j["nodes"][node]["skin"]]; inverse = get(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    joint = np.array([places[k] for k in skin["joints"]]) @ inverse
    p = j["meshes"][m]["primitives"][0]; a = p["attributes"]
    J, W = get(a["JOINTS_0"]).astype(int), get(a["WEIGHTS_0"]); W /= W.sum(1, keepdims=True)
    mix = np.einsum("vk,vkij->vij", W, joint[J])
    pos = np.einsum("vij,vj->vi", mix, np.c_[get(a["POSITION"]), np.ones(len(W))])[:, :3]; nor = np.einsum("vij,vj->vi", mix[:, :3, :3], get(a["NORMAL"]))
    names = [j["nodes"][k]["name"] for k in skin["joints"]]
    return pos, nor / np.linalg.norm(nor, axis=1, keepdims=True), get(a["TEXCOORD_0"]), get(p["indices"]).astype(int).reshape(-1, 3), J, W, names, skin["joints"]


def bare_hair(pmx_path):
    """None, or the bare hair (ears included) in the exported model's own space (same axes and scale as faces.read)."""
    number = re.match(r"\d+", Path(pmx_path).name); folder = Path(pmx_path).parent.parent / "bare_heads" / (number.group() if number else "none")
    if not (folder / "model.glb").is_file(): return None
    j, get = load(folder / "model.glb"); places, parent = placed_nodes(j); m = read(pmx_path)
    to = lambda p: np.c_[p[:, 0], -p[:, 2], p[:, 1]]  # up is z, the face looks along -y
    # Line both up by the face, which is the same mesh: vertices with the same texture position are the same point.
    face, _, uv, *_ = rest_mesh(j, get, places, "M_Face"); face = to(face)
    mats = [i for i, x in enumerate(m["mats"]) if "_face" in str(x[0] if isinstance(x, (tuple, list)) else x)]
    own = np.unique(m["faces"][np.isin(m["fm"], mats)]); P, U = m["pos"][own], m["uv"][own]
    A, B = [], []
    for flip in (uv, uv * [1, -1] + [0, 1]):
        found = {}
        for i, q in enumerate(np.round(U, 4)): found.setdefault(tuple(q), []).append(i)
        pairs = [(i, found[tuple(q)][0]) for i, q in enumerate(np.round(flip, 4)) if len(found.get(tuple(q), [])) == 1]
        if len(pairs) > len(A): A = [i for i, _ in pairs]; B = [k for _, k in pairs]
    a, b = face[A], P[B]; keep = np.ones(len(a), bool)
    for _ in range(12):
        ca, cb = a[keep].mean(0), b[keep].mean(0); size = np.sum((a[keep] - ca) * (b[keep] - cb)) / np.sum((a[keep] - ca) ** 2)
        off = np.linalg.norm((a - ca) * size + cb - b, axis=1); keep = off <= np.percentile(off, 60)
    move = lambda p: (to(p) - ca) * size + cb
    pos, nor, uv, faces, J, W, names, joints = rest_mesh(j, get, places, "M_Hair")
    heads = move(np.array([places[k][:3, 3] for k in joints]))
    up = {n: j["nodes"][parent[k]]["name"] for n, k in zip(names, joints) if k in parent}
    image = next(folder.glob("tex_chr*_hair_diff.webp"))
    return dict(pos=move(pos), nor=to(nor), uv=uv, faces=faces, joints=J, weights=W, names=names, heads=dict(zip(names, heads)), parent=up, image=image.resolve(),
                size=size, matches=len(A), error=float(np.median(off)), worst=float(np.percentile(off, 60)))


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        r = bare_hair(p); m = read(p); names = {b[0] if isinstance(b, (tuple, list)) else b for b in m["bones"]}
        print(Path(p).name, Path(p).parent.name, f"size={r['size']:.4f} matches={r['matches']} median={r['error'] * 1000:.3f} mm worst60={r['worst'] * 1000:.3f} mm verts={len(r['pos'])} tris={len(r['faces'])} top={r['pos'][:, 2].max():.3f}/{m['pos'][:, 2].max():.3f} joints={len(r['names'])} not in the export: {[n for n in r['names'] if n not in names][:9]}")
