"""Enable with TEST_KAFKA_BOOTSTRAP_SERVERS and TEST_REDIS_URL for the real LR6 stack."""

from uuid import uuid4

import grpc
import pytest
from google.protobuf.empty_pb2 import Empty
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.events.outbox import OutboxPublisher
from app.infrastructure.coordination import PortfolioCoordinator
from app.services.catalog.models import OutboxEvent
from app.transport.generated import services_pb2_grpc
from tests import test_mutations as scenarios


def test_full_lifecycle_through_real_grpc_and_kafka(integrated):
    r, api = integrated
    scenarios.test_complete_investment_lifecycle(api, r)
    assert r.test_events.pending() == 0


def test_real_concurrent_cash_operations(integrated):
    _, api = integrated
    scenarios.test_parallel_withdrawals_and_sales(api)


def test_outbox_not_marked_when_publish_fails(integrated, caplog):
    r, api = integrated
    # Direct RPC still commits the source; only the explicit publisher may mark delivery.
    with r.clients() as clients:
        actor = clients.accounts.validate_session(r.demo_tokens["broker-token"])
        from app.services.catalog.schemas import UpdatePriceCommand
        from scripts.seed import ASSET_ID

        clients.catalog.update_price(UpdatePriceCommand(asset_id=ASSET_ID, new_price="160"), actor)

    def fail(_):
        raise RuntimeError("broker unavailable")

    with pytest.raises(RuntimeError):
        OutboxPublisher("catalog", r.engines["catalog"], fail).publish_once()
    failed = [record for record in caplog.records if record.getMessage() == "outbox.publish_failed"]
    assert failed and len(failed[-1].trace_id) == 32 and failed[-1].event_id
    with Session(r.engines["catalog"]) as session:
        assert (
            session.scalar(
                select(func.count()).select_from(OutboxEvent).where(OutboxEvent.published_at.is_(None))
            )
            > 0
        )
    r.test_events.drain()
    assert r.test_events.pending() == 0


def test_rpc_requires_internal_credentials(integrated):
    r, _ = integrated
    channel = grpc.insecure_channel(r.endpoints["catalog"])
    try:
        with pytest.raises(grpc.RpcError) as error:
            services_pb2_grpc.CatalogRpcStub(channel).Ping(Empty(), timeout=2)
        assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED
    finally:
        channel.close()


def test_repeated_kafka_delivery_does_not_duplicate_notifications(integrated):
    r, api = integrated
    pid = api.portfolio()
    api.funds(pid)
    api.trade(pid)
    from app.common.events import EventDTO
    from app.events.routing import Envelope
    from app.services.notifications.models import Notification
    from app.services.portfolio.models import OutboxEvent as PEvent

    with Session(r.engines["notifications"]) as session:
        before = session.scalar(select(func.count()).select_from(Notification))
    with Session(r.engines["portfolio"]) as session:
        events = [EventDTO.model_validate(e) for e in session.scalars(select(PEvent))]
    for event in events:
        r.test_events.producer.send(Envelope(source="portfolio", event=event))
        r.test_events.producer.send(Envelope(source="portfolio", event=event))
    r.test_events.drain()
    with Session(r.engines["notifications"]) as session:
        assert session.scalar(select(func.count()).select_from(Notification)) == before


def test_independent_funds_replicas_share_distributed_cash_lock(integrated):
    from concurrent.futures import ThreadPoolExecutor

    from app.common.errors import DomainValidationError
    from app.services.funds.schemas import FundsCommand
    from app.transport.clients import GrpcFundsClient
    from app.transport.server import ServiceHost

    r, api = integrated
    pid = api.portfolio()
    api.funds(pid, amount="100")
    coordinator = PortfolioCoordinator(r.session_store.client, r.settings.redis_session_prefix)
    replica = ServiceHost("funds", r.engines["funds"], r.settings, r.endpoints, r.session_store, coordinator)
    port = replica.bind("127.0.0.1:0")
    replica.start()
    channel = grpc.insecure_channel(f"127.0.0.1:{port}")
    try:
        with r.clients() as clients:
            actor = clients.accounts.validate_session(r.demo_tokens["investor-token"])
            adapters = [clients.funds, GrpcFundsClient(channel, r.settings)]

            def withdraw(adapter):
                try:
                    result = adapter.register_operation(
                        FundsCommand(
                            portfolio_id=pid,
                            type="WITHDRAW",
                            amount="100",
                            currency="USD",
                            idempotency_key=str(uuid4()),
                        ),
                        actor,
                    )
                    return result.status
                except DomainValidationError as error:
                    return error.code

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(withdraw, adapters))
            assert sorted(results) == ["COMPLETED", "INVALID_INPUT"], results
            assert clients.funds.get_funds_summary(__import__("uuid").UUID(pid), actor).net_flow == 0
        r.test_events.drain()
    finally:
        channel.close()
        replica.stop()


def test_consumer_retries_without_committing_failed_offset(integrated, monkeypatch):
    from app.common.errors import ServiceUnavailableError
    from app.services.portfolio.schemas import CreatePortfolioCommand
    from app.transport.clients import GrpcAnalyticsClient

    r, _ = integrated
    worker = next(w for w in r.test_events.consumers if w.subscriber == "analytics")
    before = {p: worker.consumer.committed(p) for p in worker.consumer.assignment()}
    with r.clients() as clients:
        actor = clients.accounts.validate_session(r.demo_tokens["investor-token"])
        created = clients.portfolio.create_portfolio(
            CreatePortfolioCommand(name="Retry", base_currency="USD"), actor
        )
    for publisher in r.test_events.publishers:
        publisher.publish_once()

    def unavailable(*args):
        raise ServiceUnavailableError("X unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(GrpcAnalyticsClient, "sync_portfolio", unavailable)
        worker.poll_once(timeout_ms=500)
    assert {p: worker.consumer.committed(p) for p in before} == before
    r.test_events.drain()
    with r.clients() as clients:
        assert clients.analytics.get_portfolio_analytics(created.portfolio_id, actor).current_value == 0


def test_invalid_payload_goes_to_dead_letter_and_does_not_block_stream(integrated):
    from kafka import KafkaConsumer

    r, api = integrated
    producer = r.test_events.producer.producer
    producer.send(
        r.settings.kafka_topic,
        key="invalid",
        value={
            "version": 1,
            "source": "catalog",
            "event": {
                "event_id": str(uuid4()),
                "aggregate_id": str(uuid4()),
                "aggregate_version": 1,
                "event_type": "AssetPriceChanged",
                "created_at": "2026-01-01T00:00:00",
                "payload": {"asset_id": "bad"},
            },
        },
    ).get(timeout=10)
    r.test_events.drain()
    consumer = KafkaConsumer(
        r.settings.kafka_topic + ".dead",
        bootstrap_servers=r.settings.kafka_bootstrap_servers,
        group_id=None,
        auto_offset_reset="earliest",
        consumer_timeout_ms=3000,
        enable_auto_commit=False,
    )
    try:
        messages = list(consumer)
        assert len(messages) == 3  # Each independent subscriber safely quarantines its own poison record.
    finally:
        consumer.close()
    assert api.portfolio()
