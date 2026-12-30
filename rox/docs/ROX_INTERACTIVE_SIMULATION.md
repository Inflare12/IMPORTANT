# ROX interactive simulation

This console connects typed or Vosk-transcribed instructions to the isolated
Godot training scene. It can report simulator state, issue short base-motion
commands, stop, and run a saved PPO reach-target policy. An optional local
Ollama model can answer general questions while being instructed not to invent
simulator observations.

## Install

From the repository root in PowerShell:

```powershell
python -m pip install -e ".\rox[training,rl,speech,vision]"
```

Install Ollama and pull the model configured below (default: `qwen2.5:1.5b`).
The console starts the local Ollama service automatically when it first needs an answer.

For voice input, download and unpack a Vosk English model and pass its folder
with `--vosk-model`. Microphone input uses the default Windows recording
device. For spoken replies, use `--tts`.

## Start the interactive world

```powershell
python .\rox\scripts\rox_interactive.py --godot "E:\Desktop\Desktop\Godot.exe" --tts --voice --vosk-model "C:\path\to\vosk-model" --vision-model "C:\path\to\yolo-weights.pt"
```

The interactive session opens the Godot world in a visible window. Add
`--vision-model "C:\\path\\to\\yolo-weights.pt"` to enable YOLO detection
from the virtual viewport. The `vision` extra is installed by the command above.

Text-only mode:

```powershell
python .\rox\scripts\rox_interactive.py --godot "E:\Desktop\Desktop\Godot.exe"
```

The session uses an automatically selected localhost port by default, so stale
workers holding ports 5127/5128 do not block it.

## Example commands

- `status` — report current simulator state.
- `move forward`, `move backward`, `move left`, `move right`
- `turn left`, `turn right`
- `stop`
- `what do you see` — capture the virtual viewport and run YOLO, when `--vision-model` is supplied.
- `reach target` — run the saved PPO policy, if
  `.rox/models/rox_reach_ppo.zip` exists.
- `help`

Type `v` to record a short voice command when voice mode is enabled. Type
`quit` to close the session.

## Current boundary

This is a working interactive control shell for the current Godot training
scene, not a complete household/service robot. The current scene exposes
simulator state and a reach target. The bridge can expose a rendered viewport frame, and optional YOLO weights can detect objects in that image. Detection quality depends on the supplied model and scene rendering. ROX still cannot navigate around obstacles, grasp objects, or deliver payloads. Those capabilities need corresponding scene
physics, sensor data, and tested task controllers before ROX can claim to
complete those tasks. PPO currently trains only the reach-target policy.
