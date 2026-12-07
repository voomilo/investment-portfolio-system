from typing import Protocol
from uuid import UUID

from app.common.events import EventDTO
from app.common.schemas import AuthContext
from app.services.notifications.schemas import NotificationDTO


class NotificationsClient(Protocol):
    def list_notifications(self, actor: AuthContext, unread_only: bool = False) -> list[NotificationDTO]: ...

    def mark_read(self, notification_id: UUID, actor: AuthContext) -> NotificationDTO: ...

    def receive(self, event: EventDTO) -> NotificationDTO | None: ...
