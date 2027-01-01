extends Node

var socket := WebSocketPeer.new()
var connected := false
var last_response := {}

func _ready() -> void:
    var err := socket.connect_to_url("ws://127.0.0.1:8000/godot")
    if err != OK:
        push_warning("Brain server not available yet. Start START_BRAIN.bat and press Play again.")

func _process(_delta: float) -> void:
    socket.poll()
    var state := socket.get_ready_state()
    connected = state == WebSocketPeer.STATE_OPEN
    while socket.get_available_packet_count() > 0:
        var packet := socket.get_packet().get_string_from_utf8()
        var parsed = JSON.parse_string(packet)
        if parsed is Dictionary:
            last_response = parsed
            print("Python brain: ", parsed)

func send_status(observation: Dictionary) -> void:
    if connected:
        socket.send_text(JSON.stringify({"type":"status", "observation":observation}))

func ask_vision(image: Image, question: String = "Describe what the robot camera sees.") -> void:
    if not connected:
        push_warning("Python brain WebSocket is not connected.")
        return
    var bytes := image.save_png_to_buffer()
    socket.send_text(JSON.stringify({
        "type":"vision",
        "question":question,
        "image_base64":Marshalls.raw_to_base64(bytes)
    }))

func ping_brain() -> void:
    if connected:
        socket.send_text(JSON.stringify({"type":"ping"}))
