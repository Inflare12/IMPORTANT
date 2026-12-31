# ROX hands-free interactive simulation

The voice launcher listens continuously through the default microphone. It loads the saved PPO reach policy at `.rox/models/rox_reach_ppo.zip` by default and refuses to start if that file is missing.

Install dependencies from the repository root:

```powershell
python -m pip install -e ".[training,rl,speech]"
```

Download and extract the Vosk English model, then launch with `--voice --tts` and its folder path:

```powershell
New-Item -ItemType Directory -Force .rox\models | Out-Null
$zip = Join-Path $PWD '.rox\models\vosk-model-small-en-us-0.15.zip'
$model = Join-Path $PWD '.rox\models\vosk-model-small-en-us-0.15'
if (-not (Test-Path $model)) {
  Invoke-WebRequest 'https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip' -OutFile $zip
  Expand-Archive $zip -DestinationPath (Join-Path $PWD '.rox\models') -Force
}
python .\rox\scripts\rox_interactive.py --godot 'E:\Desktop\Desktop\Godot.exe' --model '.rox\models\rox_reach_ppo.zip' --voice --tts --vosk-model $model
```

ROX now asks the configured local Ollama model first to interpret each movement request and return a constrained JSON plan of up to six primitive actions. A small deterministic parser is retained only as an offline fallback if the LLM is unavailable or returns no valid plan. The validator rejects unknown actions, malformed plans, and out-of-range durations before any control is sent. This improves paraphrase handling; it does not create grasping, object search, navigation, or delivery capabilities. Also use `stop`, `status`, `reach target`, or `what do you see`. Say `shut down ROX` to exit.

Voice recognition uses the Vosk English model and the default Windows microphone. TTS uses the default Windows speech output. Natural-language task interpretation and general questions use the configured local Ollama model. Ensure the selected model is installed and the Ollama service is reachable; otherwise ROX falls back to the baseline parser.

## Startup validation

The interactive launcher validates the Godot executable, PPO file, Vosk model
directory, and optional YOLO weights before starting the simulator. Speech
packages, TTS initialization, and YOLO model loading are also checked before
Godot launches. This prevents a missing local asset or optional dependency
from leaving an unnecessary simulator process running. Startup prints which
interactive components are configured; a configured component is not proof of
end-to-end microphone, speaker, or camera accuracy.

## Current limitations

The PPO model is a reach-target policy, not a general task-solving brain. The voice layer transcribes speech. A local Ollama LLM is the primary natural-language task interpreter and produces a constrained primitive-action plan; the deterministic parser is only an offline fallback. The executor verifies observed state changes. It does not yet provide object localization, collision-aware path planning, gripper actuation/contact, verified pickup, or delivery; those tasks must be reported as unsupported rather than claimed complete. YOLO perception requires a compatible trained weights file passed with `--vision-model`.

ROX must not claim a task succeeded unless the simulator reports success.

### Camera-grounded object questions

With a compatible YOLO weights file supplied through `--vision-model`, ROX can answer `what objects can you see`, `list visible objects`, `is there a bottle`, `do you see a cup`, and `find a chair` from a newly captured virtual-camera frame. Reports include only detections meeting the confidence threshold. A negative result means the detector did not identify that label in that frame; it does not prove the object is absent. These queries do not enable object navigation, grasping, pickup, or delivery. Object lookup can also report a coarse image region (left/center/right and top/middle/bottom) from the detector's pixel coordinates. This is only 2D camera-relative information; it is not depth, metric distance, or a world position, and must not be used to drive navigation.


### Calibrated 3D estimate contract

The perception module now exposes a pinhole-camera projection contract. It converts a detected pixel center into camera-relative metres only when a positive measured depth, valid focal lengths/principal point, and an identified depth source are all supplied. Missing depth or calibration returns no estimate; invalid measurements raise an error. Coordinates are +X right, +Y down, +Z forward in the camera frame. This is not a world coordinate or a robot-base pose.

The current YOLO adapter supplies 2D boxes only. It does not produce depth, and the Godot capture bridge currently returns an RGB image rather than a calibrated depth map. Therefore the new 3D contract is not yet connected to live ROX perception, and no 3D object position or motion authorization is claimed. A real depth source and camera calibration still need to be integrated and validated.


The Godot training scene now exposes a `spatial_probe` bridge request for its known randomized training target. It returns the target's projected pixel center, camera-axis depth, camera intrinsics, and camera-relative 3D position from simulator ground truth. The Python environment exposes this as `capture_spatial_probe()`; the integration test checks that calibrated pixel-plus-depth projection agrees with the simulator's camera-relative point.

This probe is intentionally limited to the training target and is labelled `godot_training_ground_truth`. It is not an RGB/YOLO depth estimate, does not identify arbitrary scene objects, and does not authorize robot movement. A real depth sensor or validated rendered-depth pipeline remains a separate requirement.


### Simulator scene registry (new)

Say `inspect simulator scene`, `what is in the simulator scene`, or
`list simulator objects` to query the Godot scene registry. This endpoint
currently reports only the randomized training target and the three robot tool
positions. Its provenance is explicitly `godot_simulator_ground_truth`;
it is not a camera detection and must not be described as vision performance.
The target is currently a visual mesh with `graspable: false`, not a physical
object. A live integration test is included and skips unless
`ROX_GODOT_BIN` points to a Godot executable.

### Simulator gripper milestone

The training target is now a rigid body with a sphere collision shape and the
training floor has a static collision body. Each of the three arms has visible
two-finger gripper geometry. The bridge exposes `gripper.command`; Python
callers can use `GodotReachEnv.gripper_command("close")` and
`GodotReachEnv.gripper_command("open")`. A close is accepted only when the
selected gripper tool is within 0.16 m of the registered training target.
Successful close freezes and attaches the target to the tool; open detaches it
and restores physics. This is a proximity-gated kinematic grasp fixture, not
force/contact-accurate finger simulation, general object manipulation, or
autonomous pickup planning. The live Godot test uses a deterministic target
placement and must pass before this is treated as validated.


## Preflight before the first live test

From `E:\\Documents\\IMPORTANT`, run this before opening ROX:

```powershell
python .\\rox\\scripts\\rox_preflight.py --godot 'E:\\Desktop\\Desktop\\Godot.exe' --model '.rox\\models\\rox_reach_ppo.zip' --vosk-model '.rox\\models\\vosk-model-small-en-us-0.15' --require-voice
```

Add `--vision-model 'PATH_TO_YOLO_WEIGHTS.pt' --require-vision` only when you have a compatible detector weights file. Add `--require-ollama` when you want general local-model answers to be mandatory. The preflight checks files, Python packages, audio-device availability, and the local Ollama model endpoint. It does not prove that speech is understood correctly, audio is audible, detections are accurate, or movement works; those are checked in the live Godot test.

If voice dependencies are missing, install them with `python -m pip install -e ".[speech]"`. For vision, install `python -m pip install -e ".[vision]"`. A YOLO weights file is still required for object detection; the package alone is not a trained detector.
