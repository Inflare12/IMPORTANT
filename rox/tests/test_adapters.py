from pathlib import Path

from rox.adapters.bridge import BridgeResponse, JsonLineBridge
from rox.adapters.godot import GodotAdapter


def test_bridge_protocol_matches_godot_v2():
    assert JsonLineBridge.PROTOCOL_VERSION == 2


def test_godot_step_uses_bridge(monkeypatch, tmp_path: Path):
    (tmp_path / "project.godot").write_text("config_version=5", encoding="utf-8")
    adapter = GodotAdapter(tmp_path)

    def fake_request(method, params=None):
        assert method == "step"
        return BridgeResponse(True, {"tick": 42})

    monkeypatch.setattr(adapter.bridge, "request", fake_request)
    assert adapter.step() == {"tick": 42}


def test_godot_step_surfaces_bridge_error(monkeypatch, tmp_path: Path):
    (tmp_path / "project.godot").write_text("config_version=5", encoding="utf-8")
    adapter = GodotAdapter(tmp_path)
    monkeypatch.setattr(
        adapter.bridge,
        "request",
        lambda method, params=None: BridgeResponse(False, {}, "step rejected"),
    )

    try:
        adapter.step()
    except RuntimeError as exc:
        assert "step rejected" in str(exc)
    else:
        raise AssertionError("Expected bridge failure to be surfaced")
