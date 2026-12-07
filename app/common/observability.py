"""Safe structured logs and a correlation/deadline context across HTTP, gRPC and Kafka."""

import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from traceback import extract_tb
from uuid import UUID, uuid4

trace_id = ContextVar("trace_id", default="-")
deadline = ContextVar("deadline", default=None)


def normalize_trace(value=None):
    try:
        return UUID(str(value)).hex
    except (ValueError, TypeError, AttributeError):
        return uuid4().hex


def current_trace():
    value = trace_id.get()
    return value if value != "-" else uuid4().hex


@contextmanager
def execution_context(correlation_id=None, expires_at=None):
    trace_token = trace_id.set(normalize_trace(correlation_id))
    deadline_token = deadline.set(expires_at)
    try:
        yield trace_id.get()
    finally:
        deadline.reset(deadline_token)
        trace_id.reset(trace_token)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        data = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "component": record.name,
            "message": record.getMessage(),
            "trace_id": getattr(record, "trace_id", trace_id.get()),
        }
        for key in (
            "service",
            "method",
            "attempt",
            "duration_ms",
            "event_id",
            "event_type",
            "source",
            "subscriber",
            "partition",
            "offset",
            "code",
            "operation",
            "cache",
            "delay_ms",
        ):
            if hasattr(record, key):
                data[key] = getattr(record, key)
        if record.exc_info:
            data["error_type"] = record.exc_info[0].__name__
            data["stack"] = [
                {"file": f.filename, "line": f.lineno, "function": f.name}
                for f in extract_tb(record.exc_info[2])
            ]
        return json.dumps(data, ensure_ascii=False, default=str)


def configure_logging():
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    for name in ("kafka", "httpx", "httpcore", "sqlalchemy.engine"):
        logging.getLogger(name).setLevel(logging.WARNING)
