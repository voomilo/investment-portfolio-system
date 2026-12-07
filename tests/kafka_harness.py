"""Integration driver using the real Kafka producer, three groups and real gRPC."""

import time
from importlib import import_module

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.events.kafka import EventConsumer, EventProducer, ensure_topics
from app.events.outbox import OutboxPublisher
from app.events.routing import PUBLISHERS


class KafkaHarness:
    def __init__(self, runtime):
        self.runtime = runtime
        ensure_topics(runtime.settings)
        self.producer = EventProducer(runtime.settings)
        with runtime.clients() as clients:
            self.consumers = [
                EventConsumer(runtime.settings, name, clients)
                for name in ("portfolio", "analytics", "notifications")
            ]
        self.publishers = [
            OutboxPublisher(name, runtime.engines[name], self.producer.send) for name in PUBLISHERS
        ]

    def pending(self):
        count = 0
        for name in PUBLISHERS:
            model = import_module(f"app.services.{name}.models").OutboxEvent
            with Session(self.runtime.engines[name]) as session:
                count += session.scalar(
                    select(func.count()).select_from(model).where(model.published_at.is_(None))
                )
        return count

    def drain(self):
        deadline = time.monotonic() + 20
        stable = 0
        with self.runtime.command_lock:
            while time.monotonic() < deadline:
                for publisher in self.publishers:
                    publisher.publish_once()
                for consumer in self.consumers:
                    consumer.poll_once(timeout_ms=50)
                complete = self.pending() == 0
                for worker in self.consumers:
                    consumer = worker.consumer
                    assigned = consumer.assignment()
                    if not assigned:
                        complete = False
                        continue
                    ends = consumer.end_offsets(assigned)
                    complete = complete and all(consumer.position(p) >= end for p, end in ends.items())
                stable = stable + 1 if complete else 0
                if stable >= 2:
                    return
            raise AssertionError("Kafka did not converge within 20 seconds")

    def close(self):
        for consumer in self.consumers:
            consumer.close()
        self.producer.close()
