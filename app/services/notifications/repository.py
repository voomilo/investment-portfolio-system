from sqlalchemy import select

from app.common.repository import WriteRepository
from app.services.notifications.models import Notification


class NotificationsRepository(WriteRepository):
    def __init__(self, session):
        self.session = session

    def list(self, user_id, unread_only):
        stmt = select(Notification).where(Notification.user_id == user_id)

        if unread_only:
            stmt = stmt.where(Notification.read_at.is_(None))
        return list(
            self.session.scalars(stmt.order_by(Notification.created_at.desc(), Notification.notification_id))
        )

    def get(self, nid):
        return self.session.scalar(
            select(Notification).where(Notification.notification_id == nid).with_for_update()
        )

    def by_event(self, eid):
        return self.session.scalar(select(Notification).where(Notification.source_event_id == eid))
