RoboArm AI Lab - Setup Notes

Created by setup.ps1:
- Godot project scaffold and articulated arm scene
- Official Godot RL Agents framework and Godot 4 plugin cloned from upstream
- Python venv with RL, Whisper STT, Piper TTS, FastAPI, WebSocket, and Ollama libraries
- Local Ollama Moondream vision model (downloaded if Ollama CLI is installed)
- brain_server.py exposes /health, /vision, /transcribe and /godot WebSocket endpoints

Prerequisites:
- Windows 10/11
- Git for Windows
- Python 3.10, 3.11, or 3.12
- Godot 4.x (recommended to add executable to PATH)
- Ollama (installer is attempted by setup)

Launch:
1. Open godot_arm/project.godot in Godot and press F6/F5 to test the starter arm.
2. Run START_BRAIN.bat to start local Python service.
3. Visit http://127.0.0.1:8000/ for service status.

Important:
This is setup/scaffolding, not a completed training environment. The cloned RL plugin is included, but the arm still needs a validated AIController/Sync observation-action-reward interface and an exported runnable environment for actual training. The voice/vision endpoints are installed but are not yet mapped to autonomous arm actions.
