from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.common.commands import Amount, Command, CurrencyCode
from app.common.schemas import DTO


class FundsOperationDTO(DTO):
    operation_id: UUID
    portfolio_id: UUID
    operation_type: str
    amount: Decimal
    currency: str
    status: str
    occurred_at: datetime


class FundsSummary(DTO):
    deposits: Decimal
    withdrawals: Decimal
    net_flow: Decimal
    currency: str
    updated_at: datetime


class FundsCommand(Command):
    portfolio_id: UUID
    type: Literal["DEPOSIT", "WITHDRAW"]
    amount: Amount
    currency: CurrencyCode
    idempotency_key: str = Field(min_length=1, max_length=100)
