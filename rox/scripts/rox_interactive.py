from __future__ import annotations

"""Interactive text/voice console for the ROX Godot training world.

This is a simulation-only interface. It can inspect the training scene, issue
simple base commands, run a saved PPO reach policy, and optionally detect
objects in a captured virtual-camera frame. It does not claim grasping or delivery.
"""
import argparse
import io
import json
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from threading import Event, Lock

import numpy as np

from rox.robotics.godot_env import GodotReachEnv
from rox.robotics.state_verification import motion_confirmed
from rox.robotics.multimodal import describe_perception
from rox.robotics.task_planner import parse_task
from rox.robotics.llm_task_planner import OllamaTaskPlanner, wait_for_ollama
from rox.robotics.scene_tools import GodotSceneTools
from rox.core.memory import MemoryItem, MemoryStore


class ROXInteractive:
    def __init__(self, env: GodotReachEnv, *, model=None, vision=None, ollama_url: str, ollama_model: str):
        self.env = env
        self.model = model
        self.vision = vision
        self.ollama_url = ollama_url.rstrip("/")
        self.ollama_model = ollama_model
        self.llm_planner = OllamaTaskPlanner(ollama_model, ollama_url)
        self.scene_tools = GodotSceneTools(env._request)
        self.memory = MemoryStore(Path(__file__).resolve().parents[1])
        self.observation, _ = env.reset()
        self.speaker = None
        self._ollama_start_attempted = False
        self._interrupt_requested = Event()
        self._command_active = Event()
        self._command_dequeued = Event()
        self._command_lock = Lock()
        self._cancel_dequeued = False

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
        saved_memories = [
            {"kind": item.kind, "content": item.content, "updated_at": item.updated_at}
            for item in self.memory.search(question, limit=5)
        ]
        prompt = (
            "You are ROX, a robot inside a Godot simulation. Answer clearly and briefly. "
            "Use only the supplied simulator state as current facts. Saved memories are historical "
            "user-approved notes, not proof of current physical state. Do not claim to see objects, "
            "move, pick up, or deliver anything unless the state proves it. "
            "If asked to perform an unsupported action, say it is not implemented.\n"
            f"Simulator state: {json.dumps(state, ensure_ascii=False)}\n"
            f"Relevant saved memories: {json.dumps(saved_memories, ensure_ascii=False)}\n"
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
            # The task planner may already have started Ollama. Check readiness
            # before spawning another server process.
            if wait_for_ollama(self.ollama_url, timeout_s=0.75):
                try:
                    with urllib.request.urlopen(request, timeout=20) as response:
                        result = json.loads(response.read().decode("utf-8"))
                    return str(result.get("message", {}).get("content", "")).strip() or None
                except (OSError, urllib.error.URLError, TimeoutError, ValueError):
                    return None
            if not self._ollama_start_attempted and shutil.which("ollama"):
                self._ollama_start_attempted = True
                try:
                    subprocess.Popen(
                        ["ollama", "serve"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    if not wait_for_ollama(self.ollama_url, timeout_s=15.0):
                        return None
                    with urllib.request.urlopen(request, timeout=20) as response:
                        result = json.loads(response.read().decode("utf-8"))
                    return str(result.get("message", {}).get("content", "")).strip() or None
                except (OSError, urllib.error.URLError, TimeoutError, ValueError):
                    return None
            return None

    def interrupt(self) -> None:
        """Request a cooperative stop; the active simulation loop applies zero action."""
        self._interrupt_requested.set()

    def advance(self, action: np.ndarray, seconds: float = 0.5) -> dict:
        steps = max(1, min(100, round(seconds * 20)))
        result = {}
        for _ in range(steps):
            if self._interrupt_requested.is_set():
                self._interrupt_requested.clear()
                zero_action = np.zeros(18, dtype=np.float32)
                self.observation, reward, terminated, truncated, info = self.env.step(zero_action)
                result = {"reward": reward, "terminated": terminated, "truncated": truncated,
                          "interrupted": True, **info}
                break
            self.observation, reward, terminated, truncated, info = self.env.step(action)
            result = {"reward": reward, "terminated": terminated, "truncated": truncated, **info}
            if terminated or truncated:
                break
        return result

    def _policy_observation(self) -> np.ndarray:
        """Build the policy input; 6-D policies receive camera detections only."""
        if self.model is None or tuple(getattr(self.model.observation_space, "shape", ())) != (6,):
            return self.observation
        if self.vision is None:
            raise RuntimeError("This is a visual PPO policy, but no --vision-model detector was loaded.")
        from PIL import Image
        frame = np.asarray(Image.open(io.BytesIO(self.env.capture_frame())).convert("RGB"))
        perception = self.vision.detect(frame)
        matches = [
            item for item in perception.objects
            if item.label.casefold() == "training_target" and item.bbox_xyxy is not None
        ]
        if not matches:
            return np.zeros(6, dtype=np.float32)
        item = max(matches, key=lambda detection: detection.confidence)
        width, height = perception.image_size or (frame.shape[1], frame.shape[0])
        x1, y1, x2, y2 = item.bbox_xyxy
        return np.array([
            np.clip(((x1 + x2) * 0.5 / width) * 2.0 - 1.0, -1.0, 1.0),
            np.clip(((y1 + y2) * 0.5 / height) * 2.0 - 1.0, -1.0, 1.0),
            np.clip((x2 - x1) / width, 0.0, 1.0),
            np.clip((y2 - y1) / height, 0.0, 1.0),
            np.clip(item.confidence, 0.0, 1.0),
            1.0,
        ], dtype=np.float32)

    def execute(self, text: str) -> None:
        command = " ".join(text.lower().strip().split())
        if not command:
            return
        state = self.state()
        if command in {"quit", "exit"}:
            raise EOFError
        if command.startswith("remember that "):
            fact = text.strip()[len("remember that "):].strip()
            if not fact:
                self.say("Tell me the fact after 'remember that'.")
                return
            self.memory.add(MemoryItem(kind="user_fact", content=fact, source="interactive"))
            self.say("Saved that to my local ROX memory.")
            return
        if command.startswith("what do you remember about "):
            query = text.strip()[len("what do you remember about "):].strip()
            matches = self.memory.search(query, limit=5)
            if not matches:
                self.say("I have no saved notes matching that.")
            else:
                self.say("Saved notes: " + " | ".join(item.content for item in matches))
            return
        if command in {"help", "what can you do"}:
            self.say(
                "I can report simulator state, inspect camera detections, move the base and three arms, "
                "navigate to explicit simulator coordinates (for example: navigate to x=1.0 z=-2.0), "
                "run short command sequences, and attempt the trained reach task. "
                "Grasping and delivery are not implemented; camera detection needs --vision-model."
            )
            return
        navigation_goal = parse_navigation_goal(command)
        if navigation_goal is not None:
            self.say(
                f"Starting a bounded simulator navigation mission to x={navigation_goal[0]:.2f}, "
                f"z={navigation_goal[1]:.2f} metres."
            )
            result = self.env.navigate_to(
                navigation_goal,
                cancel_event=self._interrupt_requested,
            )
            self._interrupt_requested.clear()
            status = result.get("status", "unknown")
            if status == "reached_goal":
                self.say(f"Navigation complete. Reached the requested simulator coordinates in {result.get('steps', 0)} steps.")
            elif status == "cancelled":
                self.say("Navigation cancelled. Base command stopped.")
            else:
                self.say(f"Navigation stopped safely: {status} after {result.get('steps', 0)} steps.")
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
        if command in {"stop", "halt", "freeze", "emergency stop", "cancel"}:
            self.interrupt()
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
                try:
                    policy_observation = self._policy_observation()
                    if policy_observation.shape == (6,) and policy_observation[5] < 0.5:
                        self.advance(np.zeros(18, dtype=np.float32), 0.1)
                        self.say("The target is not visible to my camera. I stopped the visual policy safely.")
                        return
                except Exception as exc:
                    self.advance(np.zeros(18, dtype=np.float32), 0.1)
                    self.say(f"Visual policy stopped safely because camera perception failed: {exc}")
                    return
                action, _ = self.model.predict(policy_observation, deterministic=True)
                result = self.advance(np.asarray(action, dtype=np.float32), 0.05)
                if result.get("terminated") or result.get("truncated") or result.get("interrupted"):
                    break
            if result.get("interrupted"):
                self.say("Reach task interrupted.")
            elif result.get("terminated"):
                self.say(f"Reach task completed. Final distance: {result.get('distance_m', 0):.3f} metres.")
            else:
                self.say(f"Reach task did not complete. Current distance: {result.get('distance_m', 0):.3f} metres.")
            return

        task = self.llm_planner.plan(text, context=state)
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
                    step_result = self.advance(np.asarray(step.action, dtype=np.float32), step.seconds)
                    if step_result.get("interrupted"):
                        self.say("Task interrupted. All remaining steps were cancelled.")
                        return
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

        answer = self.ask_local_model(text, state)
        if answer:
            self.say(answer)
        else:
            self.say(
                "I can answer questions about my current simulator status. For general conversation, "
                "start Ollama locally and make sure the selected model is installed."
            )


def extract_wake_command(text: str, wake_word: str | None = "rox") -> str | None:
    """Return the command only when the configured wake word prefixes the utterance."""
    normalized = " ".join(text.lower().strip().split())
    if not normalized:
        return None
    if wake_word is None:
        return normalized
    word = wake_word.strip().lower()
    if not word:
        raise ValueError("wake_word cannot be empty; use None to disable wake-word gating.")
    pattern = r"^(?:(?:hey|okay|ok)\s+)?" + re.escape(word) + r"\b[\s,:.!-]*(.*)$"
    match = re.match(pattern, normalized)
    return match.group(1).strip() if match else None


def is_voice_shutdown_command(command: str) -> bool:
    """Voice commands never terminate the session; shutdown remains a deliberate keyboard action."""
    return " ".join(command.lower().strip().split()) in {"quit", "exit", "shutdown"}


def recognition_confidence(payload: dict) -> float | None:
    """Return mean Vosk word confidence when the recognizer supplies it."""
    words = payload.get("result")
    if not isinstance(words, list):
        return None
    values = [
        float(item["conf"])
        for item in words
        if isinstance(item, dict)
        and isinstance(item.get("conf"), (int, float))
        and 0.0 <= float(item["conf"]) <= 1.0
    ]
    return sum(values) / len(values) if values else None


def pcm_rms(audio: bytes) -> float:
    """Measure 16-bit mono PCM energy for configurable voice-activity gating."""
    if not audio:
        return 0.0
    samples = np.frombuffer(audio, dtype=np.int16).astype(np.float32)
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(samples * samples)))


def parse_navigation_goal(text: str) -> tuple[float, float] | None:
    """Parse an explicit simulator coordinate goal; never guess named destinations."""
    normalized = " ".join(text.lower().strip().split())
    match = re.fullmatch(
        r"(?:navigate|go|move) to x\s*=?\s*(-?\d+(?:\.\d+)?)\s*(?:,\s*|\s+)z\s*=?\s*(-?\d+(?:\.\d+)?)",
        normalized,
    )
    if match is None:
        return None
    x_m, z_m = float(match.group(1)), float(match.group(2))
    if not np.isfinite(x_m) or not np.isfinite(z_m):
        return None
    return x_m, z_m


def voice_loop(
    agent: ROXInteractive,
    model_path: Path,
    *,
    wake_word: str | None = "rox",
    vad_threshold: float = 120.0,
    confidence_threshold: float = 0.35,
) -> None:
    if vad_threshold < 0 or not np.isfinite(vad_threshold):
        raise ValueError("VAD threshold must be finite and non-negative.")
    if not 0.0 <= confidence_threshold <= 1.0:
        raise ValueError("Confidence threshold must be between 0 and 1.")
    if wake_word is not None and not wake_word.strip():
        raise ValueError("Wake word cannot be empty.")
    try:
        import sounddevice as sd
        from vosk import KaldiRecognizer, Model
    except ImportError as exc:
        raise RuntimeError("Voice mode requires the speech extra.") from exc
    sample_rate = 16000
    recognizer = KaldiRecognizer(Model(str(model_path)), sample_rate)
    recognizer.SetWords(True)
    from queue import Empty, Full, Queue
    from threading import Thread

    wake_status = f"Say '{wake_word}' before each command." if wake_word else "Wake-word gating is disabled."
    agent.say(f"Voice control is ready. {wake_status} Say 'stop' at any time to interrupt.")
    pending: Queue[str | None] = Queue(maxsize=1)

    def command_worker() -> None:
        while True:
            phrase = pending.get()
            if phrase is None:
                return
            agent._command_dequeued.set()
            with agent._command_lock:
                if agent._cancel_dequeued:
                    agent._cancel_dequeued = False
                    agent._command_dequeued.clear()
                    continue
                agent._command_active.set()
                agent._command_dequeued.clear()
            try:
                agent.execute(phrase)
            except Exception as exc:
                agent.say(f"Command failed safely: {exc}")
            finally:
                with agent._command_lock:
                    agent._command_active.clear()
                    # A stop received during a non-motion operation must not
                    # leak into the next command after this one has finished.
                    agent._interrupt_requested.clear()

    worker = Thread(target=command_worker, name="rox-command-worker", daemon=True)
    worker.start()
    segment_has_voice = False
    try:
        with sd.RawInputStream(samplerate=sample_rate, blocksize=4000, dtype="int16", channels=1) as microphone:
            while True:
                data, overflowed = microphone.read(4000)
                if overflowed:
                    print("[Audio warning] Microphone buffer overflow; audio is being drained while ROX works.")
                pcm = bytes(data)
                if pcm_rms(pcm) >= vad_threshold:
                    segment_has_voice = True
                # Feed silence as well: Vosk needs it to detect utterance boundaries.
                if recognizer.AcceptWaveform(pcm):
                    payload = json.loads(recognizer.Result())
                    phrase = str(payload.get("text", "")).strip()
                    has_voice = segment_has_voice
                    segment_has_voice = False
                    if not phrase or not has_voice:
                        continue
                    print("You: " + phrase)
                    normalized = " ".join(phrase.lower().strip().split())
                    stop_phrases = {"stop", "halt", "freeze", "emergency stop", "cancel", "stop rox", "rox stop"}
                    if normalized in stop_phrases:
                        send_idle_stop = False
                        with agent._command_lock:
                            if agent._command_active.is_set():
                                agent.interrupt()
                            elif agent._command_dequeued.is_set():
                                agent._cancel_dequeued = True
                            else:
                                send_idle_stop = True
                        try:
                            pending.get_nowait()
                        except Empty:
                            pass
                        if send_idle_stop:
                            agent.advance(np.zeros(18, dtype=np.float32), 0.1)
                        print("[VOICE] Stop request processed; active motion received or was sent a zero-action command.")
                        continue
                    command = extract_wake_command(phrase, wake_word)
                    if command is None:
                        continue
                    confidence = recognition_confidence(payload)
                    if confidence is not None and confidence < confidence_threshold:
                        agent.say("I did not recognize that clearly. Please repeat the command.")
                        continue
                    if not command:
                        agent.say("I'm listening.")
                        continue
                    if is_voice_shutdown_command(command):
                        agent.say("I will keep the simulation running. Press Ctrl+C in the terminal to shut down ROX.")
                        continue
                    try:
                        pending.put_nowait(command)
                    except Full:
                        print("[ROX busy] One command is already queued; this utterance was not accepted.")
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
    parser.add_argument("--wake-word", default="rox", help="Wake word required before spoken commands.")
    parser.add_argument("--no-wake-word", dest="wake_word", action="store_const", const=None,
                        help="Accept every recognized utterance without wake-word gating.")
    parser.add_argument("--voice-vad-threshold", type=float, default=120.0,
                        help="Minimum 16-bit PCM RMS for speech activity (default: 120).")
    parser.add_argument("--voice-confidence-threshold", type=float, default=0.35,
                        help="Minimum mean Vosk word confidence when available (default: 0.35).")
    parser.add_argument("--ollama-model", default="qwen2.5:1.5b")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    args = parser.parse_args()
    if args.voice_vad_threshold < 0 or not np.isfinite(args.voice_vad_threshold):
        parser.error("--voice-vad-threshold must be finite and non-negative.")
    if not 0.0 <= args.voice_confidence_threshold <= 1.0:
        parser.error("--voice-confidence-threshold must be between 0 and 1.")
    startup_errors = validate_startup_args(args)
    if startup_errors:
        parser.error("Startup validation failed: " + "; ".join(startup_errors))

    # Initialize optional adapters before launching Godot, so missing packages
    # or invalid local model assets fail without leaving a simulator process.
    speaker = None
    if args.voice:
        try:
            import sounddevice  # noqa: F401
            import vosk  # noqa: F401
        except ImportError as exc:
            parser.error(f"Microphone recognition requires the speech extra: {exc}")
    if args.tts or args.voice:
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
    print("[READY] TTS speech output configured" if speaker is not None else "[OFF] Spoken replies (use --tts or --voice)")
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
            voice_loop(
                agent,
                args.vosk_model,
                wake_word=args.wake_word,
                vad_threshold=args.voice_vad_threshold,
                confidence_threshold=args.voice_confidence_threshold,
            )
        else:
            agent.say("Use --voice for hands-free microphone control.")
            while True:
                agent.execute(input("You: "))
    except (EOFError, KeyboardInterrupt):
        agent.say("Shutting down the simulation session.")
    finally:
        env.close()
        if speaker is not None:
            try:
                speaker.close()
            except Exception as exc:
                print(f"[TTS shutdown warning] {exc}")


if __name__ == "__main__":
    main()
