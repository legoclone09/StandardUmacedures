extends Node
## Character roster for Standard Procedures: one mod, many characters, picked in Customize (picker.gd).
## Based on the Agnes Tachyon mod. Visual only. Characters are defined in roster.cfg.
##
## Who someone picked travels with the outfit the game already sends to everyone. The eye colour slider has steps of
## 0.01, so the digits after those are free: 0.570012 is eye colour 0.57 and code 12. Too little to change the colour,
## and people without the mod just see the clothes that were chosen.

const CIGARETTE_REF := preload("res://human/cosmetic_layers/bandit/accessories/b_sigaretka_REF.tres")
const CIGARETTE_END := Vector3(0.0095, 1.7238, 0.0907) # end held in the lips, in the game's own model
const TAG := "[StandardUmacedures]"
const RIG := "StandardUmaceduresRig"               # original-proportion skeleton, added under the game's skeleton
const HAIR := "StandardUmaceduresHair"
const LOOSE := "StandardUmaceduresLoose" # hair accessories on their way to the floor
const BEER_FACES := { # part of the model -> node on the head
	"uma_drunk": &"StandardUmaceduresDrunk", # had too much beer
	"uma_drink": &"StandardUmaceduresDrink", # is drinking it
}
const META_MESH := "roster_mesh_backup"    # vanilla head [mesh, skin, skeleton path]
const META_CHAR := "roster_character"      # character id currently on the head
const META_PICKED := "roster_picked"       # on a person: who they picked when they were dressed
const TEAMS := {"zelenomash": 1, "smog": 2}
const EYE_STEP := 0.01
const CODE_STEP := 0.000001
const CODES := 999
const META_CIGARETTE := "roster_cigarette_backup" # vanilla [skin, smoke transform]
# The gas mask was made for the game's smaller head: size, then shift in metres (left, up, forward).
const GASMASK_SIZE := 1.25
const GASMASK_SHIFT := Vector3(0.0, 0.02, 0.0)
const RINGS_REF := preload("res://human/cosmetic_layers/bandit/accessories/b_rings_REF.tres")
# The game's rings are made for its own thick hands. All umas have the same slim ones, so these put the plain ring around the
# left index finger, and those with a stone around the left ring finger and the right middle finger. From hand to hand.
const RINGS: Array[Transform3D] = [
	Transform3D(Vector3(0.651, 0.1669, 0.1505), Vector3(0.0631, 0.3474, -0.3893), Vector3(-0.1707, 0.3148, 0.5036), Vector3(0.0055, 0.0815, 0.0614)),
	Transform3D(Vector3(0.5693, -0.1483, -0.4018), Vector3(0.1477, 0.5403, 0.1065), Vector3(0.2727, -0.0333, 0.7368), Vector3(-0.0077, 0.0511, -0.0212)),
	Transform3D(Vector3(0.5738, -0.1124, -0.4612), Vector3(-0.0018, 0.6092, -0.1372), Vector3(0.3934, 0.1621, 0.7532), Vector3(-0.0145, 0.0467, 0.0169)),
]
const RING_BORDER := Plane(0.0827, -0.4948, 0.8651, -0.0459) # between the two on the left hand
const META_VIS := "roster_vis_backup"      # vanilla visibility state
const SPIRAL := "uma_spiral" # surface with the spinning eyes of someone drunk
const SQUEEZE := "uma_squeeze" # surface with the >< eyes of someone drinking
const SPIRAL_CODE := "
shader_type spatial;
render_mode cull_disabled, specular_disabled, shadows_disabled;
uniform sampler2D picture : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform vec3 tint;
void fragment() {
	float turn = TIME * TAU * 0.5; // half the speed of the original, which turns once a second; counterclockwise, picture mirrored
	vec2 at = mat2(vec2(cos(turn), sin(turn)), vec2(-sin(turn), cos(turn))) * (UV - 0.5) + 0.5;
	vec4 colour = texture(picture, vec2(1.0 - at.x, at.y));
	ALBEDO = colour.rgb * tint;
	ALPHA = colour.a;
	ROUGHNESS = 0.9;
}"
const CHEEK := "uma_cheek" # surface with the blush of someone drunk
const CHEEK_CODE := "
shader_type spatial;
render_mode unshaded, blend_mul, fog_disabled, shadows_disabled;
stencil_mode read, write, compare_not_equal, 77; // only once per spot, also where the eyelid lies over the cheek
uniform sampler2D picture : source_color, filter_linear_mipmap, repeat_disable;
uniform float layers = 3.0; // of the picture; one is hard to see from a few steps away
void vertex() { // lies on the skin, so it is moved a little towards the camera
	vec4 at = MODELVIEW_MATRIX * vec4(VERTEX, 1.0);
	at.xyz *= 1.0 - 0.0015 / length(at.xyz);
	POSITION = PROJECTION_MATRIX * at;
}
vec3 blush(vec2 at) { // the strokes sharp, the red behind them smooth: enlarged this much, its few shades would show as stripes
	vec3 sharp = textureLod(picture, at, 0.0).rgb;
	vec3 smooth_red = textureLod(picture, at, 2.5).rgb;
	return mix(smooth_red, sharp, smoothstep(0.04, 0.16, smooth_red.g - sharp.g));
}
void fragment() {
	// The left and the right half of the picture, each enlarged on its own so that they meet on the nose.
	vec3 left = blush(vec2(min(UV.x, 0.5), UV.y));
	vec3 right = blush(vec2(max(UV2.x, 0.5), UV2.y));
	ALBEDO = pow(left * right, vec3(layers));
}"

var hide_helmet := true
var hide_radio := true
var show_cigarette := true
var accessories_show_helmet := true
var character_shadows := true
var drunk_look := true
var sway := 1.0
var texture_filter := "nearest_mipmap"
var albedo_tint := 0.72
var backlight := 0.08
var unshaded := false

var _rig_script: Script
var _sway_script: Script
var _preview_script: Script
var _picker_script: Script
var _textures: Script
var _shaders := {} # code -> Shader
var _rings: ArrayMesh # the game's rings, made to fit
var _invisible: StandardMaterial3D # draws nothing; for accessories that are off
var _loading := -1 # background task
var _by_id := {} # id -> character Dictionary, in the order of roster.cfg
var _by_code := {} # code -> character Dictionary; only those you can pick
var _portraits := {} # uma -> Texture2D
var _picker: Control # while the Customize screen exists
var _by_role: Dictionary = {} # "vip" | "hostage" -> character Dictionary
var _names := {} # the game's own lists of names, before a hostage's was put in
var _helmets: Array[Node3D] = [] # just shot off, and not yet given to anyone
var _named: Array[int] = [] # hostages who go by their character's name


func _enter_tree() -> void:
	var cfg := ConfigFile.new()
	var err := cfg.load(_mod_dir().path_join("roster.cfg"))
	if err != OK:
		push_error("%s can't read roster.cfg (err=%d)" % [TAG, err])
		return
	for key: String in ["hide_helmet", "hide_radio", "show_cigarette", "accessories_show_helmet", "character_shadows", "drunk_look", "sway", "texture_filter", "albedo_tint", "backlight", "unshaded"]:
		set(key, cfg.get_value("settings", key, get(key)))
	_rig_script = load(_mod_dir().path_join("proportions.gd")) as Script
	_sway_script = load(_mod_dir().path_join("sway.gd")) as Script
	_preview_script = load(_mod_dir().path_join("preview.gd")) as Script
	_picker_script = load(_mod_dir().path_join("picker.gd")) as Script
	_textures = load(_mod_dir().path_join("textures.gd")) as Script
	var model_script := load(_mod_dir().path_join("model.gd")) as Script
	if _rig_script == null or _sway_script == null or _preview_script == null or _picker_script == null or _textures == null or model_script == null:
		push_error("%s a script is missing; copy the whole mod folder again" % TAG)
		return
	_textures.open(_disk_dir().path_join("textures"))
	model_script.find_all(_disk_dir().path_join("characters"))
	_invisible = StandardMaterial3D.new()
	_invisible.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
	_invisible.albedo_color = Color(0.0, 0.0, 0.0, 0.0)
	for id: String in cfg.get_sections():
		if id != "settings" and bool(cfg.get_value(id, "enabled", true)):
			_register(id, cfg, model_script)
	if not _all().is_empty():
		get_tree().node_added.connect(_on_node_added)
		_loading = WorkerThreadPool.add_task(_load_ahead.bind(_all()), false, "StandardUmacedures models")
	print("%s %d character(s) ready" % [TAG, _all().size()])


func _all() -> Array:
	return _by_id.values()


## Loads every model while the menu is up, so nobody's first appearance stalls the game.
static func _load_ahead(characters: Array) -> void:
	for character: Dictionary in characters:
		character["model"].preload_all()


func _exit_tree() -> void:
	if _loading >= 0:
		WorkerThreadPool.wait_for_task_completion(_loading)
		_loading = -1


## Folder on disk. Files are read directly, because they aren't part of the game's package.
func _disk_dir() -> String:
	var folder := _mod_dir()
	var beside := OS.get_executable_path().get_base_dir().path_join(folder.trim_prefix("res://"))
	return beside if DirAccess.dir_exists_absolute(beside) else ProjectSettings.globalize_path(folder)


func _mod_dir() -> String:
	return (get_script() as Script).resource_path.get_base_dir()


func _register(id: String, cfg: ConfigFile, model_script: Script) -> void:
	var role := String(cfg.get_value(id, "role", ""))
	if role != "":
		_register_role(id, role, cfg, model_script)
		return
	var team: int = TEAMS.get(String(cfg.get_value(id, "team", "")).to_lower(), 0)
	var code := int(cfg.get_value(id, "code", 0))
	if team == 0:
		push_error("%s %s: team must be zelenomash or smog" % [TAG, id])
		return
	if code < 1 or code > CODES or _by_code.has(code):
		push_error("%s %s: code must be a number from 1 to %d that nobody else has: %d" % [TAG, id, CODES, code])
		return
	var character := _open(id, cfg, model_script)
	if character.is_empty():
		return
	character["team"] = team
	character["code"] = code
	character["uma"] = id.get_slice("_" + id.get_slice("_", id.get_slice_count("_") - 1), 0) # "narita_brian" of "narita_brian_casual"
	character["outfit"] = String(cfg.get_value(id, "outfit", "Outfit"))
	_by_code[code] = character


## The VIP and the hostage: whoever has that part in the round, whatever the game picked for them to wear.
func _register_role(id: String, role: String, cfg: ConfigFile, model_script: Script) -> void:
	if not role in ["vip", "hostage"] or _by_role.has(role):
		push_error("%s %s: role is unknown or already taken: %s" % [TAG, id, role])
		return
	var character := _open(id, cfg, model_script)
	if not character.is_empty():
		_by_role[role] = character


func _open(id: String, cfg: ConfigFile, model_script: Script) -> Dictionary:
	var model: RefCounted = model_script.new()
	if not model.open(id, _load_texture):
		push_error("%s %s: the model is missing or damaged" % [TAG, id])
		return {}
	_by_id[id] = {
		"id": id,
		"name": String(cfg.get_value(id, "name", id)),
		"middle_name": String(cfg.get_value(id, "middle_name")) if cfg.has_section_key(id, "middle_name") else null,
		"model": model,
		"materials": {},
		"mouth": _vector(model.header.get("mouth")),
		"cigarette_offset": cfg.get_value(id, "cigarette_offset", Vector3.ZERO),
		"phone": cfg.get_value(id, "phone", []),
		"rings": cfg.get_value(id, "rings", true),
	}
	return _by_id[id]


func _role_of(mgr: CosmeticLayerManager) -> String:
	if not is_instance_valid(mgr.human):
		return ""
	return "hostage" if mgr.human.get("is_hostage") == true else "vip" if mgr.human.get("is_vip") == true else ""


## Who someone is; empty for the game's own people.
func _character_for(mgr: CosmeticLayerManager) -> Dictionary:
	if not is_instance_valid(mgr.human):
		return {}
	var role := _role_of(mgr)
	if _by_role.has(role):
		return _by_role[role]
	if mgr.human.get("is_in_cosmetic_selector") == true:
		return _by_code.get(_picker.get_code(mgr.team), {}) if is_instance_valid(_picker) else {}
	# Looked up once, like the game does with the clothes: their entry is gone when they leave.
	if not mgr.has_meta(META_PICKED):
		mgr.set_meta(META_PICKED, _read_pick(mgr.human.id, mgr.team))
	return _by_code.get(mgr.get_meta(META_PICKED), {})


## The code of who this player picked for this team, or 0. The numbers come from other players, so nothing about them is certain.
func _read_pick(id: int, team: int) -> int:
	if Globals.get_player_by_id(id) == null or not team in TEAMS.values():
		return 0
	var outfit: Variant = Network.lobby_member_preferences.get(id, {}).get("pref_bandit" if team == 1 else "pref_police")
	return get_pick(outfit.get("pref_eye_colors"), team) if outfit is Dictionary else 0


## The code in an eye colour, or 0 if it has none or it is for someone who isn't on this team.
func get_pick(eye_colour: Variant, team: int) -> int:
	if not eye_colour is float or not is_finite(eye_colour) or eye_colour < 0.0 or eye_colour > 1.0 + EYE_STEP:
		return 0
	var code := roundi((eye_colour - snappedf(eye_colour, EYE_STEP)) / CODE_STEP)
	return code if _by_code.has(code) and _by_code[code]["team"] == team else 0


## The same eye colour, with this code in it. 0 takes the code out.
static func add_pick(eye_colour: float, code: int) -> float:
	return snappedf(eye_colour, EYE_STEP) + code * CODE_STEP


## Everyone you can pick for a team: uma -> her outfits, in the order of roster.cfg.
func get_umas(team: int) -> Dictionary:
	var umas := {}
	for character: Dictionary in _by_code.values():
		if character["team"] == team:
			umas.get_or_add(character["uma"], []).append(character)
	return umas


func get_character(code: int) -> Dictionary:
	return _by_code.get(code, {})


## Umamusume's own round portrait, or null.
func get_portrait(uma: String) -> Texture2D:
	if not _portraits.has(uma):
		var image := Image.new()
		var err := image.load_webp_from_buffer(FileAccess.get_file_as_bytes(_disk_dir().path_join("portraits").path_join(uma + ".webp")))
		if err == OK:
			image.generate_mipmaps()
		else:
			push_warning("%s no portrait for %s" % [TAG, uma])
		_portraits[uma] = ImageTexture.create_from_image(image) if err == OK else null
	return _portraits[uma]


static func _vector(numbers: Variant) -> Variant:
	return Vector3(numbers[0], numbers[1], numbers[2]) if numbers is Array and numbers.size() == 3 else null


func _on_node_added(node: Node) -> void:
	if node is CosmeticLayer:
		_handle_layer.call_deferred(node)
		_name_hostages()
	elif node is CustomizeTab:
		_add_picker.call_deferred(node)
	elif node is HostageWallet: # it is there before the outfit, and its papers keep the name they start with
		_name_hostages()
	elif node is WalletDocument:
		_correct_paper(node)
	elif node.name == &"effect_spawner" and node.has_signal(&"effect_spawned"):
		node.connect(&"effect_spawned", _on_effect_spawned)


func _add_picker(tab: Node) -> void:
	if is_instance_valid(_picker) or not is_instance_valid(tab) or not tab.is_inside_tree():
		return
	var menu := tab.get_parent().get_parent()
	_picker = _picker_script.new()
	_picker.preview = _preview_script.new()
	if not _picker.setup(menu, self):
		push_error("%s the Customize screen has changed, so nobody can be picked" % TAG)
		_picker.preview.free()
		_picker.free()
		return
	_picker.preview.setup(menu)
	menu.add_child(_picker.preview)


## The game picks a name for everyone who isn't a player from its lists, by their number. This puts the character's
## name in the places a hostage's number leads to, so it shows wherever the game uses it.
func _name_hostages() -> void:
	if not _by_role.has("hostage"):
		return
	for human: Human in Globals.get_all_humans():
		if human.is_hostage and not _named.has(human.id) and not Network.lobby_members.has(human.id):
			_named.append(human.id)
			human.tree_exited.connect(_forget_name.bind(human.id), CONNECT_ONE_SHOT)
			_write_names()


## Papers carry a Russian patronymic made up by the game. This writes the character's middle name instead, or nothing if that is empty.
func _correct_paper(paper: WalletDocument) -> void:
	var middle: Variant = _by_role.get("hostage", {}).get("middle_name")
	var wallet: Node = paper
	while wallet != null and not wallet is HostageWallet:
		wallet = wallet.get_parent()
	if middle == null or wallet == null:
		return
	for i in 30: # the wallet fills it in a moment later
		await get_tree().process_frame
		if not is_instance_valid(paper) or not is_instance_valid(wallet):
			return
		if paper.firstname != "":
			break
	if paper.firstname == "" or not _named.has(wallet.owner_id):
		return
	var first := paper.firstname
	var theirs := paper.patronym
	for label: Label in paper.find_children("*", "Label", true, false):
		if label.text == theirs.to_upper():
			label.text = middle.to_upper()
		elif label.text == "%s %s" % [first, theirs]: # business card
			label.text = ("%s %s" % [first, middle]).strip_edges()
		elif label.text == "%s %s." % [first.to_upper(), theirs.to_upper().left(1)]: # medical card
			label.text = first.to_upper() if middle == "" else "%s %s." % [first.to_upper(), middle.to_upper().left(1)]
	if paper.get("rand_top_patronym_top_label") is Label: # passport: lines without a caption, last name first
		var lines := [first, paper.surname, ""] if middle == "" else [first, middle, paper.surname]
		paper.rand_top_surname_top_label.text = lines[0].to_upper()
		paper.rand_top_name_top_label.text = lines[1].to_upper()
		paper.rand_top_patronym_top_label.text = lines[2].to_upper()


func _forget_name(id: int) -> void:
	_named.erase(id)
	_write_names()


func _write_names() -> void:
	var words: PackedStringArray = _by_role["hostage"]["name"].split(" ", false, 1)
	for lists: Array in [["firstnames", "lastnames"], ["alt_firstnames", "alt_lastnames"]]: # locals, foreigners
		for list: String in lists:
			if not _names.has(list):
				_names[list] = Globals.get(list).duplicate()
			Globals.get(list).assign(_names[list])
		for id in _named:
			var dice := RandomNumberGenerator.new()
			dice.seed = id
			for i in 2: # same order as Globals.get_displayname_by_id
				var list: Array = Globals.get(lists[i])
				list[dice.randi_range(0, list.size() - 1)] = words[i] if i < words.size() else ""


func _handle_layer(layer: CosmeticLayer) -> void:
	if not is_instance_valid(layer) or layer.is_queued_for_deletion():
		return
	var mgr := _find_manager(layer)
	if mgr == null:
		return
	if layer.type != CosmeticReference.TYPES.TOP:
		var worn := _worn_character(mgr)
		if not worn.is_empty():
			_apply_other(layer, worn)
		return

	var character := _character_for(mgr)
	if not character.is_empty():
		_apply_body(layer, character)
	for type in [CosmeticReference.TYPES.PANTS, CosmeticReference.TYPES.HEAD, CosmeticReference.TYPES.ACCESSORY]:
		for other: CosmeticLayer in mgr.get_layers_of_type(type):
			if character.is_empty():
				_restore_other(other)
			else:
				_apply_other(other, character)
	if character.is_empty():
		var rig := _find_rig(mgr)
		if rig != null:
			rig.queue_free()
			_unhide_proxy(mgr)


func _find_rig(mgr: CosmeticLayerManager) -> Skeleton3D:
	if not is_instance_valid(mgr.skeleton_manager) or not is_instance_valid(mgr.skeleton_manager.RE_skeleton):
		return null
	return mgr.skeleton_manager.RE_skeleton.get_node_or_null(RIG) as Skeleton3D


## Attaches a character mesh to the skeleton that has the character's own proportions.
func _use_rig(layer: CosmeticLayer, character: Dictionary) -> void:
	var mgr := _find_manager(layer)
	if mgr == null or not is_instance_valid(mgr.skeleton_manager) or not is_instance_valid(mgr.skeleton_manager.RE_skeleton):
		return
	var rig := _find_rig(mgr)
	if rig != null and rig.is_queued_for_deletion():
		rig.name = "StandardUmaceduresRigOld"
		rig = null
	if rig == null:
		rig = _rig_script.new()
		rig.name = RIG
		rig.sway_strength = sway
		rig.own_shadow = character_shadows
		rig.helmet_changed.connect(_on_helmet_changed.bind(rig))
		if drunk_look:
			rig.face_changed.connect(_show_face.bind(rig))
		mgr.skeleton_manager.RE_skeleton.add_child(rig)
		rig.add_to_group(RIG)
	if rig.get_meta(META_CHAR, "") != character["id"]:
		rig.set_meta(META_CHAR, character["id"])
		rig.meshes.clear()
		rig.phone = character["phone"]
		rig.follow(mgr.skeleton_manager.RE_skeleton, character["model"], mgr.human, _sway_script)
	rig.meshes = rig.meshes.filter(func(m: Variant) -> bool: return is_instance_valid(m) and m != layer.mesh_instance)
	rig.add_mesh(layer.mesh_instance)
	# The game moves the mesh to be a child of its skeleton, next to the rig. The path is right from then on.
	layer.mesh_instance.skeleton = NodePath("../" + RIG)
	_show_accessories(layer.mesh_instance, character, rig.has_helmet())


func _on_helmet_changed(worn: bool, rig: Skeleton3D) -> void:
	for mesh: Variant in rig.meshes: # may have been deleted since
		if is_instance_valid(mesh):
			_show_accessories(mesh, _by_id[rig.get_meta(META_CHAR)], worn)
	if not worn and hide_helmet and accessories_show_helmet:
		_throw_accessories(rig)


## The game uses the same flying helmet again later, perhaps for someone without a character.
func _on_effect_spawned(effect: Node3D, _id := "") -> void: # the game leaves the second one out
	if effect.get("id") == "debris_eye":
		_hide_eye(effect)
	if effect.get("id") != "helmet_gib":
		return
	var old := effect.get_node_or_null("rigidbody/" + LOOSE)
	if old != null:
		old.free()
	_helmets.append(effect)
	await get_tree().create_timer(0.5).timeout
	_helmets.erase(effect)


## The game throws two eyes when it takes a head off, and these heads stay on. It shows the eye again by itself when it
## uses it for someone else.
func _hide_eye(eye: Node3D) -> void:
	for rig: Skeleton3D in get_tree().get_nodes_in_group(RIG):
		var head := rig.global_transform * rig.get_bone_global_pose(rig.find_bone("head"))
		if head.origin.distance_to(eye.global_position) < 0.6:
			eye.visible = false


## Draws the character's hair accessories on the helmet the game sends flying, instead of the helmet. Only the picture
## changes: the body that flies, its shape and its weight stay the game's own.
func _throw_accessories(rig: Skeleton3D) -> void:
	var head := rig.global_transform * rig.get_bone_global_pose(rig.find_bone("head"))
	var helmet: Node3D
	for other: Variant in _helmets:
		if is_instance_valid(other) and other.rigidbody.global_position.distance_to(head.origin) < 1.0:
			if helmet == null or other.rigidbody.global_position.distance_to(head.origin) < helmet.rigidbody.global_position.distance_to(head.origin):
				helmet = other
	if helmet == null:
		return
	var character: Dictionary = _by_id[rig.get_meta(META_CHAR)]
	var mesh: ArrayMesh = character["model"].get_mesh("uma_accessories")
	if mesh == null:
		return
	_helmets.erase(helmet)
	for part in helmet.rigidbody.get_children():
		if part is MeshInstance3D:
			part.visible = false
	var loose := MeshInstance3D.new()
	loose.name = LOOSE
	loose.mesh = mesh
	loose.gi_mode = GeometryInstance3D.GI_MODE_DYNAMIC
	for i in mesh.get_surface_count():
		loose.set_surface_override_material(i, _get_material(mesh.surface_get_name(i), character))
	helmet.rigidbody.add_child(loose)
	# Exactly where they were on the head. The mesh is made for the resting head, so take that away first.
	loose.global_transform = head * character["model"].get_rest("head").affine_inverse()


## Swaps the face for the drinking or drunk one and back. Those hang on the head like the hair does, which stays as it is.
func _show_face(rig: Skeleton3D) -> void:
	var wanted := "uma_drink" if rig.is_drinking else "uma_drunk" if rig.is_drunk else ""
	var character: Dictionary = _by_id[rig.get_meta(META_CHAR)]
	if wanted != "" and character["model"].get_mesh(wanted) == null:
		return
	var normal: ArrayMesh = character["model"].get_mesh("uma_head")
	for head: Variant in rig.meshes.duplicate():
		if not is_instance_valid(head) or head.mesh != normal:
			continue
		for slot: String in BEER_FACES:
			var face := head.get_node_or_null(NodePath(BEER_FACES[slot])) as MeshInstance3D
			if face == null and slot == wanted:
				face = MeshInstance3D.new()
				face.name = BEER_FACES[slot]
				face.mesh = character["model"].get_mesh(slot)
				face.skin = head.skin
				face.skeleton = NodePath("../../" + RIG)
				head.add_child(face)
				rig.add_mesh(face)
				rig.match_hair()
			if face == null:
				continue
			face.visible = slot == wanted
			for i in face.mesh.get_surface_count() if slot == wanted else 0:
				var part: String = face.mesh.surface_get_name(i)
				face.set_surface_override_material(i, _invisible if part == CHEEK and not rig.is_drunk else _get_material(part, character))
		for i in normal.get_surface_count():
			var surface := normal.surface_get_name(i)
			if not surface.contains("hair"):
				head.set_surface_override_material(i, _invisible if wanted != "" else _get_material(surface, character))


## SMOG's helmets don't fit these heads, so hair accessories stand in: on with the helmet, off once it is shot away.
func _show_accessories(mesh: MeshInstance3D, character: Dictionary, worn: bool) -> void:
	if not accessories_show_helmet or mesh.mesh == null:
		worn = true
	for i in mesh.mesh.get_surface_count():
		var surface := (mesh.mesh as ArrayMesh).surface_get_name(i)
		if surface.begins_with("accessory:") or surface.begins_with("bare:"):
			var visible_now := worn == surface.begins_with("accessory:")
			mesh.set_surface_override_material(i, _get_material(surface, character) if visible_now else _invisible)


func _worn_character(mgr: CosmeticLayerManager) -> Dictionary:
	for layer: CosmeticLayer in mgr.get_layers_of_type(CosmeticReference.TYPES.TOP):
		if not layer.is_queued_for_deletion():
			return _character_for(mgr)
	return {}


func _apply_other(layer: CosmeticLayer, character: Dictionary) -> void:
	if not is_instance_valid(layer) or layer.is_queued_for_deletion():
		return
	match layer.type:
		CosmeticReference.TYPES.PANTS:
			_hide(layer.mesh_instance)
		CosmeticReference.TYPES.HEAD:
			_apply_head(layer, character)
			if _by_role.get("hostage") == character and is_instance_valid(layer.mesh_instance):
				layer.mesh_instance.visible = true # the game hides it, because of the sack
		CosmeticReference.TYPES.ACCESSORY:
			if layer.cosmetic_reference == CosmeticLayerManager.SACK:
				_hide(layer.mesh_instance)
			elif layer.cosmetic_reference == CIGARETTE_REF and show_cigarette and character["mouth"] is Vector3:
				_place_cigarette(layer, character)
			elif layer.cosmetic_reference == RINGS_REF and character["rings"]:
				_place_rings(layer, character)
			elif layer.cosmetic_reference.resource_path.contains("gasmask"):
				_place_gasmask(layer)
			elif hide_helmet:
				_hide(layer.mesh_instance)
				_hide(layer.gib_mesh)
				_hide(_find_smoke(layer))


func _restore_other(layer: CosmeticLayer) -> void:
	if not is_instance_valid(layer) or layer.is_queued_for_deletion():
		return
	match layer.type:
		CosmeticReference.TYPES.PANTS:
			_unhide(layer.mesh_instance)
		CosmeticReference.TYPES.HEAD:
			_restore_head(layer)
		CosmeticReference.TYPES.ACCESSORY:
			_unhide(layer.mesh_instance)
			_unhide(layer.gib_mesh)
			_unhide(_find_smoke(layer))
			_restore_cigarette(layer)
			if layer.has_meta(META_MESH):
				var vanilla: Array = layer.get_meta(META_MESH)
				layer.remove_meta(META_MESH)
				layer.mesh_instance.mesh = vanilla[0]
				layer.mesh_instance.skin = vanilla[1]
				layer.mesh_instance.skeleton = vanilla[2]


func _find_smoke(layer: CosmeticLayer) -> GPUParticles3D:
	if layer.cosmetic_reference != CIGARETTE_REF or not is_instance_valid(layer.jaw_bone):
		return null
	var found: Array = layer.jaw_bone.find_children("*", "GPUParticles3D", true, false)
	return null if found.is_empty() else found[0]


## Moves the cigarette and its smoke from the vanilla mouth to this character's mouth.
func _place_cigarette(layer: CosmeticLayer, character: Dictionary) -> void:
	var mi: MeshInstance3D = layer.mesh_instance
	if mi == null or mi.skin == null:
		return
	var smoke := _find_smoke(layer)
	_unhide(mi)
	_unhide(smoke)
	if not layer.has_meta(META_CIGARETTE):
		layer.set_meta(META_CIGARETTE, [mi.skin, smoke.transform if smoke != null else Transform3D.IDENTITY])
	var saved: Array = layer.get_meta(META_CIGARETTE)
	var vanilla: Skin = saved[0]
	var head := -1
	var jaw := -1
	for i in vanilla.get_bind_count():
		if vanilla.get_bind_name(i) == &"head":
			head = i
		elif vanilla.get_bind_name(i) == &"jaw":
			jaw = i
	if head < 0:
		push_warning("%s cigarette has no head bone; left where it was" % TAG)
		return
	var mouth: Vector3 = character["mouth"]
	var nudge: Vector3 = character["cigarette_offset"]
	var offset: Vector3 = mouth + nudge - CIGARETTE_END
	# These mouths barely open, so every part follows the head instead of the talking jaw.
	var pose: Transform3D = vanilla.get_bind_pose(head) * Transform3D(Basis.IDENTITY, offset)
	var skin := Skin.new()
	for i in vanilla.get_bind_count():
		skin.add_named_bind("head", pose)
	mi.skin = skin
	if smoke != null and jaw >= 0:
		var original: Transform3D = saved[1]
		smoke.transform = Transform3D(original.basis, original.origin + vanilla.get_bind_pose(jaw).basis * offset)
	print("%s %s cigarette placed" % [TAG, character["id"]])


## Makes the gas mask big enough for these heads, so you can still see who is wearing one.
func _place_gasmask(layer: CosmeticLayer) -> void:
	var mi: MeshInstance3D = layer.mesh_instance
	if mi == null or mi.skin == null:
		return
	if not layer.has_meta(META_CIGARETTE):
		layer.set_meta(META_CIGARETTE, [mi.skin, Transform3D.IDENTITY])
	var vanilla: Skin = layer.get_meta(META_CIGARETTE)[0]
	for i in vanilla.get_bind_count():
		if vanilla.get_bind_name(i) == &"head":
			var pose := Transform3D(Basis.from_scale(Vector3.ONE * GASMASK_SIZE), GASMASK_SHIFT) * vanilla.get_bind_pose(i)
			var skin := Skin.new()
			for k in vanilla.get_bind_count():
				skin.add_named_bind("head", pose)
			mi.skin = skin
			return


## Puts the game's rings on this character's fingers.
func _place_rings(layer: CosmeticLayer, character: Dictionary) -> void:
	var mi: MeshInstance3D = layer.mesh_instance
	if mi == null or mi.skin == null:
		return
	_unhide(mi) # the one before may have had no hands
	if not layer.has_meta(META_MESH):
		layer.set_meta(META_MESH, [mi.mesh, mi.skin, mi.skeleton])
	var vanilla: Array = layer.get_meta(META_MESH)
	if _rings == null:
		_rings = _fit_rings(vanilla[0], vanilla[1])
	mi.mesh = _rings
	mi.skin = Skin.new()
	for side: String in ["L", "R"]:
		# Some models have their wrist further up the arm than others, but the same fist.
		var hand: Transform3D = character["model"].get_rest("hand_" + side)
		var elbow: Vector3 = character["model"].get_rest("forearm_" + side).origin
		var arm := hand.origin - elbow
		var over: float = elbow.distance_to(character["model"].get_rest("upper_arm_" + side).origin) * 0.7765 - arm.length()
		mi.skin.add_named_bind("hand." + side, Transform3D(Basis.IDENTITY, hand.basis.inverse() * arm.normalized() * over))
	_use_rig(layer, character)


func _fit_rings(mesh: ArrayMesh, skin: Skin) -> ArrayMesh:
	var out := ArrayMesh.new()
	for s in mesh.get_surface_count():
		var arrays := mesh.surface_get_arrays(s)
		var at: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var normals: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
		var bones: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
		var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
		var each := bones.size() / at.size()
		for i in at.size():
			var bind := bones[i * each] # each ring belongs to one hand as a whole
			var right := skin.get_bind_name(bind) == &"hand.R"
			var in_hand := skin.get_bind_pose(bind)
			at[i] = in_hand * at[i]
			var fit := RINGS[2 if right else 0 if RING_BORDER.is_point_over(at[i]) else 1] # plain, stone, stone
			at[i] = fit * at[i]
			normals[i] = (fit.basis.inverse().transposed() * (in_hand.basis * normals[i])).normalized()
			for k in each:
				bones[i * each + k] = int(right)
				weights[i * each + k] = float(k == 0)
		arrays[Mesh.ARRAY_VERTEX] = at
		arrays[Mesh.ARRAY_NORMAL] = normals
		arrays[Mesh.ARRAY_BONES] = bones
		arrays[Mesh.ARRAY_WEIGHTS] = weights
		arrays[Mesh.ARRAY_TANGENT] = null
		out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		out.surface_set_name(s, mesh.surface_get_name(s))
		out.surface_set_material(s, mesh.surface_get_material(s))
	return out


func _restore_cigarette(layer: CosmeticLayer) -> void:
	if not layer.has_meta(META_CIGARETTE):
		return
	var saved: Array = layer.get_meta(META_CIGARETTE)
	layer.remove_meta(META_CIGARETTE)
	if is_instance_valid(layer.mesh_instance):
		layer.mesh_instance.skin = saved[0]
	var smoke := _find_smoke(layer)
	if smoke != null:
		smoke.transform = saved[1]


func _apply_body(layer: CosmeticLayer, character: Dictionary) -> void:
	if layer.mesh_instance == null or layer.skeleton == null:
		return
	if not _set_mesh(layer, "uma_body", character):
		return
	_use_rig(layer, character)
	print("%s %s body applied" % [TAG, character["id"]])
	if hide_radio:
		_hide_radio(layer)
		# CosmeticLayer._ready() can reparent the radio, so sweep again two frames later.
		await get_tree().process_frame
		await get_tree().process_frame
		if is_instance_valid(layer) and not layer.is_queued_for_deletion():
			_hide_radio(layer)


func _apply_head(layer: CosmeticLayer, character: Dictionary) -> void:
	var mi: MeshInstance3D = layer.mesh_instance
	if mi == null or layer.skeleton == null or not layer.cosmetic_reference in [CosmeticLayerManager.HEAD, CosmeticLayerManager.HEAD_VIP]:
		return
	if layer.get_meta(META_CHAR, "") == character["id"]:
		return
	# Back up the vanilla head once only, so character-to-character swaps never save a modded head.
	var vanilla: Array = layer.get_meta(META_MESH, [mi.mesh, mi.skin, mi.skeleton])
	if not _set_mesh(layer, "uma_head", character):
		return
	layer.set_meta(META_MESH, vanilla)
	layer.set_meta(META_CHAR, character["id"])
	_use_rig(layer, character)
	_add_hair(layer, character)
	var rig := _find_rig(_find_manager(layer))
	if drunk_look and rig != null and (rig.is_drunk or rig.is_drinking):
		_show_face(rig)
	print("%s %s head applied" % [TAG, character["id"]])


## Hair hangs on the head as a part of its own, so it hides, moves and disappears together with it.
func _add_hair(layer: CosmeticLayer, character: Dictionary) -> void:
	_remove_hair(layer)
	var mesh: ArrayMesh = character["model"].get_mesh("uma_hair")
	var rig := _find_rig(_find_manager(layer))
	if mesh == null or rig == null:
		return
	var hair := MeshInstance3D.new()
	hair.name = HAIR
	hair.mesh = mesh
	hair.skin = layer.mesh_instance.skin
	hair.skeleton = NodePath("../../" + RIG)
	for i in mesh.get_surface_count():
		hair.set_surface_override_material(i, _get_material(mesh.surface_get_name(i), character))
	layer.mesh_instance.add_child(hair)
	rig.add_mesh(hair)
	rig.match_hair()
	_show_accessories(hair, character, rig.has_helmet())
	# The game may still be setting up the head, so copy its settings again two frames later.
	await get_tree().process_frame
	await get_tree().process_frame
	if is_instance_valid(rig):
		rig.match_hair()


func _remove_hair(layer: CosmeticLayer) -> void:
	for part: String in [HAIR] + BEER_FACES.values():
		var node := layer.mesh_instance.get_node_or_null(part)
		if node != null:
			layer.mesh_instance.remove_child(node)
			node.queue_free()


func _restore_head(layer: CosmeticLayer) -> void:
	if layer.mesh_instance == null or not layer.has_meta(META_MESH):
		return
	var vanilla: Array = layer.get_meta(META_MESH)
	layer.remove_meta(META_MESH)
	layer.remove_meta(META_CHAR)
	_remove_hair(layer)
	_clear_overrides(layer.mesh_instance)
	layer.mesh_instance.mesh = vanilla[0]
	layer.mesh_instance.skin = vanilla[1]
	layer.mesh_instance.skeleton = vanilla[2]
	layer.update_materials()


func _set_mesh(layer: CosmeticLayer, slot: String, character: Dictionary) -> bool:
	var mesh: ArrayMesh = character["model"].get_mesh(slot)
	if mesh == null:
		return false
	var mi: MeshInstance3D = layer.mesh_instance
	_clear_overrides(mi)
	mi.material_override = null
	mi.mesh = mesh
	mi.skin = character["model"].get_skin(layer.skeleton)
	for i in mi.mesh.get_surface_count():
		mi.set_surface_override_material(i, _get_material((mi.mesh as ArrayMesh).surface_get_name(i), character))
	return true


func _clear_overrides(mi: MeshInstance3D) -> void:
	for i in mi.get_surface_override_material_count():
		mi.set_surface_override_material(i, null)


func _hide(node: Node3D) -> void:
	if not is_instance_valid(node):
		return
	var g := node as GeometryInstance3D
	if not node.has_meta(META_VIS):
		node.set_meta(META_VIS, [node.visible, g.transparency, g.cast_shadow] if g != null else [node.visible])
	node.visible = false
	if g != null:
		g.transparency = 1.0
		g.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


func _unhide(node: Node3D) -> void:
	if not is_instance_valid(node) or not node.has_meta(META_VIS):
		return
	var saved: Array = node.get_meta(META_VIS)
	node.remove_meta(META_VIS)
	node.visible = saved[0]
	if node is GeometryInstance3D:
		var g := node as GeometryInstance3D
		g.transparency = saved[1]
		g.cast_shadow = saved[2]


func _hide_radio(layer: CosmeticLayer) -> void:
	var found: Array = layer.find_children("*radio*", "Node3D", true, false)
	# SMOG's point hangs off the radio mesh. Zelenomash's hangs off a plain bone target, which must stay visible.
	if is_instance_valid(layer.radio_holster_point) and layer.radio_holster_point.get_parent() is GeometryInstance3D:
		found.append(layer.radio_holster_point.get_parent())
	for modifier in layer.modifiers:
		if is_instance_valid(modifier):
			found.append_array(modifier.find_children("*radio*", "Node3D", true, false))
			if String(modifier.name).to_lower().contains("radio"):
				found.append(modifier)
	for node in found:
		# Markers are inventory attachment points and must keep working.
		if node is Node3D and not node is Marker3D:
			_hide(node)


func _unhide_proxy(mgr: CosmeticLayerManager) -> void:
	var proxy := mgr.skeleton_manager.RE_skeleton.get_node_or_null("head_balaclava_flex") as Node3D
	if proxy != null:
		proxy.visible = true


func _find_manager(node: Node) -> CosmeticLayerManager:
	var cur := node.get_parent()
	while cur != null and not (cur is CosmeticLayerManager):
		cur = cur.get_parent()
	return cur as CosmeticLayerManager


## One for all characters, so the graphics card has to prepare it only once.
func _get_shader(code: String) -> Shader:
	if not _shaders.has(code):
		_shaders[code] = Shader.new()
		_shaders[code].code = code
	return _shaders[code]


func _get_material(surface: String, character: Dictionary) -> Material:
	var materials: Dictionary = character["materials"]
	if materials.has(surface):
		return materials[surface]
	if surface == CHEEK:
		var red := ShaderMaterial.new()
		red.shader = _get_shader(CHEEK_CODE)
		red.set_shader_parameter(&"picture", character["model"].textures.get(surface))
		red.set_shader_parameter(&"layers", character["model"].header.get("blush", 3.0))
		red.render_priority = -2 # before the eyes and tinted glasses
		materials[surface] = red
		return red
	if surface == SPIRAL:
		var spin := ShaderMaterial.new()
		spin.shader = _get_shader(SPIRAL_CODE)
		spin.set_shader_parameter(&"picture", character["model"].textures.get(surface))
		var tint := Color(albedo_tint, albedo_tint, albedo_tint).srgb_to_linear()
		spin.set_shader_parameter(&"tint", Vector3(tint.r, tint.g, tint.b))
		spin.render_priority = -1 # before tinted glasses, which are in front of it
		materials[surface] = spin
		return spin
	var m := StandardMaterial3D.new()
	m.albedo_texture = character["model"].textures.get(surface)
	if m.albedo_texture == null:
		push_warning("%s %s: no texture for '%s'" % [TAG, character["id"], surface])
	m.albedo_color = Color(albedo_tint, albedo_tint, albedo_tint)
	if surface == SQUEEZE:
		m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		m.render_priority = -1 # before tinted glasses, which are in front of it
	if surface.contains("_Alpha"): # tinted glass
		m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		m.albedo_color.a = 1.0 if surface.trim_prefix("accessory:") in character["model"].header.get("cut", []) else 0.7 # its picture knows better
	elif surface.trim_prefix("accessory:") in character["model"].header.get("cut", []): # holes in lace, chains and hems
		m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
	m.roughness = 0.9
	m.specular_mode = BaseMaterial3D.SPECULAR_DISABLED
	m.cull_mode = BaseMaterial3D.CULL_BACK if surface.contains("face") or surface.contains("eye") else BaseMaterial3D.CULL_DISABLED
	m.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS if texture_filter == "linear_mipmap" else BaseMaterial3D.TEXTURE_FILTER_NEAREST_WITH_MIPMAPS
	if unshaded:
		m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	elif backlight > 0.0:
		m.backlight_enabled = true
		m.backlight = Color(backlight, backlight, backlight)
	materials[surface] = m
	return m


func _load_texture(picture: String) -> Texture2D:
	return _textures.load_texture(picture)
