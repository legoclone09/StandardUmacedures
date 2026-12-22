extends RefCounted
## Loads the .umt files made by tools/pack.py: a BC7 .dds file, compressed with zstd. Unpacking gives back exactly the
## same picture, in the form the graphics card uses. Everything here may be called from any thread.
## Returns null (with a warning) for anything it can't use, so the caller can fall back to a PNG.

const TAG := "[StandardUmacedures]"
const HEADER_SIZE := 148 # "DDS " + the 124 byte header + the 20 byte DX10 header
const MAX_SIZE := 16384
const MAX_BYTES := 1 << 29
const DXGI_BC7 := [98, 99] # linear and sRGB; Godot has one format for both and the material decides

static var _cache := {} # path -> ImageTexture
static var _lock := Mutex.new()


static func load_texture(path: String) -> Texture2D:
	_lock.lock()
	var texture: Texture2D = _cache.get(path)
	_lock.unlock()
	if texture != null:
		return texture
	# Not locked while loading: the main thread must never wait for a worker's file or upload. If two
	# threads load the same file at once, the first result is kept and the other one is dropped.
	var image := load_image(path)
	if image == null:
		return null
	texture = ImageTexture.create_from_image(image)
	if texture == null:
		push_warning("%s could not create a texture from %s" % [TAG, path])
		return null
	_lock.lock()
	if _cache.has(path):
		texture = _cache[path]
	else:
		_cache[path] = texture
	_lock.unlock()
	return texture


## Forgets the cached textures. Those still used by a material stay alive until it lets go of them.
static func clear() -> void:
	_lock.lock()
	var old := _cache
	_cache = {}
	_lock.unlock()
	old.clear()


static func load_image(path: String) -> Image:
	if not RenderingServer.has_os_feature("bptc"):
		return _fail(path, "this graphics card can't show BC7 textures")
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return _fail(path, error_string(FileAccess.get_open_error()))
	var start := file.get_buffer(8)
	if start.size() < 8 or start.slice(0, 4).get_string_from_ascii() != "UMT1":
		return _fail(path, "not a UMT1 file")
	var size := start.decode_u32(4)
	if size <= HEADER_SIZE or size > MAX_BYTES:
		return _fail(path, "has a bad size")
	var dds := file.get_buffer(file.get_length() - 8).decompress(size, FileAccess.COMPRESSION_ZSTD)
	if dds.size() != size:
		return _fail(path, "could not be unpacked")
	var header := dds.slice(0, HEADER_SIZE)
	if header.size() < HEADER_SIZE or header.slice(0, 4).get_string_from_ascii() != "DDS " \
			or header.decode_u32(4) != 124 or header.slice(84, 88).get_string_from_ascii() != "DX10":
		return _fail(path, "not a DDS file with a DX10 header")
	if not header.decode_u32(128) in DXGI_BC7 or header.decode_u32(132) != 3 or header.decode_u32(140) != 1:
		return _fail(path, "not a single 2D texture in BC7 format")
	var height := header.decode_u32(12)
	var width := header.decode_u32(16)
	var levels := header.decode_u32(28)
	if width < 4 or height < 4 or width > MAX_SIZE or height > MAX_SIZE or width % 4 != 0 or height % 4 != 0:
		return _fail(path, "bad size %dx%d" % [width, height])
	# Godot accepts either no mipmaps or all of them, down to 1x1.
	var all_levels := 1
	while maxi(width, height) >> all_levels > 0:
		all_levels += 1
	if levels != all_levels:
		return _fail(path, "has %d mipmap levels instead of %d" % [levels, all_levels])
	var expected := 0
	for i in levels:
		expected += ((maxi(width >> i, 1) + 3) >> 2) * ((maxi(height >> i, 1) + 3) >> 2) * 16
	if size != HEADER_SIZE + expected:
		return _fail(path, "is %d bytes long instead of %d" % [size, HEADER_SIZE + expected])
	var image := Image.create_from_data(width, height, true, Image.FORMAT_BPTC_RGBA, dds.slice(HEADER_SIZE))
	if image == null or image.is_empty():
		return _fail(path, "was refused by the engine")
	return image


static func _fail(path: String, why: String) -> Image:
	push_warning("%s %s: %s" % [TAG, path, why])
	return null
