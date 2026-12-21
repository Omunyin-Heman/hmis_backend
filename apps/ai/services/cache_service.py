import hashlib
import json

from django.core.cache import cache


class CacheService:
    """
    Enterprise AI cache layer.

    Prevents repeated AI calls for identical
    clinical requests.

    Default cache duration:
        30 minutes
    """

    DEFAULT_TIMEOUT = 60 * 30

    @staticmethod
    def _build_key(data):

        if not isinstance(data, str):

            data = json.dumps(
                data,
                sort_keys=True,
                default=str,
            )

        digest = hashlib.sha256(
            data.encode("utf-8")
        ).hexdigest()

        return f"ai:{digest}"

    @classmethod
    def get(cls, data):

        key = cls._build_key(data)

        return cache.get(key)

    @classmethod
    def save(
        cls,
        data,
        value,
        timeout=None,
    ):

        key = cls._build_key(data)

        cache.set(
            key,
            value,
            timeout or cls.DEFAULT_TIMEOUT,
        )

        return value

    @classmethod
    def clear(cls, data):

        key = cls._build_key(data)

        cache.delete(key)

    @classmethod
    def exists(cls, data):

        key = cls._build_key(data)

        return cache.get(key) is not None