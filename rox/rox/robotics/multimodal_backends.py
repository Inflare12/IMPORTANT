"""Optional offline adapters for camera detection, speech recognition, and TTS.

Install the relevant optional packages and provide model assets explicitly.
No model weights are downloaded or bundled by this module.
"""
from __future__ import annotations

import json
import time
from threading import Lock
from pathlib import Path
from typing import Any

from rox.robotics.multimodal import DetectedObject, PerceptionFrame, SpeechResult


class UltralyticsVisionBackend:
    def __init__(self, model_path: str | Path, *, confidence: float = 0.35) -> None:
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError("Install the optional 'ultralytics' package to use YOLO vision.") from exc
        self.model = YOLO(str(model_path))
        self.confidence = confidence

    def detect(self, frame: Any) -> PerceptionFrame:
        results = self.model.predict(frame, conf=self.confidence, verbose=False)
        if not results:
            height, width = frame.shape[:2]
            return PerceptionFrame(time.time(), "ultralytics", (), image_size=(int(width), int(height)))
        result = results[0]
        names = result.names
        objects: list[DetectedObject] = []
        if result.boxes is not None:
            for box in result.boxes:
                score = float(box.conf[0].item())
                class_id = int(box.cls[0].item())
                x1, y1, x2, y2 = (float(value) for value in box.xyxy[0].tolist())
                objects.append(DetectedObject(
                    label=str(names[class_id]),
                    confidence=score,
                    center_xy=((x1 + x2) / 2.0, (y1 + y2) / 2.0),
                    bbox_xyxy=(x1, y1, x2, y2),
                ))
        height, width = frame.shape[:2]
        return PerceptionFrame(time.time(), "ultralytics", tuple(objects), image_size=(int(width), int(height)))


class VoskSpeechRecognitionBackend:
    def __init__(self, model_path: str | Path, *, sample_rate: int = 16000) -> None:
        if sample_rate <= 0:
            raise ValueError("sample_rate must be positive")
        try:
            from vosk import Model
        except ImportError as exc:
            raise RuntimeError("Install the optional 'vosk' package to use offline speech recognition.") from exc
        model_dir = Path(model_path)
        if not model_dir.is_dir():
            raise FileNotFoundError(f"Vosk model directory not found: {model_dir}")
        self.model = Model(str(model_dir))
        self.sample_rate = sample_rate

    def transcribe(self, audio: bytes) -> SpeechResult:
        if not isinstance(audio, bytes) or not audio:
            raise ValueError("audio must be non-empty PCM bytes")
        from vosk import KaldiRecognizer
        recognizer = KaldiRecognizer(self.model, self.sample_rate)
        recognizer.AcceptWaveform(audio)
        payload = json.loads(recognizer.FinalResult())
        return SpeechResult(text=str(payload.get("text", "")).strip(), confidence=None)


class Pyttsx3SpeechOutputBackend:
    def __init__(self, *, rate: int = 175, volume: float = 1.0) -> None:
        try:
            import pyttsx3
        except ImportError as exc:
            raise RuntimeError("Install the optional 'pyttsx3' package to use local TTS.") from exc
        self.engine = pyttsx3.init()
        self.engine.setProperty("rate", rate)
        self.engine.setProperty("volume", max(0.0, min(1.0, volume)))
        self._lock = Lock()

    def speak(self, text: str) -> None:
        if not text.strip():
            raise ValueError("TTS text cannot be empty")
        with self._lock:
            self.engine.say(text)
            self.engine.runAndWait()
