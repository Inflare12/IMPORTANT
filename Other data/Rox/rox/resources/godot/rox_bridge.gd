extends Node
## ROX Godot Bridge protocol v1.
## Projects opt into deterministic robotics hooks instead of exposing arbitrary code.
const PORT := 5127
var server := TCPServer.new()
var peers: Array[StreamPeerTCP] = []

func _ready() -> void:
    var port := int(ProjectSettings.get_setting("rox/bridge_port", PORT))
    if server.listen(port) != OK:
        push_error("ROX bridge could not listen on port %d" % port)

func _process(_delta: float) -> void:
    if server.is_connection_available():
        peers.append(server.take_connection())
    for peer in peers.duplicate():
        peer.poll()
        if peer.get_status() != StreamPeerTCP.STATUS_CONNECTED:
            peers.erase(peer)
            continue
        if peer.get_available_bytes() <= 0:
            continue
        var line := peer.get_utf8_string(peer.get_available_bytes())
        for raw in line.split("\n", false):
            if raw.strip_edges().is_empty():
                continue
            _handle(peer, raw)

func _handle(peer: StreamPeerTCP, raw: String) -> void:
    var parsed = JSON.parse_string(raw)
    if typeof(parsed) != TYPE_DICTIONARY:
        _reply(peer, 0, false, {}, "Invalid JSON object")
        return
    if int(parsed.get("version", 0)) != 1:
        _reply(peer, parsed.get("id", 0), false, {}, "Unsupported protocol version")
        return
    var id = parsed.get("id", 0)
    var method = str(parsed.get("method", ""))
    var params = parsed.get("params", {})
    var result = _dispatch(method, params)
    if result.has("error"):
        _reply(peer, id, false, {}, str(result.error))
    else:
        _reply(peer, id, true, result, "")

func _reply(peer: StreamPeerTCP, id, ok: bool, payload: Dictionary, error: String) -> void:
    peer.put_utf8_string(JSON.stringify({
        "version": 1, "id": id, "ok": ok, "payload": payload, "error": error
    }) + "\n")

func _dispatch(method: String, params: Dictionary) -> Dictionary:
    var root := get_tree().current_scene
    match method:
        "observe":
            return {"scene": _scene_snapshot(root), "state": _hook("state", {}), "metrics": _hook("metrics", {})}
        "state":
            return _hook("state", {"running": true, "scene": root.name if root else ""})
        "metrics":
            return _hook("metrics", {})
        "reset":
            return _call_hook(root, "_rox_reset", [])
        "step":
            return _call_hook(root, "_rox_step", [])
        "run_experiment":
            return _call_hook(root, "_rox_run_experiment", [params])
        "verify":
            return _call_hook(root, "_rox_verify", [params])
        "robot.command":
            return _call_hook(root, "_rox_command", [params])
        _:
            return {"error": "Unsupported bridge method: " + method}

func _hook(name: String, fallback: Dictionary) -> Dictionary:
    var root := get_tree().current_scene
    if root and root.has_method("_rox_" + name):
        var value = root.call("_rox_" + name)
        return value if typeof(value) == TYPE_DICTIONARY else fallback
    return fallback

func _call_hook(root: Node, method: String, args: Array) -> Dictionary:
    if root == null or not root.has_method(method):
        return {"error": "Project does not implement " + method}
    var value = root.callv(method, args)
    return value if typeof(value) == TYPE_DICTIONARY else {"result": value}

func _scene_snapshot(node: Node, depth := 0) -> Dictionary:
    if node == null or depth > 5:
        return {}
    var children := []
    for child in node.get_children():
        children.append(_scene_snapshot(child, depth + 1))
    return {"name": node.name, "type": node.get_class(), "children": children}
