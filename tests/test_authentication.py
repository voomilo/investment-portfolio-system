from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID, uuid4

import jwt
import pytest
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.config import Settings
from app.common.errors import ServiceUnavailableError
from app.common.jwt import SessionRecord
from app.gateway.authorization import OPERATION_ROLES, PUBLIC_OPERATIONS
from app.gateway.resolvers.mutations import Mutation
from app.gateway.resolvers.queries import Query
from app.infrastructure.redis_sessions import RedisSessionStore
from app.services.accounts.models import OutboxEvent, User, UserSession


def result_code(result, expected="UNAUTHENTICATED"):
    assert result["errors"][0]["extensions"]["code"] == expected, result
    assert result.get("data") is None, result


def auth(api):
    payload = api.register()
    return payload["sessionToken"], payload["user"]["id"]


def test_signed_jwt_and_active_session(api, write_runtime):
    token, uid = auth(api)
    claims = write_runtime.tokens.verify(token)
    assert token.count(".") == 2 and claims["sub"] == uid and claims["role"] == "INVESTOR"
    assert claims["exp"] - claims["iat"] == write_runtime.settings.session_ttl_seconds
    assert (
        claims["iss"] == write_runtime.settings.jwt_issuer
        and claims["aud"] == write_runtime.settings.jwt_audience
    )
    record = write_runtime.session_store.get(UUID(claims["jti"]))
    assert record.user_id == UUID(uid) and record.token_hash == sha256(token.encode()).hexdigest()
    assert token not in record.model_dump_json()
    with Session(write_runtime.engines["accounts"]) as session:
        row = session.get(UserSession, record.jti)
        assert row.user_id == UUID(uid) and row.token_hash == record.token_hash
        user = session.get(User, UUID(uid))
        assert user.password_hash != "strong-password" and "strong-password" not in user.password_hash
        assert token not in str(list(session.scalars(select(OutboxEvent.payload))))
    assert api.query("{me{id role investorId}}", token)["data"]["me"]["id"] == uid


@pytest.mark.parametrize("bad_token", ["", "investor-token", "admin-token", "abc.def.ghi", "not-a-jwt"])
def test_no_legacy_token_bypass(api, bad_token):
    response = api.client.post(
        "/graphql", json={"query": "{me{id}}"}, headers={"Authorization": f"Bearer {bad_token}"}
    )
    result_code(response.json())


@pytest.mark.parametrize(
    "change",
    [
        {"role": "ADMIN"},
        {"iss": "other-service"},
        {"aud": "other-api"},
        {"sub": "not-a-uuid"},
        {"jti": "invalid"},
        {"exp": 0},
        {"role": "ROOT"},
        {"iat": "1"},
        {"aud": ["portfolio-graphql", "other"]},
    ],
)
def test_invalid_claims_cannot_access(api, write_runtime, change):
    token, _ = auth(api)
    claims = write_runtime.tokens.verify(token)
    claims.update(change)
    forged = jwt.encode(claims, write_runtime.tokens.secret, algorithm="HS256")
    result_code(api.query("{me{id}}", forged))


@pytest.mark.parametrize("missing", ["sub", "jti", "role", "iat", "nbf", "exp", "iss", "aud"])
def test_required_claims(api, write_runtime, missing):
    token, _ = auth(api)
    claims = write_runtime.tokens.verify(token)
    del claims[missing]
    result_code(api.query("{me{id}}", jwt.encode(claims, write_runtime.tokens.secret, algorithm="HS256")))


def test_expiry_signature_algorithm_and_future_token(api, write_runtime):
    token, _ = auth(api)
    claims = write_runtime.tokens.verify(token)
    expired = dict(claims, iat=claims["iat"] - 100, nbf=claims["iat"] - 100, exp=claims["iat"] - 1)
    future = dict(claims, iat=claims["iat"] + 300, nbf=claims["iat"] + 300, exp=claims["exp"] + 300)
    variants = [
        jwt.encode(expired, write_runtime.tokens.secret, algorithm="HS256"),
        jwt.encode(future, write_runtime.tokens.secret, algorithm="HS256"),
        jwt.encode(claims, "a-different-secret-with-at-least-32-characters", algorithm="HS256"),
        jwt.encode(claims, "", algorithm="none"),
        jwt.encode(claims, write_runtime.tokens.secret, algorithm="HS384"),
    ]
    for variant in variants:
        result_code(api.query("{me{id}}", variant))


def test_missing_redis_session_requires_new_login(api, write_runtime):
    token, _ = auth(api)
    claims = write_runtime.tokens.verify(token)
    write_runtime.session_store.delete(UUID(claims["jti"]))
    result_code(api.query("{me{id}}", token))
    result_code(
        api.query('mutation{createPortfolio(input:{name:"No session",baseCurrency:"USD"}){id}}', token)
    )
    login = api.mutate(
        "login",
        "LoginInput",
        {"contact": "new@example.test", "password": "strong-password"},
        "sessionToken",
        token=None,
    )
    assert login["sessionToken"] != token
    assert "errors" not in api.query("{me{id}}", login["sessionToken"])
    result_code(api.query("{me{id}}", token))


def test_redis_record_bound_to_token_user_role(api, write_runtime):
    token, _ = auth(api)
    claims = write_runtime.tokens.verify(token)
    jti = UUID(claims["jti"])
    original = write_runtime.session_store.get(jti)
    for changes in (
        {"user_id": uuid4()},
        {"role": "ADMIN"},
        {"token_hash": "0" * 64},
        {"jti": uuid4()},
        {"expires_at": claims["exp"] + 30},
    ):
        write_runtime.session_store.records[jti] = original.model_copy(update=changes)
        result_code(api.query("{me{id}}", token))


def test_token_without_database_session_is_rejected(api, write_runtime):
    token, uid = auth(api)
    with Session(write_runtime.engines["accounts"]) as session, session.begin():
        row = session.get(UserSession, UUID(write_runtime.tokens.verify(token)["jti"]))
        session.delete(row)
    result_code(api.query("{me{id}}", token))


def test_all_active_sessions_revoked_on_block(api, write_runtime):
    token, uid = auth(api)
    other = api.mutate(
        "login",
        "LoginInput",
        {"contact": "new@example.test", "password": "strong-password"},
        "sessionToken",
        token=None,
    )["sessionToken"]
    jtis = [UUID(write_runtime.tokens.verify(t)["jti"]) for t in (token, other)]
    api.mutate(
        "setUserStatus",
        "SetUserStatusInput",
        {"userId": uid, "status": "BLOCKED"},
        "status",
        token="admin-token",
    )
    for t, jti in zip((token, other), jtis):
        assert write_runtime.session_store.get(jti) is None
        result_code(api.query("{me{id}}", t))
    api.mutate(
        "setUserStatus",
        "SetUserStatusInput",
        {"userId": uid, "status": "ACTIVE"},
        "status",
        token="admin-token",
    )
    for t in (token, other):
        result_code(api.query("{me{id}}", t))


def test_database_role_change_invalidates_old_jwt(api, write_runtime):
    token, uid = auth(api)
    with Session(write_runtime.engines["accounts"]) as session, session.begin():
        session.get(User, UUID(uid)).role_id = 3
    result_code(api.query("{users{id}}", token))


@pytest.mark.parametrize(
    "headers",
    [
        {"Authorization": "Basic abc"},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer a b"},
        {"Authorization": "Bearer bad", "X-Session-Token": "another"},
    ],
)
def test_invalid_authorization_header(api, headers):
    result_code(api.client.post("/graphql", json={"query": "{me{id}}"}, headers=headers).json())


def test_bearer_and_compatible_jwt_header(api):
    token, _ = auth(api)
    doc = {"query": "{me{id}}"}
    for headers in ({"Authorization": f"bearer {token}"}, {"X-Session-Token": token}):
        assert "errors" not in api.client.post("/graphql", json=doc, headers=headers).json()
    result_code(
        api.client.post(
            "/graphql",
            json=doc,
            headers=[("Authorization", f"Bearer {token}"), ("Authorization", f"Bearer {token}")],
        ).json()
    )


def test_redis_failure_cannot_grant_access_or_register(api, write_runtime, monkeypatch):
    token, _ = auth(api)

    def unavailable(*args):
        raise ServiceUnavailableError("Session store unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(write_runtime.session_store, "get", unavailable)
        result_code(api.query("{me{id}}", token), "SERVICE_UNAVAILABLE")
    with Session(write_runtime.engines["accounts"]) as session:
        before = session.scalar(select(func.count()).select_from(User))
    with monkeypatch.context() as patch:
        patch.setattr(write_runtime.session_store, "put", unavailable)
        api.register("rollback@example.test", code="SERVICE_UNAVAILABLE")
        api.mutate(
            "login",
            "LoginInput",
            {"contact": "new@example.test", "password": "strong-password"},
            "sessionToken",
            token=None,
            code="SERVICE_UNAVAILABLE",
        )
    with Session(write_runtime.engines["accounts"]) as session:
        assert session.scalar(select(func.count()).select_from(User)) == before
    assert "errors" not in api.query("{me{id}}", token)


def test_revocation_commits_when_redis_cleanup_fails(api, write_runtime, monkeypatch):
    token, uid = auth(api)
    record = write_runtime.session_store.get(UUID(write_runtime.tokens.verify(token)["jti"]))

    def unavailable(*args):
        raise ServiceUnavailableError("Redis unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(write_runtime.session_store, "delete", unavailable)
        api.mutate(
            "setUserStatus",
            "SetUserStatusInput",
            {"userId": uid, "status": "BLOCKED"},
            "status",
            token="admin-token",
        )
    assert write_runtime.session_store.get(record.jti) is not None
    api.mutate(
        "setUserStatus",
        "SetUserStatusInput",
        {"userId": uid, "status": "ACTIVE"},
        "status",
        token="admin-token",
    )
    result_code(api.query("{me{id}}", token))


def test_operation_policy_covers_every_query_and_mutation():
    fields = {
        field.python_name for cls in (Query, Mutation) for field in cls.__strawberry_definition__.fields
    }
    assert fields == set(OPERATION_ROLES) | PUBLIC_OPERATIONS
    assert not set(OPERATION_ROLES) & PUBLIC_OPERATIONS


def test_errors_do_not_log_credentials(api, caplog):
    password = "super-private-password"
    result = api.query(
        'mutation{login(input:{contact:"absent@example.test",password:"' + password + '"}){sessionToken}}',
        token=None,
    )
    result_code(result)
    assert password not in caplog.text


def test_secret_must_be_configured():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, jwt_secret="short")


def test_redis_adapter_failure_is_closed(monkeypatch):
    store = RedisSessionStore("redis://127.0.0.1:56379/0", "test:")

    def broken(*args, **kwargs):
        raise RedisConnectionError("private infrastructure details")

    for method in ("get", "set", "delete"):
        monkeypatch.setattr(store.client, method, broken)
    record = SessionRecord(
        jti=uuid4(),
        user_id=uuid4(),
        role="INVESTOR",
        token_hash="0" * 64,
        expires_at=int(datetime.now(timezone.utc).timestamp()) + 30,
    )
    for call in (lambda: store.get(record.jti), lambda: store.put(record), lambda: store.delete(record.jti)):
        with pytest.raises(ServiceUnavailableError) as error:
            call()
        assert "private infrastructure details" not in str(error.value)
    store.close()
