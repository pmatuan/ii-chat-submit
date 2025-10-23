from __future__ import annotations

from datetime import timezone
from typing import Optional

from pymongo import MongoClient
from pymongo.collection import Collection

from online.config import settings

_client: Optional[MongoClient] = None


def get_mongo_client() -> MongoClient:
    """
    Return a singleton MongoClient instance configured from application settings.
    """
    global _client
    if _client is None:
        if not settings.MONGODB_URI:
            raise RuntimeError("MONGODB_URI is not configured")
        _client = MongoClient(
            settings.MONGODB_URI,
            tz_aware=True,
            tzinfo=timezone.utc,
        )
    return _client


def get_collection(name: str) -> Collection:
    """
    Retrieve a collection handle from the configured MongoDB database.
    """
    database = settings.MONGODB_DATABASE_NAME
    return get_mongo_client()[database][name]
