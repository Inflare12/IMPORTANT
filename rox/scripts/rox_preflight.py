from __future__ import annotations

"""Preflight checks for the ROX interactive Godot simulation.

This checks local prerequisites without opening the simulator or claiming that
microphone, speaker, camera, or model inference has been proven end-to-end.
"""
import argparse
import importlib.util
import json
import shutil
import urllib.error
import urllib.request
from pathlib import Path


def check(name: str, ok: bool, detail: str) -> dict[str, object]:
    item = {"name": name, "ok": bool(ok), "detail": detail}
    print(f"[{'OK' if ok else 'MISSING'}] {name}: {detail}")
    return item


def ollama_check(url: str, model: str) -> tuple[bool, str]:
    request = urllib.request.Request(url.rstrip("/") + "/api/tags")
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            payload = json.loads(response.read().decode("utf-8"))
        names = {str(item.get("name", "")) for item in payload.get("models", [])}
        if model in names or any(name.split(":")[0] == model.split(":")[0] for name in names):
            return True, f"server reachable; model {model} is installed"
        return False, f"server reachable; model {model} is not installed"
    except (OSError, urllib.error.URLError, TimeoutError, ValueError) as exc:
        return False, f"server unavailable ({exc})"


def main() -> int:
    parser = argparse.ArgumentParser(description="Check ROX interactive simulation prerequisites.")
    parser.add_argument("--godot", required=True)
    parser.add_argument("--model", type=Path, default=Path(".rox/models/rox_reach_ppo.zip"))
    parser.add_argument("--vosk-model", type=Path)
    parser.add_argument("--vision-model", type=Path)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-model", default="qwen2.5:1.5b")
    parser.add_argument("--require-voice", action="store_true")
    parser.add_argument("--require-vision", action="store_true")
    parser.add_argument("--require-ollama", action="store_true")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    results: list[dict[str, object]] = []
    godot = Path(args.godot).expanduser()
    results.append(check("Godot executable", godot.is_file() if godot.is_absolute() else shutil.which(args.godot) is not None,
                         str(godot) if godot.is_absolute() else (shutil.which(args.godot) or args.godot)))
    results.append(check("Godot training project", (root / "Training/project.godot").is_file(),
                         str(root / "Training")))
    results.append(check("PPO model", args.model.is_file() or args.model.with_suffix(".zip").is_file(),
                         str(args.model.resolve())))
    results.append(check("Pillow", importlib.util.find_spec("PIL") is not None, "required to decode Godot PNG frames"))
    results.append(check("YOLO package", importlib.util.find_spec("ultralytics") is not None,
                         "install with: python -m pip install -e ".[vision]""))

    speech_packages = all(importlib.util.find_spec(name) is not None for name in ("vosk", "sounddevice", "pyttsx3"))
    vosk_ok = args.vosk_model is not None and args.vosk_model.is_dir()
    results.append(check("Voice dependencies", speech_packages, "vosk, sounddevice, pyttsx3"))
    results.append(check("Vosk model", bool(vosk_ok), str(args.vosk_model or "pass --vosk-model <folder>")))
    audio_ok, audio_detail = False, "sounddevice is not installed"
    if importlib.util.find_spec("sounddevice") is not None:
        try:
            import sounddevice as sd
            devices = sd.query_devices()
            default_input, default_output = sd.default.device
            input_ok = default_input is not None and int(default_input) >= 0
            output_ok = default_output is not None and int(default_output) >= 0
            audio_ok = bool(input_ok and output_ok)
            audio_detail = f"input={default_input}, output={default_output}, devices={len(devices)}"
        except Exception as exc:
            audio_detail = f"audio device query failed ({exc})"
    results.append(check("Default audio devices", audio_ok, audio_detail))

    vision_ok = args.vision_model is not None and args.vision_model.is_file()
    results.append(check("YOLO weights", bool(vision_ok), str(args.vision_model or "pass --vision-model <weights.pt>")))
    ollama_ok, ollama_detail = ollama_check(args.ollama_url, args.ollama_model)
    results.append(check("Ollama", ollama_ok, ollama_detail))

    required_failures = []
    for name, ok in (
        ("voice dependencies", speech_packages and bool(vosk_ok) and audio_ok),
        ("vision", bool(vision_ok) and importlib.util.find_spec("ultralytics") is not None),
        ("Ollama", ollama_ok),
    ):
        if getattr(args, "require_" + name.split()[0].lower(), False) and not ok:
            required_failures.append(name)

    base_ok = all(item["ok"] for item in results[:4])
    print("\nPreflight summary:")
    print(json.dumps({"ready_for_launch": base_ok and not required_failures,
                      "required_failures": required_failures, "checks": results}, indent=2))
    print("Note: this is a prerequisite check, not an end-to-end microphone, speech, vision, or movement test.")
    return 0 if base_ok and not required_failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
