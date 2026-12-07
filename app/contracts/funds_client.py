from typing import Protocol
from uuid import UUID

from app.common.schemas import AuthContext, Period
from app.services.funds.schemas import FundsCommand, FundsOperationDTO, FundsSummary


class FundsClient(Protocol):
    def list_operations(
        self, portfolio_id: UUID, actor: AuthContext, period: Period | None = None
    ) -> list[FundsOperationDTO]: ...

    def get_funds_summary(
        self, portfolio_id: UUID, actor: AuthContext, period: Period | None = None
    ) -> FundsSummary: ...

    def register_operation(self, data: FundsCommand, actor: AuthContext) -> FundsOperationDTO: ...
