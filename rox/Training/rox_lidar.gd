extends Node3D
class_name ROXLidar2D

## Physics-backed planar LiDAR. Every return comes from Godot's active physics space.
@export_range(0.1, 30.0, 0.1) var range_max_m: float = 6.0
@export_range(0.05, 1.0, 0.01) var range_min_m: float = 0.12
@export_range(0.25, 10.0, 0.25) var angular_resolution_deg: float = 1.0
@export_flags_3d_physics var collision_mask: int = 1
@export var visualize_scan: bool = true
@export_range(1.0, 30.0, 1.0) var scan_rate_hz: float = 10.0

var robot_body: CollisionObject3D
var _visual: MeshInstance3D
var _last_ranges: Array[float] = []
var _latest_scan: Dictionary = {}
var _scan_elapsed_s := 0.0
var _has_scan := false
var _scan_sequence := 0
var _skip_next_physics_scan := false

func _ready() -> void:
	_visual = MeshInstance3D.new()
	_visual.name = "LiDARScanVisualization"
	# Human-visible debug rays use layer 20. Robot cameras are restricted to layer 1.
	# This keeps LiDAR graphics out of RGB frames and prevents false YOLO objects.
	_visual.set_layer_mask_value(20, true)
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = Color(0.15, 0.9, 0.55, 0.8)
	material.emission_enabled = true
	material.emission = Color(0.05, 0.55, 0.25)
	_visual.material_override = material
	add_child(_visual)

func configure(body: CollisionObject3D) -> void:
	robot_body = body

func _physics_process(delta: float) -> void:
	# A reset can reposition AnimatableBody3D obstacles between physics ticks.
	# Let the physics server synchronize those transforms before the first new scan.
	if _skip_next_physics_scan:
		_skip_next_physics_scan = false
		return
	# Godot requires direct physics-space queries during the physics callback.
	_scan_elapsed_s += delta
	if not _has_scan or _scan_elapsed_s >= 1.0 / maxf(scan_rate_hz, 1.0):
		_scan_elapsed_s = 0.0
		_latest_scan = scan()
		_has_scan = not _latest_scan.has("error")
		if _has_scan:
			_scan_sequence += 1
			_latest_scan["sequence"] = _scan_sequence

func invalidate_scan() -> void:
	# Reset/repositioning changes the world; never expose a previous episode's scan.
	# Skip one physics callback so moved collision bodies are synchronized first.
	_has_scan = false
	_scan_elapsed_s = 0.0
	_skip_next_physics_scan = true

func latest_scan() -> Dictionary:
	if not _has_scan:
		return {"error": "No physics-frame LiDAR sample is available yet."}
	return _latest_scan.duplicate(true)

func scan() -> Dictionary:
	if range_min_m < 0.0 or range_max_m <= range_min_m:
		return {"error": "LiDAR range configuration is invalid."}
	if angular_resolution_deg <= 0.0 or angular_resolution_deg > 360.0:
		return {"error": "LiDAR angular resolution is invalid."}
	var world := get_world_3d()
	if world == null:
		return {"error": "LiDAR has no active 3D physics world."}
	var exclude: Array[RID] = []
	if is_instance_valid(robot_body):
		exclude.append(robot_body.get_rid())
	var query_mask := collision_mask
	var space := world.direct_space_state
	var step_count := int(ceil(360.0 / angular_resolution_deg))
	var increment := TAU / float(step_count)
	var origin := global_position
	var ranges: Array[float] = []
	var hit_count := 0
	var debug_mesh := ImmediateMesh.new()
	if visualize_scan:
		debug_mesh.surface_begin(Mesh.PRIMITIVE_LINES)
	for index in range(step_count + 1):
		var angle := -PI + float(index) * increment
		var local_direction := Vector3(sin(angle), 0.0, -cos(angle))
		var direction := (global_transform.basis * local_direction).normalized()
		var endpoint := origin + direction * range_max_m
		var query := PhysicsRayQueryParameters3D.create(origin, endpoint, query_mask, exclude)
		query.collide_with_areas = false
		query.collide_with_bodies = true
		var hit := space.intersect_ray(query)
		var distance := range_max_m
		var visual_endpoint := endpoint
		if not hit.is_empty():
			visual_endpoint = hit["position"]
			distance = origin.distance_to(visual_endpoint)
			hit_count += 1
			if distance < range_min_m:
				distance = range_min_m
		else:
			distance = range_max_m
		ranges.append(distance)
		if visualize_scan:
			debug_mesh.surface_add_vertex(to_local(origin))
			debug_mesh.surface_add_vertex(to_local(visual_endpoint))
	if visualize_scan:
		debug_mesh.surface_end()
		_visual.mesh = debug_mesh
	else:
		_visual.mesh = null
	_last_ranges = ranges
	return {
		"source": "godot_physics_raycasts",
		"frame_id": "rox_lidar",
		"ranges_m": ranges,
		"angle_min_rad": -PI,
		"angle_increment_rad": increment,
		"range_min_m": range_min_m,
		"range_max_m": range_max_m,
		"ray_count": ranges.size(),
		"hit_count": hit_count,
		"sampled_at_s": float(Time.get_ticks_msec()) / 1000.0
	}

func latest_ranges() -> Array[float]:
	return _last_ranges.duplicate()
