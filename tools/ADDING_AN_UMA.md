# Adding an Umamusume

How to add a character so that they look and behave like the ones already in the mod. Work through the steps in order,
then use the [parity check](#8-parity-check) and the [checklist](#checklist) to decide whether they are finished.

A finished character has **two outfits**, casual and racewear, on **one team**, and a round portrait in the list in Customize.

| Every outfit has | Made by |
|---|---|
| Body with closed fists, joints where the uma's own are, the game's own bone directions | `convert.py` |
| Blinking, talking and expressions (32 face shapes) | `convert.py` |
| Swinging hair, tail, skirt, coat and ribbons | `convert.py` |
| Cigarette position | `convert.py` |
| Hair without accessories underneath the normal hair | `convert.py` and the bare head |
| Drunk face (spiral eyes, blush) and drinking face (>< eyes, open mouth) | `drunk.py` |
| One `characters/<uma>.umr` with the models of both outfits and one `textures/<uma>.ump` with their pictures, so that repeats are stored once | `pack.py` |
| Hair accessories that fly off in one piece (umas on SMOG only) | `loose.py` |

## Rules

These were decided earlier. Keep to them, or the new uma will stand out.

- **Only the game's own assets.** Never draw or paint a texture. If something seems to be missing, look in Umamusume's files and on uma.cleista.cc first.
- **Idle arms hang naturally.** Slight clipping with hips or a coat is fine. Don't swing the arms outwards.
- **The Customize camera is the same for everyone.** Tall ears may go off the edge.
- **Sway settings are shared.** Don't retune `sway.gd` for one character.
- **Heads, arms and legs never come off,** and the flying accessories keep the helmet's physics.
- **Visual only.** Hitboxes and movement stay the game's own.
- **Fix one character with an exception for that character,** not with a change that affects everyone.

## Team and codes

**Team:** umas based on stallions are on Zelenomash, those based on mares on SMOG. Umamusume shows which is which:
stallions wear their ear accessory on the right ear, mares on the left. On the site, the body for dress 6 says it too:
`body_bdy0003_01_01_...` is the winter tracksuit for stallions, `body_bdy0003_01_02_...` the one for mares.

**Code:** every outfit has a number of its own in `roster.cfg`. The game sends it to the other players, hidden in the last digits of the eye colour.

- Casual gets an odd number and racewear the next even one. The next free pair is **69 and 70**.
- **Never change a number or use it again,** also not after removing someone. Players with another version would see the wrong uma.
- 999 is the highest.

There is no limit on umas per team (the list scrolls after four rows of portraits), and the game's own clothes aren't used up.

## 1. Set up

Everything runs in PowerShell from the main Mod folder, the one that holds `StandardUmacedures` and `Models`.
Change the last line, and keep the same window open for all steps. If a step shows an error, fix it before going on.

```powershell
$Tools = "StandardUmacedures\tools"
$Mod = "StandardUmacedures\mods\StandardUmacedures"
$Skeleton = "$Tools\reference_skeleton.glb"
$Blender = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
$Python = "C:\Program Files\Blender Foundation\Blender 5.3\5.3\python\bin\python.exe"
$Work = "$env:TEMP\uma_work"
$Site = "https://assets.cleista.cc/uma/models"
$Details = "https://uma.cleista.cc/export-3d/models"
$ErrorActionPreference = "Stop"
$Number = "1138"; $Name = "Forever Young"; $Id = "forever_young"
```

`$Number` is the character's number in Umamusume. `$Id` is the name in lower case with underscores.

## 2. Get the models

You need `Models\casual\<number>_<name>.pmx` and `Models\racewear\<number>_<name>.pmx`, each with its pictures in `Texture2D` next to it.

Next to each `..._diff` picture there must be the `..._base` one. It says where lace, chains and torn hems have holes and how clear glasses and
sheer cloth are. UmaViewer saves it by itself, and the commands below do too. Without it, nothing fails: those parts just come out solid.

**From UmaViewer:** the site is better, because its models have every joint in the right place. If you do use UmaViewer, export each outfit as .pmx straight into its folder. Export into both folders even if the pictures look the same,
because each outfit needs its own copies.

**From uma.cleista.cc:** this saves the racewear and turns it into a .pmx.

```powershell
function Save-Uma($From, $To) {
    New-Item -ItemType Directory -Force $To, "Models\site\_costume_textures" | Out-Null
    Invoke-WebRequest "$Details/$From/model.json" -OutFile "$To\model.json" -UseBasicParsing
    Invoke-WebRequest "$Site/$From/model.glb" -OutFile "$To\model.glb" -UseBasicParsing
    $Pictures = Select-String -Path "$To\model.json" -Pattern '[\w./]+(_diff|_base|_eye0|_eyehi\d\d)\.webp' -AllMatches
    foreach ($File in ($Pictures.Matches.Value | Sort-Object -Unique)) { Invoke-WebRequest "$Site/$From/$File" -OutFile "$To\$File" -UseBasicParsing }
}
Save-Uma "${Number}_00" "Models\site\${Number}_00"
& $Blender --background --factory-startup --python "$Tools\from_site.py" -- "Models\racewear\${Number}_$Name.pmx" "Models\site\${Number}_00"
```

**The casual outfit** is another body with, for some umas, another head. The site says which: `body` and `attachments` in the answer to this.
Ordinary casual clothes have dress number `901` + the uma's number without its first digit (`901057` for 1057). Whoever has none, such as Forever Young, wears the winter tracksuit, dress `6`.

```powershell
(Invoke-RestMethod "$Details/${Number}_dress_6/model.json").assembly | ConvertTo-Json -Depth 5
```

Put that body's name in the first line. If the answer names a head such as `parts_1057_90`, save it too and use its folder instead of `${Number}_00` in the last line.

```powershell
$Body = "body_bdy0003_01_01_2_0_3_skin1"
Save-Uma $Body "Models\site\$Body"
& $Blender --background --factory-startup --python "$Tools\from_site.py" -- "Models\casual\${Number}_$Name.pmx" "Models\site\${Number}_00" "Models\site\$Body"
```

It should end with `WRITTEN`, and the head joints should be about 0 mm apart.

**Umas whose racewear is number `_01`,** such as Hishi Amazon, Orfevre, Loves Only You, Marche Lorraine and Almond Eye: the site has no `<number>_00` for them. Save `<number>_01`
for the racewear, and the head the answer names (`parts_1012_00`, `parts_1132_00`, `parts_1115_90`) for the casual outfit. In step 3, take the blush from `parts_<number>_00`.
Their racewear then has head number `1132_01` in the lists of exceptions.

## 3. Get the bare head and the blush

Both come from the site, also for UmaViewer exports. The bare head is the "Hot Spring Yukata" one, number 80.

```powershell
Save-Uma "parts_${Number}_80" "Models\bare_heads\$Number"
$Cheek = "tex_chr${Number}_00_cheek1"; New-Item -ItemType Directory -Force $Work | Out-Null
Invoke-WebRequest "$Site/${Number}_00/$Cheek.webp" -OutFile "$Work\$Cheek.webp" -UseBasicParsing
& $Blender --background --factory-startup --python-expr "import bpy; i = bpy.data.images.load(r'$Work\$Cheek.webp'); i.size[0]; i.file_format = 'PNG'; i.save(filepath=r'$PWD\Models\cheeks\$Cheek.png')"
```

With it, the mod swaps the whole hairdo for the one without accessories when the helmet comes off. Without it, step 6 can't run
and the uma isn't at parity. All trainees on the site have one; staff such as Tazuna and some story characters don't.

## 4. Convert and check

```powershell
foreach ($Kind in "casual", "racewear") {
    $Out = "$Work\converted\${Id}_$Kind"
    & $Blender --background --factory-startup --python "$Tools\convert.py" -- "Models\$Kind\${Number}_$Name.pmx" $Skeleton $Out
    & $Python "$Tools\check.py" $Out $Skeleton
}
```

The converter lists the parts with holes in them after `cut out:`. Not every outfit has any.

It must not say `WARNING: no tail shape`. Umamusume has invisible balls for every outfit that keep the tail outside the clothes; without them
a long dress hides it. `from_site.py` takes them from the body's `model.json` and puts them in `tail_shapes.json`. A `.pmx` from UmaViewer
doesn't have them: save the outfit's `model.json` from the site and add its `Col_B_Hip_Tail` and `Col_B_Chest_Tail` there by hand.

Both must say `PASSED`. `PASSED` still allows warnings, so read those too:

| Message | What to do |
|---|---|
| `has no texture` | The picture isn't in `Texture2D` next to the .pmx. Fix this; it would be blank in the game. |
| `the bare head doesn't line up` | The bare head belongs to another character, or the export is posed. |
| `unweighted_vertices` above 0 | Parts of the outfit aren't attached to a bone and will follow the hips. |
| `triangles ... is heavy` | Above 40,000. The current outfits have 17,000 to 23,000. |

**Long closed skirts:** if the knees come through when crouching, convert that outfit again with a number from `0.1` to `0.3` after `$Out`.
So far:

| Number | Outfits |
|---|---|
| `0.1` | Still in Love casual, Aston Machan casual, Lucky Lilac racewear |
| `0.2` | Gold Ship racewear, Verxina casual, Vivlos racewear, Gentildonna casual, Almond Eye casual |
| `0.3` | Loves Only You casual |
| `0.1 0` | Mejiro McQueen casual; the second number starts it lower, so the skirt doesn't sink into the belly |

## 5. Add the beer faces and pack

Run `drunk.py` once per conversion. To redo it, convert again first.

```powershell
foreach ($Kind in "casual", "racewear") {
    & $Python "$Tools\drunk.py" "$Work\converted\${Id}_$Kind" "Models\$Kind\${Number}_$Name.pmx" "Models\npc\Texture2D\tex_eff_chr_emo_eye_000.png" sometimes
}
& $Python "$Tools\pack.py" $Mod "$Work\converted\${Id}_casual" "$Work\converted\${Id}_racewear"
```

Packing only one of the outfits is fine too: the other one in the uma's files stays as it is.

## 6. Cut out the flying accessories (SMOG only)

Only SMOG wears helmets, so only umas on SMOG need this, for **both** outfits. Skip it for Zelenomash.

```powershell
& $Blender --background --factory-startup --python "$Tools\loose.py" -- "$Mod\characters" "$Work\loose" Models "${Id}_casual" "${Id}_racewear"
Copy-Item "$Work\loose\$Id.umr" "$Mod\characters\$Id.umr"
```

It compares the normal hair with the bare hair and takes out what isn't hair. The line that starts with `LOOSE` shows how many points
and triangles it found. Judge the result in the game: large hats, clips close to the hair and things with the colour of the hair often
need an [exception](#exceptions-for-one-character).

Packing overwrites this, so do it again every time you pack.

## 7. Add them to the mod

Save her round portrait. It is Umamusume's own, and the name of the file must be the uma's `$Id`.

```powershell
Invoke-WebRequest "https://uma.cleista.cc/export-3d/ui/chara/$Number.webp" -OutFile "$Mod\portraits\$Id.webp" -UseBasicParsing
```

Add both outfits to `roster.cfg`, racewear first and casual right after it, behind the last uma of the same team. The list in Customize has the same order.

```ini
[new_uma_racewear]
enabled=true
name="New Uma"
outfit="Racewear"
team="zelenomash"
code=70

[new_uma_casual]
enabled=true
name="New Uma"
outfit="Casual"
team="zelenomash"
code=69
```

The section name must be `<id>_casual` or `<id>_racewear`, the same as the folder in `converted`. Take the codes from
[Team and codes](#team-and-codes), and write the next free pair there afterwards. Also add the uma to her team in `INSTALL.txt`,
and correct the number of umas and outfits there and in `README.md`.

## 8. Parity check

This compares each outfit with all others of the same kind and marks what is missing or out of the ordinary.

```powershell
@'
import sys; from pathlib import Path
sys.path.insert(0, r"StandardUmacedures\tools"); sys.dont_write_bytecode = True
import model_file
mod = Path(r"StandardUmacedures\mods\StandardUmacedures")
every = {n: (p, *model) for p in (mod / "characters").glob("*.umr") for n, model in model_file.read(p).items()}
def look(path, head, meshes):
    files = set(head["textures"].values())
    count = lambda slot, part="": sum(s["index"].size // 3 for s in meshes.get(slot, []) if s["name"].startswith(part))
    return {"body triangles": count("uma_body"), "head triangles": count("uma_head"), "bare hair triangles": count("uma_head", "bare:"),
        "normal hair triangles": count("uma_head", "accessory:"), "flying accessory triangles": count("uma_accessories"),
        "drunk face triangles": count("uma_drunk"), "drinking face triangles": count("uma_drink"), "face shapes": len(head["tracks"]),
        "swinging hair": sum(c["kind"] == "hair" for c in head["sway"]), "swinging tail": sum(c["kind"] == "tail" for c in head["sway"]),
        "swinging parts": len(head["sway"]), "bones": len(head["bones"]), "blush layers": head.get("blush", 0),
        "cigarette position": int("mouth" in head), "parts with holes": len(head.get("cut", [])),
        "height, cm": round(100 * max(s["pos"][:, 1].max() for v in meshes.values() for s in v)), "pictures": len(files),
        "both models, KB": path.stat().st_size // 1024, "both outfits' pictures, KB": (mod / "textures" / (path.stem + ".ump")).stat().st_size // 1024}
for kind in ("casual", "racewear"):
    new = f"{sys.argv[1]}_{kind}"
    if new not in every: print("\nno", new); continue
    mine = look(*every[new])
    others = [look(*e) for n, e in every.items() if n.endswith("_" + kind) and n != new]; print(f"\n{new}, compared with {len(others)} others")
    for key, value in mine.items():
        low, high = min(o[key] for o in others), max(o[key] for o in others)
        print(f"  {key:27}{value:>8}   others {low} to {high}{'' if low <= value <= high else '   <-- LOOK'}")
'@ | & $Python - $Id
```

`LOOK` is a reason to look, not a fault: a big hat or a plain outfit can be outside the range honestly. These are faults:

- 0 for bare hair, normal hair, drunk face, drinking face, swinging hair, swinging tail or cigarette position
- 0 flying accessory triangles for an uma on SMOG, in either outfit. On Zelenomash the number doesn't matter
- anything other than 32 face shapes

## 9. Look at them in the game

Copy the mod to the game with the game closed, then start it.

```powershell
Copy-Item "StandardUmacedures\mods\*" "C:\Program Files (x86)\Steam\steamapps\common\Standard Procedures\mods" -Recurse -Force
```

After starting, the log should count two more characters than before and have no errors from the mod:

```powershell
Select-String -Path "$env:APPDATA\Godot\app_userdata\Standard Procedures\logs\godot.log" -Pattern "StandardUmacedures"
```

Compare the uma with one who is already in the mod, such as Vodka or Symboli Kris S. Use a private lobby with friends who have the same version for what Customize can't show.

| Where | Look for |
|---|---|
| Customize | In the list of the right team only, with a round portrait; both outfits can be picked, and the choice is still there after APPLY CHANGES and a restart; no blank or see-through parts; swapping to and from others is instant and nothing jumps |
| Standing and walking | Arms hang like the others'; hair, tail and clothes swing without flicker; the shadow has the uma's shape |
| Crouching | No knees through a skirt or coat |
| Holding guns | Fists sit on the grips; check at least a pistol, a rifle and the shotgun |
| Face | Blinks, talks and changes expression; the lids close fully |
| Zelenomash | Cigarette in the corner of the lips. If it's off, add `cigarette_offset=Vector3(left, up, forward)` in metres to the uma's section |
| Gas mask | Fits over the face. Glasses may stick out a little |
| Beer | Mouth opens and eyes go >< while drinking; later spiral eyes, blush and a lolling head. Eyebrows and spirals don't touch, and the blush has no hard edges |
| Arm or leg shot off | It stays on; no loose piece or stump |
| Helmet shot off (SMOG) | Accessories fly off in one piece without any hair; no holes or leftovers on the head; the hair keeps its colour and shine |

## Exceptions for one character

Most of the work on a new uma is here. Each exception has the number of a head model, such as `1016_00`, so it touches nobody else.
Casual and racewear can have different heads (`_90` and `_00`); for SMOG, both matter for accessories.

An exception for accessories is a box on the hair picture: left, right, bottom and top, from 0 to 1, counted from the bottom left corner.

| What you see | Fix |
|---|---|
| A clip, earring or other separate piece doesn't fly off | `BOXES` in `accessories.py` (most umas have one) |
| A hat, glasses or ear covers with the colour of the hair don't fly off | `WHOLE` in `loose.py` (Forever Young, Stay Gold, Curren Chan, Lucky Lilac, Marche Lorraine, Verxina, Vivlos, Gentildonna) |
| The same, but the hat is one piece with the hair, so it comes off in tatters | `SEWN` in `loose.py` (Fenomeno's cap, Curren Chan's headband) |
| The uma never takes her hat off in Umamusume, so there is a hole and no ears under it | `CAP_STAYS` in `loose.py`: the hat stays, everything else on it flies off (Marche Lorraine) |
| The forehead has the wrong colour once a hat is gone | The bare head has its own `tex_chr<number>_80_face_diff`. Save it over `tex_chr<number>_00_face_diff` in `Models\racewear\Texture2D`, then start at step 4 (Fenomeno) |
| A ribbon, belt or loose cloth stays stiff | Its bone name isn't in `SWAY` in `convert.py`. Add it, after checking that none of the others has a bone with that name (Mr. C.B.'s trouser ribbons) |
| An accessory that is sewn to the hair flies off with parts missing | `MORE` in `loose.py` (Narita Brian, Still in Love, Almond Eye) |
| Something flies off that should stay | `SKIP` in `loose.py` (Symboli Kris S's hair tie, Still in Love's own ears with her casual headdress) |
| The hair loses its shine with the accessories | `shine.py`, before packing (T.M. Opera O's racewear); the top of the file explains how |
| A bow that lies flat on the clothes sinks into them when it swings | `STILL` in `convert.py` (Mejiro McQueen's casual bow) |
| A corner of a cape's lining comes through the cloth in one spot | `RESPLIT` in `pmx.py` (Cheval Grand) |
| A shoulder plate, cape or strap swings from the wrong place | The bone names in `SWAY` in `convert.py`. This list is shared, so convert the others with such parts again and compare |

After a change in `accessories.py` or `loose.py`, step 6 is enough. After `shine.py`, run only the last command of step 5, then step 6.
After a change in `convert.py`, start again at step 4.

## 10. Finish

```powershell
Set-Location StandardUmacedures
git add -A
git commit -m "Add $Name"
git archive --format=zip --prefix=StandardUmacedures/ -o ../Share/StandardUmacedures.zip HEAD
Set-Location ..
```

Everyone you play with needs the new zip. Without it they see the game's normal clothes instead of the new uma.

## Checklist

- [ ] Casual and racewear, both on the right team, with codes nobody has had before
- [ ] Portrait in `portraits`
- [ ] Only the game's own assets
- [ ] `check.py` says `PASSED` for both, with no warnings left
- [ ] Bare head, blush picture, drunk and drinking faces, flying accessories (SMOG)
- [ ] The parity check has no faults, and every `LOOK` has a reason
- [ ] Seen in the game: Customize, walking, crouching, guns, beer, cigarette (Zelenomash), arm or leg shot off, helmet shot off (SMOG)
- [ ] The other umas still look the same if a shared list or script was changed
- [ ] `roster.cfg`, `INSTALL.txt` and `README.md` are up to date
- [ ] Installed, committed, and the zip is rebuilt

Optional: GIFs of the beer and of the accessories flying off, as the others have in `Documents\Mod\GIFs`. They stay off GitHub.
