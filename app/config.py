import os

from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import URL


class Settings(BaseModel):
    database_url: str | None = None
    postgres_host: str = "localhost"
    postgres_db: str = "taskflow"
    postgres_user: str = "taskflow"
    postgres_password: SecretStr | None = None
    redis_url: str = "redis://localhost:6379/0"
    holiday_cache_seconds: int = Field(default=86400, gt=0)

    @property
    def database_dsn(self) -> str | URL:
        return self.database_url or URL.create(
            "postgresql+psycopg2",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value() if self.postgres_password else None,
            host=self.postgres_host,
            database=self.postgres_db,
        )


def load_settings() -> Settings:
    values = dotenv_values(".env", interpolate=False)
    values.update(os.environ)
    return Settings.model_validate(
        {
            field: values[field.upper()]
            for field in Settings.model_fields
            if values.get(field.upper()) is not None
        }
    )


settings = load_settings()
