"""Redis catalogue-list cache. Generation CAS prevents stale fills after invalidation."""

import logging

import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from app.contracts.read_cache import CacheRead

logger = logging.getLogger(__name__)


class RedisReadCache:
    def __init__(self, settings):
        self.client = redis.Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_timeout=0.15,
            socket_connect_timeout=0.15,
            retry=Retry(NoBackoff(), 0),
        )
        self.prefix = settings.redis_session_prefix + "cache:catalog:v1:"
        self.ttl = settings.catalog_cache_ttl_seconds
        self.generation_key = self.prefix + "generation"

    def key(self, generation, key):
        return self.prefix + generation + ":" + key

    def get(self, key):
        try:
            generation = self.client.get(self.generation_key) or "0"
            value = self.client.get(self.key(generation, key))
            logger.info("cache.hit" if value is not None else "cache.miss", extra={"cache": "catalog_lists"})
            return CacheRead(generation, value)
        except redis.RedisError:
            logger.warning(
                "cache.unavailable_bypass", extra={"cache": "catalog_lists", "code": "CACHE_UNAVAILABLE"}
            )
            return CacheRead("", None)

    def put(self, key, generation, payload):
        if not generation:
            return
        try:
            # Read and fill must belong to the same generation; no stale repopulation race.
            self.client.eval(
                """
                if (redis.call('GET',KEYS[1]) or '0') == ARGV[1] then
                    redis.call('SET',KEYS[2],ARGV[2],'EX',ARGV[3]); return 1
                end
                return 0
            """,
                2,
                self.generation_key,
                self.key(generation, key),
                generation,
                payload,
                self.ttl,
            )
        except redis.RedisError:
            logger.warning("cache.fill_failed", extra={"cache": "catalog_lists", "code": "CACHE_UNAVAILABLE"})

    def invalidate(self):
        try:
            self.client.incr(self.generation_key)
            logger.info("cache.invalidated", extra={"cache": "catalog_lists"})
        except redis.RedisError:
            # A committed catalogue write must not be reported as rolled back due to an optional cache.
            logger.warning(
                "cache.invalidate_failed_ttl_bound",
                extra={"cache": "catalog_lists", "code": "CACHE_UNAVAILABLE"},
            )

    def close(self):
        self.client.close()
