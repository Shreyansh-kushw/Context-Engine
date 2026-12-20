import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("DATABASE_URL_ALEMBIC", "postgresql+psycopg://test:test@localhost/test")
os.environ.setdefault("GROQ_API_KEY", "test-key")
os.environ.setdefault("GROQ_MODEL", "test-model")
os.environ.setdefault("API_KEY", "test-api-key")
