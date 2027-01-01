# RoboArm Setup - Windows PowerShell
# Installs project scaffolding, Godot RL Agents, Python dependencies, Ollama + Moondream.
# Does NOT train a policy. Godot 4, Python 3.10-3.12, and Git must be installed first.
$ErrorActionPreference = "Stop"
$Project = Join-Path (Get-Location) "RoboArmProject"
$GodotDir = Join-Path $Project "godot_arm"
$AddonDir = Join-Path $GodotDir "addons"
$PythonDir = Join-Path $Project ".venv"
Write-Host "=== RoboArm setup ===" -ForegroundColor Cyan

function Require-Command($Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "$Name not found. Install it, reopen PowerShell, and run this setup again."
    }
}
Require-Command "python"
Require-Command "git"
$pyVersion = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ([version]$pyVersion -lt [version]"3.10" -or [version]$pyVersion -ge [version]"3.13") {
    throw "Use Python 3.10, 3.11, or 3.12 for this project. Detected $pyVersion"
}
if (-not (Get-Command "godot" -ErrorAction SilentlyContinue)) {
    Write-Warning "Godot executable not found on PATH. Install Godot 4.x and add it to PATH (or open the project manually)."
}
New-Item -ItemType Directory -Force -Path $Project,$GodotDir,$AddonDir,(Join-Path $Project "python") | Out-Null

# Get the upstream RL framework and its Godot 4 plugin from the real official repositories.
$Framework = Join-Path $Project "godot_rl_agents"
if (Test-Path $Framework) { git -C $Framework pull --ff-only } else {
    git clone --depth 1 --recurse-submodules https://github.com/edbeeching/godot_rl_agents.git $Framework
}
$Plugin = Join-Path $Project "godot_rl_agents_plugin"
if (Test-Path $Plugin) { git -C $Plugin pull --ff-only } else {
    git clone --depth 1 https://github.com/edbeeching/godot_rl_agents_plugin.git $Plugin
}
$PluginFiles = Get-ChildItem $Plugin -Force
foreach ($f in $PluginFiles) {
    $dest = Join-Path $AddonDir $f.Name
    if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
    Copy-Item -Recurse -Force $f.FullName $dest
}
$PluginCfg = Get-ChildItem $AddonDir -Filter "plugin.cfg" -Recurse | Select-Object -First 1
if ($PluginCfg) {
    $PluginRelative = $PluginCfg.FullName.Substring($GodotDir.Length + 1).Replace("\","/")
    $PluginRelative = $PluginRelative.Substring(0,$PluginRelative.LastIndexOf("/"))
    $ProjectConfig = @"
config_version=5

[application]
config/name="RoboArm AI Lab"
run/main_scene="res://robot_arm_scene.tscn"

[editor_plugins]
enabled=PackedStringArray("res://$PluginRelative/plugin.cfg")

[rendering]
renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
"@
} else {
    Write-Warning "Plugin config was not found in cloned plugin; source is copied but plugin enablement must be checked in Godot."
    $ProjectConfig = @"
config_version=5

[application]
config/name="RoboArm AI Lab"
run/main_scene="res://robot_arm_scene.tscn"

[rendering]
renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
"@
}
Set-Content -Encoding UTF8 (Join-Path $GodotDir "project.godot") $ProjectConfig

# Starter scene with a simple 4-pivot arm, claw, table, target, and wrist camera.
$Scene = @'
[gd_scene load_steps=9 format=3]

[ext_resource type="Script" path="res://ArmController.gd" id="1"]
[ext_resource type="Script" path="res://RobotBrainBridge.gd" id="2"]
[sub_resource type="BoxMesh" id="table_mesh"]
size = Vector3(2.4, 0.12, 2.4)
[sub_resource type="BoxMesh" id="link_mesh"]
size = Vector3(0.14, 0.48, 0.14)
[sub_resource type="CylinderMesh" id="base_mesh"]
top_radius = 0.22
bottom_radius = 0.25
height = 0.18
[sub_resource type="BoxMesh" id="finger_mesh"]
size = Vector3(0.045, 0.18, 0.07)
[sub_resource type="BoxMesh" id="cube_mesh"]
size = Vector3(0.12, 0.12, 0.12)
[sub_resource type="StandardMaterial3D" id="blue"]
albedo_color = Color(0.15, 0.4, 0.85, 1)
[sub_resource type="StandardMaterial3D" id="red"]
albedo_color = Color(0.9, 0.12, 0.1, 1)

[node name="Main" type="Node3D"]
[node name="DirectionalLight3D" type="DirectionalLight3D" parent="."]
rotation_degrees = Vector3(-45, -30, 0)
shadow_enabled = true
[node name="Camera3D" type="Camera3D" parent="."]
transform = Transform3D(0.866, -0.25, 0.433, 0, 0.866, 0.5, -0.5, -0.433, 0.75, 2.8, 2.1, 3.2)
current = true
[node name="Table" type="MeshInstance3D" parent="."]
position = Vector3(0, -0.06, 0)
mesh = SubResource("table_mesh")
[node name="Arm" type="Node3D" parent="."]
[node name="Base" type="MeshInstance3D" parent="Arm"]
position = Vector3(0, 0.09, 0)
mesh = SubResource("base_mesh")
material_override = SubResource("blue")
[node name="J1_BaseYaw" type="Node3D" parent="Arm"]
position = Vector3(0, 0.18, 0)
[node name="J2_Shoulder" type="Node3D" parent="Arm/J1_BaseYaw"]
[node name="UpperLink" type="MeshInstance3D" parent="Arm/J1_BaseYaw/J2_Shoulder"]
position = Vector3(0, 0.24, 0)
mesh = SubResource("link_mesh")
material_override = SubResource("blue")
[node name="J3_Elbow" type="Node3D" parent="Arm/J1_BaseYaw/J2_Shoulder"]
position = Vector3(0, 0.48, 0)
[node name="ForeLink" type="MeshInstance3D" parent="Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow"]
position = Vector3(0, 0.24, 0)
mesh = SubResource("link_mesh")
material_override = SubResource("blue")
[node name="J4_Wrist" type="Node3D" parent="Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow"]
position = Vector3(0, 0.48, 0)
[node name="Tool" type="Node3D" parent="Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow/J4_Wrist"]
position = Vector3(0, 0.1, 0)
[node name="FingerLeft" type="MeshInstance3D" parent="Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow/J4_Wrist/Tool"]
position = Vector3(-0.055, 0.07, 0)
mesh = SubResource("finger_mesh")
[node name="FingerRight" type="MeshInstance3D" parent="Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow/J4_Wrist/Tool"]
position = Vector3(0.055, 0.07, 0)
mesh = SubResource("finger_mesh")
[node name="WristCamera" type="Camera3D" parent="Arm/J1_BaseYaw/J2_Shoulder/J3_Elbow/J4_Wrist/Tool"]
position = Vector3(0, 0.08, 0.12)
rotation_degrees = Vector3(-15, 0, 0)
[node name="TargetCube" type="MeshInstance3D" parent="."]
position = Vector3(0.42, 0.12, 0.28)
mesh = SubResource("cube_mesh")
material_override = SubResource("red")
[node name="ArmController" type="Node" parent="."]
script = ExtResource("1")
[node name="RobotBrainBridge" type="Node" parent="."]
script = ExtResource("2")
'@
Set-Content -Encoding UTF8 (Join-Path $GodotDir "robot_arm_scene.tscn") $Scene

$GdScript = @'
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
'@
Set-Content -Encoding UTF8 (Join-Path $GodotDir "ArmController.gd") $GdScript

# Python assistant bridge: local Ollama vision-language query and Whisper STT model loading.
$Brain = @'
import base64, json, os, sys
from pathlib import Path
import ollama
from faster_whisper import WhisperModel
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
import uvicorn

app = FastAPI(title="RoboArm local brain")
MODEL = os.getenv("OLLAMA_VISION_MODEL", "moondream")
whisper = None

@app.on_event("startup")
def load_speech_model():
    global whisper
    print("Loading Whisper tiny model (first run downloads model weights)...")
    whisper = WhisperModel("tiny", device="cpu", compute_type="int8")

@app.get("/")
def health():
    return {"status":"ready", "vision_model":MODEL, "speech_to_text":"whisper tiny"}

@app.post("/vision")
def vision(payload: dict):
    # Send {"image_base64":"...","question":"Describe the scene"} from your client.
    image = payload.get("image_base64","")
    question = payload.get("question","Describe what the robot camera sees.")
    if not image:
        return {"error":"image_base64 is required"}
    result = ollama.chat(model=MODEL, messages=[{
        "role":"user", "content":question, "images":[image]
    }])
    return {"answer":result["message"]["content"]}

@app.post("/transcribe")
def transcribe(payload: dict):
    # Provide a path to a WAV/audio file accessible on this computer.
    path = payload.get("audio_path")
    if not path or not Path(path).exists():
        return {"error":"audio_path must point to an existing audio file"}
    segments, info = whisper.transcribe(path, beam_size=1)
    return {"text":" ".join(s.text for s in segments), "language":info.language}

@app.websocket("/godot")
async def godot_bridge(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            msg = await ws.receive_text()
            data = json.loads(msg)
            # Basic request/response bridge; command interpretation is deliberately safe.
            if data.get("type") == "ping":
                await ws.send_text(json.dumps({"type":"pong"}))
            elif data.get("type") == "status":
                await ws.send_text(json.dumps({"type":"status_ack","received":data.get("observation",{})}))
            elif data.get("type") == "vision":
                image = data.get("image_base64","")
                answer = ollama.chat(model=MODEL, messages=[{
                    "role":"user","content":data.get("question","Describe this camera view."),
                    "images":[image]
                }])["message"]["content"]
                await ws.send_text(json.dumps({"type":"vision_result","answer":answer}))
            else:
                await ws.send_text(json.dumps({"type":"message","text":"Bridge ready. Use ping, status, or vision requests."}))
    except WebSocketDisconnect:
        pass

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
'@
Set-Content -Encoding UTF8 (Join-Path $Project "brain_server.py") $Brain

$BridgeScript = @'
extends Node

var socket := WebSocketPeer.new()
var connected := false
var last_response := {}

func _ready() -> void:
    var err := socket.connect_to_url("ws://127.0.0.1:8000/godot")
    if err != OK:
        push_warning("Brain server not available yet. Start START_BRAIN.bat and press Play again.")

func _process(_delta: float) -> void:
    socket.poll()
    var state := socket.get_ready_state()
    connected = state == WebSocketPeer.STATE_OPEN
    while socket.get_available_packet_count() > 0:
        var packet := socket.get_packet().get_string_from_utf8()
        var parsed = JSON.parse_string(packet)
        if parsed is Dictionary:
            last_response = parsed
            print("Python brain: ", parsed)

func send_status(observation: Dictionary) -> void:
    if connected:
        socket.send_text(JSON.stringify({"type":"status", "observation":observation}))

func ask_vision(image: Image, question: String = "Describe what the robot camera sees.") -> void:
    if not connected:
        push_warning("Python brain WebSocket is not connected.")
        return
    var bytes := image.save_png_to_buffer()
    socket.send_text(JSON.stringify({
        "type":"vision",
        "question":question,
        "image_base64":Marshalls.raw_to_base64(bytes)
    }))

func ping_brain() -> void:
    if connected:
        socket.send_text(JSON.stringify({"type":"ping"}))
'@
Set-Content -Encoding UTF8 (Join-Path $GodotDir "RobotBrainBridge.gd") $BridgeScript

# Python dependencies and local vision model.
if (-not (Test-Path $PythonDir)) { python -m venv $PythonDir }
$Py = Join-Path $PythonDir "Scripts/python.exe"
& $Py -m pip install --upgrade pip
& $Py -m pip install "godot-rl" "stable-baselines3" "fastapi" "uvicorn[standard]" "websockets" "faster-whisper" "ollama" "piper-tts" "sounddevice" "numpy" "pillow"
& $Py -m piper.download_voices en_US-lessac-medium --data-dir (Join-Path $Project "voices")

# Install Ollama for current user if missing, then download compact vision model.
if (-not (Get-Command "ollama" -ErrorAction SilentlyContinue)) {
    Write-Host "Installing Ollama for Windows..." -ForegroundColor Yellow
    irm https://ollama.com/install.ps1 | iex
    if (-not (Get-Command "ollama" -ErrorAction SilentlyContinue)) {
        Write-Warning "Ollama installer ran; restart PowerShell if command is not yet on PATH, then run: ollama pull moondream"
    }
}
if (Get-Command "ollama" -ErrorAction SilentlyContinue) {
    ollama pull moondream
}

# Launch helpers
@'
@echo off
cd /d "%~dp0"
.venv\Scripts\python.exe brain_server.py
pause
'@ | Set-Content -Encoding ASCII (Join-Path $Project "START_BRAIN.bat")
@'
@echo off
cd /d "%~dp0godot_arm"
if exist "%ProgramFiles%\Godot\Godot_v4.exe" (
  "%ProgramFiles%\Godot\Godot_v4.exe" --editor project.godot
) else (
  start "" godot --editor project.godot
)
'@ | Set-Content -Encoding ASCII (Join-Path $Project "OPEN_GODOT.bat")

@'
RoboArm AI Lab - Setup Notes

Created by setup.ps1:
- Godot project scaffold and articulated arm scene
- Official Godot RL Agents framework and Godot 4 plugin cloned from upstream
- Python venv with RL, Whisper STT, Piper TTS, FastAPI, WebSocket, and Ollama libraries
- Local Ollama Moondream vision model (downloaded if Ollama CLI is installed)
- brain_server.py exposes /health, /vision, /transcribe and /godot WebSocket endpoints

Prerequisites:
- Windows 10/11
- Git for Windows
- Python 3.10, 3.11, or 3.12
- Godot 4.x (recommended to add executable to PATH)
- Ollama (installer is attempted by setup)

Launch:
1. Open godot_arm/project.godot in Godot and press F6/F5 to test the starter arm.
2. Run START_BRAIN.bat to start local Python service.
3. Visit http://127.0.0.1:8000/ for service status.

Important:
This is setup/scaffolding, not a completed training environment. The cloned RL plugin is included, but the arm still needs a validated AIController/Sync observation-action-reward interface and an exported runnable environment for actual training. The voice/vision endpoints are installed but are not yet mapped to autonomous arm actions.
'@ | Set-Content -Encoding UTF8 (Join-Path $Project "README_SETUP.txt")

Write-Host "`nSetup finished. Project created at: $Project" -ForegroundColor Green
Write-Host "Open Godot project: $GodotDir\project.godot"
Write-Host "Start Python brain: $Project\START_BRAIN.bat"
Write-Host "IMPORTANT: Check README_SETUP.txt; this installs the stack but does not train or guarantee custom RL action wiring." -ForegroundColor Yellow
