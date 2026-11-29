from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    app_host: str
    app_port: int
    app_base_url: str
    log_level: str
    max_token_usage_per_month: int

    atlassian_base_url: str
    atlassian_email: str
    atlassian_api_token: str

    confluence_mapping_space_key: str
    confluence_project_map_page_title: str
    confluence_service_map_page_title_prefix: str

    bitbucket_workspace: str
    bitbucket_email: str
    bitbucket_token: str

    litellm_model: str
    litellm_api_base: str | None
    litellm_api_key: str | None
    litellm_temperature: float
    reserved_completion_tokens: int

    webhook_shared_secret: str | None

    microsoft_app_id: str | None
    microsoft_app_password: str | None
    microsoft_app_tenant_id: str | None

    jwt_secret: str
    first_admin_email: str | None
    first_admin_password: str | None

    use_in_memory_run_store: bool
    use_in_memory_conversations: bool
    sqlite_db_path: str

    redis_host: str
    redis_port: int
    redis_db: int
    run_ttl_seconds: int
    redis_password: str | None = None

    enable_email_alias: bool = False

    # quando provedor é Cursor:
    cursor_timeout_seconds: int = 180
    cursor_node_path: str = "node"
    cursor_runtime: str = "local"


@lru_cache
def get_settings() -> Settings:
    load_dotenv()
    return Settings(
        app_host=os.getenv("APP_HOST", "127.0.0.1"),
        app_port=int(os.getenv("APP_PORT", "8083")),
        app_base_url=os.getenv("APP_BASE_URL", "http://localhost:8083").rstrip("/"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),

        max_token_usage_per_month=int(os.getenv("MAX_TOKEN_USAGE_PER_MONTH", "100000")),
        atlassian_base_url=os.getenv("ATLASSIAN_BASE_URL", "").rstrip("/"),
        atlassian_email=os.getenv("ATLASSIAN_EMAIL", ""),
        atlassian_api_token=os.getenv("ATLASSIAN_API_TOKEN", ""),
        confluence_mapping_space_key=os.getenv("CONFLUENCE_MAPPING_SPACE_KEY", "PROJECTSMAP"),
        confluence_project_map_page_title=os.getenv(
            "CONFLUENCE_PROJECT_MAP_PAGE_TITLE",
            "Mapeamento de Espaços Confluence e Repositórios",
        ),
        confluence_service_map_page_title_prefix=os.getenv(
            "CONFLUENCE_SERVICE_MAP_PAGE_TITLE_PREFIX",
            "Mapeamento de Serviços",
        ),
        bitbucket_workspace=os.getenv("BITBUCKET_WORKSPACE", ""),
        bitbucket_email=os.getenv("BITBUCKET_EMAIL", ""),
        bitbucket_token=os.getenv("BITBUCKET_TOKEN", ""),

        litellm_model=os.getenv("LITELLM_MODEL", "gpt-4o-mini"),
        litellm_api_base=os.getenv("LITELLM_API_BASE") or None,
        litellm_api_key=os.getenv("LITELLM_API_KEY") or None,
        litellm_temperature=float(os.getenv("LITELLM_TEMPERATURE", "0.2")),
        reserved_completion_tokens=int(os.getenv("RESERVED_COMPLETION_TOKENS", "4096")),

        webhook_shared_secret=os.getenv("WEBHOOK_SHARED_SECRET") or None,

        microsoft_app_id=os.getenv("MICROSOFT_APP_ID") or None,
        microsoft_app_password=os.getenv("MICROSOFT_APP_PASSWORD") or None,
        microsoft_app_tenant_id=os.getenv("MICROSOFT_APP_TENANT_ID") or None,

        jwt_secret=os.getenv("JWT_SECRET", "super-secret-key-change-me"),
        first_admin_email=os.getenv("FIRST_ADMIN_EMAIL") or None,
        first_admin_password=os.getenv("FIRST_ADMIN_PASSWORD") or None,

        use_in_memory_run_store=_env_bool("USE_IN_MEMORY_RUN_STORE", False),
        use_in_memory_conversations=_env_bool("USE_IN_MEMORY_CONVERSATIONS", False),
        sqlite_db_path=os.getenv("SQLITE_DB_PATH", "pipeline_bot.db"),

        redis_host=os.getenv("REDIS_HOST", "localhost"),
        redis_port=int(os.getenv("REDIS_PORT", "6379")),
        redis_db=int(os.getenv("REDIS_DB", "0")),
        redis_password=os.getenv("REDIS_PASSWORD") or None,
        run_ttl_seconds=int(os.getenv("RUN_TTL_SECONDS", str(6 * 30 * 24 * 60 * 60))),

        enable_email_alias=_env_bool("ENABLE_EMAIL_ALIAS", False),

        cursor_timeout_seconds=int(os.getenv("CURSOR_TIMEOUT_SECONDS") or "180"),
        cursor_node_path=(os.getenv("CURSOR_NODE_PATH") or "node").strip(),
        cursor_runtime=(os.getenv("CURSOR_RUNTIME") or "local").strip().lower(),
    )
