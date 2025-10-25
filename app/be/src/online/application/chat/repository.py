from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from bson import ObjectId
from bson.errors import InvalidId
from loguru import logger
from pymongo import errors
from pymongo.collection import Collection

from online.application.database import get_collection

from .schemas import ChatMessageRole

_chat_collection: Optional[Collection] = None
_ATTACHMENT_KEYS = {
    "type",
    "object_key",
    "file_name",
    "content_type",
    "size",
    "source_url",
}


def _get_chat_collection() -> Collection:
    global _chat_collection
    if _chat_collection is None:
        _chat_collection = get_collection("chat_sessions")
    return _chat_collection


def init_chat_history_repository() -> None:
    collection = _get_chat_collection()
    try:
        collection.create_index([("user_id", 1), ("updated_at", -1)])
        collection.create_index("user_id")
    except errors.PyMongoError as exc:
        logger.error(f"Failed to ensure chat history indexes: {exc}")
        raise


def _serialize_chat_session(document: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if document is None:
        return None

    serialized = document.copy()
    serialized["id"] = str(serialized.pop("_id"))
    serialized["user_id"] = str(serialized["user_id"])

    messages = []
    for message in serialized.get("messages", []):
        msg = message.copy()
        msg["id"] = str(msg.pop("_id"))
        msg["sender"] = ChatMessageRole(msg["sender"])
        attachments = []
        for attachment in msg.get("attachments", []):
            att = attachment.copy()
            attachment_id = att.pop("_id", None)
            if attachment_id is not None:
                att["id"] = str(attachment_id)
            attachments.append(att)
        if attachments:
            msg["attachments"] = attachments
        elif "attachments" in msg:
            msg.pop("attachments", None)
        messages.append(msg)
    serialized["messages"] = messages

    return serialized

def _ensure_utc(value: datetime) -> datetime:
    """
    Normalize datetime values to UTC. Treat naive values as already in UTC.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _ensure_object_id(value: str) -> ObjectId:
    try:
        return ObjectId(value)
    except (InvalidId, TypeError) as exc:
        raise ValueError("Invalid ObjectId value") from exc


def _prepare_attachment_documents(
    attachments: Optional[List[Dict[str, Any]]]
) -> List[Dict[str, Any]]:
    documents: List[Dict[str, Any]] = []
    for attachment in attachments or []:
        document = {
            key: attachment[key]
            for key in _ATTACHMENT_KEYS
            if key in attachment
        }
        if "type" not in document or "object_key" not in document:
            continue
        if "size" in document and document["size"] is not None:
            try:
                document["size"] = int(document["size"])
            except (TypeError, ValueError):
                document["size"] = None
        document["_id"] = ObjectId()
        documents.append(document)
    return documents


def create_chat_session(
    user_id: str,
    sender: ChatMessageRole,
    content: str,
    timestamp: Optional[datetime] = None,
    attachments: Optional[List[Dict[str, Any]]] = None,
) -> str:
    collection = _get_chat_collection()

    ts = _ensure_utc(timestamp or datetime.now(timezone.utc))
    user_oid = _ensure_object_id(user_id)
    attachment_docs = _prepare_attachment_documents(attachments)

    message_doc = {
        "_id": ObjectId(),
        "sender": sender.value,
        "content": content,
        "timestamp": ts,
    }
    if attachment_docs:
        message_doc["attachments"] = attachment_docs

    session_doc = {
        "user_id": user_oid,
        "messages": [message_doc],
        "created_at": ts,
        "updated_at": ts,
    }

    result = collection.insert_one(session_doc)
    return str(result.inserted_id)


def append_message_to_session(
    session_id: str,
    sender: ChatMessageRole,
    content: str,
    timestamp: Optional[datetime] = None,
    attachments: Optional[List[Dict[str, Any]]] = None,
) -> None:
    collection = _get_chat_collection()

    ts = _ensure_utc(timestamp or datetime.now(timezone.utc))
    session_oid = _ensure_object_id(session_id)
    attachment_docs = _prepare_attachment_documents(attachments)

    message_doc = {
        "_id": ObjectId(),
        "sender": sender.value,
        "content": content,
        "timestamp": ts,
    }
    if attachment_docs:
        message_doc["attachments"] = attachment_docs

    result = collection.update_one(
        {"_id": session_oid},
        {
            "$push": {"messages": message_doc},
            "$set": {"updated_at": ts},
        },
    )

    if result.matched_count == 0:
        logger.warning(
            "Chat session %s not found when appending message.", session_id
        )


def list_chat_sessions_for_user(
    user_id: str, limit: int = 20
) -> List[Dict[str, Any]]:
    collection = _get_chat_collection()
    user_oid = _ensure_object_id(user_id)

    cursor = (
        collection.find({"user_id": user_oid})
        .sort("updated_at", -1)
        .limit(limit)
    )

    return [
        _serialize_chat_session(document)  # type: ignore[list-item]
        for document in cursor
    ]


def get_chat_session_for_user(
    session_id: str, user_id: str
) -> Optional[Dict[str, Any]]:
    collection = _get_chat_collection()

    session_oid = _ensure_object_id(session_id)
    user_oid = _ensure_object_id(user_id)

    document = collection.find_one({"_id": session_oid, "user_id": user_oid})
    return _serialize_chat_session(document)


def find_attachment_for_user(
    object_key: str, user_id: str
) -> Optional[Dict[str, Any]]:
    collection = _get_chat_collection()
    user_oid = _ensure_object_id(user_id)

    document = collection.find_one(
        {
            "user_id": user_oid,
            "messages.attachments.object_key": object_key,
        },
        {
            "messages.$": 1,
        },
    )

    if not document:
        return None

    message = next(iter(document.get("messages", [])), None)
    if not message:
        return None

    attachments = message.get("attachments", [])
    for attachment in attachments:
        if attachment.get("object_key") == object_key:
            attachment_copy = attachment.copy()
            attachment_id = attachment_copy.pop("_id", None)
            if attachment_id is not None:
                attachment_copy["id"] = str(attachment_id)

            message_id = message.get("_id")
            if message_id is not None:
                attachment_copy["message_id"] = str(message_id)

            session_id = document.get("_id")
            if session_id is not None:
                attachment_copy["session_id"] = str(session_id)

            return attachment_copy

    return None
