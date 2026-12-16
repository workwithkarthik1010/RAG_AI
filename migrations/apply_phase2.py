import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import engine


migration_path = Path(__file__).with_name("phase2_multitenancy.sql")
migration_sql = migration_path.read_text(encoding="utf-8")

with engine.begin() as connection:
    connection.exec_driver_sql(migration_sql)

print("Phase 2 migration applied successfully")
