import re
from typing import NewType

import strawberry


def parse_currency(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value):
        raise ValueError("Currency must contain three uppercase letters")
    return value


def parse_long(value):
    if isinstance(value, bool) or not isinstance(value, int) or not -(2**63) <= value < 2**63:
        raise ValueError("Long must be a signed 64-bit integer")
    return value


Currency = NewType("Currency", str)
Long = NewType("Long", int)
SCALAR_MAP = {
    Currency: strawberry.scalar(name="Currency", serialize=parse_currency, parse_value=parse_currency),
    Long: strawberry.scalar(name="Long", serialize=parse_long, parse_value=parse_long),
}
