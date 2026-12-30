extends Node3D

const DATA_DIR := "res://data"
const STATE_FILE := DATA_DIR + "/robot_state.jsonl"
const SUMMARY_FILE := DATA_DIR + "/episode_summary.json"

var base: Node3D
var shoulder: Node3D
var elbow: Node3D
var wrist: Node3D
var end_effector: Node3D
var status_label: Label
var state_file: FileAccess
var recording := true
var sample_count := 0
var episode_started_ms := 0
var last_sample_ms := 0
var angles := {"base": 0.0, "shoulder": -25.0, "elbow": 55.0, "wrist": 0.0}

func _ready() -> void:
	_setup_files()
	_build_world()
	_build_ui()
	_apply_angles()
	episode_started_ms = Time.get_ticks_msec()
	_record_state("startup")

func _process(_delta: float) -> void:
	_handle_keyboard()
	_apply_angles()
	if recording and Time.get_ticks_msec() - last_sample_ms >= 100:
		_record_state("sample")
	_update_ui()

func _exit_tree() -> void:
	_write_summary()
	if state_file:
		state_file.close()

func _setup_files() -> void:
	var absolute_dir := ProjectSettings.globalize_path(DATA_DIR)
	DirAccess.make_dir_recursive_absolute(absolute_dir)
	state_file = FileAccess.open(STATE_FILE, FileAccess.WRITE)
	if state_file:
		state_file.store_line("# ROX robot state JSONL")

func _mat(color: Color, metallic := 0.0, roughness := 0.65) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.albedo_color = color
	material.metallic = metallic
	material.roughness = roughness
	return material

func _box(parent: Node3D, size: Vector3, position: Vector3, material: Material, node_name: String) -> MeshInstance3D:
	var mesh := BoxMesh.new()
	mesh.size = size
	var node := MeshInstance3D.new()
	node.name = node_name
	node.mesh = mesh
	node.material_override = material
	node.position = position
	parent.add_child(node)
	return node

func _cylinder(parent: Node3D, radius: float, height: float, position: Vector3, material: Material, node_name: String) -> MeshInstance3D:
	var mesh := CylinderMesh.new()
	mesh.top_radius = radius
	mesh.bottom_radius = radius
	mesh.height = height
	var node := MeshInstance3D.new()
	node.name = node_name
	node.mesh = mesh
	node.material_override = material
	node.position = position
	parent.add_child(node)
	return node

func _build_world() -> void:
	var environment := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("10151d")
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("a9b8cc")
	env.ambient_light_energy = 0.8
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	environment.environment = env
	add_child(environment)

	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-55, -35, 0)
	light.light_energy = 1.5
	add_child(light)

	var camera := Camera3D.new()
	camera.position = Vector3(7.5, 5.0, 9.0)
	camera.look_at_from_position(camera.position, Vector3(0, 1.7, 0))
	add_child(camera)

	var floor_mat := _mat(Color("28323d"), 0.05, 0.9)
	_box(self, Vector3(12, 0.2, 12), Vector3(0, -0.1, 0), floor_mat, "Floor")

	base = Node3D.new()
	base.name = "Base"
	base.position = Vector3(0, 0.55, 0)
	add_child(base)
	_cylinder(base, 1.1, 0.7, Vector3.ZERO, _mat(Color("43566b"), 0.7, 0.35), "BaseHousing")
	_cylinder(base, 0.62, 0.45, Vector3(0, 0.55, 0), _mat(Color("758ba3"), 0.8, 0.25), "BaseTurntable")

	shoulder = Node3D.new()
	shoulder.name = "ShoulderJoint"
	shoulder.position = Vector3(0, 0.75, 0)
	base.add_child(shoulder)
	_cylinder(shoulder, 0.42, 0.9, Vector3(0, 0.45, 0), _mat(Color("d27b39"), 0.65, 0.3), "ShoulderJointVisual")
	_box(shoulder, Vector3(0.55, 2.3, 0.55), Vector3(0, 1.75, 0), _mat(Color("c5ced8"), 0.7, 0.3), "UpperArm")

	elbow = Node3D.new()
	elbow.name = "ElbowJoint"
	elbow.position = Vector3(0, 3.0, 0)
	shoulder.add_child(elbow)
	_cylinder(elbow, 0.36, 0.8, Vector3.ZERO, _mat(Color("d27b39"), 0.65, 0.3), "ElbowJointVisual")
	_box(elbow, Vector3(0.48, 2.0, 0.48), Vector3(0, 1.25, 0), _mat(Color("aeb9c5"), 0.7, 0.32), "Forearm")

	wrist = Node3D.new()
	wrist.name = "WristJoint"
	wrist.position = Vector3(0, 2.3, 0)
	elbow.add_child(wrist)
	_cylinder(wrist, 0.27, 0.6, Vector3.ZERO, _mat(Color("d27b39"), 0.65, 0.3), "WristJointVisual")
	_box(wrist, Vector3(0.4, 0.9, 0.4), Vector3(0, 0.65, 0), _mat(Color("c5ced8"), 0.7, 0.3), "ToolLink")

	end_effector = Node3D.new()
	end_effector.name = "EndEffector"
	end_effector.position = Vector3(0, 1.2, 0)
	wrist.add_child(end_effector)
	_cylinder(end_effector, 0.22, 0.3, Vector3.ZERO, _mat(Color("5bc0be"), 0.2, 0.3), "ToolMount")
	_box(end_effector, Vector3(0.12, 0.55, 0.12), Vector3(-0.18, -0.32, 0), _mat(Color("e5edf5"), 0.3, 0.35), "FingerA")
	_box(end_effector, Vector3(0.12, 0.55, 0.12), Vector3(0.18, -0.32, 0), _mat(Color("e5edf5"), 0.3, 0.35), "FingerB")

	var target := MeshInstance3D.new()
	target.name = "Target"
	var target_mesh := SphereMesh.new()
	target_mesh.radius = 0.3
	target_mesh.height = 0.6
	target.mesh = target_mesh
	target.material_override = _mat(Color("5bc0be"), 0.0, 0.25)
	target.position = Vector3(2.4, 1.0, 1.2)
	add_child(target)

func _build_ui() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	var panel := ColorRect.new()
	panel.position = Vector2(20, 20)
	panel.size = Vector2(430, 150)
	panel.color = Color(0.03, 0.05, 0.08, 0.88)
	layer.add_child(panel)
	status_label = Label.new()
	status_label.position = Vector2(18, 15)
	status_label.add_theme_font_size_override("font_size", 18)
	panel.add_child(status_label)

func _handle_keyboard() -> void:
	var changed := false
	var step := 35.0 * get_process_delta_time()
	if Input.is_key_pressed(KEY_A): angles.base -= step; changed = true
	if Input.is_key_pressed(KEY_D): angles.base += step; changed = true
	if Input.is_key_pressed(KEY_W): angles.shoulder -= step; changed = true
	if Input.is_key_pressed(KEY_S): angles.shoulder += step; changed = true
	if Input.is_key_pressed(KEY_E): angles.elbow += step; changed = true
	if Input.is_key_pressed(KEY_Q): angles.elbow -= step; changed = true
	if Input.is_key_pressed(KEY_R): angles.wrist -= step; changed = true
	if Input.is_key_pressed(KEY_F): angles.wrist += step; changed = true
	if Input.is_key_pressed(KEY_SPACE): recording = true
	if Input.is_key_pressed(KEY_X):
		angles = {"base": 0.0, "shoulder": -25.0, "elbow": 55.0, "wrist": 0.0}
		_record_state("reset")
	if changed:
		_record_state("control")

func _apply_angles() -> void:
	base.rotation_degrees.y = angles.base
	shoulder.rotation_degrees.z = angles.shoulder
	elbow.rotation_degrees.z = angles.elbow
	wrist.rotation_degrees.y = angles.wrist

func _end_effector_position() -> Vector3:
	return end_effector.global_position

func _record_state(event_name: String) -> void:
	if not state_file:
		return
	last_sample_ms = Time.get_ticks_msec()
	sample_count += 1
	var p := _end_effector_position()
	var record := {
		"timestamp_ms": Time.get_ticks_msec(),
		"event": event_name,
		"episode": 1,
		"joints_deg": angles.duplicate(),
		"end_effector_world": {"x": p.x, "y": p.y, "z": p.z},
		"recording": recording
	}
	state_file.store_line(JSON.stringify(record))
	state_file.flush()

func _write_summary() -> void:
	var summary := {
		"schema_version": "rox.robot.v1",
		"robot": "rox_4dof_demo_arm",
		"dof": 4,
		"joint_names": ["base", "shoulder", "elbow", "wrist"],
		"samples": sample_count,
		"duration_ms": Time.get_ticks_msec() - episode_started_ms,
		"files": ["robot_manifest.json", "robot_state.jsonl", "episode_summary.json"]
	}
	var file := FileAccess.open(SUMMARY_FILE, FileAccess.WRITE)
	if file:
		file.store_string(JSON.stringify(summary, "  "))
		file.close()

func _update_ui() -> void:
	if not status_label:
		return
	status_label.text = "ROX × GODOT ROBOTICS PROTOTYPE\n\n" + \
		"4-DOF ARM | DATA RECORDING: " + ("ON" if recording else "OFF") + "\n" + \
		"Base: %6.1f°   Shoulder: %6.1f°\n" % [angles.base, angles.shoulder] + \
		"Elbow: %5.1f°   Wrist: %8.1f°\n" % [angles.elbow, angles.wrist] + \
		"Samples: %d\n\n" % sample_count + \
		"A/D base  W/S shoulder  Q/E elbow  R/F wrist\n" + \
		"SPACE record   X reset"
