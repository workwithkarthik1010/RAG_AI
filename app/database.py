import os
from pathlib import Path

os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT", "1")

from dotenv import load_dotenv

pg_bin = r"C:\Program Files\PostgreSQL\18\bin"
if os.path.isdir(pg_bin):
    os.add_dll_directory(pg_bin)
    os.environ["PATH"] = pg_bin + os.pathsep + os.environ.get("PATH", "")

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()
load_dotenv(Path(__file__).resolve().parent.parent / ".env.local", override=False)

from app.security import validate_production_security_config

validate_production_security_config()

database_provider = os.getenv("DATABASE_PROVIDER", "").strip().lower()
app_env = os.getenv("APP_ENV", "development").strip().lower()
if not database_provider:
    raise RuntimeError("DATABASE_PROVIDER must be explicitly configured")

if app_env == "production" and database_provider != "supabase":
    raise RuntimeError("Production database provider must be Supabase")

if database_provider == "supabase":
    configured_database_url = os.getenv("DATABASE_URL", "").strip()
    if configured_database_url:
        parsed_database_url = make_url(configured_database_url)
        if parsed_database_url.drivername not in {"postgresql", "postgresql+psycopg"}:
            raise RuntimeError("DATABASE_URL must use the PostgreSQL protocol")
        DATABASE_URL = parsed_database_url.set(
            drivername="postgresql+psycopg",
            query={"sslmode": os.getenv("SUPABASE_DB_SSLMODE", "require")},
        )
    else:
        supabase_password = os.getenv("SUPABASE_DB_PASSWORD")
        if not supabase_password:
            raise RuntimeError("SUPABASE_DB_PASSWORD is required when DATABASE_PROVIDER=supabase")

        DATABASE_URL = URL.create(
            drivername="postgresql+psycopg",
            username=os.getenv("SUPABASE_DB_USER", "postgres"),
            password=supabase_password,
            host=os.getenv("SUPABASE_DB_HOST", "db.oivsezsjsevgvvynuacz.supabase.co"),
            port=int(os.getenv("SUPABASE_DB_PORT", "5432")),
            database=os.getenv("SUPABASE_DB_NAME", "postgres"),
            query={"sslmode": os.getenv("SUPABASE_DB_SSLMODE", "require")},
        )
elif database_provider == "local":
    if app_env == "production":
        raise RuntimeError("Local PostgreSQL is not allowed when APP_ENV=production")
    local_password = os.getenv("LOCAL_DB_PASSWORD", "")
    if not local_password:
        raise RuntimeError("LOCAL_DB_PASSWORD is required when DATABASE_PROVIDER=local")
    DATABASE_URL = URL.create(
        drivername="postgresql+psycopg",
        username="postgres",
        password=local_password,
        host="127.0.0.1",
        port=5433,
        database="dumper",
    )
else:
    raise ValueError("DATABASE_PROVIDER must be either 'local' or 'supabase'")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
    max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5")),
    pool_recycle=int(os.getenv("DB_POOL_RECYCLE_SECONDS", "1800")),
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

