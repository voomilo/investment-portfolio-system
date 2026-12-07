from datetime import datetime
from decimal import Decimal

from app.common.commands import require_investor
from app.common.database import utcnow
from app.common.errors import ConflictError, DomainValidationError
from app.common.finance import money, same_currency
from app.contracts.portfolio_client import PortfolioClient
from app.services.funds.models import FundsOperation
from app.services.funds.schemas import FundsOperationDTO, FundsSummary


class FundsService:
    def __init__(self, repository, portfolio: PortfolioClient):
        self.repository = repository
        self.portfolio = portfolio

    def list_operations(self, portfolio_id, actor, period=None):
        access = self.portfolio.validate_portfolio_access(portfolio_id, actor)
        rows = self.repository.list(portfolio_id, period)
        for row in rows:
            same_currency(row.currency, access.base_currency)
        return [FundsOperationDTO.model_validate(row) for row in rows]

    def get_funds_summary(self, portfolio_id, actor, period=None):
        access = self.portfolio.validate_portfolio_access(portfolio_id, actor)
        rows = self.list_operations(portfolio_id, actor, period)
        completed = [r for r in rows if r.status == "COMPLETED"]
        deposits = sum((r.amount for r in completed if r.operation_type == "DEPOSIT"), Decimal(0))
        withdrawals = sum((r.amount for r in completed if r.operation_type == "WITHDRAW"), Decimal(0))
        return FundsSummary(
            deposits=deposits,
            withdrawals=withdrawals,
            net_flow=deposits - withdrawals,
            currency=access.base_currency,
            updated_at=max((r.occurred_at for r in completed), default=datetime.min),
        )

    def register_operation(self, data, actor):
        require_investor(actor)
        access = self.portfolio.validate_portfolio_access(data.portfolio_id, actor)
        same_currency(data.currency, access.base_currency)
        with self.repository.atomic():
            previous = self.repository.by_key(data.idempotency_key)
            if previous:
                if (
                    previous.portfolio_id,
                    previous.actor_user_id,
                    previous.operation_type,
                    previous.amount,
                    previous.currency,
                ) != (data.portfolio_id, actor.user_id, data.type, data.amount, data.currency):
                    raise ConflictError("idempotencyKey уже использован с другими параметрами")
                result = FundsOperationDTO.model_validate(previous)
            else:
                if access.portfolio_status != "ACTIVE":
                    raise DomainValidationError("Портфель закрыт")
                if data.type == "WITHDRAW":
                    funds = self.get_funds_summary(data.portfolio_id, actor)
                    trades = self.portfolio.get_trading_summary(data.portfolio_id, actor)
                    if funds.net_flow - trades.purchases + trades.sales < data.amount:
                        raise DomainValidationError("Недостаточно свободных денег для вывода")
                row = self.repository.add(
                    FundsOperation(
                        portfolio_id=data.portfolio_id,
                        actor_user_id=actor.user_id,
                        operation_type=data.type,
                        amount=money(data.amount),
                        currency=data.currency,
                        status="COMPLETED",
                        idempotency_key=data.idempotency_key,
                        occurred_at=utcnow(),
                    )
                )
                self.repository.emit(
                    "FundsDeposited" if data.type == "DEPOSIT" else "FundsWithdrawn",
                    row.operation_id,
                    1,
                    {
                        "operation_id": row.operation_id,
                        "portfolio_id": row.portfolio_id,
                        "amount": row.amount,
                        "currency": row.currency,
                    },
                )
                result = FundsOperationDTO.model_validate(row)
        return result
