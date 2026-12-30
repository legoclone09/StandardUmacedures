extends RefCounted
## Where the bones of a character with its own proportions go when the game's body stands in a certain pose.
## The head and any hand holding something stay exactly where the game puts them. The torso and legs hang from the
## head, and feet stay on the ground. Arms and legs only stretch when they couldn't reach otherwise.
## This is only math on numbers of its own, without any nodes. So solve() can run for several characters at the same
## time, each on another core. Keep it that way, and keep to vectors and quaternions: Godot takes every Basis and
## Transform3D from one store that only one core can use at a time, which makes sharing the work slower than not to.

const TORSO: Array[String] = ["hips", "tummy", "midsection", "shoulders", "head"]
const GAME_ANKLE := 0.0411 # height of the game's foot bone; characters' ankles sit higher
const SHOULDER_REACH := 0.04 # metres a shoulder moves towards something out of reach before the arm stretches
const SHOULDER_BACK := 0.05 # metres a shoulder eases back when a gun is held close, so the wrist folds less
const CLOSE := 0.29         # hand distance at which that starts
const ELBOW_DROP := 0.9     # how much elbows sink while holding something; 0 = straight out as the game does
const HANGING := Vector2(0.70, 0.88) # how straight down an empty arm points: reach exactly .. relax fully
const GRIP := 0.7765 # the game's hand is this far down the forearm, in upper arms, for the fist to be around what it holds
const STRAIGHT := Vector2(0.005, 0.02) # metres that the game's elbow is off a straight line: too little to see which way it points .. enough
const LIMP := 0.8 # how much a lower leg that the game took off sinks; 0 = as straight as the thigh
const TWISTS := [ # extra bones that share the roll of the upper arm and of the forearm
	{"upper_arm_twist_0": -1.0, "upper_arm_twist_1": -0.5},
	{"forearm_twist_1": 0.333, "forearm_twist_2": 0.667, "forearm_twist_3": 1.0},
]


## An arm or a leg.
class Limb:
	var bones: PackedInt32Array # thigh, shin and foot, or upper arm, forearm and hand
	var holder: int # the bone it hangs from
	var hang: Vector3 # from there to its first joint, at rest
	var parts: Array[Vector3] # from joint to joint, at rest
	var length: float
	var aside: float # 1 = left, -1 = right
	var is_arm: bool
	var bend: Vector3 # which way the elbow or knee points when it is almost straight, compared to the upper part
	var end: Vector3 # how far a foot or a holding hand is from where the game has it, in its own turn
	var stretch := 1.0
	var shown := 1.0 # the stretch that is on the skeleton
	var along: Array[Vector3] = [] # for each part: how much of a stretch goes to each axis of its bone
	var twists: Array[PackedInt32Array] = [[], []] # for each part: extra bones ..
	var shares: Array[PackedFloat32Array] = [[], []] # .. and their share of the roll
	var rolls: Array[float] = [0.0, 0.0] # the last ones, so they never jump between +180 and -180 degrees


# In skeleton space, by bone. A turn is always compared to how the bone rests.
var game_at: PackedVector3Array = [] # the game's pose ..
var game_turn: Array[Quaternion] = []
var out_at: PackedVector3Array = [] # .. and this character's
var out_turn: Array[Quaternion] = []
var rest: Array[Quaternion] = [] # how each bone is turned at rest
var limbs: Array[Limb] = [] # left leg, left arm, right leg, right arm
var gone: PackedInt32Array = [] # bones the game has shrunk to nothing
var up := Vector3.UP # in skeleton space
var delta := 0.0
var fresh := true # until the first complete pose: arms go straight to how they should be instead of easing there
var busy: Array[bool] = [false, false] # left and right hand: holding something
var drunk := 0.0 # 1 = head lolls and lips mumble; fades when they pass out

var _grip: Array[float] = [0.0, 0.0] # 1 = holding something
var _reach: Array[float] = [1.0, 1.0] # 1 = hand exactly on the game's hand, 0 = arm relaxed at its own length
var _wanted: Array[float] = [1.0, 1.0] # where _reach is going
var _torso: PackedInt32Array = []
var _spine: Array[Vector3] = [] # from each of those to the next, at rest
var _shoulders := 0
var _head := 0


## index: bone name (with "_") -> number; rests: bone name -> resting place
func _init(index: Dictionary, rests: Dictionary) -> void:
	var count: int = index.values().max() + 1
	for turns: Array[Quaternion] in [rest, game_turn, out_turn]:
		turns.resize(count)
		turns.fill(Quaternion.IDENTITY)
	game_at.resize(count)
	out_at.resize(count)
	for bone: String in index:
		if rests.has(bone):
			rest[index[bone]] = rests[bone].basis.get_rotation_quaternion()
	for i in TORSO.size():
		_torso.append(index[TORSO[i]])
		if i > 0:
			_spine.append(rests[TORSO[i]].origin - rests[TORSO[i - 1]].origin)
	_shoulders = index["shoulders"]
	_head = index["head"]
	for side: String in ["L", "R"]:
		limbs.append(_new_limb(index, rests, "hips", ["thigh_", "shin_", "foot_"], side))
		limbs.append(_new_limb(index, rests, "shoulders", ["upper_arm_", "forearm_", "hand_"], side))


func _new_limb(index: Dictionary, rests: Dictionary, holder: String, bones: Array, side: String) -> Limb:
	var limb := Limb.new()
	var joints: Array[Vector3] = []
	for bone: String in bones:
		limb.bones.append(index[bone + side])
		joints.append(rests[bone + side].origin)
	limb.holder = index[holder]
	limb.hang = joints[0] - rests[holder].origin
	limb.parts = [joints[1] - joints[0], joints[2] - joints[1]]
	limb.length = limb.parts[0].length() + limb.parts[1].length()
	for i in 2:
		var way := rest[limb.bones[i]].inverse() * limb.parts[i].normalized()
		limb.along.append(way * way)
	limb.aside = 1.0 if side == "L" else -1.0
	limb.is_arm = holder == "shoulders"
	limb.bend = Vector3(-0.48 * limb.aside, -0.78, -0.4) if limb.is_arm else Vector3(0.0, -0.4, 0.9)
	if limb.is_arm:
		# Some models have their wrist right at the hand and others further up the arm. It has to be this much closer
		# to the fingers than the game's while holding something, so that everyone's fist is around it.
		var over := limb.parts[1].length() - limb.parts[0].length() * GRIP
		limb.end = limb.parts[1].normalized() * over if over > 0.01 else Vector3.ZERO
		for part in TWISTS.size():
			for bone: String in TWISTS[part]:
				limb.twists[part].append(index[bone + "_" + side])
				limb.shares[part].append(TWISTS[part][bone])
	else:
		limb.end = Vector3(0.0, joints[2].y - GAME_ANKLE, 0.0)
	return limb


## True while only the game's pose decides how this body stands.
func is_settled() -> bool:
	return not fresh and drunk <= 0.0 and _reach == _wanted and _grip[0] == float(busy[0]) and _grip[1] == float(busy[1])


## Nothing comes off these characters: the game removes a limb by shrinking its bone, so undo that. It also stops
## moving such a limb. An arm then hangs down beside the body, and a lower leg goes on in the direction of the thigh
## and sinks to the floor. watched: the bones that count for where the floor is.
func keep_together(watched: PackedInt32Array) -> void:
	for limb in limbs:
		var from := 0 if limb.is_arm else 1 # the game takes legs off at the knee
		if not limb.bones[from] in gone:
			continue
		var ground := INF # as low as the rest of the body
		for i in watched:
			if not i in gone:
				ground = minf(ground, game_at[i].dot(up))
		var body := game_turn[limb.holder if limb.is_arm else limb.bones[0]]
		var turn := body
		var at := game_at[limb.bones[from]]
		for i in range(from, 2):
			var line := limb.parts[i]
			var way := (body * line.normalized() - up * LIMP).normalized()
			if limb.is_arm:
				way = body * (Vector3(0.2 * limb.aside, -1.0, 0.0) if i == 0 else Vector3(0.1 * limb.aside, -1.0, 0.25)).normalized()
			way = _above(ground, at, way, line.length(), body)
			turn = Quaternion(body * line.normalized(), way) * body
			game_at[limb.bones[i]] = at
			game_turn[limb.bones[i]] = turn
			at += way * line.length()
		game_at[limb.bones[2]] = at
		game_turn[limb.bones[2]] = turn


## The same direction, but turned up so far that its end stays above the ground.
func _above(ground: float, from: Vector3, way: Vector3, length: float, body: Quaternion) -> Vector3:
	var lowest := clampf((ground - from.dot(up)) / length, -1.0, 0.0)
	if way.dot(up) >= lowest:
		return way
	var level := way - up * way.dot(up)
	if level.length() < 0.05: # straight down: the knee bends backwards
		level = body * Vector3.FORWARD
		level -= up * level.dot(up)
	return level.normalized() * sqrt(1.0 - lowest * lowest) + up * lowest


## Someone drunk can't hold their head still. It only turns on the neck, so it stays where the game has it.
func loll(awake: bool, t: float) -> void:
	drunk = move_toward(drunk, 1.0 if awake else 0.0, delta)
	var aside := 0.17 * sin(t * 1.15) + 0.05 * sin(t * 2.9 + 1.0)
	var down := 0.09 + 0.10 * sin(t * 0.8 + 0.6)
	var around := 0.10 * sin(t * 0.55)
	var body := game_turn[_shoulders]
	var turn := Quaternion(Vector3.UP, around * drunk) * Quaternion(Vector3.BACK, aside * drunk) * Quaternion(Vector3.RIGHT, down * drunk)
	game_turn[_head] = body * turn * body.inverse() * game_turn[_head]


## From game to out.
func solve() -> void:
	var at := game_at[_head]
	for i in range(_torso.size() - 1, -1, -1):
		var bone := _torso[i]
		if i < _spine.size():
			at -= game_turn[bone] * _spine[i]
		out_at[bone] = at
		out_turn[bone] = game_turn[bone]
	var down := game_turn[_shoulders] * Vector3.DOWN
	for side in 2:
		_pose_leg(limbs[side * 2])
		_pose_arm(limbs[side * 2 + 1], side, down)


func _pose_leg(leg: Limb) -> void:
	var foot := leg.bones[2]
	var start := out_at[leg.holder] + game_turn[leg.holder] * leg.hang
	var goal := game_at[foot] + game_turn[foot] * leg.end
	# Knees bend as much as the game's, unless the leg would have to change its length too much for that.
	var hip := game_at[leg.bones[0]]
	var knee := game_at[leg.bones[1]]
	var ankle := game_at[foot]
	var bend := hip.distance_to(ankle) / maxf(hip.distance_to(knee) + knee.distance_to(ankle), 0.01)
	leg.stretch = clampf(maxf(start.distance_to(goal), 0.01) / maxf(bend * leg.length, 0.01), 0.92, 1.08)
	_place(leg, start, goal, Vector3.ZERO)


func _pose_arm(arm: Limb, side: int, down: Vector3) -> void:
	var upper := arm.bones[0]
	var hand := arm.bones[2]
	var start := out_at[arm.holder] + game_turn[arm.holder] * arm.hang
	var goal := game_at[hand]
	_wanted[side] = 1.0 if busy[side] else 1.0 - smoothstep(HANGING.x, HANGING.y, (goal - game_at[upper]).normalized().dot(down))
	var step := 1.0 if fresh else delta * 6.0
	_grip[side] = move_toward(_grip[side], float(busy[side]), step)
	_reach[side] = move_toward(_reach[side], _wanted[side], step)
	var grip := _grip[side]
	var relaxed := start + game_turn[upper] * arm.parts[0] + game_turn[arm.bones[1]] * arm.parts[1]
	goal = relaxed.lerp(goal + game_turn[hand] * arm.end * grip, _reach[side])
	start += (goal - start).limit_length(clampf(start.distance_to(goal) - arm.length, 0.0, SHOULDER_REACH))
	start -= (goal - start).normalized() * clampf(CLOSE - start.distance_to(goal), 0.0, SHOULDER_BACK) * grip
	arm.stretch = 1.0
	_place(arm, start, goal, down * ELBOW_DROP * grip)
	_twist(arm, 0, arm.holder, upper)
	_twist(arm, 1, arm.bones[1], hand)


## Places a limb from start to goal, bending the same way as the game's.
func _place(limb: Limb, start: Vector3, goal: Vector3, drop: Vector3) -> void:
	var upper := limb.bones[0]
	var lower := limb.bones[1]
	var end := limb.bones[2]
	var line := goal - start
	var distance := maxf(line.length(), 0.01)
	var along := line / distance if line.length() > 0.01 else Vector3.DOWN
	limb.stretch = maxf(limb.stretch, distance / (limb.length * 0.9995))
	var a := limb.parts[0].length() * limb.stretch
	var b := limb.parts[1].length() * limb.stretch

	var game_along := (game_at[end] - game_at[upper]).normalized()
	var pole := (game_at[lower] - game_at[upper]).slide(game_along)
	# In a straight arm, such as one held out to grab something, that is only noise and the elbow would shake.
	var clear := smoothstep(STRAIGHT.x, STRAIGHT.y, pole.length())
	pole = pole.slide(along).normalized() * clear + (game_turn[upper] * limb.bend).slide(along).normalized() * (1.0 - clear)
	pole = pole.normalized()
	if drop != Vector3.ZERO:
		pole = (pole + drop).slide(along).normalized()
	var near := clampf((a * a - b * b + distance * distance) / (2.0 * distance), -a, a)
	var joint := start + along * near + pole * sqrt(maxf(a * a - near * near, 0.0))

	out_at[upper] = start
	out_at[lower] = joint
	out_at[end] = goal
	out_turn[upper] = _aim(game_turn[upper], limb.parts[0], joint - start)
	out_turn[lower] = _aim(game_turn[lower], limb.parts[1], goal - joint)
	out_turn[end] = game_turn[end]


## Adds the smallest turn that makes this limb part point the wanted way.
static func _aim(turn: Quaternion, rest_line: Vector3, wanted: Vector3) -> Quaternion:
	var now := (turn * rest_line).normalized()
	var to := wanted.normalized()
	return Quaternion(now, to) * turn if now.is_normalized() and to.is_normalized() else turn


## Shares how far the second bone is rolled against the first, around this part of the arm, among the extra bones on it.
func _twist(arm: Limb, part: int, first: int, second: int) -> void:
	var q := out_turn[first].inverse() * out_turn[second]
	var roll := wrapf(2.0 * atan2(Vector3(q.x, q.y, q.z).dot(arm.parts[part].normalized()), q.w), -PI, PI)
	var last := arm.rolls[part]
	if absf(roll) > 2.6 and roll * last < 0.0 and absf(last) > 1.5:
		roll -= TAU * signf(roll)
	arm.rolls[part] = roll
	var base := arm.bones[part]
	var at := out_at[base]
	var turn := out_turn[base]
	var line := (out_at[arm.bones[part + 1]] - at).normalized()
	var twists := arm.twists[part]
	var shares := arm.shares[part]
	for i in twists.size():
		out_at[twists[i]] = at
		out_turn[twists[i]] = Quaternion(line, roll * shares[i]) * turn if line.is_normalized() else turn


## How much longer each axis of a bone in this part of the limb is.
static func get_scale(limb: Limb, part: int) -> Vector3:
	var more := Vector3.ONE + limb.along[part] * (limb.stretch * limb.stretch - 1.0)
	return Vector3(sqrt(more.x), sqrt(more.y), sqrt(more.z))
