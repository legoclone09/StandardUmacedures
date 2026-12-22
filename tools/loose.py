"""Adds "uma_accessories" to packed models: only what sits on the hair (hats, ribbons, clips, glasses), to fly off
together when the helmet is shot away. The mod's hair with accessories is one mesh, so this keeps what the same
character's bare hair doesn't have.
Patches with the colours of the hair itself are left out. For those it needs the hair pictures of the export.
Usage (Blender, for its mathutils): blender -b --factory-startup --python loose.py --
    <characters folder> <out folder> <folder with tex_chr..._hair_diff pictures, searched with its subfolders> <id>...
"""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_file
from accessories import BOXES

FAR = .0022    # metres from the bare hair: a patch of texture further away than this isn't hair
CLOSE = .0006  # small separate pieces lie closer than this only when they are hair
LOWEST = -.12  # below the head joint: ribbons around the ends of long hair would circle far away from the rest
# More places on the texture (u0, u1, v0, v1; v from the bottom) for things that hug the hair.
MORE = {"1016_00": [(.5, 1, .8, 1)], "1097_00": [(.5, 1, .37, 1)]}


WHOLE = {"1138_00": [(0, .38, .59, 1)]}  # Forever Young's hat, as red as her hair, and her glasses
SKIP = {"1083_00": [(.63, .69, .36, .45)]}  # Symboli Kris S's hair tie stays in her hair


def inside(u, w, boxes):
    return any(((u >= a - .001) & (u <= b + .001) & (w >= c - .001) & (w <= d + .001)).all() for a, b, c, d in boxes)


def read_picture(folder, model):
    import bpy
    path = sorted(Path(folder).rglob(f"tex_chr{model}_hair_diff.*"))[0]; image = bpy.data.images.load(str(path)); w, h = image.size
    a = np.empty(w * h * 4, np.float32); image.pixels.foreach_get(a); return np.round(a.reshape(h, w, 4)[::-1] * 255)


def groups(keys, index):
    first = {}; same = np.array([first.setdefault(tuple(k), i) for i, k in enumerate(keys.tolist())]); up = list(range(len(keys)))
    def top(i):
        while up[i] != i: up[i] = up[up[i]]; i = up[i]
        return i
    for a, b, c in same[index].tolist():
        a = top(a); up[top(b)] = a; up[top(c)] = a
    return np.array([top(i) for i in same[index[:, 0]].tolist()])


def loose(surface, bare, head, picture):
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    p, uv, tri = surface["pos"], surface["uv"], surface["index"]
    tree = BVHTree.FromPolygons(bare["pos"].tolist(), bare["index"].tolist())
    away = np.array([tree.find_nearest(Vector(q))[3] for q in p.tolist()])
    model = surface["name"].split("chr")[1][:7]; boxes, more = BOXES.get(model, []) + WHOLE.get(model, []), MORE.get(model, [])
    pieces = groups(np.round(p, 5), tri); patches = groups(np.concatenate([np.round(p, 5), np.round(uv, 4)], 1), tri); keep = np.zeros(len(tri), bool)
    # Several spots of every triangle on the picture, and the colours that the certain hair has there
    spots = np.array([(1, 1, 1), (4, 1, 1), (1, 4, 1), (1, 1, 4)], float); spots /= spots.sum(1, keepdims=True); at = np.einsum("sk,tkc->tsc", spots, uv[tri]) % 1; h, w_ = picture.shape[:2]
    colour = picture[np.minimum((at[..., 1] * h).astype(int), h - 1), np.minimum((at[..., 0] * w_).astype(int), w_ - 1), :3].astype(int)
    certain = colour[(away[tri] < .0004).all(1)].reshape(-1, 3); values, times = np.unique(certain // 12, axis=0, return_counts=True); values = values[times > .002 * len(certain)] * 12 + 6
    like_hair = (np.abs(colour[:, :, None] - values).max(-1).min(-1) < 14).mean(1)
    where = lambda v: (uv[v, 0], 1 - uv[v, 1])
    for k in np.unique(patches):
        mine = patches == k; v = np.unique(tri[mine]); keep[mine] = np.median(away[v]) > FAR or inside(*where(v), more)
    for k in np.unique(pieces):
        mine = pieces == k; v = np.unique(tri[mine]); small = len(v) < 700
        if small and inside(*where(v), SKIP.get(model, [])): keep[mine] = False
        elif small and inside(*where(v), boxes): keep[mine] = True
        elif small: keep[mine] = (np.median(away[v]) > CLOSE or keep[mine].mean() > .5) and like_hair[mine].mean() < .6
        else: keep[mine] &= like_hair[mine] < .6  # sewn to the hair: triangle by triangle
        if p[v, 1].max() < head[1] + LOWEST: keep[mine] = False
    return keep


def cut(surface, keep):
    used, index = np.unique(surface["index"][keep], return_inverse=True)
    return {**{k: surface[k][used] for k in ("pos", "nor", "uv", "bones", "weights")}, "name": surface["name"], "index": index.reshape(-1, 3), "shapes": {}}


if __name__ == "__main__":
    src, out, pictures, *ids = sys.argv[sys.argv.index("--") + 1:]
    for name in ids:
        header, meshes = model_file.read(Path(src) / name / "model.umr"); header.pop("meshes"); meshes.pop("uma_accessories", None)
        every = [s for s in meshes["uma_head"] if s["name"].startswith("accessory:")]; bare = next(s for s in meshes["uma_head"] if s["name"].startswith("bare:"))
        head = next(b["rest"][9:12] for b in header["bones"] if b["name"] == "head"); found = []
        for s in every:
            keep = np.ones(len(s["index"]), bool) if "_Alpha" in s["name"] else loose(s, bare, head, read_picture(pictures, s["name"].split("chr")[1][:7]))
            if keep.any(): found.append(cut(s, keep))
        meshes["uma_accessories"] = found; (Path(out) / name).mkdir(parents=True, exist_ok=True); model_file.write(Path(out) / name / "model.umr", header, meshes)
        print("LOOSE", name, "head", np.round(head, 2), [(len(s["pos"]), len(s["index"])) for s in found], "from", [len(s["index"]) for s in every])
