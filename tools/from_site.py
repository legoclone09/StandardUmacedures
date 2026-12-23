"""Writes a .pmx like UmaViewer's from model folders saved from uma.cleista.cc (model.glb, model.json and the pictures).
blender --background --factory-startup --python from_site.py -- <out.pmx> <head folder> [<body folder>]
The head folder is a whole character (1138_00). Give a body folder (body_...) to put that head and tail on a shared outfit.
Pictures go to Texture2D next to the .pmx. Face shapes come out exactly as in UmaViewer's files.
"""
import json, re, shutil, struct, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bpy
import numpy as np
from bare import load, placed_nodes

SKIP = re.compile(r"tear|cheek|billboard", re.I)  # tears, blush and a glint that has to turn to the camera
ORDER = ("bdy", "_face", "_eye", "_hair", "_mayu", "tail")
SHAPES = {"eyebrow": "EyeBrow", "eye": "Eye", "mouth": "Mouth"}


class Site:
    def __init__(self, folder):
        self.folder = Path(folder); self.j, self.get = load(self.folder / "model.glb")
        self.info = json.loads((self.folder / "model.json").read_text("utf-8")); nodes = self.j["nodes"]
        self.parent = {c: i for i, x in enumerate(nodes) for c in x.get("children", [])}; self.path = {}
        for i in range(len(nodes)):
            k, names = i, []
            while k in self.parent: names.append(nodes[k]["name"]); k = self.parent[k]
            self.path["/".join(reversed(names))] = i
        self.places, _ = placed_nodes(self.j)
        self.materials = {m["name"]: m for m in self.info["materials"]}

    def surfaces(self):
        """(material name, vertex data) for every visible surface."""
        for node, x in enumerate(self.j["nodes"]):
            if "mesh" not in x: continue
            done = set()  # double-sided cloth is listed twice
            for p in self.j["meshes"][x["mesh"]]["primitives"]:
                key = (p["material"], *(np.sort(np.sort(self.get(p["indices"]).astype(int).reshape(-1, 3), 1), 0).ravel().tolist()))
                if key in done: continue
                done.add(key); name = self.j["materials"][p["material"]]["name"]
                if SKIP.search(name): continue
                a, get = p["attributes"], self.get; faces = get(p["indices"]).astype(int).reshape(-1, 3)
                used, faces = np.unique(faces, return_inverse=True); faces = faces.reshape(-1, 3)
                part = dict(node=node, faces=faces, pos=get(a["POSITION"])[used], nor=get(a["NORMAL"])[used], uv=get(a["TEXCOORD_0"])[used])
                if "JOINTS_0" in a:
                    skin = self.j["skins"][x["skin"]]; part["skin"] = skin; part["joints"] = get(a["JOINTS_0"])[used].astype(int)
                    part["weights"] = get(a["WEIGHTS_0"])[used]; part["weights"] /= part["weights"].sum(1, keepdims=True)
                    part["inverse"] = get(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
                yield name, part

    def shape(self, part, places, normals=False):
        if "skin" in part:
            joint = np.array([places[k] for k in part["skin"]["joints"]]) @ part["inverse"]
            m = np.einsum("vk,vkij->vij", part["weights"], joint[part["joints"]])
        else: m = np.repeat(places[part["node"]][None], len(part["pos"]), 0)
        pos = np.einsum("vij,vj->vi", m, np.c_[part["pos"], np.ones(len(m))])[:, :3]
        if not normals: return pos
        nor = np.einsum("vij,vj->vi", m[:, :3, :3], part["nor"]); return pos, nor / np.linalg.norm(nor, axis=1, keepdims=True)

    def posed(self, targets):
        """Where all nodes are with some face targets applied; targets are changes to the first, neutral one."""
        nodes = self.j["nodes"]; saved = {}
        for base, t in targets:
            i = self.path.get(base["path"])
            if i is None: continue
            saved[i] = dict(nodes[i]); nodes[i].pop("matrix", None)
            pos, rot, size = (base[k] if t is None else [a + b for a, b in zip(base[k], t[k])] if k != "rot" else t[k] for k in ("pos", "rot", "scale"))
            nodes[i].update(translation=pos, rotation=rot, scale=size)
        places, _ = placed_nodes(self.j)
        for i, x in saved.items(): nodes[i].clear(); nodes[i].update(x)
        return places


def pixels(file):
    im = bpy.data.images.load(str(Path(file).resolve())); w, h = im.size
    a = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(a); bpy.data.images.remove(im); return a.reshape(h, w, 4)


def eye_picture(site, material, out):
    """The first of the four eye pictures with the shine baked in, as the game's eye shader adds it."""
    slots, floats, colors = (material[k] for k in ("textureSlots", "floats", "colors"))
    main = pixels(site.folder / slots["_MainTex"]["file"]); h, w, _ = main.shape; W, H = 512, 512
    u, v = np.meshgrid((np.arange(W) + .5) / W, (np.arange(H) + .5) / H)  # v from the bottom, as in the pictures
    def sample(a, x, y):
        x, y = np.clip(x, 0, 1) * a.shape[1] - .5, np.clip(y, 0, 1) * a.shape[0] - .5
        i, k = np.floor(x).astype(int), np.floor(y).astype(int); fx, fy = (x - i)[..., None], (y - k)[..., None]
        at = lambda c, r: a[np.clip(r, 0, a.shape[0] - 1), np.clip(c, 0, a.shape[1] - 1)]
        return (at(i, k) * (1 - fx) + at(i + 1, k) * fx) * (1 - fy) + (at(i, k + 1) * (1 - fx) + at(i + 1, k + 1) * fx) * fy
    s = slots["_MainTex"]; picture = sample(main, u * s["scale"][0] + s["offset"][0], v * s["scale"][1] + s["offset"][1])
    for i, usual in enumerate((1, 1, 0)):
        s = slots.get(f"_High{i}Tex"); c = colors.get(f"_High{i}Param", {}); strength = c.get("a", usual)
        if not s or not s["file"] or not strength: continue
        shine = sample(pixels(site.folder / s["file"]), u * s["scale"][0] + s["offset"][0] + c.get("r", 0), (v * 2 % 1) * s["scale"][1] + s["offset"][1] + c.get("g", 0))
        picture[..., :3] += (shine[..., :1] * strength > floats.get("_Limit", .5))
    picture = np.clip(picture, 0, 1); picture[..., 3] = 1
    im = bpy.data.images.new("eye", W, H, alpha=True); im.pixels.foreach_set(picture.astype(np.float32).ravel()); im.filepath_raw = str(out.resolve()); im.file_format = "PNG"; im.save()


def write_pmx(path, title, vertices, faces, textures, materials, bones, morphs):
    out = bytearray(b"PMX " + struct.pack("<f9B", 2.0, 8, 0, 0, 4, 2, 2, 2, 2, 2))
    def text(s): b = s.encode("utf-16-le"); return struct.pack("<i", len(b)) + b
    for s in (title, title, "", ""): out += text(s)
    out += struct.pack("<i", len(vertices))
    for p, n, uv, joints, weights in vertices: out += struct.pack("<8fB4h4ff", *p, *n, *uv, 2, *joints, *weights, 1)
    out += struct.pack("<i", faces.size) + faces.astype("<i4").tobytes()
    out += struct.pack("<i", len(textures)) + b"".join(map(text, textures)) + struct.pack("<i", len(materials))
    for name, picture, count in materials:
        out += text(name) + text(name) + struct.pack("<11fB5f", 1, 1, 1, 1, 0, 0, 0, 5, .5, .5, .5, 0, 0, 0, 0, 1, 0) + struct.pack("<hhBBB", picture, -1, 0, 1, 0) + text("") + struct.pack("<i", count)
    out += struct.pack("<i", len(bones))
    for name, at, parent in bones: out += text(name) + text(name) + struct.pack("<3fhiH3f", *at, parent, 0, 0x1A, 0, 0, 0)
    out += struct.pack("<i", len(morphs))
    for name, index, offset in morphs:
        out += text(name) + text(name) + struct.pack("<BBi", 4, 1, len(index)) + b"".join(struct.pack("<i3f", i, *o) for i, o in zip(index, offset))
    out += struct.pack("<iii", 0, 0, 0); path.write_bytes(out)


def note_tail_shape(body):
    """Writes down what keeps the tail outside this outfit, for convert.py."""
    file = Path(__file__).resolve().parent / "tail_shapes.json"; known = json.loads(file.read_text("utf-8"))
    outfit = re.search(r"bdy\d{4}_\d\d", body.info["sources"]["body"])[0]; on = {"Hip": "hips", "Chest": "shoulders"}
    found = [[on[c["path"].split("/")[-1]], [round(v, 4) + 0.0 for v in c["offset"]], round(c["radius"], 4)] for c in body.info["springs"]["collisions"] if re.fullmatch("Col_B_(Hip|Chest)_Tail", c["name"])]
    if not found: return print(f"WARNING: no tail shape in {body.folder}")
    known[outfit] = found
    file.write_text("{\n" + ",\n".join(f'"{k}": {json.dumps(v)}' for k, v in sorted(known.items())) + "\n}\n", encoding="utf-8", newline="\n")


def main():
    args = sys.argv[sys.argv.index("--") + 1:]; out = Path(args[0]); head = Site(args[1]); body = Site(args[2]) if len(args) > 2 else head
    note_tail_shape(body)
    pictures = out.parent / "Texture2D"; pictures.mkdir(parents=True, exist_ok=True)
    grow = head.info["heightScale"] / .08; to = lambda p: np.c_[p[:, 0], p[:, 1], -p[:, 2]]  # metres to MMD units
    if body is not head:
        a, b = (s.places[next(i for p, i in s.path.items() if p.endswith("/Head"))][:3, 3] for s in (head, body)); print(f"head joints are {np.linalg.norm(a - b) * 1000:.2f} mm apart")
    # Bones by name: all of the body's, then what the head and tail add. The head's own outfit bones move nothing here.
    parts = [(s, n, p) for s in {id(x): x for x in (body, head)}.values() for n, p in s.surfaces() if body is head or (s is body) == ("bdy" in n)]
    parts.sort(key=lambda q: next(i for i, k in enumerate(ORDER) if k in q[1]))
    bones, at = [], {}
    for s in {id(x): x for x in (body, head)}.values():
        moving = {k for t, _, p in parts if t is s and "skin" in p for k in np.array(p["skin"]["joints"])[np.unique(p["joints"][p["weights"] > 0])]}
        keep = set(moving)
        for k in moving:
            while k in s.parent: k = s.parent[k]; keep.add(k)
        for path, i in s.path.items():
            name = s.j["nodes"][i]["name"]; plain = "mesh" not in s.j["nodes"][i] and not name.startswith("Col_")
            if not path or name in at or not plain or i not in keep and (s is not body or re.match("Sp_|Tp_", name)) and not (s is head and "/Head/" in path): continue
            up = s.parent.get(i); up = s.j["nodes"][up]["name"] if up is not None else ""
            at[name] = len(bones); bones.append((name, to(s.places[i][None, :3, 3])[0] * grow, at.get(up, -1)))
    vertices, faces, textures, materials, rows = [], [], [], [], []
    for s, name, p in parts:
        first = len(vertices); pos, nor = s.shape(p, s.places, True); label = name; m = s.materials[name]
        if "skin" in p:
            index = np.array([at.get(s.j["nodes"][k]["name"], 0) for k in p["skin"]["joints"]])[p["joints"]]; weights = p["weights"]
        else:
            k = p["node"]
            while s.j["nodes"][k]["name"] not in at: k = s.parent[k]
            index = np.full((len(pos), 4), at[s.j["nodes"][k]["name"]]); weights = np.tile([1., 0, 0, 0], (len(pos), 1))
        vertices += zip(to(pos) * grow, to(nor), p["uv"], index, weights); faces.append(p["faces"] + first)
        if "_eye" in name: file = pictures / f"tex_{name[4:]}_site.png"; eye_picture(s, m, file)
        else:
            source = (s.folder / m["textures"]["main"]).resolve(); file = pictures / source.name
            for f in (source, source.with_name(source.name.replace("_diff.", "_base."))):  # the second one has the holes in lace (cutouts.py)
                if f.is_file() and not (pictures / f.name).is_file(): shutil.copyfile(f, pictures / f.name)
        t = "Texture2D/" + file.name
        if t not in textures: textures.append(t)
        materials.append((label, textures.index(t), p["faces"].size)); rows.append((s, p, first))
        print(f"{label}: {len(pos)} vertices, {len(p['faces'])} triangles, {file.name}")
    morphs = []; face_rows = [(p, first) for s, p, first in rows if s is head and "bdy" not in materials[[r[2] for r in rows].index(first)][0]]
    for kind, title in SHAPES.items():
        targets = head.info["face"][kind]; base = head.posed([(t, None) for t in targets[0]]); rest = {f: head.shape(p, base) for p, f in face_rows}
        for i in range(1, len(targets)):
            for side in ("0",) if kind == "mouth" else "RL":
                places = head.posed([(b, t if side in "0" + t["side"] else None) for b, t in zip(targets[0], targets[i])]); index, offset = [], []
                for p, first in face_rows:
                    moved = to(head.shape(p, places) - rest[first]) * grow; k = np.nonzero(np.abs(moved).max(1) > 1e-5)[0]
                    index += (k + first).tolist(); offset += moved[k].tolist()
                morphs.append((f"{title}_{i}_{side}", index, offset))
    write_pmx(out, out.stem, vertices, np.concatenate(faces), textures, materials, bones, morphs)
    print(f"WRITTEN {out}: {len(vertices)} vertices, {len(bones)} bones, {len(morphs)} face shapes")


try: main()
except Exception:
    import traceback; traceback.print_exc(); sys.exit(1)
