extends RefCounted
## One outfit's model. A .umr file (written by tools/model_file.py) has all outfits of one uma: compressed arrays the
## engine takes as they are, so loading is quick and can happen on another thread. Nothing here ever waits for that
## thread; see get_mesh().

const START := 20 # "UMR3", then packed and real size of the headers and of the arrays
const HIDDEN := "accessory:" # surfaces that come off with the helmet

static var _files := {} # id -> the file it is in
static var _headers := {} # id -> header

var id := ""
var header: Dictionary = {}
var textures: Dictionary = {} # surface name -> Texture2D

var _path := ""
var _load_texture: Callable
var _meshes: Dictionary = {} # "uma_body" | "uma_head" | "uma_hair" | "uma_drunk" | "uma_drink" | "uma_accessories" -> ArrayMesh
var _skins: Dictionary = {}
var _lock := Mutex.new()


## Looks up what is in which file. Call this once, before anyone is opened.
static func find_all(folder: String) -> void:
	for file_name in DirAccess.get_files_at(folder):
		if file_name.get_extension() != "umr":
			continue
		var path := folder.path_join(file_name)
		var file := FileAccess.open(path, FileAccess.READ)
		var start := file.get_buffer(START) if file != null else PackedByteArray()
		if start.size() < START or start.slice(0, 4).get_string_from_ascii() != "UMR3":
			push_error("[StandardUmacedures] can't read %s" % path)
			continue
		var text := file.get_buffer(start.decode_u32(4)).decompress(start.decode_u32(8), FileAccess.COMPRESSION_ZSTD)
		var headers: Variant = JSON.parse_string(text.get_string_from_utf8())
		if headers is Dictionary:
			_headers.merge(headers)
			for outfit: String in headers:
				_files[outfit] = path


func open(outfit: String, load_texture: Callable) -> bool:
	if not _files.has(outfit) or not _headers[outfit].has("meshes"):
		return false
	id = outfit
	header = _headers[outfit]
	_path = _files[outfit]
	_load_texture = load_texture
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
	var data := FileAccess.get_file_as_bytes(_path)
	var size := data.decode_u32(16) if data.size() > START else 0
	if size > 0:
		data = data.slice(START + data.decode_u32(4)).decompress(size, FileAccess.COMPRESSION_ZSTD)
	if size == 0 or data.size() != size:
		push_error("[StandardUmacedures] can't read %s" % _path)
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
	_lock.lock()
	if _meshes.is_empty():
		textures = found
		_meshes = made
	_lock.unlock()


static func _part(data: PackedByteArray, at: Array) -> PackedByteArray:
	return data.slice(int(at[0]), int(at[0]) + int(at[1]))
