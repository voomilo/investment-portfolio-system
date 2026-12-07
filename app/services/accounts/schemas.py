from typing import Literal
from uuid import UUID

from pydantic import Field

from app.common.commands import Command, Name
from app.common.enums import Role
from app.common.schemas import DTO


class UserDTO(DTO):
    user_id: UUID
    name: str
    role: str
    status: str
    investor_id: UUID | None = None
    broker_id: UUID | None = None


class UserFilter(DTO):
    role: Role | None = None
    status: Literal["ACTIVE", "BLOCKED"] | None = None


class RegisterCommand(Command):
    name: Name
    contact: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["INVESTOR", "BROKER"]


class LoginCommand(Command):
    contact: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=1, max_length=128)


class StatusCommand(Command):
    user_id: UUID
    status: Literal["ACTIVE", "BLOCKED"]


class AuthPayloadDTO(DTO):
    session_token: str
    user: UserDTO
