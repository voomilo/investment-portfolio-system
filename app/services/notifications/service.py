from decimal import Decimal
from uuid import UUID

from app.common.database import utcnow
from app.common.errors import ConflictError, ForbiddenError, NotFoundError
from app.services.notifications.models import Notification
from app.services.notifications.schemas import NotificationDTO


class NotificationsService:
    def __init__(self, repository):
        self.repository = repository

    def list_notifications(self, actor, unread_only=False):
        return [NotificationDTO.model_validate(n) for n in self.repository.list(actor.user_id, unread_only)]

    def mark_read(self, notification_id, actor):
        with self.repository.atomic():
            row = self.repository.get(notification_id)
            if not row:
                raise NotFoundError("Уведомление не найдено")
            if row.user_id != actor.user_id:
                raise ForbiddenError("Уведомление принадлежит другому пользователю")
            if row.status != "READ":
                row.status = "READ"
                row.read_at = utcnow()
            result = NotificationDTO.model_validate(row)
        return result

    def receive(self, event):
        # Trusted authenticated internal delivery; owner is supplied by the authoritative P/R event.
        if event.event_type not in (
            "PortfolioValueChanged",
            "PortfolioReturnChanged",
            "InvestmentReportGenerated",
        ):
            return
        owner = UUID(event.payload["owner_user_id"])
        with self.repository.atomic():
            previous = self.repository.by_event(event.event_id)
            if previous:
                if previous.user_id != owner:
                    raise ConflictError("Изменился получатель события")
                return NotificationDTO.model_validate(previous)
            payload = event.payload
            if event.event_type == "PortfolioValueChanged":
                old, new = (
                    Decimal(payload.get("old_value", payload["new_value"])),
                    Decimal(payload["new_value"]),
                )
                if old == new or (old and abs(new - old) / abs(old) < Decimal("0.05")):
                    return
                text = f"Стоимость портфеля изменилась: {old} → {new} {payload['currency']}"
            elif event.event_type == "PortfolioReturnChanged":
                if payload.get("old_return") is None or payload["new_return"] is None:
                    return
                old, new = Decimal(payload["old_return"]), Decimal(payload["new_return"])
                if abs(new - old) < Decimal("0.05"):
                    return
                text = f"Доходность портфеля изменилась: {old} → {new}"
            else:
                text = "Инвестиционный отчёт готов"
            report = event.event_type == "InvestmentReportGenerated"
            row = self.repository.add(
                Notification(
                    user_id=owner,
                    source_event_id=event.event_id,
                    type=event.event_type,
                    text=text,
                    object_type="REPORT" if report else "PORTFOLIO",
                    object_id=UUID(payload["report_id"] if report else payload["portfolio_id"]),
                    status="UNREAD",
                    created_at=event.created_at,
                )
            )
            result = NotificationDTO.model_validate(row)
        return result
