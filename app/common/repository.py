"""Local unit of work. Repositories only ever receive their own service Session."""

import json
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.common.database import utcnow
from app.common.errors import ConflictError
from app.common.events import EventDTO
from app.common.observability import current_trace


class WriteRepository:
    event_model = None

    @contextmanager
    def atomic(self):
        # Prior API reads may have opened a read-only autobegin transaction.
        if self.session.in_transaction():
            self.session.rollback()
        try:
            with self.session.begin():
                yield
                self.session.flush()
        except IntegrityError:
            raise ConflictError("Конфликт уникальности или повторного ключа операции") from None

    def add(self, row):
        self.session.add(row)
        self.session.flush()
        return row

    def emit(self, kind, aggregate_id, version, payload):
        event = self.event_model(
            aggregate_id=aggregate_id,
            aggregate_version=version,
            event_type=kind,
            payload=json.loads(json.dumps(payload, default=str)),
            created_at=utcnow(),
            correlation_id=current_trace(),
        )
        self.session.add(event)
        return event

    def outbox_events(self, aggregate_id):
        rows = self.session.scalars(
            select(self.event_model)
            .where(self.event_model.aggregate_id == aggregate_id)
            .order_by(self.event_model.created_at, self.event_model.event_id)
        )
        return [EventDTO.model_validate(row) for row in rows]
