"""Real Kafka producer and independent durable consumer groups, with explicit offsets."""

import json
import logging
import random
import time

from kafka import KafkaAdminClient, KafkaConsumer, KafkaProducer
from kafka.admin import NewTopic
from kafka.errors import TopicAlreadyExistsError
from kafka.structs import OffsetAndMetadata
from pydantic import ValidationError

from app.common.errors import DomainValidationError, NotFoundError
from app.common.observability import execution_context
from app.events.routing import Envelope, EventRouter

logger = logging.getLogger(__name__)


def ensure_topics(settings):
    admin = KafkaAdminClient(bootstrap_servers=settings.kafka_bootstrap_servers, request_timeout_ms=10000)
    try:
        for topic in (settings.kafka_topic, settings.kafka_topic + ".dead"):
            try:
                admin.create_topics([NewTopic(topic, num_partitions=3, replication_factor=1)])
            except TopicAlreadyExistsError:
                pass
    finally:
        admin.close()


class EventProducer:
    def __init__(self, settings):
        self.topic = settings.kafka_topic
        self.producer = KafkaProducer(
            bootstrap_servers=settings.kafka_bootstrap_servers,
            acks="all",
            retries=3,
            max_in_flight_requests_per_connection=1,
            request_timeout_ms=10000,
            max_block_ms=10000,
            value_serializer=lambda value: json.dumps(value, ensure_ascii=False).encode("utf-8"),
            key_serializer=lambda value: str(value).encode("utf-8"),
        )

    def send(self, envelope):
        key = envelope.event.payload.get("portfolio_id", envelope.event.aggregate_id)
        started = time.monotonic()
        self.producer.send(self.topic, key=key, value=envelope.model_dump(mode="json")).get(timeout=15)
        logger.info(
            "kafka.published",
            extra={
                "event_id": str(envelope.event.event_id),
                "event_type": envelope.event.event_type,
                "source": envelope.source,
                "duration_ms": round((time.monotonic() - started) * 1000, 2),
            },
        )

    def dead_letter(self, message, error):
        self.producer.send(
            self.topic + ".dead",
            key=f"{message.partition}:{message.offset}",
            value={
                "topic": message.topic,
                "partition": message.partition,
                "offset": message.offset,
                "reason": type(error).__name__,
                "raw": message.value.decode("utf-8", errors="replace"),
            },
        ).get(timeout=15)

    def close(self, timeout=10):
        self.producer.close(timeout=timeout)


class EventConsumer:
    def __init__(self, settings, subscriber, clients):
        self.settings = settings
        self.retry_at = {}
        self.failures = {}
        self.subscriber = subscriber
        self.router = EventRouter(clients)
        self.consumer = KafkaConsumer(
            settings.kafka_topic,
            bootstrap_servers=settings.kafka_bootstrap_servers,
            group_id=settings.kafka_group_prefix + "-" + subscriber,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
            max_poll_records=20,
            max_poll_interval_ms=300000,
            request_timeout_ms=30000,
            session_timeout_ms=10000,
            heartbeat_interval_ms=3000,
        )
        self.producer = EventProducer(settings)

    def poll_once(self, timeout_ms=1000):
        # Paused partitions retain their failed offset, while other partitions keep progressing.
        assigned = self.consumer.assignment()
        for partition, when in list(self.retry_at.items()):
            if partition not in assigned:
                del self.retry_at[partition]
                continue
            if time.monotonic() >= when:
                self.consumer.resume(partition)
                del self.retry_at[partition]
        count = 0
        for partition, messages in self.consumer.poll(timeout_ms=timeout_ms).items():
            for message in messages:
                fields = {
                    "subscriber": self.subscriber,
                    "partition": message.partition,
                    "offset": message.offset,
                }
                envelope = None
                try:
                    envelope = Envelope.model_validate_json(message.value)
                    correlation = envelope.event.correlation_id or envelope.event.event_id.hex
                    with execution_context(correlation):
                        fields.update(
                            event_id=str(envelope.event.event_id),
                            event_type=envelope.event.event_type,
                            source=envelope.source,
                        )
                        started = time.monotonic()
                        logger.info("kafka.consume.start", extra=fields)
                        self.router.handle(self.subscriber, envelope)
                        logger.info(
                            "kafka.consume.success",
                            extra={**fields, "duration_ms": round((time.monotonic() - started) * 1000, 2)},
                        )
                except (ValidationError, UnicodeDecodeError, DomainValidationError, NotFoundError) as error:
                    with execution_context(
                        envelope.event.correlation_id or envelope.event.event_id.hex if envelope else None
                    ):
                        self.producer.dead_letter(message, error)
                        logger.error("kafka.dead_letter", extra={**fields, "code": type(error).__name__})
                except Exception:
                    key = (partition, message.offset)
                    attempt = self.failures.get(key, 0) + 1
                    self.failures[key] = attempt
                    delay = min(
                        self.settings.kafka_retry_max_seconds,
                        self.settings.kafka_retry_initial_seconds * 2 ** min(attempt - 1, 20),
                    ) * random.uniform(0.5, 1)
                    with execution_context(
                        envelope.event.correlation_id or envelope.event.event_id.hex if envelope else None
                    ):
                        logger.exception(
                            "kafka.consume.retry",
                            extra={**fields, "attempt": attempt, "delay_ms": round(delay * 1000, 2)},
                        )
                    self.consumer.seek(partition, message.offset)
                    self.consumer.pause(partition)
                    self.retry_at[partition] = time.monotonic() + delay
                    break
                with execution_context(
                    envelope.event.correlation_id or envelope.event.event_id.hex if envelope else None
                ):
                    try:
                        self.consumer.commit({partition: OffsetAndMetadata(message.offset + 1, "", -1)})
                    except Exception:
                        logger.exception("kafka.offset.failed_replay_expected", extra=fields)
                        raise
                    logger.info("kafka.offset.committed", extra=fields)
                self.failures.pop((partition, message.offset), None)
                count += 1
        return count

    def close(self):
        self.consumer.close(autocommit=False)
        self.producer.close()
