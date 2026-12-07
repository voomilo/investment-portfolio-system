"""Transactional outbox: Kafka acknowledgement precedes published_at. Delivery is at-least-once."""

import logging
from importlib import import_module

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.database import utcnow
from app.common.events import EventDTO
from app.common.observability import current_trace, execution_context
from app.events.routing import Envelope


class OutboxPublisher:
    def __init__(self, service, engine, send):
        self.service = service
        self.engine = engine
        self.send = send
        self.model = getattr(import_module(f"app.services.{service}.models"), "OutboxEvent", None)

    def publish_once(self):
        if self.model is None:
            return 0
        count = 0
        with Session(self.engine) as session, session.begin():
            rows = session.scalars(
                select(self.model)
                .where(self.model.published_at.is_(None))
                .order_by(self.model.created_at, self.model.event_id)
                .limit(100)
                .with_for_update(skip_locked=True)
            )
            for row in rows:
                envelope = Envelope(source=self.service, event=EventDTO.model_validate(row))
                with execution_context(envelope.event.correlation_id or envelope.event.event_id.hex):
                    try:
                        self.send(envelope)  # ACK first; a failed publication rolls the DB mark back.
                    except Exception:
                        logging.getLogger(__name__).exception(
                            "outbox.publish_failed",
                            extra={
                                "source": self.service,
                                "event_id": str(row.event_id),
                                "event_type": row.event_type,
                                "trace_id": current_trace(),
                                "code": "KAFKA_UNAVAILABLE",
                            },
                        )
                        raise
                    row.published_at = utcnow()
                    logging.getLogger(__name__).info(
                        "outbox.acknowledged",
                        extra={
                            "source": self.service,
                            "event_id": str(row.event_id),
                            "event_type": row.event_type,
                        },
                    )
                count += 1
        return count
