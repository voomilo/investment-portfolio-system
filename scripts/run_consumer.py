"""Run an independent Kafka subscriber. Successful processing precedes offset commit."""

import argparse
import logging
import time

from app.bootstrap import ClientRuntime
from app.common.observability import configure_logging
from app.events.kafka import EventConsumer, ensure_topics
from app.infrastructure.redis_sessions import RedisSessionStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("subscriber", choices=("portfolio", "analytics", "notifications"))
    args = parser.parse_args()
    runtime = ClientRuntime()
    worker = None
    store = RedisSessionStore(runtime.settings.redis_url, runtime.settings.redis_session_prefix)
    configure_logging()
    logging.getLogger("kafka").setLevel(logging.WARNING)
    try:
        with runtime.clients() as clients:
            while True:
                try:
                    if worker is None:
                        ensure_topics(runtime.settings)
                        worker = EventConsumer(runtime.settings, args.subscriber, clients)
                        print("Kafka consumer ready: " + args.subscriber, flush=True)
                    if store.client.exists(runtime.settings.redis_session_prefix + "maintenance"):
                        time.sleep(0.2)
                        continue
                    worker.poll_once()
                except Exception:
                    logging.exception("Kafka connection/processing failed; retrying without dropping offsets")
                    if worker:
                        try:
                            worker.close()
                        except Exception:
                            pass
                    worker = None
                    time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        if worker:
            worker.close()
        store.close()
        runtime.dispose()


if __name__ == "__main__":
    main()
