from datetime import datetime
from uuid import UUID

from app.common.schemas import DTO


class EventDTO(DTO):
    event_id: UUID
    aggregate_id: UUID
    aggregate_version: int
    event_type: str
    payload: dict
    created_at: datetime

    correlation_id: str = ""
