extends SceneTree

func _initialize():
	call_deferred("inspect")

func inspect():
	if "--joint-api" in OS.get_cmdline_user_args():
		print(ClassDB.class_get_integer_constant_list("SliderJoint3D"))
		quit()
		return
	var model = load("res://Robot/rox.tscn").instantiate()
	root.add_child(model)
	for node in model.find_children("*", "MeshInstance3D", true, false):
		var box: AABB = node.global_transform * node.get_aabb()
		print(model.get_path_to(node), " center=", box.get_center(), " size=", box.size)
	for node in model.find_children("*", "Camera3D", true, false):
		print("CAM ", model.get_path_to(node), " ", node.global_transform)
	quit()
