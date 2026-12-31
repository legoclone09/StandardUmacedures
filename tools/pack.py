"""Puts converted characters into a mod folder: characters/<uma>.umr with all outfits of an uma, and their pictures in textures/<uma>.ump.
Usage: python pack.py <mod folder> <converted folder> [<converted folder> ...]    (the folder's name is the character's id)

A .ump file holds all pictures of an uma, both outfits together: many are nearly the same, so they compress much better that
way. What several umas use is in shared.ump. The file is "UMP1", the size of the list and the unpacked size of the pictures
(both uint32), the list as JSON ([[name, size], ...]), and then the .dds files one after another, compressed with zstd.

Compressing a picture takes a few seconds, so finished ones are kept in converted/../compressed and reused."""
import hashlib, json, struct, sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_file
import zstandard
from compress import VERSION, compress


def read_pack(path):
    """name -> .dds file"""
    data = path.read_bytes(); assert data[:4] == b"UMP1", path
    length, size = struct.unpack_from("<2I", data, 4); at = 0; found = {}
    pictures = zstandard.ZstdDecompressor().decompress(data[12 + length:], max_output_size=size)
    for name, count in json.loads(data[12:12 + length]): found[name] = pictures[at:at + count]; at += count
    return found


def write_pack(path, pictures):
    listing = json.dumps([[name, len(dds)] for name, dds in pictures.items()], separators=(",", ":")).encode(); data = b"".join(pictures.values())
    path.write_bytes(b"UMP1" + struct.pack("<2I", len(listing), len(data)) + listing + zstandard.ZstdCompressor(level=22).compress(data))


def sort_pictures(mod, new):
    """Every picture that a character in the mod uses goes to its uma's file, and nothing else stays. new: name -> .dds file"""
    folder = mod / "textures"; folder.mkdir(parents=True, exist_ok=True); users = defaultdict(set); wanted = defaultdict(list)
    for model in (mod / "characters").glob("*.umr"):
        for header, _ in model_file.read(model).values():
            for name in header["textures"].values(): users[name].add(model.stem)
    for name in sorted(users): wanted[min(users[name]) if len(users[name]) == 1 else "shared"].append(name)
    old = {p.stem: read_pack(p) for p in folder.glob("*.ump")}; have = {n: d for pack in old.values() for n, d in pack.items()} | new
    changed = [uma for uma, names in wanted.items() if sorted(old.get(uma, {})) != names]
    with ThreadPoolExecutor(8) as pool: list(pool.map(lambda uma: write_pack(folder / f"{uma}.ump", {n: have[n] for n in wanted[uma]}), changed))
    for uma in old.keys() - wanted.keys(): (folder / f"{uma}.ump").unlink()
    return changed


def pack(mod, sources):
    mod, sources = Path(mod), [Path(s) for s in sources]; kept = sources[0].parent.parent / "compressed"; kept.mkdir(exist_ok=True)
    models = {s: model_file.read(s / "model.umr")[s.name] for s in sources}; umas = defaultdict(dict)
    for head, _ in models.values():  # the eyebrows' own picture, in exports from UmaViewer, is the same as the face's
        head["textures"] = {k: head["textures"].get(k.removesuffix("_mayu") + "_face", f) if k.endswith("_mayu") else f for k, f in head["textures"].items()}
    digest = {s / f: hashlib.sha256(bytes([VERSION]) + (s / f).read_bytes()).hexdigest() for s, (head, _) in models.items() for f in set(head["textures"].values())}
    index = kept / "names.json"; names = json.loads(index.read_text()) if index.is_file() else {}
    todo = {d: p for p, d in digest.items() if not (kept / names.get(d, "none")).is_file()}
    if todo:
        with ProcessPoolExecutor(8) as pool: names |= zip(todo, pool.map(compress, todo.values(), [kept] * len(todo)))
        index.write_text(json.dumps(names))
    for s, (head, meshes) in models.items():
        head["textures"] = {k: names[digest[s / f]].replace(".dds", ".umt") for k, f in head["textures"].items()}; umas[model_file.uma_of(s.name)][s.name] = head, meshes
    for uma, outfits in umas.items():
        file = mod / "characters" / f"{uma}.umr"; file.parent.mkdir(parents=True, exist_ok=True)
        model_file.write(file, (model_file.read(file) if file.is_file() else {}) | outfits)
    used = {names[d] for d in digest.values()}
    changed = sort_pictures(mod, {f.replace(".dds", ".umt"): (kept / f).read_bytes() for f in used})
    return len(models), len(used), len(todo), ", ".join(sorted(changed)) or "none"


if __name__ == "__main__":
    print("%d characters, %d textures (%d newly compressed), changed picture files: %s" % pack(sys.argv[1], sys.argv[2:]))
