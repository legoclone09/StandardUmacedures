"""Makes a converted character look drunk: spiral eyes, the game's own blush and a silly open-mouthed smile.
<Blender's python> drunk.py <converted folder> <the .pmx> <spiral picture> [sometimes]     (once, between convert.py and pack.py)
With "sometimes" the character is normal and only gets this look while drunk on beer. Without it they always have it.
"sometimes" also makes the face they have while drinking: the game's own >< eyes (pfb_eff_chr_emo_eye_002, 6 cm wide, mirrored
on one side, standing still; the picture next to the spiral's) and the mouth open in an O, the game's Mouth_32.
The spiral is the game's own (3d/effect/charaemotion/pfb_eff_chr_emo_eye_000): 5 cm wide on the original character,
shown mirrored on both eyes, one turn a second. The eyes under it are closed with the game's "eyes hidden" shape.
The game turns the spirals and lets the head loll for characters that have "drunk" in their model file.
"""
import re, shutil, struct, sys, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import model_file
from faces import AWAY, connected, read

SMILE = {"smile_closed": .55, "smile_open": .9, "brow_r_inner_raiser": 1, "brow_l_inner_raiser": 1, "brow_raiser": .25}
KEEP = {"uma_talk": .45}  # the only movement left: mumbling
WIDE, GAP = .05 * .9767, .0008  # width of the picture on the original character (a .pmx is a bit smaller), how far it stands off the skin, metres
SPIRAL, CHEEK = "uma_spiral", "uma_cheek"
GULP = {"brow_r_inner_raiser": .5, "brow_l_inner_raiser": .5}
SQUEEZE, SQUEEZE_WIDE, SQUEEZE_PICTURE = "uma_squeeze", .06 * .9767, "tex_eff_chr_emo_eye_002.png"
BAND_DOWN, BAND_OUT, BAND_WIDE, BAND_HIGH, RED = .036, .046, .024, .0115, 186  # the blush: below the eyes, away from the middle, spread, metres; green left on white skin
BROW_GAP, SQUEEZE_TOP = .003, ((.12, .78), (.02, .6))  # how far eyebrows stay above the picture, metres; >< from its left to its right edge and how high it is there, in half widths
HIDDEN, ROUND = r"Eye_22_[LR](\W|$)", r"Mouth_32_0(\W|$)"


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


def cheeks(normal, now, eyes, number):
    """The game's own blush, the character's picture for strong blushing (cheek1), larger than in the game: its two spots become
    one band over both cheeks and the nose. normal and now: the face at rest and in the pose the blush has to follow. eyes: the
    surface with the eyes. number: the character's, e.g. 1094. Returns the surface, the picture and how many layers of it make
    everyone about as red."""
    picture = Path(__file__).resolve().parents[2] / f"Models/cheeks/tex_chr{number}_00_cheek1.png"; a = read_png(picture)[..., :3].astype(float); h, w, _ = a.shape
    high = eyes["pos"][:, 1]; high = (high.min() + high.max()) / 2 - BAND_DOWN; p = now["pos"].astype(float); uvs, soft = {}, []
    for half in (0, 1):  # where the spot on this half of the picture is and how far it spreads
        dark = 255 - a[..., 1]; dark[dark < 4] = 0; y, x = np.mgrid[:h, :w] + .5; dark[(x > w / 2) != half] = 0; t = dark.sum()
        cx, cy = (x * dark).sum() / t, (y * dark).sum() / t; sx, sy = np.sqrt((dark * (x - cx) ** 2).sum() / t), np.sqrt((dark * (y - cy) ** 2).sum() / t)
        soft.append(np.median(a[(abs(x - cx) < 6) & (abs(y - cy) < 14)][:, 1])); side = 1 if half else -1
        uvs[half] = np.c_[(cx + (p[:, 0] - side * BAND_OUT) / BAND_WIDE * sx) / w, (cy - (p[:, 1] - high) / BAND_HIGH * sy) / h]
    layers = float(np.log(((RED / 255 + .055) / 1.055) ** 2.4) / np.log(((np.mean(soft) / 255 + .055) / 1.055) ** 2.4))
    # Only the triangles the blush colours.
    f = np.asarray(normal["index"]).reshape(-1, 3); spots = np.array([(1, 0, 0), (0, 1, 0), (0, 0, 1), (.5, .5, 0), (.5, 0, .5), (0, .5, .5), (1 / 3, 1 / 3, 1 / 3)]); left = np.ones((len(f), len(spots)))
    linear = lambda c: ((c / 255 + .055) / 1.055) ** 2.4
    for half in (0, 1):
        q = np.einsum("sk,tkc->tsc", spots, uvs[half][f]); q[..., 0] = np.clip(q[..., 0], *((.5, 1) if half else (0, .5))); at = np.clip((q * [w, h]).astype(int), 0, [w - 1, h - 1])
        dark = np.min([linear(a[np.clip(at[..., 1] + dy, 0, h - 1), np.clip(at[..., 0] + dx, 0, w - 1)]).min(-1) for dy in (-6, 0, 6) for dx in (-6, 0, 6)], 0); left *= dark
    use = f[((left ** layers).min(1) < .99) & (p[f][:, :, 2].max(1) > 0)]
    keep, index = np.unique(use, return_inverse=True); print(f"cheeks of {number}: {layers:.1f} layers, on {len(use)} triangles of the face")
    return dict(name=CHEEK, pos=now["pos"][keep], nor=now["nor"][keep], uv=uvs[0][keep], uv2=uvs[1][keep], bones=normal["bones"][keep], weights=normal["weights"][keep], index=index.ravel(), shapes={k: v[keep] for k, v in now["shapes"].items()}), picture, round(layers, 2)


def turn_covers(face, pieces):
    """The skin that closes over hidden eyes normally sits inside the head, facing back. Turns it to face forward."""
    for piece in pieces:
        p = face["pos"][piece]
        if len(piece) > 60 or np.ptp(p[:, 0]) < .04 or p[:, 2].mean() < .08 or (face["nor"][piece][:, 2] > 0).mean() > .5: continue
        face["nor"] = face["nor"].copy(); face["nor"][piece] *= -1; print(f"eye cover: {len(piece)} points turned to the front")


def front(points, tri):
    """Depth of the front of a surface at each point's x and y; -inf where there is none."""
    a, b, c = (tri[:, k][:, :2] for k in range(3)); area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    ok = np.abs(area) > 1e-10; a, b, c, area, tri = a[ok], b[ok], c[ok], area[ok], tri[ok]; out = np.full(len(points), -np.inf)
    for i, (x, y) in enumerate(points):
        v = ((x - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (y - a[:, 1])) / area
        w = ((b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (x - a[:, 0]) * (b[:, 1] - a[:, 1])) / area; hit = (v >= 0) & (w >= 0) & (v + w <= 1)
        if hit.any(): z = tri[hit, :, 2]; out[i] = (z[:, 0] * (1 - v - w)[hit] + z[:, 1] * v[hit] + z[:, 2] * w[hit]).max()
    return out


def game_shape(surfaces, pmx, wanted):
    """One of the game's own shapes for each face surface. HIDDEN: skin closes over the eyes, lashes sink into the head."""
    model = read(pmx); name = lambda i: model["mats"][model["fm"][i]]
    offsets = np.zeros_like(model["pos"])
    for n, v, d in model["morphs"]:
        if re.match(wanted, n): np.add.at(offsets, v, d)
    assert np.abs(offsets).max() > .003, f"the .pmx has no shape {wanted}"
    if wanted == ROUND: offsets[np.linalg.norm(offsets, axis=1) > .05] = AWAY  # teeth that aren't needed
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


def drunk_head(surfaces, pmx, mood=SMILE, keep=KEEP, picture=SPIRAL, wide=WIDE, mouth=None):
    """The surfaces of a drunk head without its hair: smiling, the eyes hidden, a spiral on each. Also returns the face.
    The given surfaces stay as they are."""
    surfaces = [dict(s) for s in surfaces if "hair" not in s["name"]]; eye = next(s for s in surfaces if "_eye" in s["name"])
    mids = [(e.min(0) + e.max(0)) / 2 for e in (eye["pos"][eye["pos"][:, 0] * side > 0] for side in (-1, 1))]
    face = next(s for s in surfaces if "_face" in s["name"]); pieces = connected(np.asarray(face["index"]).reshape(-1, 3), face["pos"])
    closed, size = game_shape(surfaces, pmx, HIDDEN)
    if mouth: closed = [a + b for a, b in zip(closed, game_shape(surfaces, pmx, mouth)[0])]
    moves = np.abs(face["shapes"]["brow_raiser"]).max(1) > .001
    calm = face["pos"]
    for s, sunk in zip(surfaces, closed):
        s["pos"] = s["pos"] + sum((w * s["shapes"][t] for t, w in mood.items() if t in s["shapes"]), np.zeros_like(s["pos"])) + sunk
        s["shapes"] = {t: s["shapes"][t] * w for t, w in keep.items() if t in s["shapes"]}
    if mouth: tongue_in(face, calm)
    near = face["pos"][np.asarray(face["index"]).reshape(-1, 3)]; half = wide / 2 * size
    lift_brows(surfaces, face, moves, mids, half, picture); parts = []
    for mid in mids:  # a round grid on each eye that follows the skin
        rings, steps = 8, 28; r = np.r_[0, np.repeat(np.arange(1, rings + 1) / rings, steps)]; a = np.r_[0, np.tile(np.arange(steps) / steps * 2 * np.pi, rings)]
        disc = np.c_[np.cos(a) * r, np.sin(a) * r]; at = mid[:2] + disc * half; z = front(at, near); ok = np.isfinite(z)
        M = np.c_[np.ones(len(at)), disc, disc ** 2, disc[:, :1] * disc[:, 1:]]; k = np.linalg.lstsq(M[ok], z[ok], rcond=None)[0]; bent = M @ k
        z = np.where(ok, z, bent); print(f"{picture} at {mid.round(4)}, {half * 2000:.0f} mm wide; the skin there is within {np.abs(z - bent).max() * 1000:.1f} mm of a smooth bend"); bent = np.maximum(z, bent - .001) + GAP
        tri = [(0, 1 + i, 1 + (i + 1) % steps) for i in range(steps)]
        for q in range(rings - 1):
            for i in range(steps):
                p, n = 1 + q * steps, 1 + (i + 1) % steps + q * steps; tri += [(p + i, p + i + steps, n + steps), (p + i, n + steps, n)]
        slope = np.c_[-(k[1] + 2 * k[3] * disc[:, 0] + k[5] * disc[:, 1]) / half, -(k[2] + 2 * k[4] * disc[:, 1] + k[5] * disc[:, 0]) / half, np.ones(len(at))]
        parts.append((np.c_[at, bent], slope / np.linalg.norm(slope, axis=1, keepdims=True), disc * (-.5 if picture == SQUEEZE and mid[0] < 0 else .5, -.5) + .5, np.array(tri)[:, ::-1]))
    count = len(parts[0][0]); bone = eye["bones"][0][np.argmax(eye["weights"][0])]
    bones = np.zeros((2 * count, eye["bones"].shape[1]), int); weights = np.zeros((2 * count, eye["weights"].shape[1])); bones[:, 0] = bone; weights[:, 0] = 1
    surfaces = [s for s in surfaces if s is not eye]
    surfaces.append(dict(name=picture, pos=np.r_[parts[0][0], parts[1][0]], nor=np.r_[parts[0][1], parts[1][1]], uv=np.r_[parts[0][2], parts[1][2]],
                         bones=bones, weights=weights, index=np.r_[parts[0][3], parts[1][3] + count].ravel(), shapes={}))
    turn_covers(face, pieces); return surfaces, face


def tongue_in(face, calm):
    """Pushes the inside of the mouth back where it comes a little through the skin around an open mouth (Vivlos' tongue in Mouth_32)."""
    f = np.asarray(face["index"]).reshape(-1, 3); p = face["pos"] = face["pos"].copy(); inside = np.zeros(len(p), bool)
    may = np.nonzero((calm[:, 1] < calm[:, 1].min() + .45 * np.ptp(calm[:, 1])) & (np.abs(calm[:, 0]) < .045) & (calm[:, 2] > 0))[0]
    inside[may] = front(calm[may, :2], calm[f]) - calm[may, 2] > .002; inner, skin = f[inside[f].all(1)], f[~inside[f].any(1)]
    mix = np.array([(3, 0, 0), (0, 3, 0), (0, 0, 3), (1, 1, 1), (1.5, 1.5, 0), (0, 1.5, 1.5), (1.5, 0, 1.5), (2, .5, .5), (.5, 2, .5), (.5, .5, 2)]) / 3; moved = np.zeros(len(p), bool)
    for _ in range(4):
        at = np.einsum("kc,tcx->tkx", mix, p[inner]); out = at[..., 2] - front(at.reshape(-1, 3)[:, :2], p[skin]).reshape(at.shape[:2]) + .0006
        far = np.where(out < .003, out, 0).max(1); back = np.zeros(len(p))  # more than that is something else, such as the neck
        for k in range(3): np.maximum.at(back, inner[:, k], far)
        p[:, 2] -= back; moved |= back > 0
    if moved.any(): print(f"{moved.sum()} points of the inside of the mouth pushed back behind the skin")


def lift_brows(surfaces, face, moves, mids, half, picture):
    """Moves the eyebrows up along the forehead, both the same, if they would touch the pictures on the eyes."""
    # Not everyone has a second copy of them to show through the hair (Fenomeno). Then take the ones on the face, which brow shapes move.
    brows = next((s for s in surfaces if "_mayu" in s["name"]), {"pos": face["pos"][moves]}); short = [0]
    for mid in mids:
        p = brows["pos"][brows["pos"][:, 0] * mid[0] > 0]; x = (p[:, 0] - mid[0]) / half; p, x = p[np.abs(x) < .95], x[np.abs(x) < .95]
        top = np.interp(x * (-.5 if mid[0] < 0 else .5) + .5, *SQUEEZE_TOP, left=-9, right=-9) if picture == SQUEEZE else np.sqrt(np.maximum(.95 ** 2 - x ** 2, 0))
        if len(p): short.append((mid[1] + top * half + BROW_GAP - p[:, 1]).max())
    up = max(short)
    if up <= 0: return
    # The face has the same eyebrows again; the ones above are the copy that shows through the hair.
    f = np.asarray(face["index"]).reshape(-1, 3); same = np.array([np.abs(brows["pos"] - p).max(1).min() < 1e-4 for p in face["pos"]]); whole = same[f].all(1); mixed = (same[f].any(1) & ~whole).sum(); skin = face["pos"][f[~whole]]
    def lifted(old):
        new = old + [0, up, 0]; there, was = front(new[:, :2], skin), front(old[:, :2], skin); ok = np.isfinite(there) & np.isfinite(was)
        new[ok, 2] = there[ok] + np.maximum(old[ok, 2] - was[ok], .0005); return new
    face["pos"] = face["pos"].copy(); face["pos"][same] = lifted(face["pos"][same]); brows["pos"] = lifted(brows["pos"])
    print(f"eyebrows {up * 1000:.1f} mm up, clear of {picture}; {same.sum()} of the face's points went along ({len(brows['pos'])} in the copy), {mixed} triangles stretched")


def always(head, meshes, pmx):
    """Drunk for good: takes the place of the normal head."""
    head["drunk"] = True; eye = next(s["name"] for s in meshes["uma_head"] if "_eye" in s["name"]); normal = next(s for s in meshes["uma_head"] if "_face" in s["name"])
    eyes = next(s for s in meshes["uma_head"] if s["name"] == eye)
    surfaces, face = drunk_head(meshes["uma_head"], pmx); cheek, picture, head["blush"] = cheeks(normal, face, eyes, Path(pmx).name[:4])
    meshes["uma_head"] = surfaces + [cheek] + [s for s in meshes["uma_head"] if "hair" in s["name"]]; head["textures"].pop(eye); return picture


def sometimes(head, meshes, pmx):
    """Two more heads next to the normal one, which the mod shows while they are drunk or drinking."""
    normal, eyes = (next(s for s in meshes["uma_head"] if part in s["name"]) for part in ("_face", "_eye"))
    drunk = drunk_head(meshes["uma_head"], pmx); gulp = drunk_head(meshes["uma_head"], pmx, GULP, {}, SQUEEZE, SQUEEZE_WIDE, ROUND)
    for slot, (surfaces, face) in (("uma_drunk", drunk), ("uma_drink", gulp)):
        cheek, picture, head["blush"] = cheeks(normal, face, eyes, Path(pmx).name[:4]); meshes[slot] = surfaces + [cheek]
    head["textures"][SQUEEZE] = SQUEEZE_PICTURE; return picture


def main(folder, pmx, picture, when="always"):
    folder = Path(folder); head, meshes = model_file.read(folder / "model.umr"); head.pop("meshes", None)
    if head.get("drunk") or "uma_drunk" in meshes: sys.exit("already done; run convert.py again first")
    if when == "sometimes": red = sometimes(head, meshes, pmx); shutil.copy(Path(picture).with_name(SQUEEZE_PICTURE), folder)
    else: red = always(head, meshes, pmx)
    shutil.copy(red, folder); shutil.copy(picture, folder); head["textures"] |= {SPIRAL: Path(picture).name, CHEEK: red.name}
    model_file.write(folder / "model.umr", head, meshes); print("done")


if __name__ == "__main__": main(*sys.argv[1:5])
