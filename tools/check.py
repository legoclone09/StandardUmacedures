"""Check a converted character: python check.py <character folder> <template.glb>"""
import json, struct, sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
import numpy as np
from pathlib import Path

def glb(path):
    d = Path(path).read_bytes(); n = struct.unpack_from("<I", d, 12)[0]
    return json.loads(d[20:20 + n]), d[28 + n:]

def acc(j, b, i):
    a = j["accessors"][i]; v = j["bufferViews"][a["bufferView"]]
    f = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}[a["componentType"]]
    c = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
    size = struct.calcsize(f) * c; o = v.get("byteOffset", 0) + a.get("byteOffset", 0); step = v.get("byteStride", size)
    return [struct.unpack_from(f"<{c}{f}", b, o + k * step) for k in range(a["count"])]

def binds(j, b):
    s = j["skins"][0]
    return {j["nodes"][n]["name"].replace(".", "_"): m for n, m in zip(s["joints"], acc(j, b, s["inverseBindMatrices"]))}


def main():
    import model_file
    folder = Path(sys.argv[1]); (head, meshes), = model_file.read(folder / "model.umr").values(); want = binds(*glb(sys.argv[2]))
    errors, warnings = [], []
    rest = {b["name"]: b["rest"] for b in head["bones"]}; needed = {n for n in want if n in ("hips", "tummy", "midsection", "shoulders", "head") or n[:-2] in ("upper_arm", "forearm", "hand", "thigh", "shin", "foot")}
    if needed - set(rest): errors.append(f"missing bones: {sorted(needed - set(rest))}")
    # Joints sit where the character's own are, but every bone must keep the game's orientation, and the head its place.
    for n in needed & set(rest):
        m = np.linalg.inv(np.array(want[n]).reshape(4, 4).T); r = np.array(rest[n])
        if np.abs(r[:9].reshape(3, 3).T - m[:3, :3]).max() > 1e-3: errors.append(f"{n} is turned differently from the game's")
        if n == "head" and np.abs(r[9:] - m[:3, 3]).max() > 1e-3: errors.append("the head is not where the game's is")
    if set(meshes) != {"uma_body", "uma_head"}: errors.append(f"meshes should be uma_body and uma_head, got {sorted(meshes)}")
    tris, low, high, count = 0, 9, -9, 0
    for slot, surfaces in meshes.items():
        for s in surfaces:
            label = f"{slot}/{s['name']}"; n = len(s["pos"]); count += n; tris += len(s["index"])
            low, high = min(low, s["pos"][:, 1].min()), max(high, s["pos"][:, 1].max())
            if not all(np.isfinite(s[f]).all() for f in ("pos", "nor", "uv", "weights")): errors.append(f"{label} has broken numbers")
            if np.abs(s["weights"].sum(1) - 1).max() > 0.01: errors.append(f"{label} weights don't sum to 1")
            if s["bones"].min() < 0 or s["bones"].max() >= len(rest): errors.append(f"{label} uses a bone that doesn't exist")
            if s["index"].min() < 0 or s["index"].max() >= n: errors.append(f"{label} uses a vertex that doesn't exist")
            p = s["pos"][s["index"]]; flat = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])  # clockwise is the front
            if (np.einsum("ij,ij->i", flat, s["nor"][s["index"]].sum(1)) < 0).mean() < 0.6: errors.append(f"{label} is inside out")
            for t, d in s["shapes"].items():  # a crease that waits inside the head until the eyes close may travel far (Mr. C.B.)
                if len(d) != n or np.abs(d).max() > (0.2 if t.endswith("_closed") else 0.08): errors.append(f"{label} shape {t} is broken")
            if head["textures"].get(s["name"].removeprefix("accessory:"), "MISSING.png") == "MISSING.png": warnings.append(f"{label} has no texture")
    if tris > 40000: warnings.append(f"{tris} triangles is heavy (Agnes has about 15,600)")
    if abs(low) > 0.05: warnings.append(f"lowest point is {low:.3f} m, expected about 0")
    print(f"triangles={tris} vertices={count} height={high:.3f} bones={len(rest)} swinging={len(head['sway'])} chains accessories={sum(len(s['index']) for s in meshes['uma_head'] if s['name'].startswith('accessory:'))} tris shapes={len(head['tracks'])}")
    for w in warnings: print("WARNING:", w)
    for e in errors: print("ERROR:", e)
    print("FAILED" if errors else "PASSED"); sys.exit(bool(errors))


if __name__ == "__main__": main()
