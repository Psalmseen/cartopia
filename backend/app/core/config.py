import re
from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr, field_validator, model_validator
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
    # Admins must sign in with a two-factor code. Unset: required in production only.
    admin_2fa_required: bool | None = None
    # With manual payouts: the remaining payout falls due this many days after the buyer has the
    # item. Returns and disputes close once it is paid, so this also shortens the return window.
    manual_final_payout_days: int = Field(default=1, ge=0, le=30)
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    password_reset_ttl_minutes: int = 30
    # Cookies are shared by web + API. Locally both are on `localhost` (cookies ignore ports).
    # In production serve them as cartopia.ng + api.cartopia.ng and set COOKIE_DOMAIN=.cartopia.ng
    cookie_domain: str | None = None
    cookie_secure: bool = False
    login_rate_limit_per_minute: int = 10  # per address and email
    login_rate_limit_per_address: int = 60  # per address, across emails (carriers share IPs)
    login_failures_per_hour: int = 50  # per email, across addresses
    api_rate_limit_per_minute: int = 1200  # every API call from one public address
    search_rate_limit_per_minute: int = 120

    # --- Uploads (KYC documents, later product images) ---
    media_root: str = "media"
    max_upload_mb: int = 5
    max_video_mb: int = 30  # dispute evidence
    # "s3": files are kept in an S3-compatible bucket and media_root is only a local cache.
    # For hosts whose disks are wiped on restart.
    storage_backend: Literal["local", "s3"] = "local"
    s3_endpoint_url: str = ""  # e.g. https://s3.eu-central-003.backblazeb2.com
    s3_region: str = ""
    s3_bucket: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: SecretStr = SecretStr("")

    # Set when the API sits behind the web server on a public address (see docs/RENDER_STAGING.md):
    # calls without this secret are refused, and the visitor's address comes from the web server.
    gateway_secret: SecretStr = SecretStr("")

    # --- Email ---
    # "brevo" sends over HTTPS (BREVO_API_KEY), for hosts that block SMTP ports.
    email_backend: Literal["console", "smtp", "brevo"] = "console"
    brevo_api_key: SecretStr = SecretStr("")
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_security: Literal["none", "starttls", "tls"] = "none"  # "none" only for local testing
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str = "Cartopia <no-reply@cartopia.ng>"

    currency: str = "NGN"

    # --- Observability. Errors go to Sentry only when a DSN is set. ---
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.0
    release: str = ""  # the deployed version, e.g. a git commit
    log_format: Literal["auto", "text", "json"] = "auto"  # auto: json on staging and production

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

    @field_validator("database_url", mode="before")
    @classmethod
    def _async_driver(cls, value: object) -> object:
        """Hosting providers hand out `postgresql://…?sslmode=require`; asyncpg wants its own."""
        if not isinstance(value, str):
            return value
        url = urlsplit(value.strip())
        if url.scheme not in ("postgres", "postgresql", "postgresql+asyncpg"):
            return value
        query = [
            ("ssl" if key == "sslmode" else key, item)
            for key, item in parse_qsl(url.query, keep_blank_values=True)
            if key != "channel_binding"
        ]
        return urlunsplit(url._replace(scheme="postgresql+asyncpg", query=urlencode(query)))

    @model_validator(mode="after")
    def _require_storage_settings(self) -> "Settings":
        if self.storage_backend != "s3":
            return self
        needed = {
            "S3_ENDPOINT_URL": self.s3_endpoint_url,
            "S3_BUCKET": self.s3_bucket,
            "S3_ACCESS_KEY_ID": self.s3_access_key_id,
            "S3_SECRET_ACCESS_KEY": self.s3_secret_access_key.get_secret_value(),
        }
        if missing := [name for name, value in needed.items() if not value]:
            raise ValueError("STORAGE_BACKEND=s3 also needs " + ", ".join(missing))
        return self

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

    @model_validator(mode="after")
    def _require_safe_production(self) -> "Settings":
        """Refuses to start a live site with development settings left on."""
        if self.environment != "production":
            return self
        problems = []
        if self.debug:
            problems.append("DEBUG must be false")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true")
        urls = [self.frontend_url, self.api_public_url, *self.cors_origin_list]
        if not all(u.startswith("https://") and "localhost" not in u for u in urls):
            problems.append("FRONTEND_URL, API_PUBLIC_URL and CORS_ORIGINS must be https addresses")
        if "localhost" in self.storefront_root_domain:
            problems.append("STOREFRONT_ROOT_DOMAIN must be the real domain")
        if self.email_backend == "brevo":
            if not self.brevo_api_key.get_secret_value():
                problems.append("BREVO_API_KEY must be set when EMAIL_BACKEND=brevo")
        elif self.email_backend != "smtp" or self.smtp_security == "none":
            problems.append(
                "EMAIL_BACKEND must be smtp with SMTP_SECURITY starttls or tls, or brevo"
            )
        if not self.paystack_secret_key.startswith(("sk_live_", "sk_test_")):
            problems.append("PAYSTACK_SECRET_KEY must be set")
        if problems:
            raise ValueError("Unsafe production settings: " + "; ".join(problems))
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

    def store_url(self, slug: str, path: str = "") -> str:
        """A store's own subdomain, e.g. https://lizzies-shoes.cartopia.com.ng."""
        host = self.storefront_root_domain.partition(":")[0]
        return self.host_url(f"{slug}.{host}", path)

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
