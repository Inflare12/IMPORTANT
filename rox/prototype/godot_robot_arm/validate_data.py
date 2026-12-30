from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

manifest = json.loads((DATA / "robot_manifest.json").read_text(encoding="utf-8"))
summary = json.loads((DATA / "episode_summary.json").read_text(encoding="utf-8"))
rows = []
for raw in (DATA / "robot_state.jsonl").read_text(encoding="utf-8").splitlines():
    if raw and not raw.startswith("#"):
        rows.append(json.loads(raw))

assert manifest["schema_version"] == "rox.robot.v1"
assert manifest["dof"] == 4
assert len(manifest["joints"]) == 4
assert summary["samples"] == len(rows), (summary["samples"], len(rows))
assert rows, "No robot samples were recorded. Run Godot and move the arm first."

names = [j["name"] for j in manifest["joints"]]
limits = {j["name"]: (j["min_deg"], j["max_deg"]) for j in manifest["joints"]}
previous_ts = -1
for row in rows:
    assert row["timestamp_ms"] >= previous_ts
    previous_ts = row["timestamp_ms"]
    assert list(row["joints_deg"].keys()) == names
    for name in names:
        value = float(row["joints_deg"][name])
        lo, hi = limits[name]
        assert lo <= value <= hi, (name, value, lo, hi)
    p = row["end_effector_world"]
    for axis in ("x", "y", "z"):
        assert isinstance(p[axis], (int, float))

print("ROX DATA VALIDATION: PASS")
print(f"robot={manifest['robot_id']} dof={manifest['dof']} samples={len(rows)}")
print(f"first_event={rows[0]['event']} last_event={rows[-1]['event']}")
