extends Node
## Customize only draws the character inside a panel. This draws the same picture up to the edges of the window, behind
## the buttons. The camera itself stays exactly the game's, so everyone stands in the same place at the same size, and
## tall ears may end outside the window. It stays that way for the game's own people too: the picture is empty for a
## moment whenever its size changes, which would blink on every switch.

const HANDLER := &"_on_preview_viewportcontainer_gui_input"
const HOLD := 3 # frames

var _menu: Node
var _camera: Camera3D
var _picture: SubViewportContainer
var _panel: Control # the game's frame around the picture; it takes over the mouse
var _vanilla := {} # what to put back


func setup(menu: Node) -> void:
	_menu = menu
	_camera = menu.get("ViewportCamera") as Camera3D
	_picture = menu.get_node_or_null("preview/preview_viewportcontainer") as SubViewportContainer
	var known := _camera != null and _picture != null and _menu.has_method(HANDLER) and _picture.stretch and _picture.get_parent() is Control \
		and _camera.projection != Camera3D.PROJECTION_ORTHOGONAL and _camera.keep_aspect == Camera3D.KEEP_HEIGHT
	set_process(known)
	if known:
		_panel = _picture.get_parent()


func _exit_tree() -> void:
	if _vanilla.is_empty() or not is_instance_valid(_picture) or not is_instance_valid(_camera):
		return
	_picture.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_picture.mouse_filter = _vanilla["mouse"]
	if _panel.gui_input.is_connected(_menu.get(HANDLER)):
		_panel.gui_input.disconnect(_menu.get(HANDLER))
	RenderingServer.canvas_item_set_draw_index(_panel.get_canvas_item(), _panel.get_index())
	_camera.projection = Camera3D.PROJECTION_PERSPECTIVE
	_camera.size = _vanilla["size"]
	_camera.frustum_offset = Vector2.ZERO


func _process(_delta: float) -> void:
	if not is_instance_valid(_camera) or not is_instance_valid(_panel) or _panel.size.y < 1.0:
		return
	_enlarge()
	var pixel := 2.0 * _camera.near * tan(deg_to_rad(_camera.fov) * 0.5) / _panel.size.y # one pixel, measured where the view starts
	var above := -_picture.position.y
	var below := _picture.size.y - _panel.size.y - above
	var left := -_picture.position.x
	var right := _picture.size.x - _panel.size.x - left
	# The same view as before, continued on each side. The game's zoom (fov) is left alone, because it counts with it.
	_camera.size = pixel * _picture.size.y
	_camera.frustum_offset = Vector2(right - left, above - below) * 0.5 * pixel


## When clothes are swapped, the game shows nobody at first and then someone blank. The last picture stays until the new
## one is complete.
func hold_picture() -> void:
	var world := _camera.get_viewport() as SubViewport
	var before := world.render_target_update_mode
	if before == SubViewport.UPDATE_DISABLED:
		return
	world.render_target_update_mode = SubViewport.UPDATE_DISABLED
	for i in HOLD:
		await get_tree().process_frame
	world.render_target_update_mode = before


## Checked every frame, because the window can change size.
func _enlarge() -> void:
	if _camera.projection != Camera3D.PROJECTION_FRUSTUM:
		if _vanilla.is_empty():
			_vanilla = {"mouse": _picture.mouse_filter, "size": _camera.size}
		_camera.projection = Camera3D.PROJECTION_FRUSTUM
		# Clicks go to the panel, which still has its old size, so the picture never gets in the way of a button.
		_picture.mouse_filter = Control.MOUSE_FILTER_IGNORE
		if not _panel.gui_input.is_connected(_menu.get(HANDLER)):
			_panel.gui_input.connect(_menu.get(HANDLER))
		RenderingServer.canvas_item_set_draw_index(_panel.get_canvas_item(), -1)
	var window := _panel.get_global_transform().affine_inverse() * _panel.get_viewport_rect()
	if not _picture.position.is_equal_approx(window.position) or not _picture.size.is_equal_approx(window.size):
		_picture.set_anchors_preset(Control.PRESET_TOP_LEFT)
		_picture.position = window.position
		_picture.size = window.size
