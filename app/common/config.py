from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    db_a_url: str = "postgresql+psycopg://lab:lab@localhost:55432/db_a"
    db_c_url: str = "postgresql+psycopg://lab:lab@localhost:55432/db_c"
    db_p_url: str = "postgresql+psycopg://lab:lab@localhost:55432/db_p"
    db_f_url: str = "postgresql+psycopg://lab:lab@localhost:55432/db_f"
    db_r_url: str = "postgresql+psycopg://lab:lab@localhost:55432/db_r"
    db_n_url: str = "postgresql+psycopg://lab:lab@localhost:55432/db_n"
    db_x_url: str = "postgresql+psycopg://lab:lab@localhost:55432/db_x"
    development: bool = True

    jwt_secret: SecretStr = Field(min_length=32)
    jwt_issuer: str = Field(default="investment-portfolio", min_length=1)
    jwt_audience: str = Field(default="portfolio-graphql", min_length=1)
    session_ttl_seconds: int = Field(default=3600, ge=1, le=86400)
    redis_url: str = "redis://127.0.0.1:56379/0"
    redis_session_prefix: str = Field(default="portfolio:session:", pattern=r"^[a-zA-Z0-9:_-]{1,80}$")

    grpc_endpoints: dict[str, str] = Field(
        default_factory=lambda: {
            name: f"127.0.0.1:{50051 + i}"
            for i, name in enumerate(
                ("accounts", "catalog", "portfolio", "funds", "reports", "notifications", "analytics")
            )
        }
    )
    grpc_timeout_seconds: float = Field(default=10, gt=0, le=60)
    kafka_bootstrap_servers: str = "127.0.0.1:59092"
    kafka_topic: str = Field(default="portfolio.events.v1", pattern=r"^[a-zA-Z0-9._-]{1,160}$")
    kafka_group_prefix: str = "portfolio-v1"

    grpc_attempt_timeout_seconds: float = Field(default=3, gt=0, le=60)
    grpc_retry_attempts: int = Field(default=3, ge=1, le=5)
    retry_initial_seconds: float = Field(default=0.05, ge=0, le=2)
    retry_max_seconds: float = Field(default=0.5, ge=0, le=5)
    kafka_retry_initial_seconds: float = Field(default=0.25, ge=0.01, le=5)
    kafka_retry_max_seconds: float = Field(default=5, ge=0.01, le=60)
    catalog_cache_ttl_seconds: int = Field(default=30, ge=1, le=300)
