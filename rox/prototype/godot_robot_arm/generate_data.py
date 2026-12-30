"""Create deterministic ROX robot metadata before launching Godot.

Run from this directory:
    python generate_data.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)

manifest = {
    "schema_version": "rox.robot.v1",
    "robot_id": "rox_4dof_demo_arm",
    "simulator": "godot",
    "godot_project": "project.godot",
    "scene": "main.tscn",
    "dof": 4,
    "joints": [
        {"name": "base", "type": "revolute", "axis": "Y", "min_deg": -180.0, "max_deg": 180.0},
        {"name": "shoulder", "type": "revolute", "axis": "Z", "min_deg": -90.0, "max_deg": 90.0},
        {"name": "elbow", "type": "revolute", "axis": "Z", "min_deg": -120.0, "max_deg": 120.0},
        {"name": "wrist", "type": "revolute", "axis": "Y", "min_deg": -180.0, "max_deg": 180.0},
    ],
    "end_effector": {"name": "parallel_gripper", "fingers": 2},
    "data_contract": {
        "state_format": "jsonl",
        "state_file": "robot_state.jsonl",
        "summary_file": "episode_summary.json",
        "sample_period_ms": 100,
        "required_fields": ["timestamp_ms", "event", "episode", "joints_deg", "end_effector_world"],
    },
}

(DATA / "robot_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(f"Created: {DATA / 'robot_manifest.json'}")
print("ROX robotics data contract is ready. Launch main.tscn in Godot next.")
