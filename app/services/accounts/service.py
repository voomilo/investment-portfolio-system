import logging
from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest
from uuid import UUID

from app.common.commands import require_role
from app.common.database import utcnow
from app.common.enums import Role
from app.common.errors import (
    ConflictError,
    DomainValidationError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    UnauthenticatedError,
)
from app.common.jwt import JwtTokens, SessionRecord
from app.common.schemas import AuthContext
from app.common.security import check_password, hash_password
from app.contracts.session_store import SessionStore
from app.services.accounts.models import BrokerProfile, InvestorProfile, User, UserSession
from app.services.accounts.schemas import AuthPayloadDTO, UserDTO


class AccountsService:
    def __init__(self, repository, tokens: JwtTokens, session_store: SessionStore):
        self.repository = repository
        self.tokens = tokens
        self.session_store = session_store

    def validate_session(self, token: str) -> AuthContext:
        claims = self.tokens.verify(token)
        record = self.session_store.get(UUID(claims["jti"]))
        digest = sha256(token.encode()).hexdigest()
        if (
            record is None
            or record.jti != UUID(claims["jti"])
            or record.user_id != UUID(claims["sub"])
            or record.role != claims["role"]
            or record.expires_at != claims["exp"]
            or not compare_digest(record.token_hash, digest)
        ):
            raise UnauthenticatedError("Нет активного сеанса; выполните вход повторно")
        session = self.repository.session_by_hash(digest)
        if (
            not session
            or session.session_id != record.jti
            or session.user_id != record.user_id
            or session.revoked_at
            or session.expires_at <= utcnow()
        ):
            raise UnauthenticatedError("Сеанс отозван или истёк; выполните вход повторно")
        user = self.repository.user(session.user_id)
        if not user or user.status != "ACTIVE":
            raise UnauthenticatedError("Пользователь заблокирован")
        role = Role(self.repository.role(user.role_id))
        if role != record.role:
            raise UnauthenticatedError("Роль изменилась; выполните вход повторно")
        investor = self.repository.profile(user.user_id) if role == Role.INVESTOR else None
        broker = self.repository.profile(user.user_id, broker=True) if role == Role.BROKER else None
        if role == Role.BROKER and (not broker or broker.status != "ACTIVE"):
            raise UnauthenticatedError("Профиль брокера неактивен")
        return AuthContext(
            user_id=user.user_id,
            role=role,
            status=user.status,
            investor_id=investor.investor_id if investor else None,
            broker_id=broker.broker_id if broker else None,
        )

    def _dto(self, user):
        return UserDTO(
            user_id=user.user_id,
            name=user.name,
            role=self.repository.role(user.role_id),
            status=user.status,
            investor_id=(profile.investor_id if (profile := self.repository.profile(user.user_id)) else None),
            broker_id=(
                broker.broker_id if (broker := self.repository.profile(user.user_id, broker=True)) else None
            ),
        )

    def get_me(self, actor):
        return self._dto(self.repository.user(actor.user_id))

    def list_users(self, actor, filter=None):
        if actor.role != Role.ADMIN:
            raise ForbiddenError("Список пользователей доступен только ADMIN")
        return [self._dto(user) for user in self.repository.users(filter)]

    def resolve_investor_users(self, investor_ids):
        """Trusted composition-root migration lookup; never exposed by GraphQL."""
        return self.repository.investor_users(investor_ids)

    def _issue_session(self, user):
        token, claims = self.tokens.issue(user.user_id, self.repository.role(user.role_id))
        digest = sha256(token.encode()).hexdigest()
        self.repository.add(
            UserSession(
                session_id=UUID(claims["jti"]),
                user_id=user.user_id,
                token_hash=digest,
                expires_at=datetime.fromtimestamp(claims["exp"], timezone.utc).replace(tzinfo=None),
            )
        )
        self.session_store.put(
            SessionRecord(
                jti=UUID(claims["jti"]),
                user_id=user.user_id,
                role=claims["role"],
                token_hash=digest,
                expires_at=claims["exp"],
            )
        )
        self.repository.emit(
            "UserAuthenticated",
            user.user_id,
            self.repository.session_count(user.user_id),
            {"user_id": user.user_id, "role": self.repository.role(user.role_id), "occurred_at": utcnow()},
        )
        return AuthPayloadDTO(session_token=token, user=self._dto(user))

    def register(self, data):
        contact = data.contact.strip().casefold()
        if not contact or len(contact) > 160:
            raise DomainValidationError("Контакт должен содержать от 1 до 160 символов")
        with self.repository.atomic():
            if self.repository.by_contact(contact):
                raise ConflictError("Пользователь с таким контактом уже существует")
            if data.role not in ("INVESTOR", "BROKER"):
                raise ForbiddenError("Самостоятельная регистрация ADMIN запрещена")
            role = self.repository.role_by_code(data.role)
            if not role:
                raise DomainValidationError("Справочник ролей не подготовлен")
            user = self.repository.add(
                User(
                    role_id=role.role_id,
                    name=data.name,
                    contact=contact,
                    password_hash=hash_password(data.password),
                    status="ACTIVE",
                    created_at=utcnow(),
                )
            )
            profile = (
                InvestorProfile(user_id=user.user_id)
                if data.role == "INVESTOR"
                else BrokerProfile(user_id=user.user_id, status="ACTIVE")
            )
            self.repository.add(profile)
            result = self._issue_session(user)
        return result

    def login(self, data):
        with self.repository.atomic():
            user = self.repository.by_contact(data.contact.strip().casefold())
            if not user or not check_password(data.password, user.password_hash):
                raise UnauthenticatedError("Неверный контакт или пароль")
            user = self.repository.lock_user(user.user_id)
            if user.status != "ACTIVE":
                raise UnauthenticatedError("Пользователь заблокирован")
            if self.repository.role(user.role_id) == "BROKER":
                broker = self.repository.profile(user.user_id, broker=True)
                if not broker or broker.status != "ACTIVE":
                    raise UnauthenticatedError("Профиль брокера неактивен")
            result = self._issue_session(user)
        return result

    def set_user_status(self, data, actor):
        require_role(actor, Role.ADMIN)
        if data.user_id == actor.user_id and data.status == "BLOCKED":
            raise DomainValidationError("Нельзя заблокировать собственную административную учётную запись")
        revoked_ids = []
        with self.repository.atomic():
            user = self.repository.lock_user(data.user_id)
            if not user:
                raise NotFoundError("Пользователь не найден")
            user.status = data.status
            if data.status == "BLOCKED":
                revoked_ids = self.repository.session_ids(user.user_id)
                self.repository.revoke_sessions(user.user_id, utcnow())
            result = self._dto(user)
        try:
            self.session_store.delete(*revoked_ids)
        except ServiceUnavailableError:
            # DB revocation already committed; it still prevents use of every old JWT.
            logging.getLogger(__name__).warning("Blocked account committed; Redis cleanup unavailable")
        return result

    def outbox_events(self, aggregate_id):
        return self.repository.outbox_events(aggregate_id)
