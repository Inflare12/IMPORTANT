extends Node3D
## Articulated physics reconstruction using the original ROX scene's meshes.

const MODEL = preload("res://Robot/rox.tscn")
var parts: Dictionary = {}
var joints: Dictionary = {}
var targets: Dictionary = {}
var markers: Dictionary = {}
var effectors: Dictionary = {}
var chassis: RigidBody3D
const WHEEL_RADIUS := 0.1
var wheel_lateral_offsets: Dictionary = {}
var wheel_positions: Dictionary = {}
var steering_pivot_x: Dictionary = {}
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
	# Cache every source transform in the ROX root frame. Pivot nodes are the
	# mechanical joint definitions; mesh bounds are never used as joint centres.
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

	# Rebuild the two authored axle pivots as real steering hinges. The source
	# model places each axle assembly beneath a Node3D pivot; keeping that
	# hierarchy is essential because the wheels must swivel as well as spin.
	var axle_specs := [
		["front", "Robot/Chasis/Axel1Pivot", "Robot/Chasis/Axel1Pivot/Axel1/Axel"],
		["rear", "Robot/Chasis/Axel2Pivot", "Robot/Chasis/Axel2Pivot/Axel2/Axel"]
	]
	var axle_bodies: Dictionary = {}
	for spec in axle_specs:
		var axle_id: String = spec[0]
		var pivot_path: String = spec[1]
		var axle_mesh_path: String = spec[2]
		if not model_poses.has(pivot_path) or not visuals.has(axle_mesh_path):
			push_error("ROX model is missing authored " + axle_id + " axle pivot/mesh.")
			return
		var pivot_pose: Transform3D = model_poses[pivot_path]
		steering_pivot_x[axle_id] = pivot_pose.origin.x
		var axle := body(axle_id.capitalize() + "Axle", pivot_pose.origin, 5.0)
		attach(axle, axle_mesh_path, true)
		connect_joint("steer_" + axle_id, chassis, axle, pivot_pose.origin, Vector3.UP, -0.72, 0.72)
		axle_bodies[axle_id] = axle

	# Wheel centres and axle directions come from the actual wheel mesh transforms.
	var wheel_specs := [
		["FL", "front", "Robot/Chasis/Axel1Pivot/Axel1/WheelFL/Wheel"],
		["FR", "front", "Robot/Chasis/Axel1Pivot/Axel1/WheelFR/Wheel"],
		["BL", "rear", "Robot/Chasis/Axel2Pivot/Axel2/WheelBL/Wheel"],
		["BR", "rear", "Robot/Chasis/Axel2Pivot/Axel2/WheelBR/Wheel"]
	]
	for spec in wheel_specs:
		var wheel_id: String = spec[0]
		var axle_id: String = spec[1]
		var wheel_mesh_path: String = spec[2]
		if not visuals.has(wheel_mesh_path):
			push_error("ROX model is missing wheel mesh transform: " + wheel_mesh_path)
			return
		var wheel_pose: Transform3D = visuals[wheel_mesh_path].pose
		wheel_lateral_offsets[wheel_id] = wheel_pose.origin.z
		wheel_positions[wheel_id] = wheel_pose.origin
		var wheel_axis: Vector3 = wheel_pose.basis.y.normalized()
		if wheel_axis.dot(Vector3.BACK) < 0.0:
			wheel_axis = -wheel_axis
		var w = body("Wheel" + wheel_id, wheel_pose.origin, 2.0)
		attach(w, wheel_mesh_path)
		var cylinder := CylinderShape3D.new()
		cylinder.radius = 0.1
		cylinder.height = 0.095
		var col := CollisionShape3D.new()
		col.shape = cylinder
		col.transform = Transform3D(Basis(Quaternion(Vector3.UP, wheel_axis)), Vector3.ZERO)
		w.add_child(col)
		connect_joint("wheel_" + wheel_id, axle_bodies[axle_id], w, wheel_pose.origin, wheel_axis, -1000, 1000, true)

	var torso_pivot_path := "Robot/Chasis/TorsoPivot"
	if not model_poses.has(torso_pivot_path):
		push_error("ROX model is missing the TorsoPivot node.")
		return
	var torso_pose: Transform3D = model_poses[torso_pivot_path]
	var torso = body("Torso", torso_pose.origin, 20.0)
	for p in visuals:
		if p.contains("/Head/DownHead") or p.contains("/Head/TopHead"):
			attach(torso, p)
		elif p.contains("/CameraArm/"):
			attach(torso, p)
	add_storage_shell(torso)
	box(torso, Vector3(0.46,0.5,0), Vector3(0.07,0.96,0.8))
	for z in [-0.46, 0.46]:
		box(torso, Vector3(0,0.5,z), Vector3(0.85,0.96,0.07))
	box(torso, Vector3(0,0.035,0), Vector3(0.85,0.07,0.85))
	box(torso, Vector3(0,1.17,0), Vector3(0.85,0.34,0.85))
	connect_joint("torso", chassis, torso, torso_pose.origin, torso_pose.basis.y.normalized(), -1.2, 1.2)

	make_arm("right", torso, "Robot/Chasis/TorsoPivot/Torso/HeadPivot/Head/RightArmBasePivot/RightArmBase/UpperArmPivot/UpperArm")
	make_arm("left", torso, "Robot/Chasis/TorsoPivot/Torso/HeadPivot/Head/LeftArmBasePivot/LeftArmBase/UpperArmPivot/UpperArm")
	make_arm("lower", chassis, "Robot/Chasis/LowerArmBasePivot/LowerArmBase/UpperArmPivot/UpperArm")

	for id in camera_poses:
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
	var orientation := Basis(Quaternion(Vector3.BACK, axis))
	h.global_transform = global_transform * Transform3D(orientation, pos)
	h.node_a = h.get_path_to(a)
	h.node_b = h.get_path_to(b)
	h.set_flag(HingeJoint3D.FLAG_USE_LIMIT, not wheel)
	h.set_flag(HingeJoint3D.FLAG_ENABLE_MOTOR, true)
	# Keep arm impulses modest; wheel drive retains its separate chassis
	# authority. High arm impulses amplify policy exploration into violent motion.
	# The torso carries the full upper assembly; give its hinge enough authority
	# to overcome the loaded body inertia without raising arm exploration torque.
	var impulse: float = 0.025 if id.contains("grip") else (1.5 if wheel or id == "torso" or id.begins_with("steer_") else 0.65)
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

func make_arm(id: String, parent: RigidBody3D, path: String):
	# The supplied path names the UpperArm body. Its parent is the exact
	# shoulder pivot; child pivot nodes define elbow, wrist and finger axes.
	var shoulder_pivot_path: String = path.get_base_dir()
	var yaw_pivot_path: String = shoulder_pivot_path.get_base_dir().get_base_dir()
	var elbow_pivot_path: String = path + "/LowerArmPivot"
	var wrist_pivot_path: String = path + "/LowerArmPivot/LowerArm/GripperPivot"
	var finger1_pivot_path: String = wrist_pivot_path + "/Gripper/FingerPivot1"
	var finger2_pivot_path: String = wrist_pivot_path + "/Gripper/FingerPivot2"
	# The left gripper's finger pivots are direct children of GripperPivot;
	# the right and lower grippers place them under the Gripper body.
	if not model_poses.has(finger1_pivot_path):
		finger1_pivot_path = wrist_pivot_path + "/FingerPivot1"
	if not model_poses.has(finger2_pivot_path):
		finger2_pivot_path = wrist_pivot_path + "/FingerPivot2"
	if not model_poses.has(finger1_pivot_path):
		finger1_pivot_path = wrist_pivot_path + "/Gripper/Finger1Pivot"
	if not model_poses.has(finger2_pivot_path):
		finger2_pivot_path = wrist_pivot_path + "/Gripper/Finger2Pivot"
	var base_body_name: String = "RightArmBase" if id == "right" else ("LeftArmBase" if id == "left" else "LowerArmBase")
	var base_mesh_path: String = yaw_pivot_path + "/" + base_body_name + "/MeshInstance3D"
	var upper_mesh_path: String = path + "/MeshInstance3D"
	var fore_mesh_path: String = path + "/LowerArmPivot/LowerArm/MeshInstance3D2"
	var gripper_mesh_path: String = wrist_pivot_path + "/Gripper/MeshInstance3D"
	var finger1_mesh_path: String = finger1_pivot_path + "/Finger1/MeshInstance3D"
	var finger2_mesh_path: String = finger2_pivot_path + "/Finger2/MeshInstance3D"
	for required_path in [yaw_pivot_path, shoulder_pivot_path, elbow_pivot_path, wrist_pivot_path,
			finger1_pivot_path, finger2_pivot_path]:
		if not model_poses.has(required_path):
			push_error("ROX " + id + " arm is missing pivot transform: " + required_path)
			return
	for mesh_path in [base_mesh_path, upper_mesh_path, fore_mesh_path, gripper_mesh_path,
			finger1_mesh_path, finger2_mesh_path]:
		if not visuals.has(mesh_path):
			push_error("ROX " + id + " arm is missing visual mesh: " + mesh_path)
			return

	var yaw_pose: Transform3D = model_poses[yaw_pivot_path]
	var shoulder_pose: Transform3D = model_poses[shoulder_pivot_path]
	var elbow_pose: Transform3D = model_poses[elbow_pivot_path]
	var wrist_pose: Transform3D = model_poses[wrist_pivot_path]
	var finger1_pose: Transform3D = model_poses[finger1_pivot_path]
	var finger2_pose: Transform3D = model_poses[finger2_pivot_path]
	var pivot: Vector3 = shoulder_pose.origin
	var elbow: Vector3 = elbow_pose.origin
	var wrist_pos: Vector3 = wrist_pose.origin

	# The authored pivot frames define the hinge axes. All three arm hinges
	# must be parallel for this arm's planar IK/FK model to be valid.
	var yaw_axis_root: Vector3 = yaw_pose.basis.y.normalized()
	var shoulder_axis_root: Vector3 = shoulder_pose.basis.z.normalized()
	var elbow_axis_root: Vector3 = elbow_pose.basis.z.normalized()
	var wrist_axis_root: Vector3 = wrist_pose.basis.z.normalized()
	if yaw_axis_root.dot(Vector3.UP) < 0.98 or abs(yaw_axis_root.dot(shoulder_axis_root)) > 0.05:
		push_error("ROX " + id + " yaw pivot is not vertical/perpendicular to the arm plane.")
		return
	if shoulder_axis_root.dot(elbow_axis_root) < 0.98 or elbow_axis_root.dot(wrist_axis_root) < 0.98:
		push_error("ROX " + id + " arm pivot axes are not parallel; refusing to build an incorrect rig.")
		return

	var finger1_pos: Vector3 = finger1_pose.origin
	var finger2_pos: Vector3 = finger2_pose.origin
	if finger1_pos.distance_to(finger2_pos) < 0.05:
		push_error("ROX " + id + " finger pivots are coincident or too close.")
		return
	# The end-effector is the midpoint between the actual finger-tip mesh ends.
	var finger_tip_a: Vector3 = mesh_x_end(finger1_mesh_path, -1.0)
	var finger_tip_b: Vector3 = mesh_x_end(finger2_mesh_path, -1.0)
	var effector_pos: Vector3 = (finger_tip_a + finger_tip_b) * 0.5
	var upper_vector: Vector3 = elbow - pivot
	var fore_vector: Vector3 = wrist_pos - elbow
	var upper_length: float = upper_vector.length()
	var fore_length: float = fore_vector.length()
	if upper_length < 0.05 or fore_length < 0.05:
		push_error("ROX model has invalid pivot-to-pivot link lengths for arm: " + id)
		return
	if (abs(yaw_axis_root.dot(upper_vector.normalized())) > 0.05
			or abs(shoulder_axis_root.dot(upper_vector.normalized())) > 0.05
			or abs(elbow_axis_root.dot(fore_vector.normalized())) > 0.05
			or abs(wrist_axis_root.dot(fore_vector.normalized())) > 0.05):
		push_error("ROX " + id + " hinge axis is not perpendicular to its link; refusing to build the rig.")
		return

	# Store the geometry in the parent-body frame so FK/IK remain correct
	# when the torso rotates relative to the chassis.
	var parent_from_root: Basis = parent.global_basis.inverse() * global_basis
	var yaw_axis: Vector3 = (parent_from_root * yaw_axis_root).normalized()
	var shoulder_axis: Vector3 = (parent_from_root * shoulder_axis_root).normalized()
	var elbow_axis: Vector3 = (parent_from_root * elbow_axis_root).normalized()
	var wrist_axis: Vector3 = (parent_from_root * wrist_axis_root).normalized()
	var base_to_shoulder: Vector3 = parent_from_root * (pivot - yaw_pose.origin)
	var shoulder_to_elbow: Vector3 = parent_from_root * (elbow - pivot)
	var elbow_to_wrist: Vector3 = parent_from_root * (wrist_pos - elbow)
	var tip_offset: Vector3 = parent_from_root * (effector_pos - wrist_pos)
	arm_lengths[id] = {
		"upper": upper_length,
		"fore": fore_length,
		"tip": tip_offset.length(),
		"yaw_axis": yaw_axis,
		"shoulder_axis": shoulder_axis,
		"elbow_axis": elbow_axis,
		"wrist_axis": wrist_axis,
		"base_to_shoulder": base_to_shoulder,
		"shoulder_to_elbow": shoulder_to_elbow,
		"elbow_to_wrist": elbow_to_wrist,
		"tip_offset": tip_offset
	}

	var yaw_origin: Vector3 = yaw_pose.origin
	var yaw = body(id + "_yaw_link", yaw_origin, 0.6)
	attach(yaw, base_mesh_path, true)
	connect_joint(id + "_yaw", parent, yaw, yaw_origin, yaw_axis_root, -0.7, 0.7)
	var upper = body(id + "_upper", pivot, 2.0)
	attach(upper, upper_mesh_path, true)
	connect_joint(id + "_shoulder", yaw, upper, pivot, shoulder_axis_root, -1.35, 1.35)
	var fore = body(id + "_forearm", elbow, 1.5)
	attach(fore, fore_mesh_path, true)
	var wrist = body(id + "_wrist_link", wrist_pos, 0.5)
	attach(wrist, gripper_mesh_path, true)
	if id == "lower":
		attach(wrist, wrist_pivot_path + "/Gripper/Camera/camera_shape")
	var elbow_limit := 2.2 if id == "lower" else 1.7
	connect_joint(id + "_elbow", upper, fore, elbow, elbow_axis_root, -elbow_limit, elbow_limit)
	connect_joint(id + "_wrist", fore, wrist, wrist_pos, wrist_axis_root, -1.7, 1.7)

	var finger1 = body(id + "_finger1", finger1_pos, 0.12)
	attach(finger1, finger1_mesh_path, true)
	var finger2 = body(id + "_finger2", finger2_pos, 0.12)
	attach(finger2, finger2_mesh_path, true)
	# Each slider axis points from its finger pivot toward the opposite pivot,
	# so a positive logical command closes both fingers symmetrically.
	var finger1_close_axis: Vector3 = (finger2_pos - finger1_pos).normalized()
	var finger2_close_axis: Vector3 = -finger1_close_axis
	connect_finger(id + "_grip1", wrist, finger1, finger1_pos, finger1_close_axis)
	connect_finger(id + "_grip2", wrist, finger2, finger2_pos, finger2_close_axis)

	var tip := Marker3D.new()
	wrist.add_child(tip)
	tip.global_position = global_transform * effector_pos
	effectors[id] = tip

func connect_finger(id: String, a: RigidBody3D, b: RigidBody3D, pos: Vector3, axis_root: Vector3):
	var axis: Vector3 = axis_root.normalized()
	var h := SliderJoint3D.new()
	add_child(h)
	h.exclude_nodes_from_collision = true
	h.global_transform = global_transform * Transform3D(Basis(Quaternion(Vector3.RIGHT, axis)), pos)
	h.node_a = h.get_path_to(a)
	h.node_b = h.get_path_to(b)
	h.set_param(SliderJoint3D.PARAM_LINEAR_LIMIT_LOWER, -0.06)
	h.set_param(SliderJoint3D.PARAM_LINEAR_LIMIT_UPPER, 0.045)
	h.set_param(SliderJoint3D.PARAM_ANGULAR_LIMIT_LOWER, 0.0)
	h.set_param(SliderJoint3D.PARAM_ANGULAR_LIMIT_UPPER, 0.0)
	joints[id] = {"a":a,"b":b,"hinge":h,"axis":a.global_basis.inverse() * (global_basis * axis),
		"origin":a.to_local(b.global_position), "sign":1.0,"lo":-0.85,"hi":0.65,
		"wheel":false,"slider":true}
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
	var excluded: Array[RID] = [b.get_rid(), j.a.get_rid()]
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

func base_motion_clear(forward: float, yaw: float) -> bool:
	# Check the swept chassis footprint for both translation and rotation.
	# The short prediction horizon is deterministic collision protection,
	# not a navigation or steering policy.
	var query := PhysicsShapeQueryParameters3D.new()
	var shape := BoxShape3D.new()
	shape.size = Vector3(0.92,0.30,0.92)
	query.shape = shape
	var excluded: Array[RID] = []
	for part in parts.values():
		excluded.append(part.get_rid())
	query.exclude = excluded
	query.collision_mask = 3
	var space := get_world_3d().direct_space_state
	var horizon: float = 0.7
	var samples: int = 8
	for sample in range(1, samples + 1):
		var fraction := float(sample) / float(samples)
		var elapsed := horizon * fraction
		var turn := yaw * elapsed
		var local_offset: Vector3
		if abs(yaw) > 0.00001:
			# Exact differential-drive arc in the chassis frame.
			local_offset = Vector3(-forward / yaw * sin(turn), 0,
				forward / yaw * (1.0 - cos(turn)))
		else:
			local_offset = Vector3(-forward * elapsed, 0, 0)
		var pose := chassis.global_transform
		pose.basis = Basis(Vector3.UP, turn) * chassis.global_basis
		pose.origin = chassis.global_position + Vector3.UP * 0.27 + chassis.global_basis * local_offset
		query.transform = pose
		if not space.intersect_shape(query, 1).is_empty():
			return false
	return true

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
	if base.is_empty():
		# An arm-only command must not leave an earlier chassis command running.
		for wheel_id in wheel_lateral_offsets:
			targets["wheel_" + str(wheel_id)] = 0.0
		for axle_id in ["front", "rear"]:
			targets["steer_" + axle_id] = angle(joints["steer_" + axle_id])
	else:
		var forward: float = float(base.get("forward", 0.0))
		var yaw: float = float(base.get("yaw", 0.0))
		# Four-wheel steering follows the two physical axle pivots authored in
		# rox.tscn. Front/rear steering angles follow the requested body twist.
		for axle_id in ["front", "rear"]:
			var pivot_x: float = float(steering_pivot_x[axle_id])
			targets["steer_" + axle_id] = clamp(atan2(-yaw * pivot_x, forward), -0.72, 0.72)
		for wheel_id in wheel_positions:
			var wheel_key := "wheel_" + str(wheel_id)
			var wheel_pos: Vector3 = wheel_positions[wheel_id]
			var axle_id: String = "front" if str(wheel_id) in ["FL", "FR"] else "rear"
			var steer: float = targets["steer_" + axle_id]
			var rolling_direction: Vector3 = Basis(Vector3.UP, steer) * Vector3.LEFT
			var contact_velocity := Vector3(-forward + yaw * wheel_pos.z, 0.0, -yaw * wheel_pos.x)
			targets[wheel_key] = contact_velocity.dot(rolling_direction) / WHEEL_RADIUS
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
	var target_values := {}
	var tips := {}
	var contacts := {}
	var finger_contacts := {}
	for key in joints:
		if not joints[key].wheel:
			angles[key] = angle(joints[key])
			target_values[key] = targets[key]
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
	var wheel_targets := {}
	for wheel_id in wheel_lateral_offsets:
		wheel_targets[wheel_id] = targets["wheel_" + str(wheel_id)]
	return {"joints": angles, "targets": target_values, "wheel_targets": wheel_targets, "effectors":tips, "contacts":contacts, "finger_contacts":finger_contacts, "stopped": stopped, "blocked":blocked,
		"position":[pos.x,pos.y,pos.z], "basis":[[basis.x.x,basis.x.y,basis.x.z], [basis.y.x,basis.y.y,basis.y.z], [basis.z.x,basis.z.y,basis.z.z]], "estop":estop_latched}

func collision_count() -> int:
	var count := 0
	for b in parts.values():
		for other in b.get_colliding_bodies():
			if other in parts.values() or str(other.name).begins_with("Wall"):
				count += 1
	return count

func solve_ik(arm: String, target: Vector3) -> Dictionary:
	# Preserve the validated authored-frame analytic solver for both upper arms.
	# The lower arm retains the measured-FK numerical solver pending repeat validation.
	if arm in ["left", "right"]:
		return solve_ik_planar(arm, target)
	if arm != "lower":
		return {}

	if arm != "lower" or not arm_lengths.has(arm):
		return {}
	# Solve against the same measured FK model used by evaluation. A planar
	# closed-form solver is invalid when physics introduces small 3-D offsets.
	var keys: Array[String] = [arm+"_yaw", arm+"_shoulder", arm+"_elbow", arm+"_wrist"]
	var q: Array[float] = []
	var lower: Array[float] = []
	var upper: Array[float] = []
	for key in keys:
		q.append(clamp(angle(joints[key]), joints[key].lo, joints[key].hi))
		lower.append(joints[key].lo)
		upper.append(joints[key].hi)
	var target_local: Vector3 = chassis.to_local(target)
	var best_q: Array[float] = q.duplicate()
	var best_error := INF
	# Multiple elbow seeds avoid choosing only one side of a redundant 4-DOF pose.
	for seed in range(4):
		var candidate: Array[float] = q.duplicate()
		if seed == 1:
			candidate[2] = clamp(candidate[2] + 0.65, lower[2], upper[2])
		elif seed == 2:
			candidate[2] = clamp(candidate[2] - 0.65, lower[2], upper[2])
		elif seed == 3:
			candidate[0] = clamp(candidate[0] + 0.45, lower[0], upper[0])
			candidate[1] = clamp(candidate[1] - 0.35, lower[1], upper[1])
		for iteration in range(80):
			var values := {}
			for i in range(4):
				values[keys[i]] = candidate[i]
			var pose: Dictionary = forward_kinematics(arm, values)
			if pose.is_empty():
				break
			var point := Vector3(pose.target[0], pose.target[1], pose.target[2])
			var error: Vector3 = target_local - point
			var error_size := error.length()
			if error_size < best_error:
				best_error = error_size
				best_q = candidate.duplicate()
			if error_size < 0.002:
				return values
			var jac: Array[Vector3] = []
			for i in range(4):
				var step := 0.0005
				if candidate[i] + step > upper[i]:
					step = -step
				var probe: Array[float] = candidate.duplicate()
				probe[i] += step
				var probe_values := {}
				for k in range(4):
					probe_values[keys[k]] = probe[k]
				var probe_pose: Dictionary = forward_kinematics(arm, probe_values)
				if probe_pose.is_empty():
					jac.append(Vector3.ZERO)
				else:
					var probe_point := Vector3(probe_pose.target[0], probe_pose.target[1], probe_pose.target[2])
					jac.append((probe_point - point) / step)
			# Damped least squares: dq = J^T (J J^T + lambda^2 I)^-1 e.
			var a00 := 0.0009
			var a11 := 0.0009
			var a22 := 0.0009
			var a01 := 0.0
			var a02 := 0.0
			var a12 := 0.0
			for column in jac:
				a00 += column.x * column.x
				a11 += column.y * column.y
				a22 += column.z * column.z
				a01 += column.x * column.y
				a02 += column.x * column.z
				a12 += column.y * column.z
			var normal := Basis(
				Vector3(a00, a01, a02),
				Vector3(a01, a11, a12),
				Vector3(a02, a12, a22))
			var solved: Vector3 = normal.inverse() * error
			for i in range(4):
				candidate[i] = clamp(candidate[i] + clamp(jac[i].dot(solved), -0.2, 0.2), lower[i], upper[i])
	if best_error < 0.005:
		var result := {}
		for i in range(4):
			result[keys[i]] = best_q[i]
		return result
	return {}


func solve_ik_planar(arm: String, target: Vector3) -> Dictionary:
	if arm not in ["left","right","lower"] or not arm_lengths.has(arm):
		return {}
	var parent: RigidBody3D = joints[arm + "_yaw"].a
	var yaw_pivot: Vector3 = parts[arm + "_yaw_link"].global_position
	var v: Vector3 = parent.global_basis.inverse() * (target - yaw_pivot)
	# The analytic solver below is planar: yaw is about parent +Y and all
	# shoulder/elbow/wrist axes must be parent +Z. Refuse other rigs rather
	# than silently solving in the wrong coordinate plane.
	if arm_lengths[arm].yaw_axis.dot(Vector3.UP) < 0.98 or arm_lengths[arm].shoulder_axis.dot(Vector3.BACK) < 0.98:
		return {}
	if arm_lengths[arm].elbow_axis.dot(Vector3.BACK) < 0.98 or arm_lengths[arm].wrist_axis.dot(Vector3.BACK) < 0.98:
		return {}
	var fixed_offset: Vector3 = arm_lengths[arm].base_to_shoulder + arm_lengths[arm].tip_offset
	var yaw: float = atan2(v.z, -v.x)
	# Solve yaw against the real base-to-shoulder and tool offsets. A simple
	# atan2(v.z, -v.x) would be biased because the yaw pivot is offset from
	# the shoulder pivot on the upper arms.
	for iteration in range(8):
		var rotated: Vector3 = Basis(Vector3.UP, -yaw) * v
		var error: float = rotated.z - fixed_offset.z
		if abs(error) < 0.00001:
			break
		var epsilon := 0.001
		var next_rotated: Vector3 = Basis(Vector3.UP, -(yaw + epsilon)) * v
		var derivative: float = (next_rotated.z - rotated.z) / epsilon
		if abs(derivative) < 0.00001:
			return {}
		yaw -= error / derivative
	var planar_target: Vector3 = Basis(Vector3.UP, -yaw) * v - fixed_offset
	if abs(planar_target.z) > 0.01:
		return {}
	planar_target.z = 0.0
	var r: float = -planar_target.x
	var height: float = planar_target.y
	var l1: float = arm_lengths[arm].upper
	var l2: float = arm_lengths[arm].fore
	var d: float = (r*r + height*height - l1*l1 - l2*l2) / (2.0*l1*l2)
	if r < 0.0 or abs(d) > 1.005:
		return {}
	var elbow_ideal: float = acos(clamp(d, -1.0, 1.0))
	var shoulder_ideal: float = atan2(-height, r) - atan2(l2*sin(elbow_ideal), l1+l2*cos(elbow_ideal))
	# The lower arm's authored pivots have a small real rest-angle offset;
	# compensate from measured pivot-to-pivot vectors instead of assuming
	# both links are perfectly collinear in the imported model.
	var upper_rest_angle: float = atan2(arm_lengths[arm].shoulder_to_elbow.y, -arm_lengths[arm].shoulder_to_elbow.x)
	var fore_rest_angle: float = atan2(arm_lengths[arm].elbow_to_wrist.y, -arm_lengths[arm].elbow_to_wrist.x)
	var shoulder: float = shoulder_ideal + upper_rest_angle
	var elbow: float = elbow_ideal - upper_rest_angle + fore_rest_angle
	var result := {arm+"_yaw": yaw, arm+"_shoulder": shoulder, arm+"_elbow": elbow,
		arm+"_wrist": -shoulder-elbow}
	for key in result:
		if result[key] < joints[key].lo or result[key] > joints[key].hi:
			return {}
	return result

func forward_kinematics(arm: String, values: Dictionary) -> Dictionary:
	if arm not in ["left","right","lower"] or not arm_lengths.has(arm):
		return {}
	for suffix in ["yaw","shoulder","elbow","wrist"]:
		var key: String = arm + "_" + suffix
		if not values.has(key) or not (values[key] is float or values[key] is int):
			return {}
		if not is_finite(float(values[key])) or values[key] < joints[key].lo or values[key] > joints[key].hi:
			return {}
	var parent: RigidBody3D = joints[arm+"_yaw"].a
	var yaw_pivot: Vector3 = parts[arm+"_yaw_link"].global_position
	var yaw := Basis(arm_lengths[arm].yaw_axis, float(values[arm+"_yaw"]))
	var shoulder := Basis(arm_lengths[arm].shoulder_axis, float(values[arm+"_shoulder"]))
	var elbow := Basis(arm_lengths[arm].elbow_axis, float(values[arm+"_elbow"]))
	var wrist := Basis(arm_lengths[arm].wrist_axis, float(values[arm+"_wrist"]))
	var offset: Vector3 = yaw * (arm_lengths[arm].base_to_shoulder
		+ shoulder * arm_lengths[arm].shoulder_to_elbow
		+ shoulder * elbow * arm_lengths[arm].elbow_to_wrist
		+ shoulder * elbow * wrist * arm_lengths[arm].tip_offset)
	var p := chassis.to_local(yaw_pivot + parent.global_basis * offset)
	return {"target":[p.x,p.y,p.z]}
