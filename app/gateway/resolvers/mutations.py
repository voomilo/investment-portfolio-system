import strawberry
from strawberry.types import Info

from app.gateway import inputs
from app.gateway import types as gql
from app.gateway.resolvers import mapping
from app.gateway.resolvers.queries import boundary, convert, convert_period, parse_id
from app.services.accounts.schemas import LoginCommand, RegisterCommand, StatusCommand
from app.services.catalog.schemas import AddAssetCommand, CategoryCommand, UpdatePriceCommand
from app.services.funds.schemas import FundsCommand
from app.services.portfolio.schemas import CreatePortfolioCommand, TradeCommand


@strawberry.type
class Mutation:
    @strawberry.mutation
    @boundary
    def register(self, info: Info, input: inputs.RegisterInput) -> gql.AuthPayload:
        result = info.context.commands.register(convert(RegisterCommand, input))
        return gql.AuthPayload(session_token=result.session_token, user=mapping.user(result.user))

    @strawberry.mutation
    @boundary
    def login(self, info: Info, input: inputs.LoginInput) -> gql.AuthPayload:
        result = info.context.commands.login(convert(LoginCommand, input))
        return gql.AuthPayload(session_token=result.session_token, user=mapping.user(result.user))

    @strawberry.mutation
    @boundary
    def create_portfolio(self, info: Info, input: inputs.CreatePortfolioInput) -> gql.Portfolio:
        ctx = info.context
        return mapping.portfolio(
            ctx.commands.create_portfolio(convert(CreatePortfolioCommand, input), ctx.actor)
        )

    @strawberry.mutation
    @boundary
    def add_asset(self, info: Info, input: inputs.AddAssetInput) -> gql.Asset:
        ctx = info.context
        return mapping.asset(ctx.commands.add_asset(convert(AddAssetCommand, input), ctx.actor))

    @strawberry.mutation
    @boundary
    def update_asset_price(self, info: Info, input: inputs.UpdateAssetPriceInput) -> gql.Asset:
        ctx = info.context
        return mapping.asset(ctx.commands.update_price(convert(UpdatePriceCommand, input), ctx.actor))

    @strawberry.mutation
    @boundary
    def buy_asset(self, info: Info, input: inputs.TradeInput) -> gql.TradeResult:
        return trade_result(info, "BUY", input)

    @strawberry.mutation
    @boundary
    def sell_asset(self, info: Info, input: inputs.TradeInput) -> gql.TradeResult:
        return trade_result(info, "SELL", input)

    @strawberry.mutation
    @boundary
    def register_funds_operation(self, info: Info, input: inputs.FundsOperationInput) -> gql.FundsOperation:
        ctx = info.context
        return mapping.operation(ctx.commands.register_operation(convert(FundsCommand, input), ctx.actor))

    @strawberry.mutation
    @boundary
    def generate_investment_report(
        self, info: Info, input: inputs.GenerateReportInput
    ) -> gql.InvestmentReport:
        ctx = info.context
        return mapping.report(
            ctx.commands.generate_report(
                parse_id(input.portfolio_id), convert_period(input.period), ctx.actor
            )
        )

    @strawberry.mutation
    @boundary
    def mark_notification_read(self, info: Info, notification_id: strawberry.ID) -> gql.Notification:
        ctx = info.context
        return mapping.notification(ctx.clients.notifications.mark_read(parse_id(notification_id), ctx.actor))

    @strawberry.mutation
    @boundary
    def set_user_status(self, info: Info, input: inputs.SetUserStatusInput) -> gql.User:
        ctx = info.context
        return mapping.user(ctx.clients.accounts.set_user_status(convert(StatusCommand, input), ctx.actor))

    @strawberry.mutation
    @boundary
    def manage_asset_category(self, info: Info, input: inputs.AssetCategoryInput) -> gql.AssetCategory:
        ctx = info.context
        result = ctx.clients.catalog.manage_category(convert(CategoryCommand, input), ctx.actor)
        return gql.AssetCategory(
            id=str(result.category_id),
            name=result.name,
            description=result.description,
            is_active=result.is_active,
        )


def trade_result(info, kind, input):
    ctx = info.context
    result = ctx.commands.trade(kind, convert(TradeCommand, input), ctx.actor)
    asset = ctx.clients.catalog.get_asset(result.trade.asset_id)
    return gql.TradeResult(
        trade=mapping.trade(result.trade, asset),
        position=mapping.position(result.position, asset),
        portfolio=mapping.portfolio(result.portfolio),
    )
