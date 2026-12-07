from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.common.commands import require_investor
from app.common.database import utcnow
from app.common.enums import Role
from app.common.errors import ConflictError, DomainValidationError, ForbiddenError, NotFoundError
from app.common.finance import calculate_valuation, position_value, same_currency
from app.common.schemas import AuthContext, Page, PageResult
from app.contracts.catalog_client import CatalogClient
from app.contracts.funds_client import FundsClient
from app.services.portfolio.models import Portfolio, PortfolioPosition, Trade
from app.services.portfolio.schemas import (
    PortfolioAccess,
    PortfolioDTO,
    PortfolioSnapshot,
    PositionDTO,
    TradeDTO,
    TradeFilter,
    TradeResultDTO,
    TradeSort,
    TradingSummary,
)


class PortfolioService:
    def __init__(self, repository, catalog: CatalogClient):
        self.repository = repository
        self.catalog = catalog
        # Bound once in the composition root after F receives its P client.
        self.funds: FundsClient | None = None

    def validate_portfolio_access(self, portfolio_id, actor):
        if actor.status != "ACTIVE" or actor.role == Role.BROKER:
            raise ForbiddenError("Нет права на чтение портфеля")
        row = self.repository.get(portfolio_id)
        if not row:
            raise NotFoundError("Портфель не найден")
        if actor.role != Role.ADMIN and (
            not actor.investor_id
            or row.investor_id != actor.investor_id
            or row.owner_user_id != actor.user_id
        ):
            raise ForbiddenError("Портфель принадлежит другому инвестору")
        # Access check deliberately does not call F; F can safely call this method.
        return PortfolioAccess(
            investor_id=row.investor_id,
            owner_user_id=row.owner_user_id,
            base_currency=row.base_currency,
            portfolio_status=row.status,
        )

    def get_positions(self, portfolio_id, actor):
        access = self.validate_portfolio_access(portfolio_id, actor)
        rows = self.repository.positions(portfolio_id)
        assets = {a.asset_id: a for a in self.catalog.get_assets([p.asset_id for p in rows])}
        results = []
        for row in rows:
            if row.asset_id not in assets:
                raise DomainValidationError("Для позиции отсутствует актив в каталоге")
            asset = assets[row.asset_id]
            same_currency(asset.currency, access.base_currency)
            result = PositionDTO.model_validate(row)
            result.last_price = asset.current_price
            result.last_price_version = asset.price_version
            result.updated_at = max(result.updated_at, asset.updated_at)
            results.append(result)
        return results

    def get_portfolio(self, portfolio_id, actor):
        self.validate_portfolio_access(portfolio_id, actor)
        result = PortfolioDTO.model_validate(self.repository.get(portfolio_id))
        positions = self.get_positions(portfolio_id, actor)
        trades = self.repository.completed_trades(portfolio_id)
        for trade in trades:
            same_currency(trade.currency, result.base_currency)
        if self.funds is None:
            raise RuntimeError("FundsClient was not bound")
        funds = self.funds.get_funds_summary(portfolio_id, actor)
        same_currency(funds.currency, result.base_currency)
        valuation = calculate_valuation(
            sum((position_value(p.quantity, p.last_price) for p in positions), Decimal(0)),
            sum(
                (position_value(t.quantity, t.deal_price) for t in trades if t.trade_type == "BUY"),
                Decimal(0),
            ),
            sum(
                (position_value(t.quantity, t.deal_price) for t in trades if t.trade_type == "SELL"),
                Decimal(0),
            ),
            funds.deposits,
            funds.withdrawals,
        )
        result.current_value = valuation.current_value
        result.current_return = valuation.return_rate
        result.updated_at = max([result.updated_at, funds.updated_at] + [p.updated_at for p in positions])
        return result

    def list_portfolios(self, actor):
        if actor.role == Role.BROKER or actor.status != "ACTIVE":
            raise ForbiddenError("Брокеру недоступен список портфелей")
        if actor.role == Role.INVESTOR and not actor.investor_id:
            return []
        rows = self.repository.list(
            actor.investor_id if actor.role == Role.INVESTOR else None,
            actor.user_id if actor.role == Role.INVESTOR else None,
        )
        return [self.get_portfolio(p.portfolio_id, actor) for p in rows]

    def list_trades(self, portfolio_id, actor, filter=None, sort=None, page=None):
        broker_id = None
        if actor.status != "ACTIVE":
            raise ForbiddenError("Пользователь неактивен")
        if actor.role == Role.BROKER:
            if not actor.broker_id:
                raise ForbiddenError("Профиль брокера отсутствует")
            if not self.repository.get(portfolio_id):
                raise NotFoundError("Портфель не найден")
            broker_id = actor.broker_id
        else:
            self.validate_portfolio_access(portfolio_id, actor)
        page = page or Page()
        rows, total = self.repository.trades(
            portfolio_id, filter or TradeFilter(), sort or TradeSort(), page, broker_id
        )
        return PageResult[TradeDTO](
            items=[TradeDTO.model_validate(t) for t in rows], total_count=total, page=page
        )

    def resolve_portfolio_currencies(self, portfolio_ids):
        """Trusted migration-only reference lookup, not a user query."""
        return self.repository.portfolio_currencies(portfolio_ids)

    def _owner_actor(self, row):
        # Internal valuation capability; never accepts an investor ID from GraphQL.
        return AuthContext(
            user_id=row.owner_user_id, investor_id=row.investor_id, role=Role.INVESTOR, status="ACTIVE"
        )

    def create_portfolio(self, data, actor):
        require_investor(actor)
        with self.repository.atomic():
            row = self.repository.add(
                Portfolio(
                    investor_id=actor.investor_id,
                    owner_user_id=actor.user_id,
                    name=data.name,
                    base_currency=data.base_currency,
                    status="ACTIVE",
                    current_value=0,
                    current_return=None,
                    valuation_version=1,
                    updated_at=utcnow(),
                )
            )
            self.repository.emit(
                "PortfolioCreated",
                row.portfolio_id,
                row.valuation_version,
                {
                    "portfolio_id": row.portfolio_id,
                    "owner_user_id": row.owner_user_id,
                    "investor_id": row.investor_id,
                    "base_currency": row.base_currency,
                },
            )
            result = PortfolioDTO.model_validate(row)
        return result

    def get_trading_summary(self, portfolio_id, actor):
        self.validate_portfolio_access(portfolio_id, actor)
        trades = self.repository.completed_trades(portfolio_id)
        return TradingSummary(
            purchases=sum(
                (position_value(t.quantity, t.deal_price) for t in trades if t.trade_type == "BUY"),
                Decimal(0),
            ),
            sales=sum(
                (position_value(t.quantity, t.deal_price) for t in trades if t.trade_type == "SELL"),
                Decimal(0),
            ),
        )

    def _save_valuation(self, row, actor):
        old_value, old_return = row.current_value, row.current_return
        result = self.get_portfolio(row.portfolio_id, actor)
        if result.current_value >= Decimal("1e18"):
            raise DomainValidationError("Превышена максимальная стоимость портфеля")
        for position in self.get_positions(row.portfolio_id, actor):
            stored = self.repository.position(row.portfolio_id, position.asset_id)
            stored.last_price = position.last_price
            stored.last_price_version = position.last_price_version
            stored.updated_at = utcnow()
        row.current_value = result.current_value
        row.current_return = result.current_return
        row.valuation_version += 1
        row.updated_at = utcnow()
        payload = {
            "portfolio_id": row.portfolio_id,
            "owner_user_id": row.owner_user_id,
            "currency": row.base_currency,
            "old_value": old_value,
            "new_value": row.current_value,
            "old_return": old_return,
            "new_return": row.current_return,
        }
        if old_value != row.current_value:
            self.repository.emit("PortfolioValueChanged", row.portfolio_id, row.valuation_version, payload)
        if old_return != row.current_return:
            self.repository.emit("PortfolioReturnChanged", row.portfolio_id, row.valuation_version, payload)

    def refresh_valuation(self, portfolio_id, actor):
        self.validate_portfolio_access(portfolio_id, actor)
        with self.repository.atomic():
            row = self.repository.lock_portfolio(portfolio_id)
            self._save_valuation(row, actor)
        return self.get_snapshot(portfolio_id, actor)

    def refresh_for_asset(self, asset_id):
        # Trusted background processing after an authorised C price update.
        rows = [(r.portfolio_id, self._owner_actor(r)) for r in self.repository.affected(asset_id)]
        return [self.refresh_valuation(pid, owner) for pid, owner in rows]

    def get_snapshot(self, portfolio_id, actor):
        return PortfolioSnapshot(
            portfolio=self.get_portfolio(portfolio_id, actor),
            positions=self.get_positions(portfolio_id, actor),
            trades=[TradeDTO.model_validate(t) for t in self.repository.completed_trades(portfolio_id)],
        )

    def trade(self, kind, data, actor):
        require_investor(actor)
        self.validate_portfolio_access(data.portfolio_id, actor)
        with self.repository.atomic():
            row = self.repository.lock_portfolio(data.portfolio_id)
            self.validate_portfolio_access(row.portfolio_id, actor)
            previous = self.repository.by_operation(data.operation_id)
            if previous:
                if (previous.portfolio_id, previous.asset_id, previous.trade_type, previous.quantity) != (
                    data.portfolio_id,
                    data.asset_id,
                    kind,
                    data.quantity,
                ):
                    raise ConflictError("operationId уже использован с другими параметрами")
                result = TradeResultDTO(
                    trade=TradeDTO.model_validate(previous),
                    position=PositionDTO.model_validate(
                        self.repository.position(row.portfolio_id, previous.asset_id)
                    ),
                    portfolio=self.get_portfolio(row.portfolio_id, actor),
                )
            else:
                if row.status != "ACTIVE":
                    raise DomainValidationError("Портфель закрыт")
                asset = self.catalog.get_asset(data.asset_id)
                same_currency(asset.currency, row.base_currency)
                if asset.status != "ACTIVE" or asset.current_price <= 0:
                    raise DomainValidationError("Инструмент недоступен для сделки")
                if kind == "BUY" and not asset.category.is_active:
                    raise DomainValidationError("Категория инструмента неактивна")
                amount = position_value(data.quantity, asset.current_price)
                if amount <= 0 or amount >= Decimal("1e18"):
                    raise DomainValidationError("Недопустимая сумма сделки")
                position = self.repository.position(row.portfolio_id, data.asset_id)
                if kind == "SELL" and (not position or position.quantity < data.quantity):
                    raise DomainValidationError("Недостаточно актива для продажи")
                if kind == "BUY":
                    funds = self.funds.get_funds_summary(row.portfolio_id, actor)
                    totals = self.get_trading_summary(row.portfolio_id, actor)
                    if funds.net_flow - totals.purchases + totals.sales < amount:
                        raise DomainValidationError("Недостаточно денег для покупки")
                    if position is None:
                        position = self.repository.add(
                            PortfolioPosition(
                                portfolio_id=row.portfolio_id,
                                asset_id=data.asset_id,
                                quantity=0,
                                avg_price=0,
                                last_price=asset.current_price,
                                last_price_version=asset.price_version,
                                updated_at=utcnow(),
                            )
                        )
                    with localcontext() as ctx:
                        ctx.prec = 64
                        quantity = position.quantity + data.quantity
                        if quantity >= Decimal("1e16"):
                            raise DomainValidationError("Превышено максимальное количество актива")
                        position.avg_price = (
                            (position.quantity * position.avg_price + data.quantity * asset.current_price)
                            / quantity
                        ).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)
                        position.quantity = quantity
                else:
                    position.quantity -= data.quantity
                position.last_price = asset.current_price
                position.last_price_version = asset.price_version
                position.updated_at = utcnow()
                deal = self.repository.add(
                    Trade(
                        portfolio_id=row.portfolio_id,
                        asset_id=data.asset_id,
                        trade_type=kind,
                        quantity=data.quantity,
                        deal_price=asset.current_price,
                        currency=asset.currency,
                        broker_id=None,
                        status="COMPLETED",
                        operation_id=data.operation_id,
                        occurred_at=utcnow(),
                    )
                )
                self._save_valuation(row, actor)
                self.repository.emit(
                    "TradeRegistered",
                    row.portfolio_id,
                    row.valuation_version,
                    {
                        "deal_id": deal.deal_id,
                        "portfolio_id": row.portfolio_id,
                        "asset_id": asset.asset_id,
                        "trade_type": kind,
                        "quantity": deal.quantity,
                        "price": deal.deal_price,
                        "amount": amount,
                        "currency": deal.currency,
                    },
                )
                self.repository.emit(
                    "PositionChanged",
                    row.portfolio_id,
                    row.valuation_version,
                    {
                        "portfolio_id": row.portfolio_id,
                        "asset_id": asset.asset_id,
                        "quantity": position.quantity,
                        "avg_price": position.avg_price,
                    },
                )
                result = TradeResultDTO(
                    trade=TradeDTO.model_validate(deal),
                    position=PositionDTO.model_validate(position),
                    portfolio=PortfolioDTO.model_validate(row),
                )
        return result

    def outbox_events(self, aggregate_id):
        return self.repository.outbox_events(aggregate_id)
