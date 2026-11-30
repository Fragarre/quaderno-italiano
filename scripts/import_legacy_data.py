"""Importa la biblioteca base de index.html a Neon. Es idempotente."""
import html, json, re, subprocess, tomllib
from pathlib import Path
import psycopg

ROOT = Path(__file__).resolve().parents[1]
VERB_TRANSLATIONS = {"Parlare: coniugazione completa":"hablar", "Potere: coniugazione completa":"poder", "Porre: coniugazione completa":"poner", "Salire: coniugazione completa":"subir", "Essere: coniugazione completa":"ser / estar", "Avere: coniugazione completa":"haber / tener", "Andare: coniugazione completa":"ir", "Fare: coniugazione completa":"hacer", "Venire: coniugazione completa":"venir", "Volere: coniugazione completa":"querer", "Dovere: coniugazione completa":"deber"}
def plain(value):
    value = re.sub(r"<(?:br|/p|/li|/h[1-6])[^>]*>", "\n", value, flags=re.I)
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(value)).strip()
def insert_if_missing(conn, section, italian, translation=None, note=None, conjugations=None):
    if conn.execute("select 1 from study_items where section=%s and italian=%s", (section, italian)).fetchone(): return False
    conn.execute("insert into study_items (section, italian, translation, note, conjugations) values (%s,%s,%s,%s,%s)", (section, italian, translation, note, json.dumps(conjugations) if conjugations else None))
    return True
def main():
    config = tomllib.loads((ROOT / ".streamlit" / "secrets.toml").read_text(encoding="utf-8"))
    raw = subprocess.run(["node", "scripts/export_legacy_data.mjs"], cwd=ROOT, check=True, text=True, encoding="utf-8", capture_output=True).stdout
    data, added = json.loads(raw), 0
    with psycopg.connect(config["DATABASE_URL"]) as conn:
        for card in data["grammar"]: added += insert_if_missing(conn, "Grammatica", card["title"], note=plain(card["body"]))
        for card in data["verbs"]:
            added += insert_if_missing(conn, "Verbi", card["title"], translation=VERB_TRANSLATIONS.get(card["title"]), note=plain(card["body"]) if "body" in card else None, conjugations=card.get("rows"))
        for card in data["vocab"]:
            for italian, translation in card["rows"][1:]: added += insert_if_missing(conn, "Vocabolario", italian, translation)
        for card in data["expressions"]:
            for italian, translation in card["rows"][1:]: added += insert_if_missing(conn, "Espressioni", italian, translation)
    print(f"Importación terminada: {added} registros nuevos.")
if __name__ == "__main__": main()
