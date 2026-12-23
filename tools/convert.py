"""Refit a rigged character export to the Standard Procedures skeleton.
blender --background --factory-startup --python convert.py -- <source.pmx|.fbx|.glb|.gltf> <template.glb> <output folder> [hem follow, 0-1] [where that starts, metres above the hip joints]
Give the last number (about 0.3) for long closed skirts: the front then rides on the thighs down to the knees and
hangs from there, instead of letting knees poke through when crouching. The second one (0.04) is for skirts that sink into
the belly then: lower starts further down.
"""
import json, bpy, math, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import cutouts, model_file
from mathutils import Matrix, Vector

# target bone -> (source joint names, next target joint used for the bone's direction)
JOINTS = {
    "hips": (["腰", "Hip", "Hips"], "tummy"), "tummy": (["Waist"], "midsection"),
    "midsection": (["上半身", "Spine"], "shoulders"), "shoulders": (["上半身2", "Chest"], "head"), "head": (["頭", "Head"], None),
}
for s, j in ("L", "左"), ("R", "右"):
    JOINTS |= {
        f"upper_arm_{s}": ([f"{j}腕", f"Arm_{s}"], f"forearm_{s}"), f"forearm_{s}": ([f"{j}ひじ", f"Elbow_{s}"], f"hand_{s}"),
        f"hand_{s}": ([f"{j}手首", f"Wrist_{s}"], None), f"thigh_{s}": ([f"{j}足", f"Thigh_{s}"], f"shin_{s}"),
        f"shin_{s}": ([f"{j}ひざ", f"Knee_{s}"], f"foot_{s}"), f"foot_{s}": ([f"{j}足首", f"Ankle_{s}"], None),
    }
# Source joints with no equivalent bone: used for shaping, then their weight goes to the listed bones.
HELPERS = {"clavicle_L": (["左肩", "Shoulder_L"], {"shoulders": 1}), "clavicle_R": (["右肩", "Shoulder_R"], {"shoulders": 1}),
           "neck": (["首", "Neck"], {"shoulders": .5, "head": .5})}
TORSO = 0.2973  # from hip to chest, the same for every uma before she is scaled to her height
# The rig has one bone per hand, so fingers are closed into a grip here. Degrees per joint, knuckle first.
FINGER_CURL = {"Index": (60, 80, 45), "Middle": (65, 85, 45), "Ring": (70, 85, 45), "Pinky": (72, 85, 45)}
THUMB_AIM = ((.6, .75, -.1), (.55, .4, .6), (.15, .1, 1))  # per joint: towards fingertips, palm, pinky
FINGERS = {}
for s, j in ("L", "左"), ("R", "右"):
    for f, jp in ("Index", "人指"), ("Middle", "中指"), ("Ring", "薬指"), ("Pinky", "小指"), ("Thumb", "親指"):
        for i in range(3):
            digit = "０１２３"[i if f == "Thumb" else i + 1]
            FINGERS[f"{f}_{i}_{s}"] = ([f"{j}{jp}{digit}", f"{f}_0{i + 1}_{s}"], {f"hand_{s}": 1})
# Moves each fist to where the game's own hands sit on the bone (metres: towards fingertips, palm, pinky).
HAND_SHIFT = (-0.025, -0.010, -0.008)
PHYSICS = re.compile(r"^(Sp|Tp)_")  # cloth, straps and hair that the original game simulates
SKIRT_FOLLOW = 0.6  # how much cloth below the hips follows the thighs
# Extra bones that spread the roll of the hand and upper arm along the limb: (position along it, bone), in order.
TWISTS = {"upper_arm": ((0.05, "upper_arm_twist_0"), (0.4, "upper_arm_twist_1"), (0.75, "upper_arm")),
          "forearm": ((0.1, "forearm"), (0.38, "forearm_twist_1"), (0.66, "forearm_twist_2"), (0.92, "forearm_twist_3"))}
# Parts that swing in the game (proportions.gd). Collars, sleeves and the like stay put.
SWAY = {"hair": r"He_Hair", "accessory": r"He_(Acc|Ribbon)|Ea_Acc", "tail": r"Hi_Tail", "skirt": r"(Hi|Wa)_[A-Z]*Skirt|Hi_Hem",
        "cape": r"So_(Mantle|Acc)",  # hangs from a shoulder and stays close to it
        "coat": r"(Si|Ch|Hi|Wa)_Jacket|Ch_(Mantle|Cloak)|(?<=Sp_)Sh_Mantle|(Wa|Ch)_Cloth", "ribbon": r"(An|Kn|Th|Si|Ch|Hi|Wa)_Ribbon|(Hi|Wa|So|Th)_Belt|Ch_(Tie|Hat|Anchor)|(Ch|Hi|Si)_Acc|Th_F[LR]_Acc"}
# Swinging parts of one outfit that stay put, because they lie flat on it and would sink in: folder/number -> bones.
STILL = {"casual/1013": r"Ch_Ribbon"}  # Mejiro McQueen's bow
FREE_ALONE = ("hair", "skirt", "coat", "accessory")  # kinds that may swing with a single bone; others are stiff pieces then
ACCESSORY = "accessory:"  # prefix of surfaces that can be taken off
BARE = "bare:"  # prefix of surfaces that are only there while the others are off
BODY = re.compile(r"bdy|body|tail", re.I)  # material/object names that belong to uma_body


def load(path):
    if path.suffix.lower() == ".pmx":
        from pmx import load_pmx
        return load_pmx(path)
    before = set(bpy.data.objects)
    if path.suffix.lower() == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif path.suffix.lower() in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path))
    else:
        sys.exit(f"ERROR: unsupported file type {path.suffix}")
    new = [o for o in bpy.data.objects if o not in before]
    rigs = [o for o in new if o.type == "ARMATURE"]
    if not rigs:
        sys.exit(f"ERROR: no armature in {path.name}")
    rig = max(rigs, key=lambda o: len(o.data.bones))
    return rig, [o for o in new if o.type == "MESH" and o.find_armature()]


def axes(p): return np.c_[p[:, 0], p[:, 2], -p[:, 1]]  # Blender to Godot


def tail_shape(labels, rests):
    """Umamusume's own invisible balls in front of the body that keep the tail outside the clothes, different for every
    outfit. tail_shapes.json has them by outfit, in metres from the joint; from_site.py adds new ones. rests: Godot axes."""
    known = json.loads((Path(__file__).resolve().parent / "tail_shapes.json").read_text("utf-8"))
    outfit = next((m[0] for l in labels if (m := re.search(r"bdy\d{4}_\d\d", l))), None)
    if outfit not in known: print(f"WARNING: no tail shape for {outfit}; a long dress would hide the tail"); return []
    size = np.linalg.norm(np.subtract(rests["shoulders"], rests["hips"])) / TORSO
    return [{"on": on, "at": np.round(np.array(rests[on]) + size * np.array(at), 4).tolist(), "radius": round(float(size * r), 4)} for on, at, r in known[outfit]]


def find_chains(src, meshes):
    """Swinging bones that move any vertex, as (kind, [bones from root to tip])."""
    used = {o.vertex_groups[g.group].name for o in meshes for v in o.data.vertices for g in v.groups if g.weight > 0.01}
    def kind(b): return next((k for k, r in SWAY.items() if PHYSICS.match(b.name) and "Handle" not in b.name and re.match(r"(Sp|Tp)_(" + r + ")", b.name)), None)
    out = []
    for b in src.data.bones:
        k = kind(b)
        if k is None or b.parent and kind(b.parent) == k: continue
        chain, step = [], b
        while step:
            chain.append(step.name); step = next((c for c in step.children if kind(c) == k), None)
        while chain and chain[-1] not in used: chain.pop()
        if len(chain) > 1 or chain and (k in FREE_ALONE or "So_Mantle" in chain[0]): out.append((k, chain))
    return out


def shorten(chains, bones, most=4):
    """Chains of many tiny links swing badly, so keep a few. Returns the chains and what each bone hands its cloth to."""
    out, gives = [], {}
    for kind, chain in chains:
        at = np.array([bones[b].head_local for b in chain]); along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(at, axis=0), axis=1))]
        keep = sorted({int(np.argmin(np.abs(along - x))) for x in np.linspace(0, along[-1], most)}) if len(chain) > most else range(len(chain))
        for i, b in enumerate(chain):
            gives[b] = [(chain[k], w) for k, w in zip(keep, np.maximum(0, [np.interp(along[i], along[list(keep)], row) for row in np.eye(len(keep))])) if w > 0]
        out.append((kind, [chain[k] for k in keep]))
    return out, gives


def add_bare_hair(path, src):
    """Adds the head without hair accessories as a second mesh on the same armature. See bare.py."""
    from bare import bare_hair
    hair = bare_hair(path)
    if hair is None: return None
    print(f"bare head: {hair['matches']} matching face points, {hair['error'] * 1000:.2f} mm apart")
    if hair["error"] > 0.0005: print("WARNING: the bare head doesn't line up with this model, so it is left out"); return None
    bones = src.data.bones; head = next(b for b in JOINTS["head"][0] if b in bones); name_of = {}
    fresh = [n for n in hair["names"] if re.match(r"Sp_He_Hair", n)]
    for n in hair["names"]:
        at = Vector(hair["heads"][n])
        if n not in fresh: name_of[n] = head
        elif n in bones and (bones[n].head_local - at).length < 0.004: name_of[n] = n
        else: name_of[n] = n.replace("Sp_He_Hair", "Sp_He_HairBare")
    bpy.context.view_layer.objects.active = src; bpy.ops.object.mode_set(mode="EDIT"); edit = src.data.edit_bones
    for n in fresh:
        if name_of[n] != n and name_of[n] not in edit:
            e = edit.new(name_of[n]); e.head = Vector(hair["heads"][n]); e.tail = e.head + Vector((0, 0, 0.03))
    for n in fresh:
        if name_of[n] != n: edit[name_of[n]].parent = edit[name_of.get(hair["parent"].get(n), head)]
    bpy.ops.object.mode_set(mode="OBJECT")
    faces = hair["faces"]; p = hair["pos"]; flat = np.cross(p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]])
    if (np.einsum("ij,ij->i", flat, hair["nor"][faces].sum(1)) > 0).mean() < 0.5: faces = faces[:, ::-1]
    me = bpy.data.meshes.new("bare_hair"); me.from_pydata(p.tolist(), [], faces.tolist())
    mat = bpy.data.materials.new(BARE + "mtl_hair"); mat.use_nodes = True; me.materials.append(mat)
    node = mat.node_tree.nodes.new("ShaderNodeTexImage"); node.image = bpy.data.images.load(str(hair["image"]))
    mat.node_tree.links.new(node.outputs["Color"], next(x for x in mat.node_tree.nodes if x.type == "BSDF_PRINCIPLED").inputs["Base Color"])
    layer = me.uv_layers.new(name="UVMap")
    for l in me.loops: layer.data[l.index].uv = (hair["uv"][l.vertex_index][0], 1 - hair["uv"][l.vertex_index][1])
    me.normals_split_custom_set_from_vertices(hair["nor"].tolist())
    ob = bpy.data.objects.new("bare_hair", me); bpy.context.collection.objects.link(ob)
    for v, (js, ws) in enumerate(zip(hair["joints"], hair["weights"])):
        for k, w in zip(js, ws):
            if w > 0:
                b = name_of[hair["names"][k]]; (ob.vertex_groups.get(b) or ob.vertex_groups.new(name=b)).add([v], w, "ADD")
    ob.modifiers.new("Armature", "ARMATURE").object = src; bpy.context.view_layer.update()
    return ob


def extras(path):
    """Removable accessories and face shapes. Both know the PMX's own vertex order, which load_pmx keeps."""
    if path.suffix.lower() != ".pmx": return set(), {}
    from accessories import accessory_vertices
    from faces import face_tracks
    tracks = face_tracks(path)
    # Eyelid shapes add up, so a blink on a surprised face would leave a slit. The mod takes these off again while blinking.
    for eye in "lr":
        for t in ("half_closed", "lower_lid_raiser", "upper_lid_raiser"): tracks[f"uma_less_eye_{eye}_{t}"] = -tracks[f"eye_{eye}_{t}"]
    return accessory_vertices(path), tracks


BLUE = {}  # surface -> how solid every spot of its picture is (cutouts.py), if it isn't solid everywhere


def save_texture(mat, out):
    img = next((l.from_node.image for l in (mat.node_tree.links if mat and mat.node_tree else [])
                if l.to_socket.name == "Base Color" and l.from_node.type == "TEX_IMAGE" and l.from_node.image), None)
    if not img or not img.size[0]: return "MISSING.png"
    out.mkdir(parents=True, exist_ok=True)
    file = re.sub(r"[^\w-]", "_", Path(img.name).stem) + ".png"; source = bpy.path.abspath(img.filepath); blue = cutouts.solid(source) if source else None
    if blue is not None and (blue < .99).any(): BLUE[mat.name] = blue, source
    img.file_format = "PNG"; img.save(filepath=str(out / file))
    return file


def write_model(out, tpl_path, rig, T, game, names, chains, where, anchors, reach, parts, textures, samples, faces, src, fit, tracks):
    # Every bone keeps the game's orientation; joints sit where the character's own are.
    import check
    tj, tb = check.glb(tpl_path); bind = {k: np.linalg.inv(np.array(m).reshape(4, 4).T) for k, m in check.binds(tj, tb).items()}
    bones = []
    for n in names:
        base = re.sub(r"_twist_\d", "", n); at = axes(np.array([T[base]]))[0]
        bones.append({"name": n, "rest": [*np.round(bind[base][:3, :3].T.ravel(), 6).tolist(), *np.round(at, 5).tolist()]})
    sway, k = [], 0
    for kind, chain in chains:
        links = []; own = anchors[k:k + len(chain)]; bare_start = not own[0].sum() and own.sum()
        for i, b in enumerate(chain):
            # A joint that moves nothing itself is carried like the next one that does.
            w = next((q for q in own[i:] if q.sum() > 0), anchors[k]); w = w / w.sum() if w.sum() > 0 else np.eye(len(w))[names.index("head" if kind in ("hair", "accessory") else "hips")]; k += 1
            top = [int(i) for i in np.argsort(-w)[:3] if w[i] > 0.04]; total = sum(w[i] for i in top)
            carried = {names[i]: round(float(w[i] / total), 3) for i in top}
            # Strings and capes from the chest: a slightly different share would tear a joint loose from the swing of the one before it.
            if links and len(chain) > 2 and kind in ("ribbon", "coat") and not any("thigh" in n or "shin" in n for n in carried):
                if sum(min(v, links[-1]["carried"].get(n, 0)) for n, v in carried.items()) > 0.8: carried = links[-1]["carried"]
            links.append({"at": np.round(axes(where[b][None, :3])[0], 5).tolist(), "carried": carried})
            bones.append({"name": "sway_" + re.sub(r"\W", "_", b), "rest": [1, 0, 0, 0, 1, 0, 0, 0, 1, *links[-1]["at"]]})
        end = where[chain[-1]][:3]; cloud = np.concatenate(reach[chain[-1]]) if reach[chain[-1]] else end[None] - [0, 0, 0.05]
        way = end - where[chain[-2]][:3] if len(chain) > 1 else cloud.mean(0) - end
        way = way / max(np.linalg.norm(way), 1e-6); far = float(np.clip(np.percentile((cloud - end) @ way, 95), 0.03, 0.4))
        sway.append({"kind": kind, "bones": [b["name"] for b in bones[-len(chain):]], "links": links, "tip": np.round(axes((end + way * far)[None])[0], 5).tolist()})
        if kind == "cape" and bare_start: sway[-1]["firm"] = 2  # a stiff shoulder plate: only what hangs from it swings
    # Plain colours for the game's own severed limbs.
    limbs = {}
    def colour(label, uv, area):
        img = next((i for i in bpy.data.images if i.size[0] and re.sub(r"[^\w-]", "_", Path(i.name).stem) + ".png" == textures[label]), None)
        if img is None or not len(uv): return None
        px = np.empty(len(img.pixels), np.float32); img.pixels.foreach_get(px); px = px.reshape(img.size[1], img.size[0], -1)
        q = px[(uv[:, 1] % 1 * (img.size[1] - 1)).astype(int), (uv[:, 0] % 1 * (img.size[0] - 1)).astype(int), :3]
        q8 = np.round(q * 5).astype(int); _, i = np.unique(q8, axis=0, return_inverse=True); c = np.bincount(i.ravel(), area)
        return np.round(q[i.ravel() == c.argmax()].mean(0), 3).tolist()
    for limb, group in {"armL": "forearm.*_L", "armR": "forearm.*_R", "legL": "shin_L", "legR": "shin_R",
                        "armL_top": "upper_arm.*_L", "armR_top": "upper_arm.*_R", "legL_top": "thigh_L", "legR_top": "thigh_R"}.items():
        cols = [i for i, n in enumerate(names) if re.search(group, n)]
        best = max(((label, np.concatenate([u[w[:, cols].sum(1) > 0.6] for u, w, _ in rows]), np.concatenate([a[w[:, cols].sum(1) > 0.6] for _, w, a in rows])) for label, rows in samples.items()), key=lambda q: q[2].sum(), default=None)
        if best and len(best[1]): limbs[limb] = colour(*best)
    if faces: limbs["skin"] = colour(faces[0][4], np.concatenate([f[3] for f in faces]), np.ones(sum(len(f[3]) for f in faces)))
    header = {"bones": bones, "sway": sway, "limbs": limbs, "tracks": list(tracks), "textures": textures}
    if any(c["kind"] == "tail" for c in sway): header["tail_shape"] = tail_shape(textures, {b["name"]: b["rest"][9:12] for b in bones})
    # Surfaces with holes: the mod leaves those spots out. Glass is always in the list if its opacity is known.
    cut = {l for ss in parts.values() for name, rows in ss.items() if (l := name.removeprefix(ACCESSORY)) in BLUE for r in rows if "_Alpha" in l or cutouts.holes(BLUE[l][0], r["uv"], r["index"]).any()}
    if cut: header["cut"] = sorted(cut); print("cut out:", *header["cut"])
    for file in {textures[l] for l in cut}:
        blue, source = next(BLUE[l] for l in cut if textures[l] == file)
        for ss in parts.values():
            for name, rows in ss.items():
                if "_Alpha" in name and textures[name.removeprefix(ACCESSORY)] == file:
                    for r in rows: blue = cutouts.glass(blue, name, r["uv"], r["index"])
        cutouts.save(source, blue, out / file)
    # Where a cigarette sits: towards the left corner of the lips, on the face surface.
    corner, lips = src.data.bones.get("Mouth_middle_L"), src.data.bones.get("Mouth_bottom_01_C")
    if corner and lips and faces:
        at = np.array(fit["head"] @ (src.matrix_world @ lips.head_local).lerp(src.matrix_world @ corner.head_local, 0.55))
        face = np.concatenate([f[0] for f in faces]); away = np.linalg.norm(face[:, [0, 2]] - at[[0, 2]], axis=1); away[face[:, 1] > at[1] + 0.03] = 9
        near = np.argsort(away)[:4]; at[1] = np.average(face[near, 1], weights=1 / (away[near] + 1e-4))
        header["mouth"] = np.round(axes(at[None])[0], 4).tolist()
    out.mkdir(parents=True, exist_ok=True)
    meshes = {}
    for slot, found in parts.items():
        if not found: sys.exit(f"ERROR: nothing was assigned to {slot}; check the material names")
        meshes[slot] = []
        for name, rows in found.items():
            at = np.cumsum([0] + [len(q["pos"]) for q in rows])
            meshes[slot].append({"name": name, "index": np.concatenate([q["index"] + a for q, a in zip(rows, at)]),
                **{f: np.concatenate([q[f] for q in rows]) for f in ("pos", "nor", "uv", "bones", "weights")},
                "shapes": {t: np.concatenate([q["shapes"][t] for q in rows]) for t in rows[0]["shapes"]}})
    model_file.write(out / "model.umr", header, meshes)


def main():
    src_path, tpl_path, out = map(Path, sys.argv[sys.argv.index("--") + 1:][:3])
    options = sys.argv[sys.argv.index("--") + 4:]
    hem_follow = float(options[0]) if options else None
    hem_top = float(options[1]) if len(options) > 1 else 0.04
    bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete()
    rig, tpl_meshes = load(tpl_path)
    for o in tpl_meshes: bpy.data.objects.remove(o)
    bpy.data.orphans_purge(do_recursive=True)  # free the template's mesh and material names
    src, meshes = load(src_path)
    bare = add_bare_hair(src_path, src) if src_path.suffix.lower() == ".pmx" else None
    if bare: meshes.append(bare)
    rig.data.pose_position = src.data.pose_position = "REST"
    bpy.context.view_layer.update()

    lookup = {b.name.lower().replace(".", "_"): b for b in src.data.bones}
    found = {}
    for t, (names, _) in JOINTS.items():
        b = next((lookup[n.lower()] for n in names if n.lower() in lookup), None)
        if b is None:
            sys.exit(f"ERROR: no source bone for '{t}' (tried {names}). Source bones: {sorted(b.name for b in src.data.bones)}")
        found[t] = b
    for t, (names, _) in (HELPERS | FINGERS).items():
        b = next((lookup[n.lower()] for n in names if n.lower() in lookup), None)
        if b: found[t] = b
    owner = {b.name: t for t, b in found.items()}

    def target_of(bone):  # nearest mapped ancestor; anything above the hips goes to the hips
        while bone:
            if bone.name in owner: return owner[bone.name]
            bone = bone.parent
        return "hips"
    group_to_target = {b.name: target_of(b) for b in src.data.bones}

    S = {t: src.matrix_world @ b.head_local for t, b in found.items()}
    T = {t: rig.matrix_world @ rig.data.bones[t].head_local for t in JOINTS}
    floor = min((o.matrix_world @ v.co).z for o in meshes for v in o.data.vertices)
    # Original proportions: one uniform scale that puts the head at the game's head height. The rig's joints are
    # moved to match, and the mod makes that rig follow the game's skeleton (proportions.gd).
    size = T["head"].z / (S["head"].z - floor)
    torso = Matrix.Translation(T["head"]) @ Matrix.Scale(size, 4) @ Matrix.Translation(-S["head"])
    game = T; T = {t: torso @ S[t] for t in JOINTS}
    for s in "LR":  # arms point the way the game's do at rest, so hands keep the game's orientation
        for a, b in (f"upper_arm_{s}", f"forearm_{s}"), (f"forearm_{s}", f"hand_{s}"):
            T[b] = T[a] + (game[b] - game[a]).normalized() * (S[b] - S[a]).length * size

    def make_fit(t, src_dir=None, dst_dir=None, stretched=True):
        rot, stretch = Matrix.Identity(3), Matrix.Identity(3)
        if src_dir:
            rot = src_dir.rotation_difference(dst_dir).to_matrix()
            if stretched:
                d = src_dir.normalized(); k = dst_dir.length / (src_dir.length * size) - 1
                stretch = Matrix([[(i == j) + k * d[i] * d[j] for j in range(3)] for i in range(3)])
        return Matrix.Translation(T[t]) @ (rot @ stretch * size).to_4x4() @ Matrix.Translation(-S[t])

    fit = {t: torso for t in ("hips", "tummy", "midsection", "shoulders")}
    for t, (_, nxt) in JOINTS.items():
        if t in fit: continue
        if nxt: fit[t] = make_fit(t, S[nxt] - S[t], T[nxt] - T[t])
        elif t.startswith("hand"):
            fore = "forearm" + t[4:]
            fit[t] = make_fit(t, S[t] - S[fore], T[t] - T[fore], False)
        else: fit[t] = make_fit(t)
    for t in HELPERS:
        if t in found:
            nxt = "head" if t == "neck" else "upper_arm" + t[8:]
            T[t] = fit["shoulders"] @ S[t]
            fit[t] = make_fit(t, S[nxt] - S[t], T[nxt] - T[t])

    for s in "LR":
        hand = f"hand_{s}"
        if not all(f"{f}_{i}_{s}" in found for f in (*FINGER_CURL, "Thumb") for i in range(3)):
            for t in [t for t in FINGERS if t.endswith("_" + s) and t in found]: fit[t] = fit[hand]
            print(f"WARNING: incomplete finger bones on {hand}; fingers left open"); continue
        along = (S[f"Middle_0_{s}"] - S[hand]).normalized()
        across = (S[f"Pinky_0_{s}"] - S[f"Index_0_{s}"]).normalized()
        palm = along.cross(across).normalized()
        if palm.z > 0: palm.negate()  # palms face down in the rest pose
        across = (across - along * across.dot(along)).normalized()
        axis = along.cross(palm)
        turn = fit[hand].to_3x3().normalized()
        fit[hand] = Matrix.Translation(turn @ (along * HAND_SHIFT[0] + palm * HAND_SHIFT[1] + across * HAND_SHIFT[2])) @ fit[hand]
        def about(point, rotation): return Matrix.Translation(point) @ rotation.to_4x4() @ Matrix.Translation(-point)
        for f, angles in FINGER_CURL.items():
            root = S[f"{f}_0_{s}"]
            flat = S[f"{f}_1_{s}"] - root
            flat -= palm * flat.dot(palm)
            step = about(root, flat.rotation_difference(along).to_matrix())  # remove sideways splay first
            for i, deg in enumerate(angles):
                step = about(step @ S[f"{f}_{i}_{s}"], Matrix.Rotation(math.radians(deg), 3, axis)) @ step
                fit[f"{f}_{i}_{s}"] = fit[hand] @ step
        step = Matrix.Identity(4)
        for i, (x, y, z) in enumerate(THUMB_AIM):
            tip = min(i, 1)
            now = step.to_3x3() @ (S[f"Thumb_{tip + 1}_{s}"] - S[f"Thumb_{tip}_{s}"])
            aim = along * x + palm * y + across * z
            step = about(step @ S[f"Thumb_{i}_{s}"], now.rotation_difference(aim).to_matrix()) @ step
            fit[f"Thumb_{i}_{s}"] = fit[hand] @ step

    def past_wrist(points, joints, s, start, end):  # 0 on the forearm, 1 beyond the wrist, smooth between
        a, b = np.array(joints[f"forearm_{s}"]), np.array(joints[f"hand_{s}"])
        t = np.clip(((points - a) @ (b - a) / ((b - a) @ (b - a)) - start) / (end - start), 0, 1)
        return t * t * (3 - 2 * t)

    names = list(JOINTS); shapes = list(fit); M = np.array([fit[t] for t in shapes])
    share = np.array([[float(t == n) if t in JOINTS else (HELPERS | FINGERS)[t][1].get(n, 0) for n in names] for t in shapes])
    loose = {b.name for b in src.data.bones if b.name not in owner and (target_of(b) in ("hips", "tummy") or PHYSICS.match(b.name) and target_of(b) in ("midsection", "shoulders"))}
    physics = {n for n in loose if PHYSICS.match(n)}
    to_rig = np.array(rig.matrix_world.inverted())
    still = STILL.get(f"{src_path.parent.name}/{src_path.name[:4]}")
    chains, gives = shorten([c for c in find_chains(src, meshes) if not still or not re.search(still, c[1][0])], src.data.bones)
    sway = [n for _, chain in chains for n in chain]
    where = {n: np.array(fit[target_of(src.data.bones[n])] @ (src.matrix_world @ src.data.bones[n].head_local)) for n in sway}
    anchors = np.zeros((len(sway), len(JOINTS) + 2 * sum("twist" in b for steps in TWISTS.values() for _, b in steps))); reach = {n: [] for n in sway}
    removable, tracks = extras(src_path)
    parts = {"uma_body": {}, "uma_head": {}}; textures = {}; faces = []; samples = {}
    unweighted = 0
    for o in meshes:
        me = o.data = o.data.copy()
        if me.shape_keys: o.shape_key_clear()
        n = len(me.vertices)
        swing = np.zeros((n, len(sway))); swing_of = {g.index: [(sway.index(b), w) for b, w in gives[g.name]] for g in o.vertex_groups if g.name in gives}
        for v in me.vertices:
            for g in v.groups:
                for k, share_ in swing_of.get(g.group, ()): swing[v.index, k] += g.weight * share_
        G = np.zeros((n, len(shapes))); cloth = np.zeros(n); simulated = np.zeros((n, 4))
        col = {g.index: shapes.index(group_to_target[g.name]) for g in o.vertex_groups if g.name in group_to_target}
        for v in me.vertices:
            for g in v.groups:
                if g.group in col:
                    G[v.index, col[g.group]] += g.weight
                    if o.vertex_groups[g.group].name in loose: cloth[v.index] += g.weight
                    if o.vertex_groups[g.group].name in physics: simulated[v.index, col[g.group]] += g.weight
        for p in me.polygons:  # tails hang free, so they stay on the hips
            if me.materials and "tail" in me.materials[p.material_index].name: cloth[list(p.vertices)] = 0; simulated[list(p.vertices)] = 0
        bad = G.sum(1) < 1e-6; unweighted += int(bad.sum()); G[bad, 0] = 1
        G /= G.sum(1, keepdims=True); cloth = np.minimum(cloth, 1)
        world = np.array(o.matrix_world)
        co = np.empty(n * 3); me.vertices.foreach_get("co", co)
        original = (np.c_[co.reshape(-1, 3), np.ones(n)] @ world.T)[:, :3]
        skin = G @ share
        for s in "LR":  # sleeves and cuffs that reach past the wrist take the hand's shape
            f, h = shapes.index(f"forearm_{s}"), shapes.index(f"hand_{s}")
            moved = G[:, f] * past_wrist(original, S, s, 0.7, 1.0)
            G[:, f] -= moved; G[:, h] += moved
        A = to_rig @ np.einsum("vb,bij->vij", G, M) @ world  # one matrix per vertex
        co = np.empty(n * 3); me.vertices.foreach_get("co", co)
        co = np.einsum("vij,vj->vi", A, np.c_[co.reshape(-1, 3), np.ones(n)])[:, :3]
        tail = sorted({v for p in me.polygons if me.materials and "tail" in me.materials[p.material_index].name for v in p.vertices})
        if tail:  # shorten tails that would reach into the ground
            to_world = np.array(rig.matrix_world); pts = np.c_[co[tail], np.ones(len(tail))] @ to_world.T
            top, low = pts[:, 2].max(), pts[:, 2].min()
            if low < 0.05:
                pts[:, 2] = top - (top - pts[:, 2]) * (top - 0.05) / (top - low)
                for b in sway:
                    if "Tail" in b and where[b][2] < top: where[b][2] = top - (top - where[b][2]) * (top - 0.05) / (top - low)
                co[tail] = (pts @ to_rig.T)[:, :3]
        W = skin
        placed = (np.array(rig.matrix_world) @ np.c_[co, np.ones(n)].T).T
        # Loose cloth bends at the same height as the body under it; otherwise a jacket hung from the chest sinks
        # into a shirt that is attached to the hips.
        solid = (simulated.sum(1) == 0) & (W[:, :4].sum(1) > 0.5) & (cloth == 0) & ~(swing[:, ["Sh_Mantle" in b for b in sway]] > 0).any(1)  # a jacket over the shoulders isn't the body
        if solid.sum() > 50 and simulated.any():
            z = placed[solid, 2]; share4 = W[solid, :4] / W[solid, :4].sum(1, keepdims=True)
            grid = np.arange(z.min(), z.max(), 0.01)
            near = np.exp(-((grid[:, None] - z) / 0.02) ** 2) + 1e-12
            bend = near @ share4 / near.sum(1, keepdims=True)
            W[:, :4] += simulated.sum(1, keepdims=True) * np.stack([np.interp(placed[:, 2], grid, bend[:, k]) for k in range(4)], 1) - simulated
        for s in "LR":  # bend and twist right at the wrist joint, as the game's own models do
            f, h = names.index(f"forearm_{s}"), names.index(f"hand_{s}")
            moved = W[:, f] * past_wrist(placed[:, :3], T, s, 0.9, 1.05)
            W[:, f] -= moved; W[:, h] += moved
        follow = cloth * SKIRT_FOLLOW * np.clip((T["thigh_L"].z - placed[:, 2]) / 0.3, 0, 1)
        if hem_follow is not None:
            hip, knee = T["thigh_L"].z, T["shin_L"].z
            drape = np.interp(placed[:, 2], (knee - 0.2, knee, hip + hem_top - 0.1, hip + hem_top), (hem_follow, 1, 1, 0))
            front = np.clip(0.75 - (placed[:, 1] - T["thigh_L"].y) / 0.2, 0.25, 1)
            follow = cloth * drape * front
        left = np.clip(placed[:, 0] / 0.16 + 0.5, 0, 1)
        moved = W[:, 0] * follow; W[:, 0] -= moved
        W[:, names.index("thigh_L")] += moved * left; W[:, names.index("thigh_R")] += moved * (1 - left)
        extra = [f"{b}_{s}" for s in "LR" for steps in TWISTS.values() for _, b in steps if "twist" in b]
        groups = names + extra; W = np.c_[W, np.zeros((n, len(extra)))]
        for s in "LR":
            for bone, nxt in ("upper_arm", "forearm"), ("forearm", "hand"):
                a, b = np.array(T[f"{bone}_{s}"]), np.array(T[f"{nxt}_{s}"])
                along = (placed[:, :3] - a) @ (b - a) / ((b - a) @ (b - a))
                column = names.index(f"{bone}_{s}"); whole = W[:, column].copy(); W[:, column] = 0
                at = [t for t, _ in TWISTS[bone]]
                for k, (_, step) in enumerate(TWISTS[bone]):
                    W[:, groups.index(f"{step}_{s}")] += whole * np.interp(along, at, np.eye(len(at))[k])
        W /= W.sum(1, keepdims=True)
        # Swinging parts hang from bones of their own. Each of those is carried by the body the way its cloth was so far.
        anchors += swing.T @ W
        for j, b in enumerate(sway):
            hold = swing[:, j] > 0.3
            if hold.any(): reach[b].append(placed[hold, :3])
        W = np.c_[W * np.clip(1 - swing.sum(1, keepdims=True), 0, 1), swing]
        W[W < np.sort(W, 1)[:, -4:-3]] = 0
        W /= W.sum(1, keepdims=True)
        order = np.argsort(-W, 1)[:, :4]; best = np.take_along_axis(W, order, 1); best /= best.sum(1, keepdims=True)

        nl = len(me.loops)
        no = np.empty(nl * 3); me.corner_normals.foreach_get("vector", no)
        li = np.empty(nl, int); me.loops.foreach_get("vertex_index", li)
        no = np.einsum("lij,lj->li", np.linalg.inv(A[:, :3, :3]).transpose(0, 2, 1)[li], no.reshape(-1, 3)) @ np.array(rig.matrix_world)[:3, :3].T
        no /= np.maximum(np.linalg.norm(no, axis=1, keepdims=True), 1e-9)
        uv = np.zeros((nl, 2))
        if me.uv_layers.active: uv = np.empty(nl * 2); me.uv_layers.active.uv.foreach_get("vector", uv); uv = uv.reshape(-1, 2)
        me.calc_loop_triangles()
        tri = np.array([t.loops[:] for t in me.loop_triangles]); mat_of = np.array([t.material_index for t in me.loop_triangles])
        turn = np.einsum("vij,jk->vik", A[:, :3, :3], np.linalg.inv(world[:3, :3])) if o is not bare else None
        loose_part = np.zeros(n, bool)
        if o is not bare: loose_part[[v for v in removable if v < n]] = True
        for m in sorted(set(mat_of)):
            mat = me.materials[m] if me.materials else None
            label = mat.name if mat else o.name
            slot = "uma_body" if BODY.search(label) else "uma_head"
            if label not in textures: textures[label] = save_texture(mat, out)
            pick = tri[mat_of == m]
            # With a bare head at hand the whole hairdo is swapped; otherwise only the accessories come off.
            worn = loose_part[li[pick]].all(1) if bare is None else np.full(len(pick), o is not bare and "hair" in label)
            for name, part in (label, pick[~worn]), (ACCESSORY + label, pick[worn]):
                if not len(part): continue
                corner = part.ravel(); v = li[corner]
                key = np.c_[v, np.round(uv[corner] * 1e5), np.round(no[corner] * 12)].astype(np.int64)
                _, first, index = np.unique(key, axis=0, return_index=True, return_inverse=True)
                c = corner[first]; v = li[c]; point = placed[v, :3]
                moves = {}
                if slot == "uma_head" and turn is not None:
                    for t, delta in tracks.items(): moves[t] = axes(np.einsum("vij,vj->vi", np.array(rig.matrix_world)[:3, :3] @ turn[v], delta[v]))
                parts[slot].setdefault(name, []).append(dict(name=name, pos=axes(point), nor=axes(no[c]), uv=np.c_[uv[c, 0], 1 - uv[c, 1]],
                    bones=order[v], weights=best[v], index=index.reshape(-1, 3)[:, ::-1], shapes=moves))
                if slot == "uma_body" and "tail" not in name: 
                    corners = placed[li[part], :3]; area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1)
                    samples.setdefault(label, []).append((uv[part].mean(1), W[li[part]].mean(1), area))
                if "face" in name: faces.append((point, axes(no[c]), part.shape[0], uv[c], label))
    if hem_follow is not None:  # a belt or pouch on one side would hold the skirt back there, so both sides follow the thigh that has more
        l, r = names.index("thigh_L"), names.index("thigh_R"); flip = np.arange(anchors.shape[1]); flip[[l, r]] = r, l
        for i, b in enumerate(sway):
            m = re.search(r"(.*Skirt\d*_[FB]?)(L+)(_\d+)$", b); k = sway.index(o) if m and (o := m[1] + "R" * len(m[2]) + m[3]) in sway else None
            if k is None or not anchors[i].sum() or not anchors[k].sum(): continue
            a, c = anchors[i] / anchors[i].sum(), anchors[k] / anchors[k].sum()
            if a[l] > c[r]: anchors[k] = a[flip]
            else: anchors[i] = c[flip]
    base_names = names + [f"{b}_{s}" for s in "LR" for steps in TWISTS.values() for _, b in steps if "twist" in b]
    write_model(out, tpl_path, rig, T, game, base_names, chains, where, anchors, reach, parts, textures, samples, faces, src, fit, tracks)
    print(f"CONVERTED scale={size:.3f} unweighted_vertices={unweighted} -> {out}")


try:
    main()
except Exception:
    import traceback; traceback.print_exc(); sys.exit(1)
