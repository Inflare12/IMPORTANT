from __future__ import annotations

import atexit
import ctypes
import os

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001
_ES_DISPLAY_REQUIRED = 0x00000002


def keep_awake() -> None:
    """Keep Windows from entering sleep/screensaver while ROX is running."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(
            _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED | _ES_DISPLAY_REQUIRED
        )
        atexit.register(allow_sleep)
    except Exception:
        # This is an optional Windows convenience; never prevent ROX startup.
        pass


def allow_sleep() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS)
    except Exception:
        pass
