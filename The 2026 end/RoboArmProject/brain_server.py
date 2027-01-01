import base64, json, os, sys
from pathlib import Path
import ollama
from faster_whisper import WhisperModel
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
import uvicorn

app = FastAPI(title="RoboArm local brain")
MODEL = os.getenv("OLLAMA_VISION_MODEL", "moondream")
whisper = None

@app.on_event("startup")
def load_speech_model():
    global whisper
    print("Loading Whisper tiny model (first run downloads model weights)...")
    whisper = WhisperModel("tiny", device="cpu", compute_type="int8")

@app.get("/")
def health():
    return {"status":"ready", "vision_model":MODEL, "speech_to_text":"whisper tiny"}

@app.post("/vision")
def vision(payload: dict):
    # Send {"image_base64":"...","question":"Describe the scene"} from your client.
    image = payload.get("image_base64","")
    question = payload.get("question","Describe what the robot camera sees.")
    if not image:
        return {"error":"image_base64 is required"}
    result = ollama.chat(model=MODEL, messages=[{
        "role":"user", "content":question, "images":[image]
    }])
    return {"answer":result["message"]["content"]}

@app.post("/transcribe")
def transcribe(payload: dict):
    # Provide a path to a WAV/audio file accessible on this computer.
    path = payload.get("audio_path")
    if not path or not Path(path).exists():
        return {"error":"audio_path must point to an existing audio file"}
    segments, info = whisper.transcribe(path, beam_size=1)
    return {"text":" ".join(s.text for s in segments), "language":info.language}

@app.websocket("/godot")
async def godot_bridge(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            msg = await ws.receive_text()
            data = json.loads(msg)
            # Basic request/response bridge; command interpretation is deliberately safe.
            if data.get("type") == "ping":
                await ws.send_text(json.dumps({"type":"pong"}))
            elif data.get("type") == "status":
                await ws.send_text(json.dumps({"type":"status_ack","received":data.get("observation",{})}))
            elif data.get("type") == "vision":
                image = data.get("image_base64","")
                answer = ollama.chat(model=MODEL, messages=[{
                    "role":"user","content":data.get("question","Describe this camera view."),
                    "images":[image]
                }])["message"]["content"]
                await ws.send_text(json.dumps({"type":"vision_result","answer":answer}))
            else:
                await ws.send_text(json.dumps({"type":"message","text":"Bridge ready. Use ping, status, or vision requests."}))
    except WebSocketDisconnect:
        pass

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
