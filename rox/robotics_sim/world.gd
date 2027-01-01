extends Node3D

var base_blocked := false

const ROBOT = preload("res://robotics_sim/robot.gd")
var robot
var target: RigidBody3D
var views := {}
var server := TCPServer.new()
var peers: Array = []
var buffers := {}
@export var training := false
@export var camera_settings := {
	"top":{"width":640,"height":480,"fps":15,"fov":70.0},
	"middle":{"width":640,"height":480,"fps":15,"fov":70.0},
	"lower":{"width":640,"height":480,"fps":15,"fov":70.0}
}
var rng := RandomNumberGenerator.new()
var target_rest_height := 0.08

func _ready():
	for arg in OS.get_cmdline_user_args():
		if arg == "--rox-train":
			training = true
	rng.seed = 1
	for arg in OS.get_cmdline_args():
		if arg.begins_with("--env_seed="):
			rng.seed = int(arg.get_slice("=", 1))
	make_static(Vector3(0,-0.1,0), Vector3(24,0.2,24), Color(0.38,0.42,0.46))
	for pos in [Vector3(-5,0.5,0),Vector3(5,0.5,0),Vector3(0,0.5,-5),Vector3(0,0.5,5)]:
		var size := Vector3(0.15,1,10) if pos.x != 0 else Vector3(10,1,0.15)
		make_static(pos, size, Color(0.24,0.29,0.32))
	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-55,-35,0)
	light.shadow_enabled = true
	add_child(light)
	var env := WorldEnvironment.new()
	var e := Environment.new()
	e.background_mode = Environment.BG_COLOR
	e.background_color = Color(0.56,0.65,0.74)
	e.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	e.ambient_light_color = Color.WHITE
	e.ambient_light_energy = 0.5
	env.environment = e
	add_child(env)
	robot = Node3D.new()
	robot.set_script(ROBOT)
	robot.name = "ROX"
	robot.position = Vector3(0,0.102,0)
	add_child(robot)
	target = RigidBody3D.new()
	target.name = "RedBlock"
	target.mass = 0.25
	target.collision_mask = 3
	var friction := PhysicsMaterial.new()
	friction.friction = 1.0
	friction.rough = true
	target.physics_material_override = friction
	var shape := BoxShape3D.new()
	shape.size = Vector3.ONE * 0.16
	var col := CollisionShape3D.new()
	col.shape = shape
	target.add_child(col)
	var mesh := BoxMesh.new()
	mesh.size = shape.size
	add_mesh(target, mesh, Color(0.95,0.035,0.035))
	target.position = Vector3(-1.7,0.09,0)
	for arg in OS.get_cmdline_user_args():
		if arg == "--rox-scenario=blocked":
			make_static(Vector3(-0.68,0.35,0), Vector3(0.10,0.7,1.4), Color(0.4,0.45,0.5))
		if arg in ["--rox-scenario=left", "--rox-scenario=right"]:
			var z := 0.63 if arg.ends_with("left") else -0.63
			make_static(Vector3(-1.08,0.785,z), Vector3(0.48,1.57,0.48), Color(0.4,0.45,0.5))
			target.position = Vector3(-1.08,1.65,z)
			target_rest_height = 1.65
	add_child(target)
	var overview := Camera3D.new()
	add_child(overview)
	overview.position = Vector3(-4,3.2,4)
	overview.look_at(Vector3(-0.5,1,0))
	overview.current = true
	if not training and DisplayServer.get_name() != "headless":
		for id in ["top","middle","lower"]:
			var config: Dictionary = camera_settings[id]
			var viewport := SubViewport.new()
			viewport.size = Vector2i(maxi(32,int(config.width)),maxi(32,int(config.height)))
			viewport.world_3d = get_world_3d()
			viewport.render_target_update_mode = SubViewport.UPDATE_ONCE
			add_child(viewport)
			var cam := Camera3D.new()
			cam.fov = float(config.fov)
			viewport.add_child(cam)
			cam.current = true
			views[id] = {"viewport":viewport, "camera":cam, "next_ms":0,
				"interval_ms":int(1000.0 / clampf(float(config.fps),1,60))}
	if not training:
		var port := 5128
		for arg in OS.get_cmdline_args() + OS.get_cmdline_user_args():
			if arg.begins_with("--rox-port="):
				port = int(arg.get_slice("=",1))
		var err := server.listen(port, "127.0.0.1")
		if err != OK:
			push_error("ROX simulation command port unavailable: " + str(err))

func add_mesh(parent: Node3D, mesh: Mesh, color: Color):
	var m := MeshInstance3D.new()
	m.mesh = mesh
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	m.material_override = mat
	parent.add_child(m)

func make_static(pos: Vector3, size: Vector3, color: Color):
	var b := StaticBody3D.new()
	b.name = "Floor" if size.y < 0.5 else "Wall"
	b.position = pos
	add_child(b)
	var shape := BoxShape3D.new()
	shape.size = size
	var col := CollisionShape3D.new()
	col.shape = shape
	b.add_child(col)
	var mesh := BoxMesh.new()
	mesh.size = size
	add_mesh(b, mesh, color)

func _process(_dt):
	if robot == null:
		return
	for id in views:
		var view: Dictionary = views[id]
		if Time.get_ticks_msec() >= view.next_ms:
			view.camera.global_transform = robot.markers[id].global_transform
			view.viewport.render_target_update_mode = SubViewport.UPDATE_ONCE
			view.next_ms = Time.get_ticks_msec() + view.interval_ms
	if training:
		return
	while server.is_connection_available():
		var peer := server.take_connection()
		peers.append(peer)
		buffers[peer] = ""
	for peer in peers.duplicate():
		peer.poll()
		if peer.get_status() != StreamPeerTCP.STATUS_CONNECTED:
			peers.erase(peer)
			buffers.erase(peer)
			if peers.is_empty():
				robot.stop()
			continue
		var n: int = peer.get_available_bytes()
		if n > 0:
			buffers[peer] += peer.get_utf8_string(n)
		while buffers[peer].contains("\n"):
			var line: String = buffers[peer].get_slice("\n", 0)
			buffers[peer] = buffers[peer].substr(line.length()+1)
			var req = JSON.parse_string(line)
			if req is Dictionary:
				handle(peer, req)
		if buffers[peer].length() > 65536:
			peer.disconnect_from_host()

func handle(peer: StreamPeerTCP, req: Dictionary):
	var result := {}
	match req.get("op", ""):
		"state":
			result = robot.state()
			result["base_blocked"] = base_blocked
		"world_to_chassis":
			var position = req.get("position", [])
			if position is Array and position.size() == 3 and position.all(func(value): return (value is float or value is int) and is_finite(float(value))):
				var local: Vector3 = robot.chassis.to_local(Vector3(float(position[0]), float(position[1]), float(position[2])))
				result = {"position":[local.x, local.y, local.z]}
			else:
				result = {"error":"world_to_chassis requires a finite 3D position."}
		"command":
			var base: Dictionary = req.get("base", {}).duplicate()
			base_blocked = false
			if base.has("forward") and (base.forward is float or base.forward is int) and is_finite(float(base.forward)) and abs(base.forward) <= 0.25:
				base_blocked = not robot.base_path_clear(float(base.forward))
				if base_blocked:
					base["forward"] = 0.0
			result = {"accepted": robot.command(req.get("joints", {}), base), "base_blocked":base_blocked}
		"stop":
			base_blocked = false
			robot.stop()
			result = {"stopped":true}
		"estop":
			robot.emergency_stop()
			result = {"estop":true}
		"reset_estop":
			if req.get("operator_confirmed", false) == true:
				robot.reset_estop()
				result = {"reset":true}
			else:
				result = {"reset":false}
		"verify_lift":
			# Ground truth is reserved for outcome verification, never target selection.
			# A height change alone is insufficient: the lower gripper must still contact the block.
			var lower_contacts: Array = robot.state().get("contacts", {}).get("lower", [])
			result = {"lifted": target.global_position.y > target_rest_height + 0.12,
				"height_m":target.global_position.y,
				"gripper_contact": lower_contacts.has("RedBlock")}
			if req.get("diagnostics", false) and "--rox-diagnostics" in OS.get_cmdline_user_args():
				var local: Vector3 = robot.chassis.to_local(target.global_position)
				result["chassis_position"] = [local.x,local.y,local.z]
		"verify_place":
			var goal = req.get("target", [])
			if goal is Array and goal.size() == 3:
				var p: Vector3 = robot.chassis.to_global(Vector3(goal[0],goal[1],goal[2]))
				result = {"placed": target.global_position.distance_to(p) < 0.12 and
					abs(target.global_position.y - target_rest_height) < 0.04}
			else:
				result = {"placed":false}
		"ik":
			var xyz = req.get("target", [])
			if xyz is Array and xyz.size() == 3:
				var p: Vector3 = robot.chassis.to_global(Vector3(xyz[0],xyz[1],xyz[2]))
				result = {"joints":robot.solve_ik(str(req.get("arm","")), p)}
			else:
				result = {"error":"Expected world coordinates."}
		"fk":
			result = robot.forward_kinematics(str(req.get("arm","")), req.get("joints",{}))
		"frame":
			var id: String = str(req.get("camera",""))
			if not views.has(id):
				result = {"error":"Camera rendering unavailable."}
			else:
				var v = views[id]
				# A SubViewport may still contain the previous camera pose when a TCP
				# request arrives between render frames. Force a fresh render and wait
				# for it before returning pixels to the perception pipeline.
				v.viewport.render_target_update_mode = SubViewport.UPDATE_ONCE
				await RenderingServer.frame_post_draw
				var image: Image = v.viewport.get_texture().get_image()
				if image == null or image.is_empty():
					result = {"error":"No rendered frame available."}
				else:
					var t: Transform3D = v.camera.global_transform
					var rel: Transform3D = robot.chassis.global_transform.affine_inverse() * t
					var inv: Transform3D = robot.chassis.global_transform.affine_inverse()
					var plane_point: Vector3 = inv * Vector3(0,0.08,0)
					var plane_normal: Vector3 = inv.basis * Vector3.UP
					var plane_x: Vector3 = inv.basis * Vector3.RIGHT
					var plane_z: Vector3 = inv.basis * Vector3.BACK
					result = {"camera":id, "width":image.get_width(), "height":image.get_height(),
						"png":Marshalls.raw_to_base64(image.save_png_to_buffer()),
						"origin":[rel.origin.x,rel.origin.y,rel.origin.z],
						"plane_point":[plane_point.x,plane_point.y,plane_point.z],
						"plane_normal":[plane_normal.x,plane_normal.y,plane_normal.z],
						"plane_x":[plane_x.x,plane_x.y,plane_x.z], "plane_z":[plane_z.x,plane_z.y,plane_z.z],
						"basis":[[rel.basis.x.x,rel.basis.x.y,rel.basis.x.z],
							[rel.basis.y.x,rel.basis.y.y,rel.basis.y.z],
							[rel.basis.z.x,rel.basis.z.y,rel.basis.z.z]],
						"fov":v.camera.fov, "timestamp_ms":Time.get_ticks_msec()}
		_:
			result = {"error":"Unknown operation."}
	peer.put_data((JSON.stringify(result)+"\n").to_utf8_buffer())

func _unhandled_input(event):
	if event is InputEventKey and event.pressed and not event.echo and event.keycode == KEY_ESCAPE:
		robot.emergency_stop()
