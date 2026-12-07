from typing import Protocol
from uuid import UUID

from app.common.events import EventDTO
from app.common.schemas import AuthContext
from app.services.accounts.schemas import (
    AuthPayloadDTO,
    LoginCommand,
    RegisterCommand,
    StatusCommand,
    UserDTO,
    UserFilter,
)


class AccountsClient(Protocol):
    def validate_session(self, token: str) -> AuthContext: ...

    def get_me(self, actor: AuthContext) -> UserDTO: ...

    def list_users(self, actor: AuthContext, filter: UserFilter | None = None) -> list[UserDTO]: ...

    def resolve_investor_users(self, investor_ids: list[UUID]) -> dict[UUID, UUID]: ...

    def register(self, data: RegisterCommand) -> AuthPayloadDTO: ...

    def login(self, data: LoginCommand) -> AuthPayloadDTO: ...

    def set_user_status(self, data: StatusCommand, actor: AuthContext) -> UserDTO: ...

    def outbox_events(self, aggregate_id: UUID) -> list[EventDTO]: ...
