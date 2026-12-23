"""Minimal PMX 2.x importer for Blender: mesh, materials, bones and weights (no morphs or physics)."""
import bpy, struct
from pathlib import Path

SCALE = 0.08  # MMD units to metres


# Squares of a lining that are split along the other diagonal than the cloth over them, so a corner comes through it:
# material -> the middles of the two triangles on the picture, from its bottom left corner.
RESPLIT = {"mtl_bdy1089_00": [((.458, .075), (.449, .085))]}  # Cheval Grand's cape


class Reader:
    def __init__(self, data): self.d, self.o = data, 0
    def u(self, fmt):
        v = struct.unpack_from("<" + fmt, self.d, self.o); self.o += struct.calcsize("<" + fmt); return v
    def text(self):
        n, = self.u("i"); s = self.d[self.o:self.o + n]; self.o += n; return s.decode(self.enc, "replace")
    def index(self, size, vertex=False):
        return self.u({1: "B" if vertex else "b", 2: "H" if vertex else "h", 4: "i"}[size])[0]


def load_pmx(path):
    path = Path(path).resolve(); r = Reader(path.read_bytes())
    if r.u("4s")[0] != b"PMX ": raise ValueError("not a PMX file")
    r.u("f"); g = r.u(f"{r.u('B')[0]}B")
    r.enc = "utf-8" if g[0] else "utf-16-le"
    extra_uv, vi, ti, _, bi = g[1:6]
    for _ in range(4): r.text()
    pos, nor, uvs, weights = [], [], [], []
    for _ in range(r.u("i")[0]):
        x, y, z, a, b, c, s, t = r.u("8f"); r.o += 16 * extra_uv
        pos.append((x * SCALE, z * SCALE, y * SCALE)); nor.append((a, c, b)); uvs.append((s, 1 - t))
        kind, = r.u("B")
        if kind == 0: w = [(r.index(bi), 1.0)]
        elif kind in (1, 3):
            i, j = r.index(bi), r.index(bi); k, = r.u("f"); w = [(i, k), (j, 1 - k)]
            if kind == 3: r.o += 36
        elif kind in (2, 4):
            ids = [r.index(bi) for _ in range(4)]; w = list(zip(ids, r.u("4f")))
        else: raise ValueError(f"unknown weight type {kind}")
        weights.append(w); r.o += 4
    n, = r.u("i"); idx = [r.index(vi, True) for _ in range(n)]
    faces = [tuple(idx[i:i + 3]) for i in range(0, n, 3)]
    textures = [r.text().replace("\\", "/") for _ in range(r.u("i")[0])]
    mats, face_mat = [], []
    for m in range(r.u("i")[0]):
        name = r.text(); r.text(); r.o += 44; r.o += 1 + 20
        tex = r.index(ti); r.index(ti); r.o += 1
        if r.u("B")[0]: r.o += 1
        else: r.index(ti)
        r.text(); face_mat += [m] * (r.u("i")[0] // 3)
        mats.append((name, textures[tex] if 0 <= tex < len(textures) else None))
    bones = []
    for _ in range(r.u("i")[0]):
        name = r.text(); r.text(); x, y, z = r.u("3f"); parent = r.index(bi); r.o += 4; f, = r.u("H")
        if f & 1: r.index(bi)
        else: r.o += 12
        if f & 0x300: r.index(bi); r.o += 4
        if f & 0x400: r.o += 12
        if f & 0x800: r.o += 24
        if f & 0x2000: r.o += 4
        if f & 0x20:
            r.index(bi); r.o += 8
            for _ in range(r.u("i")[0]):
                r.index(bi)
                if r.u("B")[0]: r.o += 24
        bones.append((name, (x * SCALE, z * SCALE, y * SCALE), parent))

    # Drop degenerate faces, then make the winding agree with the stored normals.
    keep = [i for i, f in enumerate(faces) if len(set(f)) == 3]
    from mathutils import Vector
    vote = 0
    for i in keep[::7]:
        a, b, c = (Vector(pos[k]) for k in faces[i])
        vote += 1 if (b - a).cross(c - a).dot(sum((Vector(nor[k]) for k in faces[i]), Vector())) > 0 else -1
    order = (0, 1, 2) if vote >= 0 else (0, 2, 1)

    # UmaViewer writes double-sided surfaces twice; keep the copy that faces along its normals.
    def facing(i):
        a, b, c = (Vector(pos[faces[i][k]]) for k in order)
        return (b - a).cross(c - a).dot(sum((Vector(nor[k]) for k in faces[i]), Vector()))
    best = {}
    for i in keep:
        key = tuple(sorted(faces[i]))
        if key not in best or facing(i) > facing(best[key]): best[key] = i
    if len(best) < len(keep): print(f"removed {len(keep) - len(best)} duplicate faces")
    keep = sorted(best.values())

    for name, _ in mats:
        for spots in RESPLIT.get(name, ()):
            middle = lambda i: Vector([sum(uvs[k][c] for k in faces[i]) / 3 for c in (0, 1)])
            i, j = (min((q for q in keep if mats[face_mat[q]][0] == name), key=lambda q: (middle(q) - Vector(at)).length) for at in spots)
            a = next(k for k in faces[i] if k not in faces[j]); b = next(k for k in faces[j] if k not in faces[i])
            k = faces[i].index(a); c, d = faces[i][k - 2], faces[i][k - 1]  # a, c, d and b, d, c become a, c, b and a, b, d
            faces[i], faces[j] = (a, c, b), (a, b, d); print(f"split a square of {name} the other way")

    arm = bpy.data.armatures.new("pmx_rig"); rig = bpy.data.objects.new("pmx_rig", arm)
    bpy.context.collection.objects.link(rig); bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    made = []
    for name, head, _ in bones:
        e = arm.edit_bones.new(name); e.head = head; e.tail = Vector(head) + Vector((0, 0, 0.03)); made.append(e)
    for e, (_, _, p) in zip(made, bones):
        if 0 <= p < len(made) and made[p] != e: e.parent = made[p]
    names = [e.name for e in made]
    bpy.ops.object.mode_set(mode="OBJECT")

    me = bpy.data.meshes.new("pmx_mesh"); me.from_pydata(pos, [], [tuple(faces[i][k] for k in order) for i in keep])
    made_mats = {}
    for name, tex in mats:
        if (name, tex) in made_mats:
            me.materials.append(made_mats[name, tex]); continue
        mat = made_mats[name, tex] = bpy.data.materials.new(name); me.materials.append(mat); mat.use_nodes = True
        file = path.parent / tex if tex else None
        if file and not file.is_file(): file = path.parent.parent / tex  # models moved into a subfolder without their textures
        if file and file.is_file():
            node = mat.node_tree.nodes.new("ShaderNodeTexImage"); node.image = bpy.data.images.load(str(file), check_existing=True)
            bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
        elif tex: print(f"WARNING: texture not found: {file}")
    me.polygons.foreach_set("material_index", [face_mat[i] for i in keep])
    layer = me.uv_layers.new(name="UVMap")
    for l in me.loops: layer.data[l.index].uv = uvs[l.vertex_index]
    me.normals_split_custom_set_from_vertices(nor)
    ob = bpy.data.objects.new("pmx_mesh", me); bpy.context.collection.objects.link(ob)
    groups = {}
    for v, w in enumerate(weights):
        for b, k in w:
            if k > 0 and 0 <= b < len(names):
                groups.setdefault(b, ob.vertex_groups.new(name=names[b]) if b not in groups else None)
                groups[b].add([v], k, "ADD")
    ob.modifiers.new("Armature", "ARMATURE").object = rig
    bpy.context.view_layer.update()
    return rig, [ob]
