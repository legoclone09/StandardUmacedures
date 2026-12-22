extends RefCounted
## One character's model.umr (written by tools/model_file.py): compressed arrays the engine takes as they are, so
## loading is quick and can happen on another thread. Nothing here ever waits for that thread; see get_mesh().

const START := 20 # "UMR2", then packed and real size of the header and of the arrays
const HIDDEN := "accessory:" # surfaces that come off with the helmet
const BLUSH := "uma_blush" # a picture without a surface of its own: red cheeks to put over a face

var id := ""
var header: Dictionary = {}
var textures: Dictionary = {} # surface name -> Texture2D

var _folder := ""
var _load_texture: Callable
var _meshes: Dictionary = {} # "uma_body" | "uma_head" | "uma_hair" | "uma_drunk" | "uma_accessories" -> ArrayMesh
var _skins: Dictionary = {}
var _lock := Mutex.new()


func open(character: String, folder: String, load_texture: Callable) -> bool:
	id = character
	_folder = folder
	_load_texture = load_texture
	var file := FileAccess.open(folder.path_join("model.umr"), FileAccess.READ)
	if file == null:
		return false
	var start := file.get_buffer(START)
	if start.size() < START or start.slice(0, 4).get_string_from_ascii() != "UMR2":
		return false
	var text := file.get_buffer(start.decode_u32(4)).decompress(start.decode_u32(8), FileAccess.COMPRESSION_ZSTD)
	var parsed: Variant = JSON.parse_string(text.get_string_from_utf8())
	if not parsed is Dictionary or not (parsed as Dictionary).has("meshes"):
		return false
	header = parsed
	return true


## Loads everything ahead of time. Safe on a worker thread.
func preload_all() -> void:
	if not _is_ready():
		_build()


func get_mesh(slot: String) -> ArrayMesh:
	# If the worker is still busy with this one, build it here too: waiting for a thread that may need the main
	# thread to finish could freeze the game.
	if not _is_ready():
		_build()
	return _meshes.get(slot)


## Bind poses by bone name. Names follow the game's skeleton, which writes "hand.L" where the file has "hand_L".
func get_skin(skeleton: Skeleton3D) -> Skin:
	var key := skeleton.get_bone_count()
	if not _skins.has(key):
		var real := {}
		for i in skeleton.get_bone_count():
			real[skeleton.get_bone_name(i).replace(".", "_")] = skeleton.get_bone_name(i)
		var skin := Skin.new()
		for bone: Dictionary in header["bones"]:
			skin.add_named_bind(real.get(bone["name"], bone["name"]), rest_of(bone).affine_inverse())
		_skins[key] = skin
	return _skins[key]


func get_rest(bone_name: String) -> Transform3D:
	for bone: Dictionary in header["bones"]:
		if bone["name"] == bone_name:
			return rest_of(bone)
	return Transform3D.IDENTITY


static func rest_of(bone: Dictionary) -> Transform3D:
	var r: Array = bone["rest"]
	return Transform3D(Basis(Vector3(r[0], r[1], r[2]), Vector3(r[3], r[4], r[5]), Vector3(r[6], r[7], r[8])), Vector3(r[9], r[10], r[11]))


func _is_ready() -> bool:
	_lock.lock()
	var ready := not _meshes.is_empty()
	_lock.unlock()
	return ready


func _build() -> void:
	var data := FileAccess.get_file_as_bytes(_folder.path_join("model.umr"))
	var size := data.decode_u32(16) if data.size() > START else 0
	if size > 0:
		data = data.slice(START + data.decode_u32(4)).decompress(size, FileAccess.COMPRESSION_ZSTD)
	if size == 0 or data.size() != size:
		push_error("[StandardUmacedures] can't read %s" % _folder)
		return
	var made := {}
	var found := {}
	for slot: String in header["meshes"]:
		var mesh := ArrayMesh.new()
		var tracks: Array = header["tracks"] if slot == "uma_head" else ["uma_talk"] if slot == "uma_drunk" else []
		mesh.blend_shape_mode = Mesh.BLEND_SHAPE_MODE_NORMALIZED # whole shapes, not offsets
		for track: String in tracks:
			mesh.add_blend_shape(track)
		for surface: Dictionary in header["meshes"][slot]:
			var arrays := []
			arrays.resize(Mesh.ARRAY_MAX)
			arrays[Mesh.ARRAY_VERTEX] = _part(data, surface["pos"]).to_vector3_array()
			arrays[Mesh.ARRAY_NORMAL] = _part(data, surface["nor"]).to_vector3_array()
			arrays[Mesh.ARRAY_TEX_UV] = _part(data, surface["uv"]).to_vector2_array()
			if surface.has("uv2"):
				arrays[Mesh.ARRAY_TEX_UV2] = _part(data, surface["uv2"]).to_vector2_array()
			arrays[Mesh.ARRAY_BONES] = _part(data, surface["bones"]).to_int32_array()
			arrays[Mesh.ARRAY_WEIGHTS] = _part(data, surface["weights"]).to_float32_array()
			arrays[Mesh.ARRAY_INDEX] = _part(data, surface["index"]).to_int32_array()
			var shapes: Array[Array] = []
			for track: String in tracks:
				var shape := []
				shape.resize(Mesh.ARRAY_MAX)
				var moved: Variant = surface["shapes"].get(track)
				shape[Mesh.ARRAY_VERTEX] = arrays[Mesh.ARRAY_VERTEX] if moved == null else _part(data, moved).to_vector3_array()
				shape[Mesh.ARRAY_NORMAL] = arrays[Mesh.ARRAY_NORMAL]
				shapes.append(shape)
			mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays, shapes)
			var surface_name: String = surface["name"]
			mesh.surface_set_name(mesh.get_surface_count() - 1, surface_name)
			var image: Variant = header["textures"].get(surface_name.trim_prefix(HIDDEN))
			if image is String and not found.has(surface_name):
				found[surface_name] = _load_texture.call(image)
		made[slot] = mesh
	if header["textures"].has(BLUSH):
		found[BLUSH] = _load_texture.call(header["textures"][BLUSH])
	_lock.lock()
	if _meshes.is_empty():
		textures = found
		_meshes = made
	_lock.unlock()


static func _part(data: PackedByteArray, at: Array) -> PackedByteArray:
	return data.slice(int(at[0]), int(at[0]) + int(at[1]))
