"""Cross-process cash/position serialization shared by P and F."""

from contextlib import contextmanager

from redis.exceptions import LockError, RedisError

from app.common.errors import ServiceUnavailableError


class PortfolioCoordinator:
    def __init__(self, redis_client, prefix):
        self.client = redis_client
        self.prefix = prefix

    @contextmanager
    def __call__(self, portfolio_id):
        lock = self.client.lock(
            f"{self.prefix}portfolio-lock:{portfolio_id}", timeout=120, blocking_timeout=5
        )
        try:
            if not lock.acquire():
                raise ServiceUnavailableError(
                    "Портфель обрабатывает другую команду; повторите запрос с тем же ключом"
                )
        except RedisError:
            raise ServiceUnavailableError("Координатор денежных операций недоступен") from None
        try:
            yield
        finally:
            try:
                lock.release()
            except (RedisError, LockError):
                # Source commit may already have completed. Never report a rollback that did not happen.
                import logging

                logging.getLogger(__name__).error("Portfolio lock release failed; lease will expire")
