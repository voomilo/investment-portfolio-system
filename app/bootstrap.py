"""Composition root: the only place that wires repositories, services and clients."""

from contextlib import contextmanager
from dataclasses import dataclass
from importlib import import_module
from threading import RLock

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url

from app.common.config import Settings
from app.common.jwt import JwtTokens
from app.contracts.accounts_client import AccountsClient
from app.contracts.analytics_client import AnalyticsClient
from app.contracts.catalog_client import CatalogClient
from app.contracts.funds_client import FundsClient
from app.contracts.notifications_client import NotificationsClient
from app.contracts.portfolio_client import PortfolioClient
from app.contracts.reports_client import ReportsClient
from app.contracts.session_store import SessionStore
from app.infrastructure.redis_sessions import RedisSessionStore

SERVICES = dict(
    accounts="a", catalog="c", portfolio="p", funds="f", reports="r", notifications="n", analytics="x"
)


@dataclass
class Clients:
    accounts: AccountsClient
    catalog: CatalogClient
    portfolio: PortfolioClient
    funds: FundsClient
    reports: ReportsClient
    notifications: NotificationsClient
    analytics: AnalyticsClient


class ClientRuntime:
    def __init__(self, settings=None):
        from app.transport.clients import ClientPool

        self.settings = settings or Settings()
        self.command_lock = RLock()
        self.endpoints = dict(self.settings.grpc_endpoints)
        self.pool = ClientPool(self.settings, self.endpoints)

    @contextmanager
    def clients(self):
        yield Clients(**{name: self.pool.get(name) for name in SERVICES})

    def dispose(self):
        self.pool.close()


class Runtime(ClientRuntime):
    """Database administration and test cluster. Not used by the HTTP gateway."""

    def __init__(self, settings: Settings | None = None, session_store: SessionStore | None = None):
        super().__init__(settings)
        self.tokens = JwtTokens(self.settings)
        self.session_store = (
            session_store
            if session_store is not None
            else RedisSessionStore(self.settings.redis_url, self.settings.redis_session_prefix)
        )
        urls = [make_url(getattr(self.settings, f"db_{letter}_url")) for letter in SERVICES.values()]
        identities = [(u.drivername.split("+")[0], u.host, u.port, u.database) for u in urls]
        if len(set(identities)) != 7:
            raise ValueError("Требуются семь отдельных баз данных")
        self.engines = {}
        self.metadata = {}
        self.hosts = []
        for (name, _), url in zip(SERVICES.items(), urls):
            kwargs = (
                {"connect_args": {"check_same_thread": False}} if url.get_backend_name() == "sqlite" else {}
            )
            engine = create_engine(url, pool_pre_ping=True, **kwargs)
            if url.get_backend_name() == "sqlite":
                event.listen(engine, "connect", self._sqlite_foreign_keys)
            self.engines[name] = engine
            self.metadata[name] = import_module(f"app.services.{name}.models").Base.metadata

    @staticmethod
    def _sqlite_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    def start_test_servers(self, coordinator=None):
        # Explicitly requested by test fixtures; real TCP gRPC with ephemeral loopback ports.
        from app.transport.server import ServiceHost

        for name in SERVICES:
            host = ServiceHost(
                name, self.engines[name], self.settings, self.endpoints, self.session_store, coordinator
            )
            self.endpoints[name] = "127.0.0.1:" + str(host.bind("127.0.0.1:0"))
            self.hosts.append(host)
        for host in self.hosts:
            host.start()

    def dispose(self):
        for host in self.hosts:
            host.stop()
        super().dispose()
        self.session_store.close()
        for engine in self.engines.values():
            engine.dispose()
