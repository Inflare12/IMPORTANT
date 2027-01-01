# ROX run guide

## Install

Use Windows, Python 3.10 or newer and Godot 4.4 or newer. The implementation
was tested with Godot 4.4.1 and Python 3.12. Run from the repository root.

```powershell
git submodule status
python -m venv rox/robotics_sim/.venv
$Python = ".\rox\robotics_sim\.venv\Scripts\python.exe"
& $Python -m pip install -r rox/robotics_sim/requirements.txt
& $Python -m pip install -e external/godot_rl_agents
$env:ROX_GODOT_BIN = "C:\path\to\Godot.exe"
& $env:ROX_GODOT_BIN --headless --path rox --editor --import --quit
```

The checked-out `external/godot_rl_agents` and
`external/open-llm-vtuber` submodules provide the upstream interfaces.
If they are absent, initialize them with `git submodule update --init`.
Preserve any local changes in those repositories.

The Vosk model is already present under
`Other data/Roux/AI/models/vosk-model-small-en-us-0.15`.
Piper needs both files below in `rox/robotics_sim/models`. They are local
downloads and are excluded from Git.

```powershell
New-Item -ItemType Directory -Force rox/robotics_sim/models | Out-Null
$Base = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/medium"
foreach ($Name in @("en_US-lessac-medium.onnx", "en_US-lessac-medium.onnx.json", "MODEL_CARD")) {
    Invoke-WebRequest "$Base/$Name" -OutFile "rox/robotics_sim/models/$Name"
}
```

Review the downloaded model card and its dataset terms before redistribution.
Use the existing model files if already installed.

For semantic scene inspection, download the YOLOv8 nano weights from the
[Ultralytics release](https://github.com/ultralytics/assets/releases/tag/v8.3.0).
The existing ROX object detector loads this local file. Review the
[Ultralytics license](https://www.ultralytics.com/license) before distribution.

```powershell
Invoke-WebRequest 'https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n.pt' -OutFile 'rox/robotics_sim/models/yolov8n.pt'
Get-FileHash 'rox/robotics_sim/models/yolov8n.pt' -Algorithm SHA256
```

The tested SHA256 is `F59B3D833E2FF32E194B5BB8E08D211DC7C5BDF144B90D2C8412C47CCFC83B36`.

## Start

```powershell
.\rox\scripts\start_rox.ps1 -Godot $env:ROX_GODOT_BIN -AssistantArgs @('--task','inspect')
.\rox\scripts\start_rox.ps1 -Godot $env:ROX_GODOT_BIN -AssistantArgs @('--task','scene')
.\rox\scripts\start_rox.ps1 -Godot $env:ROX_GODOT_BIN -AssistantArgs @('--task','pick','--execute')
.\rox\scripts\start_rox.ps1 -Godot $env:ROX_GODOT_BIN -AssistantArgs @('--task','place','--execute')
```

The launcher starts a graphical simulation on a temporary local port and
closes its own process when the assistant exits. `--execute` authorizes
simulation motion for that session. Without it, motion is blocked.
The direct task flags exercise the controller without an LLM.

For conversational planning, set `ROX_REASONING_MODEL` to an available
model and configure `ROX_OPENAI_API_KEY` or `OPENAI_API_KEY` in your
environment. Then run the launcher with `--execute`. Add `--voice --speak`
for microphone input and speech output through `-AssistantArgs @('--execute','--voice','--speak')`.
Enter `quit` to exit a text session.
For the upstream VTuber client, add `--vtuber-llm` and configure
`ROX_LLM_BASE_URL` and `ROX_LLM_API_KEY`.

The runtime uses `rox/.rox/memory.jsonl` through the existing MemoryStore.
Task records are appended there. The local scene is also directly playable
from the Godot editor.

## Train and evaluate

Choose a new output directory for every run.

```powershell
& $Python rox/robotics_sim/train.py --godot $env:ROX_GODOT_BIN --task reach --count 2 --steps 512 --output rox/robotics_sim/runs/reach-02
& $Python rox/robotics_sim/train.py --godot $env:ROX_GODOT_BIN --task reach --seed 1001 --episodes 5 --evaluate rox/robotics_sim/runs/reach-02/policy.zip --output rox/robotics_sim/runs/eval-02
.\rox\scripts\start_rox.ps1 -Godot $env:ROX_GODOT_BIN -AssistantArgs @('--policy','robotics_sim/runs/reach-02/policy.zip','--policy-task','reach','--execute')
```

The policy path in the launcher is relative to `rox`, so use
`--policy robotics_sim/runs/reach-02/policy.zip` or supply an absolute path.
Training supports `reach`, `grasp`, `lift`, `place`, `coordinate`,
`align`, `navigate` and `mobile`. Evaluation uses separate seeded processes.
Larger runs need substantially more time and may require tuning.
Add `--focused` to restrict training actions to the joints used by the task.
The checkpoint directory records the control mode in `run_config.json`.
Evaluation and the policy runner read that configuration automatically.
Use `--resume <policy.zip> --focused` to transfer a focused checkpoint to a
compatible task. Place has a different observation size and cannot transfer
from the other tasks.
Add `--shaped` to train with additional height and pinch rewards for lift,
place and mobile tasks. Evaluation reads the reward mode from the checkpoint.

To run a staged curriculum and separate-seed evaluation at every stage,
choose a new output directory and run

```powershell
.\rox\scripts\train_rox_curriculum.ps1 -Godot $env:ROX_GODOT_BIN -RunRoot "$PWD\rox\robotics_sim\runs\curriculum-01" -Steps 1024 -Count 2
```
The policy runner currently supports reach, grasp, lift, navigate and mobile.
Place, coordinate and align have training environments and require additional
runtime observations or task integration for visual deployment.

## Operator stop

Press Escape in the Godot window to latch E-stop. For a scene started directly
on the default port, an additional terminal can use the following commands.
The launcher chooses a temporary port, which can be passed using `--port`.

```powershell
Set-Location rox
& .\robotics_sim\.venv\Scripts\python.exe -m robotics_sim.simctl estop
& .\robotics_sim\.venv\Scripts\python.exe -m robotics_sim.simctl reset_estop --confirm
```

Reset leaves the simulation stopped. E-stop disables motor and finger forces
and remains latched until an operator resets it.

## Tests

```powershell
$env:ROX_GODOT_BIN = "C:\path\to\Godot_console.exe"
$env:PYTHONPATH = (Resolve-Path rox).Path
& $Python -m pytest rox/robotics_sim/test_sim.py -q
$env:ROX_VISUAL_GODOT = "C:\path\to\Godot.exe"
& $Python -m pytest rox/robotics_sim/test_visual.py -q
```

The visual test opens a graphical window and checks three rendered feeds and
the block lift. It requires a working graphics display. Headless Godot does
not supply rendered camera frames.

## Troubleshooting

- If Godot cannot load meshes, run the import command above and inspect its
  output. Use a version compatible with the project assets.
- If speech fails, check the model paths and Windows input/output devices.
  List devices with `& $Python -m sounddevice`.
- If the target is lost, check camera visibility and lighting. The controller
  stops when it cannot obtain a usable observation.
- If a movement is blocked, inspect the returned reason and the `blocked`
  field of the simulation state. The controller does not force the motion.
- If training cannot connect, choose an unused `--port` and check the Godot
  process output. Each parallel process uses the next port.
- An E-stop remains latched until an operator explicitly requests a reset.
  A reset leaves the robot stopped.
