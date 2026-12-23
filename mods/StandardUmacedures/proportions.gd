extends Skeleton3D
## A skeleton with the character's own proportions that follows the game's skeleton every frame. pose.gd works out where
## its bones go; this is everything around that: what the game is doing with the body, swinging, shadows and faces.
## Bones have no parents here, so each pose is simply the bone's place in skeleton space.

const Pose := preload("pose.gd")
const HEAD_SETTINGS: Array[StringName] = [&"layers", &"cast_shadow", &"transparency", &"gi_mode", &"custom_aabb", &"extra_cull_margin", &"sorting_offset"]
const ARMS: Array[StringName] = [&"armL_manager", &"armR_manager"]
const LIMBS := { # what the game can take off -> [the loose piece, where the stump is]
	"armL": ["arm_gore_l", "upper_arm_L"],
	"armR": ["arm_gore_r", "upper_arm_R"],
	"legL": ["leg_gore_l", "shin_L"],
	"legR": ["leg_gore_r", "shin_R"],
}
const MOST_CORES := 8 # that work out poses at the same time; waking more of them takes longer than it saves
const JUMP := 1.5 # metres in one frame
const NEAR := 25.0 # metres from the camera up to which hair and clothes swing and the character casts its own shadow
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

static var _due: Array = [] # everyone with a new pose this frame
static var _shapes := {} # head -> what _get_shapes() found on it

var _pose: Pose
var _always_drunk := false
var _watched: PackedInt32Array = [] # the game's bones that matter here
var _shown: PackedInt32Array = [] # the bones that these characters use
var _seen: Array[Transform3D] = [] # where the game last had its bones
var _unrest: Array[Quaternion] = [] # undoes how they rest
var _has_seen := false
var _facing := Basis.IDENTITY # how the whole body was turned then
var _swung := false # hair and clothes were swinging the last time
var _sway: Skeleton3D # sway.gd
var _frame := 0
var _near := false
var _last := Vector3.ZERO
var _ticks := 0
var _helmet := true
var _talk := 0.0
var _proxy: GeometryInstance3D # the game's invisible body that casts everyone's shadow

var _called: Node3D # the phone whose picture is moved to the ear
var _source: Skeleton3D
var _human: Node


func follow(source: Skeleton3D, model: RefCounted, human: Node, sway_script: Script) -> void:
	_source = source
	_human = human
	_always_drunk = model.header.get("drunk") == true
	if _sway != null:
		_sway.free()
		_sway = null
	clear_bones()
	_watched.clear()
	_shown.clear()
	var index := {} # bone (with "_") -> number, the same in both skeletons
	var rests := {}
	for i in source.get_bone_count():
		add_bone(source.get_bone_name(i))
		index[source.get_bone_name(i).replace(".", "_")] = i
	for bone: Dictionary in model.header["bones"]:
		var bone_name: String = bone["name"]
		rests[bone_name] = model.rest_of(bone)
		if not bone_name.begins_with("sway_"):
			if not index.has(bone_name):
				index[bone_name] = add_bone(bone_name)
			_shown.append(index[bone_name])
	for bone: String in index:
		if index[bone] < source.get_bone_count() and (rests.has(bone) or bone.begins_with("hand") or bone.begins_with("foot")):
			_watched.append(index[bone])
	_seen.resize(source.get_bone_count())
	_pose = Pose.new(index, rests)
	_unrest.assign(_pose.rest.map(func(turn: Quaternion) -> Quaternion: return turn.inverse()))
	_sway = sway_script.new()
	_sway.strength = sway_strength
	add_child(_sway)
	_sway.setup(self, model.header, rests, index)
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
	for arm in ARMS:
		var item := _get_item(arm)
		if item is Beer and item.opened and item.active and item.contents > 0.0:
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


## What this hand of the game's body holds, or null.
func _get_item(arm: StringName) -> Node3D:
	var manager: Variant = _human.get(arm) if is_instance_valid(_human) else null
	var item: Variant = manager.get("attached_item") if is_instance_valid(manager) else null
	return item if is_instance_valid(item) else null


## Only now do the bones have their final places: hands and feet are put where they belong during the update, and
## taken out again after it. So these are kept for when an outfit changes in between. Others' poses arrive a few times
## a second, so most frames bring nothing new.
func _on_source_updated() -> void:
	var moved := not _has_seen or global_transform.basis != _facing
	for i in _watched:
		var at := _source.get_bone_global_pose(i)
		moved = moved or at != _seen[i]
		_seen[i] = at
	_has_seen = true
	_look_at_hands()
	if moved or not _pose.is_settled() or _is_tipsy() or not phone.is_empty():
		_prepare()
		if _due.is_empty():
			_solve_due.call_deferred() # right after everyone else's update, still before anything is drawn
		_due.append(self)
	else:
		_finish(false)


## Everyone's poses are worked out side by side, one share on each real core (Windows counts them double). This core does
## a share too and then waits for the others, so nothing else happens meanwhile and none of it needs locks.
static func _solve_due() -> void:
	var rigs := _due.filter(is_instance_valid)
	_due = []
	var shares := clampi(OS.get_processor_count() / 2, 1, mini(MOST_CORES, maxi(rigs.size(), 1)))
	var solve := func(share: int) -> void:
		for i in range(share, rigs.size(), shares):
			rigs[i]._solve()
	var others := -1
	if shares > 1:
		others = WorkerThreadPool.add_group_task(solve, shares - 1, -1, true)
	solve.call(shares - 1)
	if others >= 0:
		WorkerThreadPool.wait_for_group_task_completion(others)
	for rig: Skeleton3D in rigs:
		rig._finish(true)
		rig._pose.fresh = false


func has_seen_pose() -> bool:
	return _has_seen


## The same for just this one, right now.
func _update() -> void:
	if not is_instance_valid(_source):
		return
	if not _has_seen:
		for i in _watched:
			_seen[i] = _source.get_bone_global_pose(i)
	_look_at_hands()
	_prepare()
	_solve()
	_finish(true)


## Everything a new pose needs to know from the game.
func _prepare() -> void:
	_facing = global_transform.basis
	_pose.up = (_facing.inverse() * Vector3.UP).normalized()
	_pose.delta = get_process_delta_time()
	_pose.gone.clear()
	var at := _pose.game_at
	var turn := _pose.game_turn
	for i in _watched:
		var bone := _seen[i]
		at[i] = bone.origin
		turn[i] = bone.basis.get_rotation_quaternion() * _unrest[i]
		if absf(bone.basis.determinant()) < 0.1:
			_pose.gone.append(i)
	if not _pose.gone.is_empty():
		_pose.keep_together(_watched)
	if _is_tipsy() or _pose.drunk > 0.0:
		var awake: bool = _is_tipsy() and is_instance_valid(_human) and _human.get("alive") != false and _human.get("is_ragdoll") != true
		_pose.loll(awake, Time.get_ticks_msec() * 0.001)
	if not phone.is_empty():
		_hold_phone()


## Runs on any core, so only math in here.
func _solve() -> void:
	_pose.solve()
	_sway.look(_pose.out_at, _pose.out_turn, _pose.up)


## The new pose is ready to be shown.
func _show_pose() -> void:
	var at := _pose.out_at
	var turn := _pose.out_turn
	var rest := _pose.rest
	for i in _shown:
		set_bone_pose_position(i, at[i])
		set_bone_pose_rotation(i, turn[i] * rest[i])
	for limb in _pose.limbs:
		if limb.stretch != limb.shown:
			limb.shown = limb.stretch
			for part in 2:
				var size := Pose.get_scale(limb, part)
				set_bone_pose_scale(limb.bones[part], size)
				for bone: int in limb.twists[part]:
					set_bone_pose_scale(bone, size)


## What goes on every frame. moved: there is a new pose.
func _finish(moved: bool) -> void:
	if moved:
		_show_pose()
	_tick()
	var frame := Engine.get_process_frames()
	if moved or _sway.active or _swung:
		_sway.follow(global_transform, get_process_delta_time() * clampi(frame - _frame, 0, 6), moved)
	_swung = _sway.active
	_frame = frame


func _is_tipsy() -> bool:
	return is_drunk or _always_drunk


## A hand is busy while it holds an item or supports the one in the other hand.
func _look_at_hands() -> void:
	var left := _get_item(ARMS[0])
	var right := _get_item(ARMS[1])
	_pose.busy[0] = left != null or (right != null and right.get("offhand_point_occupied") == true)
	_pose.busy[1] = right != null or (left != null and left.get("offhand_point_occupied") == true)


## The game holds the phone to its own man's cheek. This moves what you see of it, and the hand around it, to the ear of
## this character. The game only tells the caller about the call, so it goes by how close to the head the phone is.
func _hold_phone() -> void:
	var item: Node3D = null
	var side := ""
	for i in 2:
		var held := _get_item(ARMS[i])
		if held is VipPhone:
			item = held
			side = "LR"[i]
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
	var bone := _source.find_bone("head")
	var head := _source.global_transform * Transform3D(Basis(_pose.game_turn[bone] * _pose.rest[bone]), _pose.game_at[bone])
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
	var hand := _source.find_bone("hand." + side)
	var there := _source.global_transform.affine_inverse() * head
	there = there * move * there.affine_inverse()
	_pose.game_at[hand] = there * _pose.game_at[hand]
	_pose.game_turn[hand] = there.basis.get_rotation_quaternion() * _pose.game_turn[hand]
	_called = item
	picture.global_transform = head * move * now


func _put_phone_back() -> void:
	if is_instance_valid(_called) and is_instance_valid(_called.vip_phone):
		_called.vip_phone.transform = _called.vip_phone.get_meta(&"uma_rest")
	_called = null


func _exit_tree() -> void:
	_put_phone_back()


## Everything that isn't posing: swinging and shadows by distance, talking, the helmet and loose limbs.
func _tick() -> void:
	_ticks += 1
	# A respawn or teleport is no reason for hair to stream across the room.
	var place: Vector3 = global_transform * _pose.out_at[_shown[0]]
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
	if _pose.drunk > 0.0:
		var t := Time.get_ticks_msec() * 0.001
		talk = maxf(talk, _pose.drunk * clampf(sin(t * 7.0) * sin(t * 1.7), 0.0, 1.0))
	if absf(talk - _talk) > 0.01:
		_talk = lerpf(_talk, talk, clampf(get_process_delta_time() * 18.0, 0.0, 1.0))
		for mesh in meshes:
			if is_instance_valid(mesh) and _get_shapes(mesh)["talk"] >= 0:
				mesh.set_blend_shape_value(_get_shapes(mesh)["talk"], _talk)
	var groups: Variant = _human.get("severed_groups")
	if groups is Dictionary:
		for group: String in groups:
			if groups[group]:
				_hide_piece(group)


## A part of the character that was just put on. The game turns its shadow off one frame later, when it shows the part for
## the first time. This comes right after that, so nobody is seen without a shadow first.
func add_mesh(mesh: MeshInstance3D) -> void:
	meshes.append(mesh)
	await get_tree().process_frame
	_update_shadow.call_deferred()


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


## What the game shows of a head or limb it took off: the loose piece with the blood that runs out of it, and the stump.
## It shows them again whenever the same limb is hit once more.
func _hide_piece(group: String) -> void:
	var parts := ["gore_manager/gore_skeleton/head_gore"]
	if LIMBS.has(group):
		parts = ["gore_manager/gore_skeleton/" + LIMBS[group][0], "bones/%s/severed_limb_bleed_particles" % LIMBS[group][1]]
	for part: String in parts:
		var node := _human.get_node_or_null(part) as Node3D
		if node != null and node.visible:
			node.visible = false


func has_helmet() -> bool:
	return _helmet


## Which face shapes of this mesh are for talking and blinking. Looked up once for each head.
static func _get_shapes(mesh: MeshInstance3D) -> Dictionary:
	if not _shapes.has(mesh.mesh):
		var lids := []
		for eye: String in ["eye_l_", "eye_r_"]:
			for lid: String in ["half_closed", "lower_lid_raiser", "upper_lid_raiser"]:
				var less := mesh.find_blend_shape_by_name("uma_less_" + eye + lid)
				if less >= 0:
					lids.append([mesh.find_blend_shape_by_name(eye + "closed"), mesh.find_blend_shape_by_name(eye + lid), less])
		_shapes[mesh.mesh] = {"talk": mesh.find_blend_shape_by_name(&"uma_talk"), "lids": lids}
	return _shapes[mesh.mesh]


## Eyelid shapes add up. While an eye closes, take the other shapes of that eye off again so it closes neatly.
func _clear_blinks() -> void:
	for mesh in meshes:
		if not is_instance_valid(mesh):
			continue
		for lid: Array in _get_shapes(mesh)["lids"]:
			var value := mesh.get_blend_shape_value(lid[0]) * mesh.get_blend_shape_value(lid[1])
			if not is_equal_approx(value, mesh.get_blend_shape_value(lid[2])):
				mesh.set_blend_shape_value(lid[2], value)
