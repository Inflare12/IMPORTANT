import os

from rox.ai.local_loxy import LocalLoxyClient
from rox.core.loxy import Loxy


def test_local_loxy_defaults_to_qwen3():
    old_url = os.environ.pop("ROX_LOCAL_AI_URL", None)
    old_model = os.environ.pop("ROX_LOCAL_MODEL", None)
    old_loxy_url = os.environ.pop("ROX_LOXY_URL", None)
    old_loxy_model = os.environ.pop("ROX_LOXY_MODEL", None)
    try:
        client = LocalLoxyClient()
        assert client.base_url == "http://127.0.0.1:11434/v1"
        assert client.model == "qwen3:0.6b"
        assert client.configured
        assert "robotics and engineering brain" in Loxy.SYSTEM
        assert "Never claim to have used a tool" in client._system_prompt()
    finally:
        if old_url is not None:
            os.environ["ROX_LOCAL_AI_URL"] = old_url
        if old_model is not None:
            os.environ["ROX_LOCAL_MODEL"] = old_model
        if old_loxy_url is not None:
            os.environ["ROX_LOXY_URL"] = old_loxy_url
        if old_loxy_model is not None:
            os.environ["ROX_LOXY_MODEL"] = old_loxy_model


def test_deployed_loxy_model_overrides_qwen_default():
    old_model = os.environ.get("ROX_LOXY_MODEL")
    try:
        os.environ["ROX_LOXY_MODEL"] = "loxy:0.6b"
        client = LocalLoxyClient()
        assert client.model == "loxy:0.6b"
    finally:
        if old_model is None:
            os.environ.pop("ROX_LOXY_MODEL", None)
        else:
            os.environ["ROX_LOXY_MODEL"] = old_model
