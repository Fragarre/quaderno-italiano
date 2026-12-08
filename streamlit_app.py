import html
import json
import re
import unicodedata
from contextlib import contextmanager
from pathlib import Path

import streamlit as st
from openai import OpenAI, OpenAIError
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

FLAG_ICON_PATH = Path(__file__).parent / "assets" / "italy-flag.png"

st.set_page_config(
    page_title="Quaderno d’italiano",
    page_icon=str(FLAG_ICON_PATH) if FLAG_ICON_PATH.exists() else "🇮🇹",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.html("""
<style>
[data-testid="stMainBlockContainer"] {
    max-width: 1080px;
    padding-top: 3.75rem;
    padding-bottom: 3rem;
}
.qi-header {
    margin-bottom: 0.65rem;
}
.qi-title-row {
    display: flex;
    align-items: center;
    gap: 0.65rem;
}
.qi-flag {
    flex: 0 0 auto;
    display: inline-flex;
    width: 34px;
    height: 23px;
    border-radius: 4px;
    overflow: hidden;
    border: 1px solid rgba(128, 128, 128, 0.3);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12);
}
.qi-flag-g { flex: 1; background: #009246; }
.qi-flag-w { flex: 1; background: #FFFFFF; }
.qi-flag-r { flex: 1; background: #CE2B37; }
.qi-title {
    margin: 0 !important;
    padding: 0 !important;
    font-size: 2rem !important;
    line-height: 1.15 !important;
    font-weight: 700 !important;
}
.qi-subtitle {
    margin: 0.25rem 0 0 0;
    opacity: 0.72;
    font-size: 0.92rem;
}
.qi-table-wrap {
    width: 100%;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    margin: 0.35rem 0 0.75rem 0;
    border: 1px solid rgba(128, 128, 128, 0.22);
    border-radius: 10px;
}
.qi-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.92rem;
    line-height: 1.35;
}
.qi-table th {
    text-align: left;
    font-weight: 600;
    padding: 0.55rem 0.7rem;
    background: rgba(128, 128, 128, 0.09);
    border-bottom: 1px solid rgba(128, 128, 128, 0.22);
    white-space: nowrap;
}
.qi-table td {
    padding: 0.5rem 0.7rem;
    border-bottom: 1px solid rgba(128, 128, 128, 0.13);
}
.qi-table tbody tr:last-child td {
    border-bottom: none;
}
.qi-table tbody tr:nth-child(even) {
    background: rgba(128, 128, 128, 0.035);
}
.qi-table td.qi-person {
    font-weight: 600;
    white-space: nowrap;
    opacity: 0.85;
}
.qi-table-compact td,
.qi-table-compact th {
    padding: 0.55rem 0.75rem;
    font-size: 0.98rem;
}
.qi-extra-forms {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.5rem;
    margin: 0.25rem 0 0.8rem 0;
}
.qi-extra-card {
    padding: 0.55rem 0.75rem;
    border: 1px solid rgba(128, 128, 128, 0.2);
    border-radius: 8px;
    background: rgba(128, 128, 128, 0.04);
    font-size: 0.92rem;
}
.qi-extra-label {
    font-size: 0.78rem;
    opacity: 0.72;
    margin-bottom: 0.1rem;
}
.qi-extra-value {
    font-weight: 600;
}
.st-key-mobile_conjugation { display: none; }
.st-key-pagination_bar [data-testid="stHorizontalBlock"] {
    align-items: center;
}
.st-key-pagination_bar p {
    text-align: center;
    margin: 0;
}
@media (max-width: 700px) {
    [data-testid="stMainBlockContainer"] {
        padding: 3.25rem 0.85rem 2.5rem 0.85rem;
    }
    .qi-title {
        font-size: 1.45rem !important;
    }
    .qi-subtitle {
        font-size: 0.84rem;
    }
    .st-key-desktop_conjugation { display: none; }
    .st-key-mobile_conjugation { display: block; }
    .st-key-library_cards [data-testid="stHorizontalBlock"] {
        flex-direction: column;
        gap: 0.45rem;
    }
    .st-key-library_cards [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        flex: 0 0 auto;
        width: 100%;
        min-width: 0;
    }
    .st-key-library_cards button {
        min-height: 2.75rem;
    }
    .st-key-library_cards button p {
        overflow-wrap: anywhere;
        text-align: left;
    }
    .st-key-pagination_bar [data-testid="stHorizontalBlock"],
    [class*="st-key-card_actions"] [data-testid="stHorizontalBlock"],
    .st-key-user_bar [data-testid="stHorizontalBlock"] {
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        align-items: center;
        gap: 0.5rem;
    }
    .st-key-pagination_bar [data-testid="stColumn"],
    [class*="st-key-card_actions"] [data-testid="stColumn"],
    .st-key-user_bar [data-testid="stColumn"] {
        min-width: 0 !important;
    }
    .qi-extra-forms {
        grid-template-columns: 1fr;
    }
    [role="dialog"] {
        max-width: calc(100vw - 0.75rem);
    }
}
</style>
""")

VIEWS = ["Biblioteca", "Aggiungi contenuto", "Aiuto"]
SECTIONS = ["Grammatica", "Verbi", "Vocabolario", "Espressioni"]
PEOPLE = ["io", "tu", "lui/lei", "noi", "voi", "loro"]
HEADERS = ["Persona", "Presente", "Passato prossimo", "Imperfetto", "Futuro", "Condizionale"]
LEGACY_OWNER = "legacy-single-user"


def secret(name, default=None):
    return st.secrets.get(name, default)


def auth_enabled():
    return bool(secret("AUTH_ENABLED", False))


@st.cache_resource(show_spinner=False)
def get_db_pool(url):
    return ConnectionPool(
        conninfo=url,
        min_size=1,
        max_size=5,
        timeout=15,
        max_idle=180,
        check=ConnectionPool.check_connection,
        kwargs={"autocommit": True, "row_factory": dict_row, "connect_timeout": 10},
    )


@st.cache_resource(show_spinner=False)
def get_openai_client(api_key):
    return OpenAI(api_key=api_key, max_retries=0)


@contextmanager
def db():
    url = secret("DATABASE_URL")
    if not url:
        raise RuntimeError("Falta DATABASE_URL en los Secrets.")
    with get_db_pool(url).connection() as conn:
        yield conn


def current_owner_id():
    """Return the private database namespace for the current visitor.

    Authentication remains opt-in so existing local and Streamlit deployments
    keep working until the OAuth secrets have been configured.
    """
    if not auth_enabled():
        st.session_state.is_administrator = False
        return LEGACY_OWNER

    if not st.user.is_logged_in:
        st.info("Accedi con Google per consultare il tuo quaderno personale.")
        st.button("Accedi con Google", on_click=st.login, type="primary")
        st.stop()

    issuer = st.user.get("iss", "")
    subject = st.user.get("sub", "")
    if not issuer or not subject:
        st.error("Google non ha fornito un identificatore utente valido.")
        st.stop()

    owner_id = f"{issuer}|{subject}"
    admin_email = str(secret("ADMIN_EMAIL", "")).strip().casefold()
    user_email = str(st.user.get("email", "")).strip().casefold()
    is_administrator = bool(admin_email and user_email == admin_email)
    st.session_state.is_administrator = is_administrator

    # The designated administrator receives the existing single-user notes on
    # their first login. Running once per session avoids a DB write on every rerun.
    if is_administrator and st.session_state.get("_legacy_claimed_owner") != owner_id:
        with db() as conn:
            conn.execute(
                "update study_items set owner_id=%s where owner_id=%s",
                (owner_id, LEGACY_OWNER),
            )
        st.session_state._legacy_claimed_owner = owner_id
    return owner_id


def prepare_initial_library(owner_id, is_administrator):
    """Copy the administrator's template once into an empty new library."""
    if not auth_enabled():
        return 0
    if st.session_state.get("_library_initialized_owner") == owner_id:
        return 0

    with db() as conn:
        if is_administrator:
            conn.execute("update library_profiles set is_template=false where owner_id<>%s and is_template", (owner_id,))
            conn.execute(
                "insert into library_profiles (owner_id, is_template) values (%s, true) "
                "on conflict (owner_id) do update set is_template=true",
                (owner_id,),
            )
            st.session_state._library_initialized_owner = owner_id
            return 0

        conn.execute(
            "insert into library_profiles (owner_id) values (%s) on conflict (owner_id) do nothing",
            (owner_id,),
        )
        profile = conn.execute(
            "select initialized_at from library_profiles where owner_id=%s", (owner_id,)
        ).fetchone()
        if profile["initialized_at"]:
            st.session_state._library_initialized_owner = owner_id
            return 0

        template = conn.execute(
            "select owner_id from library_profiles where is_template=true limit 1"
        ).fetchone()
        if not template:
            return 0

        existing = conn.execute(
            "select count(*) as total from study_items where owner_id=%s", (owner_id,)
        ).fetchone()["total"]
        copied = 0
        if existing == 0:
            copied = conn.execute(
                "insert into study_items (owner_id, section, italian, translation, note, conjugations) "
                "select %s, section, italian, translation, note, conjugations "
                "from study_items where owner_id=%s",
                (owner_id, template["owner_id"]),
            ).rowcount
        conn.execute(
            "update library_profiles set initialized_at=now() where owner_id=%s", (owner_id,)
        )
        st.session_state._library_initialized_owner = owner_id
        if copied:
            load_section_items.clear()
        return copied


ITALIAN_ARTICLE_RE = re.compile(
    r"^(?:(?:gli|uno|una|il|lo|la|le|un|i)\s+|(?:l|un)['’`]\s*)",
    re.IGNORECASE,
)


def _normalize_sort_text(text):
    cleaned = (text or "").strip()
    normalized = unicodedata.normalize("NFKD", cleaned)
    without_accents = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return re.sub(r"['’`]", "", without_accents).casefold()


def alphabetical_key(text, ignore_article=False):
    cleaned = (text or "").strip()
    primary = cleaned
    if ignore_article:
        stripped = ITALIAN_ARTICLE_RE.sub("", cleaned, count=1).strip()
        if stripped:
            primary = stripped
    return (_normalize_sort_text(primary), _normalize_sort_text(cleaned))


@st.cache_data(ttl=300, show_spinner=False)
def load_section_items(section, owner_id):
    sql = "select * from study_items where section=%s and owner_id=%s"
    # In the verbs section, complete conjugations form a study block before
    # generic notes such as verb groups or grammar reminders.
    if section == "Verbi":
        sql += " order by case when conjugations is null then 1 else 0 end, lower(trim(italian))"
    else:
        sql += " order by lower(trim(italian))"
    with db() as conn:
        rows = conn.execute(sql, (section, owner_id)).fetchall()
    if section == "Verbi":
        rows.sort(key=lambda item: (1 if item["conjugations"] is None else 0, alphabetical_key(item["italian"])))
    elif section == "Vocabolario":
        rows.sort(key=lambda item: alphabetical_key(item["italian"], ignore_article=True))
    else:
        rows.sort(key=lambda item: alphabetical_key(item["italian"]))
    return rows


def list_items(section, query, owner_id):
    items = load_section_items(section, owner_id)
    term = (query or "").strip().casefold()
    if not term:
        return items
    return [
        item for item in items
        if term in (item["italian"] or "").casefold()
        or term in (item["translation"] or "").casefold()
        or term in (item["note"] or "").casefold()
    ]


def save_item(section, italian, translation, note, owner_id, conjugations=None, item_id=None):
    italian = (italian or "").strip()
    translation = (translation or "").strip() or None
    note = (note or "").strip() or None
    with db() as conn:
        if item_id:
            conn.execute(
                "update study_items set section=%s, italian=%s, translation=%s, note=%s, conjugations=%s, updated_at=now() "
                "where id=%s and owner_id=%s",
                (
                    section,
                    italian,
                    translation,
                    note,
                    json.dumps(conjugations) if conjugations else None,
                    item_id,
                    owner_id,
                ),
            )
        else:
            conn.execute(
                "insert into study_items (owner_id, section, italian, translation, note, conjugations) "
                "values (%s,%s,%s,%s,%s,%s)",
                (
                    owner_id,
                    section,
                    italian,
                    translation,
                    note,
                    json.dumps(conjugations) if conjugations else None,
                ),
            )
    load_section_items.clear()


def delete_item(item_id, owner_id):
    with db() as conn:
        conn.execute("delete from study_items where id=%s and owner_id=%s", (item_id, owner_id))
    load_section_items.clear()


def get_item(item_id, owner_id):
    with db() as conn:
        return conn.execute("select * from study_items where id=%s and owner_id=%s", (item_id, owner_id)).fetchone()


def start_edit(item_id):
    st.session_state.editing_id = item_id
    st.session_state.view = "Aggiungi contenuto"


IMPERATIVE_PEOPLE = {"tu": "tu", "lei": "Lei", "noi": "noi", "voi": "voi", "loro": "Loro"}
CONJUGATION_FIELDS = ("person", "presente", "passatoProssimo", "imperfetto", "futuro", "condizionale")
NEW_TENSES = {"passatoRemoto": "Passato remoto", "congiuntivoPresente": "Congiuntivo presente"}
NEW_TENSES_INSTRUCTIONS = (
    "Includi il passato remoto dell'indicativo e il congiuntivo presente "
    "per io, tu, lui/lei, noi, voi, loro in quest'ordine. "
    "Scrivi le forme del congiuntivo senza la parola 'che'."
)
EXTRA_FORMS_INSTRUCTIONS = (
    "Aggiungi il gerundio presente, il participio passato al maschile singolare e l'imperativo "
    "affermativo per tu, Lei di cortesia, noi, voi e Loro di cortesia. Non esiste la forma io. "
    "Per una forma inapplicabile usa null. Includi i pronomi clitici per i verbi pronominali."
)


def object_schema(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def person_rows_schema(fields):
    return {
        "type": "array",
        "minItems": len(PEOPLE),
        "maxItems": len(PEOPLE),
        "items": object_schema({
            "person": {"type": "string", "enum": PEOPLE},
            **{field: {"type": "string"} for field in fields},
        }),
    }


def ordered_person_rows(rows):
    if [row["person"] for row in rows] != PEOPLE:
        raise ValueError("L'IA ha restituito un ordine delle persone non valido.")
    return rows


def extra_forms_schema():
    return {
        "gerundio": {"type": "string"},
        "participio": {"type": "string"},
        "imperativo": object_schema({
            person: {"type": ["string", "null"]} for person in IMPERATIVE_PEOPLE
        }),
    }


def request_verb_forms(verb, translation, instructions, schema):
    api_key = secret("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Falta OPENAI_API_KEY en los Secrets.")
    client = get_openai_client(api_key)
    response = client.with_options(timeout=45).responses.create(
        model=secret("OPENAI_MODEL", "gpt-4.1-mini"),
        instructions=instructions,
        input=f"Verbo: {verb}\nTraduzione suggerita: {translation or 'non indicata'}",
        text={"format": {"type": "json_schema", "name": "verb", "strict": True, "schema": schema}},
    )
    if response.status != "completed" or not response.output_text:
        raise ValueError("La risposta dell'IA è incompleta.")
    return json.loads(response.output_text)


def generate_verb(verb, translation):
    string = {"type": "string"}
    fields = (*CONJUGATION_FIELDS[1:], *NEW_TENSES)
    schema = object_schema({
        "infinitive": string,
        "translation": string,
        "conjugations": person_rows_schema(fields),
        **extra_forms_schema(),
    })
    result = request_verb_forms(
        verb,
        translation,
        "Coniuga il verbo italiano per io, tu, lui/lei, noi, voi, loro in quest'ordine. "
        "Includi presente, passato prossimo con ausiliare e participio, imperfetto, futuro "
        "semplice e condizionale presente. " + NEW_TENSES_INSTRUCTIONS + " " + EXTRA_FORMS_INSTRUCTIONS,
        schema,
    )
    rows = [[*HEADERS, *NEW_TENSES.values()]] + [
        [row["person"], *(row[field] for field in fields)]
        for row in ordered_person_rows(result["conjugations"])
    ]
    forms = {key: result[key] for key in extra_forms_schema()}
    return result["infinitive"], result["translation"], {"rows": rows, **forms}


def conjugation_title(item):
    title = item["italian"]
    suffix = ": coniugazione completa"
    if title.casefold().endswith(suffix):
        return title[:-len(suffix)].rstrip()
    return title


def has_new_tenses(conjugation):
    return isinstance(conjugation, dict) and all(
        title in conjugation["rows"][0] for title in NEW_TENSES.values()
    )


def complete_legacy_conjugation(item, owner_id):
    original = item["conjugations"]
    rows = original if isinstance(original, list) else original["rows"]
    updated = {} if isinstance(original, list) else dict(original)
    forms_schema = extra_forms_schema() if isinstance(original, list) else {}
    instructions = NEW_TENSES_INSTRUCTIONS
    if forms_schema:
        instructions += " " + EXTRA_FORMS_INSTRUCTIONS
    result = request_verb_forms(
        conjugation_title(item),
        item["translation"],
        instructions,
        object_schema({"conjugations": person_rows_schema(NEW_TENSES), **forms_schema}),
    )
    by_person = {row["person"]: row for row in ordered_person_rows(result["conjugations"])}
    if any(row[0].strip().casefold() not in by_person for row in rows[1:]):
        raise ValueError("La scheda contiene persone non riconosciute.")
    updated["rows"] = [
        [*rows[0], *NEW_TENSES.values()],
        *[
            [*row, *(by_person[row[0].strip().casefold()][field] for field in NEW_TENSES)]
            for row in rows[1:]
        ],
    ]
    updated.update({key: result[key] for key in forms_schema})
    with db() as conn:
        saved = conn.execute(
            "update study_items set conjugations=%s, updated_at=now() "
            "where id=%s and owner_id=%s and conjugations=%s::jsonb "
            "and italian=%s and section='Verbi' returning conjugations",
            (json.dumps(updated), item["id"], owner_id, json.dumps(original), item["italian"]),
        ).fetchone()
    if saved:
        load_section_items.clear()
        return saved["conjugations"]
    current = get_item(item["id"], owner_id)
    if current and has_new_tenses(current["conjugations"]):
        load_section_items.clear()
        return current["conjugations"]
    raise ValueError("La scheda è cambiata. Riaprila per aggiornare la coniugazione.")


def translate_with_ai(text):
    api_key = secret("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Falta OPENAI_API_KEY en los Secrets.")
    schema = {
        "type": "object", "additionalProperties": False,
        "required": ["from_language", "to_language", "senses", "examples"],
        "properties": {
            "from_language": {"type": "string", "enum": ["Italiano", "Castellano"]},
            "to_language": {"type": "string", "enum": ["Italiano", "Castellano"]},
            "senses": {
                "type": "array", "minItems": 1, "maxItems": 4,
                "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["translation", "context"],
                    "properties": {
                        "translation": {"type": "string"},
                        "context": {"type": "string"},
                    },
                },
            },
            "examples": {
                "type": "array", "minItems": 2, "maxItems": 3,
                "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["source", "translation"],
                    "properties": {
                        "source": {"type": "string"},
                        "translation": {"type": "string"},
                    },
                },
            },
        },
    }
    client = get_openai_client(api_key)
    response = client.with_options(timeout=30).responses.create(
        model=secret("OPENAI_MODEL", "gpt-4.1-mini"),
        instructions=(
            "Detecta si el texto está en italiano o castellano y tradúcelo al otro idioma. "
            "Devuelve de una a cuatro acepciones frecuentes, ordenadas por uso, con un contexto breve. "
            "Después propone dos o tres expresiones naturales y cotidianas que contengan o usen el término. "
            "No inventes significados; si el texto es ambiguo, explica la ambigüedad con concisión."
        ),
        input=text,
        text={"format": {"type": "json_schema", "name": "translation", "strict": True, "schema": schema}},
    )
    return json.loads(response.output_text)


TRANSLATION_SAVE_SECTIONS = ["Vocabolario", "Espressioni", "Verbi"]


def build_translation_draft(source, result):
    """Map an AI translation result to study_items fields (italian, translation, note, section)."""
    senses = result.get("senses") or []
    examples = result.get("examples") or []
    source_clean = (source or "").strip()
    from_italian = result.get("from_language") == "Italiano"

    if from_italian:
        italian = source_clean
        unique_translations = list(dict.fromkeys(
            s["translation"].strip() for s in senses if s.get("translation", "").strip()
        ))
        translation = ", ".join(unique_translations[:3])
        note_lines = [
            f"- {s['translation'].strip()}: {s['context'].strip()}"
            for s in senses
            if s.get("context", "").strip()
        ]
    else:
        italian = senses[0]["translation"].strip() if senses else ""
        translation = source_clean
        note_lines = []
        if senses and senses[0].get("context", "").strip():
            note_lines.append(f"- {senses[0]['translation'].strip()}: {senses[0]['context'].strip()}")
        for sense in senses[1:]:
            tr = sense.get("translation", "").strip()
            ctx = sense.get("context", "").strip()
            if tr:
                note_lines.append(f"- Altra opzione: {tr}" + (f" ({ctx})" if ctx else ""))

    if examples:
        if note_lines:
            note_lines.append("")
        note_lines.append("Esempi:")
        for example in examples:
            src = example.get("source", "").strip()
            tr = example.get("translation", "").strip()
            if src and tr:
                note_lines.append(f"- {src} → {tr}")

    note = "\n".join(note_lines).strip()

    words = italian.split()
    lower = italian.casefold()
    if len(words) == 1 and lower.endswith(("are", "ere", "ire", "arsi", "ersi", "irsi", "rre")):
        suggested_section = "Verbi"
    elif len(words) >= 2:
        suggested_section = "Espressioni"
    else:
        suggested_section = "Vocabolario"

    return {
        "italian": italian,
        "translation": translation,
        "note": note,
        "section": suggested_section,
    }


def render_html_table(headers, rows, compact=False):
    table_class = "qi-table qi-table-compact" if compact else "qi-table"
    head_cells = "".join(f"<th>{html.escape(str(header))}</th>" for header in headers)
    body_rows = []
    for row in rows:
        cells = "".join(
            f"<td class='qi-person'>{html.escape(str(cell))}</td>" if idx == 0
            else f"<td>{html.escape(str(cell))}</td>"
            for idx, cell in enumerate(row)
        )
        body_rows.append(f"<tr>{cells}</tr>")
    st.html(
        f"<div class='qi-table-wrap'><table class='{table_class}'>"
        f"<thead><tr>{head_cells}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        f"</table></div>"
    )


def render_delete_action(column, item, owner_id):
    item_id = item["id"]
    if column.button("Eliminar", key=f"delete_{item_id}", use_container_width=True):
        delete_item(item_id, owner_id)
        st.toast("Ficha eliminada.")
        st.rerun()


def show_conjugation(item, owner_id):
    if item["translation"]:
        st.caption(f"Castellano: {item['translation']}")
    conjugation = item["conjugations"]
    if not has_new_tenses(conjugation):
        try:
            with st.spinner("Completo la coniugazione…"):
                conjugation = complete_legacy_conjugation(item, owner_id)
        except (ValueError, RuntimeError, OpenAIError, psycopg.Error):
            st.warning("Non è stato possibile aggiungere le nuove forme. Riapri la scheda per riprovare.")

    rows = conjugation if isinstance(conjugation, list) else conjugation["rows"]
    headers = rows[0]
    body = rows[1:]

    with st.container(key="desktop_conjugation"):
        render_html_table(headers, body, compact=False)

    with st.container(key="mobile_conjugation"):
        tenses = headers[1:]
        tense = st.selectbox("Tempo verbale", tenses, key=f"tense_{item['id']}")
        tense_idx = headers.index(tense)
        mobile_rows = [[row[0], row[tense_idx]] for row in body]
        render_html_table([headers[0], tense], mobile_rows, compact=True)

    if isinstance(conjugation, dict):
        gerundio_val = html.escape(str(conjugation.get("gerundio") or "—"))
        participio_val = html.escape(str(conjugation.get("participio") or "—"))
        st.html(
            "<div class='qi-extra-forms'>"
            f"<div class='qi-extra-card'><div class='qi-extra-label'>Gerundio presente</div><div class='qi-extra-value'>{gerundio_val}</div></div>"
            f"<div class='qi-extra-card'><div class='qi-extra-label'>Participio passato</div><div class='qi-extra-value'>{participio_val}</div></div>"
            "</div>"
        )
        st.markdown("**Imperativo affermativo**")
        imperative_rows = [
            [label, conjugation["imperativo"].get(person) or "—"]
            for person, label in IMPERATIVE_PEOPLE.items()
        ]
        render_html_table(["Persona", "Forma"], imperative_rows, compact=True)

    with st.container(key="card_actions"):
        edit, delete = st.columns(2)
        if edit.button("Modificar", key=f"dialog_edit_{item['id']}", use_container_width=True):
            start_edit(item["id"])
            st.rerun()
        render_delete_action(delete, item, owner_id)


def render_header():
    st.html("""
    <div class="qi-header">
      <div class="qi-title-row">
        <span class="qi-flag" aria-hidden="true">
          <span class="qi-flag-g"></span>
          <span class="qi-flag-w"></span>
          <span class="qi-flag-r"></span>
        </span>
        <h1 class="qi-title">Quaderno d’italiano</h1>
      </div>
      <p class="qi-subtitle">Regole, verbi, vocabolario ed espressioni in una biblioteca personale.</p>
    </div>
    """)


def render_help():
    st.subheader("Guida all'uso")
    st.caption("Tutto ciò che ti serve per consultare e ampliare il tuo quaderno personale di italiano.")
    with st.expander("Primo accesso", expanded=True):
        st.markdown(
            "1. Accedi con il tuo account Google tramite **Accedi con Google**.  \n"
            "2. Al primo accesso viene preparata automaticamente la tua biblioteca iniziale.  \n"
            "3. Le tue modifiche sono private: non cambiano il quaderno dell'amministratrice né quello di altri utenti."
        )
    with st.expander("Consultare la biblioteca"):
        st.markdown(
            "- Scegli **Grammatica**, **Verbi**, **Vocabolario** o **Espressioni** nella barra principale.  \n"
            "- Usa il campo di ricerca per cercare in italiano, nella traduzione in castigliano o nelle note.  \n"
            "- Premi una scheda per aprirla. In **Verbi**, premi il nome del verbo per vedere la coniugazione completa."
        )
    with st.expander("Tradurre con IA"):
        st.markdown(
            "Apri **Traducir con IA** sotto la barra di ricerca, scrivi una parola o un'espressione "
            "e premi **Traduci**. Vedrai subito i significati più frequenti e alcune espressioni di esempio, "
            "e potrai salvarli direttamente in **Vocabolario**, **Espressioni** o **Verbi**."
        )
    with st.expander("Aggiungere e modificare contenuti"):
        st.markdown(
            "- Apri **Aggiungi contenuto** e scegli il tipo di appunto.  \n"
            "- Completa il testo italiano, la traduzione e una nota se ti serve.  \n"
            "- Per un verbo, scrivi l'infinito e premi **Genera con IA e salva** per creare la coniugazione.  \n"
            "- Per modificare una scheda, aprila e premi **Modificar**. Per cancellarla, premi **Eliminar**."
        )
    with st.expander("Consigli di studio"):
        st.markdown(
            "- Cerca prima se il contenuto esiste già.  \n"
            "- Salva frasi e note che useresti davvero: il contesto aiuta a ricordare.  \n"
            "- Consulta le coniugazioni complete prima di aggiungere appunti separati per ogni tempo verbale."
        )
    with st.expander("Se qualcosa non funziona"):
        st.markdown(
            "Se la biblioteca iniziale non appare, ricarica la pagina oppure esci e accedi di nuovo con l'account Google autorizzato. "
            "Se il problema continua, contatta l'amministratrice."
        )


render_header()
owner_id = current_owner_id()

if auth_enabled():
    with st.container(key="user_bar"):
        user_col, logout_col = st.columns([4, 1], vertical_alignment="center")
        user_col.caption(f"Utente: {st.user.get('email', 'Google')}")
        logout_col.button("Esci", on_click=st.logout, use_container_width=True)

try:
    initial_items_copied = prepare_initial_library(
        owner_id, st.session_state.get("is_administrator", False)
    )
except Exception as error:
    st.error(f"Non è stato possibile preparare la biblioteca iniziale: {error}")
    st.stop()
if initial_items_copied:
    st.success(f"Biblioteca iniziale preparata: {initial_items_copied} appunti copiati.")

view = st.segmented_control(
    "Navigazione",
    VIEWS,
    default="Biblioteca",
    required=True,
    key="view",
    label_visibility="collapsed",
    width="stretch",
)

if view == "Aiuto":
    render_help()
    st.stop()

if view == "Aggiungi contenuto":
    editing = get_item(st.session_state["editing_id"], owner_id) if st.session_state.get("editing_id") else None
    default_section = editing["section"] if editing else st.session_state.get("sezione", "Grammatica")
    if default_section not in SECTIONS:
        default_section = "Grammatica"
    st.subheader("Modifica contenuto" if editing else "Aggiungi contenuto")
    section = st.segmented_control(
        "Tipo di contenuto",
        SECTIONS,
        default=default_section,
        required=True,
        wrap=True,
        width="stretch",
    )
    hints = {
        "Grammatica": "Titolo della regola",
        "Verbi": "Verbo all’infinito",
        "Vocabolario": "Parola in italiano",
        "Espressioni": "Espressione in italiano",
    }
    with st.form("item_form"):
        italian = st.text_input(hints[section], value=editing["italian"] if editing else "")
        translation = st.text_input("Traducción al castellano", value=(editing["translation"] or "") if editing else "")
        note_label = "Regola, spiegazione o esempio" if section == "Grammatica" else "Nota o ejemplo (opcional)"
        note = st.text_area(note_label, value=(editing["note"] or "") if editing else "")
        action = st.form_submit_button(
            "Genera con IA e salva" if section == "Verbi" else "Salva",
            type="primary",
            use_container_width=True,
        )
    if action:
        if not italian.strip():
            st.error("Inserisci il testo in italiano.")
        elif section == "Verbi":
            with st.spinner("Genero la coniugazione…"):
                infinitive, translated, rows = generate_verb(italian, translation)
                save_item(section, infinitive, translated, note, owner_id, rows, editing["id"] if editing else None)
                st.session_state.pop("editing_id", None)
                st.success("Verbo salvato.")
        else:
            save_item(section, italian, translation, note, owner_id, item_id=editing["id"] if editing else None)
            st.session_state.pop("editing_id", None)
            st.success("Contenuto salvato.")
    if editing:
        with st.container(key="card_actions"):
            cancel_col, delete_col = st.columns(2)
            if cancel_col.button("Annulla", use_container_width=True):
                st.session_state.pop("editing_id", None)
                st.session_state.view = "Biblioteca"
                st.rerun()
            if delete_col.button("Elimina contenuto", type="secondary", use_container_width=True):
                delete_item(editing["id"], owner_id)
                st.session_state.pop("editing_id", None)
                st.session_state.view = "Biblioteca"
                st.rerun()
    st.stop()

section = st.segmented_control(
    "Sezione",
    SECTIONS,
    default=SECTIONS[0],
    required=True,
    key="sezione",
    bind="query-params",
    label_visibility="collapsed",
    width="stretch",
    wrap=True,
)

query = st.text_input(
    "Cerca",
    placeholder=f"Cerca in {section.lower()} (italiano, castellano o note)…",
    label_visibility="collapsed",
)

has_translation = bool(st.session_state.get("translation_result"))
with st.expander("Traducir con IA", expanded=has_translation):
    with st.form("translation_form", clear_on_submit=False, enter_to_submit=True, border=False):
        input_col, btn_col = st.columns([4, 1.3], vertical_alignment="bottom")
        translation_query = input_col.text_input(
            "Parola o espressione da tradurre",
            placeholder="Es.: avere voglia di",
            label_visibility="collapsed",
        )
        translate = btn_col.form_submit_button("Traduci", use_container_width=True, type="primary")
    if translate:
        if not translation_query.strip():
            st.warning("Scrivi una parola o un'espressione da tradurre.")
        else:
            try:
                with st.spinner("Traduco…"):
                    st.session_state.translation_result = translate_with_ai(translation_query.strip())
                    st.session_state.translation_source = translation_query.strip()
                    st.session_state.translation_id = st.session_state.get("translation_id", 0) + 1
                    st.rerun()
            except Exception as error:
                st.error(f"Non è stato possibile tradurre: {error}")

    if st.session_state.get("translation_result"):
        result = st.session_state.translation_result
        source = st.session_state.get("translation_source", "")
        translation_id = st.session_state.get("translation_id", 0)
        if source:
            st.markdown(f"**{source}** · _{result['from_language']} → {result['to_language']}_")
        else:
            st.caption(f"{result['from_language']} → {result['to_language']}")
        st.markdown("**Significados frecuentes**")
        for sense in result["senses"]:
            st.markdown(f"- **{sense['translation']}** — {sense['context']}")
        st.markdown("**Expresiones de ejemplo**")
        for example in result["examples"]:
            st.markdown(f"- *{example['source']}*  \n  {example['translation']}")

        st.divider()
        st.markdown("**Añadir a la biblioteca**")
        draft = build_translation_draft(source, result)
        target_section = st.segmented_control(
            "Sección de destino",
            TRANSLATION_SAVE_SECTIONS,
            default=draft["section"],
            required=True,
            key=f"save_translation_section_{translation_id}",
            label_visibility="collapsed",
            width="stretch",
        )
        italian_labels = {
            "Vocabolario": "Palabra en italiano",
            "Espressioni": "Expresión en italiano",
            "Verbi": "Verbo en infinitivo (italiano)",
        }
        with st.form(f"save_translation_form_{translation_id}", border=False):
            save_italian = st.text_input(
                italian_labels[target_section],
                value=draft["italian"],
                key=f"save_tr_it_{translation_id}",
            )
            save_translation = st.text_input(
                "Traducción al castellano",
                value=draft["translation"],
                key=f"save_tr_es_{translation_id}",
            )
            save_note = st.text_area(
                "Nota o ejemplos (opcional)",
                value=draft["note"],
                height=110,
                key=f"save_tr_note_{translation_id}",
            )
            submit_label = (
                "Generar conjugación y guardar en Verbi"
                if target_section == "Verbi"
                else f"Guardar en {target_section}"
            )
            save_from_ai = st.form_submit_button(submit_label, type="primary", use_container_width=True)

        if save_from_ai:
            if not save_italian.strip():
                st.error("Inserisci il testo in italiano.")
            else:
                try:
                    if target_section == "Verbi":
                        with st.spinner("Genero la coniugazione…"):
                            infinitive, translated, rows = generate_verb(
                                save_italian.strip(), save_translation.strip()
                            )
                            save_item(
                                "Verbi",
                                infinitive,
                                translated,
                                save_note.strip(),
                                owner_id,
                                rows,
                            )
                        st.toast(f"Verbo «{infinitive}» guardado en Verbi.")
                        st.success(f"Verbo «{infinitive}» guardado en Verbi con su conjugación.")
                    else:
                        save_item(
                            target_section,
                            save_italian.strip(),
                            save_translation.strip(),
                            save_note.strip(),
                            owner_id,
                        )
                        st.toast(f"«{save_italian.strip()}» guardado en {target_section}.")
                        st.success(f"«{save_italian.strip()}» guardado en {target_section}.")
                except Exception as error:
                    st.error(f"Non è stato possibile salvare: {error}")

        if st.button("Cerrar traducción", key="clear_translation", use_container_width=True):
            st.session_state.pop("translation_result", None)
            st.session_state.pop("translation_source", None)
            st.rerun()

try:
    items = list_items(section, query, owner_id)
except Exception as error:
    st.error(f"La base de datos no está configurada o no responde: {error}")
    st.stop()

if not items:
    st.info("Nessun risultato trovato." if query.strip() else "Ancora nessun appunto in questa sezione.")
else:
    page_size = 12
    page_key = f"list_page_{section}_{query}"
    current_page = min(st.session_state.get(page_key, 0), max(0, (len(items) - 1) // page_size))
    start = current_page * page_size
    total_pages = max(1, (len(items) + page_size - 1) // page_size)
    st.caption(f"{section} · {start + 1}–{min(start + page_size, len(items))} di {len(items)}")
    with st.container(key="library_cards"):
        for index, item in enumerate(items[start:start + page_size]):
            if index % 3 == 0:
                cards = st.columns(3)
            with cards[index % 3]:
                if item["conjugations"]:
                    title = conjugation_title(item)
                    if st.button(title, key=f"conjugation_{item['id']}", use_container_width=True):
                        st.dialog(title, width="large")(show_conjugation)(item, owner_id)
                else:
                    with st.popover(item["italian"], use_container_width=True):
                        st.markdown(f"**Italiano:** {item['italian']}")
                        if item["translation"]:
                            st.markdown(f"**Castellano:** {item['translation']}")
                        if item["note"]:
                            st.caption(item["note"])
                        with st.container(key=f"card_actions_{item['id']}"):
                            edit, delete = st.columns(2)
                            edit.button(
                                "Modificar",
                                key=f"edit_{item['id']}",
                                on_click=start_edit,
                                args=(item["id"],),
                                use_container_width=True,
                            )
                            render_delete_action(delete, item, owner_id)
    if total_pages > 1:
        with st.container(key="pagination_bar"):
            previous, indicator, following = st.columns([1, 2, 1])
            if previous.button("←", disabled=current_page == 0, key=f"previous_{page_key}", use_container_width=True):
                st.session_state[page_key] = current_page - 1
                st.rerun()
            indicator.caption(f"Pagina {current_page + 1} / {total_pages}")
            if following.button("→", disabled=current_page >= total_pages - 1, key=f"following_{page_key}", use_container_width=True):
                st.session_state[page_key] = current_page + 1
                st.rerun()
