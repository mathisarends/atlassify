from collections import OrderedDict
from time import monotonic
from weakref import WeakValueDictionary

import anyio


class Cache[K, V]:
    """Bound the working set and serialize only misses for the same key."""

    def __init__(self, ttl: float, limit: int = 1024) -> None:
        self._ttl = ttl
        self._limit = limit
        self._data: OrderedDict[K, tuple[float, V]] = OrderedDict()
        self._locks: WeakValueDictionary[K, anyio.Lock] = WeakValueDictionary()

    def lock(self, key: K) -> anyio.Lock:
        return self._locks.setdefault(key, anyio.Lock())

    def get(self, key: K) -> V | None:
        entry = self._data.get(key)
        if entry is not None:
            expires, value = entry
            if expires > monotonic():
                return value
            del self._data[key]
        return None

    def put(self, key: K, value: V) -> None:
        self._data[key] = (monotonic() + self._ttl, value)
        self._data.move_to_end(key)
        if len(self._data) > self._limit:
            self._data.popitem(last=False)

    def clear(self) -> None:
        self._data.clear()
