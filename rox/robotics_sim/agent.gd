extends Node
## Godot RL Agents interface. Policy inputs are rendered RGB camera tensors and robot proprioception; simulator state is reserved for reward and outcome verification.
var needs_reset := true
var done := false
var reward := 0.0
var ticks := 0
var previous := 0.0
var task := "reach"
var rng := RandomNumberGenerator.new()
var terminal := false
var last_success := false
var lifted_once := false
var task_fixture := false
const GOAL := Vector3(-1.1,0.08,-0.8)
var heuristic := "model"
var focused := false
var shaped := false
var previous_height := 0.0

func set_heuristic(value: String):
	heuristic = value

func _ready():
	var seed_value := 1
	for arg in OS.get_cmdline_args():
		if arg.begins_with("--task="):
			task = arg.get_slice("=",1)
		if arg.begins_with("--env_seed="):
			seed_value = int(arg.get_slice("=",1))
		if arg == "--focused":
			focused = true
		if arg == "--shaped":
			shaped = true
	if task not in ["reach","grasp","lift","place","coordinate","align","navigate","mobile"]:
		task = "reach"
	var environment = get_parent()
	rng.seed = seed_value + int(environment.environment_seed_offset)

func _random_target_position(mobile_task: bool) -> Vector3:
	# Keep the cube on the floor, inside the arena, and outside the chassis clearance zone.
	# Manipulation tasks use a forward reach sector; mobile tasks use a wider arena region.
	var angle := rng.randf_range(-0.95, 0.95) - PI
	var radius := rng.randf_range(1.45, 1.95) if not mobile_task else rng.randf_range(2.2, 3.8)
	var candidate := Vector3(cos(angle) * radius, 0.09, sin(angle) * radius)
	candidate.x = clampf(candidate.x, -4.25, 4.25)
	candidate.z = clampf(candidate.z, -4.25, 4.25)
	return candidate

func reset_episode():
	var world = get_parent()
	var robot = world.robot
	for key in robot.parts:
		var b: RigidBody3D = robot.parts[key]
		b.freeze = true
		b.global_transform = robot.initial[key]
		b.linear_velocity = Vector3.ZERO
		b.angular_velocity = Vector3.ZERO
	for b in robot.parts.values():
		b.freeze = false
		b.sleeping = false
	var block: RigidBody3D = world.target
	if task == "coordinate" and not task_fixture:
		world.make_static(Vector3(-1.1,0.75,0), Vector3(0.7,1.5,0.8), Color(0.4,0.45,0.5))
		task_fixture = true
	block.freeze = true
	var spawn := _random_target_position(task in ["navigate", "mobile"])
	# Coordinate training uses its dedicated elevated two-arm fixture.
	if task == "coordinate":
		spawn = Vector3(rng.randf_range(-1.15,-1.0),1.59,rng.randf_range(-0.08,0.08))
	block.global_transform = Transform3D(Basis.IDENTITY, world.to_global(spawn))
	block.linear_velocity = Vector3.ZERO
	block.angular_velocity = Vector3.ZERO
	block.freeze = false
	robot.stop()
	ticks = 0
	reward = 0
	done = false
	terminal = false
	lifted_once = false
	needs_reset = false
	previous = distance()
	previous_height = block.global_position.y

func distance() -> float:
	var world = get_parent()
	if task == "coordinate":
		return (world.robot.effectors["left"].global_position.distance_to(world.target.global_position)
			+ world.robot.effectors["right"].global_position.distance_to(world.target.global_position)) * 0.5
	if task == "place" and lifted_once:
		return world.target.global_position.distance_to(world.to_global(GOAL))
	if task == "align":
		var p: Vector3 = world.robot.chassis.to_local(world.target.global_position)
		return abs(atan2(p.z,-p.x))
	if task in ["navigate","mobile"]:
		return Vector2(world.robot.chassis.global_position.x-world.target.global_position.x,
			world.robot.chassis.global_position.z-world.target.global_position.z).length()
	return world.robot.effectors["lower"].global_position.distance_to(world.target.global_position)

func _physics_process(_dt):
	if get_parent().robot == null:
		return
	if needs_reset:
		reset_episode()
	if terminal:
		return
	ticks += 1
	var d := distance()
	reward += (previous-d)*4.0 - 0.001
	previous = d
	var world = get_parent()
	var feedback: Dictionary = world.robot.state()
	var touching: bool = "RedBlock" in feedback.contacts["lower"]
	var fingers: Array = feedback.finger_contacts["lower"]
	var pinched: bool = "RedBlock" in fingers[0] and "RedBlock" in fingers[1]
	if shaped and task in ["lift","mobile","place"]:
		var height: float = world.target.global_position.y
		reward += clampf(height-previous_height,-0.025,0.025)*15.0
		if pinched:
			reward += 0.02
		previous_height = height
	if task == "place" and not lifted_once and touching and world.target.global_position.y > 0.25:
		lifted_once = true
		previous = distance()
		reward += 2.0
	reward -= min(world.robot.collision_count(), 4) * 0.01
	var success := false
	match task:
		"reach":
			success = d < 0.12
		"grasp":
			success = pinched and d < 0.18
		"lift":
			success = touching and world.target.global_position.y > 0.25
		"navigate":
			success = d < 0.8
		"mobile":
			success = touching and world.target.global_position.y > 0.25
		"place":
			success = lifted_once and not touching and world.target.global_position.distance_to(world.to_global(GOAL)) < 0.18
		"coordinate":
			success = ("RedBlock" in feedback.contacts["left"]
				and "RedBlock" in feedback.contacts["right"])
		"align":
			success = d < 0.08
	if touching and task in ["grasp","lift","mobile"]:
		reward += 0.01
	if task == "mobile" and d < 1.4:
		reward -= world.robot.effectors["lower"].global_position.distance_to(world.target.global_position) * 0.01
	if success or ticks >= 600 or world.robot.chassis.global_position.y < -0.5:
		last_success = success
		reward += 5.0 if success else -1.0
		done = true
		terminal = true
		world.robot.stop()

const POLICY_IMAGE_SIZE := 64
const POLICY_CAMERAS := ["top", "middle", "lower"]

func _camera_policy_image(camera: String) -> String:
	var world = get_parent()
	if not world.views.has(camera):
		push_error("Training camera is unavailable: " + camera)
		return ""
	var image: Image = world.views[camera].viewport.get_texture().get_image()
	if image == null or image.is_empty():
		push_error("Training camera returned an empty frame: " + camera)
		return ""
	image.resize(POLICY_IMAGE_SIZE, POLICY_IMAGE_SIZE, Image.INTERPOLATE_LANCZOS)
	image.convert(Image.FORMAT_RGB8)
	return image.get_data().hex_encode()

func get_obs_space() -> Dictionary:
	var result := {"obs":{"space":"box","size":[22],"low":-1.0,"high":1.0}}
	for camera in POLICY_CAMERAS:
		result[camera + "_vision2d"] = {"space":"box","size":[POLICY_IMAGE_SIZE,POLICY_IMAGE_SIZE,3]}
	return result

func get_obs() -> Dictionary:
	var world = get_parent()
	var robot = world.robot
	var tip: Vector3 = robot.chassis.to_local(robot.effectors["lower"].global_position)
	var obs := [clamp(tip.x/2,-1,1),clamp(tip.y/3,-1,1),clamp(tip.z/2,-1,1)]
	for key in robot.joints:
		if not robot.joints[key].wheel:
			obs.append(clamp(robot.angle(robot.joints[key])/1.7,-1,1))
	assert(obs.size() == 22, "ROX proprioception observation contract must contain exactly 22 values.")
	var result := {"obs":obs}
	for camera in POLICY_CAMERAS:
		result[camera + "_vision2d"] = _camera_policy_image(camera)
	return result

func get_action_space() -> Dictionary:
	return {"action":{"size":20,"action_type":"continuous"}}

func set_action(action):
	var values: Array = action["action"]
	if values.size() != 20:
		return
	var robot = get_parent().robot
	var joints := {}
	var i := 0
	for arm in ["left","right","lower"]:
		for suffix in ["yaw","shoulder","elbow","wrist","grip1","grip2"]:
			var key: String = arm+"_"+suffix
			var j: Dictionary = robot.joints[key]
			var a := clampf(float(values[i]),-1,1)
			var active := not focused
			if focused:
				active = (task == "coordinate" and arm in ["left","right"]
					or task in ["reach","grasp","lift","place","mobile"] and arm == "lower"
					or task == "align" and arm == "lower" and suffix == "yaw")
				if task == "reach" and suffix in ["grip1","grip2"]:
					active = false
			if active:
				# Policy outputs are bounded joint-velocity intents, not absolute
				# full-range position jumps. Integrate a small setpoint increment
				# once per policy action; the physics servo tracks that setpoint.
				var step := 0.025 if j.get("slider", false) else 0.035
				joints[key] = clampf(robot.targets[key] + a * step, j.lo, j.hi)
			i += 1
	# Stationary manipulation tasks must not drive the mobile base. The
	# navigation policy is the only policy allowed to command wheel motion.
	var base_active := task in ["navigate", "mobile", "align"]
	robot.command(joints, {"forward":clamp(float(values[18]),-1,1)*0.25 if base_active and task != "align" else 0.0,
		"yaw":clamp(float(values[19]),-1,1)*0.25 if base_active else 0.0})

func get_reward() -> float:
	return reward

func zero_reward():
	reward = 0.0

func get_done() -> bool:
	return done

func get_success() -> bool:
	return last_success

func get_task() -> String:
	return task

func get_focused() -> bool:
	return focused

func get_shaped() -> bool:
	return shaped

func set_done_false():
	done = false
	needs_reset = true
