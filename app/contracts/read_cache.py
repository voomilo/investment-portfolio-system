from typing import NamedTuple, Protocol


class CacheRead(NamedTuple):
    generation: str
    payload: str | None


class ReadCache(Protocol):
    def get(self, key: str) -> CacheRead: ...
    def put(self, key: str, generation: str, payload: str) -> None: ...
    def invalidate(self) -> None: ...
