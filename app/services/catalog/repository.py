from sqlalchemy import func, select

from app.common.repository import WriteRepository
from app.services.catalog.models import Asset, AssetCategory, OutboxEvent


class CatalogRepository(WriteRepository):
    event_model = OutboxEvent

    def __init__(self, session):
        self.session = session

    def get(self, asset_id):
        return self.session.get(Asset, asset_id)

    def category(self, category_id):
        return self.session.get(AssetCategory, category_id)

    def get_many(self, ids):
        return list(self.session.scalars(select(Asset).where(Asset.asset_id.in_(ids))))

    def list(self, filter, sort, page):
        stmt = select(Asset)
        if filter.category_id:
            stmt = stmt.where(Asset.category_id == filter.category_id)
        if filter.status:
            stmt = stmt.where(Asset.status == filter.status)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        column = {
            "NAME": Asset.name,
            "TICKER": Asset.ticker,
            "CURRENT_PRICE": Asset.current_price,
            "UPDATED_AT": Asset.updated_at,
        }[sort.field]
        stmt = stmt.order_by(column.desc() if sort.direction == "DESC" else column.asc(), Asset.asset_id)
        return list(self.session.scalars(stmt.limit(page.limit).offset(page.offset))), total

    def lock_asset(self, aid):
        return self.session.scalar(
            select(Asset)
            .where(Asset.asset_id == aid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def category_by_name(self, name):
        return self.session.scalar(select(AssetCategory).where(AssetCategory.name == name))

    def list_categories(self):
        return list(
            self.session.scalars(
                select(AssetCategory).order_by(AssetCategory.name, AssetCategory.category_id)
            )
        )
