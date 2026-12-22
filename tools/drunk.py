"""Makes a converted character look drunk: spiral eyes, a flushed face and a silly open-mouthed smile.
<Blender's python> drunk.py <converted folder> <the .pmx> <spiral picture> [sometimes]     (once, between convert.py and pack.py)
With "sometimes" the character is normal and only gets this look while drunk on beer. Without it they always have it.
The spiral is the game's own (3d/effect/charaemotion/pfb_eff_chr_emo_eye_000): 5 cm wide on the original character,
shown mirrored on both eyes, one turn a second. The eyes under it are closed with the game's "eyes hidden" shape.
The game turns the spirals and lets the head loll for characters that have "drunk" in their model file.
"""
import re, shutil, struct, sys, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import model_file
from faces import connected, read

SMILE = {"smile_closed": .55, "smile_open": .9, "brow_r_inner_raiser": 1, "brow_l_inner_raiser": 1, "brow_raiser": .25}
KEEP = {"uma_talk": .45}  # the only movement left: mumbling
WIDE, GAP = .05 * .9767, .0008  # width of the picture on the original character (a .pmx is a bit smaller), how far it stands off the skin, metres
SPIRAL, BLUSH = "uma_spiral", "uma_blush"


def png(path, a):
    """Writes RGBA bytes (first row on top)."""
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    rows = b"".join(b"\0" + r.tobytes() for r in a)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", a.shape[1], a.shape[0], 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def read_png(path):
    d = Path(path).read_bytes(); at, body = 8, b""
    while at < len(d):
        n, k = struct.unpack(">I4s", d[at:at + 8]); part = d[at + 8:at + 8 + n]; at += 12 + n
        if k == b"IHDR": w, h, bits, kind = struct.unpack(">2I2B", part[:10])
        elif k == b"IDAT": body += part
    assert bits == 8 and kind in (2, 6), "unexpected PNG"; c = 4 if kind == 6 else 3
    raw = np.frombuffer(zlib.decompress(body), np.uint8).reshape(h, w * c + 1); out = np.zeros((h, w * c), int)
    for y in range(h):
        f, r = raw[y, 0], raw[y, 1:].astype(int); up = out[y - 1] if y else np.zeros(w * c, int)
        if f == 0: out[y] = r
        elif f == 2: out[y] = r + up & 255
        else:
            for i in range(w * c):
                a, b, e = out[y, i - c] if i >= c else 0, up[i], up[i - c] if i >= c else 0
                if f == 1: p = a
                elif f == 3: p = (a + b) // 2
                else: q = a + b - e; p = min((abs(q - a), 0, a), (abs(q - b), 1, b), (abs(q - e), 2, e))[2]
                out[y, i] = r[i] + p & 255
    out = out.reshape(h, w, c).astype(np.uint8); return out if c == 4 else np.dstack([out, np.full((h, w), 255, np.uint8)])


def flush(face, covers):
    """Red cheeks, a red nose and the little strokes that go with them. covers: the pieces of skin over the hidden eyes,
    [(points, their place in the picture, where the face around them would be in the picture), ...] for each triangle."""
    n = face.shape[0]; v, u = np.mgrid[:n, :n] / n + .5 / n; there = (v > .40) & (v < .80) & (u > .06) & (u < .94)
    for _, own, face_uv in covers:
        a, b, c = own; k = np.array([b - a, c - a]).T
        if abs(np.linalg.det(k)) < 1e-9: continue
        x0, y0 = np.maximum(np.floor(own.min(0) * n).astype(int) - 2, 0); x1, y1 = np.ceil(own.max(0) * n).astype(int) + 3
        at = np.stack(np.meshgrid(np.arange(x0, x1), np.arange(y0, y1)), -1) / n + .5 / n; w = (at - a) @ np.linalg.inv(k).T
        near = (w[..., 0] > -.15) & (w[..., 1] > -.15) & (w.sum(-1) < 1.15); to = face_uv[0] + w @ (face_uv[1:] - face_uv[0])
        for full, part in ((u, to[..., 0]), (v, to[..., 1]), (there, np.ones(near.shape, bool))): full[y0:y1, x0:x1][near] = part[near]
    g = lambda cu, cv, su, sv: np.exp(-((u - cu) / su) ** 2 - ((v - cv) / sv) ** 2)
    red = np.clip(.95 * (g(.27, .60, .12, .10) + g(.73, .60, .12, .10)) + .55 * g(.5, .575, .16, .05) + .35 * g(.5, .57, .035, .035), 0, 1)
    out = face.astype(float); tint = np.array((1, .50, .47)); lines = np.zeros((n, n))
    for c in (.27, .73):
        for k in (-1, 0, 1):
            along, across = v - .605, u - (c + k * .038) + (v - .605) * .45
            lines = np.maximum(lines, np.clip(1.6 - np.abs(across) * n / 1.6, 0, 1) * (np.abs(along) < .026))
    for i in range(3): out[..., i] = np.where(there, out[..., i] * (1 - red * (1 - tint[i]) * .68) * (1 - lines * (.10, .50, .46)[i]), out[..., i])
    return out.round().clip(0, 255).astype(np.uint8)


def turn_covers(face, pieces, still):
    """The skin that closes over hidden eyes normally sits inside the head, facing back. Turns it to face forward and
    returns where it is in the picture, next to where the face around it would be. still: points the hiding doesn't move."""
    f = np.asarray(face["index"]).reshape(-1, 3); covers = []
    for piece in pieces:
        p = face["pos"][piece]
        if len(piece) > 60 or np.ptp(p[:, 0]) < .04 or p[:, 2].mean() < .08 or (face["nor"][piece][:, 2] > 0).mean() > .5: continue
        face["nor"] = face["nor"].copy(); face["nor"][piece] *= -1; own = f[np.isin(f, piece).all(1)]; mid = p.mean(0)
        skin = np.nonzero(still & (face["pos"][:, 2] > .085) & (np.abs(face["uv"][:, 0] - .5) < .42) & (np.abs(face["uv"][:, 1] - .5) < .2) & (face["pos"][:, 0] * mid[0] > 0) & (np.linalg.norm(face["pos"][:, :2] - mid[:2], axis=1) < .065))[0]
        M = lambda q: np.c_[np.ones(len(q)), q[:, 0], q[:, 1], q[:, 0] ** 2, q[:, 1] ** 2]
        for _ in range(12):  # lashes that sank into the head don't belong to the skin: drop what fits worst
            fit = np.linalg.lstsq(M(face["pos"][skin]), face["uv"][skin], rcond=None)[0]; off = np.abs(M(face["pos"][skin]) @ fit - face["uv"][skin]).max(1)
            if off.max() < .012 or len(skin) < 25: break
            skin = skin[off <= max(.012, np.percentile(off, 85))]
        covers += [(t, face["uv"][t], M(face["pos"][t]) @ fit) for t in own]
        print(f"eye cover: {len(piece)} points turned to the front, fitted to {len(skin)} points around it within {off.max():.3f} of the picture")
    return covers


def front(points, tri):
    """Depth of the front of a surface at each point's x and y; -inf where there is none."""
    a, b, c = (tri[:, k][:, :2] for k in range(3)); area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    ok = np.abs(area) > 1e-10; a, b, c, area, tri = a[ok], b[ok], c[ok], area[ok], tri[ok]; out = np.full(len(points), -np.inf)
    for i, (x, y) in enumerate(points):
        v = ((x - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (y - a[:, 1])) / area
        w = ((b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (x - a[:, 0]) * (b[:, 1] - a[:, 1])) / area; hit = (v >= 0) & (w >= 0) & (v + w <= 1)
        if hit.any(): z = tri[hit, :, 2]; out[i] = (z[:, 0] * (1 - v - w)[hit] + z[:, 1] * v[hit] + z[:, 2] * w[hit]).max()
    return out


def hidden_eyes(surfaces, pmx):
    """The game's own "eyes hidden" shape for each face surface: skin closes over the eyes, lashes sink into the head."""
    model = read(pmx); name = lambda i: model["mats"][model["fm"][i]]
    offsets = np.zeros_like(model["pos"])
    for n, v, d in model["morphs"]:
        if re.match(r"Eye_22_[LR](\W|$)", n): np.add.at(offsets, v, d)
    assert np.abs(offsets).max() > .01, "the .pmx has no Eye_22 shape"
    turn = lambda p: np.c_[p[:, 0], p[:, 2], -p[:, 1]]; out = []
    face = next(s for s in surfaces if "_face" in s["name"]); used = np.unique(np.asarray(model["faces"])[moved_faces(model, offsets)])
    P, D, U = turn(model["pos"][used]), turn(offsets[used]), model["uv"][used]
    size = np.median(np.ptp(face["pos"], 0)[:2] / np.ptp(P, 0)[:2]); at = (face["pos"].max(0) + face["pos"].min(0)) / 2 - size * (P.max(0) + P.min(0)) / 2
    for _ in range(5):  # settle on the exact place
        near = np.linalg.norm((P * size + at)[:, None] - face["pos"][None], axis=2).argmin(1); q = face["pos"][near]; gap = np.linalg.norm(P * size + at - q, axis=1); ok = gap <= np.percentile(gap, 60)
        size = ((P[ok] - P[ok].mean(0)) * (q[ok] - q[ok].mean(0))).sum() / ((P[ok] - P[ok].mean(0)) ** 2).sum(); at = q[ok].mean(0) - size * P[ok].mean(0)
    for s in surfaces:
        far = np.linalg.norm(s["pos"][:, None] - (P * size + at)[None], axis=2); flip = min((U, np.c_[U[:, 0], 1 - U[:, 1]]), key=lambda u: np.abs(s["uv"] - u[far.argmin(1)]).mean())
        k = (far + .01 * np.linalg.norm(s["uv"][:, None] - flip[None], axis=2)).argmin(1); good = far[np.arange(len(k)), k] < .0005
        print(f"{s['name']}: {good.sum()} of {len(k)} points matched, {(np.abs(D[k][good]).max(1) > 1e-5).sum() if good.any() else 0} move")
        out.append(np.where(good[:, None], D[k] * size, 0))
    return out, size


def moved_faces(model, offsets):
    """Triangles of the materials that make up the face."""
    names = [m[0] if isinstance(m, (tuple, list)) else m.get("name", "") if isinstance(m, dict) else m for m in model["mats"]]
    fm = np.asarray(model["fm"]); return np.isin(fm, [i for i, n in enumerate(names) if any(k in n for k in ("_face", "_eye", "_mayu"))])


def drunk_head(surfaces, pmx):
    """The surfaces of a drunk head without its hair: smiling, the eyes hidden, a spiral on each. Also returns the face,
    and the skin over the eyes as turn_covers() gives it. The given surfaces stay as they are."""
    surfaces = [dict(s) for s in surfaces if "hair" not in s["name"]]; eye = next(s for s in surfaces if "_eye" in s["name"])
    mids = [(e.min(0) + e.max(0)) / 2 for e in (eye["pos"][eye["pos"][:, 0] * side > 0] for side in (-1, 1))]
    face = next(s for s in surfaces if "_face" in s["name"]); pieces = connected(np.asarray(face["index"]).reshape(-1, 3), face["pos"])
    closed, size = hidden_eyes(surfaces, pmx); still = np.abs(next(d for s, d in zip(surfaces, closed) if s is face)).max(1) < 1e-5
    for s, sunk in zip(surfaces, closed):
        s["pos"] = s["pos"] + sum((w * s["shapes"][t] for t, w in SMILE.items() if t in s["shapes"]), np.zeros_like(s["pos"])) + sunk
        s["shapes"] = {t: s["shapes"][t] * w for t, w in KEEP.items() if t in s["shapes"]}
    near = face["pos"][np.asarray(face["index"]).reshape(-1, 3)]; half = WIDE / 2 * size
    parts = []
    for mid in mids:  # a round grid on each eye that follows the skin
        rings, steps = 14, 40; r = np.r_[0, np.repeat(np.arange(1, rings + 1) / rings, steps)]; a = np.r_[0, np.tile(np.arange(steps) / steps * 2 * np.pi, rings)]
        disc = np.c_[np.cos(a) * r, np.sin(a) * r]; at = mid[:2] + disc * half; z = front(at, near); ok = np.isfinite(z)
        M = np.c_[np.ones(len(at)), disc, disc ** 2, disc[:, :1] * disc[:, 1:]]; k = np.linalg.lstsq(M[ok], z[ok], rcond=None)[0]; bent = M @ k
        z = np.where(ok, z, bent); print(f"spiral at {mid.round(4)}, {half * 2000:.0f} mm wide; the skin there is within {np.abs(z - bent).max() * 1000:.1f} mm of a smooth bend"); bent = np.maximum(z, bent - .001) + GAP
        tri = [(0, 1 + i, 1 + (i + 1) % steps) for i in range(steps)]
        for q in range(rings - 1):
            for i in range(steps):
                p, n = 1 + q * steps, 1 + (i + 1) % steps + q * steps; tri += [(p + i, p + i + steps, n + steps), (p + i, n + steps, n)]
        slope = np.c_[-(k[1] + 2 * k[3] * disc[:, 0] + k[5] * disc[:, 1]) / half, -(k[2] + 2 * k[4] * disc[:, 1] + k[5] * disc[:, 0]) / half, np.ones(len(at))]
        parts.append((np.c_[at, bent], slope / np.linalg.norm(slope, axis=1, keepdims=True), disc * (.5, -.5) + .5, np.array(tri)[:, ::-1]))
    count = len(parts[0][0]); bone = eye["bones"][0][np.argmax(eye["weights"][0])]
    bones = np.zeros((2 * count, eye["bones"].shape[1]), int); weights = np.zeros((2 * count, eye["weights"].shape[1])); bones[:, 0] = bone; weights[:, 0] = 1
    surfaces = [s for s in surfaces if s is not eye]
    surfaces.append(dict(name=SPIRAL, pos=np.r_[parts[0][0], parts[1][0]], nor=np.r_[parts[0][1], parts[1][1]], uv=np.r_[parts[0][2], parts[1][2]],
                         bones=bones, weights=weights, index=np.r_[parts[0][3], parts[1][3] + count].ravel(), shapes={}))
    return surfaces, face, turn_covers(face, pieces, still)


def always(head, meshes, folder, pmx, picture):
    """Drunk for good: takes the place of the normal head, with the blush painted into its picture."""
    head["drunk"] = True; eye = next(s["name"] for s in meshes["uma_head"] if "_eye" in s["name"])
    surfaces, face, covers = drunk_head(meshes["uma_head"], pmx); meshes["uma_head"] = surfaces + [s for s in meshes["uma_head"] if "hair" in s["name"]]
    head["textures"].pop(eye); skin = head["textures"][face["name"]]; png(folder / skin, flush(read_png(folder / skin), covers))


def sometimes(head, meshes, pmx):
    """A second head next to the normal one, which the mod shows while they are drunk. The blush is a picture of its own
    that everyone shares (blush.png) and that darkens the skin; uv2 says where on it each point is."""
    surfaces, face, covers = drunk_head(meshes["uma_head"], pmx); face["uv2"] = np.array(face["uv"])
    for points, _, there in covers: face["uv2"][points] = there
    meshes["uma_drunk"] = surfaces; head["textures"][BLUSH] = "blush.png"


def main(folder, pmx, picture, when="always"):
    folder = Path(folder); head, meshes = model_file.read(folder / "model.umr"); head.pop("meshes", None)
    if head.get("drunk") or "uma_drunk" in meshes: sys.exit("already done; run convert.py again first")
    if when == "sometimes": sometimes(head, meshes, pmx); png(folder / "blush.png", flush(np.full((512, 512, 4), 255, np.uint8), []))
    else: always(head, meshes, folder, pmx, picture)
    shutil.copy(picture, folder / Path(picture).name); head["textures"][SPIRAL] = Path(picture).name
    model_file.write(folder / "model.umr", head, meshes); print("done")


if __name__ == "__main__": main(*sys.argv[1:5])
