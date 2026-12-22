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
const LEGS := [["thigh_L", "shin_L"], ["thigh_R", "shin_R"], ["shin_L", "foot_L"], ["shin_R", "foot_R"]]

var strength := 1.0
var active := false: set = _set_active

var _rig: Skeleton3D
var _springs: SpringBoneSimulator3D
var _here := {}            # bone -> index in this skeleton
var _body: Array[String] = [] # body bones that something hangs from or bumps into
var _back: Array[Transform3D] = [] # their resting places, inverted
var _rest: Array[Transform3D] = []
var _limb: Array[bool] = []
var _mine: Array[int] = []   # swinging bones here ..
var _theirs: Array[int] = [] # .. and in the visible skeleton
var _plain: Array[Quaternion] = [] # their resting turn
var _free: Array = [] # cloth between joints: [slot, slot of the bone before or -1, joint position, [[body slot, share], ...]]
var _base := {} # slot -> turn of such cloth before the springs
var _old: Array[Quaternion] = [] # the last two swings, as turns away from hanging still
var _now: Array[Quaternion] = []

var _fresh := true
var _prepared := false
var _calm: Array[Quaternion] = [] # how a new outfit hangs at rest, shown while the springs warm up
var _warm := 0 # steps since then
var _shown: Array[Quaternion] = []
var _new := true # not seen yet, so it has to appear already at rest
var _clock := 0.0
var _soft: Array[Transform3D] = [] # smoothed once; the last one is the whole body's place in the world
var _softer: Array[Transform3D] = []
var _goal: Array[Transform3D] = []


## Adds the bones to the rig. rests: bone name (with "_") -> Transform3D; index: name -> bone index in the rig.
func setup(rig: Skeleton3D, header: Dictionary, rests: Dictionary, index: Dictionary) -> void:
	_rig = rig
	top_level = true
	modifier_callback_mode_process = MODIFIER_CALLBACK_MODE_PROCESS_MANUAL
	for leg: Array in LEGS:
		_watch(leg[0], rests)
	var chains := []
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
			var free := carried.size() > 1 or (before != "" and not follows)
			var parent := before if before != "" else ("" if free else holder)
			var slot := _mine.size()
			var rest := _add(index, rests, bone, parent)
			_mine.append(_here[bone])
			_theirs.append(index[bone])
			_plain.append(rest.basis.get_rotation_quaternion())
			if free:
				var shares := []
				for body: String in carried:
					shares.append([_body.find(body), float(carried[body])])
				_free.append([slot, slot - 1 if before != "" else -1, rests[bone].origin, shares])
			before = bone
			names.append(bone)
		var tip: Array = chain["tip"]
		var tip_name: String = before + "_tip"
		rests[tip_name] = Transform3D(Basis.IDENTITY, Vector3(tip[0], tip[1], tip[2]))
		_add(index, rests, tip_name, before)
		# The first joints of a chain can be something solid, like a shoulder plate. Those are only carried.
		names = names.slice(int(chain.get("firm", 0)))
		chains.append([chain["kind"], names[0], tip_name, names])
	_springs = SpringBoneSimulator3D.new()
	add_child(_springs)
	_springs.modification_processed.connect(_keep)
	var legs := _add_legs(rests)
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
			# As close as the cloth hangs anyway, so standing still changes nothing.
			var room := 0.09
			for bone: String in chains[i][3]:
				for leg: Array in LEGS:
					var at: Vector3 = rests[bone].origin
					room = minf(room, at.distance_to(Geometry3D.get_closest_point_to_segment(at, rests[leg[0]].origin, rests[leg[1]].origin)))
			_springs.set_radius(i, maxf(room - LEG, 0.0))
			_springs.set_collision_count(i, legs.size())
			for k in legs.size():
				_springs.set_collision_path(i, k, legs[k])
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


## Call once per frame. out: where the visible body's bones are; root: the visible body's place in the world.
func follow(out: Dictionary, root: Transform3D, delta: float) -> void:
	var seen := _bodies(out)
	if active:
		_swing(seen, root, delta)
	else:
		_new = false # from here on it can only ease into swinging
	var part := clampf(_clock / STEP, 0.0, 1.0)
	var places := _places(seen)
	for item: Array in _free:
		var before: int = item[1]
		var place: Transform3D = places[item[0]]
		if before >= 0:
			place = (places[before] if places.has(before) else _rig.get_bone_global_pose(_theirs[before])).affine_inverse() * place
		places[-1 - item[0]] = place # as seen from the bone before
	for i in _theirs.size():
		var turn := _old[i].slerp(_now[i], part) if active else Quaternion.IDENTITY
		if places.has(-1 - i):
			var place: Transform3D = places[-1 - i]
			_rig.set_bone_pose(_theirs[i], Transform3D(place.basis * Basis(turn), place.origin))
		else:
			_rig.set_bone_pose_rotation(_theirs[i], _plain[i] * turn)


## Forget all movement, for example after a teleport.
func start_over() -> void:
	_fresh = true
	_new = true


func _swing(seen: Array[Transform3D], root: Transform3D, delta: float) -> void:
	seen = seen.duplicate()
	seen.append(root.orthonormalized())
	if _springs.setting_count == 0 or not _prepared or not _rig.has_seen_pose():
		return # the springs don't know their settings yet, or the body isn't in its real pose
	if _fresh:
		_fresh = false
		_clock = 0.0
		_soft = seen.duplicate()
		_softer = seen.duplicate()
		_goal = seen.duplicate()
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
	var before := _goal.duplicate()
	for i in seen.size():
		_soft[i] = _soft[i].interpolate_with(seen[i], weight)
		_softer[i] = _softer[i].interpolate_with(_soft[i], weight)
		# Legs are caught up with, or they would poke through a skirt that reacts late.
		_goal[i] = _softer[i].interpolate_with(_soft[i], 2.0) if i < _limb.size() and _limb[i] else _softer[i]
	_clock = minf(_clock + delta, STEP * (MOST_STEPS + 0.999))
	while _clock >= STEP:
		_clock -= STEP
		_step(before, clampf(1.0 - _clock / delta, 0.0, 1.0)) # the body as it was at that moment
		if not _calm.is_empty():
			_warm_up()


## Lets everything sink to where it hangs at rest and stop swinging, all at once. Takes 2 to 5 milliseconds.
func _settle() -> void:
	for i in SETTLE:
		_step(_goal, 1.0)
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


func _step(before: Array[Transform3D], part: float) -> void:
	var body: Array[Transform3D] = []
	for i in _body.size():
		body.append(before[i].interpolate_with(_goal[i], part))
		set_bone_pose(_here[_body[i]], body[i])
	global_transform = before[-1].interpolate_with(_goal[-1], part)
	var places := _places(body)
	for item: Array in _free:
		var parent: int = item[1]
		var place: Transform3D = places[item[0]]
		if parent >= 0:
			place = (places[parent] if places.has(parent) else get_bone_global_pose(_mine[parent])).affine_inverse() * place
		set_bone_pose(_mine[item[0]], place)
		_base[item[0]] = place.basis.get_rotation_quaternion()
	advance(STEP)
	notification(NOTIFICATION_UPDATE_SKELETON) # now, not at the end of the frame


## Runs while the springs' result is in the bones; the engine takes it out again afterwards.
func _keep() -> void:
	_old = _now
	_now = []
	for i in _mine.size():
		_now.append((_base.get(i, _plain[i]) as Quaternion).inverse() * get_bone_pose_rotation(_mine[i]))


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


## Where the watched body bones are. What hangs from a severed limb stays with the hips.
func _bodies(out: Dictionary) -> Array[Transform3D]:
	var list: Array[Transform3D] = []
	var hips := (out["hips"] as Transform3D).orthonormalized() * _back[0]
	for i in _body.size():
		var pose: Transform3D = out[_body[i]]
		list.append(pose.orthonormalized() if absf(pose.basis.determinant()) > 0.1 else hips * _rest[i])
	return list


## Places cloth that belongs to several joints: slot -> place in skeleton space, before swinging.
func _places(body: Array[Transform3D]) -> Dictionary:
	var moved: Array[Transform3D] = []
	var turned: Array[Quaternion] = []
	if not _free.is_empty():
		for i in body.size():
			moved.append(body[i] * _back[i])
			turned.append(moved[i].basis.get_rotation_quaternion())
	var places := {}
	for item: Array in _free:
		var at := Vector3.ZERO
		var turn := Quaternion.IDENTITY
		var total := 0.0
		for share: Array in item[3]:
			var k: int = share[0]
			total += share[1]
			at += moved[k] * (item[2] as Vector3) * float(share[1])
			turn = turned[k] if is_equal_approx(total, share[1]) else turn.slerp(turned[k], share[1] / total)
		places[item[0]] = Transform3D(Basis(turn), at)
	return places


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
	_rest.append(rests[bone])
	_back.append((rests[bone] as Transform3D).affine_inverse())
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
