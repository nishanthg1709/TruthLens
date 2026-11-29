"""Process-local request and analysis resource limits."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque


class AnalysisProtection:
    """Bounded process-local per-user rate limiting and analysis concurrency."""

    def __init__(
        self,
        *,
        requests: int,
        window_seconds: int,
        max_concurrent: int,
        max_tracked_users: int = 10_000,
    ) -> None:
        self.requests = requests
        self.window_seconds = window_seconds
        self.max_concurrent = max_concurrent
        self.max_tracked_users = max_tracked_users
        self._lock = threading.Lock()
        self._user_requests: OrderedDict[str, deque[float]] = OrderedDict()
        self._active_analyses = 0

    def consume_rate_limit(self, uid: str, now: float | None = None) -> tuple[bool, int]:
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        with self._lock:
            expired = [
                user_id
                for user_id, timestamps in self._user_requests.items()
                if not timestamps or timestamps[-1] <= cutoff
            ]
            for user_id in expired:
                del self._user_requests[user_id]

            timestamps = self._user_requests.get(uid)
            if timestamps is None:
                if len(self._user_requests) >= self.max_tracked_users:
                    return False, self.window_seconds
                timestamps = deque()
                self._user_requests[uid] = timestamps
            else:
                self._user_requests.move_to_end(uid)
                while timestamps and timestamps[0] <= cutoff:
                    timestamps.popleft()

            if len(timestamps) >= self.requests:
                retry_after = max(1, int(timestamps[0] + self.window_seconds - current + 0.999))
                return False, retry_after

            timestamps.append(current)
            return True, 0

    def try_acquire_analysis(self) -> bool:
        with self._lock:
            if self._active_analyses >= self.max_concurrent:
                return False
            self._active_analyses += 1
            return True

    def release_analysis(self) -> None:
        with self._lock:
            if self._active_analyses <= 0:
                raise RuntimeError("Analysis concurrency slot released without acquisition.")
            self._active_analyses -= 1

    @property
    def active_analyses(self) -> int:
        with self._lock:
            return self._active_analyses
