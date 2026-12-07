from typing import Protocol
from uuid import UUID

from app.common.events import EventDTO
from app.common.schemas import AuthContext, Page, PageResult
from app.services.catalog.schemas import (
    AddAssetCommand,
    AssetDTO,
    AssetFilter,
    AssetSort,
    CategoryCommand,
    CategoryDTO,
    UpdatePriceCommand,
)


class CatalogClient(Protocol):
    def get_asset(self, asset_id: UUID) -> AssetDTO: ...

    def get_assets(self, asset_ids: list[UUID]) -> list[AssetDTO]: ...

    def list_assets(
        self, filter: AssetFilter | None = None, sort: AssetSort | None = None, page: Page | None = None
    ) -> PageResult[AssetDTO]: ...

    def add_asset(self, data: AddAssetCommand, actor: AuthContext) -> AssetDTO: ...

    def update_price(self, data: UpdatePriceCommand, actor: AuthContext) -> AssetDTO: ...

    def manage_category(self, data: CategoryCommand, actor: AuthContext) -> CategoryDTO: ...

    def outbox_events(self, aggregate_id: UUID) -> list[EventDTO]: ...

    def list_categories(self) -> list[CategoryDTO]: ...
