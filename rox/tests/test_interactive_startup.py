import importlib.util
from threading import Event

import numpy as np
from argparse import Namespace
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "rox_interactive.py"
SPEC = importlib.util.spec_from_file_location("rox_interactive", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(MODULE)
validate_startup_args = MODULE.validate_startup_args


def make_args(tmp_path: Path, **overrides):
    godot = tmp_path / "Godot.exe"
    godot.touch()
    model = tmp_path / "rox_reach_ppo.zip"
    model.touch()
    vosk = tmp_path / "vosk-model"
    vosk.mkdir()
    weights = tmp_path / "best.pt"
    weights.touch()
    values = {
        "godot": str(godot),
        "no_ppo": False,
        "model": model,
        "voice": True,
        "vosk_model": vosk,
        "vision_model": weights,
    }
    values.update(overrides)
    return Namespace(**values)


def test_valid_startup_assets_pass(tmp_path):
    assert validate_startup_args(make_args(tmp_path)) == []


def test_missing_vosk_model_fails_before_launch(tmp_path):
    args = make_args(tmp_path, vosk_model=tmp_path / "missing")
    assert any("Vosk model directory not found" in item for item in validate_startup_args(args))


def test_voice_requires_model_path(tmp_path):
    args = make_args(tmp_path, vosk_model=None)
    assert "--voice requires --vosk-model" in validate_startup_args(args)


def test_missing_vision_weights_fail_before_launch(tmp_path):
    args = make_args(tmp_path, vision_model=tmp_path / "missing.pt")
    assert any("YOLO weights not found" in item for item in validate_startup_args(args))


def test_no_ppo_allows_missing_policy_file(tmp_path):
    args = make_args(tmp_path, no_ppo=True, model=tmp_path / "missing.zip")
    assert validate_startup_args(args) == []



def test_tts_only_does_not_require_microphone_or_vosk_model(tmp_path):
    args = make_args(tmp_path, voice=False, tts=True, vosk_model=None)
    assert validate_startup_args(args) == []


def test_wake_word_gate_accepts_natural_command_prefixes():
    assert MODULE.extract_wake_command("Hey ROX, please move forward", "rox") == "please move forward"
    assert MODULE.extract_wake_command("okay rox turn left", "rox") == "turn left"
    assert MODULE.extract_wake_command("move forward", "rox") is None
    assert MODULE.extract_wake_command("move forward", None) == "move forward"


def test_voice_shutdown_phrases_do_not_end_the_simulation_session():
    assert MODULE.is_voice_shutdown_command("quit")
    assert MODULE.is_voice_shutdown_command("  EXIT  ")
    assert MODULE.is_voice_shutdown_command("shutdown")
    assert not MODULE.is_voice_shutdown_command("stop")
    assert not MODULE.is_voice_shutdown_command("navigate to x=1 z=2")


def test_vosk_confidence_and_pcm_voice_activity_helpers():
    confidence = MODULE.recognition_confidence({
        "result": [{"conf": 0.8}, {"conf": 0.6}, {"word": "ignored"}]
    })
    assert confidence == 0.7
    assert MODULE.recognition_confidence({"text": "hello"}) is None
    assert MODULE.pcm_rms(np.array([0, 1000, -1000, 0], dtype=np.int16).tobytes()) > 0
    assert MODULE.pcm_rms(b"") == 0.0


def test_active_motion_interruption_sends_zero_action():
    class FakeEnvironment:
        def __init__(self):
            self.actions = []

        def step(self, action):
            self.actions.append(np.asarray(action).copy())
            return np.zeros(30, dtype=np.float32), 0.0, False, False, {}

    agent = object.__new__(MODULE.ROXInteractive)
    agent.env = FakeEnvironment()
    agent.observation = np.zeros(30, dtype=np.float32)
    agent._interrupt_requested = Event()
    agent._interrupt_requested.set()

    result = agent.advance(np.ones(18, dtype=np.float32), 0.5)
    assert result["interrupted"] is True
    assert len(agent.env.actions) == 1
    assert np.all(agent.env.actions[0] == 0.0)


def test_coordinate_navigation_command_parser_requires_explicit_finite_coordinates():
    assert MODULE.parse_navigation_goal("navigate to x=1.25 z=-2") == (1.25, -2.0)
    assert MODULE.parse_navigation_goal("go to x -0.5, z 2.75") == (-0.5, 2.75)
    assert MODULE.parse_navigation_goal("navigate to the office") is None
    assert MODULE.parse_navigation_goal("navigate to x=nan z=2") is None


def test_interactive_coordinate_navigation_calls_bounded_executor():
    class FakeEnvironment:
        def __init__(self):
            self.goal = None
            self.cancel_event = None

        def navigate_to(self, goal, *, cancel_event=None):
            self.goal = goal
            self.cancel_event = cancel_event
            return {"status": "reached_goal", "steps": 4}

    agent = object.__new__(MODULE.ROXInteractive)
    agent.env = FakeEnvironment()
    agent.state = lambda: {"state": {}}
    agent._interrupt_requested = Event()
    messages = []
    agent.say = messages.append

    agent.execute("navigate to x=1 z=-2")
    assert agent.env.goal == (1.0, -2.0)
    assert agent.env.cancel_event is agent._interrupt_requested
    assert any("Navigation complete" in message for message in messages)
