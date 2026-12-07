"""Typed RPC manifest derived from the explicit Client Protocol contracts."""

import inspect
from importlib import import_module
from typing import get_type_hints

SERVICES = {
    "accounts": "a",
    "catalog": "c",
    "portfolio": "p",
    "funds": "f",
    "reports": "r",
    "notifications": "n",
    "analytics": "x",
}


def methods(name):
    protocol = getattr(import_module(f"app.contracts.{name}_client"), name.title() + "Client")
    return {
        key: (inspect.signature(fn), get_type_hints(fn))
        for key, fn in vars(protocol).items()
        if not key.startswith("_") and inspect.isfunction(fn)
    }


def rpc_name(method):
    return "".join(part.title() for part in method.split("_"))


def message_name(name, method, suffix):
    return name.title() + rpc_name(method) + suffix
