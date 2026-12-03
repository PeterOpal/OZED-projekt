from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    """Application settings, read from environment variables or .env.

    Values are added stage by stage as the features that need them land:
    the database path arrives with persistence, the Ollama URL and model
    with the LLM service.
    """
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")
    storage_dir: Path = BASE_DIR / "storage"

    llm_num_ctx: int = 12000
    ollama_url: str = "http://localhost:11434"
    llm_model: str = "gpt-oss:20b"
    llm_timeout: float = 600.0
    questions_count: int = 15
    max_upload_size_mb: int = 20
    min_text_tokens: int = 40
    log_level: str = "INFO"

    @property
    def logs_dir(self) -> Path:
        return self.storage_dir / "logs"

    @property
    def uploads_dir(self) -> Path:
        return self.storage_dir / "uploads"

    @property
    def db_dir(self) -> Path:
        return self.storage_dir / "db"

@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
