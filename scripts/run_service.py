"""Run one real gRPC service, owning only its database and its outbox publisher."""

import argparse
import logging
import random
from threading import Event, Thread

from sqlalchemy import create_engine

from app.common.config import Settings
from app.common.observability import configure_logging
from app.events.outbox import OutboxPublisher
from app.infrastructure.coordination import PortfolioCoordinator
from app.infrastructure.redis_sessions import RedisSessionStore
from app.transport.registry import SERVICES
from app.transport.server import ServiceHost


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=SERVICES)
    args = parser.parse_args()
    settings = Settings()
    name = args.service
    configure_logging()
    logging.getLogger("kafka").setLevel(logging.WARNING)
    engine = create_engine(getattr(settings, "db_" + SERVICES[name] + "_url"), pool_pre_ping=True)
    store = RedisSessionStore(settings.redis_url, settings.redis_session_prefix)
    coordinator = PortfolioCoordinator(store.client, settings.redis_session_prefix)
    host = ServiceHost(name, engine, settings, dict(settings.grpc_endpoints), store, coordinator)
    host.bind(settings.grpc_endpoints[name])
    host.start()
    stop = Event()

    def publish():
        from app.events.kafka import EventProducer

        producer = None
        failures = 0
        while not stop.is_set():
            try:
                if producer is None:
                    producer = EventProducer(settings)
                if not store.client.exists(settings.redis_session_prefix + "maintenance"):
                    OutboxPublisher(name, engine, producer.send).publish_once()
                failures = 0
            except Exception:
                logging.exception("Outbox retained for retry: service=%s", name)
                if producer is not None:
                    try:
                        producer.close(timeout=0)
                    except Exception:
                        logging.warning("Could not close failed Kafka producer")
                producer = None
                failures += 1
                delay = min(
                    settings.kafka_retry_max_seconds,
                    settings.kafka_retry_initial_seconds * 2 ** min(failures - 1, 20),
                ) * random.uniform(0.5, 1)
                logging.warning(
                    "outbox.retry",
                    extra={"service": name, "attempt": failures, "delay_ms": round(delay * 1000, 2)},
                )
                stop.wait(delay)
            stop.wait(0.2)
        if producer:
            producer.close()

    thread = Thread(target=publish, daemon=True)
    if name in ("accounts", "catalog", "portfolio", "funds", "reports"):
        thread.start()
    print("gRPC ready: " + name + " " + settings.grpc_endpoints[name], flush=True)
    try:
        while not stop.wait(1):
            pass
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        if thread.is_alive():
            thread.join(timeout=20)
        host.stop()
        store.close()
        engine.dispose()


if __name__ == "__main__":
    main()
