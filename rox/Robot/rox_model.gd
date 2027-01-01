extends Node3D
class_name ROXModel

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
var cameras: Array[Camera3D] = []

func _ready() -> void:
	_build_model()

func _build_model() -> void:
	# Low wheeled platform with a rigid collision body.
	chassis = CharacterBody3D.new()
	chassis.name = "Chassis"
	add_child(chassis)
	var body_shape := CollisionShape3D.new()
	var body_box := BoxShape3D.new()
	body_box.size = Vector3(0.78, 0.25, 0.68)
	body_shape.shape = body_box
	body_shape.position.y = 0.20
	chassis.add_child(body_shape)
	_add_box(chassis, "LowerChassis", Vector3(0.82, 0.25, 0.72), Vector3(0, 0.20, 0), Color(0.08, 0.13, 0.19))
	_add_box(chassis, "FrontBumper", Vector3(0.72, 0.07, 0.08), Vector3(0, 0.28, 0.38), Color(0.18, 0.48, 0.62))
	for x in [-0.34, 0.34]:
		for z in [-0.27, 0.27]:
			var wheel := MeshInstance3D.new()
			wheel.name = "Wheel_%s_%s" % [str(x), str(z)]
			var wheel_mesh := CylinderMesh.new()
			wheel_mesh.top_radius = 0.14
			wheel_mesh.bottom_radius = 0.14
			wheel_mesh.height = 0.10
			wheel.mesh = wheel_mesh
			wheel.position = Vector3(x, 0.15, z)
			wheel.rotation.x = PI / 2.0
			wheel.material_override = _material(Color(0.025, 0.03, 0.04), 0.9)
			chassis.add_child(wheel)

	# 360-degree upper module. The capsule is the outer shell; the front bin is open.
	turret = Node3D.new()
	turret.name = "RotatingUpperModule"
	turret.position.y = 0.48
	chassis.add_child(turret)
	var shell := MeshInstance3D.new()
	shell.name = "CapsuleBody"
	var capsule := CapsuleMesh.new()
	capsule.radius = 0.30
	capsule.height = 1.18
	shell.mesh = capsule
	shell.position.y = 0.70
	shell.material_override = _material(Color(0.72, 0.78, 0.84), 0.28)
	turret.add_child(shell)
	_add_box(turret, "ShoulderCollar", Vector3(0.70, 0.12, 0.64), Vector3(0, 0.94, 0), Color(0.48, 0.57, 0.66))

	# Real hollow storage geometry: floor, two side walls and rear wall; front stays open.
	var bin_y := 0.69
	_add_box(turret, "StorageFloor", Vector3(0.40, 0.045, 0.32), Vector3(0, bin_y, 0.31), Color(0.07, 0.10, 0.14))
	_add_box(turret, "StorageLeftWall", Vector3(0.045, 0.25, 0.32), Vector3(-0.20, bin_y + 0.125, 0.31), Color(0.12, 0.18, 0.24))
	_add_box(turret, "StorageRightWall", Vector3(0.045, 0.25, 0.32), Vector3(0.20, bin_y + 0.125, 0.31), Color(0.12, 0.18, 0.24))
	_add_box(turret, "StorageRearWall", Vector3(0.40, 0.25, 0.045), Vector3(0, bin_y + 0.125, 0.15), Color(0.12, 0.18, 0.24))
	_add_box(turret, "StorageRim", Vector3(0.44, 0.035, 0.045), Vector3(0, bin_y + 0.25, 0.31), Color(0.22, 0.34, 0.43))

	# Camera 1: elevated forward-facing head camera.
	var mast := Node3D.new()
	mast.name = "TopCameraMast"
	mast.position = Vector3(0, 1.25, -0.02)
	turret.add_child(mast)
	_add_cylinder(mast, "Mast", 0.025, 0.34, Vector3(0, 0.17, 0), Color(0.12, 0.17, 0.22))
	_add_camera(mast, "TopCamera", Vector3(0, 0.36, 0.05), Vector3(-0.12, 0, 0))

	# Camera 2: fixed middle-body camera, separate from the head camera.
	_add_camera(turret, "MiddleCamera", Vector3(0, 0.88, 0.315), Vector3(-0.10, 0, 0))

	# Three arms: left and right upper manipulators, plus an offset floor arm.
	var left := _build_arm(turret, "UpperArmLeft", Vector3(-0.31, 0.98, -0.02), [0.34, 0.29, 0.18], 5, PI)
	var right := _build_arm(turret, "UpperArmRight", Vector3(0.31, 0.98, -0.02), [0.34, 0.29, 0.18], 5, 0.0)
	var floor_arm := _build_arm(chassis, "FloorArm", Vector3(0.16, 0.36, 0.30), [0.28, 0.23, 0.17], 4, -PI / 2.0)
	for item in [left, right, floor_arm]:
		for joint in item.joints:
			joint_nodes.append(joint)
		tool_nodes.append(item.tool)
	# Camera 3: only the lower arm carries a wrist camera.
	_add_camera(floor_arm.tool, "LowerArmCamera", Vector3(0.02, 0.08, 0.04), Vector3(-0.18, 0, 0))

	joint_angles = PackedFloat32Array()
	for index in range(JOINT_COUNT):
		joint_angles.append(0.0)
	joint_angles[12] = -0.7
	joint_angles[13] = 1.2
	joint_angles[14] = -0.5
	_apply_joint_angles()

func _build_arm(parent: Node3D, arm_name: String, mount: Vector3, lengths: Array, dof: int, yaw: float) -> Dictionary:
	var root := Node3D.new()
	root.name = arm_name
	root.position = mount
	root.rotation.y = yaw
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
			_add_box(pivot, "Link_%d" % index, Vector3(length, 0.075, 0.075), Vector3(length * 0.5, 0, 0), Color(0.25, 0.34, 0.44))
			var joint_cap := MeshInstance3D.new()
			joint_cap.name = "JointHousing_%d" % index
			var cap_mesh := SphereMesh.new()
			cap_mesh.radius = 0.065
			cap_mesh.height = 0.13
			joint_cap.mesh = cap_mesh
			joint_cap.material_override = _material(Color(0.10, 0.18, 0.25))
			pivot.add_child(joint_cap)
			var next := Node3D.new()
			next.position.x = length
			pivot.add_child(next)
			current = next
	var tool := Marker3D.new()
	tool.name = "ToolCenterPoint"
	current.add_child(tool)
	_add_box(current, "ToolHousing", Vector3(0.12, 0.10, 0.12), Vector3.ZERO, Color(0.10, 0.16, 0.22))
	# Visible two-finger gripper geometry.
	_add_box(current, "GripperPalm", Vector3(0.10, 0.08, 0.12), Vector3(0.07, 0, 0), Color(0.18, 0.28, 0.36))
	_add_box(current, "FingerLeft", Vector3(0.12, 0.025, 0.035), Vector3(0.17, 0.045, 0.055), Color(0.45, 0.56, 0.64))
	_add_box(current, "FingerRight", Vector3(0.12, 0.025, 0.035), Vector3(0.17, -0.045, 0.055), Color(0.45, 0.56, 0.64))
	return {"joints": joints, "tool": tool}

func _add_camera(parent: Node3D, node_name: String, offset: Vector3, angles: Vector3) -> Camera3D:
	var camera := Camera3D.new()
	camera.name = node_name
	camera.position = offset
	camera.rotation = angles
	camera.fov = 72.0
	camera.near = 0.03
	camera.far = 18.0
	camera.cull_mask = 1
	parent.add_child(camera)
	cameras.append(camera)
	return camera

func _material(color: Color, metallic: float = 0.12) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.albedo_color = color
	material.metallic = metallic
	material.roughness = 0.42
	return material

func _add_box(parent: Node3D, node_name: String, size: Vector3, offset: Vector3, color: Color) -> void:
	var node := MeshInstance3D.new()
	node.name = node_name
	var mesh := BoxMesh.new()
	mesh.size = size
	node.mesh = mesh
	node.position = offset
	node.material_override = _material(color)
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
	node.material_override = _material(color)
	parent.add_child(node)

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
		"joint_angles": get_joint_angles(),
		"arm_count": ARM_COUNT,
		"camera_count": cameras.size()
	}

func _rox_metrics() -> Dictionary:
	return {"joint_count": 15.0, "arm_count": 3.0, "camera_count": float(cameras.size()), "base_x_m": chassis.position.x, "base_z_m": chassis.position.z}

func apply_control_action(values: Array) -> void:
	if values.size() != 18:
		push_error("ROX expects 18 normalized control values.")
		return
	for value in values:
		if not is_finite(float(value)):
			push_error("ROX control values must be finite.")
			return
	chassis.position.x = clampf(chassis.position.x + float(values[0]) * 0.02, -2.5, 2.5)
	chassis.position.z = clampf(chassis.position.z + float(values[1]) * 0.02, -2.5, 2.5)
	chassis.rotation.y = wrapf(chassis.rotation.y + float(values[2]) * 0.025, -PI, PI)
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
