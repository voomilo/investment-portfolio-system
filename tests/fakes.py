"""Explicit test double, never selected by the application configuration."""

from threading import RLock
from time import time

from app.common.jwt import SessionRecord

TEST_SECRET = "test-only-signing-key-with-at-least-32-characters"


class MemorySessionStore:
    def __init__(self):
        self.records = {}
        self.lock = RLock()

    def put(self, record: SessionRecord):
        with self.lock:
            self.records[record.jti] = record.model_copy(deep=True)

    def get(self, jti):
        with self.lock:
            record = self.records.get(jti)
            if record and record.expires_at > time():
                return record.model_copy(deep=True)
            self.records.pop(jti, None)
            return None

    def delete(self, *jtis):
        with self.lock:
            for jti in jtis:
                self.records.pop(jti, None)

    def close(self):
        pass


class TestEventHarness:
    __test__ = False
    """Deterministic unit-test driver; production transport is Kafka, never this harness.

    Uses real gRPC for every subscriber side effect. It replaces only broker scheduling.
    """

    def __init__(self, runtime):
        self.runtime = runtime
        self.handled = set()

    def drain(self):
        import logging
        from importlib import import_module

        from sqlalchemy import select
        from sqlalchemy.orm import Session

        from app.common.events import EventDTO
        from app.events.routing import PUBLISHERS, Envelope, EventRouter

        with self.runtime.command_lock, self.runtime.clients() as clients:
            router = EventRouter(clients)
            for _ in range(12):
                progress = False
                for name in PUBLISHERS:
                    model = import_module(f"app.services.{name}.models").OutboxEvent
                    with Session(self.runtime.engines[name]) as session:
                        events = [EventDTO.model_validate(e) for e in session.scalars(select(model))]
                    for event in events:
                        for subscriber in ("portfolio", "analytics", "notifications"):
                            key = (subscriber, event.event_id)
                            if key in self.handled:
                                continue
                            try:
                                router.handle(subscriber, Envelope(source=name, event=event))
                            except Exception:
                                logging.getLogger(__name__).exception("Test event retained for retry")
                            else:
                                self.handled.add(key)
                                progress = True
                if not progress:
                    break


class TestCoordinator:
    __test__ = False

    def __init__(self):
        self.lock = RLock()

    def __call__(self, portfolio_id):
        return self.lock
