import re
from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, RedisDsn, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PAYSTACK_API = "https://api.paystack.co"
FAKE_PAYSTACK_KEY = "sk_test_local_fake_gateway"  # public: only the local stand-in accepts it


class Settings(BaseSettings):
    """App settings, loaded from environment variables (and `.env` in development)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Cartopia API"
    environment: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    frontend_url: str = "http://localhost:3000"
    # Public base URL of this API, used to build absolute URLs for public media (product images).
    api_public_url: str = "http://localhost:8000"

    database_url: PostgresDsn = Field(
        default=PostgresDsn("postgresql+asyncpg://cartopia:cartopia@localhost:5432/cartopia")
    )
    database_echo: bool = False
    redis_url: RedisDsn = Field(default=RedisDsn("redis://localhost:6379/0"))

    # Storefronts live at {slug}.<root domain> (plan §5.14). Production: cartopia.ng
    storefront_root_domain: str = "localhost:3000"
    # A seller's own domain points here with a CNAME to stores.<root> or, for domains that can't
    # use one, an A record to one of these addresses (comma-separated).
    custom_domain_ips: str = ""
    # Local testing only: DNS answers read from this JSON file instead of the internet.
    dns_fake_file: str = ""

    # Comma-separated in env: CORS_ORIGINS=http://localhost:3000,https://staging.cartopia.ng
    cors_origins: str = "http://localhost:3000"

    # --- Auth (plan §2: JWT access + refresh in httpOnly cookies) ---
    secret_key: str = "dev-only-insecure-secret-key-change-me-in-prod"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    password_reset_ttl_minutes: int = 30
    # Cookies are shared by web + API. Locally both are on `localhost` (cookies ignore ports).
    # In production serve them as cartopia.ng + api.cartopia.ng and set COOKIE_DOMAIN=.cartopia.ng
    cookie_domain: str | None = None
    cookie_secure: bool = False
    login_rate_limit_per_minute: int = 10

    # --- Uploads (KYC documents, later product images) ---
    media_root: str = "media"
    max_upload_mb: int = 5
    max_video_mb: int = 30  # dispute evidence

    # --- Email ---
    email_backend: Literal["console", "smtp"] = "console"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    email_from: str = "Cartopia <no-reply@cartopia.ng>"

    currency: str = "NGN"

    # --- Payments (Paystack). Use sk_test_ keys outside production. ---
    paystack_secret_key: str = ""
    paystack_base_url: str = ""  # override only for local testing
    paystack_fake_url: str = "http://localhost:8027"  # used with the local test-gateway key

    # --- Web Push (VAPID). Generate with: python -m scripts.generate_vapid_keys ---
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:support@cartopia.ng"
    # Extra push endpoint hosts (host:port) for local testing. Not allowed outside dev/test.
    push_extra_allowed_hosts: str = ""

    @model_validator(mode="after")
    def _require_real_secret_in_prod(self) -> "Settings":
        if self.environment in ("staging", "production") and (
            self.secret_key.startswith("dev-only") or len(self.secret_key) < 32
        ):
            raise ValueError("Set a random SECRET_KEY of at least 32 characters")
        if self.environment in ("staging", "production") and self.push_extra_allowed_hosts:
            raise ValueError("PUSH_EXTRA_ALLOWED_HOSTS is for local testing only")
        if self.environment in ("staging", "production") and self.dns_fake_file:
            raise ValueError("DNS_FAKE_FILE is for local testing only")
        # Real money moves only in production, and production never talks to a stand-in.
        if self.environment != "production" and self.paystack_secret_key.startswith("sk_live_"):
            raise ValueError("Live Paystack keys are only allowed when ENVIRONMENT=production")
        if self.environment in ("staging", "production") and (
            self.paystack_secret_key == FAKE_PAYSTACK_KEY
            or self.paystack_base_url not in ("", PAYSTACK_API)
        ):
            raise ValueError("The test payment gateway is for local development only")
        return self

    @property
    def paystack_url(self) -> str:
        if self.paystack_base_url:
            return self.paystack_base_url.rstrip("/")
        if self.paystack_secret_key == FAKE_PAYSTACK_KEY:
            return self.paystack_fake_url.rstrip("/")
        return PAYSTACK_API

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def custom_domain_target(self) -> str:
        """The name sellers point their CNAME record at."""
        return f"stores.{self.storefront_root_domain.split(':')[0]}"

    def host_url(self, hostname: str, path: str = "") -> str:
        """An address on a store's own domain (development keeps the local port)."""
        secure = self.environment in ("staging", "production")
        _, _, port = self.storefront_root_domain.partition(":")
        return f"{'https' if secure else 'http'}://{hostname}{f':{port}' if port else ''}{path}"

    @property
    def storefront_origin_pattern(self) -> str:
        """Matches exactly one store subdomain of the root domain; HTTPS only outside dev."""
        scheme = "https" if self.environment in ("staging", "production") else "https?"
        label = r"[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])"
        return rf"{scheme}://{label}\.{re.escape(self.storefront_root_domain)}"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
