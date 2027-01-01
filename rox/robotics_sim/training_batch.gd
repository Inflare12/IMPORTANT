extends Node3D
## Creates multiple spatially isolated copies of the reusable ROX environment.
## A single Sync node in the parent scene controls every AGENT-group instance.

const ENVIRONMENT_SCENE: PackedScene = preload("res://robotics_sim/training_environment.tscn")
@export var columns := 3
@export var spacing := 16.0

func _ready() -> void:
	var environment_count := 7
	for arg in OS.get_cmdline_args():
		if arg.begins_with("--count="):
			environment_count = maxi(1, int(arg.get_slice("=", 1)))
	var column_count := mini(columns, environment_count)
	var row_count := int(ceil(float(environment_count) / float(columns)))
	for index in range(environment_count):
		var environment = ENVIRONMENT_SCENE.instantiate()
		environment.name = "ROXEnvironment_%02d" % index
		environment.environment_seed_offset = index * 1009
		environment.spectator_camera = false
		environment.create_scene_lighting = index == 0
		var column := index % columns
		var row := int(index / columns)
		environment.position = Vector3(
			(float(column) - float(column_count - 1) * 0.5) * spacing,
			0.0,
			(float(row) - float(row_count - 1) * 0.5) * spacing
		)
		add_child(environment)

	var spectator := Camera3D.new()
	spectator.name = "BatchSpectatorCamera"
	add_child(spectator)
	var span := maxf(float(column_count - 1) * spacing, float(row_count - 1) * spacing)
	spectator.position = Vector3(0.0, maxf(22.0, span * 0.72), maxf(28.0, span * 0.95))
	spectator.look_at(Vector3.ZERO, Vector3.UP)
	spectator.current = true
