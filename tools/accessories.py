"""Find the head accessories (ribbons, crowns, hair clips, ear ornaments) of a PMX character.

accessory_vertices(path) -> set of vertex indices, in the PMX's own order. The set always holds whole connected
pieces, so hiding every face that touches it never cuts through hair.
python accessories.py <file.pmx>... lists what is found.
"""
import re, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from faces import connected, read

ACCESSORY_BONE = re.compile(r"^Sp_(He|Ea)_(Acc|Ribbon)")
EAR_BONE = re.compile(r"^(左耳|右耳|Ear_0)")
# Pieces attached to plain head or ear bones, found by their place on the hair texture: head model -> boxes (u0, u1, v0, v1),
# v counted from the bottom. A connected piece counts when all of it lies inside one box.
BOXES = {
    "1008_00": [(0, .185, 0, .5)],                       # ear ring, big ear ornaments
    "1015_00": [(.49, .91, .67, 1), (.96, 1, .87, .93), (.57, 1, .92, 1)],  # crown, its spike, ear jewels
    "1015_90": [(.57, 1, .92, 1)],                       # ear jewels
    "1016_00": [(.69, 1, .80, 1)],                       # rope bow behind the head, braid on the right ear
    "1016_90": [(.45, .68, .91, 1)],                     # braid on the right ear
    "1032_00": [(.42, .77, .26, .43)],                   # molecule earring
    "1049_00": [(.30, .41, 0, .055), (.08, .43, .33, .51)],  # two studs on the beanie, blue band on the right ear
    "1070_00": [(.58, .68, .75, 1)],                     # gold ear cuff
    "1083_00": [(.50, .84, .67, 1), (.50, .69, .43, .72), (.63, .69, .36, .45)],  # earring, laurel, hair tie
    "1094_00": [(.49, .71, .90, 1), (.50, .75, .80, 1)],  # three bat clips, ear piercings
    "1097_00": [(0, 1, .37, 1)],                         # ribbons, bow, brooch, beads
    "1097_90": [(0, 1, .37, 1)],
}
# Left on because taking them off looks broken: head model -> (box, smallest size in vertices). Vodka's hair tie bridges
# a gap in the ponytail, and Still in Love's veil has an open hole behind it. (Nakayama Festa's beanie and the rope around
# Narita Brian's racewear head have no hair under them either, but they are sewn to the hair, so never separate pieces.)
KEEP = {"1008_00": ((.045, .105, .055, .425), 50), "1097_00": ((.65, 1, .43, 1), 200), "1097_90": ((.65, 1, .43, 1), 200)}
# Ribbons tied around the long hair leave painted stripes behind, and are not on the head: pieces on these bones stay too.
KEEP_BONE = {"1097_00": re.compile(r"^Sp_He_Hair4_")}


def accessory_pieces(model):
    head = next((m.group(1) for name, _ in model["mats"] if (m := re.search(r"chr(\d+_\d+)_hair$", name))), None)
    names = [b[0] for b in model["bones"]]; found = []

    def inside(uv, boxes):
        return any((uv >= (b[0] - 1e-3, b[2] - 1e-3)).all() and (uv <= (b[1] + 1e-3, b[3] + 1e-3)).all() for b in boxes)
    hair = [m for m, (name, _) in enumerate(model["mats"]) if name.endswith("_hair")]
    for piece in connected(model["faces"][np.isin(model["fm"], hair)], model["pos"]):
        acc = ear = stay = 0
        for v in piece:
            for b, k in model["w"][v]:
                if not 0 <= b < len(names): continue
                acc += k * bool(ACCESSORY_BONE.match(names[b])); ear += k * bool(EAR_BONE.match(names[b]))
                stay += k * bool(head in KEEP_BONE and KEEP_BONE[head].match(names[b]))
        uv = model["uv"][piece]
        if ear > .5 * len(piece) and len(piece) >= 100: continue  # the ear itself
        if stay > .5 * len(piece): continue
        if head in KEEP and len(piece) >= KEEP[head][1] and inside(uv, [KEEP[head][0]]): continue
        if acc > .5 * len(piece) or inside(uv, BOXES.get(head, ())): found.append(piece)
    return found


def accessory_vertices(path):
    return {v for piece in accessory_pieces(read(path)) for v in piece}


if __name__ == "__main__":
    for path in sys.argv[1:]:
        found = accessory_pieces(read(path))
        print(f"{Path(path).parent.name}/{Path(path).stem}: {len(found)} pieces, {sum(map(len, found))} vertices")
