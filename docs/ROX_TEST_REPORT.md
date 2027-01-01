# ROX test report

## Simulation and software

Godot 4.4.1 and Python 3.12 were used on Windows. The combined run of
`test_sim.py`, `test_upper.py`, `test_visual.py`, `test_semantic.py`,
`test_planning.py`, `test_vtuber.py`, `test_policy.py` and
`rox/tests/test_robotics_runtime.py` passed 26 tests. The semantic test uses
the actual YOLO weights on all three rendered feeds. It verifies inference
ran, with semantic accuracy on simulated objects still unmeasured.

The headless simulation tests exercise joint feedback, independent movement,
chassis and torso movement, chassis obstacle blocking, IK and FK, command
expiry and emergency stop.
Upper-arm tests use raised fixtures with known coordinates to exercise each
arm's physical grasp and lift. These fixtures do not test upper-arm visual
target selection. The graphical test checks three distinct rendered frames,
their camera IDs, a vision-guided floor pick with contact and a measured
object height above 0.20 m, and nearby floor placement. It requires a working
graphics display.

Planning tests use a stub provider to check structured action validation,
retrieval and failure handling. A local streaming protocol fixture exercised
the upstream VTuber client. These tests do not verify a live LLM. No provider credentials or model
were configured for a live reasoning request.

## Audio

The Windows input stream captured 16,000 samples without an overflow. Piper
generated a WAV for “please pick up the red block”, and Vosk recognized that
text from the generated audio. Windows playback returned successfully.
Human speech quality and audible output at a listener were not independently
verified. No physical robot was tested.

## Reproduce

Use the installation and environment variables in `ROX_RUN_GUIDE.md`, then
run the following from the repository root.

```powershell
$env:PYTHONPATH = (Resolve-Path rox).Path
& $Python -m pytest rox/robotics_sim/test_sim.py rox/robotics_sim/test_upper.py rox/robotics_sim/test_visual.py rox/robotics_sim/test_semantic.py rox/robotics_sim/test_planning.py rox/robotics_sim/test_vtuber.py rox/robotics_sim/test_policy.py rox/tests/test_robotics_runtime.py -q
```

Set both `ROX_GODOT_BIN` and `ROX_VISUAL_GODOT` as described in the guide.
Tests are skipped when their corresponding executable variable is absent.
Training and separate-seed evaluation are reported in `ROX_TRAINING_REPORT.md`.
