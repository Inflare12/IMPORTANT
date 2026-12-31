extends Node3D

const JOINT_COUNT := 15
const ARM_COUNT := 3
const JOINT_LIMITS := [
	PI,
	1.4, 1.2, 1.8, 1.4, 1.5,
	1.4, 1.2, 1.8, 1.4, 1.5,
	1.4, 1.2, 1.8, 1.4
]

var chassis: CharacterBody3D
var turret: Node3D
var joint_angles := PackedFloat32Array()
var joint_nodes: Array[Node3D] = []
var tool_nodes: Array[Marker3D] = []
var grasp_sensors: Array[Area3D] = []
var gripper_fingers: Array[Array] = []
var gripper_open := [true, true, true]
var last_base_collision_blocked := false

func _ready() -> void:
	_build_model()

func _build_model() -> void:
	chassis = CharacterBody3D.new()
	chassis.name = "Chassis"
	add_child(chassis)
	var body_shape := CollisionShape3D.new()
	var body_box := BoxShape3D.new()
	body_box.size = Vector3(0.78, 0.25, 0.68)
	body_shape.shape = body_box
	body_shape.position.y = 0.20
	chassis.add_child(body_shape)
	_add_box(chassis, "ChassisShell", Vector3(0.82, 0.25, 0.72), Vector3(0, 0.20, 0), Color(0.08, 0.13, 0.19))
	_add_box(chassis, "FrontBumper", Vector3(0.72, 0.07, 0.08), Vector3(0, 0.28, 0.38), Color(0.18, 0.48, 0.62))
	for x in [-0.31, 0.31]:
		for z in [-0.29, 0.29]:
			var wheel := MeshInstance3D.new()
			var wheel_mesh := CylinderMesh.new()
			wheel_mesh.top_radius = 0.14
			wheel_mesh.bottom_radius = 0.14
			wheel_mesh.height = 0.09
			wheel.mesh = wheel_mesh
			# Floor top is -0.03 m; wheel radius is 0.14 m, so center at 0.11 m for contact.
			wheel.position = Vector3(x, 0.11, z)
			wheel.rotation.z = PI / 2.0
			var wheel_material := StandardMaterial3D.new()
			wheel_material.albedo_color = Color(0.035, 0.04, 0.05)
			wheel.material_override = wheel_material
			chassis.add_child(wheel)

	turret = Node3D.new()
	turret.name = "RotatingUpperModule"
	turret.position.y = 0.48
	chassis.add_child(turret)
	_add_cylinder(turret, "RotatingTurntable", 0.25, 0.16, Vector3(0, -0.08, 0), Color(0.20, 0.25, 0.31))
	var capsule := MeshInstance3D.new()
	var capsule_mesh := CapsuleMesh.new()
	capsule_mesh.radius = 0.30
	capsule_mesh.height = 1.18
	capsule.mesh = capsule_mesh
	capsule.position.y = 0.70
	var shell_material := StandardMaterial3D.new()
	shell_material.albedo_color = Color(0.72, 0.78, 0.84)
	capsule.material_override = shell_material
	turret.add_child(capsule)

	_add_box(turret, "PayloadPocketFloor", Vector3(0.34, 0.035, 0.25), Vector3(0, 0.62, 0.27), Color(0.08, 0.11, 0.15))
	_add_box(turret, "PayloadPocketLeft", Vector3(0.035, 0.22, 0.25), Vector3(-0.17, 0.73, 0.27), Color(0.08, 0.11, 0.15))
	_add_box(turret, "PayloadPocketRight", Vector3(0.035, 0.22, 0.25), Vector3(0.17, 0.73, 0.27), Color(0.08, 0.11, 0.15))
	_add_box(turret, "PayloadPocketBack", Vector3(0.34, 0.22, 0.035), Vector3(0, 0.73, 0.15), Color(0.08, 0.11, 0.15))

	var antenna := Node3D.new()
	antenna.name = "HeadCameraStalk"
	antenna.position = Vector3(0, 1.2, 0)
	turret.add_child(antenna)
	_add_cylinder(antenna, "Stalk", 0.025, 0.38, Vector3(0, 0.19, 0), Color(0.16, 0.2, 0.25))
	_add_box(antenna, "HeadCameraHousing", Vector3(0.16, 0.1, 0.12), Vector3(0, 0.42, 0), Color(0.08, 0.12, 0.18))
	var head_camera := Camera3D.new()
	head_camera.name = "TopCamera"
	head_camera.cull_mask = 1
	head_camera.position = Vector3(0, 0.42, 0.09)
	head_camera.fov = 72.0
	antenna.add_child(head_camera)

	var middle_camera := Camera3D.new()
	middle_camera.name = "MiddleCamera"
	middle_camera.position = Vector3(0, 0.88, 0.315)
	middle_camera.rotation.x = -0.10
	middle_camera.fov = 72.0
	middle_camera.cull_mask = 1
	turret.add_child(middle_camera)

	var left := _build_arm(turret, "UpperArmLeft", Vector3(-0.31, 0.98, -0.02), [0.34, 0.29, 0.18], 5, PI, false)
	var right := _build_arm(turret, "UpperArmRight", Vector3(0.31, 0.98, -0.02), [0.34, 0.29, 0.18], 5, 0.0, false)
	var floor_arm := _build_arm(chassis, "FloorArm", Vector3(0.16, 0.36, 0.30), [0.28, 0.23, 0.17], 4, -PI / 2.0, true)
	for item in [left, right, floor_arm]:
		for joint in item.joints:
			joint_nodes.append(joint)
		tool_nodes.append(item.tool)
		grasp_sensors.append(item.grasp_sensor)
		gripper_fingers.append(item.fingers)

	joint_angles = PackedFloat32Array()
	for index in range(JOINT_COUNT):
		joint_angles.append(0.0)
	joint_angles[12] = -0.7
	joint_angles[13] = 1.2
	joint_angles[14] = -0.5
	_apply_joint_angles()

func _build_arm(parent: Node3D, arm_name: String, mount: Vector3, lengths: Array, dof: int, base_yaw: float, camera_enabled: bool) -> Dictionary:
	var root := Node3D.new()
	root.name = arm_name
	root.position = mount
	root.rotation.y = base_yaw
	parent.add_child(root)
	var joints: Array[Node3D] = []
	var current: Node3D = root
	for index in range(dof):
		var pivot := Node3D.new()
		pivot.name = ["BaseYaw", "ShoulderPitch", "ElbowPitch", "WristPitch", "WristRoll"][index]
		current.add_child(pivot)
		joints.append(pivot)
		if index < lengths.size():
			var length: float = lengths[index]
			_add_box(pivot, "Link_%d" % index, Vector3(length, 0.075 if dof == 5 else 0.065, 0.075 if dof == 5 else 0.065), Vector3(length * 0.5, 0, 0), Color(0.28, 0.36, 0.46))
			var next := Node3D.new()
			next.position.x = length
			pivot.add_child(next)
			current = next
	var tool := Marker3D.new()
	tool.name = "ToolCamera"
	current.add_child(tool)
	_add_box(current, "ToolHousing", Vector3(0.12, 0.1, 0.12), Vector3.ZERO, Color(0.12, 0.17, 0.22))
	var finger_a := Node3D.new()
	finger_a.name = "GripperFingerLeft"
	finger_a.position = Vector3(0.0, 0.0, -0.055)
	current.add_child(finger_a)
	_add_box(finger_a, "FingerMesh", Vector3(0.13, 0.035, 0.035), Vector3(0.075, 0.0, 0.0), Color(0.12, 0.17, 0.22))
	var finger_b := Node3D.new()
	finger_b.name = "GripperFingerRight"
	finger_b.position = Vector3(0.0, 0.0, 0.055)
	current.add_child(finger_b)
	_add_box(finger_b, "FingerMesh", Vector3(0.13, 0.035, 0.035), Vector3(0.075, 0.0, 0.0), Color(0.12, 0.17, 0.22))
	var grasp_sensor := Area3D.new()
	grasp_sensor.name = "GraspContactSensor"
	grasp_sensor.collision_layer = 0
	grasp_sensor.collision_mask = 1
	grasp_sensor.monitoring = true
	var grasp_shape := CollisionShape3D.new()
	var grasp_sphere := SphereShape3D.new()
	grasp_sphere.radius = 0.075
	grasp_shape.shape = grasp_sphere
	grasp_sensor.add_child(grasp_shape)
	current.add_child(grasp_sensor)
	if camera_enabled:
		var camera := Camera3D.new()
		camera.name = "LowerArmCamera"
		camera.position = Vector3(0.02, 0.08, 0.04)
		camera.rotation.x = -0.18
		camera.fov = 72.0
		camera.cull_mask = 1
		current.add_child(camera)
	return {"joints": joints, "tool": tool, "grasp_sensor": grasp_sensor, "fingers": [finger_a, finger_b]}

func _add_box(parent: Node3D, node_name: String, size: Vector3, offset: Vector3, color: Color) -> void:
	var node := MeshInstance3D.new()
	node.name = node_name
	var mesh := BoxMesh.new()
	mesh.size = size
	node.mesh = mesh
	node.position = offset
	var material := StandardMaterial3D.new()
	material.albedo_color = color
	node.material_override = material
	parent.add_child(node)

func _add_cylinder(parent: Node3D, node_name: String, radius: float, height: float, offset: Vector3, color: Color) -> void:
	var node := MeshInstance3D.new()
	node.name = node_name
	var mesh := CylinderMesh.new()
	mesh.top_radius = radius
	mesh.bottom_radius = radius
	mesh.height = height
	node.mesh = mesh
	node.position = offset
	var material := StandardMaterial3D.new()
	material.albedo_color = color
	node.material_override = material
	parent.add_child(node)

func set_gripper_open(arm_index: int, is_open: bool) -> void:
	if arm_index < 0 or arm_index >= gripper_fingers.size():
		return
	gripper_open[arm_index] = is_open
	var spread := 0.42 if is_open else 0.0
	gripper_fingers[arm_index][0].rotation.y = spread
	gripper_fingers[arm_index][1].rotation.y = -spread

func set_joint_angles(values: Array) -> void:
	if values.size() != JOINT_COUNT:
		push_error("ROX expects 15 joint angles.")
		return
	for index in range(JOINT_COUNT):
		joint_angles[index] = clampf(float(values[index]), -JOINT_LIMITS[index], JOINT_LIMITS[index])
	_apply_joint_angles()


func _rox_command(params: Dictionary) -> Dictionary:
	var command_params: Dictionary = params.get("params", params)
	var values = command_params.get("actions", [])
	if not (values is Array) or values.size() != 18:
		return {"error": "ROX command requires 18 normalized control values."}
	for value in values:
		if not is_finite(float(value)):
			return {"error": "ROX command values must be finite."}
	apply_control_action(values)
	return {"accepted": true, "joint_angles": get_joint_angles()}

func _rox_reset(_options: Dictionary = {}) -> Dictionary:
	chassis.position = Vector3.ZERO
	chassis.rotation = Vector3.ZERO
	joint_angles.fill(0.0)
	joint_angles[12] = -0.7
	joint_angles[13] = 1.2
	joint_angles[14] = -0.5
	_apply_joint_angles()
	return _rox_state()

func _rox_step() -> Dictionary:
	return {"state": _rox_state()}

func _rox_state() -> Dictionary:
	return {
		"base_position": [chassis.position.x, chassis.position.y, chassis.position.z],
		"base_yaw": chassis.rotation.y,
		"base_collision_blocked": last_base_collision_blocked,
		"joint_angles": get_joint_angles()
	}

func _rox_metrics() -> Dictionary:
	return {"joint_count": 15.0, "arm_count": 3.0, "base_x_m": chassis.position.x, "base_z_m": chassis.position.z}

func apply_control_action(values: Array) -> void:
	if values.size() != 18:
		push_error("ROX expects 18 normalized control values.")
		return
	for value in values:
		if not is_finite(float(value)):
			push_error("ROX control values must be finite.")
			return
	chassis.rotation.y = wrapf(chassis.rotation.y + float(values[2]) * 0.025, -PI, PI)
	var requested_motion := Vector3(float(values[0]) * 0.02, 0.0, float(values[1]) * 0.02)
	last_base_collision_blocked = false
	if requested_motion.length_squared() > 0.0:
		if chassis.test_move(chassis.global_transform, requested_motion):
			last_base_collision_blocked = true
		else:
			chassis.global_position.x = clampf(chassis.global_position.x + requested_motion.x, -2.5, 2.5)
			chassis.global_position.z = clampf(chassis.global_position.z + requested_motion.z, -2.5, 2.5)
	var next_angles: Array = []
	next_angles.append(clampf(joint_angles[0] + float(values[3]) * 1.8 * 0.05, -PI, PI))
	for index in range(14):
		var limit: float = JOINT_LIMITS[index + 1]
		next_angles.append(clampf(joint_angles[index + 1] + float(values[index + 4]) * 1.8 * 0.05, -limit, limit))
	set_joint_angles(next_angles)

func get_joint_angles() -> Array:
	var values: Array = []
	for angle in joint_angles:
		values.append(angle)
	return values

func _apply_joint_angles() -> void:
	turret.rotation.y = joint_angles[0]
	var offset := 1
	for arm_index in range(ARM_COUNT):
		var count := 5 if arm_index < 2 else 4
		for joint_index in range(count):
			var joint := joint_nodes[offset - 1 + joint_index]
			var angle := joint_angles[offset + joint_index]
			match joint_index:
				0: joint.rotation.y = angle
				1, 2, 3: joint.rotation.z = angle
				4: joint.rotation.x = angle
		offset += count
