"""Some UmaViewer exports have the hair's shine baked into the picture, but the bare hair is always plain, so the shine
would vanish together with the accessories. This puts the same shine on the bare hair: what the baked picture has more
or less than the plain one, added to the bare one. All three share one layout.
Usage: blender -b --factory-startup --python shine.py -- <baked .png> <plain hair_diff> <bare hair_diff> <out.png>
"""
import sys
import bpy, numpy as np


def load(path):
    i = bpy.data.images.load(path); w, h = i.size; a = np.empty(w * h * 4, np.float32); i.pixels.foreach_get(a); return a.reshape(h, w, 4)


if __name__ == "__main__":
    baked, plain, bare, out = sys.argv[sys.argv.index("--") + 1:]; a, b, c = load(baked), load(plain), load(bare); r = c.copy()
    r[..., :3] = np.clip(c[..., :3] + a[..., :3] - b[..., :3], 0, 1); r[..., 3] = 1; h, w = r.shape[:2]
    r[h // 2:, :w // 2] = c[h // 2:, :w // 2]  # the empty corner
    i = bpy.data.images.new("out", w, h); i.pixels.foreach_set(r.ravel()); i.filepath_raw = out; i.file_format = "PNG"; i.save()
