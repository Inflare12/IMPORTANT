extends "res://rox_model.gd"

const MAX_STEPS := 300
const ACTION_RATE := 1.8
const SUCCESS_DISTANCE := 0.13
const ACTION_COUNT := 18

var target: MeshInstance3D
var action := PackedFloat32Array()
var active_arm := 0
var episode_steps := 0
var episode_reward := 0.0
var last_distance := 0.0
var terminated := false

func _ready() -> void:
	super._ready()
	_build_training_world()
	_rox_reset()

func _build_training_world() -> void:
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

func _rox_reset(options: Dictionary = {}) -> Dictionary:
	if options.has("seed"):
		seed(int(options["seed"]))
	for index in range(JOINT_COUNT):
		joint_angles[index] = 0.0
	joint_angles[12] = -0.7
	joint_angles[13] = 1.2
	joint_angles[14] = -0.5
	action = PackedFloat32Array()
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

func _active_distance() -> float:
	return tool_nodes[active_arm].global_position.distance_to(target.global_position)

func _observation() -> Array:
	var result: Array = [
		chassis.position.x / 3.0,
		chassis.position.z / 3.0,
		chassis.rotation.y / PI
	]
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
