extends RefCounted
## Loads the pictures from the .ump files made by tools/pack.py. Each holds all pictures of one uma, compressed together
## because many are nearly the same; "shared.ump" has those that several umas use. They are BC7 .dds files, which is the
## form the graphics card uses. Everything here may be called from any thread.
## A picture that can't be used is left out with a warning.

const TAG := "[StandardUmacedures]"
const START := 12 # "UMP1", then the size of the list and the unpacked size of the pictures
const HEADER_SIZE := 148 # "DDS " + the 124 byte header + the 20 byte DX10 header
const MAX_SIZE := 16384
const MAX_BYTES := 1 << 29
const DXGI_BC7 := [98, 99] # linear and sRGB; Godot has one format for both and the material decides

static var _packs := {} # picture -> the file it is in
static var _cache := {} # picture -> ImageTexture
static var _lock := Mutex.new()


## Looks up what is in which file. Call this once, before anything is loaded.
static func open(folder: String) -> void:
	for file in DirAccess.get_files_at(folder):
		if file.get_extension() == "ump":
			var path := folder.path_join(file)
			for picture: Array in _read_list(FileAccess.open(path, FileAccess.READ), path):
				_packs[picture[0]] = path


## Loads the whole file with this picture, so the uma's others are ready too.
static func load_texture(picture: String) -> Texture2D:
	_lock.lock()
	var texture: Texture2D = _cache.get(picture)
	_lock.unlock()
	if texture != null:
		return texture
	if not _packs.has(picture):
		_warn(picture, "is in none of the .ump files")
		return null
	# Not locked while loading: the main thread must never wait for a worker's file or upload. If two
	# threads load the same file at once, the first result is kept and the other one is dropped.
	var found := _load_pack(_packs[picture])
	_lock.lock()
	_cache.merge(found)
	texture = _cache.get(picture)
	_lock.unlock()
	return texture


static func _load_pack(path: String) -> Dictionary:
	var found := {}
	if not RenderingServer.has_os_feature("bptc"):
		_warn(path, "this graphics card can't show BC7 textures")
		return found
	var file := FileAccess.open(path, FileAccess.READ)
	var list := _read_list(file, path)
	if list.is_empty():
		return found
	var at := file.get_position()
	file.seek(8)
	var size := file.get_32()
	file.seek(at)
	var data := file.get_buffer(file.get_length() - at).decompress(size, FileAccess.COMPRESSION_ZSTD) if size <= MAX_BYTES else PackedByteArray()
	if data.is_empty() or data.size() != size:
		_warn(path, "could not be unpacked")
		return found
	at = 0
	for picture: Array in list:
		var image := _read_dds(data.slice(at, at + int(picture[1])), "%s in %s" % [picture[0], path])
		at += int(picture[1])
		if image != null:
			found[picture[0]] = ImageTexture.create_from_image(image)
	return found


## The names and sizes of the pictures in a file, in order. Leaves the file at the start of the pictures.
static func _read_list(file: FileAccess, path: String) -> Array:
	if file == null:
		_warn(path, error_string(FileAccess.get_open_error()))
		return []
	var start := file.get_buffer(START)
	if start.size() < START or start.slice(0, 4).get_string_from_ascii() != "UMP1":
		_warn(path, "not a UMP1 file")
		return []
	var list: Variant = JSON.parse_string(file.get_buffer(start.decode_u32(4)).get_string_from_utf8())
	if not list is Array:
		_warn(path, "has a damaged list")
		return []
	return list


static func _read_dds(dds: PackedByteArray, path: String) -> Image:
	var header := dds.slice(0, HEADER_SIZE)
	if header.size() < HEADER_SIZE or header.slice(0, 4).get_string_from_ascii() != "DDS " \
			or header.decode_u32(4) != 124 or header.slice(84, 88).get_string_from_ascii() != "DX10":
		return _warn(path, "not a DDS file with a DX10 header")
	if not header.decode_u32(128) in DXGI_BC7 or header.decode_u32(132) != 3 or header.decode_u32(140) != 1:
		return _warn(path, "not a single 2D texture in BC7 format")
	var height := header.decode_u32(12)
	var width := header.decode_u32(16)
	var levels := header.decode_u32(28)
	if width < 4 or height < 4 or width > MAX_SIZE or height > MAX_SIZE or width % 4 != 0 or height % 4 != 0:
		return _warn(path, "bad size %dx%d" % [width, height])
	# Godot accepts either no mipmaps or all of them, down to 1x1.
	var all_levels := 1
	while maxi(width, height) >> all_levels > 0:
		all_levels += 1
	if levels != all_levels:
		return _warn(path, "has %d mipmap levels instead of %d" % [levels, all_levels])
	var expected := 0
	for i in levels:
		expected += ((maxi(width >> i, 1) + 3) >> 2) * ((maxi(height >> i, 1) + 3) >> 2) * 16
	if dds.size() != HEADER_SIZE + expected:
		return _warn(path, "is %d bytes long instead of %d" % [dds.size(), HEADER_SIZE + expected])
	var image := Image.create_from_data(width, height, true, Image.FORMAT_BPTC_RGBA, dds.slice(HEADER_SIZE))
	if image == null or image.is_empty():
		return _warn(path, "was refused by the engine")
	return image


static func _warn(path: String, why: String) -> Image:
	push_warning("%s %s: %s" % [TAG, path, why])
	return null
