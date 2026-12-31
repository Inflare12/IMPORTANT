from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from threading import RLock
from time import monotonic
from typing import Callable, TypeVar
from uuid import uuid4

T = TypeVar("T")


@dataclass(frozen=True)
class LeaseSnapshot:
    token: str
    owner: str
    expires_at: float


class ControlLeaseManager:
    """Single-owner, dead-man-style command lease using monotonic time."""

    def __init__(self, *, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._lock = RLock()
        self._lease: LeaseSnapshot | None = None
        self._last_clock: float | None = None

    def _now_locked(self) -> float:
        try:
            now = self._clock()
        except Exception as exc:
            self._lease = None
            raise RuntimeError("Control lease clock failed; lease cleared.") from exc
        if isinstance(now, bool) or not isinstance(now, (int, float)) or not isfinite(now):
            self._lease = None
            raise RuntimeError("Control lease clock returned an invalid value; lease cleared.")
        now = float(now)
        if self._last_clock is not None and now < self._last_clock:
            self._lease = None
            raise RuntimeError("Control lease clock moved backwards; lease cleared.")
        self._last_clock = now
        return now

    def acquire(self, owner: str, *, ttl_s: float = 0.35) -> LeaseSnapshot:
        self._validate(owner, ttl_s)
        with self._lock:
            now = self._now_locked()
            if self._lease is not None and now < self._lease.expires_at:
                raise PermissionError("Control is already leased to another session.")
            self._lease = LeaseSnapshot(uuid4().hex, owner, now + ttl_s)
            return self._lease

    def refresh(self, token: str, *, ttl_s: float = 0.35) -> LeaseSnapshot:
        self._validate("refresh", ttl_s)
        with self._lock:
            lease = self._lease
            now = self._now_locked()
            if lease is None or lease.token != token or now >= lease.expires_at:
                self._lease = None
                raise PermissionError("Control lease is missing, expired, or belongs to another session.")
            self._lease = LeaseSnapshot(lease.token, lease.owner, now + ttl_s)
            return self._lease

    def valid(self, token: str) -> bool:
        with self._lock:
            return self._valid_locked(token)

    def execute_if_valid(self, token: str, action: Callable[[], T]) -> T:
        """Hold the lease lock across validation and dispatch to close expiry races."""
        with self._lock:
            if not self._valid_locked(token):
                raise PermissionError("Control lease is missing, expired, or belongs to another session.")
            return action()

    def _valid_locked(self, token: str) -> bool:
        lease = self._lease
        if lease is None:
            return False
        if self._now_locked() >= lease.expires_at:
            self._lease = None
            return False
        return lease.token == token

    def release(self, token: str) -> bool:
        with self._lock:
            if self._lease is None or self._lease.token != token:
                return False
            self._lease = None
            return True

    def clear(self) -> None:
        with self._lock:
            self._lease = None

    def expire(self) -> bool:
        with self._lock:
            if self._lease is None:
                return False
            if self._now_locked() < self._lease.expires_at:
                return False
            self._lease = None
            return True

    @staticmethod
    def _validate(owner: str, ttl_s: float) -> None:
        if not isinstance(owner, str) or not owner.strip() or len(owner) > 64:
            raise ValueError("Lease owner must contain 1-64 characters.")
        if isinstance(ttl_s, bool) or not isinstance(ttl_s, (int, float)) or not isfinite(ttl_s) or ttl_s <= 0 or ttl_s > 2.0:
            raise ValueError("Lease duration must be greater than 0 and at most 2 seconds.")
