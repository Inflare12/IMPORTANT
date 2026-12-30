from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from threading import RLock
from time import monotonic
from typing import Callable
from uuid import uuid4


@dataclass(frozen=True)
class LeaseSnapshot:
    token: str
    owner: str
    expires_at: float


class ControlLeaseManager:
    """Single-owner, dead-man-style command lease.

    A lease is local to this process and uses monotonic time. Refreshing an
    expired lease is forbidden: the operator must acquire a new lease.
    """

    def __init__(self, *, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._lock = RLock()
        self._lease: LeaseSnapshot | None = None

    def acquire(self, owner: str, *, ttl_s: float = 0.35) -> LeaseSnapshot:
        self._validate(owner, ttl_s)
        with self._lock:
            now = self._clock()
            if self._lease is not None and now < self._lease.expires_at:
                raise PermissionError("Control is already leased to another session.")
            self._lease = LeaseSnapshot(uuid4().hex, owner, now + ttl_s)
            return self._lease

    def refresh(self, token: str, *, ttl_s: float = 0.35) -> LeaseSnapshot:
        self._validate("refresh", ttl_s)
        with self._lock:
            lease = self._lease
            now = self._clock()
            if lease is None or lease.token != token or now >= lease.expires_at:
                self._lease = None
                raise PermissionError("Control lease is missing, expired, or belongs to another session.")
            self._lease = LeaseSnapshot(lease.token, lease.owner, now + ttl_s)
            return self._lease

    def valid(self, token: str) -> bool:
        with self._lock:
            lease = self._lease
            if lease is None:
                return False
            if self._clock() >= lease.expires_at:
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
            if self._lease is None or self._clock() < self._lease.expires_at:
                return False
            self._lease = None
            return True

    @staticmethod
    def _validate(owner: str, ttl_s: float) -> None:
        if not owner.strip() or len(owner) > 64:
            raise ValueError("Lease owner must contain 1-64 characters.")
        if isinstance(ttl_s, bool) or not isinstance(ttl_s, (int, float)) or not isfinite(ttl_s) or ttl_s <= 0 or ttl_s > 2.0:
            raise ValueError("Lease duration must be greater than 0 and at most 2 seconds.")
