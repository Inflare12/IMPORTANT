from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import QObject, Signal


class CommandRunner(QObject):
    """Run blocking ROX agent work away from the Qt UI thread."""

    finished = Signal(object)
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rox-command")

    def run(self, fn, *args, **kwargs):
        future = self._executor.submit(fn, *args, **kwargs)

        def done(completed):
            try:
                self.finished.emit(completed.result())
            except Exception as exc:
                self.failed.emit(str(exc))

        future.add_done_callback(done)

    def close(self):
        self._executor.shutdown(wait=False, cancel_futures=True)
