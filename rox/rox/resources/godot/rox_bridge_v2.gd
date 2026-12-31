extends Node
## ROX Godot Bridge protocol v2 with safe scene primitives.
const PORT := 5127
var server := TCPServer.new()
var peers: Array[StreamPeerTCP] = []
var peer_buffers: Dictionary = {}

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
            peer_buffers.erase(peer)
            continue
        if peer.get_available_bytes() <= 0:
            continue
        var buffered: String = str(peer_buffers.get(peer, "")) + peer.get_utf8_string(peer.get_available_bytes())
        if buffered.length() > 1048576:
            peer_buffers.erase(peer)
            peer.disconnect_from_host()
            continue
        while true:
            var newline: int = buffered.find("\n")
            if newline < 0:
                break
            var raw: String = buffered.substr(0, newline)
            buffered = buffered.substr(newline + 1)
            if not raw.strip_edges().is_empty():
                _handle(peer, raw)
        peer_buffers[peer] = buffered

func _handle(peer: StreamPeerTCP, raw: String) -> void:
    var parsed = JSON.parse_string(raw)
    if typeof(parsed) != TYPE_DICTIONARY:
        _reply(peer, 0, false, {}, "Invalid JSON object")
        return
    if int(parsed.get("version", 0)) != 2:
        _reply(peer, parsed.get("id", 0), false, {}, "Unsupported protocol version")
        return
    var id = parsed.get("id", 0)
    var result = _dispatch(str(parsed.get("method", "")), parsed.get("params", {}))
    _reply(peer, id, not result.has("error"), result if not result.has("error") else {}, str(result.get("error", "")))

func _reply(peer: StreamPeerTCP, id, ok: bool, payload: Dictionary, error: String) -> void:
    peer.put_data((JSON.stringify({"version": 2, "id": id, "ok": ok, "payload": payload, "error": error}) + "\n").to_utf8_buffer())

func _dispatch(method: String, params: Dictionary) -> Dictionary:
    var root := get_tree().current_scene
    match method:
        "observe": return {"scene": _scene_snapshot(root), "state": _hook("state", {}), "metrics": _hook("metrics", {})}
        "scene.nodes": return {"scene": _scene_snapshot(root)}
        "scene.create_primitive": return _create_primitive(root, params)
        "state": return _hook("state", {"running": true, "scene": root.name if root else ""})
        "metrics": return _hook("metrics", {})
        "reset": return _call_hook(root, "_rox_reset", [])
        "step": return _call_hook(root, "_rox_step", [])
        "run_experiment": return _call_hook(root, "_rox_run_experiment", [params])
        "verify": return _call_hook(root, "_rox_verify", [params])
        "robot.command": return _call_hook(root, "_rox_command", [params])
        _: return {"error": "Unsupported bridge method: " + method}

func _create_primitive(root: Node, params: Dictionary) -> Dictionary:
    if root == null:
        return {"error": "No current scene is running."}
    var shape := str(params.get("shape", "box")).to_lower()
    if shape not in ["box", "sphere", "cylinder", "capsule"]:
        return {"error": "Unsupported primitive shape: " + shape}
    var node := MeshInstance3D.new()
    node.name = str(params.get("name", "ROX_" + shape))
    var mesh: PrimitiveMesh
    match shape:
        "box": mesh = BoxMesh.new()
        "sphere": mesh = SphereMesh.new()
        "cylinder": mesh = CylinderMesh.new()
        "capsule": mesh = CapsuleMesh.new()
    node.mesh = mesh
    var p = params.get("position", [0.0, 0.0, 0.0])
    var s = params.get("scale", [1.0, 1.0, 1.0])
    node.position = Vector3(float(p[0]), float(p[1]), float(p[2]))
    node.scale = Vector3(float(s[0]), float(s[1]), float(s[2]))
    var c = params.get("color", [0.35, 0.55, 0.95, 1.0])
    var material := StandardMaterial3D.new()
    material.albedo_color = Color(float(c[0]), float(c[1]), float(c[2]), float(c[3]))
    node.material_override = material
    root.add_child(node)
    return {"created": true, "name": node.name, "shape": shape, "position": [node.position.x, node.position.y, node.position.z]}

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
