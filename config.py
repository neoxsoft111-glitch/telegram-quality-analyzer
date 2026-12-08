from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from typing import List
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    """Настройки приложения из .env файла."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Telegram Collector Bot
    collector_bot_token: str = Field(..., description="Токен бота-сборщика")

    # Telegram Admin Bot
    admin_bot_token: str = Field(..., description="Токен админ-бота")
    admin_user_ids: str = Field("0", description="ID администраторов через запятую")

    @property
    def admin_ids_list(self) -> List[int]:
        return [
            int(uid.strip())
            for uid in self.admin_user_ids.split(",")
            if uid.strip().isdigit()
        ]

    # Google Gemini
    gemini_api_key: str = Field(..., description="API-ключ Google Gemini")
    gemini_model: str = Field("gemini-2.0-flash", description="Модель Gemini")

    # PostgreSQL
    postgres_host: str = Field("localhost")
    postgres_port: int = Field(5432)
    postgres_user: str = Field("postgres")
    postgres_password: str = Field(...)
    postgres_db: str = Field("telegram_quality_analyzer")
    database_url: str = Field(...)


settings = Settings()