from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.common.enums import Role
from app.common.errors import ForbiddenError

CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Quantity = Annotated[Decimal, Field(gt=0, max_digits=24, decimal_places=8, allow_inf_nan=False)]
Price = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=8, allow_inf_nan=False)]
InitialPrice = Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=8, allow_inf_nan=False)]
Amount = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=2, allow_inf_nan=False)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


def require_role(actor, *roles):
    if actor.status != "ACTIVE" or actor.role not in roles:
        raise ForbiddenError("Недостаточно прав для операции")


def require_investor(actor):
    require_role(actor, Role.INVESTOR)
    if actor.investor_id is None:
        raise ForbiddenError("Для операции нужен профиль инвестора")
