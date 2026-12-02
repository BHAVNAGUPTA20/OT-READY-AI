"""Central configuration loaded from environment variables (.env supported)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

try:  # optional dependency
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception:  # pragma: no cover
    pass


def _path(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else ROOT / p


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    use_llm: bool
    db_path: Path
    upload_dir: Path
    review_threshold: float
    domain_pack: str

    @property
    def llm_available(self) -> bool:
        return bool(self.gemini_api_key)


def get_settings() -> Settings:
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        use_llm=os.getenv("OTREADY_USE_LLM", "0").strip() in {"1", "true", "yes"},
        db_path=_path(os.getenv("OTREADY_DB_PATH", "data/otready.db")),
        upload_dir=_path(os.getenv("OTREADY_UPLOAD_DIR", "data/uploads")),
        review_threshold=float(os.getenv("OTREADY_REVIEW_THRESHOLD", "0.80")),
        domain_pack=os.getenv("OTREADY_DOMAIN_PACK", "ot_healthcare").strip(),
    )
