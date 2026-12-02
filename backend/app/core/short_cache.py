"""A few-seconds cache for a read that several requests ask for at the same moment (a dashboard load makes four calls
that each rebuild the same list). Per key, thread-safe, and every caller gets its own copy.

`ENABLED` is the one switch tests flip: they change the data and read again at once, so they never see a cached answer.
"""

import copy
import threading
import time
from collections.abc import Callable, Hashable

ENABLED = True


class ShortCache[K: Hashable, V]:
    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self._items: dict[K, tuple[float, V]] = {}
        self._lock = threading.Lock()

    def get_or_load(self, key: K, load: Callable[[], V]) -> V:
        """The value loaded within `seconds` ago for `key`, else `load()` (stored). A copy, never the stored object."""
        if not ENABLED or self.seconds <= 0:
            return load()
        now = time.monotonic()
        with self._lock:
            hit = self._items.get(key)
            if hit is not None and now - hit[0] < self.seconds:
                return copy.deepcopy(hit[1])
        value = load()
        with self._lock:
            self._items[key] = (now, value)
        return copy.deepcopy(value)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
