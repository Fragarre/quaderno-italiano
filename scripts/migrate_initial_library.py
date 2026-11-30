"""Apply the initial-library migration to the configured Neon database."""

from pathlib import Path
import tomllib

import psycopg


ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / ".streamlit" / "secrets.toml"
MIGRATION = ROOT / "sql" / "002_initial_library.sql"


def main():
    database_url = tomllib.loads(SECRETS.read_text(encoding="utf-8")).get("DATABASE_URL")
    if not database_url:
        raise SystemExit("Falta DATABASE_URL en .streamlit/secrets.toml.")
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(MIGRATION.read_text(encoding="utf-8"))
        template = conn.execute(
            "select owner_id from library_profiles where is_template = true"
        ).fetchone()
        total = conn.execute("select count(*) from study_items").fetchone()[0]
    print(f"Biblioteca inicial preparada: {total} apuntes; plantilla: {template[0] if template else 'ninguna'}.")


if __name__ == "__main__":
    main()
