"""Environment-driven configuration for PantryPulse."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    clickhouse_url: str
    clickhouse_database: str
    clickhouse_user: str
    clickhouse_password: str
    llm_provider: str  # "bedrock" | "openai" | "offline"
    aws_region: str
    bedrock_model_id: str
    openai_api_base: str
    openai_api_key: str
    openai_model: str
    langfuse_host: str
    langfuse_public_key: str
    langfuse_secret_key: str
    clickstack_otlp_endpoint: str
    host: str
    port: int
    data_dir: Path

    @property
    def data_backend_mode(self) -> str:
        return "clickhouse-http" if self.clickhouse_url else "local-sqlite-fallback"

    @property
    def langfuse_mode(self) -> str:
        if self.langfuse_public_key and self.langfuse_secret_key:
            return "langfuse-cloud-live"
        return "langfuse-offline-jsonl"

    @classmethod
    def from_env(cls, data_dir_override: str | Path | None = None) -> "Settings":
        data_dir = Path(data_dir_override or os.getenv("PANTRYPULSE_DATA_DIR", "data"))
        return cls(
            clickhouse_url=os.getenv("CLICKHOUSE_URL", "").strip().rstrip("/"),
            clickhouse_database=os.getenv("CLICKHOUSE_DATABASE", "pantrypulse").strip(),
            clickhouse_user=os.getenv("CLICKHOUSE_USER", "default").strip(),
            clickhouse_password=os.getenv("CLICKHOUSE_PASSWORD", "").strip(),
            llm_provider=os.getenv("LLM_PROVIDER", "offline").strip().lower(),
            aws_region=os.getenv("AWS_REGION", "us-east-1").strip(),
            bedrock_model_id=os.getenv(
                "BEDROCK_MODEL_ID", "anthropic.claude-3-5-sonnet-20241022-v2:0"
            ).strip(),
            openai_api_base=os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1").strip().rstrip("/"),
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
            langfuse_host=os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com").strip().rstrip("/"),
            langfuse_public_key=os.getenv("LANGFUSE_PUBLIC_KEY", "").strip(),
            langfuse_secret_key=os.getenv("LANGFUSE_SECRET_KEY", "").strip(),
            clickstack_otlp_endpoint=os.getenv("CLICKSTACK_OTLP_ENDPOINT", "").strip(),
            host=os.getenv("PANTRYPULSE_HOST", "127.0.0.1").strip(),
            port=int(os.getenv("PANTRYPULSE_PORT", "8080")),
            data_dir=data_dir,
        )
