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

Speak commands such as `move forward`, `turn left`, `stop`, `reach target`, `what do you see`, or ask a question. Say `shut down ROX` to exit.

Voice recognition uses the Vosk English model and the default Windows microphone. TTS uses the default Windows speech output. General questions are answered by the configured local Ollama model.

## Current limitations

The PPO model is a reach-target policy, not a general task-solving brain. The voice layer transcribes commands and routes supported intents. The simulation does not yet provide validated obstacle avoidance, object grasping, or delivery. YOLO perception requires a compatible trained weights file passed with `--vision-model`.

ROX must not claim a task succeeded unless the simulator reports success.