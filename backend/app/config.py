"""Application configuration via pydantic-settings."""

from dataclasses import dataclass

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    url: str


CATEGORIES: list[Category] = [
    Category("flugmodelle",    "Flugmodelle",               "https://www.rc-network.de/forums/biete-flugmodelle.132/"),
    Category("schiffsmodelle", "Schiffsmodelle",            "https://www.rc-network.de/forums/biete-schiffsmodelle.133/"),
    Category("antriebstechnik","Antriebstechnik",           "https://www.rc-network.de/forums/biete-antriebstechnik.134/"),
    Category("rc-elektronik",  "RC-Elektronik & Zubehör",   "https://www.rc-network.de/forums/biete-rc-elektronik-zubeh%C3%B6r.135/"),
    Category("rc-cars",        "RC-Cars & Funktionsmodelle","https://www.rc-network.de/forums/biete-rc-cars-funktionsmodelle.146/"),
    Category("einzelteile",    "Einzelteile & Sonstiges",   "https://www.rc-network.de/forums/biete-einzelteile-sonstiges.136/"),
    Category("verschenken",    "Zu verschenken",            "https://www.rc-network.de/forums/zu-verschenken.11779439/"),
]

CATEGORY_KEYS: set[str] = {c.key for c in CATEGORIES}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    DATABASE_URL: str = "postgresql+asyncpg://rcscout:rcscout_dev@db:5432/rcscout"
    SCRAPE_DELAY: float = 2.0
    RECHECK_DELAY: float = 2.0
    RECHECK_BATCH_SIZE: int = 250

    # Required — no default (startup fails with clear error if missing)
    GOOGLE_CLIENT_ID: str
    GOOGLE_CLIENT_SECRET: str
    JWT_SECRET: str

    # Optional with sensible defaults
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_DAYS: int = 14
    PUBLIC_BASE_URL: str = "http://localhost:8002"   # used for OAuth redirect_uri
    FRONTEND_URL: str = "http://localhost:4200"
    ALLOWED_ORIGINS: str = "http://localhost:4200"  # comma-separated
    COOKIE_SECURE: bool = False  # set True in production (HTTPS)
    COOKIE_DOMAIN: str = ""  # e.g. ".rcn-scout.d2x-labs.de" in prod; empty = host-only (dev)

    # OpenRouter — optional, analysis disabled if not set or if LLM_ANALYSIS_ENABLED=false
    LLM_ANALYSIS_ENABLED: bool = True
    OPENROUTER_API_KEY: str = ""
    # Comma-separated list of free-tier models, tried in order on each call.
    # All listed models must support strict structured outputs (response_format=schema).
    # Refresh this list with: python -m app.analysis.list_free_models
    OPENROUTER_FREE_MODELS: str = (
        "qwen/qwen3-next-80b-a3b-instruct:free,"
        "nvidia/nemotron-3-super-120b-a12b:free,"
        "nvidia/nemotron-nano-9b-v2:free,"
        "arcee-ai/trinity-large-preview:free"
    )
    # Paid safety-net, used only when ALL free models in the list failed for a request.
    OPENROUTER_FALLBACK_MODEL: str = "mistralai/mistral-nemo"
    # One-off batch/backfill — paid, unlimited rate.
    OPENROUTER_BATCH_MODEL: str = "google/gemini-2.5-flash-lite"

    # Cascade tuning knobs — override via env as needed
    LLM_CASCADE_TOP_N: int = 4                # how many free models to keep in DB
    LLM_CASCADE_FAILURE_THRESHOLD: int = 3    # consecutive failures before disable
    LLM_CASCADE_DISABLE_HOURS: float = 1.0    # hours a disabled model stays out
    LLM_CASCADE_REFRESH_HOURS: float = 12.0   # how often to refresh from OpenRouter

    # Cockpit RS256 assertion auth (server-to-server, contract §8)
    COCKPIT_AUTH_ENABLED: bool = False           # master switch — feature dormant until configured
    COCKPIT_JWKS_URL: str = ""                    # e.g. https://admin.d2x-labs.de/.well-known/jwks.json
    COCKPIT_ISSUER: str = "d2x-cockpit"
    COCKPIT_AUDIENCE: str = "rcn-scraper-admin"
    COCKPIT_MAX_TOKEN_TTL_SECONDS: int = 300      # enforce exp - iat <= this
    COCKPIT_CLOCK_SKEW_SECONDS: int = 60

    # eBay Browse API — optional, eBay fetch disabled if not set
    ebay_client_id: str = ""
    ebay_client_secret: str = ""

    # Favorites status sweep (was TELEGRAM_FAV_*)
    FAV_SWEEP_INTERVAL_MIN: int = 60
    FAV_DELETED_DAYS: int = 3

    # Web Push (VAPID) — push disabled (no crash) when any field is empty
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: str = ""
    VAPID_SUBJECT: str = "mailto:marco.roth1983@googlemail.com"

    @property
    def web_push_enabled(self) -> bool:
        return bool(self.VAPID_PUBLIC_KEY and self.VAPID_PRIVATE_KEY and self.VAPID_SUBJECT)

    @property
    def openrouter_free_models_list(self) -> list[str]:
        """Parse comma-separated OPENROUTER_FREE_MODELS into a list of model IDs."""
        return [m.strip() for m in self.OPENROUTER_FREE_MODELS.split(",") if m.strip()]

    @field_validator("JWT_SECRET", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")
    @classmethod
    def must_not_be_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be empty")
        return v

    @field_validator("JWT_SECRET")
    @classmethod
    def jwt_secret_min_length(cls, v: str) -> str:
        # Fail startup on weak secrets — 32 characters is the practical minimum
        # for an HS256 signing key.
        if len(v.strip()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters long")
        return v

    @model_validator(mode="after")
    def cockpit_jwks_url_required_when_enabled(self) -> "Settings":
        if self.COCKPIT_AUTH_ENABLED:
            url = self.COCKPIT_JWKS_URL.strip()
            if not url:
                raise ValueError("COCKPIT_JWKS_URL must be set when COCKPIT_AUTH_ENABLED is True")
            if not url.startswith("https://"):
                raise ValueError("COCKPIT_JWKS_URL must be an https:// URL")
        return self

    @property
    def allowed_origins_list(self) -> list[str]:
        """Parse comma-separated ALLOWED_ORIGINS into a list."""
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]


settings = Settings()

# Maps our category slugs to eBay DE category IDs.
# IMPORTANT: verify IDs against GET /buy/browse/v1/category_tree/77 before going live.
# antriebstechnik / rc-elektronik / einzelteile intentionally share category 2577 to
# avoid triple-fetching the same eBay category. Category assignment per listing is
# derived from the LLM analysis, not the eBay category.
EBAY_CATEGORY_MAP: dict[str, int] = {
    "flugmodelle":    29332,  # RC Aircraft
    "schiffsmodelle": 29325,  # RC Boats & Watercraft
    "rc-cars":         2562,  # RC Cars, Trucks & Motorcycles
    "rc-teile":        2577,  # RC Accessories & Parts (covers antriebstechnik / rc-elektronik / einzelteile)
    # "verschenken" has no eBay equivalent — intentionally omitted
}
