from __future__ import annotations

"""Interactive text/voice console for the ROX Godot training world.

This is a simulation-only interface. It can inspect the training scene, issue
simple base commands, run a saved PPO reach policy, and optionally detect
objects in a captured virtual-camera frame. It does not claim grasping or delivery.
"""
import argparse
import io
import json
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

from rox.robotics.godot_env import GodotReachEnv
from rox.robotics.state_verification import motion_confirmed
from rox.robotics.multimodal import describe_perception
from rox.robotics.task_planner import parse_task
from rox.robotics.llm_task_planner import OllamaTaskPlanner


class ROXInteractive:
    def __init__(self, env: GodotReachEnv, *, model=None, vision=None, ollama_url: str, ollama_model: str):
        self.env = env
        self.model = model
        self.vision = vision
        self.ollama_url = ollama_url.rstrip("/")
        self.ollama_model = ollama_model
        self.llm_planner = OllamaTaskPlanner(ollama_model, ollama_url)
        self.observation, _ = env.reset()
        self.speaker = None
        self._ollama_start_attempted = False

    def say(self, message: str) -> None:
        print(f"ROX: {message}")
        if self.speaker is not None:
            try:
                self.speaker.speak(message)
            except Exception as exc:
                print(f"[TTS warning] {exc}")

    def state(self) -> dict:
        return self.env._request("observe")

    def ask_local_model(self, question: str, state: dict) -> str | None:
        prompt = (
            "You are ROX, a robot inside a Godot simulation. Answer clearly and briefly. "
            "Use only the supplied simulator state as facts. Do not claim to see objects, "
            "move, pick up, or deliver anything unless the state proves it. "
            "If asked to perform an unsupported action, say it is not implemented.\n"
            f"Simulator state: {json.dumps(state, ensure_ascii=False)}\n"
            f"User: {question}"
        )
        payload = json.dumps({
            "model": self.ollama_model,
            "stream": False,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        request = urllib.request.Request(
            self.ollama_url + "/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                result = json.loads(response.read().decode("utf-8"))
            return str(result.get("message", {}).get("content", "")).strip() or None
        except (OSError, urllib.error.URLError, TimeoutError, ValueError):
            if not self._ollama_start_attempted and shutil.which("ollama"):
                self._ollama_start_attempted = True
                try:
                    subprocess.Popen(
                        ["ollama", "serve"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    time.sleep(2.0)
                    with urllib.request.urlopen(request, timeout=20) as response:
                        result = json.loads(response.read().decode("utf-8"))
                    return str(result.get("message", {}).get("content", "")).strip() or None
                except (OSError, urllib.error.URLError, TimeoutError, ValueError):
                    return None
            return None

    def advance(self, action: np.ndarray, seconds: float = 0.5) -> dict:
        steps = max(1, min(100, round(seconds * 20)))
        result = {}
        for _ in range(steps):
            self.observation, reward, terminated, truncated, info = self.env.step(action)
            result = {"reward": reward, "terminated": terminated, "truncated": truncated, **info}
            if terminated or truncated:
                break
        return result

    def execute(self, text: str) -> None:
        command = " ".join(text.lower().strip().split())
        if not command:
            return
        state = self.state()
        if command in {"quit", "exit"}:
            raise EOFError
        if command in {"help", "what can you do"}:
            self.say(
                "I can report my simulator state, move the base, rotate the turret, "
                "move the three arms, run short command sequences, and attempt the trained reach task. "
                "Grasping and delivery are not implemented; camera detection needs --vision-model."
            )
            return
        if command in {"status", "where are you", "what are you doing", "report"}:
            self.say(json.dumps(state, ensure_ascii=False))
            return
        if command in {"what objects can you see", "list visible objects", "what is in front of you"}:
            target = None
        elif command.startswith("is there a ") or command.startswith("do you see a ") or command.startswith("find a "):
            prefix = next(p for p in ("is there a ", "do you see a ", "find a ") if command.startswith(p))
            target = command[len(prefix):].strip(" .,!?:") or None
        else:
            target = None
        if command in {"what objects can you see", "list visible objects", "what is in front of you"} or command.startswith(("is there a ", "do you see a ", "find a ")):
            if self.vision is None:
                self.say("Object detection is not configured. Start with --vision-model and a compatible YOLO weights file.")
                return
            if not target and command.startswith(("is there a ", "do you see a ", "find a ")):
                self.say("Tell me the object name to check.")
                return
            try:
                from PIL import Image
                frame = np.asarray(Image.open(io.BytesIO(self.env.capture_frame())).convert("RGB"))
                perception = self.vision.detect(frame)
                self.say(describe_perception(perception, target=target))
            except Exception as exc:
                self.say(f"Camera perception failed: {exc}")
            return

        if command in {"what do you see", "look around", "describe the scene"}:
            if self.vision is None:
                self.say("My virtual camera is present, but object detection is not configured. Start me with --vision-model and a compatible YOLO weights file.")
                return
            try:
                from PIL import Image
                frame = np.asarray(Image.open(io.BytesIO(self.env.capture_frame())).convert("RGB"))
                detected = self.vision.detect(frame)
                labels = [f"{item.label} ({item.confidence:.0%})" for item in detected.objects]
                self.say("I can detect: " + (", ".join(labels) if labels else "no objects above the confidence threshold."))
            except Exception as exc:
                self.say(f"Camera perception failed: {exc}")
            return
        if command in {"stop", "halt", "freeze"}:
            self.advance(np.zeros(18, dtype=np.float32), 0.1)
            self.say("Stopped.")
            return
        if command in {"reach target", "reach the target", "touch target", "complete reach task"}:
            if self.model is None:
                self.say("I need a saved PPO reach model first. Train ROX and pass its model path.")
                return
            self.say("Starting the trained reach-target policy.")
            deadline = time.monotonic() + 60.0
            result = {}
            while time.monotonic() < deadline:
                action, _ = self.model.predict(self.observation, deterministic=True)
                result = self.advance(np.asarray(action, dtype=np.float32), 0.05)
                if result.get("terminated") or result.get("truncated"):
                    break
            if result.get("terminated"):
                self.say(f"Reach task completed. Final distance: {result.get('distance_m', 0):.3f} metres.")
            else:
                self.say(f"Reach task did not complete. Current distance: {result.get('distance_m', 0):.3f} metres.")
            return

        task = self.llm_planner.plan(text)
        planner_source = "local LLM planner"
        if task is None:
            # Deterministic grammar is a limited offline fallback, not the primary interpreter.
            task = parse_task(command)
            planner_source = "offline fallback parser"
        if task is not None:
            executed = []
            verified = []
            try:
                for step in task.steps:
                    before = self.state().get("state", {})
                    self.advance(np.asarray(step.action, dtype=np.float32), step.seconds)
                    after = self.state().get("state", {})
                    executed.append(step.phrase)
                    changed = motion_confirmed(before, after, step.action)
                    verified.append(changed)
                    if not changed:
                        raise RuntimeError(f"Simulator state did not confirm: {step.phrase}")
            except Exception as exc:
                try:
                    self.advance(np.zeros(18, dtype=np.float32), 0.1)
                except Exception:
                    pass
                self.say(f"Stopped after {len(executed)} step(s). State verification failed: {exc}")
                return
            latest = self.state().get("state", {})
            self.say(
                "Simulator confirmed state changes for " + str(len(verified)) + " command(s): "
                + "; then ".join(executed)
                + ". Base position: " + str(latest.get("base_position", "unavailable"))
                + ". This verifies movement only, not object pickup or delivery."
            )
            return

        if any(word in command for word in ("pick up", "grab", "deliver", "carry", "find", "look for")):
            self.say("That task needs working object perception and grasp/navigation systems. Those are not connected to this simulator yet.")
            return

        answer = self.ask_local_model(text, state)
        if answer:
            self.say(answer)
        else:
            self.say(
                "I can answer questions about my current simulator status. For general conversation, "
                "start Ollama locally and make sure the selected model is installed."
            )


def voice_loop(agent: ROXInteractive, model_path: Path) -> None:
    try:
        import sounddevice as sd
        from vosk import KaldiRecognizer, Model
    except ImportError as exc:
        raise RuntimeError("Voice mode requires the speech extra.") from exc
    sample_rate = 16000
    recognizer = KaldiRecognizer(Model(str(model_path)), sample_rate)
    from queue import Empty, Full, Queue
    from threading import Thread

    agent.say("Voice control is ready. Speak naturally. Say shut down ROX to exit.")
    pending: Queue[str | None] = Queue(maxsize=1)

    def command_worker() -> None:
        while True:
            phrase = pending.get()
            if phrase is None:
                return
            try:
                agent.execute(phrase)
            except Exception as exc:
                agent.say(f"Command failed safely: {exc}")

    worker = Thread(target=command_worker, name="rox-command-worker", daemon=True)
    worker.start()
    try:
        with sd.RawInputStream(samplerate=sample_rate, blocksize=4000, dtype="int16", channels=1) as microphone:
            while True:
                data, overflowed = microphone.read(4000)
                if overflowed:
                    print("[Audio warning] Microphone buffer overflow; audio is being drained while ROX works.")
                if recognizer.AcceptWaveform(bytes(data)):
                    phrase = str(json.loads(recognizer.Result()).get("text", "")).strip()
                    if phrase:
                        print("You: " + phrase)
                        if phrase in {"shut down rox", "close rox", "exit rox", "quit"}:
                            break
                        try:
                            pending.put_nowait(phrase)
                        except Full:
                            print("[ROX busy] Current task and one queued command are already being processed.")
    finally:
        try:
            pending.get_nowait()
        except Empty:
            pass
        pending.put_nowait(None)
        worker.join()



def validate_startup_args(args: argparse.Namespace) -> list[str]:
    """Validate local assets before starting the Godot process."""
    errors: list[str] = []
    godot = Path(args.godot).expanduser()
    if not godot.is_file():
        errors.append(f"Godot executable not found: {godot}")
    if not args.no_ppo and not args.model.is_file():
        errors.append(f"PPO model not found: {args.model}")
    if args.voice:
        if args.vosk_model is None:
            errors.append("--voice requires --vosk-model")
        elif not args.vosk_model.is_dir():
            errors.append(f"Vosk model directory not found: {args.vosk_model}")
    if args.vision_model is not None and not args.vision_model.is_file():
        errors.append(f"YOLO weights not found: {args.vision_model}")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Talk to ROX and command its Godot simulation.")
    parser.add_argument("--godot", required=True, help="Full path to Godot 4.6 executable.")
    parser.add_argument("--port", type=int, default=0, help="Bridge port; 0 selects a free port.")
    parser.add_argument("--model", type=Path, default=Path(".rox/models/rox_reach_ppo.zip"))
    parser.add_argument("--vision-model", type=Path, default=None, help="YOLO weights file for virtual-camera object detection.")
    parser.add_argument("--no-ppo", action="store_true", help="Do not load a trained reach policy.")
    parser.add_argument("--tts", action="store_true", help="Enable local spoken replies (pyttsx3).")
    parser.add_argument("--voice", action="store_true", help="Use continuous microphone input without typing.")
    parser.add_argument("--vosk-model", type=Path, default=None, help="Path to an unpacked Vosk model.")
    parser.add_argument("--ollama-model", default="qwen2.5:1.5b")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    args = parser.parse_args()
    startup_errors = validate_startup_args(args)
    if startup_errors:
        parser.error("Startup validation failed: " + "; ".join(startup_errors))

    # Initialize optional adapters before launching Godot, so missing packages
    # or invalid local model assets fail without leaving a simulator process.
    speaker = None
    if args.tts or args.voice:
        try:
            import sounddevice  # noqa: F401
            import vosk  # noqa: F401
        except ImportError as exc:
            parser.error(f"Voice mode requires the speech extra: {exc}")
    if args.tts:
        from rox.robotics.multimodal_backends import Pyttsx3SpeechOutputBackend
        try:
            speaker = Pyttsx3SpeechOutputBackend()
        except Exception as exc:
            parser.error(f"Could not initialize speech output: {exc}")
    vision = None
    if args.vision_model is not None:
        from rox.robotics.multimodal_backends import UltralyticsVisionBackend
        try:
            vision = UltralyticsVisionBackend(args.vision_model)
        except Exception as exc:
            parser.error(f"Could not initialize camera detector: {exc}")

    port = args.port
    if port == 0:
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = int(probe.getsockname()[1])

    model = None
    if not args.no_ppo:
        from stable_baselines3 import PPO
        try:
            model = PPO.load(str(args.model))
        except Exception as exc:
            parser.error(f"Could not load PPO model {args.model}: {exc}")
        print("[READY] PPO reach policy loaded")
    print("[READY] Godot executable and training project validated")
    print("[READY] Vosk speech recognition configured" if args.voice else "[OFF] Microphone control (use --voice)")
    print("[READY] TTS speech output configured" if speaker is not None else "[OFF] Spoken replies (use --tts)")
    print("[READY] YOLO camera detector configured" if vision is not None else "[OFF] Object detection (requires --vision-model and compatible weights)")
    env = GodotReachEnv(
        Path(__file__).resolve().parents[1] / "Training",
        godot_binary=args.godot,
        port=port,
        render_mode="human",
    )
    agent = ROXInteractive(env, model=model, vision=vision, ollama_url=args.ollama_url, ollama_model=args.ollama_model)
    agent.speaker = speaker
    print(f"[READY] Godot bridge connected on 127.0.0.1:{port}")
    try:
        if args.voice:
            if args.vosk_model is None:
                parser.error("--voice requires --vosk-model")
            voice_loop(agent, args.vosk_model)
        else:
            agent.say("Use --voice for hands-free microphone control.")
            while True:
                agent.execute(input("You: "))
    except (EOFError, KeyboardInterrupt):
        agent.say("Shutting down the simulation session.")
    finally:
        env.close()


if __name__ == "__main__":
    main()
