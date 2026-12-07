"""Operation policy; ownership checks remain in the service layer."""

from app.common.commands import require_role
from app.common.enums import Role
from app.common.errors import ForbiddenError

PUBLIC_OPERATIONS = frozenset({"register", "login"})
ALL = (Role.INVESTOR, Role.BROKER, Role.ADMIN)
OWNER_READ = (Role.INVESTOR, Role.ADMIN)
OPERATION_ROLES = {
    "me": ALL,
    "assets": ALL,
    "asset_categories": ALL,
    "asset": ALL,
    "trades": ALL,
    "notifications": ALL,
    "mark_notification_read": ALL,
    "my_portfolios": OWNER_READ,
    "portfolio": OWNER_READ,
    "funds_operations": OWNER_READ,
    "portfolio_analytics": OWNER_READ,
    "investment_reports": OWNER_READ,
    "generate_investment_report": OWNER_READ,
    "users": (Role.ADMIN,),
    "manage_asset_category": (Role.ADMIN,),
    "set_user_status": (Role.ADMIN,),
    "add_asset": (Role.BROKER, Role.ADMIN),
    "update_asset_price": (Role.BROKER, Role.ADMIN),
    "create_portfolio": (Role.INVESTOR,),
    "buy_asset": (Role.INVESTOR,),
    "sell_asset": (Role.INVESTOR,),
    "register_funds_operation": (Role.INVESTOR,),
}


def authorize(operation, context):
    if operation in PUBLIC_OPERATIONS:
        return
    actor = context.actor
    roles = OPERATION_ROLES.get(operation)
    if not roles:
        raise ForbiddenError("Операция не разрешена политикой доступа")
    require_role(actor, *roles)
