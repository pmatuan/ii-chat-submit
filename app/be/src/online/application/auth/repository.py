from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from bson import ObjectId
from bson.errors import InvalidId
from loguru import logger
from pymongo import errors
from pymongo.collection import Collection

from online.application.database import get_collection

_users_collection: Optional[Collection] = None


class UserAlreadyExistsError(Exception):
    pass


class UserNotFoundError(Exception):
    pass


def _get_users_collection() -> Collection:
    global _users_collection
    if _users_collection is None:
        _users_collection = get_collection("users")
    return _users_collection


def init_user_repository() -> None:
    collection = _get_users_collection()
    try:
        collection.create_index("email", unique=True)
    except errors.PyMongoError as exc:
        logger.error(f"Failed to ensure user email index: {exc}")
        raise


def _serialize_user(document: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if document is None:
        return None
    serialized = document.copy()
    if "_id" in serialized:
        serialized["_id"] = str(serialized["_id"])
    return serialized


def create_user(email: str, password_hash: str, full_name: str) -> Dict[str, Any]:
    collection = _get_users_collection()
    user_doc = {
        "email": email.lower(),
        "password_hash": password_hash,
        "full_name": full_name,
        "created_at": datetime.now(timezone.utc),
    }
    try:
        result = collection.insert_one(user_doc)
    except errors.DuplicateKeyError as exc:
        raise UserAlreadyExistsError from exc
    user_doc["_id"] = result.inserted_id
    return _serialize_user(user_doc)  # type: ignore[return-value]


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    collection = _get_users_collection()
    document = collection.find_one({"email": email.lower()})
    return _serialize_user(document)


def get_user_by_id(user_id: str) -> Dict[str, Any]:
    collection = _get_users_collection()
    try:
        oid = ObjectId(user_id)
    except (InvalidId, TypeError):
        raise UserNotFoundError

    document = collection.find_one({"_id": oid})
    if document is None:
        raise UserNotFoundError
    return _serialize_user(document)  # type: ignore[return-value]
