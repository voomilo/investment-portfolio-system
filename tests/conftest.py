import pytest
from fastapi.testclient import TestClient

from app.bootstrap import SERVICES, Runtime
from app.common.config import Settings
from app.gateway.main import create_app
from scripts.migrate import migrate
from scripts.seed import seed
from tests.fakes import MemorySessionStore, TestCoordinator, TestEventHarness
from tests.helpers import API


@pytest.fixture(scope="session")
def runtime(tmp_path_factory):
    folder = tmp_path_factory.mktemp("seven-databases")
    settings = Settings(
        _env_file=None,
        jwt_secret="test-only-signing-key-with-at-least-32-characters",
        **{
            f"db_{letter}_url": f"sqlite:///{(folder / (letter + '.db')).as_posix()}"
            for letter in SERVICES.values()
        },
    )
    runtime = Runtime(settings, session_store=MemorySessionStore())
    runtime.start_test_servers(TestCoordinator())
    migrate(runtime)
    seed(runtime)
    runtime.test_events = TestEventHarness(runtime)
    yield runtime
    runtime.dispose()


@pytest.fixture
def client(runtime):
    with TestClient(create_app(runtime)) as client:
        yield client


@pytest.fixture
def query(client):
    def run(document, token="investor-token", variables=None):
        token = client.app.state.runtime.demo_tokens.get(token, token)
        headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
        response = client.post("/graphql", json={"query": document, "variables": variables}, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    return run


@pytest.fixture
def write_runtime(tmp_path):
    runtime = Runtime(
        Settings(
            _env_file=None,
            jwt_secret="test-only-signing-key-with-at-least-32-characters",
            **{
                f"db_{letter}_url": f"sqlite:///{(tmp_path / (letter + '.db')).as_posix()}"
                for letter in SERVICES.values()
            },
        ),
        session_store=MemorySessionStore(),
    )
    runtime.start_test_servers(TestCoordinator())
    migrate(runtime)
    seed(runtime)
    runtime.test_events = TestEventHarness(runtime)
    yield runtime
    runtime.dispose()


@pytest.fixture
def api(write_runtime):
    with TestClient(create_app(write_runtime)) as client:
        yield API(client)


@pytest.fixture
def integrated(tmp_path):
    import os
    from uuid import uuid4

    from app.infrastructure.coordination import PortfolioCoordinator
    from tests.fakes import TEST_SECRET
    from tests.kafka_harness import KafkaHarness

    broker = os.getenv("TEST_KAFKA_BOOTSTRAP_SERVERS")
    redis = os.getenv("TEST_REDIS_URL")
    if not broker or not redis:
        pytest.skip("Set TEST_KAFKA_BOOTSTRAP_SERVERS and TEST_REDIS_URL")
    suffix = uuid4().hex
    r = Runtime(
        Settings(
            _env_file=None,
            jwt_secret=TEST_SECRET,
            redis_url=redis,
            redis_session_prefix="test-lr6:" + suffix + ":",
            kafka_bootstrap_servers=broker,
            kafka_topic="test-lr6-" + suffix,
            kafka_group_prefix="test-lr6-" + suffix,
            **{
                f"db_{letter}_url": f"sqlite:///{(tmp_path / (letter + '.db')).as_posix()}"
                for letter in SERVICES.values()
            },
        )
    )
    harness = None
    try:
        r.start_test_servers(PortfolioCoordinator(r.session_store.client, r.settings.redis_session_prefix))
        migrate(r)
        seed(r)
        harness = KafkaHarness(r)
        r.test_events = harness
        harness.drain()
        with TestClient(create_app(r)) as client:
            yield r, API(client)
    finally:
        if harness:
            harness.close()
        keys = list(r.session_store.client.scan_iter(match=r.settings.redis_session_prefix + "*"))
        if keys:
            r.session_store.client.delete(*keys)
        r.dispose()
