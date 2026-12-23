extends VBoxContainer
## The list of Umamusume in the Customize screen, in the empty space on the right. It is built from the game's own tiles
## and buttons, and each team only shows its own umas. The clothes on the left stay as they are: that is what players
## without the mod see. APPLY CHANGES saves the choice in the eye colour, see mod.gd.

const TILE := preload("res://main/cosmetic_selector_button.tscn")
const BUTTON := preload("res://interface/custom_button.tscn")
const HEADINGS := {1: "Stallions", 2: "Mares"}
const GREY := Color(0.5, 0.5, 0.5)
const PORTRAIT := 64.0 # five fit in a row, also next to a scroll bar
const WIDEST := 660.0
const MOST_ROWS := 4.5 # of portraits; with more, the list scrolls, and the half row shows that it does

var _mod: Node
var _menu: Control
var preview: Node # preview.gd
var _chosen := {} # team -> code, 0 = nobody
var _tiles := {} # team -> {uma: tile}
var _lists := {} # team -> the list with those tiles
var _heading: Label
var _name: Label
var _note: Label
var _outfits: FlowContainer
var _outfit_name: Label
var _outfit_note: Label
var _about_outfit: Array[Control] = []
var _remove: Button


## False if the game's screen isn't built the way this needs.
func setup(menu: Control, mod: Node) -> bool:
	_menu = menu
	_mod = mod
	var apply := menu.get_node_or_null("apply_changes_button") as Button
	if apply == null or not menu.get("Tabs") is TabContainer or not menu.has_method("_on_tab_container_tab_changed") or menu.get_node_or_null("preview") == null:
		return false
	name = "StandardUmaceduresPicker"
	mouse_filter = Control.MOUSE_FILTER_IGNORE # the gaps still turn the character
	_heading = _add_label()
	for team: int in HEADINGS:
		_chosen[team] = mod.get_pick(SaveSystem.pref_eye_colors[team - 1], team)
		_add_umas(team)
	_name = _add_label()
	_note = _add_label(GREY)
	add_child(HSeparator.new())
	_outfits = FlowContainer.new()
	_outfits.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_outfits)
	_outfit_name = _add_label()
	_outfit_note = _add_label(GREY)
	var line := HSeparator.new()
	add_child(line)
	_about_outfit = [_outfits, _outfit_name, _outfit_note, line]
	_remove = BUTTON.instantiate()
	_remove.text = "REMOVE UMA"
	_remove.custom_minimum_size = Vector2(192.0, 32.0)
	_remove.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_remove.pressed.connect(_pick.bind(0))
	add_child(_remove)
	menu.add_child(self)
	menu.resized.connect(_place)
	menu.Tabs.tab_changed.connect(_on_team_changed)
	for tab: CustomizeTab in menu.Tabs.get_children():
		var info := tab.get_node_or_null("faction_description") as Control # opens in the same place
		if info != null:
			info.visibility_changed.connect(_show)
	apply.pressed.connect(_save) # after the game's own, which was connected first
	_place()
	_show()
	return true


## Who is picked for this team; 0 for nobody.
func get_code(team: int) -> int:
	return _chosen.get(team, 0)


func _add_label(colour := Color.WHITE) -> Label:
	var label := Label.new()
	label.modulate = colour
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(label)
	return label


func _add_umas(team: int) -> void:
	var list := ScrollContainer.new()
	list.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	list.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(list)
	_lists[team] = list
	var row := FlowContainer.new()
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	list.add_child(row)
	row.minimum_size_changed.connect(_fit.bind(list, row))
	_tiles[team] = {}
	var umas: Dictionary = _mod.get_umas(team)
	for uma: String in umas:
		var tile := _add_tile(row, _tiles[team].size(), _mod.get_portrait(uma))
		tile.pressed.connect(_pick_uma.bind(uma))
		tile.mouse_entered.connect(_show_name.bind(umas[uma][0]["name"]))
		tile.mouse_exited.connect(_show)
		_tiles[team][uma] = tile


## As high as its portraits, up to MOST_ROWS of them.
func _fit(list: ScrollContainer, row: FlowContainer) -> void:
	var gap := row.get_theme_constant(&"v_separation")
	var most := MOST_ROWS * (PORTRAIT + gap)
	var height := row.get_combined_minimum_size().y
	list.custom_minimum_size.y = minf(height, most)
	list.mouse_filter = Control.MOUSE_FILTER_PASS if height > most else Control.MOUSE_FILTER_IGNORE # needs it for the wheel


## Whose portrait the mouse is on.
func _show_name(uma: String) -> void:
	_name.text = uma


## One of the game's own tiles, with a number or a picture.
func _add_tile(row: Control, number: int, picture: Texture2D = null) -> Button:
	var tile: Button = TILE.instantiate()
	row.add_child(tile)
	tile.setup(CosmeticReference.TYPES.TOP, number)
	tile.pressed.connect(_play_sound)
	if picture == null:
		return tile
	tile.flat = true
	tile.custom_minimum_size = Vector2(PORTRAIT, PORTRAIT)
	for part in tile.get_children():
		if part is CanvasItem:
			part.visible = false
	var portrait := TextureRect.new()
	portrait.texture = picture
	portrait.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	portrait.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED # stays round
	portrait.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	portrait.mouse_filter = Control.MOUSE_FILTER_IGNORE
	portrait.set_anchors_preset(Control.PRESET_FULL_RECT)
	tile.add_child(portrait)
	return tile


func _team() -> int:
	return _menu.Tabs.get_current_tab_control().team


func _play_sound() -> void:
	var sound: Node = _menu.Tabs.get_current_tab_control().get_node_or_null("equip_sfx")
	if sound != null:
		sound.play()


## In the same kind of outfit as before, if this uma has it.
func _pick_uma(uma: String) -> void:
	var outfits: Array = _mod.get_umas(_team())[uma]
	var before: Dictionary = _mod.get_character(get_code(_team()))
	var next: Dictionary = outfits[0]
	for outfit: Dictionary in outfits:
		if outfit["outfit"] == before.get("outfit"):
			next = outfit
	_pick(next["code"])


func _pick(code: int) -> void:
	var changed: bool = code != get_code(_team())
	_chosen[_team()] = code
	_show()
	if changed and is_instance_valid(_menu.human):
		preview.hold_picture()
		_menu._on_tab_container_tab_changed(_menu.Tabs.current_tab) # dresses them again


func _on_team_changed(_tab: int) -> void:
	_show()
	if _chosen.values().any(func(code: int) -> bool: return code != 0):
		preview.hold_picture()


func _show() -> void:
	var team := _team()
	var tab: Node = _menu.Tabs.get_current_tab_control()
	var info := tab.get_node_or_null("faction_description") as Control
	visible = not _tiles.get(team, {}).is_empty() and (info == null or not info.visible)
	if not visible:
		return
	var now: Dictionary = _mod.get_character(get_code(team))
	_heading.text = HEADINGS[team]
	for other: int in _lists:
		_lists[other].visible = other == team
	for uma: String in _tiles[team]:
		_tiles[team][uma].button_pressed = uma == now.get("uma")
	_name.text = now.get("name", "No uma")
	_note.text = "Pick an uma to play as. Without one, you wear the outfit on the left." if now.is_empty() else "Players without the mod see the outfit on the left."
	_remove.disabled = now.is_empty()
	for part in _about_outfit:
		part.visible = not now.is_empty()
	if now.is_empty():
		return
	_outfit_name.text = now["outfit"]
	_outfit_note.text = now["description"]
	var outfits: Array = _mod.get_umas(team)[now["uma"]]
	if _outfits.get_meta(&"uma", "") != now["uma"]:
		_outfits.set_meta(&"uma", now["uma"])
		for tile in _outfits.get_children():
			_outfits.remove_child(tile)
			tile.queue_free()
		for outfit: Dictionary in outfits:
			_add_tile(_outfits, _outfits.get_child_count()).pressed.connect(_pick.bind(outfit["code"]))
	for i in outfits.size():
		_outfits.get_child(i).button_pressed = outfits[i] == now


## Right of the character, whatever the size of the window.
func _place() -> void:
	var stage: Control = _menu.get_node("preview")
	var middle := stage.position.x + stage.size.x * 0.5
	var left := maxf(middle + minf(_menu.size.y * 0.16, 170.0), _menu.size.x - WIDEST)
	position = Vector2(left, 66.0)
	size = Vector2(_menu.size.x - left - 8.0, 0.0)


## The game has just saved what its sliders say, and those only know steps of 0.01.
func _save() -> void:
	for team: int in _chosen:
		SaveSystem.pref_eye_colors[team - 1] = _mod.add_pick(SaveSystem.pref_eye_colors[team - 1], _chosen[team])
	SaveSystem.save_preferences()
