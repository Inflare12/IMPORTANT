from pathlib import Path


def test_app_dock_wiring_uses_qt_enum():
    source = (Path(__file__).parents[1] / "rox" / "app.py").read_text(encoding="utf-8")
    assert "workspace.DockWidgetArea" not in source
    assert "Qt.DockWidgetArea.RightDockWidgetArea" in source
