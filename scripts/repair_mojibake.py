"""Repara texto UTF-8 leído erróneamente con una codificación Windows."""
import json
import tomllib
from pathlib import Path
import psycopg

ROOT = Path(__file__).resolve().parents[1]
MARKERS = ("Ã", "Â", "â")

def repair(value):
    if isinstance(value, str):
        if not any(marker in value for marker in MARKERS):
            return value
        try:
            return value.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return value
    if isinstance(value, list):
        return [repair(item) for item in value]
    if isinstance(value, dict):
        return {key: repair(item) for key, item in value.items()}
    return value

config = tomllib.loads((ROOT / ".streamlit" / "secrets.toml").read_text(encoding="utf-8"))
changed = 0
with psycopg.connect(config["DATABASE_URL"]) as conn:
    rows = conn.execute("select id, italian, translation, note, conjugations from study_items").fetchall()
    for item_id, italian, translation, note, conjugations in rows:
        fixed = tuple(repair(value) for value in (italian, translation, note, conjugations))
        if fixed != (italian, translation, note, conjugations):
            conn.execute("update study_items set italian=%s, translation=%s, note=%s, conjugations=%s, updated_at=now() where id=%s", (*fixed[:3], json.dumps(fixed[3]) if fixed[3] else None, item_id))
            changed += 1
print(f"Registros reparados: {changed}")
