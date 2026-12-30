# ROX multimodal training interfaces

This layer adds explicit contracts and optional local adapters for speech, vision,
task routing, and failure diagnostics. It is a foundation for a multimodal system,
not a claim that every subsystem is already trained or connected to physical ROX.

## Components

- `rox.robotics.multimodal`: typed camera detections, speech transcripts, task
  requests, confidence filtering, and a small deterministic command-routing baseline.
- `rox.robotics.multimodal_backends`: optional Ultralytics object detection,
  Vosk offline speech recognition, and pyttsx3 local speech output.
- `rox.robotics.training_diagnostics`: append-only JSONL subsystem events and
  failure summaries. Raw audio, images, and personal data are not stored.
- `tests/test_multimodal.py` and `tests/test_training_diagnostics.py`: offline
  tests for routing, confidence filtering, unhealthy camera frames, and diagnostics.

## Optional installation

From the `rox` directory:

```powershell
python -m pip install -e ".[dev,training,rl,speech,vision]"
```

The Vosk model directory and YOLO model file must be supplied separately. Model
weights are not downloaded, bundled, or silently substituted. Confirm each model's
license and dataset provenance before commercial use.

## What is and is not trained

The existing PPO entrypoint still trains the Godot reach-task policy. The new
speech and vision adapters are inference interfaces; installing them does not
train speech recognition or object detection. Their model-specific training and
validation need labelled audio/image datasets. The task router is a deterministic
baseline, not a learned language model.

The Godot training scene currently provides a kinematic reach environment. It does
not yet simulate validated contact/grasp physics, realistic camera rendering,
microphone acoustics, people, or physical actuator dynamics. Policies trained here
must not be deployed to physical hardware without separate validation and safety
engineering.

## Failure triage

Use `TrainingDiagnostics` to record events by subsystem (`vision`, `speech`,
`navigation`, `manipulation`, `planner`, or `safety`). Each record can include
a task and episode ID. The summary separates errors from normal events so failed
runs can be narrowed down without saving raw user media.
