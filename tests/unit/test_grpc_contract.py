from pathlib import Path
from uuid import uuid4

import grpc
import pytest

from app.common.config import Settings
from app.common.errors import ServiceUnavailableError
from app.transport.clients import GrpcCatalogClient
from app.transport.generated import services_pb2
from app.transport.registry import SERVICES, methods, rpc_name
from scripts.generate_proto import contract_text
from tests.fakes import TEST_SECRET


def test_all_protocol_methods_have_complete_protobuf_messages():
    assert Path("app/transport/generated/services.proto").read_text(encoding="utf-8") == contract_text()
    for name in SERVICES:
        service = services_pb2.DESCRIPTOR.services_by_name[name.title() + "Rpc"]
        assert set(service.methods_by_name) == {"Ping"} | {rpc_name(key) for key in methods(name)}
        for key, (signature, _) in methods(name).items():
            assert set(service.methods_by_name[rpc_name(key)].input_type.fields_by_name) == set(
                signature.parameters
            ) - {"self"}


def test_unavailable_grpc_does_not_fall_back_to_local_service():
    settings = Settings(_env_file=None, jwt_secret=TEST_SECRET, grpc_timeout_seconds=0.2)
    channel = grpc.insecure_channel("127.0.0.1:1")
    try:
        with pytest.raises(ServiceUnavailableError):
            GrpcCatalogClient(channel, settings).get_asset(uuid4())
    finally:
        channel.close()
