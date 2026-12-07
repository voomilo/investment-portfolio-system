"""Real synchronous gRPC adapters implementing the service Client Protocols."""

import hashlib
import hmac
import json
import logging
import random
import time
from threading import RLock

import grpc
from google.protobuf.empty_pb2 import Empty

from app.common import errors
from app.common.observability import current_trace, deadline, execution_context
from app.transport.codec import decode_response, encode_request
from app.transport.generated import services_pb2_grpc as bindings
from app.transport.registry import SERVICES, methods, rpc_name

ERRORS = {
    cls.code: cls
    for cls in vars(errors).values()
    if isinstance(cls, type) and issubclass(cls, errors.DomainError)
}


def rpc_secret(settings):
    return hmac.new(
        settings.jwt_secret.get_secret_value().encode(), b"portfolio/internal-rpc/v1", hashlib.sha256
    ).hexdigest()


# Explicit policy: unkeyed writes are never replayed after an ambiguous response.
IDEMPOTENT_WRITES = {
    ("portfolio", "trade"),
    ("funds", "register_operation"),
    ("notifications", "mark_read"),
    ("notifications", "receive"),
    ("analytics", "sync_asset"),
    ("analytics", "sync_portfolio"),
    ("analytics", "record_activity"),
}
TRANSIENT = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED}
logger = logging.getLogger(__name__)


def can_retry(service, method):
    return (
        method == "ping"
        or method == "validate_session"
        or method == "outbox_events"
        or method.startswith(("get_", "list_", "resolve_"))
        or (service, method) in IDEMPOTENT_WRITES
    )


def domain_error(error):
    try:
        detail = json.loads(error.details())
        return ERRORS.get(detail["code"], errors.ServiceUnavailableError)(detail["message"])
    except (ValueError, KeyError, TypeError):
        return errors.ServiceUnavailableError("Ошибка или таймаут межсервисного вызова")


class RpcClient:
    service_name = ""

    def __init__(self, channel, settings):
        self.channel = channel
        self.stub = getattr(bindings, self.service_name.title() + "RpcStub")(channel)
        self.timeout = settings.grpc_timeout_seconds
        self.settings = settings
        self.metadata = (("x-internal-key", rpc_secret(settings)),)

    def _request(self, method, request, call):
        started = time.monotonic()
        parent = deadline.get()
        expires = min(started + self.timeout, parent) if parent is not None else started + self.timeout
        allowed = self.settings.grpc_retry_attempts if can_retry(self.service_name, method) else 1
        last = errors.ServiceUnavailableError("Исчерпан общий timeout межсервисного вызова")
        with execution_context(current_trace(), expires):
            metadata = self.metadata + (("x-correlation-id", current_trace()),)
            for attempt in range(1, allowed + 1):
                remaining = expires - time.monotonic()
                if remaining <= 0:
                    break
                fields = {"service": self.service_name, "method": method, "attempt": attempt}
                logger.info("rpc.start", extra=fields)
                attempt_started = time.monotonic()
                try:
                    response = call(
                        request,
                        timeout=min(remaining, self.settings.grpc_attempt_timeout_seconds),
                        metadata=metadata,
                    )
                except grpc.RpcError as error:
                    last = domain_error(error)
                    fields.update(
                        code=last.code, duration_ms=round((time.monotonic() - attempt_started) * 1000, 2)
                    )
                    transient = error.code() in TRANSIENT and isinstance(last, errors.ServiceUnavailableError)
                    if not transient or attempt == allowed:
                        logger.warning("rpc.failed", extra=fields)
                        raise last from None
                    delay = min(
                        self.settings.retry_max_seconds,
                        self.settings.retry_initial_seconds * 2 ** (attempt - 1),
                    ) * random.uniform(0.5, 1)
                    if time.monotonic() + delay >= expires:
                        break
                    fields["delay_ms"] = round(delay * 1000, 2)
                    logger.warning("rpc.retry", extra=fields)
                    time.sleep(delay)
                else:
                    fields["duration_ms"] = round((time.monotonic() - attempt_started) * 1000, 2)
                    logger.info("rpc.success", extra=fields)
                    return response
            logger.warning(
                "rpc.budget_exhausted",
                extra={
                    "service": self.service_name,
                    "method": method,
                    "code": last.code,
                    "duration_ms": round((time.monotonic() - started) * 1000, 2),
                },
            )
            raise last

    def ping(self):
        return self._request("ping", Empty(), self.stub.Ping).service

    def _call(self, method, signature, hints, args, kwargs):
        bound = signature.bind(self, *args, **kwargs)
        bound.apply_defaults()
        values = {key: value for key, value in bound.arguments.items() if key != "self"}
        request = encode_request(self.service_name, method, hints, values)
        response = self._request(method, request, getattr(self.stub, rpc_name(method)))
        return decode_response(response, hints["return"])


def adapter(service):
    cls = type("Grpc" + service.title() + "Client", (RpcClient,), {"service_name": service})
    for name, (signature, hints) in methods(service).items():

        def invoke(self, *args, _name=name, _signature=signature, _hints=hints, **kwargs):
            return self._call(_name, _signature, _hints, args, kwargs)

        invoke.__name__ = name
        invoke.__signature__ = signature
        setattr(cls, name, invoke)
    return cls


for _service in SERVICES:
    globals()["Grpc" + _service.title() + "Client"] = adapter(_service)


class ClientPool:
    def __init__(self, settings, endpoints=None):
        self.settings = settings
        self.endpoints = endpoints if endpoints is not None else settings.grpc_endpoints
        self.lock = RLock()
        self.channels = {}
        self.adapters = {}

    def get(self, name):
        with self.lock:
            target = self.endpoints[name]
            if name not in self.adapters or self.channels[name][0] != target:
                if name in self.channels:
                    self.channels[name][1].close()
                channel = grpc.insecure_channel(
                    target, options=[("grpc.max_receive_message_length", 8 * 1024 * 1024)]
                )
                self.channels[name] = (target, channel)
                self.adapters[name] = globals()["Grpc" + name.title() + "Client"](channel, self.settings)
            return self.adapters[name]

    def close(self):
        for _, channel in self.channels.values():
            channel.close()
