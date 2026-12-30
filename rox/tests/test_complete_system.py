from pathlib import Path
import json
import socket
import threading

import pytest

from rox.adapters.bridge import JsonLineBridge
from rox.core.memory import MemoryItem, MemoryStore
from rox.core.requirements import RequirementService
from rox.core.security import ensure_relative, hash_password, verify_password
from rox.core.training import TrainingEngine
from rox.server.account import AccountService
from rox.server.store import AccountStore
from rox.server.usage import UsageLedger
from rox.server.entitlements import EntitlementService


def test_memory_persists_and_searches(tmp_path: Path):
    store = MemoryStore(tmp_path)
    store.add(MemoryItem(kind="decision", content="use PPO for arm control"))
    assert store.search("PPO")[0].content == "use PPO for arm control"


def test_requirement_engine_never_invents_measurements():
    result = RequirementService().verify(
        RequirementService.parse({"name": "safety", "requirements": [{"metric": "collision_rate", "operator": "<", "expected": 0.02}]}),
        {},
    )
    assert result["status"] == "FAILED"
    assert result["requirements"][0]["actual"] is None


def test_password_roundtrip():
    salt, digest = hash_password("a-very-strong-password")
    assert verify_password("a-very-strong-password", salt, digest)
    assert not verify_password("wrong-password", salt, digest)


def test_path_security(tmp_path: Path):
    with pytest.raises(PermissionError):
        ensure_relative(tmp_path, "../secret")
    with pytest.raises(PermissionError):
        ensure_relative(tmp_path, ".env")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".rox").mkdir()
    with pytest.raises(PermissionError):
        ensure_relative(tmp_path, ".git/config")
    with pytest.raises(PermissionError):
        ensure_relative(tmp_path, ".rox/state.json")


def test_training_rejects_shell(tmp_path: Path):
    engine = TrainingEngine(tmp_path)
    with pytest.raises(ValueError):
        engine.start(["python", "train.py", "&&", "whoami"])
    with pytest.raises(PermissionError):
        engine.start([str(tmp_path / "cmd.exe"), "whoami"])


def test_account_usage_and_entitlements(tmp_path: Path):
    store = AccountStore(tmp_path / "account.db")
    account = AccountService(store)
    token = account.register("user@example.com", "a-very-strong-password")
    with store.connect() as db:
        verification_token = db.execute(
            "SELECT email_verification_token FROM users WHERE email=?", ("user@example.com",)
        ).fetchone()[0]
    assert account.verify_email(verification_token)
    user = account.user_for_token(token)
    assert user
    ledger = UsageLedger(store)
    request = ledger.authorize(user, 10)
    ledger.record(user, request, "test-model", 1, 2, 0, 0, 10, {})
    assert ledger.balance(user) == 990
    assert EntitlementService(store).get(user)["plan"] == "free"


def test_bridge_rejects_wrong_protocol():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def serve():
        conn, _ = listener.accept()
        with conn:
            conn.recv(65536)
            conn.sendall((json.dumps({"version": 1, "ok": True, "payload": {}}) + "\\n").encode())
        listener.close()

    worker = threading.Thread(target=serve, daemon=True)
    worker.start()
    response = JsonLineBridge(port=port, timeout=1).request("health")
    worker.join(timeout=1)
    assert not response.ok
    assert response.error == "Bridge protocol version mismatch."
