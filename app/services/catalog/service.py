import json
import logging
from decimal import Decimal
from hashlib import sha256

from pydantic import ValidationError

from app.common.commands import require_role
from app.common.database import utcnow
from app.common.enums import Role
from app.common.errors import DomainValidationError, NotFoundError
from app.common.schemas import Page, PageResult
from app.contracts.read_cache import ReadCache
from app.services.catalog.models import Asset, AssetCategory
from app.services.catalog.schemas import AssetDTO, AssetFilter, AssetSort, CategoryDTO


class CatalogService:
    def __init__(self, repository, cache: ReadCache | None = None):
        self.repository = repository
        self.cache = cache

    def _dto(self, asset):
        values = {name: getattr(asset, name) for name in AssetDTO.model_fields if name != "category"}
        return AssetDTO(
            **values, category=CategoryDTO.model_validate(self.repository.category(asset.category_id))
        )

    def get_asset(self, asset_id):
        asset = self.repository.get(asset_id)
        if not asset:
            raise NotFoundError("Актив не найден")
        return self._dto(asset)

    def get_assets(self, asset_ids):
        return [self._dto(asset) for asset in self.repository.get_many(asset_ids)]

    def list_assets(self, filter=None, sort=None, page=None):
        filter = filter or AssetFilter()
        sort = sort or AssetSort()
        page = page or Page()
        key = sha256(
            json.dumps(
                [item.model_dump(mode="json") for item in (filter, sort, page)], sort_keys=True
            ).encode()
        ).hexdigest()
        cached = self.cache.get(key) if self.cache else None
        if cached and cached.payload is not None:
            try:
                return PageResult[AssetDTO].model_validate_json(cached.payload)
            except ValidationError:
                logging.getLogger(__name__).warning("cache.corrupt_bypass", extra={"cache": "catalog_lists"})
        rows, total = self.repository.list(filter, sort, page)
        result = PageResult[AssetDTO](items=[self._dto(row) for row in rows], total_count=total, page=page)
        if cached:
            self.cache.put(key, cached.generation, result.model_dump_json())
        return result

    def _invalidate_cache(self):
        if self.cache:
            self.cache.invalidate()

    def manage_category(self, data, actor):
        require_role(actor, Role.ADMIN)
        if not data.name.strip():
            raise DomainValidationError("Название категории не должно быть пустым")
        with self.repository.atomic():
            category = self.repository.category(data.id) if data.id else AssetCategory()
            if category is None:
                raise NotFoundError("Категория не найдена")
            category.name = data.name.strip()
            category.description = data.description
            category.is_active = data.is_active
            self.repository.add(category)
            result = CategoryDTO.model_validate(category)
        self._invalidate_cache()
        return result

    def add_asset(self, data, actor):
        require_role(actor, Role.BROKER, Role.ADMIN)
        if not data.name.strip():
            raise DomainValidationError("Название актива не должно быть пустым")
        with self.repository.atomic():
            category = self.repository.category(data.category_id)
            if not category:
                raise NotFoundError("Категория не найдена")
            if not category.is_active:
                raise DomainValidationError("Категория неактивна")
            asset = self.repository.add(
                Asset(
                    category_id=category.category_id,
                    ticker=data.ticker,
                    name=data.name.strip(),
                    current_price=data.current_price.quantize(Decimal("0.00000001")),
                    currency=data.currency,
                    status=data.status,
                    price_version=1,
                    updated_at=utcnow(),
                )
            )
            self.repository.emit(
                "AssetCreated",
                asset.asset_id,
                asset.price_version,
                {
                    "asset_id": asset.asset_id,
                    "category_id": asset.category_id,
                    "current_price": asset.current_price,
                    "currency": asset.currency,
                    "status": asset.status,
                    "price_version": asset.price_version,
                },
            )
            result = self._dto(asset)
        self._invalidate_cache()
        return result

    def update_price(self, data, actor):
        require_role(actor, Role.BROKER, Role.ADMIN)
        with self.repository.atomic():
            asset = self.repository.lock_asset(data.asset_id)
            if not asset:
                raise NotFoundError("Актив не найден")
            if asset.current_price != data.new_price:
                old = asset.current_price
                asset.current_price = data.new_price.quantize(Decimal("0.00000001"))
                asset.price_version += 1
                asset.updated_at = utcnow()
                self.repository.emit(
                    "AssetPriceChanged",
                    asset.asset_id,
                    asset.price_version,
                    {
                        "asset_id": asset.asset_id,
                        "old_price": old,
                        "new_price": asset.current_price,
                        "currency": asset.currency,
                        "price_version": asset.price_version,
                    },
                )
            result = self._dto(asset)
        self._invalidate_cache()
        return result

    def outbox_events(self, aggregate_id):
        return self.repository.outbox_events(aggregate_id)

    def list_categories(self):
        return [CategoryDTO.model_validate(row) for row in self.repository.list_categories()]
