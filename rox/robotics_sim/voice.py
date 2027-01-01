"""Vosk microphone recognition and Piper speech, following the existing ROX voice stack."""
from __future__ import annotations

import io
import contextlib
import importlib.util
import json
from pathlib import Path
import queue
import sys
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
VOSK_MODEL = ROOT / "Other data/Roux/AI/models/vosk-model-small-en-us-0.15"
PIPER_MODEL = ROOT / "Other data/Roux/AI/voices/en_US-lessac-medium.onnx"


class Voice:
    def __init__(self, *, vosk_model=VOSK_MODEL, piper_model=PIPER_MODEL):
        self.vosk_path = Path(vosk_model)
        self.piper_path = Path(piper_model)
        self._recognition = None
        self._voice = None
        self._legacy = None

    def _existing_voice(self):
        if self._legacy is None:
            source = ROOT / "Other data/Roux/AI/voice.py"
            spec = importlib.util.spec_from_file_location("rox_existing_voice", source)
            module = importlib.util.module_from_spec(spec)
            with contextlib.redirect_stdout(sys.stderr):
                spec.loader.exec_module(module)
            self._legacy = module
        return self._legacy

    def recognizer(self):
        from vosk import Model, KaldiRecognizer
        if self._recognition is None:
            self._recognition = (self._existing_voice().model if self.vosk_path == VOSK_MODEL
                                 else Model(str(self.vosk_path)))
        return KaldiRecognizer(self._recognition, 16000)

    def listen(self, device=None):
        if device is None and self.vosk_path == VOSK_MODEL:
            with contextlib.redirect_stdout(sys.stderr):
                return self._existing_voice().listen()
        import sounddevice as sd
        recognizer = self.recognizer()
        chunks = queue.Queue(maxsize=64)

        def callback(data, frames, timing, status):
            if status:
                return
            try:
                chunks.put_nowait(bytes(data))
            except queue.Full:
                pass

        with sd.RawInputStream(samplerate=16000, blocksize=4000, dtype="int16",
                               channels=1, device=device, callback=callback):
            while True:
                data = chunks.get()
                if recognizer.AcceptWaveform(data):
                    text = json.loads(recognizer.Result()).get("text", "").strip()
                    if text:
                        return text

    def synthesize(self, text: str) -> bytes:
        from piper.voice import PiperVoice
        if self._voice is None:
            self._voice = PiperVoice.load(self.piper_path)
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            self._voice.synthesize_wav(text, wav)
        return output.getvalue()

    def speak(self, text: str):
        import winsound
        if text.strip():
            winsound.PlaySound(self.synthesize(text), winsound.SND_MEMORY)

    def interrupt(self):
        import winsound
        winsound.PlaySound(None, 0)

    def recognize_wav(self, wav_bytes: bytes) -> str:
        """Exercise the same recognizer with a mono PCM WAV for interface tests."""
        recognizer = self.recognizer()
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
            if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                raise ValueError("Expected mono 16-bit PCM.")
            rate = wav.getframerate()
            samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        if rate != 16000:
            samples = np.interp(np.arange(int(len(samples)*16000/rate))*rate/16000,
                                np.arange(len(samples)), samples).astype("<i2")
        recognizer.AcceptWaveform(samples.tobytes())
        return json.loads(recognizer.FinalResult()).get("text", "")
