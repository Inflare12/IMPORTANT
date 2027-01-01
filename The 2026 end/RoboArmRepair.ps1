$ErrorActionPreference = "Stop"

$ProjectRoot = "E:\Documents\The 2026 end\RoboArmProject"
$GodotExe = "E:\Desktop\Desktop\Godot.exe"
$GodotProject = Join-Path $ProjectRoot "godot_arm"
$PluginSource = Join-Path $ProjectRoot "godot_rl_agents\godot_rl_agents_plugin\addons\godot_rl_agents"
$PluginTarget = Join-Path $GodotProject "addons\godot_rl_agents"
$ScenePath = Join-Path $GodotProject "robot_arm_scene.tscn"
$ProjectFile = Join-Path $GodotProject "project.godot"

Write-Host "=== RoboArm project repair ===" -ForegroundColor Cyan

if (!(Test-Path $GodotExe)) { throw "Godot executable not found: $GodotExe" }
if (!(Test-Path $GodotProject)) { throw "Godot project folder not found: $GodotProject" }
if (!(Test-Path $PluginSource)) { throw "Plugin source folder not found: $PluginSource`nExpected cloned plugin at: $PluginSource" }

# Backup existing project files before modifying them
$Backup = Join-Path $ProjectRoot ("repair_backup_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Force $Backup | Out-Null
foreach ($File in @($ScenePath, $ProjectFile)) {
    if (Test-Path $File) { Copy-Item $File $Backup -Force }
}
if (Test-Path (Join-Path $GodotProject "addons")) {
    Copy-Item (Join-Path $GodotProject "addons") (Join-Path $Backup "addons") -Recurse -Force
}
Write-Host "Backup saved to: $Backup" -ForegroundColor Green

# Install plugin's actual addon folder at the expected Godot path
New-Item -ItemType Directory -Force (Join-Path $GodotProject "addons") | Out-Null
if (Test-Path $PluginTarget) { Remove-Item $PluginTarget -Recurse -Force }
Copy-Item $PluginSource $PluginTarget -Recurse -Force

# Remove accidental nested addons/addons structure if present
$Nested = Join-Path $GodotProject "addons\addons"
if (Test-Path $Nested) { Remove-Item $Nested -Recurse -Force }

# Keep plugin disabled for initial project import; enable it later after the scene opens cleanly
$PluginCfg = Join-Path $PluginTarget "plugin.cfg"
if (!(Test-Path $PluginCfg)) { throw "Plugin source has no plugin.cfg at $PluginCfg" }

# Write a valid Godot project file
@'
config_version=5

[application]
config/name="RoboArm AI Lab"
run/main_scene="res://robot_arm_scene.tscn"

[rendering]
renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"

[editor_plugins]
enabled=PackedStringArray()
'@ | Set-Content -Encoding UTF8 $ProjectFile

# Replace malformed scene with a clean, valid 3D articulated-arm placeholder scene
@'
[gd_scene load_steps=5 format=3]

[sub_resource type="BoxMesh" id="BoxMesh_Base"]
size = Vector3(2.4, 0.35, 1.8)

[sub_resource type="CylinderMesh" id="CylinderMesh_Tower"]
top_radius = 0.35
bottom_radius = 0.45
height = 1.2

[sub_resource type="BoxMesh" id="BoxMesh_Link1"]
size = Vector3(0.25, 2.0, 0.25)

[sub_resource type="BoxMesh" id="BoxMesh_Link2"]
size = Vector3(0.22, 1.5, 0.22)

[node name="RoboArmLab" type="Node3D"]

[node name="Base" type="MeshInstance3D" parent="."]
position = Vector3(0, 0, 0)
mesh = SubResource("BoxMesh_Base")

[node name="Tower" type="MeshInstance3D" parent="."]
position = Vector3(0, 0.75, 0)
mesh = SubResource("CylinderMesh_Tower")

[node name="ShoulderPivot" type="Node3D" parent="."]
position = Vector3(0, 1.35, 0)

[node name="ArmLink1" type="MeshInstance3D" parent="ShoulderPivot"]
position = Vector3(0, 1.0, 0)
mesh = SubResource("BoxMesh_Link1")

[node name="ElbowPivot" type="Node3D" parent="ShoulderPivot"]
position = Vector3(0, 2.0, 0)

[node name="ArmLink2" type="MeshInstance3D" parent="ShoulderPivot/ElbowPivot"]
position = Vector3(0, 0.75, 0)
mesh = SubResource("BoxMesh_Link2")

[node name="WristPivot" type="Node3D" parent="ShoulderPivot/ElbowPivot"]
position = Vector3(0, 1.5, 0)

[node name="ToolTip" type="MeshInstance3D" parent="ShoulderPivot/ElbowPivot/WristPivot"]
position = Vector3(0, 0.18, 0)
mesh = SubResource("BoxMesh_Link2")

[node name="Camera3D" type="Camera3D" parent="."]
position = Vector3(4.5, 3.5, 6.5)
rotation = Vector3(-0.35, 0.55, 0)
current = true

[node name="DirectionalLight3D" type="DirectionalLight3D" parent="."]
rotation = Vector3(-0.8, -0.6, 0)
'@ | Set-Content -Encoding UTF8 $ScenePath

Write-Host "Project and scene files repaired." -ForegroundColor Green
Write-Host "Running Godot headless import/parse check..." -ForegroundColor Cyan

& $GodotExe --headless --editor --path $GodotProject --quit
if ($LASTEXITCODE -ne 0) {
    Write-Warning "Godot headless check returned exit code $LASTEXITCODE. Open the editor and inspect the Output panel."
} else {
    Write-Host "Godot headless import completed. Check output for any script/plugin warnings." -ForegroundColor Green
}

# Refresh launcher with user's exact Godot location
@"
@echo off
cd /d "%~dp0godot_arm"
"$GodotExe" --editor --path "%~dp0godot_arm"
"@ | Set-Content -Encoding ASCII (Join-Path $ProjectRoot "OPEN_GODOT.bat")

Write-Host ""
Write-Host "Repair script finished." -ForegroundColor Green
Write-Host "Launch with: $ProjectRoot\OPEN_GODOT.bat"
Write-Host "Plugin is installed but intentionally disabled for the first clean project check."
Write-Host "This creates a valid visual starter arm; custom RL observations/actions and voice-to-motion still require integration."
