extends Skeleton3D
## Swinging hair, tails, skirts, coats and ribbons.
## The game moves bodies in steps: its own physics clock for you, anything down to 12 times a second for others.
## Springs shake when they are driven like that. So they live on this hidden skeleton, which follows a smoothed copy
## of the body at a fixed pace; what is seen is the visible body plus a blend of the last two swings.

const STYLE := { # kind -> [pull back to its shape, slowing, weight]
	"hair": [1.6, 0.14, 0.10],
	"accessory": [1.8, 0.14, 0.10],
	"tail": [0.9, 0.10, 0.10],
	"skirt": [3.2, 0.12, 0.05],
	"coat": [3.2, 0.12, 0.05],
	"ribbon": [1.4, 0.14, 0.15],
	"cape": [14.0, 0.14, 0.05], # short and hanging from something solid
}
const STEP := 1.0 / 60.0
const MOST_STEPS := 4 # per frame, when the game runs slowly
const WARM := 8
const SETTLE := 120 # steps to find the resting shape of a new outfit
const LAG := 0.04 # seconds of smoothing, twice
const LEG := 0.04 # thickness of the legs that skirts, coats and tails bump into; the rest is each chain's own
const LEAN := Vector2(50.0, 80.0) # degrees: up to the first, a tail makes up for hips that lean back; beyond the second, someone is lying down
const LEGS := [["thigh_L", "shin_L"], ["thigh_R", "shin_R"], ["shin_L", "foot_L"], ["shin_R", "foot_R"]]

## Where a number of things are and how they are turned. A bone's turn is always compared to how it rests.
class Places:
	var at: PackedVector3Array = []
	var turn: Array[Quaternion] = []

	func _init(count: int) -> void:
		at.resize(count)
		turn.resize(count)
		turn.fill(Quaternion.IDENTITY)

	func copy(from: Places) -> void:
		at = from.at.duplicate()
		turn.assign(from.turn)

	func blend(to: Places, weight: float) -> void:
		var to_at := to.at
		var to_turn := to.turn
		for i in at.size():
			at[i] = at[i].lerp(to_at[i], weight)
			turn[i] = turn[i].slerp(to_turn[i], weight)


## A swinging bone that belongs to several body bones, or that turns by itself.
class Cloth:
	var slot: int # its number among the swinging bones
	var hangs := false # from the swinging bone before it, slot - 1 ..
	var clings := false # .. which isn't cloth like this
	var bodies: PackedInt32Array
	var from: PackedVector3Array # for each of those: the way to this joint, at rest
	var shares: PackedFloat32Array
	var is_tail := false


var strength := 1.0
var active := false: set = _set_active

var _rig: Skeleton3D
var _springs: SpringBoneSimulator3D
var _here := {}            # bone -> index in this skeleton
var _body: Array[String] = [] # body bones that something hangs from or bumps into
var _there: PackedInt32Array = [] # their numbers in the visible skeleton
var _turned: Array[Quaternion] = [] # how they are turned at rest
var _limb: Array[bool] = []
var _mine: Array[int] = []   # swinging bones here ..
var _theirs: Array[int] = [] # .. and in the visible skeleton
var _plain: Array[Quaternion] = [] # their resting turn
var _cloths: Array[Cloth] = []
var _clings := false # some of it hangs from a swinging bone that isn't such cloth itself
var _base: Array[Quaternion] = [] # turns before the springs, here ..
var _hold: Array[Quaternion] = [] # .. and in the visible skeleton
var _old: Array[Quaternion] = [] # the last two swings, as turns away from hanging still
var _now: Array[Quaternion] = []

var _fresh := true
var _prepared := false
var _calm: Array[Quaternion] = [] # how a new outfit hangs at rest, shown while the springs warm up
var _warm := 0 # steps since then
var _shown: Array[Quaternion] = []
var _new := true # not seen yet, so it has to appear already at rest
var _clock := 0.0
var _seen: Places # the body bones of the last new pose, and at the end the whole body in the world ..
var _hung: Places # .. and where the cloths are with it
var _sunk: Places # the same here
var _soft: Places # smoothed once
var _softer: Places
var _goal: Places


## Adds the bones to the rig. rests: bone name (with "_") -> Transform3D; index: name -> bone index in the rig.
func setup(rig: Skeleton3D, header: Dictionary, rests: Dictionary, index: Dictionary) -> void:
	_rig = rig
	top_level = true
	modifier_callback_mode_process = MODIFIER_CALLBACK_MODE_PROCESS_MANUAL
	for leg: Array in LEGS:
		_watch(leg[0], rests)
	var chains := []
	for shape: Dictionary in header.get("tail_shape", []):
		_watch(shape["on"], rests)
	for chain: Dictionary in header["sway"]:
		var before := ""
		var names := []
		for i in chain["bones"].size():
			var bone: String = chain["bones"][i]
			var carried: Dictionary = chain["links"][i]["carried"]
			for body: String in carried:
				_watch(body, rests)
			var holder: String = carried.keys()[0]
			var follows: bool = before != "" and _same(carried, chain["links"][i - 1]["carried"])
			var tail: bool = chain["kind"] == "tail" and before == ""
			var free := tail or carried.size() > 1 or (before != "" and not follows)
			var parent := before if before != "" else ("" if free else holder)
			var slot := _mine.size()
			var rest := _add(index, rests, bone, parent)
			_mine.append(_here[bone])
			_theirs.append(index[bone])
			_plain.append(rest.basis.get_rotation_quaternion())
			if free:
				var cloth := Cloth.new()
				cloth.slot = slot
				cloth.hangs = before != ""
				cloth.clings = cloth.hangs and (_cloths.is_empty() or _cloths[-1].slot != slot - 1)
				for body: String in carried:
					cloth.from.append(rests[bone].origin - rests[body].origin)
					cloth.bodies.append(_body.find(body))
					cloth.shares.append(carried[body])
				cloth.is_tail = tail
				_cloths.append(cloth)
				_clings = _clings or cloth.clings
			before = bone
			names.append(bone)
		var tip: Array = chain["tip"]
		var tip_name: String = before + "_tip"
		rests[tip_name] = Transform3D(Basis.IDENTITY, Vector3(tip[0], tip[1], tip[2]))
		_add(index, rests, tip_name, before)
		# The first joints of a chain can be something solid, like a shoulder plate. Those are only carried.
		names = names.slice(int(chain.get("firm", 0)))
		chains.append([chain["kind"], names[0], tip_name, names])
	_base = _plain.duplicate()
	_hold = _plain.duplicate()
	for bone in _body:
		_there.append(index[bone])
	_seen = Places.new(_body.size() + 1)
	_soft = Places.new(_body.size() + 1)
	_softer = Places.new(_body.size() + 1)
	_goal = Places.new(_body.size() + 1)
	_hung = Places.new(_cloths.size())
	_sunk = Places.new(_cloths.size())
	_springs = SpringBoneSimulator3D.new()
	add_child(_springs)
	_springs.modification_processed.connect(_keep)
	var legs := _add_legs(rests)
	var behind := _add_tail_shape(header.get("tail_shape", []), rests)
	_springs.setting_count = chains.size()
	for i in chains.size():
		var style: Array = STYLE[chains[i][0]]
		_springs.set_root_bone_name(i, chains[i][1])
		_springs.set_end_bone_name(i, chains[i][2])
		_springs.set_center_from(i, SpringBoneSimulator3D.CENTER_FROM_WORLD_ORIGIN)
		_springs.set_stiffness(i, float(style[0]) / maxf(strength, 0.05))
		_springs.set_drag(i, style[1])
		_springs.set_gravity(i, style[2])
		_springs.set_enable_all_child_collisions(i, false)
		if chains[i][0] in ["skirt", "coat", "tail"]:
			var solid := legs + behind if chains[i][0] == "tail" else legs
			# As close as the cloth hangs anyway, so standing still changes nothing.
			var room := 0.09
			for bone: String in chains[i][3]:
				for leg: Array in LEGS:
					var at: Vector3 = rests[bone].origin
					room = minf(room, at.distance_to(Geometry3D.get_closest_point_to_segment(at, rests[leg[0]].origin, rests[leg[1]].origin)))
			_springs.set_radius(i, maxf(room - LEG, 0.0))
			_springs.set_collision_count(i, solid.size())
			for k in solid.size():
				_springs.set_collision_path(i, k, solid[k])
	_still()
	_await_springs.call_deferred(4)


## The engine hands the settings to the springs in a few rounds at the end of the current moment, and each round starts
## them from scratch. So line up behind those rounds. That is still before anything is drawn.
func _await_springs(rounds: int) -> void:
	if rounds > 0:
		_await_springs.call_deferred(rounds - 1)
	else:
		_prepared = true
		_rig._update()


## Takes in a new pose. out: where the visible body's bones are; up: as seen from there. This runs on any core, so only math
## in here, and no Basis or Transform3D; pose.gd says why.
func look(out_at: PackedVector3Array, out_turn: Array[Quaternion], up: Vector3) -> void:
	var at := _seen.at
	var turn := _seen.turn
	for i in _there.size():
		at[i] = out_at[_there[i]]
		turn[i] = out_turn[_there[i]]
	_hang(_seen, up, _hung)


## Call once per frame. root: the visible body's place in the world; moved: there was a new pose.
func follow(root: Transform3D, delta: float, moved: bool) -> void:
	if active:
		_seen.at[-1] = root.origin
		_seen.turn[-1] = root.basis.get_rotation_quaternion()
		_swing(delta)
	else:
		_new = false # from here on it can only ease into swinging
	if moved or _clings:
		_put(_rig, _theirs, _hung, _hold)
	var part := clampf(_clock / STEP, 0.0, 1.0)
	for i in _theirs.size():
		_rig.set_bone_pose_rotation(_theirs[i], _hold[i] * _old[i].slerp(_now[i], part) if active else _hold[i])


## Forget all movement, for example after a teleport.
func start_over() -> void:
	_fresh = true
	_new = true


func _swing(delta: float) -> void:
	if _springs.setting_count == 0 or not _prepared or not _rig.has_seen_pose():
		return # the springs don't know their settings yet, or the body isn't in its real pose
	if _fresh:
		_fresh = false
		_clock = 0.0
		_soft.copy(_seen)
		_softer.copy(_seen)
		_goal.copy(_seen)
		_springs.reset()
		_still()
		if _new:
			_settle()
			_calm = _now.duplicate()
			_warm = 0
		_new = false
		return
	if delta <= 0.0:
		return
	var weight := 1.0 - exp(-delta / LAG)
	var before := Places.new(0)
	before.copy(_goal)
	_soft.blend(_seen, weight)
	_softer.blend(_soft, weight)
	_goal.copy(_softer)
	for i in _limb.size():
		if _limb[i]: # legs are caught up with, or they would poke through a skirt that reacts late
			_goal.at[i] = _softer.at[i].lerp(_soft.at[i], 2.0)
			_goal.turn[i] = _softer.turn[i].slerp(_soft.turn[i], 2.0)
	_clock = minf(_clock + delta, STEP * (MOST_STEPS + 0.999))
	while _clock >= STEP:
		_clock -= STEP
		_step(before, clampf(1.0 - _clock / delta, 0.0, 1.0)) # the body as it was at that moment
		if not _calm.is_empty():
			_warm_up()


## Lets everything sink to where it hangs at rest and stop swinging, all at once. Takes 2 to 5 milliseconds.
func _settle() -> void:
	_step(_goal, 1.0)
	for i in SETTLE - 1: # the body stands still, so only the springs have something to do
		advance(STEP)
		notification(NOTIFICATION_UPDATE_SKELETON)
	_old = _now.duplicate()


## The engine starts new springs from scratch once more at their second step, so they settle again then. What is seen
## stays at rest for those first moments and blends into the swinging.
func _warm_up() -> void:
	_warm += 1
	if _warm == 2:
		_settle()
	var share := clampf((_warm - WARM) / float(WARM), 0.0, 1.0)
	_old = _shown.duplicate() if _warm > 1 else _calm.duplicate()
	_shown.clear()
	for i in _now.size():
		_shown.append(_calm[i].slerp(_now[i], share))
	_now = _shown.duplicate()
	if share >= 1.0:
		_calm = []


func _step(before: Places, part: float) -> void:
	var body := Places.new(0)
	body.copy(before)
	body.blend(_goal, part)
	for i in _body.size():
		set_bone_pose_position(_here[_body[i]], body.at[i])
		set_bone_pose_rotation(_here[_body[i]], body.turn[i] * _turned[i])
	global_transform = Transform3D(Basis(body.turn[-1]), body.at[-1])
	_hang(body, body.turn[-1].inverse() * Vector3.UP, _sunk)
	_put(self, _mine, _sunk, _base)
	advance(STEP)
	notification(NOTIFICATION_UPDATE_SKELETON) # now, not at the end of the frame


## Runs while the springs' result is in the bones; the engine takes it out again afterwards.
func _keep() -> void:
	_old = _now
	_now = []
	for i in _mine.size():
		_now.append(_base[i].inverse() * get_bone_pose_rotation(_mine[i]))


func _still() -> void:
	_old.clear()
	_now.clear()
	for i in _mine.size():
		_old.append(Quaternion.IDENTITY)
		_now.append(Quaternion.IDENTITY)


func _set_active(value: bool) -> void:
	if value and not active:
		_fresh = true
	active = value


## Finds where each cloth is before swinging: as seen from the one before it, or else in skeleton space.
func _hang(body: Places, up: Vector3, places: Places) -> void:
	var body_at := body.at
	var body_turn := body.turn
	var places_at := places.at
	var places_turn := places.turn
	var last_at := Vector3.ZERO
	var last_turn := Quaternion.IDENTITY
	for k in _cloths.size():
		var cloth := _cloths[k]
		var bodies := cloth.bodies
		var from := cloth.from
		var shares := cloth.shares
		var turn := body_turn[bodies[0]]
		var total := shares[0]
		var at := (body_at[bodies[0]] + turn * from[0]) * total
		for i in range(1, bodies.size()):
			var turned := body_turn[bodies[i]]
			var share := shares[i]
			total += share
			at += (body_at[bodies[i]] + turned * from[i]) * share
			turn = turn.slerp(turned, share / total)
		if cloth.is_tail:
			# The game's people stand with their hips leaning back, which would push the tail between the legs, and their knees bent, so it goes a bit further.
			var above := turn.inverse() * up
			var lean := atan2(above.z, above.y)
			if lean > 0.0:
				turn *= Quaternion(Vector3.RIGHT, lean * 1.5 * (1.0 - smoothstep(LEAN.x, LEAN.y, rad_to_deg(lean))))
		if cloth.hangs and not cloth.clings:
			var back := last_turn.inverse()
			places_at[k] = back * (at - last_at)
			places_turn[k] = back * turn
		else:
			places_at[k] = at
			places_turn[k] = turn
		last_at = at
		last_turn = turn


## Puts the cloths there in one of the skeletons and keeps their turns.
func _put(skeleton: Skeleton3D, bones: Array[int], places: Places, turns: Array[Quaternion]) -> void:
	for k in _cloths.size():
		var slot := _cloths[k].slot
		var at := places.at[k]
		turns[slot] = places.turn[k]
		if _cloths[k].clings:
			var before := skeleton.get_bone_global_pose(bones[slot - 1]).affine_inverse()
			at = before * at
			turns[slot] = before.basis.get_rotation_quaternion() * places.turn[k]
		skeleton.set_bone_pose_position(bones[slot], at)
		skeleton.set_bone_pose_rotation(bones[slot], turns[slot])


func _add_legs(rests: Dictionary) -> Array[NodePath]:
	var out: Array[NodePath] = []
	for leg: Array in LEGS:
		var from: Transform3D = rests[leg[0]]
		var way: Vector3 = from.affine_inverse() * (rests[leg[1]] as Transform3D).origin
		var capsule := SpringBoneCollisionCapsule3D.new()
		_springs.add_child(capsule)
		capsule.radius = LEG
		capsule.height = way.length() + LEG * 2.0
		capsule.bone_name = leg[0]
		capsule.position_offset = way * 0.5
		capsule.rotation_offset = Quaternion(Vector3.UP, way.normalized())
		out.append(_springs.get_path_to(capsule))
	return out


## Big balls in front of the body that keep the tail outside the clothes. Every outfit in Umamusume has its own.
func _add_tail_shape(shapes: Array, rests: Dictionary) -> Array[NodePath]:
	var out: Array[NodePath] = []
	for shape: Dictionary in shapes:
		var at: Array = shape["at"]
		var ball := SpringBoneCollisionSphere3D.new()
		_springs.add_child(ball)
		ball.radius = shape["radius"]
		ball.bone_name = shape["on"]
		ball.position_offset = (rests[shape["on"]] as Transform3D).affine_inverse() * Vector3(at[0], at[1], at[2])
		out.append(_springs.get_path_to(ball))
	return out


static func _same(a: Dictionary, b: Dictionary) -> bool:
	for bone: String in a.merged(b):
		if absf(float(a.get(bone, 0.0)) - float(b.get(bone, 0.0))) > 0.03:
			return false
	return true


func _watch(bone: String, rests: Dictionary) -> void:
	if _body.is_empty() and bone != "hips":
		_watch("hips", rests)
	if _body.has(bone):
		return
	_here[bone] = add_bone(bone)
	_body.append(bone)
	_turned.append(rests[bone].basis.get_rotation_quaternion())
	_limb.append(bone.begins_with("thigh") or bone.begins_with("shin"))
	set_bone_rest(_here[bone], rests[bone])
	set_bone_pose(_here[bone], rests[bone])


## Adds a swinging bone to both skeletons.
func _add(index: Dictionary, rests: Dictionary, bone: String, parent: String) -> Transform3D:
	index[bone] = _rig.add_bone(bone)
	_here[bone] = add_bone(bone)
	var rest: Transform3D = rests[bone]
	if parent != "":
		_rig.set_bone_parent(index[bone], index[parent])
		set_bone_parent(_here[bone], _here[parent])
		rest = (rests[parent] as Transform3D).affine_inverse() * rest
	for skeleton: Skeleton3D in [_rig, self]:
		var i: int = index[bone] if skeleton == _rig else _here[bone]
		skeleton.set_bone_rest(i, rest)
		skeleton.set_bone_pose(i, rest)
	return rest
