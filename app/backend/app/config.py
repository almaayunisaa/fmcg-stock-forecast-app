"""Runtime settings, read from environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE lines). Real environment variables win over the file."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


class Settings:
    def __init__(self) -> None:
        self.data_dir = Path(os.getenv("DATA_DIR", ROOT / "data"))
        # Comma-separated origins allowed to call the API from a browser (the Vercel frontend)
        self.allowed_origins = _list("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
        # Any port on the developer's own machine is allowed too (localhost:3001, :5173, 127.0.0.1:...).
        # Set ALLOWED_ORIGIN_REGEX to an empty value to turn this off.
        self.allowed_origin_regex = os.getenv("ALLOWED_ORIGIN_REGEX", r"^http://(localhost|127\.0\.0\.1)(:\d+)?$") or None
        # Requests per minute per client IP; heavy endpoints (scenario, optimize) have their own lower limit
        self.rate_limit_per_min = int(os.getenv("RATE_LIMIT_PER_MIN", "120"))
        self.heavy_rate_limit_per_min = int(os.getenv("HEAVY_RATE_LIMIT_PER_MIN", "20"))
        self.mc_paths = int(os.getenv("MC_PATHS", "1000"))
        self.mip_time_limit_s = float(os.getenv("MIP_TIME_LIMIT_S", "5"))
        self.seed = int(os.getenv("SEED", "42"))
        # Chat: global cap on LLM calls per UTC day (protects the free-tier quota), answer cache, input limits
        self.chat_daily_llm_calls = int(os.getenv("CHAT_DAILY_LLM_CALLS", "300"))
        self.chat_rate_limit_per_min = int(os.getenv("CHAT_RATE_LIMIT_PER_MIN", "6"))
        self.chat_cache_size = int(os.getenv("CHAT_CACHE_SIZE", "200"))
        self.chat_max_chars = int(os.getenv("CHAT_MAX_CHARS", "800"))
        self.chat_max_turns = int(os.getenv("CHAT_MAX_TURNS", "12"))
        self.llm_timeout_s = float(os.getenv("LLM_TIMEOUT_S", "60"))


settings = Settings()
