import base64
from pathlib import Path

import cv2
import numpy as np
import pytest

from .collect_camera_dataset import capture_dataset


ok, encoded_png = cv2.imencode(".png", np.zeros((480, 640, 3), dtype=np.uint8))
assert ok
PNG = encoded_png.tobytes()


class FakeClient:
    def __init__(self):
        self.calls = []

    def request(self, op, **fields):
        self.calls.append((op, fields))
        camera = fields["camera"]
        return {
            "camera": camera,
            "width": 640,
            "height": 480,
            "png": base64.b64encode(PNG).decode("ascii"),
            "origin": [0.0, 1.0, 0.0],
            "basis": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
            "fov": 70.0,
            "timestamp_ms": 1234,
        }


def test_capture_saves_real_png_payload_and_metadata(tmp_path: Path):
    client = FakeClient()
    saved = capture_dataset(client, tmp_path, 2, 0, "episode_a",
                            ("top", "middle", "lower"))
    assert saved == 6
    assert len(client.calls) == 6
    for camera in ("top", "middle", "lower"):
        image = tmp_path / f"episode_a_000000_{camera}.png"
        assert image.read_bytes() == PNG
    rows = [line for line in (tmp_path / "frames.jsonl").read_text().splitlines()]
    assert len(rows) == 6
    assert all('"annotation_status": "unlabelled"' in row for row in rows)


def test_capture_refuses_to_overwrite_frames(tmp_path: Path):
    client = FakeClient()
    (tmp_path / "episode_a_000000_top.png").write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        capture_dataset(client, tmp_path, 1, 0, "episode_a", ("top",))


def test_capture_rejects_non_png_payload(tmp_path: Path):
    class InvalidClient(FakeClient):
        def request(self, op, **fields):
            result = super().request(op, **fields)
            result["png"] = base64.b64encode(b"not png").decode("ascii")
            return result

    with pytest.raises(ValueError, match="invalid PNG"):
        capture_dataset(InvalidClient(), tmp_path, 1, 0, "episode_a", ("top",))


def test_capture_requires_unique_episode_id(tmp_path: Path):
    with pytest.raises(ValueError, match="episode_id"):
        capture_dataset(FakeClient(), tmp_path, 1, 0, " ", ("top",))
