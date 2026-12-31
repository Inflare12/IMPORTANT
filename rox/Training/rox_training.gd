extends "res://rox_model.gd"

const LIDAR_SCRIPT = preload("res://rox_lidar.gd")

const MAX_STEPS := 300
const ACTION_RATE := 1.8
const SUCCESS_DISTANCE := 0.13
const ACTION_COUNT := 18
const GRIPPER_CONTACT_RADIUS_M := 0.075
const TARGET_COLLIDER_RADIUS_M := 0.09

var target: RigidBody3D
var held_by_arm := -1
var grasp_contact_by_arm: Array[bool] = [false, false, false]
var training_camera: Camera3D
var training_light: DirectionalLight3D
var lidar_sensor
var obstacle_bodies: Array[AnimatableBody3D] = []
var obstacle_shapes: Array[BoxShape3D] = []
var obstacle_meshes: Array[BoxMesh] = []
var obstacle_mesh_nodes: Array[MeshInstance3D] = []
var dynamic_obstacle: AnimatableBody3D
var dynamic_obstacle_origin := Vector3.ZERO
var dynamic_time_s := 0.0
var environment_profile := "empty_indoor"
var environment_seed := 0
var environment_start_position := Vector3.ZERO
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

func _physics_process(delta: float) -> void:
	if dynamic_obstacle != null and is_instance_valid(dynamic_obstacle):
		dynamic_time_s += delta
		dynamic_obstacle.position.x = dynamic_obstacle_origin.x + sin(dynamic_time_s * 0.8) * 0.45
	_update_grasp_contacts()

func _update_grasp_contacts() -> void:
	if target == null or chassis == null or not is_inside_tree():
		return
	var target_shape_node := target.get_node_or_null("CollisionShape3D") as CollisionShape3D
	if target_shape_node == null or not (target_shape_node.shape is SphereShape3D):
		grasp_contact_by_arm.fill(false)
		return
	var target_sphere := target_shape_node.shape as SphereShape3D
	for arm_index in range(grasp_sensors.size()):
		grasp_contact_by_arm[arm_index] = false
		var sensor_shape_node := grasp_sensors[arm_index].get_node_or_null("CollisionShape3D") as CollisionShape3D
		if sensor_shape_node == null or not (sensor_shape_node.shape is SphereShape3D):
			continue
		var sensor_sphere := sensor_shape_node.shape as SphereShape3D
		var center_distance := sensor_shape_node.global_position.distance_to(target_shape_node.global_position)
		# Exact sphere/sphere collider overlap; no arbitrary centre-distance threshold.
		grasp_contact_by_arm[arm_index] = center_distance <= sensor_sphere.radius + target_sphere.radius

func _build_training_world() -> void:
	training_light = DirectionalLight3D.new()
	training_light.rotation = Vector3(-0.8, -0.5, 0.0)
	add_child(training_light)

	training_camera = Camera3D.new()
	training_camera.name = "TrainingCamera"
	training_camera.position = Vector3(0.0, 2.6, 4.8)
	training_camera.rotation = Vector3(-0.32, 0.0, 0.0)
	training_camera.cull_mask = 1
	chassis.add_child(training_camera)
	training_camera.current = true

	lidar_sensor = LIDAR_SCRIPT.new()
	lidar_sensor.name = "ROXLidar2D"
	chassis.add_child(lidar_sensor)
	lidar_sensor.position = Vector3(0.0, 0.48, 0.0)
	lidar_sensor.configure(chassis)

	var floor_body := StaticBody3D.new()
	floor_body.name = "TrainingFloor"
	var floor_shape := CollisionShape3D.new()
	var floor_box := BoxShape3D.new()
	floor_box.size = Vector3(30.0, 0.1, 30.0)
	floor_shape.shape = floor_box
	floor_shape.position.y = -0.08
	floor_body.add_child(floor_shape)
	var floor := MeshInstance3D.new()
	var floor_mesh := BoxMesh.new()
	floor_mesh.size = Vector3(30.0, 0.1, 30.0)
	floor.mesh = floor_mesh
	floor.position.y = -0.08
	var floor_material := StandardMaterial3D.new()
	floor_material.albedo_color = Color(0.18, 0.2, 0.24)
	floor.material_override = floor_material
	floor_body.add_child(floor)
	add_child(floor_body)

	# A reusable bank of physical collision bodies is configured per seeded environment.
	_add_training_obstacle("EnvironmentObstacle0", Vector3(0.0, 0.4, -1.5), Vector3(0.55, 0.8, 0.18))
	_add_training_obstacle("EnvironmentObstacle1", Vector3(1.45, 0.4, 0.25), Vector3(0.18, 0.8, 0.65))
	_add_training_obstacle("EnvironmentObstacle2", Vector3(-1.35, 0.4, -0.55), Vector3(0.18, 0.8, 0.55))
	_add_training_obstacle("EnvironmentObstacle3", Vector3(0.8, 0.4, 1.4), Vector3(0.7, 0.8, 0.18))
	_add_training_obstacle("EnvironmentObstacle4", Vector3(-0.8, 0.4, 1.7), Vector3(0.6, 0.8, 0.18))
	_add_training_obstacle("EnvironmentObstacle5", Vector3(2.0, 0.4, -1.0), Vector3(0.18, 0.8, 0.7))
	_add_training_obstacle("EnvironmentObstacle6", Vector3(8.0, 0.6, -7.0), Vector3(1.2, 1.2, 1.2))
	_add_training_obstacle("EnvironmentObstacle7", Vector3(-8.0, 0.6, -6.0), Vector3(1.2, 1.2, 1.2))
	_add_training_obstacle("EnvironmentObstacle8", Vector3(7.0, 0.6, 8.0), Vector3(1.2, 1.2, 1.2))
	_add_training_obstacle("EnvironmentObstacle9", Vector3(-7.0, 0.6, 8.0), Vector3(1.2, 1.2, 1.2))
	_add_training_obstacle("EnvironmentObstacle10", Vector3(0.0, 0.6, -10.0), Vector3(2.0, 1.2, 0.8))
	_add_training_obstacle("EnvironmentObstacle11", Vector3(0.0, 0.6, 10.0), Vector3(2.0, 1.2, 0.8))

	target = RigidBody3D.new()
	target.name = "TrainingTarget"
	target.mass = 0.12
	target.collision_layer = 1
	target.collision_mask = 1
	target.linear_damp = 0.15
	target.angular_damp = 0.2
	var target_shape := CollisionShape3D.new()
	var target_sphere := SphereShape3D.new()
	target_sphere.radius = 0.09
	target_shape.shape = target_sphere
	target.add_child(target_shape)
	var target_mesh_node := MeshInstance3D.new()
	var target_mesh := SphereMesh.new()
	target_mesh.radius = 0.09
	target_mesh.height = 0.18
	target_mesh_node.mesh = target_mesh
	var target_material := StandardMaterial3D.new()
	target_material.albedo_color = Color(0.2, 0.95, 0.32)
	target_mesh_node.material_override = target_material
	target.add_child(target_mesh_node)
	add_child(target)

func _rox_reset(options: Dictionary = {}) -> Dictionary:
	if held_by_arm >= 0:
		target.reparent(self, true)
		target.freeze = false
		held_by_arm = -1
	grasp_contact_by_arm.fill(false)
	for arm_index in range(ARM_COUNT):
		set_gripper_open(arm_index, true)
	var selected_seed := int(options.get("seed", randi()))
	seed(selected_seed)
	environment_seed = selected_seed
	var profile_index := int(options.get("profile_index", posmod(selected_seed, 13)))
	_configure_training_environment(profile_index)
	for index in range(JOINT_COUNT):
		joint_angles[index] = 0.0
	joint_angles[12] = -0.7
	joint_angles[13] = 1.2
	joint_angles[14] = -0.5
	action = PackedFloat32Array()
	for index in range(ACTION_COUNT):
		action.append(0.0)
	chassis.position = environment_start_position
	chassis.rotation = Vector3.ZERO
	turret.rotation = Vector3.ZERO
	active_arm = randi_range(0, ARM_COUNT - 1)
	episode_steps = 0
	episode_reward = 0.0
	terminated = false
	last_base_collision_blocked = false
	_apply_joint_angles()
	var origin := tool_nodes[active_arm].global_position
	target.freeze = false
	target.sleeping = false
	target.linear_velocity = Vector3.ZERO
	target.angular_velocity = Vector3.ZERO
	if bool(options.get("target_at_tool", false)):
		target.global_position = origin
		target.freeze = false
		target.gravity_scale = 0.0
		target.sleeping = false
	else:
		target.global_position = origin + Vector3(randf_range(-0.28, 0.28), randf_range(-0.22, 0.22), randf_range(-0.28, 0.28))
		target.freeze = false
		target.gravity_scale = 1.0
	last_distance = _active_distance()
	# Force a fresh physics-frame sample after all reset transforms are applied.
	if lidar_sensor != null and is_instance_valid(lidar_sensor):
		lidar_sensor.invalidate_scan()
	return {
		"observation": _observation(),
		"distance": last_distance,
		"active_arm": active_arm,
		"environment_profile": environment_profile,
		"environment_seed": environment_seed,
		"obstacle_count": _active_obstacle_count()
	}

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

func _gripper_shapes_overlap(arm_index: int) -> bool:
	if arm_index < 0 or arm_index >= tool_nodes.size() or target == null:
		return false
	var center_distance := tool_nodes[arm_index].global_position.distance_to(target.global_position)
	# The gripper sensor and training target are spherical colliders. Their
	# configured radii define the exact sphere/sphere intersection boundary.
	return center_distance <= GRIPPER_CONTACT_RADIUS_M + TARGET_COLLIDER_RADIUS_M

func _rox_gripper(params: Dictionary) -> Dictionary:
	var arm_index := int(params.get("arm", active_arm))
	var operation := str(params.get("operation", "")).to_lower()
	if arm_index < 0 or arm_index >= ARM_COUNT:
		return {"error": "Arm index must be 0, 1, or 2."}
	if operation == "close":
		if held_by_arm >= 0:
			return {"error": "The training object is already held."}
		var distance := tool_nodes[arm_index].global_position.distance_to(target.global_position)
		grasp_contact_by_arm[arm_index] = _gripper_shapes_overlap(arm_index)
		if not grasp_contact_by_arm[arm_index]:
			return {"error": "Grasp refused: the gripper and target collision shapes do not intersect (distance %.3f m)." % distance}
		set_gripper_open(arm_index, false)
		target.freeze = true
		target.reparent(tool_nodes[arm_index], true)
		held_by_arm = arm_index
		return {"success": true, "operation": "close", "arm": arm_index, "object_id": "training_target", "distance_m": distance, "verified": true}
	if operation == "open":
		set_gripper_open(arm_index, true)
		if held_by_arm == arm_index:
			target.reparent(self, true)
			target.freeze = false
			target.sleeping = false
			target.linear_velocity = Vector3.ZERO
			target.angular_velocity = Vector3.ZERO
			held_by_arm = -1
			return {"success": true, "operation": "open", "arm": arm_index, "released": true, "verified": true}
		return {"success": true, "operation": "open", "arm": arm_index, "released": false, "verified": true}
	return {"error": "Gripper operation must be 'open' or 'close'."}

func _rox_step() -> Dictionary:
	if terminated:
		return {"error": "Episode is terminated; reset before stepping."}
	var control_values: Array = []
	for value in action:
		control_values.append(value)
	apply_control_action(control_values)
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
		"base_collision_blocked": last_base_collision_blocked,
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
	return {
		"steps": episode_steps,
		"distance": _active_distance(),
		"active_arm": active_arm,
		"environment_profile": environment_profile,
		"environment_seed": environment_seed,
		"terminated": terminated,
		"base_position": [chassis.position.x, chassis.position.y, chassis.position.z],
		"base_yaw": chassis.rotation.y,
		"base_collision_blocked": last_base_collision_blocked,
		"grasp_contact_by_arm": grasp_contact_by_arm,
		"obstacle_positions_world_m": _active_obstacle_positions(),
		"joint_angles": get_joint_angles()
	}

func _rox_metrics() -> Dictionary:
	return {
		"episode_steps": float(episode_steps),
		"distance_m": _active_distance(),
		"episode_reward": episode_reward,
		"environment_profile": environment_profile,
		"environment_seed": environment_seed
	}

func _rox_scene_observation() -> Dictionary:
	# This endpoint reports simulator ground truth, not camera/ML perception.
	if target == null or chassis == null:
		return {"available": false, "source": "godot_simulator_ground_truth", "objects": [], "reason": "Scene is not initialized."}
	var objects: Array = [{
		"id": "training_target",
		"label": "training_target",
		"kind": "rigid_body",
		"position_world_m": [target.global_position.x, target.global_position.y, target.global_position.z],
		"visible_in_tree": target.is_visible_in_tree(),
		"graspable": false,
		"held_by_arm": held_by_arm
	}]
	return {
		"available": true,
		"source": "godot_simulator_ground_truth",
		"scene": get_tree().current_scene.name,
		"robot": {
			"base_position_world_m": [chassis.global_position.x, chassis.global_position.y, chassis.global_position.z],
			"base_yaw_rad": chassis.global_rotation.y,
			"active_arm": active_arm,
			"tool_positions_world_m": [
				[tool_nodes[0].global_position.x, tool_nodes[0].global_position.y, tool_nodes[0].global_position.z],
				[tool_nodes[1].global_position.x, tool_nodes[1].global_position.y, tool_nodes[1].global_position.z],
				[tool_nodes[2].global_position.x, tool_nodes[2].global_position.y, tool_nodes[2].global_position.z]
			]
		},
		"objects": objects,
		"limitations": ["Only the randomized training target is registered.", "The training gripper requires a physics Area3D overlap at the tool tip, then uses kinematic attachment; finger contact forces and slip are not simulated.", "This endpoint is simulator ground truth, not RGB perception."]
	}

func _rox_spatial_probe() -> Dictionary:
	# Simulation-only ground truth for the known training target. This is not
	# inferred from RGB pixels and must not be presented as sensor performance.
	if training_camera == null or target == null:
		return {"available": false, "source": "godot_training_ground_truth", "reason": "Camera or target is unavailable."}
	var viewport_size := get_viewport().get_visible_rect().size
	var width := int(viewport_size.x)
	var height := int(viewport_size.y)
	if width <= 0 or height <= 0:
		return {"available": false, "source": "godot_training_ground_truth", "reason": "Viewport dimensions are invalid."}
	var camera_point := training_camera.to_local(target.global_position)
	var depth_m := -camera_point.z
	if depth_m <= 0.0 or training_camera.is_position_behind(target.global_position):
		return {"available": false, "source": "godot_training_ground_truth", "reason": "Target is behind the camera."}
	var pixel: Vector2 = training_camera.unproject_position(target.global_position)
	var focal_x: float
	var focal_y: float
	var half_fov_tangent := tan(deg_to_rad(training_camera.fov) * 0.5)
	if training_camera.keep_aspect == Camera3D.KEEP_WIDTH:
		focal_x = float(width) / (2.0 * half_fov_tangent)
		focal_y = focal_x
	else:
		focal_y = float(height) / (2.0 * half_fov_tangent)
		focal_x = focal_y
	return {
		"available": true,
		"source": "godot_training_ground_truth",
		"label": "training_target",
		"pixel_center": [pixel.x, pixel.y],
		"depth_m": depth_m,
		"camera_position_m": [camera_point.x, -camera_point.y, depth_m],
		"intrinsics": {"fx": focal_x, "fy": focal_y, "cx": float(width) * 0.5, "cy": float(height) * 0.5},
		"image_size": [width, height],
		"in_viewport": pixel.x >= 0.0 and pixel.x < width and pixel.y >= 0.0 and pixel.y < height
	}

func _rox_lidar_scan() -> Dictionary:
	if lidar_sensor == null or not is_instance_valid(lidar_sensor):
		return {"error": "ROX LiDAR sensor is not initialized."}
	return lidar_sensor.latest_scan()

func _configure_training_environment(profile_index: int) -> void:
	var profiles: Array = [
		{"name": "empty_indoor", "start": Vector3.ZERO, "light": Color(1.0, 0.98, 0.92),
		 "positions": [], "sizes": []},
		{"name": "office", "start": Vector3(-0.35, 0.0, 0.35), "light": Color(1.0, 0.98, 0.9),
		 "positions": [Vector3(0.0, 0.4, -1.5), Vector3(1.45, 0.4, 0.25), Vector3(-1.35, 0.4, -0.55), Vector3(0.8, 0.4, 1.4)],
		 "sizes": [Vector3(0.55, 0.8, 0.18), Vector3(0.18, 0.8, 0.65), Vector3(0.18, 0.8, 0.55), Vector3(0.7, 0.8, 0.18)]},
		{"name": "hospital_corridor", "start": Vector3(0.0, 0.0, 2.6), "light": Color(0.82, 0.9, 1.0),
		 "positions": [Vector3(-1.45, 0.4, 0.0), Vector3(1.45, 0.4, 0.0), Vector3(0.0, 0.4, -2.0)],
		 "sizes": [Vector3(0.18, 0.8, 7.0), Vector3(0.18, 0.8, 7.0), Vector3(0.8, 0.8, 0.18)]},
		{"name": "classroom", "start": Vector3(-2.1, 0.0, 2.1), "light": Color(1.0, 0.94, 0.78),
		 "positions": [Vector3(-1.0, 0.4, 0.5), Vector3(0.0, 0.4, 0.5), Vector3(1.0, 0.4, 0.5), Vector3(-1.0, 0.4, -1.0), Vector3(0.0, 0.4, -1.0), Vector3(1.0, 0.4, -1.0)],
		 "sizes": [Vector3(0.65, 0.8, 0.4), Vector3(0.65, 0.8, 0.4), Vector3(0.65, 0.8, 0.4), Vector3(0.65, 0.8, 0.4), Vector3(0.65, 0.8, 0.4), Vector3(0.65, 0.8, 0.4)]},
		{"name": "warehouse", "start": Vector3(0.0, 0.0, 2.8), "light": Color(0.95, 0.9, 0.78),
		 "positions": [Vector3(-2.0, 0.6, -1.0), Vector3(0.0, 0.6, -1.0), Vector3(2.0, 0.6, -1.0), Vector3(-1.0, 0.6, 1.0), Vector3(1.0, 0.6, 1.0)],
		 "sizes": [Vector3(0.65, 1.2, 0.65), Vector3(0.65, 1.2, 0.65), Vector3(0.65, 1.2, 0.65), Vector3(0.65, 1.2, 0.65), Vector3(0.65, 1.2, 0.65)]},
		{"name": "residential_room", "start": Vector3(-2.65, 0.0, 1.8), "light": Color(1.0, 0.82, 0.68),
		 "positions": [Vector3(-0.8, 0.4, -0.5), Vector3(0.9, 0.4, -1.2), Vector3(1.7, 0.4, 0.8), Vector3(-1.5, 0.4, 1.5)],
		 "sizes": [Vector3(1.0, 0.8, 0.35), Vector3(0.35, 0.8, 1.1), Vector3(0.35, 0.8, 0.9), Vector3(0.8, 0.8, 0.3)]},
		{"name": "narrow_corridor", "start": Vector3(0.0, 0.0, 2.6), "light": Color(0.85, 0.88, 0.92),
		 "positions": [Vector3(-0.9, 0.4, 0.0), Vector3(0.9, 0.4, 0.0)],
		 "sizes": [Vector3(0.16, 0.8, 7.0), Vector3(0.16, 0.8, 7.0)]},
		{"name": "obstacle_filled", "start": Vector3(0.0, 0.0, 2.5), "light": Color(0.9, 0.88, 0.82),
		 "positions": [Vector3(-1.5, 0.4, -1.4), Vector3(0.0, 0.4, -1.0), Vector3(1.4, 0.4, -1.5), Vector3(-1.2, 0.4, 0.8), Vector3(0.3, 0.4, 1.0), Vector3(1.6, 0.4, 0.9)],
		 "sizes": [Vector3(0.55, 0.8, 0.45), Vector3(0.45, 0.8, 0.55), Vector3(0.55, 0.8, 0.45), Vector3(0.5, 0.8, 0.45), Vector3(0.5, 0.8, 0.5), Vector3(0.45, 0.8, 0.55)]},
		{"name": "dynamic_obstacles", "start": Vector3(0.0, 0.0, 2.5), "light": Color(0.86, 0.9, 0.95),
		 "positions": [Vector3(0.0, 0.4, -1.2), Vector3(-1.5, 0.4, 0.2), Vector3(1.5, 0.4, 0.8)],
		 "sizes": [Vector3(0.45, 0.8, 0.45), Vector3(0.18, 0.8, 0.7), Vector3(0.18, 0.8, 0.7)]},
		{"name": "pickup_placement", "start": Vector3(0.0, 0.0, 0.0), "light": Color(0.96, 0.96, 0.96),
		 "positions": [Vector3(0.0, 0.4, -1.5), Vector3(-1.5, 0.4, 0.2), Vector3(1.5, 0.4, 0.2)],
		 "sizes": [Vector3(0.55, 0.8, 0.18), Vector3(0.18, 0.8, 0.65), Vector3(0.18, 0.8, 0.65)]},
		{"name": "large_warehouse", "start": Vector3(-10.0, 0.0, 10.0), "light": Color(0.95, 0.9, 0.78),
		 "positions": [Vector3(-7.0, 0.6, -7.0), Vector3(-2.0, 0.6, -7.0), Vector3(3.0, 0.6, -7.0), Vector3(8.0, 0.6, -7.0), Vector3(-4.0, 0.6, 5.0), Vector3(6.0, 0.6, 6.0)],
		 "sizes": [Vector3(1.2, 1.2, 1.2), Vector3(1.2, 1.2, 1.2), Vector3(1.2, 1.2, 1.2), Vector3(1.2, 1.2, 1.2), Vector3(1.2, 1.2, 1.2), Vector3(1.2, 1.2, 1.2)]},
		{"name": "large_hospital", "start": Vector3(10.0, 0.0, 10.0), "light": Color(0.82, 0.9, 1.0),
		 "positions": [Vector3(-11.0, 0.4, -4.0), Vector3(-5.0, 0.4, -4.0), Vector3(1.0, 0.4, -4.0), Vector3(7.0, 0.4, -4.0), Vector3(-8.0, 0.4, 7.0), Vector3(8.0, 0.4, 7.0)],
		 "sizes": [Vector3(0.18, 0.8, 3.0), Vector3(0.18, 0.8, 3.0), Vector3(0.18, 0.8, 3.0), Vector3(0.18, 0.8, 3.0), Vector3(1.0, 0.8, 1.0), Vector3(1.0, 0.8, 1.0)]},
		{"name": "large_classroom", "start": Vector3(-10.0, 0.0, -10.0), "light": Color(1.0, 0.94, 0.78),
		 "positions": [Vector3(-8.0, 0.4, -5.0), Vector3(-3.0, 0.4, -5.0), Vector3(2.0, 0.4, -5.0), Vector3(7.0, 0.4, -5.0), Vector3(-6.0, 0.4, 5.0), Vector3(6.0, 0.4, 5.0)],
		 "sizes": [Vector3(1.0, 0.8, 0.6), Vector3(1.0, 0.8, 0.6), Vector3(1.0, 0.8, 0.6), Vector3(1.0, 0.8, 0.6), Vector3(1.0, 0.8, 0.6), Vector3(1.0, 0.8, 0.6)]}
	]
	var profile: Dictionary = profiles[clampi(profile_index, 0, profiles.size() - 1)]
	environment_profile = str(profile["name"])
	environment_start_position = profile["start"]
	training_light.light_color = profile["light"]
	var positions: Array = profile["positions"]
	var sizes: Array = profile["sizes"]
	dynamic_obstacle = null
	dynamic_time_s = 0.0
	for index in range(obstacle_bodies.size()):
		var body := obstacle_bodies[index]
		if index < positions.size():
			body.position = positions[index]
			obstacle_mesh_nodes[index].visible = true
			body.collision_layer = 1
			body.collision_mask = 1
			obstacle_shapes[index].size = sizes[index]
			obstacle_meshes[index].size = sizes[index]
		else:
			body.position = Vector3(100.0 + index * 5.0, 0.4, 100.0)
			obstacle_mesh_nodes[index].visible = false
			body.collision_layer = 0
			body.collision_mask = 0
	if environment_profile == "dynamic_obstacles" and not positions.is_empty():
		dynamic_obstacle = obstacle_bodies[0]
		dynamic_obstacle_origin = dynamic_obstacle.position


func _active_obstacle_positions() -> Array:
	var result: Array = []
	for body in obstacle_bodies:
		if body.collision_layer != 0:
			result.append([body.global_position.x, body.global_position.y, body.global_position.z])
	return result

func _active_obstacle_count() -> int:
	var count := 0
	for body in obstacle_bodies:
		if body.collision_layer != 0:
			count += 1
	return count

func _add_training_obstacle(obstacle_name: String, obstacle_position: Vector3, obstacle_size: Vector3) -> AnimatableBody3D:
	var body := AnimatableBody3D.new()
	body.name = obstacle_name
	body.position = obstacle_position
	body.sync_to_physics = true
	var collision := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = obstacle_size
	collision.shape = shape
	body.add_child(collision)
	var mesh_node := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = obstacle_size
	mesh_node.mesh = mesh
	var material := StandardMaterial3D.new()
	material.albedo_color = Color(0.48, 0.32, 0.2)
	mesh_node.material_override = material
	body.add_child(mesh_node)
	add_child(body)
	obstacle_bodies.append(body)
	obstacle_shapes.append(shape)
	obstacle_meshes.append(mesh)
	obstacle_mesh_nodes.append(mesh_node)
	return body
