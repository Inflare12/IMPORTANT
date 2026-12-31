import sys
import types

import numpy as np
import pytest

from rox.robotics.multimodal_backends import (
    Pyttsx3SpeechOutputBackend,
    UltralyticsVisionBackend,
    VoskSpeechRecognitionBackend,
)


def test_yolo_backend_requires_existing_local_weights_and_never_downloads(tmp_path):
    with pytest.raises(FileNotFoundError, match="automatic downloads are disabled"):
        UltralyticsVisionBackend(tmp_path / "missing.pt")


def test_yolo_backend_validates_image_input_and_returns_grounded_detections(tmp_path, monkeypatch):
    weights = tmp_path / "model.pt"
    weights.write_bytes(b"test-placeholder")

    class Box:
        conf = np.asarray([0.91])
        cls = np.asarray([0])
        xyxy = np.asarray([[10.0, 20.0, 50.0, 80.0]])

    class Result:
        names = {0: "cup"}
        boxes = [Box()]

    class FakeYOLO:
        def __init__(self, path):
            assert path == str(weights.resolve())
        def predict(self, frame, *, conf, verbose):
            assert conf == pytest.approx(0.35)
            assert verbose is False
            return [Result()]

    monkeypatch.setitem(sys.modules, "ultralytics", types.SimpleNamespace(YOLO=FakeYOLO))
    backend = UltralyticsVisionBackend(weights)
    with pytest.raises(ValueError, match="non-empty image"):
        backend.detect(np.zeros((0, 20, 3), dtype=np.uint8))

    frame = backend.detect(np.zeros((100, 120, 3), dtype=np.uint8))
    assert frame.source == "ultralytics"
    assert frame.image_size == (120, 100)
    assert len(frame.objects) == 1
    assert frame.objects[0].label == "cup"
    assert frame.objects[0].confidence == pytest.approx(0.91)
    assert frame.objects[0].bbox_xyxy == (10.0, 20.0, 50.0, 80.0)


def test_optional_audio_backends_reject_invalid_configuration_before_loading_models(tmp_path):
    with pytest.raises(ValueError, match="sample_rate"):
        VoskSpeechRecognitionBackend(tmp_path, sample_rate=0)
    with pytest.raises(ValueError, match="TTS rate"):
        Pyttsx3SpeechOutputBackend(rate=0)
    with pytest.raises(ValueError, match="TTS volume"):
        Pyttsx3SpeechOutputBackend(volume=1.5)
