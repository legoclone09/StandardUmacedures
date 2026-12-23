TOOLS BEHIND STANDARDUMACEDURES
===============================
They turn a character export into the mod's own format. You don't need them to play, so the install zip leaves them out.
reference_skeleton.glb is the model from the AgnesTachyon mod; it shows the converter how the game's own skeleton is built.

FOLDERS (all inside one main folder)
StandardUmacedures  this repo: the finished mod in mods, and these tools
Models              the exported characters, each group with its pictures in Texture2D: casual, racewear, npc,
                    bare_heads (hair without accessories), cheeks (blush), site (saved from uma.cleista.cc)
Share               the install zip

MAKING THE INSTALL ZIP (run inside StandardUmacedures, after committing)
   git archive --format=zip --prefix=StandardUmacedures/ -o ../Share/StandardUmacedures.zip HEAD
.gitattributes lists what stays out of it.

ADDING A CHARACTER (run from the main Mod folder; Blender and its own Python do the work)
ADDING_AN_UMA.md has the full process, with every command, the quality checks and a checklist. In short:
1. Export the character from UmaViewer as .pmx into a folder inside Models, with its textures.
   Keep the character number at the start of the file name.
   For hair without accessories, also put the "Hot Spring Yukata" head in
   Models\bare_heads\<character number>. Without it the accessories simply stay on.
2. Convert:
   blender --background --factory-startup --python StandardUmacedures\tools\convert.py -- <file.pmx>
       StandardUmacedures\tools\reference_skeleton.glb <work folder>\converted\<id>
   Add 0.1 to 0.3 at the end for long closed skirts.
3. Check:  <Blender's python> StandardUmacedures\tools\check.py <work folder>\converted\<id> <the same .glb>
4. Pack:   <Blender's python> StandardUmacedures\tools\pack.py StandardUmacedures\mods\StandardUmacedures <work folder>\converted\<id>
5. Add a section to roster.cfg with name, outfit, description, team and an unused code, and the uma's round picture
   to portraits. Then copy the mod folder to the game.

CHARACTERS FROM uma.cleista.cc INSTEAD OF UMAVIEWER (how Forever Young was made)
Save model.glb, model.json and the ..._diff.webp, ..._base.webp and ..._eyehi pictures of the character's folder (such as 1138_00)
into Models\site. For a shared outfit also save its body_... folder and the picture in _costume_textures. Then:
   blender --background --factory-startup --python StandardUmacedures\tools\from_site.py --
       Models\racewear\<number>_<name>.pmx Models\site\<number>_00 [Models\site\<body folder>]
That writes the .pmx, and steps 2 to 5 above work as usual. The bare head is the folder parts_<number>_80.

VIP AND HOSTAGE (Tazuna Hayakawa and Light Hello)
A section in roster.cfg with role="vip" or role="hostage" instead of team and code dresses whoever has that role.
The hostage also goes by the name in their section, wherever the game shows it.
middle_name="" in that section leaves out the Russian patronymic on the papers in the wallet; a name there replaces it.
Such a character can't be picked in Customize. enabled=false turns one off again.
Light Hello's spiral eyes, blush and smile come from one extra step between 2 and 4:
   <Blender's python> StandardUmacedures\tools\drunk.py <work folder>\converted\light_hello
       "Models\npc\9008_Light Hello.pmx" Models\npc\Texture2D\tex_eff_chr_emo_eye_000.png
The spiral is Umamusume's own picture (3d/effect/charaemotion/pfb_eff_chr_emo_eye_000).
The blush is the game's own too: the picture cheek1, for everyone in the mod in Models\cheeks. A new character needs their
tex_chr<number>_00_cheek1.png there (https://assets.cleista.cc/uma/models/<number>_00/, as .webp). It is shown larger and
stronger than in the game, as one band over the cheeks and nose; BAND_... and RED at the top of drunk.py set how.
Eyebrows that would touch the spirals are moved up.

DRUNK ON BEER
The same step with the word sometimes at the end gives any other character a second, drunk face:
   <Blender's python> StandardUmacedures\tools\drunk.py <work folder>\converted\<character>
       "<their .pmx>" Models\npc\Texture2D\tex_eff_chr_emo_eye_000.png sometimes
It also makes the face for while they are drinking, with the game's own >< eyes (tex_eff_chr_emo_eye_002.png, next to
the spiral). The mod shows the drunk one from a quarter bottle of beer until they have sobered up. drunk_look=false in roster.cfg turns it off.

HAIR ACCESSORIES THAT FLY OFF (both outfits of umas on SMOG; Zelenomash has no helmets)
After packing, this cuts them out of the finished models and writes new ones into an output folder; copy those back:
   blender --background --factory-startup --python StandardUmacedures\tools\loose.py --
       StandardUmacedures\mods\StandardUmacedures\characters <output folder> Models <id>_casual <id>_racewear
Without it the game's green helmet flies off instead. Look at the result: hair with the colours of a hat needs an exception.

LACE, CHAINS AND GLASSES
The ..._base picture next to a ..._diff one says where cloth has holes and how clear glass is. convert.py uses it by
itself (cutouts.py), so save it along with the others.

TAILS OUTSIDE THE CLOTHES
tail_shapes.json holds Umamusume's own invisible shapes that keep the tail outside each outfit. from_site.py adds new
ones, and convert.py puts them in the model.

SHINE THAT DISAPPEARS WITH THE ACCESSORIES (so far only T.M. Opera O's racewear)
Some exports have the hair's shine baked into the picture. tools\shine.py puts it on the bare hair too; use its picture
in place of the bare hair's before packing. How to call it is written at the top of the file.
