"""Failed-login limiter for the admin password form.

At most 5 failed attempts from one visitor, and 20 failed attempts overall,
in a 15-minute window. The counts live in memory and reset if the process
restarts. A limited request should be answered with HTTP 429 and no password
check.
"""
from __future__ import annotations

import time

WINDOW_S = 15 * 60
MAX_FAILS = 5
MAX_FAILS_ALL = 20


class LoginLimiter:
    def __init__(self, window_s=WINDOW_S, max_fails=MAX_FAILS, max_fails_all=MAX_FAILS_ALL, clock=time.time):
        self.window_s = window_s
        self.max_fails = max_fails
        self.max_fails_all = max_fails_all
        self._clock = clock
        self._fails: dict[str, list[float]] = {}

    def _prune(self, now):
        for k in list(self._fails):
            self._fails[k] = [t for t in self._fails[k] if now - t < self.window_s]
            if not self._fails[k]:
                self._fails.pop(k)

    def limited(self, key: str) -> bool:
        now = self._clock()
        self._prune(now)
        return len(self._fails.get(key, [])) >= self.max_fails or sum(map(len, self._fails.values())) >= self.max_fails_all

    def record_failure(self, key: str) -> None:
        now = self._clock()
        self._prune(now)
        self._fails.setdefault(key, []).append(now)

    def clear(self) -> None:
        self._fails.clear()
