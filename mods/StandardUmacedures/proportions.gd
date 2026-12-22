extends Skeleton3D
## A skeleton with the character's own proportions that follows the game's skeleton every frame.
## The head and any hand holding something stay exactly where the game puts them. The torso and legs hang from the
## head, and feet stay on the ground. Arms and legs only stretch when they couldn't reach otherwise.
## Bones have no parents here, so each pose is simply the bone's place in skeleton space.

const HEAD_SETTINGS: Array[StringName] = [&"layers", &"cast_shadow", &"transparency", &"gi_mode", &"custom_aabb", &"extra_cull_margin", &"sorting_offset"]
const TORSO: Array[String] = ["hips", "tummy", "midsection", "shoulders", "head"]
const GAME_ANKLE := 0.0411 # height of the game's foot bone; characters' ankles sit higher
const SHOULDER_REACH := 0.04 # metres a shoulder moves towards something out of reach before the arm stretches
const SHOULDER_BACK := 0.05 # metres a shoulder eases back when a gun is held close, so the wrist folds less
const CLOSE := 0.29         # hand distance at which that starts
const ELBOW_DROP := 0.9     # how much elbows sink while holding something; 0 = straight out as the game does
const TWISTS := {           # extra bone -> [bone it belongs to, share of the roll]
	"upper_arm_twist_0": ["upper_arm", -1.0], "upper_arm_twist_1": ["upper_arm", -0.5],
	"forearm_twist_1": ["forearm", 0.333], "forearm_twist_2": ["forearm", 0.667], "forearm_twist_3": ["forearm", 1.0],
}
const STUMP := 0.8
const STUMP_UNDER_SKIRT := 0.5
const JUMP := 1.5 # metres in one frame
const NEAR := 25.0 # metres from the camera up to which hair and clothes swing and the character casts its own shadow
const HANGING := Vector2(0.70, 0.88) # how straight down an empty arm points: reach exactly .. relax fully

const GRIP := 0.7765 # the game's hand is this far down the forearm, in upper arms, for the fist to be around what it holds
const DRUNK := Vector2(0.4, 0.5) # sober again below the first, drunk from the second; the game's own staggering starts there too

const EARPIECE := Vector3(-0.019, 0.108, 0.0) # on the phone's own model, in the middle of the side that faces the head
const RAISED := Vector2(0.10, 0.34) # metres between the game's phone and the ear: fully at the ear .. not at all

signal helmet_changed(worn: bool)
signal face_changed # is_drunk or is_drinking

var sway_strength := 1.0 # 0 = nothing swings
var own_shadow := true
var phone: Array = [] # on the head: where the earpiece goes, and where the phone's other end points. Empty = as the game has it
var meshes: Array[MeshInstance3D] = [] # body, head and hair, for shadows and talking
var is_drunk := false # on beer
var is_drinking := false # beer is running down their throat right now

var _sip := 0.0 # seconds until a pause counts as having stopped drinking
var _beer := 0.0 # what the game calls dizziness, but only from beer; a whole bottle is 2

var _model: RefCounted
var _seen := {} # bone -> where the game last had it
var _sway: Skeleton3D # sway.gd
var _frame := 0
var _near := false
var _skirt := false
var _last := Vector3.ZERO
var _ticks := 0
var _helmet := true
var _talk := 0.0
var _severed := {} # severing group -> true once its look is dealt with
var _proxy: GeometryInstance3D # the game's invisible body that casts everyone's shadow

var _called: Node3D # the phone whose picture is moved to the ear
var _source: Skeleton3D
var _human: Node
var _index := {} # bone (with "_") -> index, the same in both skeletons
var _rest := {}  # bone -> resting place of this character's joint
var _extra := {} # twist bone -> index in this skeleton
var _roll := {}  # last roll angles, so they never jump between +180 and -180 degrees
var _grip := {"L": 0.0, "R": 0.0} # 1 = holding something
var _reach := {"L": 1.0, "R": 1.0} # 1 = hand exactly on the game's hand, 0 = arm relaxed at its own length
var _drunk := 0.0 # 1 = head lolls and lips mumble; fades when they pass out
var _fresh := true # until the first complete pose: arms go straight to how they should be instead of easing there


func follow(source: Skeleton3D, model: RefCounted, human: Node, sway_script: Script) -> void:
	_source = source
	_model = model
	_human = human
	_index.clear()
	_rest.clear()
	_extra.clear()
	_roll.clear()
	_severed.clear()
	if _sway != null:
		_sway.free()
		_sway = null
	clear_bones()
	for i in source.get_bone_count():
		add_bone(source.get_bone_name(i))
		_index[_norm(source.get_bone_name(i))] = i
	for bone: Dictionary in model.header["bones"]:
		var bone_name: String = bone["name"]
		_rest[bone_name] = model.rest_of(bone)
		if not _index.has(bone_name) and not bone_name.begins_with("sway_"):
			_extra[bone_name] = add_bone(bone_name)
	_sway = sway_script.new()
	_sway.strength = sway_strength
	add_child(_sway)
	_sway.setup(self, model.header, _rest, _index.merged(_extra))
	_skirt = model.header["sway"].any(func(chain: Dictionary) -> bool: return chain["kind"] == "skirt")
	_near = false
	_ticks = 0 # so that _tick looks at the distance right away
	_sway.active = false
	_proxy = source.get_node_or_null("head_balaclava_flex") as GeometryInstance3D
	# The real head has the same name. Never hide that one.
	if _proxy != null and _proxy.cast_shadow != GeometryInstance3D.SHADOW_CASTING_SETTING_SHADOWS_ONLY:
		_proxy = null
	if not source.skeleton_updated.is_connected(_on_source_updated):
		source.skeleton_updated.connect(_on_source_updated)
	_update()


func _ready() -> void:
	get_tree().process_frame.connect(_count_beer)


## The game pauses everything on a player who is off screen, so this goes by the clock of the game itself.
func _count_beer() -> void:
	if not is_inside_tree() or not is_instance_valid(_human):
		return
	var delta := get_process_delta_time()
	if _human.get("alive") == false:
		if is_drinking:
			is_drinking = false
			face_changed.emit()
		return
	_sip = maxf(_sip - delta, 0.0)
	# The game only tells the drinker how drunk they are. Everyone sees the bottle though, so this counts along.
	for side: String in ["L", "R"]:
		var arm: Variant = _human.get("arm%s_manager" % side)
		var item: Variant = arm.get("attached_item") if is_instance_valid(arm) else null
		if is_instance_valid(item) and item is Beer and item.opened and item.active and item.contents > 0.0:
			var tilt: float = item.end.global_position.y - item.tip.global_position.y
			if tilt > 0.04:
				_beer += delta * tilt
				_sip = 0.15
	_beer = maxf(_beer - delta * (0.01 if _beer > 1.0 else 0.015), 0.0)
	var drunk := _beer >= (DRUNK.x if is_drunk else DRUNK.y)
	if drunk != is_drunk or (_sip > 0.0) != is_drinking:
		is_drunk = drunk
		is_drinking = _sip > 0.0
		face_changed.emit()


## Only now do the bones have their final places: hands and feet are put where they belong during the update, and
## taken out again after it. So these are kept for when an outfit changes in between.
func _on_source_updated() -> void:
	for bone: String in _index:
		_seen[bone] = _source.get_bone_global_pose(_index[bone])
	_update()
	_fresh = false


func has_seen_pose() -> bool:
	return not _seen.is_empty()


func _update() -> void:
	if not is_instance_valid(_source):
		return
	var game := _seen.duplicate()
	if game.is_empty():
		for bone: String in _index:
			game[bone] = _source.get_bone_global_pose(_index[bone])
	# These heads stay on: the game removes one by shrinking its bone, so undo that.
	if absf(game["head"].basis.determinant()) < 0.1:
		game["head"].basis = game["head"].basis.orthonormalized()
	var tipsy: bool = is_drunk or _model.header.get("drunk") == true
	if tipsy or _drunk > 0.0:
		_loll(game, tipsy)
	if not phone.is_empty():
		_hold_phone(game)
	var out := game.duplicate()

	var at := {"hips": Vector3.ZERO}
	for i in range(1, TORSO.size()):
		at[TORSO[i]] = at[TORSO[i - 1]] + _carry(game, TORSO[i - 1], TORSO[i])
	var shift: Vector3 = game["head"].origin - at["head"]
	for bone in TORSO:
		at[bone] += shift
		out[bone] = Transform3D(game[bone].basis, at[bone])

	for side: String in ["L", "R"]:
		_pose_leg(game, out, side)
		_pose_arm(game, out, side)
	for bone: String in out:
		set_bone_pose(_index[bone], out[bone])
	for side: String in ["L", "R"]:
		var rolls := {
			"upper_arm": _get_roll(out, "shoulders", "upper_arm_" + side, "upper_arm_" + side, "forearm_" + side),
			"forearm": _get_roll(out, "forearm_" + side, "hand_" + side, "forearm_" + side, "hand_" + side),
		}
		for step: String in TWISTS:
			var bone := step + "_" + side
			if _extra.has(bone):
				var base: String = TWISTS[step][0]
				out[bone] = _rolled(out, base + "_" + side, rolls[base] * float(TWISTS[step][1]))
				set_bone_pose(_extra[bone], out[bone])
	_tick(game, out)
	var frame := Engine.get_process_frames()
	_sway.follow(out, global_transform, get_process_delta_time() * clampi(frame - _frame, 0, 6))
	_frame = frame


## Someone drunk can't hold their head still. It only turns on the neck, so it stays where the game has it.
func _loll(game: Dictionary, tipsy: bool) -> void:
	var awake: bool = tipsy and is_instance_valid(_human) and _human.get("alive") != false and _human.get("is_ragdoll") != true
	_drunk = move_toward(_drunk, 1.0 if awake else 0.0, get_process_delta_time())
	var t := Time.get_ticks_msec() * 0.001
	var aside := 0.17 * sin(t * 1.15) + 0.05 * sin(t * 2.9 + 1.0)
	var down := 0.09 + 0.10 * sin(t * 0.8 + 0.6)
	var around := 0.10 * sin(t * 0.55)
	var body := _turn(game, "shoulders").orthonormalized()
	var turn := Basis(Vector3.UP, around * _drunk) * Basis(Vector3.BACK, aside * _drunk) * Basis(Vector3.RIGHT, down * _drunk)
	game["head"].basis = body * turn * body.inverse() * game["head"].basis


## The game holds the phone to its own man's cheek. This moves what you see of it, and the hand around it, to the ear of
## this character. The game only tells the caller about the call, so it goes by how close to the head the phone is.
func _hold_phone(game: Dictionary) -> void:
	var item: Node3D = null
	var side := ""
	for s: String in ["L", "R"]:
		var arm: Variant = _human.get("arm%s_manager" % s) if is_instance_valid(_human) else null
		var held: Variant = arm.get("attached_item") if is_instance_valid(arm) else null
		if is_instance_valid(held) and held is VipPhone:
			item = held
			side = s
	if item != _called:
		_put_phone_back()
	if item == null:
		return
	var picture: Node3D = item.vip_phone
	if not picture.has_meta(&"uma_rest"):
		picture.set_meta(&"uma_rest", picture.transform)
	var rest: Transform3D = picture.get_meta(&"uma_rest")
	# In the left hand the game shows it mirrored.
	var mirror := Basis.from_scale(Vector3(-1.0 if side == "L" else 1.0, 1.0, 1.0))
	rest = Transform3D(Basis(rest.basis.y.cross(rest.basis.z), rest.basis.y, rest.basis.z).orthonormalized() * mirror, Vector3(0.04 if side == "L" else -0.04, rest.origin.y, rest.origin.z))
	picture.set_meta(&"uma_rest", rest)
	var head := _source.global_transform * Transform3D((game["head"].basis as Basis).orthonormalized(), game["head"].origin)
	var now := head.affine_inverse() * item.global_transform * rest
	var up: Vector3 = (phone[0] - phone[1]).normalized()
	var out := (Vector3.LEFT - up * Vector3.LEFT.dot(up)).normalized()
	var turn := Basis(out, up, out.cross(up))
	var wanted := Transform3D(mirror) * Transform3D(turn, phone[0] - turn * EARPIECE)
	var near := 1.0 - smoothstep(RAISED.x, RAISED.y, (now * EARPIECE).distance_to(wanted * EARPIECE))
	if near <= 0.0:
		_put_phone_back()
		return
	var move := Transform3D.IDENTITY.interpolate_with(wanted * now.affine_inverse(), near)
	var hand := "hand_" + side
	var there := _source.global_transform.affine_inverse() * head
	game[hand] = there * move * there.affine_inverse() * game[hand]
	_called = item
	picture.global_transform = head * move * now


func _put_phone_back() -> void:
	if is_instance_valid(_called) and is_instance_valid(_called.vip_phone):
		_called.vip_phone.transform = _called.vip_phone.get_meta(&"uma_rest")
	_called = null


func _exit_tree() -> void:
	_put_phone_back()


## Everything that isn't posing: swinging and shadows by distance, talking, the helmet and severed limbs.
func _tick(game: Dictionary, out: Dictionary) -> void:
	_ticks += 1
	# A respawn or teleport is no reason for hair to stream across the room.
	var place: Vector3 = global_transform * (out["hips"] as Transform3D).origin
	if _near and place.distance_to(_last) > JUMP:
		_sway.start_over()
	_last = place
	if _ticks % 10 == 1:
		var camera := get_viewport().get_camera_3d() if is_inside_tree() else null
		var near := camera != null and camera.global_position.distance_to(place) < NEAR
		if near != _near:
			_near = near
			_sway.active = near and sway_strength > 0.0
		_update_shadow()
	if not is_instance_valid(_human):
		return
	var helmet: bool = _human.get("team") != 2 or _human.get("has_helmet") != false or _human.get("is_in_cosmetic_selector") == true
	if helmet != _helmet:
		_helmet = helmet
		helmet_changed.emit(helmet)
	if _near:
		_clear_blinks()
	var amp: Variant = _human.get("voice_amp")
	var talk := clampf(float(amp) * 4.0, 0.0, 1.0) if amp != null and _human.get("alive") != false else 0.0
	if _drunk > 0.0:
		var t := Time.get_ticks_msec() * 0.001
		talk = maxf(talk, _drunk * clampf(sin(t * 7.0) * sin(t * 1.7), 0.0, 1.0))
	if absf(talk - _talk) > 0.01:
		_talk = lerpf(_talk, talk, clampf(get_process_delta_time() * 18.0, 0.0, 1.0))
		for mesh in meshes:
			if is_instance_valid(mesh) and mesh.find_blend_shape_by_name(&"uma_talk") >= 0:
				mesh.set_blend_shape_value(mesh.find_blend_shape_by_name(&"uma_talk"), _talk)
	var groups: Variant = _human.get("severed_groups")
	if groups is Dictionary:
		for group: String in groups:
			if groups[group]:
				_dress_wound(group, game, out)


## Hair is drawn wherever and for whomever the head it hangs on is drawn.
func match_hair() -> void:
	for mesh in meshes:
		if is_instance_valid(mesh) and mesh.get_parent() is MeshInstance3D:
			var head := mesh.get_parent() as MeshInstance3D
			for what: StringName in HEAD_SETTINGS:
				if mesh.get(what) != head.get(what):
					mesh.set(what, head.get(what))


## The game turns shadows of outfits off and lets an invisible copy of its own body cast them.
func _update_shadow() -> void:
	match_hair()
	var own := own_shadow and _near
	for mesh in meshes:
		if is_instance_valid(mesh):
			mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if own else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if own_shadow and is_instance_valid(_proxy):
		_proxy.visible = not own


## A severed limb is the game's own model. Give it this character's colours, and put the stump where her joint is.
func _dress_wound(group: String, game: Dictionary, out: Dictionary) -> void:
	var gore := _human.get_node_or_null("gore_manager/gore_skeleton")
	if gore == null:
		return
	var piece := gore.get_node_or_null({"head": "head_gore", "armL": "arm_gore_l", "armR": "arm_gore_r", "legL": "leg_gore_l", "legR": "leg_gore_r"}.get(group, "")) as MeshInstance3D
	if piece == null:
		return
	if group == "head":
		piece.visible = false
		return
	if not _severed.has(group):
		_severed[group] = true
		for i in piece.mesh.get_surface_count():
			var part := String((piece.mesh as ArrayMesh).surface_get_name(i))
			# The loose piece is the "skin" surface, the stump is the "custom" one.
			var colour: Variant = _model.header["limbs"].get(group if part == "skin" else group + "_top")
			if colour is Array and (part == "skin" or part.begins_with("custom")):
				var material := StandardMaterial3D.new()
				var tint: Color = get_meta(&"tint", Color.WHITE).srgb_to_linear()
				material.albedo_color = (Color(colour[0], colour[1], colour[2]).srgb_to_linear() * tint).linear_to_srgb()
				material.roughness = 0.9
				piece.set_surface_override_material(i, material)
	# Her limbs are slimmer than the game's, so the stump is made smaller around the joint it belongs to.
	var arm := group.begins_with("arm")
	var side := group.right(1)
	var holder := gore.get_node_or_null("shoulder_attachment" if arm else "thigh%s_attachment" % side) as Node3D
	var body: Variant = _human.get("shoulders" if arm else "thigh_" + side)
	if holder == null or not body is Node3D:
		return
	var from: Vector3 = game["shin_" + side].origin if not arm else game["upper_arm_" + side].origin
	var to: Vector3 = out["shin_" + side].origin if not arm else out["upper_arm_" + side].origin
	if arm and _severed.has("armL") and _severed.has("armR"):
		from = (game["upper_arm_L"].origin + game["upper_arm_R"].origin) * 0.5
		to = (out["upper_arm_L"].origin + out["upper_arm_R"].origin) * 0.5
	var size := STUMP if arm or not _skirt else STUMP_UNDER_SKIRT
	var at := (body as Node3D).global_transform
	holder.global_transform = Transform3D(at.basis * Basis.from_scale(Vector3.ONE * size), global_transform * to + (at.origin - global_transform * from) * size)


func has_helmet() -> bool:
	return _helmet


## How far the second bone is rolled against the first, around the limb that runs between two joints.
func _get_roll(out: Dictionary, first: String, second: String, from: String, to: String) -> float:
	if absf(out[first].basis.determinant()) < 0.1 or absf(out[second].basis.determinant()) < 0.1:
		return 0.0
	var axis: Vector3 = (_rest[to].origin - _rest[from].origin).normalized()
	var turn: Basis = _turn(out, first).orthonormalized().inverse() * _turn(out, second).orthonormalized()
	var q := turn.get_rotation_quaternion()
	var roll := wrapf(2.0 * atan2(Vector3(q.x, q.y, q.z).dot(axis), q.w), -PI, PI)
	var last: float = _roll.get(second, 0.0)
	if absf(roll) > 2.6 and roll * last < 0.0 and absf(last) > 1.5:
		roll -= TAU * signf(roll)
	_roll[second] = roll
	return roll


func _rolled(out: Dictionary, bone: String, angle: float) -> Transform3D:
	var next := bone.replace("forearm", "hand") if bone.begins_with("forearm") else bone.replace("upper_arm", "forearm")
	var line: Vector3 = out[next].origin - out[bone].origin
	if line.length() < 0.01:
		return out[bone]
	return Transform3D(Basis(line.normalized(), angle) * out[bone].basis, out[bone].origin)


## Offset from one of this character's joints to the next, turned the way the game has turned the first bone.
func _carry(game: Dictionary, from: String, to: String) -> Vector3:
	return _turn(game, from) * (_rest[to].origin - _rest[from].origin)


func _turn(game: Dictionary, bone: String) -> Basis:
	return game[bone].basis * _rest[bone].basis.inverse()


func _pose_leg(game: Dictionary, out: Dictionary, side: String) -> void:
	var thigh := "thigh_" + side
	var shin := "shin_" + side
	var foot := "foot_" + side
	var start: Vector3 = out["hips"].origin + _carry(game, "hips", thigh)
	var lift: float = _rest[foot].origin.y - GAME_ANKLE
	var goal: Vector3 = game[foot].origin + _turn(game, foot) * Vector3(0.0, lift, 0.0)
	_pose_limb(game, out, [thigh, shin, foot], start, goal, true)


func _pose_arm(game: Dictionary, out: Dictionary, side: String) -> void:
	var upper := "upper_arm_" + side
	var lower := "forearm_" + side
	var hand := "hand_" + side
	var start: Vector3 = out["shoulders"].origin + _carry(game, "shoulders", upper)
	var relaxed: Vector3 = start + _carry(game, upper, lower) + _carry(game, lower, hand)
	var goal: Vector3 = game[hand].origin
	var wanted := 1.0
	var busy := _is_busy(side)
	if not busy:
		var down: Vector3 = (_turn(game, "shoulders") * Vector3.DOWN).normalized()
		var straight: float = (goal - game[upper].origin).normalized().dot(down)
		wanted = 1.0 - smoothstep(HANGING.x, HANGING.y, straight)
	var step := 1.0 if _fresh else get_process_delta_time() * 6.0
	_grip[side] = move_toward(_grip[side], 1.0 if busy else 0.0, step)
	_reach[side] = move_toward(_reach[side], wanted, step)
	goal += _turn(game, hand) * _palm(upper, lower, hand) * float(_grip[side])
	goal = relaxed.lerp(goal, _reach[side])
	var length: float = (_rest[lower].origin - _rest[upper].origin).length() + (_rest[hand].origin - _rest[lower].origin).length()
	start += (goal - start).limit_length(clampf(start.distance_to(goal) - length, 0.0, SHOULDER_REACH))
	start -= (goal - start).normalized() * clampf(CLOSE - start.distance_to(goal), 0.0, SHOULDER_BACK) * float(_grip[side])
	_pose_limb(game, out, [upper, lower, hand], start, goal, false, ELBOW_DROP * float(_grip[side]))


## Some models have their wrist right at the hand and others further up the arm. This is how much closer to the fingers it
## has to be than the game's while holding something, so that everyone's fist is around it.
func _palm(upper: String, lower: String, hand: String) -> Vector3:
	var arm: Vector3 = _rest[hand].origin - _rest[lower].origin
	var over: float = arm.length() - _rest[lower].origin.distance_to(_rest[upper].origin) * GRIP
	return arm.normalized() * over if over > 0.01 else Vector3.ZERO


## True while this hand holds an item or supports the one in the other hand.
func _is_busy(side: String) -> bool:
	if not is_instance_valid(_human):
		return false
	var arm: Variant = _human.get("arm%s_manager" % side)
	var other: Variant = _human.get("arm%s_manager" % ("R" if side == "L" else "L"))
	if is_instance_valid(arm) and is_instance_valid(arm.get("attached_item")):
		return true
	if is_instance_valid(other):
		var item: Variant = other.get("attached_item")
		return is_instance_valid(item) and item.get("offhand_point_occupied") == true
	return false


## Places a two-part limb from start to goal, bending the same way as the game's limb.
func _pose_limb(game: Dictionary, out: Dictionary, bones: Array, start: Vector3, goal: Vector3, keep_bend: bool, drop := 0.0) -> void:
	var upper: String = bones[0]
	var lower: String = bones[1]
	var end: String = bones[2]
	# The game removes severed parts by shrinking the bone to almost nothing.
	if absf(game[upper].basis.determinant()) < 0.1:
		for bone: String in bones:
			out[bone] = Transform3D(game[bone].basis, start)
		return
	var first: Vector3 = _rest[lower].origin - _rest[upper].origin
	var second: Vector3 = _rest[end].origin - _rest[lower].origin
	var line := goal - start
	var distance := maxf(line.length(), 0.01)
	var along := line / distance if line.length() > 0.01 else Vector3.DOWN
	var length := first.length() + second.length()
	var game_upper: Vector3 = game[lower].origin - game[upper].origin
	var game_line: Vector3 = game[end].origin - game[upper].origin
	var stretch := 1.0
	if keep_bend:
		var game_length: float = game_upper.length() + (game[end].origin - game[lower].origin).length()
		var bend := game_line.length() / maxf(game_length, 0.01)
		stretch = clampf(distance / maxf(bend * length, 0.01), 0.92, 1.08)
	stretch = maxf(stretch, distance / (length * 0.9995))
	var a := first.length() * stretch
	var b := second.length() * stretch

	var game_along := game_line.normalized()
	var pole := game_upper - game_along * game_upper.dot(game_along)
	pole -= along * pole.dot(along)
	if pole.length() < 0.0001:
		pole = _turn(game, upper) * Vector3.FORWARD
		pole -= along * pole.dot(along)
	pole = pole.normalized()
	if drop > 0.0:
		pole += (_turn(game, "shoulders") * Vector3.DOWN).normalized() * drop
		pole = (pole - along * pole.dot(along)).normalized()
	var near := clampf((a * a - b * b + distance * distance) / (2.0 * distance), -a, a)
	var joint := start + along * near + pole * sqrt(maxf(a * a - near * near, 0.0))

	out[upper] = Transform3D(_aim(game, upper, first, joint - start, stretch), start)
	if absf(game[lower].basis.determinant()) < 0.1:
		out[lower] = Transform3D(game[lower].basis, joint)
		out[end] = Transform3D(game[end].basis, joint)
		return
	out[lower] = Transform3D(_aim(game, lower, second, goal - joint, stretch), joint)
	out[end] = Transform3D(game[end].basis, goal)


## Turns the game's bone rotation by the smallest amount that makes this limb part point the wanted way.
func _aim(game: Dictionary, bone: String, rest_line: Vector3, wanted: Vector3, stretch: float) -> Basis:
	var now := (_turn(game, bone) * rest_line).normalized()
	var to := wanted.normalized()
	if not now.is_normalized() or not to.is_normalized():
		return game[bone].basis
	var basis: Basis = Basis(Quaternion(now, to)) * game[bone].basis
	if is_equal_approx(stretch, 1.0):
		return basis
	var k := to * (stretch - 1.0)
	return Basis(Vector3.RIGHT + k * to.x, Vector3.UP + k * to.y, Vector3.BACK + k * to.z) * basis


static func _norm(bone_name: String) -> String:
	return bone_name.replace(".", "_")


## Eyelid shapes add up. While an eye closes, take the other shapes of that eye off again so it closes neatly.
func _clear_blinks() -> void:
	for mesh in meshes:
		if not is_instance_valid(mesh) or mesh.find_blend_shape_by_name(&"eye_l_closed") < 0:
			continue
		for eye: String in ["eye_l_", "eye_r_"]:
			var closed := mesh.get_blend_shape_value(mesh.find_blend_shape_by_name(eye + "closed"))
			for lid: String in ["half_closed", "lower_lid_raiser", "upper_lid_raiser"]:
				var less := mesh.find_blend_shape_by_name("uma_less_" + eye + lid)
				if less >= 0:
					var value := closed * mesh.get_blend_shape_value(mesh.find_blend_shape_by_name(eye + lid))
					if not is_equal_approx(value, mesh.get_blend_shape_value(less)):
						mesh.set_blend_shape_value(less, value)
