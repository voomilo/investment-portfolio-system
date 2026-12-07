"""Real Redis integration. Enable with TEST_REDIS_URL; never flushes a shared Redis DB."""

import os
import time
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.bootstrap import SERVICES, Runtime
from app.common.config import Settings
from app.common.errors import UnauthenticatedError
from app.gateway.main import create_app
from scripts.migrate import migrate
from scripts.seed import seed
from tests import test_mutations as lifecycle
from tests.fakes import TEST_SECRET, TestCoordinator, TestEventHarness
from tests.helpers import API


@pytest.fixture
def redis_runtime(tmp_path):
    url = os.getenv("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL to run against a real Redis server")
    runtime = Runtime(
        Settings(
            _env_file=None,
            jwt_secret=TEST_SECRET,
            redis_url=url,
            redis_session_prefix="test-lr5:" + uuid4().hex + ":",
            **{
                f"db_{letter}_url": f"sqlite:///{(tmp_path / (letter + '.db')).as_posix()}"
                for letter in SERVICES.values()
            },
        )
    )
    try:
        assert runtime.session_store.client.ping()
        runtime.start_test_servers(TestCoordinator())
        migrate(runtime)
        seed(runtime)
        runtime.test_events = TestEventHarness(runtime)
        yield runtime
    finally:
        # Only unique test-prefix keys are removed. Existing application sessions stay intact.
        store = runtime.session_store
        keys = list(store.client.scan_iter(match=store.prefix + "*"))
        if keys:
            store.client.delete(*keys)
        runtime.dispose()


def test_real_redis_lifecycle(redis_runtime):
    with TestClient(create_app(redis_runtime)) as client:
        lifecycle.test_complete_investment_lifecycle(API(client), redis_runtime)


def test_redis_ttl_and_reauthentication(redis_runtime):
    with TestClient(create_app(redis_runtime)) as client:
        api = API(client)
        token = api.register()["sessionToken"]
        claims = redis_runtime.tokens.verify(token)
        key = redis_runtime.session_store.key(claims["jti"])
        ttl = redis_runtime.session_store.client.ttl(key)
        assert 0 < ttl <= redis_runtime.settings.session_ttl_seconds
        assert token not in redis_runtime.session_store.client.get(key)
        for _ in range(3):
            assert "errors" not in api.query("{me{id}}", token)
        assert redis_runtime.session_store.client.ttl(key) <= ttl
        redis_runtime.session_store.client.pexpire(key, 1)
        deadline = time.monotonic() + 1
        while redis_runtime.session_store.client.exists(key) and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not redis_runtime.session_store.client.exists(key)
        assert redis_runtime.tokens.verify(token)  # JWT still valid; Redis absence alone denies access.
        result = api.query("{me{id}}", token)
        assert result["errors"][0]["extensions"]["code"] == "UNAUTHENTICATED"
        login = api.mutate(
            "login",
            "LoginInput",
            {"contact": "new@example.test", "password": "strong-password"},
            "sessionToken",
            token=None,
        )
        assert "errors" not in api.query("{me{id}}", login["sessionToken"])


def test_active_session_survives_api_restart(redis_runtime):
    token = redis_runtime.demo_tokens["investor-token"]
    restarted = Runtime(redis_runtime.settings)
    restarted.endpoints.update(redis_runtime.endpoints)
    try:
        with restarted.clients() as clients:
            assert clients.accounts.validate_session(token).role == "INVESTOR"
        restarted.session_store.delete(UUID(restarted.tokens.verify(token)["jti"]))
        with redis_runtime.clients() as clients, pytest.raises(UnauthenticatedError):
            clients.accounts.validate_session(token)
    finally:
        restarted.dispose()


def test_corrupt_redis_session_is_not_trusted(redis_runtime):
    token = redis_runtime.demo_tokens["investor-token"]
    key = redis_runtime.session_store.key(redis_runtime.tokens.verify(token)["jti"])
    redis_runtime.session_store.client.set(key, "not-json", ex=30)
    with redis_runtime.clients() as clients, pytest.raises(UnauthenticatedError):
        clients.accounts.validate_session(token)
