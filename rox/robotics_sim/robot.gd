extends Node3D
## Articulated physics reconstruction using the original ROX scene's meshes.

const MODEL = preload("res://Robot/rox.tscn")
var parts: Dictionary = {}
var joints: Dictionary = {}
var targets: Dictionary = {}
var markers: Dictionary = {}
var effectors: Dictionary = {}
var chassis: RigidBody3D
var stopped := true
var estop_latched := false
var last_command_ms := 0
var visuals: Dictionary = {}
var model_poses: Dictionary = {}
var arm_lengths: Dictionary = {}
var initial: Dictionary = {}
var blocked: Array = []

func _ready():
	var source = MODEL.instantiate()
	add_child(source)
	source.hide()
	# Cache the original model's node transforms before building the physics rig.
	# All cached poses are expressed in the ROX root coordinate frame.
	for node in source.find_children("*", "Node3D", true, false):
		var node_path: String = str(source.get_path_to(node))
		model_poses[node_path] = global_transform.affine_inverse() * node.global_transform
	for mesh in source.find_children("*", "MeshInstance3D", true, false):
		var path: String = str(source.get_path_to(mesh))
		visuals[path] = {"mesh": mesh.mesh, "pose": global_transform.affine_inverse() * mesh.global_transform,
			"materials": mesh.get_surface_override_material(0) if mesh.get_surface_override_material_count() > 0 else null}
	var camera_poses := {}
	for cam in source.find_children("*", "Camera3D", true, false):
		var path: String = str(source.get_path_to(cam))
		var id := "lower" if path.contains("LowerArmBase") else ("top" if path.contains("CameraArm") else "middle")
		camera_poses[id] = global_transform.affine_inverse() * cam.global_transform
	remove_child(source)
	source.free()
	chassis = body("Chassis", Vector3.ZERO, 45.0)
	attach(chassis, "Robot/Chasis/Shape")
	box(chassis, Vector3(0, 0.27, 0), Vector3(0.94, 0.34, 0.94))
	for p in visuals:
		if p.contains("/Axel") and not p.contains("/Wheel"):
			attach(chassis, p)
	for wheel in [["FL", Vector3(-0.4,0,0.561)], ["FR",Vector3(-0.4,0,-0.563)],
			["BL",Vector3(0.398,0,0.561)], ["BR",Vector3(0.398,0,-0.563)]]:
		var w = body("Wheel" + wheel[0], wheel[1], 2.0)
		for p in visuals:
			if p.contains("/Wheel" + wheel[0] + "/Wheel"):
				attach(w, p)
		var cylinder := CylinderShape3D.new()
		cylinder.radius = 0.1
		cylinder.height = 0.095
		var col := CollisionShape3D.new()
		col.shape = cylinder
		col.rotation.x = PI / 2
		w.add_child(col)
		connect_joint("wheel_" + wheel[0], chassis, w, wheel[1], Vector3.BACK, -1000, 1000, true)
	var torso = body("Torso", Vector3(0,0.5,0), 20.0)
	for p in visuals:
		if p.contains("/Head/DownHead") or p.contains("/Head/TopHead"):
			attach(torso, p)
		elif ((p.contains("/RightArmBase/") or p.contains("/LeftArmBase/")) and not p.contains("/UpperArm/")) or p.contains("/CameraArm/"):
			attach(torso, p)
	add_storage_shell(torso)
	box(torso, Vector3(0.46,0.5,0), Vector3(0.07,0.96,0.8))
	for z in [-0.46, 0.46]:
		box(torso, Vector3(0,0.5,z), Vector3(0.85,0.96,0.07))
	box(torso, Vector3(0,0.035,0), Vector3(0.85,0.07,0.85))
	box(torso, Vector3(0,1.17,0), Vector3(0.85,0.34,0.85))
	connect_joint("torso", chassis, torso, Vector3(0,0.5,0), Vector3.UP, -1.2, 1.2)
	make_arm("right", torso, "Robot/Chasis/Torso/Head/RightArmBase/UpperArm")
	make_arm("left", torso, "Robot/Chasis/Torso/Head/LeftArmBase/UpperArm")
	attach(chassis, "Robot/Chasis/LowerArmBase/MeshInstance3D")
	make_arm("lower", chassis, "Robot/Chasis/LowerArmBase/UpperArm")
	# Only directly joint-connected bodies are exempted from collision below.
	# Non-adjacent links on the same arm must still collide to prevent self-intersection.
	for id in camera_poses:
		# Do not index a lower wrist that was not built because its pivots are invalid.
		if id == "lower" and not parts.has("lower_wrist_link"):
			continue
		var marker := Marker3D.new()
		var holder: RigidBody3D = torso
		if id == "lower":
			holder = parts["lower_wrist_link"]
		holder.add_child(marker)
		marker.global_transform = global_transform * camera_poses[id]
		marker.rotate_object_local(Vector3.RIGHT, deg_to_rad(-25 if id == "lower" else (-40 if id == "top" else -45)))
		markers[id] = marker
	for key in parts:
		initial[key] = parts[key].global_transform
	visuals.clear()

func add_storage_shell(b: RigidBody3D):
	# Open front (-X) and hollow interior, within the original torso envelope.
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for i in range(40):
		var a := TAU * i / 40.0
		var c := TAU * (i+1) / 40.0
		var u := Vector3(cos(a),0,sin(a))
		var v := Vector3(cos(c),0,sin(c))
		if abs((a+c)*0.5-PI) > 0.63:
			quad(st, u*0.5, v*0.5, v*0.5+Vector3.UP, u*0.5+Vector3.UP)
			quad(st, v*0.43, u*0.43, u*0.43+Vector3.UP, v*0.43+Vector3.UP)
		quad(st, u*0.43+Vector3.UP, v*0.43+Vector3.UP, v*0.5+Vector3.UP, u*0.5+Vector3.UP)
		quad(st, v*0.43, u*0.43, u*0.5, v*0.5)
	st.generate_normals()
	var m := MeshInstance3D.new()
	m.mesh = st.commit()
	var material := StandardMaterial3D.new()
	material.albedo_color = Color(0.65,0.7,0.73)
	material.cull_mode = BaseMaterial3D.CULL_DISABLED
	m.material_override = material
	b.add_child(m)

func quad(st: SurfaceTool, a: Vector3, b: Vector3, c: Vector3, d: Vector3):
	for p in [a,b,c,a,c,d]:
		st.add_vertex(p)

func body(label: String, pos: Vector3, weight: float) -> RigidBody3D:
	var b := RigidBody3D.new()
	b.name = label
	b.mass = weight
	b.collision_layer = 2
	b.collision_mask = 3
	b.linear_damp = 0.15
	b.angular_damp = 0.3
	b.continuous_cd = true
	if label.contains("finger"):
		var friction := PhysicsMaterial.new()
		friction.friction = 1.0
		friction.rough = true
		b.physics_material_override = friction
	b.contact_monitor = true
	b.max_contacts_reported = 12
	add_child(b)
	b.position = pos
	parts[label] = b
	return b

func box(b: RigidBody3D, pos: Vector3, size: Vector3):
	var s := BoxShape3D.new()
	s.size = size
	var c := CollisionShape3D.new()
	c.shape = s
	c.position = pos
	b.add_child(c)

func attach(b: RigidBody3D, path: String, collision := false):
	if not visuals.has(path):
		return
	var data = visuals[path]
	var m := MeshInstance3D.new()
	m.mesh = data.mesh
	if data.materials:
		m.set_surface_override_material(0, data.materials)
	b.add_child(m)
	m.global_transform = global_transform * data.pose
	if collision:
		var bounds: AABB = (b.global_transform.affine_inverse() * m.global_transform) * m.get_aabb()
		box(b, bounds.get_center(), bounds.size.max(Vector3.ONE * 0.015))

func connect_joint(id: String, a: RigidBody3D, b: RigidBody3D, pos: Vector3, axis: Vector3,
		lo: float, hi: float, wheel := false):
	var h := HingeJoint3D.new()
	add_child(h)
	h.exclude_nodes_from_collision = true
	# HingeJoint3D uses its local Z axis as the hinge axis. Build the
	# joint frame so local +Z (Godot BACK) points along the requested axis.
	var normalized_axis := axis.normalized()
	var orientation := Basis(Quaternion(Vector3.BACK, normalized_axis))
	h.node_a = h.get_path_to(a)
	h.node_b = h.get_path_to(b)
	h.global_transform = global_transform * Transform3D(orientation, pos)
	print("[ROX JOINT FRAME] ", id,
		" anchor=", h.global_position,
		" requested_axis=", global_basis * normalized_axis,
		" frame_z=", h.global_basis * Vector3.BACK)
	h.set_flag(HingeJoint3D.FLAG_USE_LIMIT, not wheel)
	h.set_flag(HingeJoint3D.FLAG_ENABLE_MOTOR, true)
	# Keep arm impulses modest; wheel drive retains its separate chassis
	# authority. High arm impulses amplify policy exploration into violent motion.
	var impulse := 0.025 if id.contains("grip") else (1.5 if wheel else 0.65)
	h.set_param(HingeJoint3D.PARAM_MOTOR_MAX_IMPULSE, impulse)
	h.set_param(HingeJoint3D.PARAM_LIMIT_LOWER, -hi)
	h.set_param(HingeJoint3D.PARAM_LIMIT_UPPER, -lo)
	var ref := Vector3.RIGHT if abs(axis.dot(Vector3.RIGHT)) < 0.9 else Vector3.UP
	var world_ref: Vector3 = global_basis * ref
	joints[id] = {"a": a, "b": b, "hinge":h, "axis": a.global_basis.inverse() * (global_basis * axis),
		"ra": a.global_basis.inverse() * world_ref, "rb": b.global_basis.inverse() * world_ref,
		"lo": lo, "hi": hi, "wheel": wheel}
	targets[id] = 0.0

func mesh_x_end(path: String, direction: float) -> Vector3:
	var data: Dictionary = visuals[path]
	var mesh: Mesh = data.mesh
	var bounds: AABB = mesh.get_aabb()
	var x: float = bounds.position.x + (bounds.size.x if direction > 0.0 else 0.0)
	var local_point := Vector3(x, bounds.position.y + bounds.size.y * 0.5, bounds.position.z + bounds.size.z * 0.5)
	return data.pose * local_point

func add_geometry_marker(label: String, pos: Vector3, color: Color):
	var marker := MeshInstance3D.new()
	marker.name = "GeometryDebug_" + label
	var sphere := SphereMesh.new()
	sphere.radius = 0.035
	sphere.height = 0.07
	marker.mesh = sphere
	var material := StandardMaterial3D.new()
	material.albedo_color = color
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.no_depth_test = true
	marker.material_override = material
	marker.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(marker)
	marker.global_position = global_transform * pos

func make_arm(id: String, parent: RigidBody3D, path: String):
	if not model_poses.has(path) or not model_poses.has(path + "/LowerArm") or not model_poses.has(path + "/LowerArm/Gripper"):
		push_error("ROX model is missing arm anchor transforms: " + path)
		return
	# Source StaticBody3D origins are placeholders, not the visible shoulder
	# centre. The socket mesh belongs to the fixed parent link; its centre and
	# the upper-link proximal face bracket the real shoulder pivot.
	var upper_mesh_path: String = path + "/MeshInstance3D"
	var fore_mesh_path: String = path + "/LowerArm/MeshInstance3D2"
	var socket_mesh_path: String = path.get_base_dir() + "/MeshInstance3D"
	if not visuals.has(upper_mesh_path) or not visuals.has(fore_mesh_path) or not visuals.has(socket_mesh_path):
		push_error("ROX model is missing arm link/socket meshes: " + id)
		return
	var socket_center: Vector3 = visuals[socket_mesh_path].pose.origin
	var upper_proximal: Vector3 = mesh_x_end(upper_mesh_path, 1.0)
	var pivot: Vector3 = (socket_center + upper_proximal) * 0.5
	# Elbow and wrist are derived from transformed mesh end faces, not the
	# source StaticBody3D placeholder origins.
	var upper_distal: Vector3 = mesh_x_end(upper_mesh_path, -1.0)
	var fore_proximal: Vector3 = mesh_x_end(fore_mesh_path, 1.0)
	var elbow: Vector3 = (upper_distal + fore_proximal) * 0.5
	var wrist_pos: Vector3 = mesh_x_end(fore_mesh_path, -1.0)
	var finger1_mesh_path: String = path + "/LowerArm/Gripper/Finger1/MeshInstance3D"
	var finger2_mesh_path: String = path + "/LowerArm/Gripper/Finger2/MeshInstance3D"
	if not visuals.has(finger1_mesh_path) or not visuals.has(finger2_mesh_path):
		push_error("ROX model is missing gripper finger meshes: " + id)
		return
	# Place the end-effector marker at the midpoint of the real finger-tip mesh ends.
	# This avoids the old fixed elbow-relative offsets, which did not follow model geometry.
	var finger_tip_a: Vector3 = mesh_x_end(finger1_mesh_path, -1.0)
	var finger_tip_b: Vector3 = mesh_x_end(finger2_mesh_path, -1.0)
	var effector_pos: Vector3 = (finger_tip_a + finger_tip_b) * 0.5
	# Temporary geometry diagnostics: report source-mesh endpoints before creating hinges.
	print("[ROX ARM GEOMETRY] ", id,
		" socket_center=", socket_center,
		" upper_proximal=", upper_proximal,
		" shoulder_pivot=", pivot,
		" shoulder_offset_from_source_origin=", pivot.distance_to(model_poses[path].origin),
		" upper_distal=", upper_distal,
		" forearm_proximal=", fore_proximal,
		" endpoint_gap=", upper_distal.distance_to(fore_proximal),
		" elbow_midpoint=", (upper_distal + fore_proximal) * 0.5,
		" wrist=", wrist_pos)
	# Visual-only geometry markers: yellow shoulder, orange upper end,
	# cyan forearm end, red calculated elbow, green wrist.
	add_geometry_marker(id + "_shoulder", pivot, Color.YELLOW)
	add_geometry_marker(id + "_upper_end", upper_distal, Color.ORANGE)
	add_geometry_marker(id + "_forearm_end", fore_proximal, Color.CYAN)
	add_geometry_marker(id + "_elbow", elbow, Color.RED)
	add_geometry_marker(id + "_wrist", wrist_pos, Color.LIME_GREEN)
	var upper_length: float = pivot.distance_to(elbow)
	var fore_length: float = elbow.distance_to(wrist_pos)
	if upper_length < 0.05 or fore_length < 0.05:
		push_error("ROX model has invalid link lengths for arm: " + id)
		return
	arm_lengths[id] = {"upper": upper_length, "fore": fore_length}
	var yaw = body(id + "_yaw_link", pivot, 0.6)
	connect_joint(id + "_yaw", parent, yaw, pivot, Vector3.UP, -0.7, 0.7)
	var upper = body(id + "_upper", pivot, 2.0)
	attach(upper, path + "/MeshInstance3D", true)
	connect_joint(id + "_shoulder", yaw, upper, pivot, Vector3.BACK, -1.35, 1.35)
	var fore = body(id + "_forearm", elbow, 1.5)
	# Match the collision shape to the transformed visible mesh. The previous
	# joint-centred box was offset from the forearm mesh and caused bad contacts.
	attach(fore, path + "/LowerArm/MeshInstance3D2", true)
	var wrist = body(id + "_wrist_link", wrist_pos, 0.5)
	attach(wrist, path + "/LowerArm/Gripper/MeshInstance3D", true)
	if id == "lower":
		attach(wrist, path + "/LowerArm/Gripper/Camera/camera_shape")
	var elbow_limit := 2.2 if id == "lower" else 1.7
	connect_joint(id + "_elbow", upper, fore, elbow, Vector3.BACK, -elbow_limit, elbow_limit)
	connect_joint(id + "_wrist", fore, wrist, wrist_pos, Vector3.BACK, -1.7, 1.7)
	var tip := Marker3D.new()
	wrist.add_child(tip)
	tip.global_position = global_transform * effector_pos
	effectors[id] = tip
	for finger in [1,2]:
		var fp: String = path + "/LowerArm/Gripper/Finger" + str(finger) + "/MeshInstance3D"
		if not visuals.has(fp):
			continue
		var center: Vector3 = visuals[fp].pose.origin
		var fpivot := center + Vector3(0.045,0,0)
		var f = body(id + "_finger" + str(finger), fpivot, 0.12)
		attach(f, fp, true)
		var side := (1.0 if finger == 1 else -1.0) * (-1.0 if id == "right" else 1.0)
		connect_finger(id + "_grip" + str(finger), wrist, f, fpivot, side)

func connect_finger(id: String, a: RigidBody3D, b: RigidBody3D, pos: Vector3, side: float):
	var h := SliderJoint3D.new()
	add_child(h)
	h.exclude_nodes_from_collision = true
	var axis := Vector3(0,0,side)
	h.global_transform = global_transform * Transform3D(Basis(Quaternion(Vector3.RIGHT, axis)), pos)
	h.node_a = h.get_path_to(a)
	h.node_b = h.get_path_to(b)
	h.set_param(SliderJoint3D.PARAM_LINEAR_LIMIT_LOWER, -0.06)
	h.set_param(SliderJoint3D.PARAM_LINEAR_LIMIT_UPPER, 0.045)
	h.set_param(SliderJoint3D.PARAM_ANGULAR_LIMIT_LOWER, 0.0)
	h.set_param(SliderJoint3D.PARAM_ANGULAR_LIMIT_UPPER, 0.0)
	joints[id] = {"a":a,"b":b,"hinge":h,"axis":a.global_basis.inverse() * (global_basis * axis),
		"origin":a.to_local(b.global_position), "sign":side, "lo":min(-0.85*side,side*0.65),
		"hi":max(-0.85*side,side*0.65), "wheel":false, "slider":true}
	targets[id] = 0.0

func angle(j: Dictionary) -> float:
	if j.get("slider", false):
		var displacement: Vector3 = j.a.to_local(j.b.global_position) - j.origin
		return displacement.dot(j.axis) / 0.045 * 0.65 * j.sign
	var axis: Vector3 = j.a.global_basis * j.axis
	var a: Vector3 = j.a.global_basis * j.ra
	var b: Vector3 = j.b.global_basis * j.rb
	return atan2(axis.dot(a.cross(b)), a.dot(b))

func _physics_process(dt):
	if not chassis:
		return
	if estop_latched:
		return
	if not stopped and Time.get_ticks_msec() - last_command_ms > 500:
		stop()
	blocked.clear()
	for key in joints:
		var j: Dictionary = joints[key]
		if j.get("slider", false):
			var axis: Vector3 = j.a.global_basis * j.axis
			var error: float = (targets[key] - angle(j)) * j.sign / 0.65 * 0.045
			var velocity: float = (j.b.linear_velocity - j.a.linear_velocity).dot(axis)
			var force: float = clamp((1200.0*error - 15.0*velocity) / (1.0 + 15.0*dt/0.12 + 1200.0*dt*dt/0.12), -40.0, 40.0)
			j.b.apply_central_force(axis*force)
			j.a.apply_central_force(-axis*force)
			continue
		# Bounded, damped position servo. Policy setpoints move gradually;
		# the motor must not turn a small error into a high-speed joint snap.
		var velocity: float = targets[key] if j.wheel else clamp((targets[key] - angle(j)) * 3.0, -0.8, 0.8)
		if not j.wheel and not str(key).contains("grip") and abs(velocity) > 0.05:
			var obstacle := would_collide(j, clamp(velocity / 60.0, -0.035, 0.035))
			if not obstacle.is_empty():
				velocity = 0.0
				blocked.append(str(key) + ":" + obstacle)
		j.hinge.set_param(HingeJoint3D.PARAM_MOTOR_TARGET_VELOCITY, -velocity)

func would_collide(j: Dictionary, step: float) -> String:
	var b: RigidBody3D = j.b
	var axis: Vector3 = j.a.global_basis * j.axis
	var pivot: Vector3 = j.hinge.global_position
	var rotation := Basis(axis, step)
	var delta := Transform3D(rotation, pivot - rotation * pivot)
	var excluded: Array[RID] = [b.get_rid()]
	for other in b.get_collision_exceptions():
		excluded.append(other.get_rid())
	var space := get_world_3d().direct_space_state
	for child in b.get_children():
		if child is CollisionShape3D and child.shape:
			var query := PhysicsShapeQueryParameters3D.new()
			query.shape = child.shape
			query.exclude = excluded
			query.collision_mask = 3
			query.transform = child.global_transform
			var existing := {}
			for hit in space.intersect_shape(query, 32):
				existing[hit.rid] = true
			query.transform = delta * child.global_transform
			for hit in space.intersect_shape(query, 32):
				if not existing.has(hit.rid):
					return str(hit.collider.name)
	return ""

func base_path_clear(forward: float) -> bool:
	if abs(forward) < 0.001:
		return true
	var query := PhysicsShapeQueryParameters3D.new()
	var shape := BoxShape3D.new()
	shape.size = Vector3(0.92,0.30,0.92)
	query.shape = shape
	var excluded: Array[RID] = []
	for part in parts.values():
		excluded.append(part.get_rid())
	query.exclude = excluded
	query.collision_mask = 3
	var pose := chassis.global_transform
	pose.origin = chassis.to_global(Vector3(-sign(forward)*0.14,0.27,0))
	query.transform = pose
	return get_world_3d().direct_space_state.intersect_shape(query, 1).is_empty()

func command(values: Dictionary, base: Dictionary = {}) -> bool:
	if estop_latched:
		return false
	for key in values:
		if not joints.has(key) or joints[key].wheel or not (values[key] is float or values[key] is int):
			return false
		if not is_finite(float(values[key])) or values[key] < joints[key].lo or values[key] > joints[key].hi:
			return false
	for key in base:
		if key not in ["forward", "yaw"] or not (base[key] is float or base[key] is int) or not is_finite(float(base[key])) or abs(base[key]) > 0.25:
			return false
	for key in values:
		targets[key] = float(values[key])
	if not base.is_empty():
		var forward: float = base.get("forward", 0.0)
		var yaw: float = base.get("yaw", 0.0)
		for key in ["wheel_FL","wheel_BL"]:
			targets[key] = (forward - yaw * 0.56) / 0.1
		for key in ["wheel_FR","wheel_BR"]:
			targets[key] = (forward + yaw * 0.56) / 0.1
	last_command_ms = Time.get_ticks_msec()
	stopped = false
	return true

func stop():
	stopped = true
	for key in joints:
		targets[key] = 0.0 if joints[key].wheel else clamp(angle(joints[key]), joints[key].lo, joints[key].hi)

func emergency_stop():
	estop_latched = true
	stop()
	for j in joints.values():
		if not j.get("slider", false):
			j.hinge.set_flag(HingeJoint3D.FLAG_ENABLE_MOTOR, false)

func reset_estop():
	stop()
	for j in joints.values():
		if not j.get("slider", false):
			j.hinge.set_flag(HingeJoint3D.FLAG_ENABLE_MOTOR, true)
	estop_latched = false

func state() -> Dictionary:
	var angles := {}
	var tips := {}
	var contacts := {}
	var finger_contacts := {}
	for key in joints:
		if not joints[key].wheel:
			angles[key] = angle(joints[key])
	for id in effectors:
		var p: Vector3 = chassis.to_local(effectors[id].global_position)
		tips[id] = [p.x,p.y,p.z]
		contacts[id] = []
		finger_contacts[id] = [[],[]]
		for f in [1,2]:
			for other in parts[id+"_finger"+str(f)].get_colliding_bodies():
				if not other in parts.values():
					contacts[id].append(str(other.name))
					finger_contacts[id][f-1].append(str(other.name))
	var pos := chassis.global_position
	var basis := chassis.global_basis
	return {"joints": angles, "effectors":tips, "contacts":contacts, "finger_contacts":finger_contacts, "stopped": stopped, "blocked":blocked,
		"position":[pos.x,pos.y,pos.z], "basis":[[basis.x.x,basis.x.y,basis.x.z], [basis.y.x,basis.y.y,basis.y.z], [basis.z.x,basis.z.y,basis.z.z]], "estop":estop_latched}

func collision_count() -> int:
	var count := 0
	for b in parts.values():
		for other in b.get_colliding_bodies():
			if other in parts.values() or str(other.name).begins_with("Wall"):
				count += 1
	return count

func solve_ik(arm: String, target: Vector3) -> Dictionary:
	if arm not in ["left","right","lower"]:
		return {}
	var parent: RigidBody3D = joints[arm + "_yaw"].a
	var pivot: Vector3 = parts[arm + "_yaw_link"].global_position
	var v: Vector3 = parent.global_basis.inverse() * (target - pivot)
	var l1: float = arm_lengths[arm].upper
	var l2: float = arm_lengths[arm].fore
	var r := Vector2(v.x, v.z).length() - (0.15 if arm == "lower" else 0.21)
	var d := (r*r + v.y*v.y - l1*l1 - l2*l2) / (2*l1*l2)
	if abs(d) > 1.005:
		return {}
	var elbow := acos(clamp(d,-1.0,1.0))
	var shoulder := atan2(-v.y, r) - atan2(l2*sin(elbow), l1+l2*cos(elbow))
	var yaw := atan2(v.z, -v.x)
	var result := {arm+"_yaw": yaw, arm+"_shoulder": shoulder, arm+"_elbow": elbow,
		arm+"_wrist": -shoulder-elbow}
	for key in result:
		if result[key] < joints[key].lo or result[key] > joints[key].hi:
			return {}
	return result

func forward_kinematics(arm: String, values: Dictionary) -> Dictionary:
	if arm not in ["left","right","lower"]:
		return {}
	for suffix in ["yaw","shoulder","elbow","wrist"]:
		var key: String = arm + "_" + suffix
		if not values.has(key) or not (values[key] is float or values[key] is int):
			return {}
		if not is_finite(float(values[key])) or values[key] < joints[key].lo or values[key] > joints[key].hi:
			return {}
	var parent: RigidBody3D = joints[arm+"_yaw"].a
	var pivot: Vector3 = parts[arm+"_yaw_link"].global_position
	var yaw := Basis(Vector3.UP, float(values[arm+"_yaw"]))
	var shoulder := Basis(Vector3.BACK, float(values[arm+"_shoulder"]))
	var elbow := Basis(Vector3.BACK, float(values[arm+"_elbow"]))
	var wrist := Basis(Vector3.BACK, float(values[arm+"_wrist"]))
	var l1: float = arm_lengths[arm].upper
	var l2: float = arm_lengths[arm].fore
	var tip := 0.15 if arm == "lower" else 0.21
	var offset: Vector3 = yaw * (shoulder * Vector3.LEFT * l1
		+ shoulder * elbow * Vector3.LEFT * l2
		+ shoulder * elbow * wrist * Vector3.LEFT * tip)
	var p := chassis.to_local(pivot + parent.global_basis * offset)
	return {"target":[p.x,p.y,p.z]}
