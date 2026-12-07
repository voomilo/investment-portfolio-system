import os
from decimal import Decimal
from uuid import uuid4

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.bootstrap import SERVICES, Runtime
from app.common.config import Settings
from app.common.schemas import Page
from app.services.catalog.repository import CatalogRepository
from app.services.catalog.schemas import CategoryCommand, UpdatePriceCommand
from app.services.funds.schemas import FundsCommand
from app.services.portfolio.schemas import CreatePortfolioCommand, TradeCommand
from scripts.migrate import migrate
from scripts.seed import ASSET_ID, seed
from tests.fakes import TEST_SECRET, TestCoordinator


@pytest.fixture
def cache_runtime(tmp_path):
    url = os.getenv("TEST_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_REDIS_URL for real Redis cache tests")
    r = Runtime(
        Settings(
            _env_file=None,
            jwt_secret=TEST_SECRET,
            redis_url=url,
            redis_session_prefix="test-lr7-cache:" + uuid4().hex + ":",
            **{
                f"db_{letter}_url": f"sqlite:///{(tmp_path / (letter + '.db')).as_posix()}"
                for letter in SERVICES.values()
            },
        )
    )
    try:
        r.start_test_servers(TestCoordinator())
        migrate(r)
        seed(r)
        yield r
    finally:
        keys = list(r.session_store.client.scan_iter(match=r.settings.redis_session_prefix + "*"))
        if keys:
            r.session_store.client.delete(*keys)
        r.dispose()


def host_cache(r):
    return next(host.cache for host in r.hosts if host.name == "catalog")


def test_lists_hit_cache_and_separate_pagination(cache_runtime, monkeypatch):
    r = cache_runtime
    original = CatalogRepository.list
    calls = []

    def counted(self, *args):
        calls.append(1)
        return original(self, *args)

    monkeypatch.setattr(CatalogRepository, "list", counted)
    with r.clients() as c:
        one = c.catalog.list_assets(page=Page(limit=2))
        two = c.catalog.list_assets(page=Page(limit=2))
        assert one == two and len(calls) == 1
        c.catalog.list_assets(page=Page(limit=2, offset=2))
        assert len(calls) == 2
    cache = host_cache(r)
    keys = [key for key in cache.client.scan_iter(match=cache.prefix + "*") if key != cache.generation_key]
    assert len(keys) == 2
    assert all(0 < cache.client.ttl(key) <= r.settings.catalog_cache_ttl_seconds for key in keys)


def test_price_and_category_changes_invalidate_lists(cache_runtime, monkeypatch):
    r = cache_runtime
    with r.clients() as c:
        broker = c.accounts.validate_session(r.demo_tokens["broker-token"])
        admin = c.accounts.validate_session(r.demo_tokens["admin-token"])
        first = c.catalog.list_assets()
        c.catalog.update_price(UpdatePriceCommand(asset_id=ASSET_ID, new_price="160"), broker)
        second = c.catalog.list_assets()
        assert next(a.current_price for a in second.items if a.asset_id == ASSET_ID) == Decimal(160)
        assert first != second
        category = c.catalog.get_asset(ASSET_ID).category
        c.catalog.manage_category(CategoryCommand(id=category.category_id, name="Changed category"), admin)
        assert (
            next(a.category.name for a in c.catalog.list_assets().items if a.asset_id == ASSET_ID)
            == "Changed category"
        )


def test_generation_fences_out_stale_cache_fill(cache_runtime):
    cache = host_cache(cache_runtime)
    read = cache.get("race")
    cache.invalidate()
    cache.put("race", read.generation, "old snapshot")
    assert cache.get("race").payload is None
    latest = cache.get("race")
    cache.put("race", latest.generation, "fresh snapshot")
    assert cache.get("race").payload == "fresh snapshot"


def test_cache_failure_falls_back_to_database(cache_runtime, monkeypatch):
    cache = host_cache(cache_runtime)

    def unavailable(*args, **kwargs):
        raise RedisConnectionError("cache offline")

    monkeypatch.setattr(cache.client, "get", unavailable)
    with cache_runtime.clients() as c:
        assert c.catalog.list_assets().total_count == 5


def test_failed_invalidation_cannot_make_trade_use_cached_quote(cache_runtime, monkeypatch):
    r = cache_runtime
    cache = host_cache(r)

    def unavailable(*args, **kwargs):
        raise RedisConnectionError("cache invalidation offline")

    with r.clients() as c:
        broker = c.accounts.validate_session(r.demo_tokens["broker-token"])
        investor = c.accounts.validate_session(r.demo_tokens["investor-token"])
        c.catalog.list_assets()
        monkeypatch.setattr(cache.client, "incr", unavailable)
        assert (
            c.catalog.update_price(
                UpdatePriceCommand(asset_id=ASSET_ID, new_price="160"), broker
            ).current_price
            == 160
        )
        assert next(a.current_price for a in c.catalog.list_assets().items if a.asset_id == ASSET_ID) == 120
        assert c.catalog.get_asset(ASSET_ID).current_price == 160
        pid = c.portfolio.create_portfolio(
            CreatePortfolioCommand(name="Fresh execution price", base_currency="USD"), investor
        ).portfolio_id
        c.funds.register_operation(
            FundsCommand(
                portfolio_id=pid, type="DEPOSIT", amount="1000", currency="USD", idempotency_key=str(uuid4())
            ),
            investor,
        )
        result = c.portfolio.trade(
            "BUY",
            TradeCommand(portfolio_id=pid, asset_id=ASSET_ID, quantity="2", operation_id=uuid4()),
            investor,
        )
        assert result.trade.deal_price == 160 and result.portfolio.current_value == 320


def test_corrupt_entry_is_reloaded_from_authoritative_catalog(cache_runtime):
    import json

    r = cache_runtime
    cache = host_cache(r)
    with r.clients() as c:
        expected = c.catalog.list_assets()
        keys = [
            key for key in cache.client.scan_iter(match=cache.prefix + "*") if key != cache.generation_key
        ]
        assert len(keys) == 1
        cache.client.set(keys[0], "not json", ex=15)
        assert c.catalog.list_assets() == expected
        assert json.loads(cache.client.get(keys[0]))["total_count"] == 5


def test_expired_entry_does_not_hide_new_data(cache_runtime):
    import time

    r = cache_runtime
    cache = host_cache(r)
    with r.clients() as c:
        first = c.catalog.list_assets()
        keys = [
            key for key in cache.client.scan_iter(match=cache.prefix + "*") if key != cache.generation_key
        ]
        for key in keys:
            cache.client.pexpire(key, 1)
        time.sleep(0.02)
        assert c.catalog.list_assets() == first
        assert all(cache.client.pttl(key) > 1000 for key in keys)
