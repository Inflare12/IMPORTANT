extends Node3D

const MAX_STEPS := 300
const ACTION_RATE := 1.8
const SUCCESS_DISTANCE := 0.14
const SHOULDER_LIMIT := 1.45
const ELBOW_MIN := -2.6
const ELBOW_MAX := 2.6

@onready var shoulder: Node3D = $Robot/Shoulder
@onready var elbow: Node3D = $Robot/Shoulder/Elbow
@onready var tool: Marker3D = $Robot/Shoulder/Elbow/Tool
@onready var target: MeshInstance3D = $Target

var joint_angles := Vector2.ZERO
var action := Vector2.ZERO
var episode_steps := 0
var episode_reward := 0.0
var last_distance := 0.0
var terminated := false

func _ready() -> void:
	_rox_reset()

func _rox_reset() -> Dictionary:
	joint_angles = Vector2(-0.35, 0.7)
	action = Vector2.ZERO
	episode_steps = 0
	episode_reward = 0.0
	terminated = false
	shoulder.rotation.z = joint_angles.x
	elbow.rotation.z = joint_angles.y
	target.position = Vector3(randf_range(0.25, 1.15), randf_range(0.45, 1.55), 0.0)
	last_distance = _distance_to_target()
	return {"observation": _observation(), "distance": last_distance}

func _rox_command(params: Dictionary) -> Dictionary:
	if terminated:
		return {"error": "Episode is terminated; reset before sending actions."}
	var shoulder_action := float(params.get("shoulder", 0.0))
	var elbow_action := float(params.get("elbow", 0.0))
	if not is_finite(shoulder_action) or not is_finite(elbow_action):
		return {"error": "Actions must be finite."}
	action = Vector2(clampf(shoulder_action, -1.0, 1.0), clampf(elbow_action, -1.0, 1.0))
	return {"accepted": true}

func _rox_step() -> Dictionary:
	if terminated:
		return {"error": "Episode is terminated; reset before stepping."}
	joint_angles.x = clampf(joint_angles.x + action.x * ACTION_RATE * 0.05, -SHOULDER_LIMIT, SHOULDER_LIMIT)
	joint_angles.y = clampf(joint_angles.y + action.y * ACTION_RATE * 0.05, ELBOW_MIN, ELBOW_MAX)
	shoulder.rotation.z = joint_angles.x
	elbow.rotation.z = joint_angles.y
	episode_steps += 1
	var distance := _distance_to_target()
	var progress := last_distance - distance
	var reward := progress * 8.0 - 0.002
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
		"episode_reward": episode_reward
	}

func _rox_state() -> Dictionary:
	return {"steps": episode_steps, "distance": _distance_to_target(), "terminated": terminated}

func _rox_metrics() -> Dictionary:
	return {"episode_steps": float(episode_steps), "distance_m": _distance_to_target(), "episode_reward": episode_reward}

func _observation() -> Array:
	var delta := target.global_position - tool.global_position
	return [
		joint_angles.x / SHOULDER_LIMIT,
		joint_angles.y / ELBOW_MAX,
		delta.x / 2.0,
		delta.y / 2.0,
		delta.length() / 2.0
	]

func _distance_to_target() -> float:
	return tool.global_position.distance_to(target.global_position)
