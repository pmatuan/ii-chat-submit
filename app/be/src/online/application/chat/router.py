from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from online.application.auth.dependencies import get_current_user

from .repository import get_chat_session_for_user, list_chat_sessions_for_user
from .schemas import ChatSession
from online.application.storage import generate_presigned_get_url

router = APIRouter(prefix="/chat/history", tags=["chat-history"])


def _with_attachment_urls(session: Dict[str, Any], request: Request) -> Dict[str, Any]:
    enriched_session = session.copy()
    messages_with_urls = []
    for message in enriched_session.get("messages", []):
        msg_copy = message.copy()
        attachments = msg_copy.get("attachments") or []
        if attachments:
            attachments_with_urls = []
            for attachment in attachments:
                att_copy = attachment.copy()
                object_key = att_copy.get("object_key")
                if object_key:
                    try:
                        att_copy["url"] = generate_presigned_get_url(object_key)
                    except Exception:
                        att_copy["url"] = None
                attachments_with_urls.append(att_copy)
            msg_copy["attachments"] = attachments_with_urls
        messages_with_urls.append(msg_copy)

    enriched_session["messages"] = messages_with_urls
    return enriched_session


@router.get("", response_model=List[ChatSession])
async def list_chat_history(
    request: Request,
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Maximum number of chat sessions to return",
    ),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[ChatSession]:
    """
    Retrieve chat sessions for the authenticated user ordered by most recent activity.
    """
    try:
        sessions = list_chat_sessions_for_user(current_user["_id"], limit=limit)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid user identifier",
        ) from exc

    enriched_sessions = [
        _with_attachment_urls(session, request) for session in sessions
    ]
    return [ChatSession.model_validate(session) for session in enriched_sessions]


@router.get("/{session_id}", response_model=ChatSession)
async def read_chat_session(
    session_id: str,
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ChatSession:
    """
    Retrieve a single chat session by identifier for the authenticated user.
    """
    try:
        session = get_chat_session_for_user(session_id, current_user["_id"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid session identifier",
        ) from exc

    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found"
        )

    enriched_session = _with_attachment_urls(session, request)
    return ChatSession.model_validate(enriched_session)
