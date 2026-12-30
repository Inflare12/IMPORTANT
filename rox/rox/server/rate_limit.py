from __future__ import annotations

import time
from collections import defaultdict
from typing import Dict, Tuple


class RateLimiter:
    """Simple in-memory rate limiter.

    For production deployment, consider using Redis or a similar
    distributed cache for rate limiting across multiple server instances.
    """

    def __init__(self):
        # Stores (timestamp, count) for each identifier
        self.requests: Dict[str, list[Tuple[float, int]]] = defaultdict(list)

    def check(self, identifier: str, limit: int, window_seconds: int = 60) -> bool:
        """Check if the identifier is within rate limits.

        Args:
            identifier: Unique identifier (IP address, user ID, API key, etc.)
            limit: Maximum number of requests allowed
            window_seconds: Time window in seconds

        Returns:
            True if within limits, False if rate limit exceeded
        """
        now = time.time()
        cutoff = now - window_seconds

        # Clean up old requests
        self.requests[identifier] = [
            (ts, count) for ts, count in self.requests[identifier] if ts > cutoff
        ]

        # Check if limit exceeded
        if len(self.requests[identifier]) >= limit:
            return False

        # Record this request
        self.requests[identifier].append((now, 1))
        return True

    def get_remaining(self, identifier: str, limit: int, window_seconds: int = 60) -> int:
        """Get remaining requests for an identifier."""
        now = time.time()
        cutoff = now - window_seconds

        # Clean up old requests
        self.requests[identifier] = [
            (ts, count) for ts, count in self.requests[identifier] if ts > cutoff
        ]

        return max(0, limit - len(self.requests[identifier]))

    def reset(self, identifier: str) -> None:
        """Reset rate limit for an identifier."""
        if identifier in self.requests:
            del self.requests[identifier]


# Global rate limiter instance
_global_limiter = RateLimiter()


def get_rate_limiter() -> RateLimiter:
    """Get the global rate limiter instance."""
    return _global_limiter


# Rate limit configurations
RATE_LIMITS = {
    "auth": {"limit": 10, "window": 60},  # 10 requests per minute for auth endpoints
    "default": {"limit": 100, "window": 60},  # 100 requests per minute default
    "strict": {"limit": 20, "window": 60},  # 20 requests per minute for sensitive operations
}
