"""Lace, chains and hems are flat pieces with holes. The holes aren't in the picture itself (..._diff) but in the blue of the
..._base picture next to it, which says how solid every spot is. Sheer cloth and
glasses (materials called ..._Alpha0) get their opacity from it as well.
Runs inside Blender, which reads every kind of picture."""
import re
from pathlib import Path
import bpy, numpy as np

SPOTS = np.array([(i, k, 8 - i - k) for i in range(9) for k in range(9 - i)]) / 8  # where a triangle is looked at


def pixels(file):
    """The numbers in a picture as they are, top row first."""
    im = bpy.data.images.load(str(file), check_existing=False); im.colorspace_settings.name = "Non-Color"; w, h = im.size
    a = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(a); bpy.data.images.remove(im)
    return a.reshape(h, w, 4)[::-1]


def solid(picture):
    """How solid every spot of ..._diff is, or None. Faces and eyes use their ..._base picture for something else."""
    picture = Path(picture); at = [picture.with_name(re.sub("_diff$", "_base", picture.stem) + end) for end in (".png", ".webp")]
    file = next((f for f in at if f.is_file() and f.stem != picture.stem), None)
    return None if file is None or re.search("face|_eye", picture.stem) else pixels(file)[..., 2]


def holes(blue, uv, triangles):
    """Which triangles have a hole in them. uv as in the finished model, from the top left corner."""
    h, w = blue.shape; at = np.einsum("sk,tkc->tsc", SPOTS, np.asarray(uv)[triangles]) % 1
    return (blue[(at[..., 1] * h).astype(int) % h, (at[..., 0] * w).astype(int) % w] < .5).any(1)


def glass(blue, name, uv, triangles):
    """The same blue, but with the opacity that the game works out from it wherever those triangles are on the picture."""
    h, w = blue.shape; spot = np.zeros((h, w), bool)
    for t in np.asarray(uv)[triangles] * (w, h):
        n = int(max(np.ptp(t[:, 0]), np.ptp(t[:, 1]))) * 2 + 2; a, b = np.meshgrid(np.arange(n + 1) / n, np.arange(n + 1) / n); ok = a + b <= 1.0001; a, b = a[ok], b[ok]
        p = a[:, None] * t[0] + b[:, None] * t[1] + (1 - a - b)[:, None] * t[2]; spot[p[:, 1].astype(int) % h, p[:, 0].astype(int) % w] = True
    for _ in range(3): spot = spot | np.roll(spot, 1, 0) | np.roll(spot, -1, 0) | np.roll(spot, 1, 1) | np.roll(spot, -1, 1)  # the edges are blended with what is next to them
    least = .5 if "_hair" in name else .2; return np.where(spot, np.clip((blue - least) / (1 - least), 0, 1), blue)  # the game's _Cutoff


def save(picture, blue, file):
    """The picture with that in its alpha, as a PNG."""
    a = pixels(picture).copy(); h, w, _ = a.shape; a[..., 3] = blue[np.arange(h)[:, None] * blue.shape[0] // h, np.arange(w) * blue.shape[1] // w]
    im = bpy.data.images.new("cut", w, h, alpha=True); im.colorspace_settings.name = "Non-Color"; im.alpha_mode = "CHANNEL_PACKED"
    im.pixels.foreach_set(np.ascontiguousarray(a[::-1]).ravel()); im.filepath_raw = str(Path(file).resolve()); im.file_format = "PNG"; im.save(); bpy.data.images.remove(im)
