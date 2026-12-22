from pathlib import Path
from typing import Literal

from pydantic import PrivateAttr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]

SELECTABLE_MODELS: tuple[dict[str, str], ...] = (
    {"provider": "groq", "model": "openai/gpt-oss-20b"},
    {"provider": "groq", "model": "llama-3.3-70b-versatile"},
    {"provider": "gemini", "model": "gemini-2.5-flash"},
    {"provider": "gemini", "model": "gemini-3.1-flash-lite"},
)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "BrowseX API"
    app_version: str = "0.1.0"
    environment: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    allowed_origins: str | None = None
    frontend_url: str | None = None

    # Browser runtime & safety limits
    browser_headless: bool = True
    browser_navigation_timeout_ms: int = 10000
    browser_action_timeout_ms: int = 8000
    browser_max_text_length: int = 8000
    browser_max_elements: int = 50
    browser_max_response_bytes: int = 5 * 1024 * 1024
    screenshot_dir: str = "../screenshots"
    traces_dir: str = "../traces"

    # Gemini intelligence & planner settings
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = 30.0
    gemini_max_retries: int = 3
    planner_max_sources: int = 10
    planner_max_steps: int = 20
    planner_max_objective_length: int = 2000

    # Primary LLM provider & optional Groq settings
    llm_provider: Literal["groq", "gemini"] | None = None
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-20b"
    groq_timeout_seconds: float = 15.0

    _runtime_provider: Literal["groq", "gemini"] | None = PrivateAttr(default=None)
    _runtime_model: str | None = PrivateAttr(default=None)

    # Agent orchestration & persistence settings
    db_path: str = "browsex.db"
    agent_max_actions: int = 30
    agent_max_recovery_attempts: int = 2
    agent_max_task_duration_seconds: int = 600
    agent_max_parallel_tasks: int = 5
    agent_max_task_cost_usd: float = 0.50

    # Production API security, rate limits, and logging
    browsex_api_key: str | None = None
    browsex_auth_disabled: bool = True
    rate_limit_per_minute: int = 120
    log_format: str = "text"

    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Return parsed, deduplicated list of allowed CORS origins."""
        if self.environment.lower() == "production" and not (
            self.allowed_origins or self.frontend_url
        ):
            raw_sources = [
                o for o in self.cors_origins.split(",") if "localhost" not in o and "127.0.0.1" not in o
            ]
        else:
            raw_sources = [self.cors_origins]
        if self.allowed_origins:
            raw_sources.append(self.allowed_origins)
        if self.frontend_url:
            raw_sources.append(self.frontend_url)
        origins: list[str] = []
        seen: set[str] = set()
        for src in raw_sources:
            for origin in src.split(","):
                cleaned = origin.strip().rstrip("/")
                if cleaned and cleaned != "*" and cleaned not in seen:
                    seen.add(cleaned)
                    origins.append(cleaned)
        return origins

    @property
    def resolved_screenshot_dir(self) -> Path:
        """Resolve the configured screenshot directory to an absolute Path."""
        path = Path(self.screenshot_dir)
        if not path.is_absolute():
            path = (BACKEND_ROOT / path).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_traces_dir(self) -> Path:
        """Resolve the configured traces directory to an absolute Path."""
        path = Path(self.traces_dir)
        if not path.is_absolute():
            path = (BACKEND_ROOT / path).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def resolved_db_path(self) -> Path:
        """Resolve the SQLite database path relative to BACKEND_ROOT."""
        path = Path(self.db_path)
        if not path.is_absolute():
            path = (BACKEND_ROOT / path).resolve()
        return path

    @property
    def is_gemini_configured(self) -> bool:
        """Return True if a valid-looking Gemini API key is configured."""
        if not self.gemini_api_key:
            return False
        cleaned = self.gemini_api_key.strip()
        return bool(cleaned and cleaned != "your_gemini_api_key_here")

    @property
    def is_groq_configured(self) -> bool:
        """Return True if an optional Groq fallback API key is configured."""
        if not self.groq_api_key:
            return False
        cleaned = self.groq_api_key.strip()
        return bool(cleaned and cleaned != "your_groq_api_key_here")

    @property
    def active_provider(self) -> Literal["groq", "gemini"]:
        """Return the currently active LLM provider (per-task override first, then global)."""
        from app.core.telemetry import get_task_llm_override

        task_provider, _ = get_task_llm_override()
        if task_provider is not None:
            return task_provider
        if self._runtime_provider is not None:
            return self._runtime_provider
        if self.llm_provider is not None:
            return self.llm_provider
        return "groq" if self.is_groq_configured else "gemini"

    @property
    def active_model(self) -> str:
        """Return the currently active model name (per-task override first, then global)."""
        from app.core.telemetry import get_task_llm_override

        task_provider, task_model = get_task_llm_override()
        if task_model is not None:
            return task_model
        if task_provider is not None:
            return self.groq_model if task_provider == "groq" else self.gemini_model
        if self._runtime_model is not None:
            return self._runtime_model
        return self.groq_model if self.active_provider == "groq" else self.gemini_model

    @property
    def active_planner_label(self) -> str:
        """Return display label '<provider> · <model>' for UI and health checks."""
        return f"{self.active_provider} · {self.active_model}"

    def is_provider_configured(self, provider: Literal["groq", "gemini"]) -> bool:
        """Return True if the specified provider has an API key configured."""
        return self.is_groq_configured if provider == "groq" else self.is_gemini_configured

    def set_active_model(self, provider: Literal["groq", "gemini"], model: str) -> None:
        """Update runtime active provider and model without restarting FastAPI."""
        self._runtime_provider = provider
        self._runtime_model = model
        if provider == "groq":
            self.groq_model = model
        else:
            self.gemini_model = model

    def reset_active_model(self) -> None:
        """Clear runtime provider/model overrides."""
        self._runtime_provider = None
        self._runtime_model = None


settings = Settings()
