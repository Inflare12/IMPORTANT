extends Node
## Localhost-only, newline-delimited JSON bridge for the isolated ROX training project.
const PORT := 5127
var server := TCPServer.new()
var peers: Array[StreamPeerTCP] = []
var peer_buffers: Dictionary = {}

func _ready() -> void:
	var port := int(ProjectSettings.get_setting("rox/bridge_port", PORT))
	for argument in OS.get_cmdline_user_args():
		if argument.begins_with("--port="):
			port = int(argument.trim_prefix("--port="))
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
	var result: Dictionary = await _dispatch(str(parsed.get("method", "")), parsed.get("params", {}))
	_reply(peer, id, not result.has("error"), result if not result.has("error") else {}, str(result.get("error", "")))

func _reply(peer: StreamPeerTCP, id, ok: bool, payload: Dictionary, error: String) -> void:
	peer.put_data((JSON.stringify({"version": 2, "id": id, "ok": ok, "payload": payload, "error": error}) + "\n").to_utf8_buffer())

func _dispatch(method: String, params: Dictionary) -> Dictionary:
	var root := get_tree().current_scene
	if root == null:
		return {"error": "No active training scene."}
	match method:
		"observe": return {"scene": root.name, "state": _hook(root, "_rox_state"), "metrics": _hook(root, "_rox_metrics")}
		"scene.observe": return _hook(root, "_rox_scene_observation")
		"gripper.command": return _call_hook(root, "_rox_gripper", [params])
		"spatial_probe": return _hook(root, "_rox_spatial_probe")
		"lidar.scan": return _hook(root, "_rox_lidar_scan")
		"capture":
			# TCP requests can arrive between render frames. Wait for the renderer
			# instead of returning an empty texture or pretending a frame exists.
			for frame_index in range(3):
				await RenderingServer.frame_post_draw
				var frame := root.get_viewport().get_texture().get_image()
				if frame != null and not frame.is_empty():
					return {"png_base64": Marshalls.raw_to_base64(frame.save_png_to_buffer()), "width": frame.get_width(), "height": frame.get_height()}
			return {"error": "Viewport frame is unavailable after three rendered frames. Start the project with a GUI renderer."}
		"state": return _hook(root, "_rox_state")
		"metrics": return _hook(root, "_rox_metrics")
		"reset": return _call_hook(root, "_rox_reset", [params])
		"step": return _hook(root, "_rox_step")
		"robot.command": return _call_hook(root, "_rox_command", [params.get("params", params)])
		_: return {"error": "Unsupported bridge method: " + method}

func _hook(root: Node, method: String) -> Dictionary:
	if not root.has_method(method):
		return {"error": "Training scene does not implement " + method}
	var result = root.call(method)
	return result if typeof(result) == TYPE_DICTIONARY else {"result": result}

func _call_hook(root: Node, method: String, args: Array) -> Dictionary:
	if not root.has_method(method):
		return {"error": "Training scene does not implement " + method}
	var result = root.callv(method, args)
	return result if typeof(result) == TYPE_DICTIONARY else {"result": result}
