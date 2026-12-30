extends Node3D

const MAX_STEPS := 300
const ACTION_RATE := 1.8
const SUCCESS_DISTANCE := 0.13
const JOINT_COUNT := 15
const ACTION_COUNT := 18
const ARM_COUNT := 3
const JOINT_LIMITS := [
	PI,
	1.4, 1.2, 1.8, 1.4, 1.5,
	1.4, 1.2, 1.8, 1.4, 1.5,
	1.4, 1.2, 1.8, 1.4
]

var chassis: Node3D
var turret: Node3D
var joint_angles := PackedFloat32Array()
var action := PackedFloat32Array()
var joint_nodes: Array[Node3D] = []
var tool_nodes: Array[Marker3D] = []
var target: MeshInstance3D
var active_arm := 0
var episode_steps := 0
var episode_reward := 0.0
var last_distance := 0.0
var terminated := false

func _ready() -> void:
	_build_world()
	_rox_reset()

func _build_world() -> void:
	var light := DirectionalLight3D.new()
	light.rotation = Vector3(-0.8, -0.5, 0.0)
	add_child(light)

	var camera := Camera3D.new()
	camera.position = Vector3(2.8, 2.5, 4.8)
	camera.look_at(Vector3(0.0, 1.0, 0.0))
	camera.current = true
	add_child(camera)

	var floor := MeshInstance3D.new()
	var floor_mesh := BoxMesh.new()
	floor_mesh.size = Vector3(8.0, 0.1, 8.0)
	floor.mesh = floor_mesh
	floor.position.y = -0.08
	var floor_material := StandardMaterial3D.new()
	floor_material.albedo_color = Color(0.18, 0.2, 0.24)
	floor.material_override = floor_material
	add_child(floor)

	chassis = Node3D.new()
	chassis.name = "Chassis"
	add_child(chassis)
	_add_box(chassis, "ChassisShell", Vector3(0.72, 0.28, 0.62), Vector3(0, 0.22, 0), Color(0.12, 0.16, 0.22))
	for x in [-0.31, 0.31]:
		for z in [-0.29, 0.29]:
			var wheel := MeshInstance3D.new()
			var wheel_mesh := CylinderMesh.new()
			wheel_mesh.top_radius = 0.14
			wheel_mesh.bottom_radius = 0.14
			wheel_mesh.height = 0.09
			wheel.mesh = wheel_mesh
			wheel.position = Vector3(x, 0.16, z)
			wheel.rotation.x = PI / 2.0
			var wheel_material := StandardMaterial3D.new()
			wheel_material.albedo_color = Color(0.035, 0.04, 0.05)
			wheel.material_override = wheel_material
			chassis.add_child(wheel)

	turret = Node3D.new()
	turret.name = "RotatingUpperModule"
	turret.position.y = 0.48
	chassis.add_child(turret)
	var capsule := MeshInstance3D.new()
	var capsule_mesh := CapsuleMesh.new()
	capsule_mesh.radius = 0.28
	capsule_mesh.height = 1.05
	capsule.mesh = capsule_mesh
	capsule.position.y = 0.72
	var shell_material := StandardMaterial3D.new()
	shell_material.albedo_color = Color(0.72, 0.78, 0.84)
	capsule.material_override = shell_material
	turret.add_child(capsule)

	# Open-top payload pocket: floor and three sides, leaving the top accessible.
	var pocket_material := StandardMaterial3D.new()
	pocket_material.albedo_color = Color(0.08, 0.11, 0.15)
	_add_box(turret, "PayloadPocketFloor", Vector3(0.34, 0.035, 0.25), Vector3(0, 0.62, 0.27), Color(0.08, 0.11, 0.15))
	_add_box(turret, "PayloadPocketLeft", Vector3(0.035, 0.22, 0.25), Vector3(-0.17, 0.73, 0.27), Color(0.08, 0.11, 0.15))
	_add_box(turret, "PayloadPocketRight", Vector3(0.035, 0.22, 0.25), Vector3(0.17, 0.73, 0.27), Color(0.08, 0.11, 0.15))
	_add_box(turret, "PayloadPocketBack", Vector3(0.34, 0.22, 0.035), Vector3(0, 0.73, 0.15), Color(0.08, 0.11, 0.15))

	var antenna := Node3D.new()
	antenna.name = "HeadCameraStalk"
	antenna.position = Vector3(0, 1.2, 0)
	turret.add_child(antenna)
	_add_cylinder(antenna, "Stalk", 0.025, 0.38, Vector3(0, 0.19, 0), Color(0.16, 0.2, 0.25))
	_add_box(antenna, "HeadCamera", Vector3(0.16, 0.1, 0.12), Vector3(0, 0.42, 0), Color(0.08, 0.12, 0.18))

	var left := _build_arm(turret, "UpperArmLeft", Vector3(0.23, 0.96, -0.22), [0.34, 0.29, 0.18], 5)
	var right := _build_arm(turret, "UpperArmRight", Vector3(0.23, 0.96, 0.22), [0.34, 0.29, 0.18], 5)
	var floor_arm := _build_arm(chassis, "FloorArm", Vector3(0.12, 0.35, 0.31), [0.27, 0.22, 0.16], 4)
	for item in [left, right, floor_arm]:
		for joint in item.joints:
			joint_nodes.append(joint)
		tool_nodes.append(item.tool)

	target = MeshInstance3D.new()
	target.name = "TrainingTarget"
	var target_mesh := SphereMesh.new()
	target_mesh.radius = 0.09
	target_mesh.height = 0.18
	target.mesh = target_mesh
	var target_material := StandardMaterial3D.new()
	target_material.albedo_color = Color(0.2, 0.95, 0.32)
	target.material_override = target_material
	add_child(target)

func _build_arm(parent: Node3D, arm_name: String, mount: Vector3, lengths: Array, dof: int) -> Dictionary:
	var root := Node3D.new()
	root.name = arm_name
	root.position = mount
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
	var camera := Camera3D.new()
	camera.name = "WristCamera"
	camera.position = Vector3(0.06, 0.08, 0.08)
	current.add_child(camera)
	return {"joints": joints, "tool": tool}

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

func _rox_reset(options: Dictionary = {}) -> Dictionary:
	if options.has("seed"):
		seed(int(options["seed"]))
	joint_angles = PackedFloat32Array()
	action = PackedFloat32Array()
	for index in range(JOINT_COUNT):
		joint_angles.append(0.0)
	for index in range(ACTION_COUNT):
		action.append(0.0)
	chassis.position = Vector3.ZERO
	chassis.rotation = Vector3.ZERO
	turret.rotation = Vector3.ZERO
	active_arm = randi_range(0, ARM_COUNT - 1)
	episode_steps = 0
	episode_reward = 0.0
	terminated = false
	_apply_joint_angles()
	var origin := tool_nodes[active_arm].global_position
	target.global_position = origin + Vector3(randf_range(-0.28, 0.28), randf_range(-0.22, 0.22), randf_range(-0.28, 0.28))
	last_distance = _active_distance()
	return {"observation": _observation(), "distance": last_distance, "active_arm": active_arm}

func _rox_command(params: Dictionary) -> Dictionary:
	if terminated:
		return {"error": "Episode is terminated; reset before sending actions."}
	var values = params.get("actions", [])
	if not (values is Array) or values.size() != ACTION_COUNT:
		return {"error": "Expected 18 actions: base motion, turret rotation and 14 arm joints."}
	for index in range(ACTION_COUNT):
		var value := float(values[index])
		if not is_finite(value):
			return {"error": "Joint actions must be finite."}
		action[index] = clampf(value, -1.0, 1.0)
	return {"accepted": true}

func _rox_step() -> Dictionary:
	if terminated:
		return {"error": "Episode is terminated; reset before stepping."}
	chassis.position.x = clampf(chassis.position.x + action[0] * 0.02, -2.5, 2.5)
	chassis.position.z = clampf(chassis.position.z + action[1] * 0.02, -2.5, 2.5)
	chassis.rotation.y = wrapf(chassis.rotation.y + action[2] * 0.025, -PI, PI)
	joint_angles[0] = clampf(joint_angles[0] + action[3] * ACTION_RATE * 0.05, -PI, PI)
	for index in range(14):
		var limit: float = JOINT_LIMITS[index + 1]
		joint_angles[index + 1] = clampf(joint_angles[index + 1] + action[index + 4] * ACTION_RATE * 0.05, -limit, limit)
	_apply_joint_angles()
	episode_steps += 1
	var distance := _active_distance()
	var reward := (last_distance - distance) * 8.0 - 0.002
	var reached := distance <= SUCCESS_DISTANCE
	if reached:
		reward += 5.0
		terminated = true
	elif episode_steps >= MAX_STEPS:
		terminated = true
	episode_reward += reward
	last_distance = distance
	return {
		"observation": _observation(),
		"reward": reward,
		"terminated": reached,
		"truncated": episode_steps >= MAX_STEPS and not reached,
		"distance": distance,
		"steps": episode_steps,
		"episode_reward": episode_reward,
		"active_arm": active_arm
	}

func _apply_joint_angles() -> void:
	turret.rotation.y = joint_angles[0]
	var offset := 1
	for arm_index in range(ARM_COUNT):
		var count := 5 if arm_index < 2 else 4
		for joint_index in range(count):
			var joint := joint_nodes[offset + joint_index]
			var angle := joint_angles[offset + joint_index]
			match joint_index:
				0: joint.rotation.y = angle
				1, 2, 3: joint.rotation.z = angle
				4: joint.rotation.x = angle
		offset += count

func _active_distance() -> float:
	return tool_nodes[active_arm].global_position.distance_to(target.global_position)

func _observation() -> Array:
	var result: Array = []
	result.append(chassis.position.x / 3.0)
	result.append(chassis.position.z / 3.0)
	result.append(chassis.rotation.y / PI)
	for index in range(JOINT_COUNT):
		result.append(joint_angles[index] / JOINT_LIMITS[index])
	for tool in tool_nodes:
		var delta := target.global_position - tool.global_position
		result.append(delta.x / 2.0)
		result.append(delta.y / 2.0)
		result.append(delta.z / 2.0)
	for arm_index in range(ARM_COUNT):
		result.append(1.0 if arm_index == active_arm else 0.0)
	return result

func _rox_state() -> Dictionary:
	return {"steps": episode_steps, "distance": _active_distance(), "active_arm": active_arm, "terminated": terminated}

func _rox_metrics() -> Dictionary:
	return {"episode_steps": float(episode_steps), "distance_m": _active_distance(), "episode_reward": episode_reward}
