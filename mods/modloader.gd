extends Node
## Shared loader for Standard Procedures mods. override.cfg autoloads this file; it starts every
## mod folder in <game>/mods that has a mod.gd, as a child node named after the folder.
## Every mod ships this same file and the same override.cfg, so installing one mod never
## overwrites another.

func _enter_tree() -> void:
	var mods_dir := OS.get_executable_path().get_base_dir().path_join("mods")
	var dir := DirAccess.open(mods_dir)
	if dir == null:
		push_warning("[ModLoader] can't open %s" % mods_dir)
		return
	var folders := Array(dir.get_directories())
	folders.sort()
	for folder: String in folders:
		if not FileAccess.file_exists(mods_dir.path_join(folder).path_join("mod.gd")):
			continue
		# res:// falls back to the game folder for files that aren't in the .pck
		var script := load("res://mods/%s/mod.gd" % folder) as Script
		if script == null or not script.can_instantiate():
			push_error("[ModLoader] %s/mod.gd failed to load" % folder)
			continue
		var mod: Node = script.new()
		mod.name = folder
		add_child(mod)
		print("[ModLoader] started %s" % folder)
