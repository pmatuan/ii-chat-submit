from __future__ import annotations

import mimetypes
from typing import BinaryIO, Optional, Tuple
from uuid import uuid4
import boto3
from botocore.client import BaseClient, Config
from botocore.exceptions import BotoCoreError, ClientError
from loguru import logger

from online.config import settings

_client: Optional[BaseClient] = None
_public_client: Optional[BaseClient] = None


def _build_config() -> Config:
    return Config(
        signature_version="s3v4",
        s3={
            "addressing_style": "path",
        },
    )


def _get_client():
    global _client
    if _client is not None:
        return _client

    _client = boto3.client(
        "s3",
        endpoint_url=settings.MINIO_ENDPOINT_URL,
        aws_access_key_id=settings.MINIO_ACCESS_KEY,
        aws_secret_access_key=settings.MINIO_SECRET_KEY,
        region_name=settings.MINIO_REGION,
        use_ssl=settings.MINIO_SECURE,
        config=_build_config(),
    )
    return _client


def _get_public_client() -> BaseClient:
    public_endpoint = settings.MINIO_PUBLIC_ENDPOINT_URL
    if not public_endpoint:
        return _get_client()

    global _public_client
    if _public_client is not None:
        return _public_client

    _public_client = boto3.client(
        "s3",
        endpoint_url=public_endpoint,
        aws_access_key_id=settings.MINIO_ACCESS_KEY,
        aws_secret_access_key=settings.MINIO_SECRET_KEY,
        region_name=settings.MINIO_REGION,
        use_ssl=settings.MINIO_SECURE,
        config=_build_config(),
    )
    return _public_client


def ensure_bucket_exists() -> None:
    client = _get_client()
    try:
        client.head_bucket(Bucket=settings.MINIO_BUCKET_NAME)
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code")
        if error_code in {"404", "NoSuchBucket"}:
            logger.info(
                "MinIO bucket %s not found, creating it.",
                settings.MINIO_BUCKET_NAME,
            )
            client.create_bucket(Bucket=settings.MINIO_BUCKET_NAME)
        else:
            raise


def generate_object_key(file_extension: str) -> str:
    suffix = file_extension.lower()
    if not suffix.startswith("."):
        suffix = f".{suffix}" if suffix else ""
    return f"chat/{uuid4().hex}{suffix}"


def upload_bytes(
    data: bytes,
    content_type: str | None,
    object_key: str | None = None,
    metadata: Optional[dict[str, str]] = None,
) -> str:
    client = _get_client()
    key = object_key or generate_object_key(
        mimetypes.guess_extension(content_type) if content_type else ""
    )
    put_kwargs = {
        "Bucket": settings.MINIO_BUCKET_NAME,
        "Key": key,
        "Body": data,
        "Metadata": metadata or {},
    }
    if content_type:
        put_kwargs["ContentType"] = content_type

    try:
        client.put_object(**put_kwargs)
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to upload object %s to MinIO", key)
        raise RuntimeError("Unable to upload attachment to storage.") from exc

    return key


def get_object_stream(object_key: str) -> Tuple[BinaryIO, dict[str, str]]:
    client = _get_client()
    try:
        response = client.get_object(
            Bucket=settings.MINIO_BUCKET_NAME, Key=object_key
        )
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to retrieve object %s from MinIO", object_key)
        raise RuntimeError("Unable to retrieve attachment from storage.") from exc

    body = response["Body"]
    headers = {
        "Content-Type": response.get("ContentType", "application/octet-stream"),
        "Content-Length": str(response.get("ContentLength", "")),
    }
    if "LastModified" in response:
        headers["Last-Modified"] = response["LastModified"].strftime(
            "%a, %d %b %Y %H:%M:%S GMT"
        )
    return body, headers


def download_object_bytes(object_key: str) -> bytes:
    client = _get_client()
    try:
        response = client.get_object(
            Bucket=settings.MINIO_BUCKET_NAME, Key=object_key
        )
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to download object %s from MinIO", object_key)
        raise RuntimeError("Unable to download attachment from storage.") from exc

    body = response["Body"]
    try:
        return body.read()
    finally:
        body.close()


def generate_presigned_get_url(
    object_key: str,
    expires_in: Optional[int] = None,
) -> str:
    client = _get_public_client()
    try:
        return client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": settings.MINIO_BUCKET_NAME,
                "Key": object_key,
            },
            ExpiresIn=expires_in
            if expires_in is not None
            else settings.MINIO_PRESIGNED_URL_EXPIRY_SECONDS,
        )
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to generate presigned URL for %s", object_key)
        raise RuntimeError("Unable to generate download URL for attachment.") from exc


def delete_object(object_key: str) -> None:
    client = _get_client()
    try:
        client.delete_object(Bucket=settings.MINIO_BUCKET_NAME, Key=object_key)
    except (ClientError, BotoCoreError) as exc:
        logger.exception("Failed to delete object %s from MinIO", object_key)
        raise RuntimeError("Unable to delete attachment from storage.") from exc
