"""Face animation for a PMX character: the game's face tracks, built from the PMX's own morphs.

face_tracks(path) -> {track name: offsets (vertex count, 3)}, in the vertex order, axes and scale of pmx.py's `pos`.
The game adds tracks up, so each one is chosen for what it does in the game's combinations (EMOTIONS), not on its own.
read(path) is a plain PMX reader that needs no Blender; accessories.py uses it too.
"""
import re, struct
from pathlib import Path
import numpy as np
SCALE = 0.08  # MMD units to metres, as in pmx.py


def read(path):
    """Plain PMX reader without Blender: dict(pos, uv, w, faces, mats, fm, bones, morphs). Morphs are vertex morphs only,
    as (name, vertex indices, offsets in the axes and scale of pos)."""
    data = Path(path).read_bytes(); at = 0

    def u(fmt):
        nonlocal at
        v = struct.unpack_from("<" + fmt, data, at); at += struct.calcsize("<" + fmt); return v
    if u("4s")[0] != b"PMX ": raise ValueError("not a PMX file")
    u("f"); g = u(f"{u('B')[0]}B"); encoding = "utf-8" if g[0] else "utf-16-le"
    extra_uv, vi, ti, mi, bi, oi, ri = g[1:8]

    def text():
        nonlocal at
        n, = u("i"); s = data[at:at + n]; at += n; return s.decode(encoding, "replace")
    def index(size, vertex=False): return u({1: "B" if vertex else "b", 2: "H" if vertex else "h", 4: "i"}[size])[0]
    for _ in range(4): text()
    pos, uv, w = [], [], []
    for _ in range(u("i")[0]):
        x, y, z, _, _, _, s, t = u("8f"); at += 16 * extra_uv
        pos.append((x, z, y)); uv.append((s, 1 - t)); kind, = u("B")
        if kind == 0: w.append([(index(bi), 1.0)])
        elif kind in (1, 3):
            i, j = index(bi), index(bi); k, = u("f"); w.append([(i, k), (j, 1 - k)])
            if kind == 3: at += 36
        elif kind in (2, 4):
            ids = [index(bi) for _ in range(4)]; w.append(list(zip(ids, u("4f"))))
        else: raise ValueError(f"unknown weight type {kind}")
        at += 4
    n, = u("i"); faces = np.frombuffer(data, {1: "<u1", 2: "<u2", 4: "<i4"}[vi], n, at).astype(int).reshape(-1, 3); at += n * vi
    textures = [text().replace("\\", "/") for _ in range(u("i")[0])]
    mats, fm = [], []
    for m in range(u("i")[0]):
        name = text(); text(); at += 65
        tex = index(ti); index(ti); at += 1
        if u("B")[0]: at += 1
        else: index(ti)
        text(); fm += [m] * (u("i")[0] // 3)
        mats.append((name, textures[tex] if 0 <= tex < len(textures) else None))
    bones = []
    for _ in range(u("i")[0]):
        name = text(); text(); x, y, z = u("3f"); parent = index(bi); at += 4; f, = u("H")
        if f & 1: index(bi)
        else: at += 12
        if f & 0x300: index(bi); at += 4
        if f & 0x400: at += 12
        if f & 0x800: at += 24
        if f & 0x2000: at += 4
        if f & 0x20:
            index(bi); at += 8
            for _ in range(u("i")[0]):
                index(bi)
                if u("B")[0]: at += 24
        bones.append((name, (x * SCALE, z * SCALE, y * SCALE), parent))
    record = np.dtype([("v", {1: "<u1", 2: "<u2", 4: "<i4"}[vi]), ("d", "<f4", 3)]); morphs = []
    for _ in range(u("i")[0]):
        name = text(); text(); _, kind = u("2B"); n, = u("i")
        if kind == 1:
            a = np.frombuffer(data, record, n, at)
            morphs.append((name, a["v"].astype(int), a["d"][:, [0, 2, 1]].astype(float) * SCALE))
        sizes = {1: vi + 12, 2: bi + 28, 8: mi + 113, 9: oi + 4, 10: ri + 25}
        at += n * (oi + 4 if kind == 0 else sizes.get(kind, vi + 16))
    return dict(pos=np.array(pos) * SCALE, uv=np.array(uv), w=w, faces=faces, mats=mats, fm=np.array(fm), bones=bones, morphs=morphs)



def connected(faces, pos):
    """Connected pieces of some faces as sorted vertex lists, largest first; vertices at the same place count as one."""
    _, spot = np.unique(np.round(pos / 1e-5).astype(np.int64), axis=0, return_inverse=True)
    spot = spot.ravel(); label = np.arange(spot.max() + 1); corners = spot[faces]
    while True:  # spread the smallest label until nothing changes
        low = label[corners].min(1); new = label.copy()
        for k in range(3): np.minimum.at(new, corners[:, k], low)
        new = new[new]
        if (new == label).all(): break
        label = new
    groups = {}
    for v in np.unique(faces): groups.setdefault(label[spot[v]], []).append(int(v))
    return sorted(groups.values(), key=lambda g: (-len(g), g[0]))


# What the game shows, as weights per track; _x stands for both sides. Used to keep every combination clean.
EMOTIONS = {
    "CONTENT": {"brow_x_inner_raiser": .3, "wrinkler": .5, "smile_closed": 1},
    "HAPPY": {"brow_x_inner_raiser": .5, "wrinkler": .5, "smile_closed": 1, "smile_open": .8},
    "SAD": {"eye_x_lower_lid_raiser": .5, "brow_x_inner_raiser": .8, "brow_lowerer": .5, "wrinkler": .5, "frown_closed": 1},
    "ANGRY": {"brow_x_outer_raiser": .5, "brow_lowerer": 1, "wrinkler": .5, "chin_raiser": 1, "frown_closed": .5},
    "SERIOUS": {"eye_x_lower_lid_raiser": .5, "brow_lowerer": 1, "wrinkler": .5},
    "SHOCKED": {"eye_x_upper_lid_raiser": 1, "eye_x_lower_lid_raiser": .5, "brow_x_inner_raiser": .5, "brow_x_outer_raiser": .5,
                "brow_raiser": 1, "wrinkler": 1, "lips_open": .5, "frown_closed": 1},
    "WINCING": {"eye_x_lower_lid_raiser": .8, "brow_x_inner_raiser": .5, "brow_lowerer": 1, "wrinkler": 1, "lips_open": .5,
                "lips_upper_raiser": .5, "chin_raiser": 1},
    "GRITTED": {"brow_x_outer_raiser": 1, "brow_lowerer": 1, "wrinkler": 1, "lips_open": 1, "lips_upper_raiser": .3},
    "EVIL": {"brow_x_outer_raiser": 1, "brow_lowerer": 1, "wrinkler": 1, "lips_sneer_r": .5, "smile_open": 1, "lips_puller_x": 1},
    "DAZED": {"eye_x_half_closed": 1, "wrinkler": 1, "chin_raiser": 1, "lips_open": 1, "frown_closed": .5},
}


def mix(*parts):  # sum of (scale, {morph: amount})
    total = {}
    for scale, recipe in parts:
        for name, k in recipe.items(): total[name] = total.get(name, 0) + scale * k
    return total


# Mouths the combinations should add up to, written as morph amounts; the tracks are then solved from them.
SMILE, FROWN, ANGRY = {"Mouth_4": 1}, {"Mouth_11": .5, "Mouth_41": .5}, {"Mouth_9": 1}
PARTED, TEETH, LAUGH = {"Mouth_33": .5, "Mouth_36": .2}, {"Mouth_36": .95}, {"Mouth_6": 1}
RECIPES = {
    "wrinkler": {},  # no counterpart
    "brow_lowerer": {"EyeBrow_17": .4, "EyeBrow_22": .3}, "brow_raiser": {"EyeBrow_9": .7, "EyeBrow_21": .2},
    "smile_closed": SMILE, "smile_open": mix((.75, LAUGH), (-.75, SMILE)), "frown_closed": FROWN,
    "chin_raiser": mix((1, ANGRY), (-.5, FROWN)),
    "lips_open": PARTED, "lips_upper_raiser": mix((2.5, TEETH), (-2.5, PARTED)),
    "lips_sneer_r": {"Mouth_19": .5}, "lips_sneer_l": {"Mouth_18": .5},
    "lips_puller_r": {"Mouth_12": .5}, "lips_puller_l": {"Mouth_12": .5}, "uma_talk": {"Mouth_24": .75},
}
for s in "rl":
    RECIPES |= {f"eye_{s}_closed": {"Eye_2": 1}, f"eye_{s}_half_closed": {"Eye_4": .8}, f"eye_{s}_lower_lid_raiser": {"Eye_23": .8},
                f"eye_{s}_upper_lid_raiser": {"Eye_12": 1, "Eye_23": -.4},
                f"brow_{s}_inner_raiser": {"EyeBrow_6": .8, "EyeBrow_9": .25}, f"brow_{s}_outer_raiser": {"EyeBrow_5": .8}}
# The morphs that need no lower teeth fling them out through the back of the head. Added up, that would show, and a negative
# amount would throw them out of the face, so they only go up into the skull, or just down behind the lip for the small mouth.
AWAY, BEHIND_LIP = np.array([0, .045, .020]), np.array([0, .004, -.006])  # metres


def surface(points, triangles):
    """Depth (y) of the front of a triangle surface at each point's x and z; +inf where there is none."""
    a, b, c = (triangles[:, k][:, [0, 2]] for k in range(3)); depth = np.full(len(points), np.inf)
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    ok = np.abs(area) > 1e-10; a, b, c, area, triangles = a[ok], b[ok], c[ok], area[ok], triangles[ok]
    for i, (x, z) in enumerate(points[:, [0, 2]]):
        v = ((x - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (z - a[:, 1])) / area
        w = ((b[:, 0] - a[:, 0]) * (z - a[:, 1]) - (x - a[:, 0]) * (b[:, 1] - a[:, 1])) / area
        hit = (v >= 0) & (w >= 0) & (v + w <= 1)
        if hit.any(): t = triangles[hit, :, 1]; depth[i] = (t[:, 0] * (1 - v - w)[hit] + t[:, 1] * v[hit] + t[:, 2] * w[hit]).min()
    return depth


def pose(tracks, weights):
    total = np.zeros_like(tracks["wrinkler"])
    for name, w in weights.items():
        for track in ([name.replace("_x", "_" + s) for s in "rl"] if "_x" in name else [name]): total += w * tracks[track]
    return total


def keep_clear(tracks, pos, moving, faces, solid, movers, poses, gap, side):
    """Shift the `moving` vertices in depth, in proportion to how far each track moves them, until they stay `gap` in front of
    (side -1) or behind (side 1) the `solid` triangles in every pose. Straight moves over a rounded
    face sink into it."""
    if not len(moving): return
    travel = {t: np.linalg.norm(tracks[t][moving], axis=1) for t in movers}; k = np.zeros(len(moving))
    for weights in poses:
        now = pos + pose(tracks, weights); at = now[moving]; depth = surface(at, now[solid])
        need = np.where(np.isfinite(depth), side * (depth - at[:, 1]) + gap, 0)
        have = pose({t: travel.get(t, np.zeros(len(moving))) for t in tracks}, weights)
        sunk = (need > 0) & (have > 1e-3)
        k[sunk] = np.maximum(k[sunk], need[sunk] / have[sunk])
    k = np.minimum(k, .6); at = np.full(len(pos), -1); at[moving] = range(len(moving))
    edges = at[np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])]; edges = edges[(edges >= 0).all(1)]
    for _ in range(3):  # spread to neighbours, so nothing gets spiky
        total, count = np.zeros(len(k)), np.full(len(k), 1e-9)
        for i, j in ((0, 1), (1, 0)): np.add.at(total, edges[:, i], k[edges[:, j]]); np.add.at(count, edges[:, i], 1)
        k = np.maximum(k, total / count)
    for t in movers: tracks[t][moving, 1] += side * k * travel[t]


def face_tracks(path):
    """The game's face tracks (and uma_talk) as {name: offsets (vertex count, 3)}, axes and scale of read()['pos']."""
    model = read(path); pos = model["pos"]; morphs = {}
    for name, v, offset in model["morphs"]:  # parts of one morph that sit on different meshes are added together
        m = re.match(r"((?:EyeBrow|Eye|Mouth)_\d+)_([RL0])", name)
        if m: np.add.at(morphs.setdefault((m[1], m[2]), np.zeros(pos.shape)), v, offset)
    for (name, _), offset in morphs.items():
        if name.startswith("Mouth"): offset[np.linalg.norm(offset, axis=1) > .05] = BEHIND_LIP if name == "Mouth_33" else AWAY
    brow = np.linalg.norm(morphs["EyeBrow_22", "R"] + morphs["EyeBrow_22", "L"], axis=1) > .003
    tracks = {}
    for track, recipe in RECIPES.items():
        side = re.match(r"(?:eye|brow)_([rl])_", track); out = tracks[track] = np.zeros(pos.shape)
        for name, k in recipe.items():
            if name == "EyeBrow_9":  # likewise for the brows: 7 mm up at most
                k *= min(1, .007 / max((morphs[name, "R"] + morphs[name, "L"])[brow, 2].mean(), 1e-9))
            if name == "Eye_12":  # how far this one opens the eyes differs a lot between characters: aim for a fifth of a blink
                wide, blink = (sum(morphs[n, s] for s in "RL")[:, 2] for n in ("Eye_12", "Eye_2"))
                k = np.clip(-.2 * (blink @ blink) / min(wide @ blink, -1e-9), .4, 1.2)
            for s in "0" if name.startswith("Mouth") else side[1].upper() if side else "RL":
                if (name, s) not in morphs: raise KeyError(f"{Path(path).name}: morph {name}_{s} is missing")
                out += k * morphs[name, s]

    part = {end: model["faces"][np.isin(model["fm"], [m for m, (n, _) in enumerate(model["mats"]) if n.endswith(end)])] for end in ("_face", "_eye")}
    face = part["_face"]
    lid = (morphs["Eye_2", "R"] + morphs["Eye_2", "L"])[:, 2]; lid[part["_eye"]] = 0
    mouth = np.linalg.norm(morphs["Mouth_24", "0"], axis=1) > .0005
    skin = face[~brow[face].any(1) & ~(np.abs(lid[face]) > 5e-4).any(1)]
    shown = np.nonzero(brow)[0]; shown = shown[pos[shown, 1] <= surface(pos[shown], pos[skin])]  # frown lines stay hidden
    keep_clear(tracks, pos, shown, model["faces"], skin, [t for t in tracks if t.startswith("brow")], EMOTIONS.values(), .0008, -1)
    outer = lid < -.003  # upper lids and lashes, without the eye white and its shading, which belong behind the iris
    iris = pos[part["_eye"]]
    for piece in connected(face, pos):
        if (pos[piece, 1] > surface(pos[piece], iris)).any() and len(piece) < 200: outer[piece] = False
    lids = [t for t in tracks if t.endswith(("half_closed", "lower_lid_raiser"))]
    blinks = [e | {"eye_x_closed": 1} for e in EMOTIONS.values()]
    keep_clear(tracks, pos, np.nonzero(outer)[0], face, skin, lids, blinks, .0005, -1)
    # That can lift the skin under the brows as well: let the brows ride on it, each as one stiff piece.
    corners = model["faces"][np.isin(model["faces"], shown).all(1)]; under = face[~brow[face].any(1)]
    mix3 = np.array([(3, 0, 0), (0, 3, 0), (0, 0, 3), (1, 1, 1), (1.5, 1.5, 0), (0, 1.5, 1.5), (1.5, 0, 1.5)]) / 3
    for side, sign in (("r", -1), ("l", 1)):
        mine = corners[(pos[corners, 0] * sign > 0).all(1)]; rise = 0
        for weights in [*EMOTIONS.values(), *blinks]:
            if not any(k.endswith("half_closed") for k in weights): continue
            now = pos + pose(tracks, weights); at = np.einsum("kc,tcx->tkx", mix3, now[mine]).reshape(-1, 3)
            depth = surface(at, now[under]); rise = max(rise, (at[:, 1] - depth)[np.isfinite(depth)].max() + .0003)
        tracks[f"eye_{side}_half_closed"][np.unique(mine), 1] -= rise
    # Inside of the mouth: what lies behind the closed lips and chin has to stay there when mouth shapes add up.
    used = np.unique(face[mouth[face].any(1)]); hidden = np.zeros(len(pos), bool)
    hidden[used[pos[used, 1] - surface(pos[used], pos[face]) > .003]] = True
    for piece in connected(face, pos):  # teeth and tongue
        if hidden[piece].mean() > .3 and len(piece) < 200: hidden[piece] = True
    inner = np.nonzero(hidden)[0]
    talking = [{t: w for t, w in e.items() if t != "smile_open"} | {"uma_talk": 1} for e in [{}, *EMOTIONS.values()]]
    keep_clear(tracks, pos, inner, face, skin[~hidden[skin].any(1)], ["lips_open", "lips_upper_raiser", "smile_open", "uma_talk"], [*EMOTIONS.values(), *talking], .001, 1)
    return tracks
