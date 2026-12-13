"""In-process controls for the single-worker local deployment."""

from collections import Counter, deque
from math import ceil
from threading import Lock
from time import monotonic


class Limiter:
    """Exact rolling window by authenticated owner, shared across keys and profiles."""

    def __init__(self, limit=240, clock=monotonic):
        if limit < 1:
            raise ValueError("The request limit must be positive.")
        self.limit = limit
        self.clock = clock
        self.windows = {}
        self.lock = Lock()
        self.next_sweep = 0

    def retry_after(self, owner):
        with self.lock:
            now = self.clock()
            if now >= self.next_sweep:
                self.windows = {
                    k: v for k, v in self.windows.items() if v[-1] > now - 60
                }
                self.next_sweep = now + 60
            times = self.windows.setdefault(owner, deque())
            while times and times[0] <= now - 60:
                times.popleft()
            if len(times) >= self.limit:
                return max(1, ceil(times[0] + 60 - now))
            times.append(now)
            return 0


class Metrics:
    """Use only bounded labels. No request paths, notebook IDs or user text."""

    def __init__(self):
        self.lock = Lock()
        self.counts = Counter()
        self.seconds = 0.0
        self.buckets = {x: 0 for x in (0.005, 0.025, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30)}
        self.backup_timestamp = 0
        self.backup_errors = 0

    def record(self, status, seconds):
        with self.lock:
            self.counts[status] += 1
            self.seconds += seconds
            for bound in self.buckets:
                self.buckets[bound] += seconds <= bound

    def backup(self, stamp):
        with self.lock:
            if stamp:
                self.backup_timestamp = stamp
            else:
                self.backup_errors += 1

    def render(self):
        with self.lock:
            prefix = "cortex_http_duration_seconds"
            count = sum(self.counts.values())
            lines = ["# TYPE cortex_http_requests_total counter"]
            for code, n in sorted(self.counts.items()):
                lines.append(f'cortex_http_requests_total{{status="{code}"}} {n}')
            lines.append(f"# TYPE {prefix} histogram")
            for bound, n in self.buckets.items():
                lines.append(f'{prefix}_bucket{{le="{bound}"}} {n}')
            lines.extend(
                [
                    f'{prefix}_bucket{{le="+Inf"}} {count}',
                    f"{prefix}_count {count}",
                    f"{prefix}_sum {self.seconds}",
                    f"cortex_sqlite_last_backup_timestamp_seconds {self.backup_timestamp}",
                    f"cortex_sqlite_backup_errors_total {self.backup_errors}",
                ]
            )
            return "\n".join(lines) + "\n"
