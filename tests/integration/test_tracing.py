import io
import json
import logging
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.observability import JsonFormatter
from app.services.portfolio.models import OutboxEvent


def test_http_grpc_kafka_share_persisted_correlation(integrated, caplog):
    r, api = integrated
    trace = uuid4().hex
    token = r.demo_tokens["investor-token"]
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    caplog.set_level(logging.INFO)
    logging.getLogger().addHandler(handler)
    try:
        response = api.client.post(
            "/graphql",
            json={"query": 'mutation{createPortfolio(input:{name:"Trace proof",baseCurrency:"USD"}){id}}'},
            headers={"Authorization": f"Bearer {token}", "X-Correlation-ID": trace},
        )
        assert response.headers["X-Correlation-ID"] == trace
        result = response.json()
        assert "errors" not in result, result
        pid = UUID(result["data"]["createPortfolio"]["id"])
        r.test_events.drain()
        with Session(r.engines["portfolio"]) as session:
            event = session.scalar(
                select(OutboxEvent).where(
                    OutboxEvent.aggregate_id == pid, OutboxEvent.event_type == "PortfolioCreated"
                )
            )
            assert event.correlation_id == trace
            event_id = str(event.event_id)
        records = [json.loads(line) for line in stream.getvalue().splitlines()]
        matching = [record for record in records if record["trace_id"] == trace]
        assert any(record["message"] == "graphql.start" for record in matching)
        assert any(
            record["message"] == "rpc.server.success" and record.get("service") == "portfolio"
            for record in matching
        )
        assert any(
            record["message"] == "outbox.acknowledged" and record.get("event_id") == event_id
            for record in matching
        )
        assert any(
            record["message"] == "kafka.consume.success"
            and record.get("subscriber") == "analytics"
            and record.get("event_id") == event_id
            for record in matching
        )
        assert any(
            record["message"] == "rpc.server.success" and record.get("service") == "analytics"
            for record in matching
        )
        assert token not in stream.getvalue()
        assert "demo-password" not in stream.getvalue()
    finally:
        logging.getLogger().removeHandler(handler)


def test_errors_return_safe_correlation_for_diagnostics(client):
    response = client.post(
        "/graphql", json={"query": "{me{id}}"}, headers={"X-Correlation-ID": "invalid-header"}
    )
    trace = response.headers["X-Correlation-ID"]
    assert UUID(trace).hex == trace
    assert response.json()["errors"][0]["extensions"]["correlationId"] == trace
