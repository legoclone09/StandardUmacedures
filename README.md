# UmaRoster

A cosmetic mod for *Standard Procedures* that turns 20 outfits into Umamusume characters, plus
Tazuna Hayakawa as the VIP and Light Hello as the hostage. It only changes how things look on your own PC.

To install it, or to see who is on which outfit, read [INSTALL.txt](INSTALL.txt).

The characters, textures and pictures belong to Cygames. This is a fan mod for personal use.

## What is where

| Path | What it is |
| --- | --- |
| `mods/UmaRoster/*.gd` | the mod's scripts; `mod.gd` is the start |
| `mods/UmaRoster/roster.cfg` | settings and the list of characters |
| `mods/UmaRoster/characters`, `textures` | the converted models and pictures |
| `mods/modloader.gd`, `override.cfg` | make the game load the mod |
| `tools` | turn a character export into the mod's format |

## Making the zip for friends

After committing, run this in the repo folder:

```
git archive --format=zip --prefix=UmaRoster/ -o ../Share/UmaRoster.zip HEAD INSTALL.txt override.cfg mods
```

## Adding a character

Run these from the folder that contains both this repo and `Models`. The exports in `Models`, UmaViewer and the
AgnesTachyon mod (its skeleton is the reference) are not part of the repo. Blender and its own Python do the work.

1. Export the character from UmaViewer as .pmx into a folder inside `Models`, with its textures. Keep the character
   number at the start of the file name. For hair without accessories, also put the "Hot Spring Yukata" head in
   `Models\bare_heads\<character number>`. Without it the accessories simply stay on.
2. Convert. Add 0.1 to 0.3 at the end for long closed skirts.
   ```
   blender --background --factory-startup --python UmaRoster\tools\convert.py -- <file.pmx> AgnesTachyon_v1.0.5\mods\AgnesTachyon\models\agnes_tachyon.glb <work folder>\converted\<id>
   ```
3. Give it a drunk face for beer (optional):
   ```
   <Blender's python> UmaRoster\tools\drunk.py <work folder>\converted\<id> "<file.pmx>" Models\npc\Texture2D\tex_eff_chr_emo_eye_000.png sometimes
   ```
   Without `sometimes` the face is always drunk, like Light Hello's. The spiral is Umamusume's own picture
   (`3d/effect/charaemotion/pfb_eff_chr_emo_eye_000`).
4. Check:
   ```
   <Blender's python> UmaRoster\tools\check.py <work folder>\converted\<id> AgnesTachyon_v1.0.5\mods\AgnesTachyon\models\agnes_tachyon.glb
   ```
5. Pack:
   ```
   <Blender's python> UmaRoster\tools\pack.py UmaRoster\mods\UmaRoster <work folder>\converted\<id>
   ```
6. Add a section to `roster.cfg` with a name and an unused top, then copy `mods` to the game folder.

### Characters from uma.cleista.cc instead of UmaViewer

This is how Forever Young was made. Save `model.glb`, `model.json` and the `..._diff.webp` and `..._eyehi` pictures of
the character's folder (such as `1138_00`) into `Models\site`. For a shared outfit also save its `body_...` folder and
the picture in `_costume_textures`. The command writes the .pmx for step 2. The bare head is the folder `parts_<number>_80`.

```
blender --background --factory-startup --python UmaRoster\tools\from_site.py -- Models\racewear\<number>_<name>.pmx Models\site\<number>_00 [Models\site\<body folder>]
```

## VIP and hostage

A section in `roster.cfg` with `role="vip"` or `role="hostage"` instead of `top` dresses whoever has that role.
Such a character has no spot in Customize. The hostage also goes by the name in their section. `middle_name=""` leaves
out the Russian patronymic on their papers; a name there replaces it.
