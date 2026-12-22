"""Puts converted characters into a mod folder: characters/<id>/model.umr plus shared textures/<hash>.umt.
A .umt file is "UMT1", the size of the .dds file (uint32), and the .dds file compressed with zstd.
Usage: python pack.py <mod folder> <converted folder> [<converted folder> ...]    (the folder's name is the character's id)

Compressing a picture takes a few seconds, so finished ones are kept in converted/../compressed and reused."""
import hashlib, json, struct, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_file
import zstandard
from compress import VERSION, compress


def pack(mod, sources):
    mod, sources = Path(mod), [Path(s) for s in sources]; kept = sources[0].parent.parent / "compressed"; kept.mkdir(exist_ok=True)
    models = {s: model_file.read(s / "model.umr") for s in sources}
    digest = {s / f: hashlib.sha256(bytes([VERSION]) + (s / f).read_bytes()).hexdigest() for s, (head, _) in models.items() for f in set(head["textures"].values())}
    index = kept / "names.json"; names = json.loads(index.read_text()) if index.is_file() else {}
    todo = {d: p for p, d in digest.items() if not (kept / names.get(d, "none")).is_file()}
    if todo:
        with ProcessPoolExecutor(8) as pool: names |= zip(todo, pool.map(compress, todo.values(), [kept] * len(todo)))
        index.write_text(json.dumps(names))
    (mod / "textures").mkdir(parents=True, exist_ok=True)
    for s, (head, meshes) in models.items():
        head["textures"] = {k: names[digest[s / f]].replace(".dds", ".umt") for k, f in head["textures"].items()}; head.pop("meshes")
        for f in set(head["textures"].values()):
            if not (mod / "textures" / f).is_file():
                dds = (kept / f).with_suffix(".dds").read_bytes()
                (mod / "textures" / f).write_bytes(b"UMT1" + struct.pack("<I", len(dds)) + zstandard.ZstdCompressor(level=22).compress(dds))
        (mod / "characters" / s.name).mkdir(parents=True, exist_ok=True)
        model_file.write(mod / "characters" / s.name / "model.umr", head, meshes)
    return len(models), len(set(names[d] for d in digest.values())), len(todo)


if __name__ == "__main__":
    print("%d characters, %d textures (%d newly compressed)" % pack(sys.argv[1], sys.argv[2:]))
