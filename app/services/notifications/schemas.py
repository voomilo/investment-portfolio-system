from datetime import datetime
from uuid import UUID

from app.common.schemas import DTO


class NotificationDTO(DTO):
    notification_id: UUID
    type: str
    text: str
    object_type: str | None
    object_id: UUID | None
    status: str
    created_at: datetime
    read_at: datetime | None
