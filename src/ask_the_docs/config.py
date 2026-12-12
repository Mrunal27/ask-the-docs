"""Central configuration for Ask-the-Docs.

Every tunable value lives here. Precedence (highest first):
environment variables, then the .env file, then the defaults below.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from the environment and .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- LLM ---
    anthropic_api_key: SecretStr | None = None
    generation_model: str = "claude-haiku-5-5"
    judge_model: str = "claude-sonnet-5-5"
    judge_max_tokens: int = Field(default=4096, gt=0)
    # Grading needs more care than answering, so the judge thinks harder by default.
    judge_effort: Literal["low", "medium", "high"] = "medium"
    generation_max_tokens: int = Field(default=4096, gt=0)
    # Thinking depth/token spend; answering from given sources rarely needs more than low.
    generation_effort: Literal["low", "medium", "high"] = "low"

    # --- Embeddings & chunking (sizes are in characters, not tokens) ---
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_batch_size: int = Field(default=64, gt=0)
    chunk_size: int = Field(default=1000, gt=0)
    chunk_overlap: int = Field(default=150, ge=0)

    # --- Retrieval ---
    top_k: int = Field(default=1, gt=0)  # DEMO: deliberately weakened to show the gate fail

    # --- Storage ---
    corpus_dir: Path = Path("corpus")
    chroma_dir: Path = Path("data/chroma")
    chroma_collection: str = "sports_rules"

    # --- Evals ---
    golden_path: Path = Path("evals/golden.jsonl")
    eval_reports_dir: Path = Path("evals/reports")
    thresholds_path: Path = Path("evals/thresholds.yaml")
    eval_concurrency: int = Field(default=4, gt=0)  # parallel examples; bounded by API rate limits

    # --- Corpus building (`make corpus` only; nothing else touches the network) ---
    wikipedia_api_url: str = "https://en.wikipedia.org/w/api.php"
    # Wikimedia's robot policy requires contact info in the User-Agent (403 without it).
    http_user_agent: str = "ask-the-docs/0.1 (https://github.com/Mrunal27/ask-the-docs)"
    http_timeout_s: float = Field(default=30.0, gt=0)

    # --- Logging ---
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @model_validator(mode="after")
    def _overlap_smaller_than_chunk(self) -> Self:
        """Reject an overlap that would stop the chunker from advancing."""
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError(
                f"chunk_overlap ({self.chunk_overlap}) must be smaller than "
                f"chunk_size ({self.chunk_size})"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide Settings instance, built once and cached."""
    return Settings()
