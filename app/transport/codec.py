"""Exact DTO serialization via typed protobuf messages (no JSON-RPC envelope)."""

import types
from typing import Annotated, Union, get_args, get_origin

from google.protobuf.json_format import MessageToDict, ParseDict
from pydantic import BaseModel, TypeAdapter

from app.transport.generated import services_pb2 as pb
from app.transport.registry import message_name


def hydrate(annotation, value):
    """Restore explicit nulls omitted by protobuf JSON for nullable required DTO fields."""
    origin = get_origin(annotation)
    if origin is Annotated:
        return hydrate(get_args(annotation)[0], value)
    if origin in (Union, types.UnionType):
        if value is None:
            return None
        return hydrate(next(t for t in get_args(annotation) if t is not type(None)), value)
    if origin is list:
        return [hydrate(get_args(annotation)[0], item) for item in value]
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        value = dict(value)
        for key, field in annotation.model_fields.items():
            if key in value:
                value[key] = hydrate(field.annotation, value[key])
            elif type(None) in get_args(field.annotation):
                value[key] = None
        return value
    return value


def encode_request(service, method, hints, values):
    message = getattr(pb, message_name(service, method, "Request"))()
    data = {
        key: TypeAdapter(hints[key]).dump_python(value, mode="json")
        for key, value in values.items()
        if value is not None
    }
    return ParseDict(data, message)


def decode_request(message, signature, hints):
    data = MessageToDict(message, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)
    return {
        key: TypeAdapter(hints[key]).validate_python(
            hydrate(hints[key], data[key])
            if key in data
            else (param.default if param.default is not param.empty else None)
        )
        for key, param in signature.parameters.items()
        if key != "self"
    }


def encode_response(service, method, result_type, value):
    message = getattr(pb, message_name(service, method, "Response"))()
    if value is not None:
        ParseDict({"value": TypeAdapter(result_type).dump_python(value, mode="json")}, message)
    return message


def decode_response(message, result_type):
    if result_type is type(None):
        return None
    data = MessageToDict(message, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)
    optional = get_origin(result_type) in (Union, types.UnionType) and type(None) in get_args(result_type)
    if optional and "value" not in data:
        return None
    return TypeAdapter(result_type).validate_python(hydrate(result_type, data["value"]))
