import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import engine


migration_path = Path(__file__).with_name("phase5_embeddings.sql")

with engine.begin() as connection:
    connection.exec_driver_sql(migration_path.read_text(encoding="utf-8"))

print("Phase 5 migration applied successfully")
