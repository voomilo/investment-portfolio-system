"""One gRPC host owns one service database and calls neighbours only through RPC."""

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from hmac import compare_digest
from importlib import import_module

import grpc
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.common import errors
from app.common.jwt import JwtTokens
from app.common.observability import execution_context
from app.infrastructure.read_cache import RedisReadCache
from app.transport.clients import ClientPool, rpc_secret
from app.transport.codec import decode_request, encode_response
from app.transport.generated import services_pb2 as pb
from app.transport.generated import services_pb2_grpc as bindings
from app.transport.registry import methods, rpc_name

STATUS = {
    "UNAUTHENTICATED": grpc.StatusCode.UNAUTHENTICATED,
    "FORBIDDEN": grpc.StatusCode.PERMISSION_DENIED,
    "NOT_FOUND": grpc.StatusCode.NOT_FOUND,
    "INVALID_INPUT": grpc.StatusCode.INVALID_ARGUMENT,
    "CONFLICT": grpc.StatusCode.ALREADY_EXISTS,
    "FAILED_PRECONDITION": grpc.StatusCode.FAILED_PRECONDITION,
    "SERVICE_UNAVAILABLE": grpc.StatusCode.UNAVAILABLE,
}


class ServiceHost:
    def __init__(self, name, engine, settings, endpoints, session_store, coordinator=None):
        self.name = name
        self.engine = engine
        self.settings = settings
        self.session_store = session_store
        self.pool = ClientPool(settings, endpoints)
        self.coordinator = coordinator
        self.tokens = JwtTokens(settings)
        self.cache = (
            RedisReadCache(settings) if name == "catalog" and hasattr(session_store, "client") else None
        )
        self.server = grpc.server(
            ThreadPoolExecutor(max_workers=16), options=[("grpc.max_receive_message_length", 8 * 1024 * 1024)]
        )
        host = self

        class Servicer:
            def Ping(self, request, context):
                host.authenticate(context)
                return pb.Health(service=name)

        for method, (signature, hints) in methods(name).items():

            def handler(self, request, context, _method=method, _signature=signature, _hints=hints):
                return host.handle(_method, _signature, _hints, request, context)

            setattr(Servicer, rpc_name(method), handler)
        getattr(bindings, "add_" + name.title() + "RpcServicer_to_server")(Servicer(), self.server)

    def authenticate(self, context):
        key = dict(context.invocation_metadata()).get("x-internal-key", "")
        if not compare_digest(key, rpc_secret(self.settings)):
            context.abort(
                grpc.StatusCode.UNAUTHENTICATED,
                json.dumps({"code": "UNAUTHENTICATED", "message": "Недопустимый внутренний вызов"}),
            )

    def service(self, session):
        name = self.name
        cls = name.title()
        repo = getattr(import_module(f"app.services.{name}.repository"), cls + "Repository")(session)
        dependencies = {
            "accounts": lambda: [self.tokens, self.session_store],
            "catalog": lambda: [self.cache],
            "portfolio": lambda: [self.pool.get("catalog")],
            "funds": lambda: [self.pool.get("portfolio")],
            "reports": lambda: [
                self.pool.get("portfolio"),
                self.pool.get("funds"),
                self.pool.get("analytics"),
            ],
            "notifications": lambda: [],
            "analytics": lambda: [self.pool.get("portfolio")],
        }
        service = getattr(import_module(f"app.services.{name}.service"), cls + "Service")(
            repo, *dependencies[name]()
        )
        if name == "portfolio":
            service.funds = self.pool.get("funds")
        return service

    def handle(self, method, signature, hints, request, context):
        self.authenticate(context)
        correlation = dict(context.invocation_metadata()).get("x-correlation-id")
        remaining = context.time_remaining()
        expires = time.monotonic() + remaining if remaining is not None else None
        with execution_context(correlation, expires):
            started = time.monotonic()
            fields = {"service": self.name, "method": method}
            logging.getLogger(__name__).info("rpc.server.start", extra=fields)
            try:
                result = self.execute(method, signature, hints, request, context)
                logging.getLogger(__name__).info(
                    "rpc.server.success",
                    extra={**fields, "duration_ms": round((time.monotonic() - started) * 1000, 2)},
                )
                return result
            finally:
                logging.getLogger(__name__).info(
                    "rpc.server.end",
                    extra={**fields, "duration_ms": round((time.monotonic() - started) * 1000, 2)},
                )

    def execute(self, method, signature, hints, request, context):
        try:
            values = decode_request(request, signature, hints)
            portfolio_id = None
            if (self.name, method) in (("portfolio", "trade"), ("funds", "register_operation")):
                portfolio_id = values["data"].portfolio_id
            lock = self.coordinator(portfolio_id) if self.coordinator and portfolio_id else nullcontext()
            with lock, Session(self.engine) as session:
                if not context.is_active():
                    raise errors.ServiceUnavailableError("Истёк срок RPC до начала операции")
                value = getattr(self.service(session), method)(**values)
                return encode_response(self.name, method, hints["return"], value)
        except errors.DomainError as error:
            logging.getLogger(__name__).warning(
                "rpc.server.rejected", extra={"service": self.name, "method": method, "code": error.code}
            )
            context.abort(
                STATUS.get(error.code, grpc.StatusCode.FAILED_PRECONDITION),
                json.dumps({"code": error.code, "message": str(error)}, ensure_ascii=False),
            )
        except ValidationError:
            context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                json.dumps({"code": "INVALID_INPUT", "message": "Некорректные данные RPC"}),
            )
        except OperationalError:
            logging.getLogger(__name__).exception(
                "rpc.database_unavailable",
                extra={"service": self.name, "method": method, "code": "SERVICE_UNAVAILABLE"},
            )
            context.abort(
                grpc.StatusCode.UNAVAILABLE,
                json.dumps(
                    {"code": "SERVICE_UNAVAILABLE", "message": "Временная ошибка базы данных сервиса"}
                ),
            )
        except Exception:
            logging.getLogger(__name__).exception("RPC service=%s method=%s failed", self.name, method)
            context.abort(
                grpc.StatusCode.INTERNAL,
                json.dumps({"code": "SERVICE_UNAVAILABLE", "message": "Внутренняя ошибка сервиса"}),
            )

    def bind(self, address):
        port = self.server.add_insecure_port(address)
        if not port:
            raise RuntimeError("Cannot bind gRPC " + address)
        return port

    def start(self):
        self.server.start()

    def stop(self):
        self.server.stop(grace=5).wait()
        self.pool.close()
        if self.cache:
            self.cache.close()
