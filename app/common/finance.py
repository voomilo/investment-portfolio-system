"""Pure Decimal arithmetic shared by P and X, with no persistence or cross-service reads."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

from pydantic import BaseModel

from app.common.errors import DomainValidationError

ZERO = Decimal(0)


def money(value: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 64
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def position_value(quantity: Decimal, price: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 64
        return money(quantity * price)


def same_currency(actual: str, expected: str) -> None:
    if actual != expected:
        raise DomainValidationError("Валюта актива или операции должна совпадать с базовой валютой портфеля")


class Valuation(BaseModel):
    current_value: Decimal
    investment_base: Decimal
    cash_balance: Decimal
    net_asset_value: Decimal
    financial_result: Decimal
    return_rate: Decimal | None


def calculate_valuation(
    value: Decimal, purchases: Decimal, sales: Decimal, deposits: Decimal, withdrawals: Decimal
) -> Valuation:
    with localcontext() as ctx:
        ctx.prec = 64
        value = money(value)
        base = money(deposits - withdrawals)
        cash = money(base - purchases + sales)
        nav = money(value + cash)
        profit = money(nav - base)
        rate = (profit / base).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP) if base > 0 else None
        return Valuation(
            current_value=value,
            investment_base=base,
            cash_balance=cash,
            net_asset_value=nav,
            financial_result=profit,
            return_rate=rate,
        )
