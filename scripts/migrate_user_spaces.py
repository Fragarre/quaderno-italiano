"""Apply the owner_id migration to the configured Neon database.

Run locally after DATABASE_URL is available in .streamlit/secrets.toml:
    python scripts/migrate_user_spaces.py
"""

from pathlib import Path
import tomllib

import psycopg


ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / ".streamlit" / "secrets.toml"
MIGRATION = ROOT / "sql" / "001_user_spaces.sql"


def main():
    if not SECRETS.exists():
        raise SystemExit("No existe .streamlit/secrets.toml.")
    database_url = tomllib.loads(SECRETS.read_text(encoding="utf-8")).get("DATABASE_URL")
    if not database_url:
        raise SystemExit("Falta DATABASE_URL en .streamlit/secrets.toml.")

    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(MIGRATION.read_text(encoding="utf-8"))
        total, owners = conn.execute(
            "select count(*), count(distinct owner_id) from study_items"
        ).fetchone()
    print(f"Migración aplicada: {total} apuntes en {owners} espacio(s).")


if __name__ == "__main__":
    main()
