"""Adds "uma_accessories" to packed models: only what sits on the hair (hats, ribbons, clips, glasses), to fly off
together when the helmet is shot away. The mod's hair with accessories is one mesh, so this keeps what the same
character's bare hair doesn't have.
Patches with the colours of the hair itself are left out. For those it needs the hair pictures of the export.
Usage (Blender, for its mathutils): blender -b --factory-startup --python loose.py --
    <characters folder> <out folder> <folder with tex_chr..._hair_diff pictures, searched with its subfolders> <id>...
Writes <uma>.umr with all her outfits into the out folder; only the given ones are changed.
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
MORE = {"1016_00": [(.5, 1, .8, 1)], "1097_00": [(.5, 1, .37, 1)], "1097_90": [(.5, 1, .37, 1)],
        "1129_00": [(0, .5, .495, .56)], "1129_01": [(0, .5, .495, .56)]}  # Almond Eye's hairband


# Things to take whole, whatever their colour
WHOLE = {"1138_00": [(0, .38, .59, 1)],  # Forever Young's hat, as red as her hair, and her glasses
         "1135_00": [(.43, .71, 0, .38)],  # the covers over Stay Gold's ears
         "1140_00": [(.73, .84, .31, .51)],  # the bow on Marche Lorraine's cap
         "1038_00": [(0, .83, 0, .78)],  # the covers over Curren Chan's ears
         "1130_00": [(.50, .63, .55, .78)],  # the straps between Lucky Lilac's ear covers and cheek guards, as red as her hair
         "1090_00": [(.69, .87, .76, .94)], "1090_90": [(.69, .87, .76, .94)],  # the cover over Verxina's left ear
         "1091_00": [(.60, .80, .12, .34)],  # the same for Vivlos
         "1116_00": [(.50, .94, .49, .90)]}  # Gentildonna's black ribbons and the cover over her right ear
SEWN = {"1127_00": [(.588, .91, .69, 1), (.63, .90, .52, .74), (.83, 1, .34, .53), (.93, 1, .35, .82), (.965, 1, .02, .36), (.86, .94, .66, .80)],  # the same for a hat that is one piece with the hair: Fenomeno's cap
        "1038_00": [(0, .435, .43, .50)]}  # Curren Chan's headband
SKIP = {"1083_00": [(.63, .69, .36, .45)],  # Symboli Kris S's hair tie stays in her hair
        "1097_90": [(0, .64, .68, 1)]}  # Still in Love's own ears, which go through her casual headdress
# Marche Lorraine never takes her cap off: the game has no head without it, and there is a hole and no ears underneath. Her
# "bare" head is the one in her casual cap, so here it becomes this same head without the things that fly off.
CAP_STAYS = ("1140_00", "1140_01")


def inside(u, w, boxes):
    return any(((u >= a - .001) & (u <= b + .001) & (w >= c - .001) & (w <= d + .001)).all() for a, b, c, d in boxes)


def read_picture(folder, model):
    import bpy
    path = sorted(Path(folder).rglob(f"tex_chr{model}_hair_diff.*"))[0]; image = bpy.data.images.load(str(path.resolve())); w, h = image.size
    a = np.empty(w * h * 4, np.float32); image.pixels.foreach_get(a); return np.round(a.reshape(h, w, 4)[::-1] * 255)


def groups(keys, index):
    first = {}; same = np.array([first.setdefault(tuple(k), i) for i, k in enumerate(keys.tolist())]); up = list(range(len(keys)))
    def top(i):
        while up[i] != i: up[i] = up[up[i]]; i = up[i]
        return i
    for a, b, c in same[index].tolist():
        a = top(a); up[top(b)] = a; up[top(c)] = a
    return np.array([top(i) for i in same[index[:, 0]].tolist()])


def loose(surface, bare, head, picture, head_bone):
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
    where = lambda v: (uv[v, 0], 1 - uv[v, 1]); stiff = (surface["weights"] * (surface["bones"] == head_bone)).sum(1) > .95 * surface["weights"].sum(1)  # strands of hair swing, hats don't
    for k in np.unique(patches):
        mine = patches == k; v = np.unique(tri[mine]); keep[mine] = np.median(away[v]) > FAR or inside(*where(v), more)
    for k in np.unique(pieces):
        mine = pieces == k; v = np.unique(tri[mine]); small = len(v) < 700
        if small and inside(*where(v), SKIP.get(model, [])): keep[mine] = False
        elif small and inside(*where(v), boxes): keep[mine] = True
        elif small: keep[mine] = (np.median(away[v]) > CLOSE or keep[mine].mean() > .5) and (like_hair[mine].mean() < .6 or model in CAP_STAYS)
        else:  # sewn to the hair: triangle by triangle
            keep[mine] &= like_hair[mine] < .6
            for t in np.nonzero(mine)[0] if model in SEWN else (): keep[t] = stiff[tri[t]].all() and (keep[t] or inside(*where(tri[t]), SEWN[model]))
        if p[v, 1].max() < head[1] + LOWEST: keep[mine] = False
    return keep


def cut(surface, keep):
    used, index = np.unique(surface["index"][keep], return_inverse=True)
    return {**{k: surface[k][used] for k in ("pos", "nor", "uv", "bones", "weights")}, "name": surface["name"], "index": index.reshape(-1, 3), "shapes": {}}


if __name__ == "__main__":
    src, out, pictures, *ids = sys.argv[sys.argv.index("--") + 1:]
    umas = {uma: model_file.read(Path(src) / f"{uma}.umr") for uma in sorted({model_file.uma_of(name) for name in ids})}
    for name in ids:
        header, meshes = umas[model_file.uma_of(name)][name]; meshes.pop("uma_accessories", None)
        every = [s for s in meshes["uma_head"] if s["name"].startswith("accessory:")]; bare = next(s for s in meshes["uma_head"] if s["name"].startswith("bare:"))
        head_bone, head = next((i, b["rest"][9:12]) for i, b in enumerate(header["bones"]) if b["name"] == "head"); found = []
        for s in every:
            keep = np.ones(len(s["index"]), bool) if "_Alpha" in s["name"] else loose(s, bare, head, read_picture(pictures, s["name"].split("chr")[1][:7]), head_bone)
            if keep.any(): found.append(cut(s, keep))
            if s["name"].split("chr")[1][:7] in CAP_STAYS:
                rest = {**cut(s, ~keep), "name": bare["name"]}; meshes["uma_head"] = [rest if x is bare else x for x in meshes["uma_head"]]
                header["textures"][bare["name"]] = header["textures"][s["name"].removeprefix("accessory:")]
        meshes["uma_accessories"] = found
        print("LOOSE", name, "head", np.round(head, 2), [(len(s["pos"]), len(s["index"])) for s in found], "from", [len(s["index"]) for s in every])
    Path(out).mkdir(parents=True, exist_ok=True)
    for uma, outfits in umas.items(): model_file.write(Path(out) / f"{uma}.umr", outfits)
