extends Node

@onready var j1: Node3D = $"../Arm/J1_BaseYaw"
@onready var j2: Node3D = $"../Arm/J1_BaseYaw/J2_Shoulder"
@onready var j3: Node3D = $"../Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow"
@onready var j4: Node3D = $"../Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow/J4_Wrist"
@onready var tool: Node3D = $"../Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow/J4_Wrist/Tool"
@onready var cam: Camera3D = $"../Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow/J4_Wrist/Tool/WristCamera"

var claw_open := true

func _process(delta: float) -> void:
    var s := delta
    if Input.is_action_pressed("ui_left"): j1.rotate_y(s)
    if Input.is_action_pressed("ui_right"): j1.rotate_y(-s)
    if Input.is_action_pressed("ui_up"): j2.rotate_x(s)
    if Input.is_action_pressed("ui_down"): j2.rotate_x(-s)
    if Input.is_key_pressed(KEY_Q): j3.rotate_x(s)
    if Input.is_key_pressed(KEY_E): j3.rotate_x(-s)
    if Input.is_key_pressed(KEY_Z): j4.rotate_x(s)
    if Input.is_key_pressed(KEY_X): j4.rotate_x(-s)
    if Input.is_key_pressed(KEY_C):
        claw_open = not claw_open
        tool.get_node("FingerLeft").position.x = -0.055 if claw_open else -0.018
        tool.get_node("FingerRight").position.x = 0.055 if claw_open else 0.018

func capture_wrist_image() -> Image:
    var texture := cam.get_viewport().get_texture()
    return texture.get_image()

func get_observation() -> Dictionary:
    return {
        "joint_angles": [j1.rotation.y, j2.rotation.x, j3.rotation.x, j4.rotation.x],
        "claw_open": claw_open,
        "tool_position": tool.global_position
    }
