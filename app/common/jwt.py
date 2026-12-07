"""Signed, short-lived access tokens. No token-controlled algorithm selection."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

import jwt
from jwt.exceptions import InvalidTokenError
from pydantic import ValidationError

from app.common.enums import Role
from app.common.errors import UnauthenticatedError
from app.common.schemas import DTO


class SessionRecord(DTO):
    jti: UUID
    user_id: UUID
    role: Role
    token_hash: str
    expires_at: int


class JwtTokens:
    def __init__(self, settings):
        self.secret = settings.jwt_secret.get_secret_value()
        self.issuer = settings.jwt_issuer
        self.audience = settings.jwt_audience
        self.ttl = settings.session_ttl_seconds

    def issue(self, user_id, role):
        now = int(datetime.now(timezone.utc).timestamp())
        claims = {
            "sub": str(user_id),
            "jti": str(uuid4()),
            "role": str(role),
            "iat": now,
            "nbf": now,
            "exp": now + self.ttl,
            "iss": self.issuer,
            "aud": self.audience,
        }
        return jwt.encode(claims, self.secret, algorithm="HS256"), claims

    def verify(self, token):
        try:
            if not isinstance(token, str) or len(token) > 8192:
                raise ValueError()
            claims = jwt.decode(
                token,
                self.secret,
                algorithms=["HS256"],
                issuer=self.issuer,
                audience=self.audience,
                options={
                    "require": ["sub", "jti", "role", "iat", "nbf", "exp", "iss", "aud"],
                    "strict_aud": True,
                },
            )
            UUID(claims["sub"])
            UUID(claims["jti"])
            Role(claims["role"])
            if any(type(claims[key]) is not int for key in ("iat", "nbf", "exp")):
                raise ValueError()
            if claims["exp"] <= claims["iat"] or claims["nbf"] != claims["iat"]:
                raise ValueError()
            return claims
        except (InvalidTokenError, ValueError, TypeError, KeyError, AttributeError, ValidationError):
            raise UnauthenticatedError("Недействительный или истёкший JWT; выполните вход повторно") from None
