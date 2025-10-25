import ast
import asyncio
import base64
import binascii
import json
import mimetypes
import re
import sys
import time
from dataclasses import dataclass
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from io import BytesIO
from functools import partial
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Literal, Optional, Sequence, Tuple
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import httpx
from loguru import logger
from litellm import completion
from PIL import Image
import pandas as pd
from pydantic import BaseModel
from starlette.datastructures import UploadFile as StarletteUploadFile

from . import bootstrap  # Ensures src/ is on sys.path.

load_dotenv()

from online.application.agents import get_agent
from online.application.agents.csv_agent import generate_csv_response
from online.application.auth import (
    auth_router,
    get_current_user,
    init_user_repository,
)
from online.application.chat import (
    ChatMessageRole,
    append_message_to_session,
    chat_history_router,
    create_chat_session,
    find_attachment_for_user,
    get_chat_session_for_user,
    init_chat_history_repository,
)
from online.application.storage import (
    ensure_bucket_exists,
    download_object_bytes,
    get_object_stream,
    upload_bytes,
)
from online.config import settings


class TaskRequest(BaseModel):
    """Request model for the agent task."""

    task: str
    session_id: Optional[str] = None
    attachment_base64: Optional[str] = None
    attachment_filename: Optional[str] = None
    attachment_content_type: Optional[str] = None
    attachment_kind: Optional[str] = None
    csv_url: Optional[str] = None


class ExecutionStep(BaseModel):
    """Model for agent execution steps."""

    step_number: int
    title: str
    description: str
    tool_name: Optional[str] = None
    tool_args: Optional[Dict[str, Any]] = None
    observations: Optional[str] = None
    duration: Optional[float] = None
    timestamp: Optional[float] = None


class TaskResponse(BaseModel):
    """Response model for the agent task."""

    result: str
    success: bool = True
    error: Optional[str] = None
    chat_session_id: Optional[str] = None
    execution_steps: List[ExecutionStep] = []


ALLOWED_IMAGE_CONTENT_TYPES = {"image/png", "image/jpeg", "image/jpg"}
MAX_IMAGE_SIZE_BYTES = 8 * 1024 * 1024  # 8 MB limit
ALLOWED_CSV_CONTENT_TYPES = {
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "text/plain",
}
MAX_CSV_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB limit

@dataclass
class IncomingAttachment:
    attachment_type: Literal["image", "csv"]
    filename: str
    content_type: Optional[str]
    data: bytes
    source_url: Optional[str] = None

    @property
    def size(self) -> int:
        return len(self.data)


@dataclass
class ParsedChatRequest:
    task: str
    session_id: Optional[str]
    attachment: Optional[IncomingAttachment]


def build_conversation_transcript(messages: Sequence[Dict[str, Any]]) -> str:
    """
    Convert conversation messages into a plain transcript for context injection.
    """
    if not messages:
        return ""

    lines: List[str] = []
    for message in messages:
        sender = message.get("sender")
        sender_value = (
            sender.value
            if isinstance(sender, ChatMessageRole)
            else str(sender) if sender is not None else ""
        )
        role_label = (
            "User" if sender_value == ChatMessageRole.USER.value else "Assistant"
        )
        raw_content = message.get("content", "")
        content_text = raw_content if isinstance(raw_content, str) else str(raw_content)
        if content_text:
            lines.append(f"{role_label}: {content_text.strip()}")
        attachments = message.get("attachments") if isinstance(message, dict) else []
        if attachments:
            for attachment in attachments:
                if isinstance(attachment, dict):
                    attachment_name = attachment.get("file_name") or attachment.get("object_key")
                    attachment_type = str(attachment.get("type") or "").lower()
                else:
                    attachment_name = str(attachment)
                    attachment_type = ""
                attachment_type_label = "image"
                if attachment_type == "csv":
                    attachment_type_label = "CSV file"
                elif attachment_type and attachment_type != "image":
                    attachment_type_label = f"{attachment_type} attachment"
                lines.append(f"{role_label} attached {attachment_type_label}: {attachment_name}")

    return "\n".join(lines)


def _extract_text_from_completion_message(message: Any) -> str:
    content = getattr(message, "content", None)
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        joined = "\n".join(part for part in parts if part)
        if joined:
            return joined.strip()
    if content is None:
        return ""
    return str(content)


def _call_model_with_images(
    question: str,
    image_data_urls: Sequence[str],
    history_transcript: str | None = None,
) -> str:
    if settings.OPENROUTER_API_KEY is None or settings.OPENROUTER_MODEL_ID is None:
        raise RuntimeError("OpenRouter credentials are not configured.")

    user_content: List[Dict[str, Any]] = []
    if history_transcript:
        user_content.append(
            {
                "type": "text",
                "text": (
                    "Conversation so far (for reference, do not repeat verbatim):\n"
                    f"{history_transcript.strip()}"
                ),
            }
        )
    user_content.append({"type": "text", "text": question})
    for data_url in image_data_urls:
        user_content.append({"type": "image_url", "image_url": {"url": data_url}})

    response = completion(
        model=settings.OPENROUTER_MODEL_ID,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a helpful assistant. "
                    "Respond using Markdown so the UI can render headings, tables, lists, code blocks, and images. "
                    "When referring to an image, describe it clearly."
                ),
            },
            {
                "role": "user",
                "content": user_content,
            },
        ],
        api_key=settings.OPENROUTER_API_KEY,
        base_url=settings.OPENROUTER_API_BASE,
        custom_llm_provider=settings.OPENROUTER_PROVIDER,
    )

    return _extract_text_from_completion_message(response.choices[0].message)


BASE64_DATA_URL_PATTERN = re.compile(
    r"^data:(?P<mime>[\w.+-]+/[\w.+-]+);base64,(?P<data>.+)$", re.DOTALL
)


def _normalize_content_type(content_type: Optional[str]) -> Optional[str]:
    if content_type is None:
        return None
    normalized = content_type.strip().lower()
    if not normalized:
        return None
    if normalized == "image/jpg":
        normalized = "image/jpeg"
    return normalized


def _ensure_allowed_image_type(content_type: str) -> str:
    normalized = _normalize_content_type(content_type)
    if normalized is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported image format. Use PNG or JPEG.",
        )
    if normalized not in ALLOWED_IMAGE_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported image format. Use PNG or JPEG.",
        )
    return normalized


def _ensure_allowed_csv_type(content_type: Optional[str]) -> str:
    normalized = _normalize_content_type(content_type)
    if normalized is None:
        return "text/csv"
    if normalized not in ALLOWED_CSV_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported CSV format. Upload a valid CSV file.",
        )
    if normalized == "text/plain":
        return "text/csv"
    return normalized


def _decode_base64_image_data(raw_data: str) -> Tuple[Optional[str], bytes]:
    data = raw_data.strip()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Image data is empty.",
        )

    match = BASE64_DATA_URL_PATTERN.match(data)
    mime_from_data_url: Optional[str] = None
    payload = data
    if match:
        mime_from_data_url = match.group("mime")
        payload = match.group("data")

    compact_payload = re.sub(r"\s+", "", payload)
    try:
        decoded = base64.b64decode(compact_payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid base64-encoded image data.",
        ) from exc

    if not decoded:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Image data is empty.",
        )

    return mime_from_data_url, decoded


def _build_attachment_from_base64_string(
    raw_data: str,
    *,
    filename: Optional[str] = None,
    content_type_hint: Optional[str] = None,
) -> Optional[IncomingAttachment]:
    data = (raw_data or "").strip()
    if not data:
        return None

    mime_from_data_url, decoded_bytes = _decode_base64_image_data(data)
    inferred_content_type = (
        _normalize_content_type(content_type_hint)
        or _normalize_content_type(mime_from_data_url)
    )

    if inferred_content_type is None and filename:
        inferred_content_type = _normalize_content_type(
            _guess_mime_type(filename)
        )

    if inferred_content_type is None:
        inferred_content_type = "image/png"

    allowed_content_type = _ensure_allowed_image_type(inferred_content_type)

    if len(decoded_bytes) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Image exceeds the maximum allowed size of 8 MB.",
        )

    safe_filename = (filename or "uploaded-image").strip() or "uploaded-image"

    return IncomingAttachment(
        attachment_type="image",
        filename=safe_filename,
        content_type=allowed_content_type,
        data=decoded_bytes,
    )


async def _build_attachment_from_upload(
    upload_candidate: UploadFile | StarletteUploadFile,
    *,
    attachment_type: Literal["image", "csv"],
) -> IncomingAttachment:
    file_bytes = await upload_candidate.read()
    await upload_candidate.close()

    if not file_bytes:
        logger.warning(
            "Uploaded %s %s was empty",
            attachment_type,
            getattr(upload_candidate, "filename", None),
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Uploaded {attachment_type} is empty.",
        )

    filename = (upload_candidate.filename or f"uploaded-{attachment_type}").strip() or f"uploaded-{attachment_type}"
    guessed_type = _normalize_content_type(upload_candidate.content_type) or _normalize_content_type(
        mimetypes.guess_type(filename)[0]
    )

    if attachment_type == "image":
        allowed_content_type = _ensure_allowed_image_type(guessed_type or "image/png")
        max_size = MAX_IMAGE_SIZE_BYTES
        size_error = "Image exceeds the maximum allowed size of 8 MB."
    else:
        allowed_content_type = _ensure_allowed_csv_type(guessed_type)
        max_size = MAX_CSV_SIZE_BYTES
        size_error = "CSV exceeds the maximum allowed size of 5 MB."

    if len(file_bytes) > max_size:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=size_error,
        )

    logger.info(
        "Received multipart %s upload filename=%s content_type=%s size=%s bytes",
        attachment_type,
        filename,
        allowed_content_type,
        len(file_bytes),
    )

    return IncomingAttachment(
        attachment_type=attachment_type,
        filename=filename,
        content_type=allowed_content_type,
        data=file_bytes,
    )


async def _fetch_csv_from_url(url: str) -> IncomingAttachment:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Only HTTP(S) URLs are supported for CSV import.",
        )

    sanitize_url = url.strip()
    if not sanitize_url:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="CSV URL cannot be empty.",
        )

    timeout = httpx.Timeout(15.0, connect=5.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        try:
            response = await client.get(sanitize_url)
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to fetch CSV from the provided URL.",
            ) from exc

    if response.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Remote server returned status {response.status_code} when fetching CSV.",
        )

    content = response.content
    if not content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Fetched CSV file is empty.",
        )

    if len(content) > MAX_CSV_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="CSV exceeds the maximum allowed size of 5 MB.",
        )

    header_content_type = response.headers.get("Content-Type")
    filename = Path(parsed.path).name or "dataset.csv"
    guessed_type = _normalize_content_type(header_content_type.split(";")[0]) if header_content_type else None
    if guessed_type is None:
        guessed_type = _normalize_content_type(mimetypes.guess_type(filename)[0])

    allowed_content_type = _ensure_allowed_csv_type(guessed_type)

    logger.info(
        "Fetched CSV from URL filename=%s content_type=%s size=%s bytes url=%s",
        filename,
        allowed_content_type,
        len(content),
        sanitize_url,
    )

    return IncomingAttachment(
        attachment_type="csv",
        filename=filename,
        content_type=allowed_content_type,
        data=content,
        source_url=sanitize_url,
    )


async def parse_chat_request(request: Request) -> ParsedChatRequest:
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("multipart/form-data"):
        form = await request.form()

        raw_task = form.get("task")
        if raw_task is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Task field is required.",
            )

        task = str(raw_task).strip()
        if not task:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Task cannot be empty.",
            )

        raw_session = form.get("session_id")
        session_id = str(raw_session).strip() if raw_session else None
        session_id = session_id or None

        attachment_kind_raw = form.get("attachment_kind")
        attachment_kind = (
            str(attachment_kind_raw).strip().lower()
            if isinstance(attachment_kind_raw, str)
            else None
        )

        def detect_attachment_kind() -> str:
            if attachment_kind:
                return attachment_kind
            csv_upload_candidate = form.get("csv_file")
            csv_url_candidate = form.get("csv_url")
            if isinstance(csv_upload_candidate, (UploadFile, StarletteUploadFile)):
                return "csv_file"
            if isinstance(csv_url_candidate, str) and csv_url_candidate.strip():
                return "csv_url"
            return "image"

        effective_kind = detect_attachment_kind()
        if effective_kind == "csv":
            effective_kind = "csv_file"

        attachment: Optional[IncomingAttachment] = None

        if effective_kind == "csv_url":
            csv_url_raw = form.get("csv_url")
            if not isinstance(csv_url_raw, str) or not csv_url_raw.strip():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="CSV URL is required when attaching a dataset by link.",
                )
            attachment = await _fetch_csv_from_url(csv_url_raw.strip())
        elif effective_kind == "csv_file":
            csv_upload = form.get("csv_file")
            if not isinstance(csv_upload, (UploadFile, StarletteUploadFile)):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="CSV file is required when attaching a dataset.",
                )
            attachment = await _build_attachment_from_upload(
                csv_upload, attachment_type="csv"
            )
        else:
            upload_candidate = form.get("image") or form.get("file")
            if isinstance(upload_candidate, (UploadFile, StarletteUploadFile)):
                attachment = await _build_attachment_from_upload(
                    upload_candidate, attachment_type="image"
                )
            else:
                base64_candidate: Optional[str] = None
                if isinstance(upload_candidate, str):
                    base64_candidate = upload_candidate
                else:
                    raw_base64 = form.get("image_base64") or form.get("file_base64")
                    if isinstance(raw_base64, str):
                        base64_candidate = raw_base64

                if isinstance(base64_candidate, str):
                    filename_hint_raw = (
                        form.get("image_filename")
                        or form.get("file_filename")
                        or form.get("file_name")
                    )
                    content_type_hint_raw = (
                        form.get("image_content_type") or form.get("file_content_type")
                    )
                    filename_hint = (
                        str(filename_hint_raw).strip()
                        if isinstance(filename_hint_raw, str)
                        else None
                    )
                    content_type_hint = (
                        str(content_type_hint_raw).strip()
                        if isinstance(content_type_hint_raw, str)
                        else None
                    )

                    attachment = _build_attachment_from_base64_string(
                        base64_candidate,
                        filename=filename_hint,
                        content_type_hint=content_type_hint,
                    )
                    if attachment is not None:
                        logger.info(
                            "Received base64 image upload filename=%s content_type=%s size=%s bytes",
                            attachment.filename,
                            attachment.content_type,
                            attachment.size,
                        )

        return ParsedChatRequest(task=task, session_id=session_id, attachment=attachment)

    try:
        payload = await request.json()
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload.",
        ) from exc

    task_request = TaskRequest.model_validate(payload)

    attachment: Optional[IncomingAttachment] = None
    requested_kind = (
        task_request.attachment_kind.strip().lower()
        if isinstance(task_request.attachment_kind, str)
        else None
    )

    if requested_kind in {"csv_url", "csv"} or (
        not requested_kind and task_request.csv_url
    ):
        if not task_request.csv_url:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="CSV URL is required when attachment_kind is csv_url.",
            )
        attachment = await _fetch_csv_from_url(task_request.csv_url)
    elif task_request.attachment_base64:
        attachment = _build_attachment_from_base64_string(
            task_request.attachment_base64,
            filename=task_request.attachment_filename,
            content_type_hint=task_request.attachment_content_type,
        )
        if attachment is not None:
            logger.info(
                "Received JSON base64 image payload filename=%s content_type=%s size=%s bytes",
                attachment.filename,
                attachment.content_type,
                attachment.size,
            )

    return ParsedChatRequest(
        task=task_request.task,
        session_id=task_request.session_id,
        attachment=attachment,
    )


def _guess_mime_type(filename: str | None, fallback: str = "image/png") -> str:
    if filename:
        guessed, _ = mimetypes.guess_type(filename)
        if guessed:
            return guessed
    return fallback


def prepare_image_attachment(
    attachment: IncomingAttachment,
) -> Tuple[Dict[str, Any], Image.Image, str]:
    if attachment.attachment_type != "image":
        raise ValueError("prepare_image_attachment expects an image attachment.")
    try:
        object_key = upload_bytes(
            attachment.data,
            attachment.content_type,
            metadata={"filename": attachment.filename},
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to store uploaded image.",
        ) from exc

    try:
        image = Image.open(BytesIO(attachment.data))
        image.load()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to decode uploaded image.",
        ) from exc

    mime_type = attachment.content_type or _guess_mime_type(attachment.filename)
    base64_data = base64.b64encode(attachment.data).decode("utf-8")
    data_url = f"data:{mime_type};base64,{base64_data}"

    attachment_record = {
        "type": "image",
        "object_key": object_key,
        "file_name": attachment.filename,
        "content_type": attachment.content_type,
        "size": attachment.size,
    }

    return attachment_record, image, data_url


def prepare_csv_attachment(
    attachment: IncomingAttachment,
) -> Tuple[Dict[str, Any], bytes]:
    if attachment.attachment_type != "csv":
        raise ValueError("prepare_csv_attachment expects a CSV attachment.")

    metadata = {"filename": attachment.filename}
    if attachment.source_url:
        metadata["source_url"] = attachment.source_url

    try:
        object_key = upload_bytes(
            attachment.data,
            attachment.content_type or "text/csv",
            metadata=metadata,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to store uploaded CSV.",
        ) from exc

    attachment_record = {
        "type": "csv",
        "object_key": object_key,
        "file_name": attachment.filename,
        "content_type": attachment.content_type or "text/csv",
        "size": attachment.size,
    }
    if attachment.source_url:
        attachment_record["source_url"] = attachment.source_url

    return attachment_record, attachment.data


def _find_latest_csv_attachment(
    messages: Sequence[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    for message in reversed(list(messages)):
        if not isinstance(message, dict):
            continue
        attachments = message.get("attachments") or []
        if not isinstance(attachments, Sequence):
            continue
        for attachment in reversed(list(attachments)):
            if not isinstance(attachment, dict):
                continue
            attachment_type = str(attachment.get("type") or "").lower()
            if attachment_type == "csv":
                return attachment
    return None


def _read_csv_dataframe(csv_bytes: bytes) -> pd.DataFrame:
    try:
        df = pd.read_csv(BytesIO(csv_bytes), skipinitialspace=True)
    except UnicodeDecodeError:
        df = pd.read_csv(
            BytesIO(csv_bytes),
            encoding="latin1",
            skipinitialspace=True,
        )

    cleaned_columns = []
    for column in df.columns:
        if isinstance(column, str):
            cleaned_columns.append(column.strip().strip('"').strip("'"))
        else:
            cleaned_columns.append(column)
    df.columns = cleaned_columns
    return df


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handles startup and shutdown events for the API."""
    init_user_repository()
    init_chat_history_repository()
    try:
        ensure_bucket_exists()
    except Exception as exc:
        logger.error("Failed to ensure MinIO bucket exists: %s", exc)
        raise
    yield


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/v1")
app.include_router(chat_history_router, prefix="/v1")


class AgentCapture:
    def __init__(self):
        self.steps = []
        self.events = []
        self.step_counter = 0
        self.capturing = False
        self.current_observations = []
        self.current_step = None

    def add_event(self, event_type: str, data: Dict[str, Any]):
        """Add event to the list"""
        self.events.append({"type": event_type, "data": data, "timestamp": time.time()})

    def add_step(
        self,
        title: str,
        description: str,
        tool_name: str = None,
        tool_args: Dict = None,
    ):
        """Add a new step"""
        self.step_counter += 1
        step = {
            "step_number": self.step_counter,
            "title": title,
            "description": description,
            "tool_name": tool_name,
            "tool_args": tool_args,
            "timestamp": time.time(),
            "duration": None,
            "observations": None,
        }
        self.steps.append(step)
        self.add_event("step", step)
        self.current_step = step
        return step

    def update_observations(self, observations: str):
        """Update current step with observations"""
        if self.current_step:
            self.current_step["observations"] = observations
            self.add_event(
                "step_update",
                {
                    "step_number": self.current_step["step_number"],
                    "observations": observations,
                },
            )


class LogInterceptor:
    """Intercept stdout to capture agent logs"""

    def __init__(self, capture: AgentCapture):
        self.capture = capture
        self.original_stdout = sys.stdout
        self.buffer = []
        self.in_observations = False
        self.observations_buffer = []

    def write(self, text):
        self.original_stdout.write(text)

        lines = text.strip().split("\n")
        for line in lines:
            if line.strip():
                self.process_line(line.strip())

    def flush(self):
        self.original_stdout.flush()

    def parse_tool_arguments(self, args_str: str) -> Dict[str, Any]:
        """Parse tool arguments from string"""
        try:
            args = ast.literal_eval(args_str)
            return args if isinstance(args, dict) else {"raw": args_str}
        except (ValueError, SyntaxError):
            try:
                # Try to parse as JSON
                args = json.loads(args_str)
                return args if isinstance(args, dict) else {"raw": args_str}
            except (ValueError, json.JSONDecodeError):
                # If all else fails, try to extract query manually
                query_match = re.search(r"'query':\s*'([^']*)'", args_str)
                if query_match:
                    return {"query": query_match.group(1)}

                # Or try double quotes
                query_match = re.search(r'"query":\s*"([^"]*)"', args_str)
                if query_match:
                    return {"query": query_match.group(1)}

                return {"raw": args_str}

    def process_line(self, line: str):
        """Process a single log line"""
        # Detect tool calls - handle both with and without box characters
        clean_line = re.sub(r"[│╰╮─]", "", line).strip()

        if "Calling tool:" in clean_line:
            tool_match = re.search(
                r"Calling tool: '([^']+)' with arguments: (.+)", clean_line
            )
            if tool_match:
                tool_name = tool_match.group(1)
                args_str = tool_match.group(2).strip()

                # Parse arguments
                tool_args = self.parse_tool_arguments(args_str)

                # Extract description based on tool type
                if tool_name == "web_search" and "query" in tool_args:
                    description = f"Searching for: {tool_args['query']}"
                elif tool_name == "iam":
                    description = "Checking system capabilities"
                elif tool_name == "final_answer":
                    description = "Finalizing the response"
                elif "query" in tool_args:
                    description = f"Using {tool_name}: {tool_args['query']}"
                else:
                    description = f"Using {tool_name} tool"

                self.capture.add_step(
                    title=f"Calling tool: {tool_name}",
                    description=description,
                    tool_name=tool_name,
                    tool_args=tool_args,
                )

        # Detect observations
        elif "Observations:" in clean_line:
            self.in_observations = True
            self.observations_buffer = [clean_line]

        elif self.in_observations:
            # Continue collecting observations until we hit a separator or new step
            if (
                line.startswith("━")
                or line.startswith("[Step")
                or line.startswith("Step")
                or "Duration" in line
            ):
                # End of observations
                if self.observations_buffer:
                    obs_text = "\n".join(self.observations_buffer)
                    self.capture.update_observations(obs_text)
                self.in_observations = False
                self.observations_buffer = []
            else:
                self.observations_buffer.append(clean_line)


async def stream_agent_execution_simple(
    latest_user_message: str,
    session_id: Optional[str],
    conversation_messages: Optional[Sequence[Dict[str, Any]]],
    image_inputs: Optional[List[Image.Image]] = None,
) -> AsyncGenerator[str, None]:
    """Simple streaming of agent execution with optional conversation context."""

    capture = AgentCapture()
    history_transcript = ""
    if conversation_messages:
        history_transcript = build_conversation_transcript(conversation_messages[:-1])

    agent_input = latest_user_message
    if history_transcript:
        agent_input = (
            f"{latest_user_message}\n\n"
            "Earlier conversation for context:\n"
            f"{history_transcript}\n"
            "Respond to the user while remaining consistent with this history. "
            "Use the final_answer tool for your reply."
        )

    agent_input = (
        f"{agent_input}\n\n"
        "Format the final answer in Markdown so the UI can render tables, lists, and code blocks when helpful."
    )

    try:
        # Initial step
        capture.add_step("Starting Agent", f"Processing query: {latest_user_message}")
        yield f"data: {json.dumps(capture.events[-1])}\n\n"

        # Set up log interception
        interceptor = LogInterceptor(capture)
        original_stdout = sys.stdout

        try:
            # Intercept stdout
            sys.stdout = interceptor

            # Run agent
            agent = get_agent()

            # Simulate real-time by yielding events periodically
            loop = asyncio.get_event_loop()

            # Run agent in executor
            run_callable = partial(agent.run, agent_input, images=image_inputs)
            result_future = loop.run_in_executor(None, run_callable)

            # Poll for new events while agent runs
            last_event_count = len(capture.events)

            while not result_future.done():
                await asyncio.sleep(0.5)  # Check every 500ms

                # Yield any new events
                if len(capture.events) > last_event_count:
                    for event in capture.events[last_event_count:]:
                        yield f"data: {json.dumps(event)}\n\n"
                    last_event_count = len(capture.events)

            # Get final result
            result = await result_future
            result_text = str(result)

            # Yield any remaining events
            if len(capture.events) > last_event_count:
                for event in capture.events[last_event_count:]:
                    yield f"data: {json.dumps(event)}\n\n"

        finally:
            # Restore stdout
            sys.stdout = original_stdout

        # Final completion step
        capture.add_step("Agent Complete", "Finished processing")
        yield f"data: {json.dumps(capture.events[-1])}\n\n"

        if session_id is not None:
            try:
                append_message_to_session(
                    session_id=session_id,
                    sender=ChatMessageRole.ASSISTANT,
                    content=result_text,
                    timestamp=datetime.now(timezone.utc),
                )
            except Exception:
                logger.opt(exception=True).warning(
                    "Failed to append assistant message to chat session %s", session_id
                )

        # Send final result
        response_data = {
            "result": result_text,
            "success": True,
            "chat_session_id": session_id,
            "execution_steps": [
                ExecutionStep(**step).model_dump() for step in capture.steps
            ],
        }
        yield f"data: {json.dumps({'type': 'result', 'data': response_data})}\n\n"

    except Exception as e:
        if session_id is not None:
            try:
                append_message_to_session(
                    session_id=session_id,
                    sender=ChatMessageRole.ASSISTANT,
                    content=f"[error] {e}",
                    timestamp=datetime.now(timezone.utc),
                )
            except Exception:
                logger.opt(exception=True).warning(
                    "Failed to append error message to chat session %s", session_id
                )
        # Send error
        error_data = {
            "result": "",
            "success": False,
            "error": str(e),
            "chat_session_id": session_id,
            "execution_steps": [
                ExecutionStep(**step).model_dump() for step in capture.steps
            ],
        }
        yield f"data: {json.dumps({'type': 'error', 'data': error_data})}\n\n"

    finally:
        # Always send done signal
        yield f"data: {json.dumps({'type': 'done'})}\n\n"


async def stream_csv_analysis(
    latest_user_message: str,
    session_id: Optional[str],
    csv_attachment: Dict[str, Any],
    csv_bytes: bytes,
) -> AsyncGenerator[str, None]:
    loop = asyncio.get_event_loop()
    steps: List[Dict[str, Any]] = []

    dataset_name = csv_attachment.get("file_name") or "CSV dataset"
    load_step = ExecutionStep(
        step_number=1,
        title="Loading CSV dataset",
        description=f"Parsing {dataset_name}",
        timestamp=time.time(),
    ).model_dump()
    steps.append(load_step)
    yield f"data: {json.dumps({'type': 'step', 'data': load_step})}\n\n"

    try:
        dataframe = await loop.run_in_executor(None, _read_csv_dataframe, csv_bytes)
    except Exception as exc:
        logger.exception("Failed to parse CSV attachment %s", csv_attachment.get("object_key"))
        error_data = {
            "result": "",
            "success": False,
            "error": f"Failed to parse the CSV file: {exc}",
            "chat_session_id": session_id,
            "execution_steps": steps,
        }
        yield f"data: {json.dumps({'type': 'error', 'data': error_data})}\n\n"
        yield f"data: {json.dumps({'type': 'done'})}\n\n"
        return

    request_preview = latest_user_message.strip() or "dataset summary"
    if len(request_preview) > 80:
        request_preview = request_preview[:77] + "..."

    analysis_step = ExecutionStep(
        step_number=2,
        title="Analyzing dataset request",
        description=f"Processing: {request_preview}",
        timestamp=time.time(),
    ).model_dump()
    steps.append(analysis_step)
    yield f"data: {json.dumps({'type': 'step', 'data': analysis_step})}\n\n"

    try:
        generator = partial(generate_csv_response, latest_user_message, dataframe, csv_attachment)
        result_text = await loop.run_in_executor(None, generator)
    except Exception as exc:
        logger.exception("Failed to analyze CSV attachment %s", csv_attachment.get("object_key"))
        error_data = {
            "result": "",
            "success": False,
            "error": f"Failed to analyze the CSV file: {exc}",
            "chat_session_id": session_id,
            "execution_steps": steps,
        }
        yield f"data: {json.dumps({'type': 'error', 'data': error_data})}\n\n"
        yield f"data: {json.dumps({'type': 'done'})}\n\n"
        return

    if session_id is not None:
        try:
            append_message_to_session(
                session_id=session_id,
                sender=ChatMessageRole.ASSISTANT,
                content=result_text,
                timestamp=datetime.now(timezone.utc),
            )
        except Exception:
            logger.opt(exception=True).warning(
                "Failed to append assistant CSV message to chat session %s", session_id
            )

    response_data = {
        "result": result_text,
        "success": True,
        "chat_session_id": session_id,
        "execution_steps": steps,
    }
    yield f"data: {json.dumps({'type': 'result', 'data': response_data})}\n\n"
    yield f"data: {json.dumps({'type': 'done'})}\n\n"


async def stream_image_completion(
    latest_user_message: str,
    session_id: Optional[str],
    image_data_urls: Sequence[str],
    history_transcript: str,
) -> AsyncGenerator[str, None]:
    loop = asyncio.get_event_loop()

    # Emit a simple pseudo-step so the UI shows activity
    step_payload = ExecutionStep(
        step_number=1,
        title="Processing image",
        description="Submitting the image question to the model",
        timestamp=time.time(),
    ).model_dump()
    yield f"data: {json.dumps({'type': 'step', 'data': step_payload})}\n\n"

    try:
        result_text = await loop.run_in_executor(
            None,
            partial(
                _call_model_with_images,
                latest_user_message,
                list(image_data_urls),
                history_transcript.strip() if history_transcript else None,
            ),
        )

        if session_id is not None:
            try:
                append_message_to_session(
                    session_id=session_id,
                    sender=ChatMessageRole.ASSISTANT,
                    content=result_text,
                    timestamp=datetime.now(timezone.utc),
                )
            except Exception:
                logger.opt(exception=True).warning(
                    "Failed to append assistant message to chat session %s", session_id
                )

        response_data = {
            "result": result_text,
            "success": True,
            "chat_session_id": session_id,
            "execution_steps": [step_payload],
        }
        yield f"data: {json.dumps({'type': 'result', 'data': response_data})}\n\n"

    except Exception as exc:
        if session_id is not None:
            try:
                append_message_to_session(
                    session_id=session_id,
                    sender=ChatMessageRole.ASSISTANT,
                    content=f"[error] {exc}",
                    timestamp=datetime.now(timezone.utc),
                )
            except Exception:
                logger.opt(exception=True).warning(
                    "Failed to append error message to chat session %s", session_id
                )

        error_data = {
            "result": "",
            "success": False,
            "error": str(exc),
            "chat_session_id": session_id,
            "execution_steps": [step_payload],
        }
        yield f"data: {json.dumps({'type': 'error', 'data': error_data})}\n\n"

    finally:
        yield f"data: {json.dumps({'type': 'done'})}\n\n"


@app.post("/v1/chat/stream", tags=["chat"])
async def stream_agent_task(
    request: Request, current_user: Dict[str, Any] = Depends(get_current_user)
) -> StreamingResponse:
    """
    Stream agent execution in real-time
    """
    parsed_request = await parse_chat_request(request)

    timestamp = datetime.now(timezone.utc)
    latest_user_message = parsed_request.task
    session_id: Optional[str] = None
    conversation_messages: List[Dict[str, Any]] = [
        {
            "sender": ChatMessageRole.USER,
            "content": latest_user_message,
            "timestamp": timestamp,
        }
    ]

    attachment_records: List[Dict[str, Any]] = []
    image_inputs: List[Image.Image] = []
    image_data_urls: List[str] = []
    csv_attachment_record: Optional[Dict[str, Any]] = None
    csv_bytes: Optional[bytes] = None

    if parsed_request.attachment is not None:
        if parsed_request.attachment.attachment_type == "image":
            attachment_record, pil_image, data_url = prepare_image_attachment(
                parsed_request.attachment
            )
            attachment_records.append(attachment_record)
            image_inputs.append(pil_image)
            image_data_urls.append(data_url)
        elif parsed_request.attachment.attachment_type == "csv":
            attachment_record, csv_bytes = prepare_csv_attachment(
                parsed_request.attachment
            )
            attachment_records.append(attachment_record)
            csv_attachment_record = attachment_record
        if attachment_records:
            conversation_messages[-1]["attachments"] = attachment_records

    if parsed_request.session_id:
        try:
            existing_session = get_chat_session_for_user(
                parsed_request.session_id, current_user["_id"]
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid session identifier",
            ) from None

        if existing_session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chat session not found",
            )

        session_id = parsed_request.session_id
        conversation_messages = list(existing_session["messages"])
        new_message = {
            "sender": ChatMessageRole.USER,
            "content": latest_user_message,
            "timestamp": timestamp,
        }
        if attachment_records:
            new_message["attachments"] = attachment_records
        conversation_messages.append(new_message)

        try:
            append_message_to_session(
                session_id=session_id,
                sender=ChatMessageRole.USER,
                content=latest_user_message,
                timestamp=timestamp,
                attachments=attachment_records if attachment_records else None,
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid session identifier",
            ) from None
        except Exception:
            logger.opt(exception=True).warning(
                "Failed to append user message to chat session %s", session_id
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to update chat session.",
            ) from None
    else:
        try:
            session_id = create_chat_session(
                user_id=current_user["_id"],
                sender=ChatMessageRole.USER,
                content=latest_user_message,
                timestamp=timestamp,
                attachments=attachment_records if attachment_records else None,
            )
        except ValueError:
            logger.warning(
                "Unable to create chat session: invalid user id %s", current_user["_id"]
            )
            session_id = None
        except Exception:
            logger.opt(exception=True).warning(
                "Failed to create chat session for user %s", current_user["_id"]
            )
            session_id = None

    history_transcript = ""
    if conversation_messages:
        history_transcript = build_conversation_transcript(conversation_messages[:-1])

    csv_analysis_attachment = csv_attachment_record
    csv_analysis_bytes = csv_bytes
    if csv_analysis_attachment is None:
        existing_csv = _find_latest_csv_attachment(conversation_messages[:-1])
        if existing_csv is None and conversation_messages:
            existing_csv = _find_latest_csv_attachment(conversation_messages)
        if existing_csv is not None:
            csv_analysis_attachment = existing_csv
            object_key = existing_csv.get("object_key")
            if object_key:
                try:
                    csv_analysis_bytes = download_object_bytes(object_key)
                except RuntimeError:
                    logger.warning(
                        "Failed to download CSV attachment %s for analysis.",
                        object_key,
                    )
                    csv_analysis_bytes = None

    if csv_analysis_attachment is not None and csv_analysis_bytes:
        return StreamingResponse(
            stream_csv_analysis(
                latest_user_message=latest_user_message,
                session_id=session_id,
                csv_attachment=csv_analysis_attachment,
                csv_bytes=csv_analysis_bytes,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    if image_data_urls:
        return StreamingResponse(
            stream_image_completion(
                latest_user_message=latest_user_message,
                session_id=session_id,
                image_data_urls=image_data_urls,
                history_transcript=history_transcript,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return StreamingResponse(
        stream_agent_execution_simple(
            latest_user_message=latest_user_message,
            session_id=session_id,
            conversation_messages=conversation_messages
            if conversation_messages
            else None,
            image_inputs=image_inputs if image_inputs else None,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        },
    )


@app.post("/v1/chat", response_model=TaskResponse, tags=["chat"])
async def run_agent_task(
    request: Request, current_user: Dict[str, Any] = Depends(get_current_user)
) -> TaskResponse:
    """
    Run a task on the agent and get the result.

    This endpoint runs the agent task asynchronously and returns the result.
    Requires a valid access token in the Authorization header.
    """

    parsed_request = await parse_chat_request(request)

    timestamp = datetime.now(timezone.utc)
    latest_user_message = parsed_request.task
    session_id: Optional[str] = None
    conversation_messages: List[Dict[str, Any]] = [
        {
            "sender": ChatMessageRole.USER,
            "content": latest_user_message,
            "timestamp": timestamp,
        }
    ]

    attachment_records: List[Dict[str, Any]] = []
    image_inputs: List[Image.Image] = []
    image_data_urls: List[str] = []
    csv_attachment_record: Optional[Dict[str, Any]] = None
    csv_bytes: Optional[bytes] = None

    if parsed_request.attachment is not None:
        if parsed_request.attachment.attachment_type == "image":
            attachment_record, pil_image, data_url = prepare_image_attachment(
                parsed_request.attachment
            )
            attachment_records.append(attachment_record)
            image_inputs.append(pil_image)
            image_data_urls.append(data_url)
        elif parsed_request.attachment.attachment_type == "csv":
            attachment_record, csv_bytes = prepare_csv_attachment(
                parsed_request.attachment
            )
            attachment_records.append(attachment_record)
            csv_attachment_record = attachment_record
        if attachment_records:
            conversation_messages[-1]["attachments"] = attachment_records

    if parsed_request.session_id:
        try:
            existing_session = get_chat_session_for_user(
                parsed_request.session_id, current_user["_id"]
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid session identifier",
            ) from None

        if existing_session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chat session not found",
            )

        session_id = parsed_request.session_id
        conversation_messages = list(existing_session["messages"])
        new_message = {
            "sender": ChatMessageRole.USER,
            "content": latest_user_message,
            "timestamp": timestamp,
        }
        if attachment_records:
            new_message["attachments"] = attachment_records
        conversation_messages.append(new_message)

        try:
            append_message_to_session(
                session_id=session_id,
                sender=ChatMessageRole.USER,
                content=latest_user_message,
                timestamp=timestamp,
                attachments=attachment_records if attachment_records else None,
            )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid session identifier",
            ) from None
        except Exception:
            logger.opt(exception=True).warning(
                "Failed to append user message to chat session %s", session_id
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to update chat session.",
            ) from None
    else:
        try:
            session_id = create_chat_session(
                user_id=current_user["_id"],
                sender=ChatMessageRole.USER,
                content=latest_user_message,
                timestamp=timestamp,
                attachments=attachment_records if attachment_records else None,
            )
        except ValueError:
            logger.warning(
                "Unable to create chat session: invalid user id %s", current_user["_id"]
            )
            session_id = None
        except Exception:
            logger.opt(exception=True).warning(
                "Failed to create chat session for user %s", current_user["_id"]
            )
            session_id = None

    history_transcript = ""
    if conversation_messages:
        history_transcript = build_conversation_transcript(conversation_messages[:-1])

    csv_analysis_attachment = csv_attachment_record
    csv_analysis_bytes = csv_bytes
    if csv_analysis_attachment is None:
        existing_csv = _find_latest_csv_attachment(conversation_messages[:-1])
        if existing_csv is None and conversation_messages:
            existing_csv = _find_latest_csv_attachment(conversation_messages)
        if existing_csv is not None:
            csv_analysis_attachment = existing_csv
            object_key = existing_csv.get("object_key")
            if object_key:
                try:
                    csv_analysis_bytes = download_object_bytes(object_key)
                except RuntimeError:
                    logger.warning(
                        "Failed to download CSV attachment %s for analysis.",
                        object_key,
                    )
                    csv_analysis_bytes = None

    if csv_analysis_attachment is not None and csv_analysis_bytes:
        loop = asyncio.get_event_loop()
        try:
            dataframe = await loop.run_in_executor(
                None, _read_csv_dataframe, csv_analysis_bytes
            )
            result_text = await loop.run_in_executor(
                None,
                partial(
                    generate_csv_response,
                    latest_user_message,
                    dataframe,
                    csv_analysis_attachment,
                ),
            )
        except Exception as exc:
            logger.exception("CSV analysis failed for session %s", session_id)
            if session_id is not None:
                try:
                    append_message_to_session(
                        session_id=session_id,
                        sender=ChatMessageRole.ASSISTANT,
                        content=f"[error] Failed to analyse CSV: {exc}",
                        timestamp=datetime.now(timezone.utc),
                    )
                except Exception:
                    logger.opt(exception=True).warning(
                        "Failed to append CSV error message to chat session %s", session_id
                    )
            return TaskResponse(
                result="",
                success=False,
                error=f"Failed to analyse the CSV: {exc}",
                chat_session_id=session_id,
                execution_steps=[],
            )

        if session_id is not None:
            try:
                append_message_to_session(
                    session_id=session_id,
                    sender=ChatMessageRole.ASSISTANT,
                    content=result_text,
                    timestamp=datetime.now(timezone.utc),
                )
            except Exception:
                logger.opt(exception=True).warning(
                    "Failed to append assistant CSV message to chat session %s", session_id
                )

        return TaskResponse(
            result=result_text,
            success=True,
            chat_session_id=session_id,
            execution_steps=[],
        )

    if image_data_urls:
        try:
            result_text = _call_model_with_images(
                latest_user_message,
                image_data_urls,
                history_transcript if history_transcript else None,
            )

            if session_id is not None:
                try:
                    append_message_to_session(
                        session_id=session_id,
                        sender=ChatMessageRole.ASSISTANT,
                        content=result_text,
                        timestamp=datetime.now(timezone.utc),
                    )
                except Exception:
                    logger.opt(exception=True).warning(
                        "Failed to append assistant message to chat session %s", session_id
                    )

            return TaskResponse(
                result=result_text,
                success=True,
                chat_session_id=session_id,
                execution_steps=[],
            )

        except Exception as exc:
            if session_id is not None:
                try:
                    append_message_to_session(
                        session_id=session_id,
                        sender=ChatMessageRole.ASSISTANT,
                        content=f"[error] {exc}",
                        timestamp=datetime.now(timezone.utc),
                    )
                except Exception:
                    logger.opt(exception=True).warning(
                        "Failed to append error message to chat session %s", session_id
                    )

            return TaskResponse(
                result="",
                success=False,
                error=str(exc),
                chat_session_id=session_id,
                execution_steps=[],
            )

    try:
        agent = get_agent()
        loop = asyncio.get_event_loop()
        agent_prompt = (
            (
                f"{latest_user_message}\n\n"
                "Earlier conversation for context:\n"
                f"{history_transcript}\n"
                "Respond to the user while remaining consistent with this history. "
                "Use the final_answer tool for your reply."
            )
            if history_transcript
            else latest_user_message
        )
        agent_prompt = (
            f"{agent_prompt}\n\n"
            "Format the final answer in Markdown so the UI can render tables, lists, and code blocks when helpful."
        )

        run_callable = partial(
            agent.run,
            agent_prompt,
            images=image_inputs if image_inputs else None,
        )
        result = await loop.run_in_executor(None, run_callable)
        result_text = str(result)

        if session_id is not None:
            try:
                append_message_to_session(
                    session_id=session_id,
                    sender=ChatMessageRole.ASSISTANT,
                    content=result_text,
                    timestamp=datetime.now(timezone.utc),
                )
            except Exception:
                logger.opt(exception=True).warning(
                    "Failed to append assistant message to chat session %s", session_id
                )

        return TaskResponse(
            result=result_text,
            success=True,
            chat_session_id=session_id,
        )

    except Exception as e:
        if session_id is not None:
            try:
                append_message_to_session(
                    session_id=session_id,
                    sender=ChatMessageRole.ASSISTANT,
                    content=f"[error] {e}",
                    timestamp=datetime.now(timezone.utc),
                )
            except Exception:
                logger.opt(exception=True).warning(
                    "Failed to append error message to chat session %s", session_id
                )

        return TaskResponse(
            result="",
            success=False,
            error=str(e),
            chat_session_id=session_id,
        )


@app.get("/v1/chat/attachments/{object_key:path}", tags=["chat"])
async def download_chat_attachment(
    object_key: str, current_user: Dict[str, Any] = Depends(get_current_user)
) -> StreamingResponse:
    attachment = find_attachment_for_user(object_key, current_user["_id"])
    if attachment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attachment not found",
        )

    try:
        body, storage_headers = get_object_stream(object_key)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attachment not found",
        ) from exc

    response_headers: Dict[str, str] = {}
    content_type = storage_headers.get("Content-Type", "application/octet-stream")
    content_length = storage_headers.get("Content-Length")
    if content_length:
        response_headers["Content-Length"] = content_length

    file_name = attachment.get("file_name")
    if file_name:
        response_headers["Content-Disposition"] = f'inline; filename="{file_name}"'

    def chunk_generator():
        try:
            for chunk in body.iter_chunks():
                if chunk:
                    yield chunk
        finally:
            body.close()

    return StreamingResponse(
        chunk_generator(),
        media_type=content_type,
        headers=response_headers,
    )


@app.get("/")
async def read_root():
    """Health check endpoint"""
    return {"message": "II-Chat API is running."}


@app.get("/health")
async def health_check():
    """Detailed health check endpoint"""
    agent = get_agent()
    return {
        "status": "healthy",
        "service": "II-Chat API",
        "agent_name": agent.name,
        "agent_max_steps": agent.max_steps,
    }
