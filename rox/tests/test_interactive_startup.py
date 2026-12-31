import importlib.util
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
