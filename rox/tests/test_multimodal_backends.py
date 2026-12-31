import sys
import types

import numpy as np
import pytest

from rox.robotics.multimodal import TaskCoordinator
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


def test_vosk_backend_preserves_lowest_word_confidence_for_task_gating(tmp_path, monkeypatch):
    model_dir = tmp_path / "vosk-model"
    model_dir.mkdir()
    state = {"words_enabled": False}

    class FakeModel:
        def __init__(self, path):
            assert path == str(model_dir)
    class FakeRecognizer:
        def __init__(self, model, sample_rate):
            assert sample_rate == 16000
        def SetWords(self, enabled):
            state["words_enabled"] = enabled
        def AcceptWaveform(self, audio):
            assert audio == b"pcm"
        def FinalResult(self):
            return '{"text":"bring bottle","result":[{"word":"bring","conf":0.94},{"word":"bottle","conf":0.62}]}'

    fake_vosk = types.SimpleNamespace(Model=FakeModel, KaldiRecognizer=FakeRecognizer)
    monkeypatch.setitem(sys.modules, "vosk", fake_vosk)
    backend = VoskSpeechRecognitionBackend(model_dir)
    speech = backend.transcribe(b"pcm")
    assert state["words_enabled"] is True
    assert speech.text == "bring bottle"
    assert speech.confidence == pytest.approx(0.62)
    request = TaskCoordinator(minimum_speech_confidence=0.8).from_speech(speech)
    assert request.task == "clarify"


def test_pyttsx3_engine_is_created_and_used_on_one_worker_thread(monkeypatch):
    import threading

    calls = []
    class FakeEngine:
        def setProperty(self, name, value):
            calls.append(("property", threading.get_ident(), name, value))
        def say(self, text):
            calls.append(("say", threading.get_ident(), text))
        def runAndWait(self):
            calls.append(("run", threading.get_ident()))

    fake_module = types.SimpleNamespace(init=lambda: (calls.append(("init", threading.get_ident())) or FakeEngine()))
    monkeypatch.setitem(sys.modules, "pyttsx3", fake_module)

    backend = Pyttsx3SpeechOutputBackend()
    try:
        backend.speak("ROX audio test")
    finally:
        backend.close()

    worker_ids = {item[1] for item in calls}
    assert len(worker_ids) == 1
    assert threading.get_ident() not in worker_ids
    assert [item[0] for item in calls] == ["init", "property", "property", "say", "run"]
