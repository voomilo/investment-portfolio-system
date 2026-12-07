"""Redis is mandatory for active sessions; connection failures never grant access."""

from uuid import UUID

import redis
from pydantic import ValidationError

from app.common.errors import ServiceUnavailableError
from app.common.jwt import SessionRecord


class RedisSessionStore:
    def __init__(self, url, prefix):
        self.client = redis.Redis.from_url(
            url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2
        )
        self.prefix = prefix

    def key(self, jti):
        return f"{self.prefix}{jti}"

    def put(self, record):
        try:
            self.client.set(self.key(record.jti), record.model_dump_json(), exat=record.expires_at)
        except redis.RedisError:
            raise ServiceUnavailableError("Хранилище сеансов недоступно; повторите запрос позднее") from None

    def get(self, jti: UUID):
        try:
            value = self.client.get(self.key(jti))
        except redis.RedisError:
            raise ServiceUnavailableError("Хранилище сеансов недоступно; доступ запрещён") from None
        if not value:
            return None
        try:
            return SessionRecord.model_validate_json(value)
        except (ValidationError, ValueError):
            return None

    def delete(self, *jtis):
        if not jtis:
            return
        try:
            self.client.delete(*(self.key(jti) for jti in jtis))
        except redis.RedisError:
            raise ServiceUnavailableError("Хранилище сеансов недоступно") from None

    def close(self):
        self.client.close()
