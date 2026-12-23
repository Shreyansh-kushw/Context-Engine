from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str
    database_url_alembic: str
    groq_api_key: str
    groq_model: str
    api_key: str
    cors_origins: str = "https://context-engine-alpha.vercel.app,http://localhost:3000"

    max_request_bytes: int = 100 * 1024 * 1024
    max_file_bytes: int = 25 * 1024 * 1024
    max_file_count: int = 10
    max_pdf_pages: int = 100
    max_image_width: int = 10000
    max_image_height: int = 10000
    max_extracted_text_bytes: int = 10 * 1024 * 1024


settings = Settings()
