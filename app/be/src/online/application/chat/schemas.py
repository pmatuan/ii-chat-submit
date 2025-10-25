from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class ChatMessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


class ChatAttachmentType(str, Enum):
    IMAGE = "image"
    CSV = "csv"


class ChatAttachment(BaseModel):
    id: str = Field(..., description="Unique identifier for the attachment")
    type: ChatAttachmentType = Field(..., description="Attachment type (e.g. image)")
    object_key: str = Field(..., description="Object storage key for retrieval")
    file_name: Optional[str] = Field(
        default=None, description="Original file name provided by the user"
    )
    content_type: Optional[str] = Field(
        default=None, description="MIME type of the attachment"
    )
    size: Optional[int] = Field(
        default=None, description="Size of the attachment in bytes"
    )
    url: Optional[str] = Field(
        default=None,
        description="Signed or proxied URL to download or preview the attachment",
    )
    source_url: Optional[str] = Field(
        default=None,
        description="Original source URL when the attachment was fetched from a remote location",
    )


class ChatMessage(BaseModel):
    id: str = Field(..., description="Unique identifier of the message")
    sender: ChatMessageRole = Field(..., description="Entity who sent the message")
    content: str = Field(..., description="Body of the chat message")
    timestamp: datetime = Field(..., description="Timestamp when the message was recorded")
    attachments: Optional[List[ChatAttachment]] = Field(
        default=None, description="Optional attachments linked to the message"
    )


class ChatSession(BaseModel):
    id: str = Field(..., description="Unique identifier of the chat session")
    user_id: str = Field(..., description="Associated user identifier")
    created_at: datetime = Field(..., description="Creation timestamp of the session")
    updated_at: datetime = Field(..., description="Timestamp of the latest message")
    messages: List[ChatMessage] = Field(..., description="Ordered list of chat messages")
