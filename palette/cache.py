"""A small thread-safe LRU cache of prepared images.

Slider changes and downloads reuse the decoded image instead of re-uploading
it. Entries live only in memory; the front end re-uploads after a restart.
"""
from __future__ import annotations

import threading
from collections import OrderedDict

from .extract import Prepared


class PreparedCache:
    def __init__(self, capacity: int = 20):
        self.capacity = capacity
        self._items: OrderedDict[str, Prepared] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Prepared | None:
        with self._lock:
            item = self._items.get(key)
            if item is not None:
                self._items.move_to_end(key)
            return item

    def put(self, key: str, item: Prepared) -> None:
        with self._lock:
            self._items[key] = item
            self._items.move_to_end(key)
            while len(self._items) > self.capacity:
                self._items.popitem(last=False)
