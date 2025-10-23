from loguru import logger
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    A Pydantic-based settings class for managing application configurations.
    """

    # --- Pydantic Settings ---
    model_config: SettingsConfigDict = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8"
    )

    # --- API Configuration ---
    GOOGLE_API_KEY: str | None = Field(
        default=None, description="API key for Google services."
    )

    # --- Auth Configuration ---
    JWT_SECRET_KEY: str = Field(
        default=None,
        description="Secret key used to sign JWT tokens.",
    )
    JWT_ALGORITHM: str = Field(
        default="HS256", description="Algorithm used for JWT token signing."
    )
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=15,
        description="Number of minutes before an access token expires.",
    )
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = Field(
        default=1,
        description="Number of days before a refresh token expires.",
    )

    # --- MongoDB Configuration ---
    MONGODB_DATABASE_NAME: str = Field(
        default="ii-chat-database",
        description="Name of the MongoDB database.",
    )
    MONGODB_URI: str = Field(
        default="",
        description="Connection URI for the MongoDB instance.",
    )

    # --- OpenRouter Configuration ---
    OPENROUTER_API_KEY: str | None = Field(
        default=None,
        description="API key for authenticating with the OpenRouter API.",
    )

    OPENROUTER_MODEL_ID: str | None = Field(
        default=None,
        description="Model use from OpenRouter API.",
    )

    OPENROUTER_PROVIDER: str = Field(
        default="openrouter",
        description="LiteLLM provider identifier for OpenRouter.",
    )

    OPENROUTER_API_BASE: str = Field(
        default="https://openrouter.ai/api/v1",
        description="Base URL for the OpenRouter API.",
    )

    # --- MinIO Storage Configuration ---
    MINIO_ENDPOINT_URL: str = Field(
        default="http://localhost:9000",
        description="Endpoint URL for the MinIO object storage service.",
    )
    MINIO_ACCESS_KEY: str = Field(
        default="minioadmin",
        description="Access key for MinIO authentication.",
    )
    MINIO_SECRET_KEY: str = Field(
        default="minioadmin",
        description="Secret key for MinIO authentication.",
    )
    MINIO_BUCKET_NAME: str = Field(
        default="ii-chat-media",
        description="Bucket name for storing uploaded chat assets.",
    )
    MINIO_REGION: str = Field(
        default="us-east-1",
        description="Region identifier used for MinIO's S3 compatibility.",
    )
    MINIO_SECURE: bool = Field(
        default=False,
        description="Whether to use HTTPS when connecting to MinIO.",
    )

    MINIO_PUBLIC_ENDPOINT_URL: str | None = Field(
        default=None,
        description="Public URL used when returning signed asset links.",
    )

    MINIO_PRESIGNED_URL_EXPIRY_SECONDS: int = Field(
        default=3600,
        description="Expiry (seconds) for generated presigned URLs.",
    )

try:
    settings = Settings()
except Exception as e:
    logger.error(f"Failed to load configuration: {e}")
    raise SystemExit(e)
