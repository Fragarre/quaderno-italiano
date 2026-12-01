import json
from contextlib import contextmanager

import pandas as pd
import streamlit as st
from openai import OpenAI, OpenAIError
import psycopg
from psycopg.rows import dict_row

st.set_page_config(page_title="Quaderno d’italiano", page_icon="🇮🇹", layout="wide")
st.html("""
<style>
.st-key-mobile_conjugation { display: none; }
@media (max-width: 700px) {
    .st-key-desktop_conjugation { display: none; }
    .st-key-mobile_conjugation { display: block; }
    [data-testid="stMainBlockContainer"] { padding-inline: 1rem; }
    .st-key-library_cards [data-testid="stHorizontalBlock"] {
        flex-direction: column;
        gap: 0.5rem;
    }
    .st-key-library_cards [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        flex: 0 0 auto;
        width: 100%;
        min-width: 0;
    }
    .st-key-library_cards button p { overflow-wrap: anywhere; }
    [role="dialog"] { max-width: calc(100vw - 1rem); }
}
</style>
""")
SECTIONS = ["Grammatica", "Verbi", "Vocabolario", "Espressioni"]
PEOPLE = ["io", "tu", "lui/lei", "noi", "voi", "loro"]
HEADERS = ["Persona", "Presente", "Passato prossimo", "Imperfetto", "Futuro", "Condizionale"]
LEGACY_OWNER = "legacy-single-user"

def secret(name, default=None):
    return st.secrets.get(name, default)

def auth_enabled():
    return bool(secret("AUTH_ENABLED", False))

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
    # their first login. Repeating this update is harmless and never touches
    # another user's data.
    if is_administrator:
        with db() as conn:
            conn.execute(
                "update study_items set owner_id=%s where owner_id=%s",
                (owner_id, LEGACY_OWNER),
            )
    return owner_id

@contextmanager
def db():
    url = secret("DATABASE_URL")
    if not url:
        raise RuntimeError("Falta DATABASE_URL en los Secrets.")
    with psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=10) as conn:
        yield conn

def prepare_initial_library(owner_id, is_administrator):
    """Copy the administrator's template once into an empty new library."""
    if not auth_enabled():
        return 0
    with db() as conn:
        if is_administrator:
            conn.execute("update library_profiles set is_template=false where owner_id<>%s and is_template", (owner_id,))
            conn.execute(
                "insert into library_profiles (owner_id, is_template) values (%s, true) "
                "on conflict (owner_id) do update set is_template=true",
                (owner_id,),
            )
            return 0

        conn.execute(
            "insert into library_profiles (owner_id) values (%s) on conflict (owner_id) do nothing",
            (owner_id,),
        )
        profile = conn.execute(
            "select initialized_at from library_profiles where owner_id=%s", (owner_id,)
        ).fetchone()
        if profile["initialized_at"]:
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
        return copied

def list_items(section, query, owner_id):
    sql = "select * from study_items where section=%s and owner_id=%s"
    params = [section, owner_id]
    if query:
        sql += " and (italian ilike %s or coalesce(translation,'') ilike %s or coalesce(note,'') ilike %s)"
        params += [f"%{query}%"] * 3
    # In the verbs section, complete conjugations form a study block before
    # generic notes such as verb groups or grammar reminders.
    if section == "Verbi":
        sql += " order by case when conjugations is null then 1 else 0 end, italian"
    else:
        sql += " order by italian"
    with db() as conn:
        return conn.execute(sql, params).fetchall()

def save_item(section, italian, translation, note, owner_id, conjugations=None, item_id=None):
    with db() as conn:
        if item_id:
            conn.execute("update study_items set section=%s, italian=%s, translation=%s, note=%s, conjugations=%s, updated_at=now() where id=%s and owner_id=%s", (section, italian, translation or None, note or None, json.dumps(conjugations) if conjugations else None, item_id, owner_id))
        else:
            conn.execute("insert into study_items (owner_id, section, italian, translation, note, conjugations) values (%s,%s,%s,%s,%s,%s)", (owner_id, section, italian, translation or None, note or None, json.dumps(conjugations) if conjugations else None))

def delete_item(item_id, owner_id):
    with db() as conn:
        conn.execute("delete from study_items where id=%s and owner_id=%s", (item_id, owner_id))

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
    client = OpenAI(api_key=secret("OPENAI_API_KEY"), timeout=45, max_retries=0)
    response = client.responses.create(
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
        return saved["conjugations"]
    current = get_item(item["id"], owner_id)
    if current and has_new_tenses(current["conjugations"]):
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
    client = OpenAI(api_key=api_key, timeout=30, max_retries=0)
    response = client.responses.create(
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

def render_delete_action(column, item, owner_id):
    item_id = item["id"]
    if column.button("Eliminar", key=f"delete_{item_id}"):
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
                item["conjugations"] = conjugation
        except (ValueError, RuntimeError, OpenAIError, psycopg.Error):
            st.warning("Non è stato possibile aggiungere le nuove forme. Riapri la scheda per riprovare.")

    rows = conjugation if isinstance(conjugation, list) else conjugation["rows"]
    conjugation_table = pd.DataFrame(rows[1:], columns=rows[0])
    with st.container(key="desktop_conjugation"):
        st.dataframe(conjugation_table, hide_index=True, width="stretch")
    with st.container(key="mobile_conjugation"):
        tense = st.selectbox("Tempo verbale", rows[0][1:], key=f"tense_{item['id']}")
        st.dataframe(conjugation_table[[rows[0][0], tense]], hide_index=True, width="stretch")
    if isinstance(conjugation, dict):
        gerundio, participio = st.columns(2)
        gerundio.markdown(f"**Gerundio presente** · {conjugation['gerundio']}")
        participio.markdown(f"**Participio passato** · {conjugation['participio']}")
        st.markdown("**Imperativo affermativo**")
        imperative = {
            label: [conjugation["imperativo"][person] or "—"]
            for person, label in IMPERATIVE_PEOPLE.items()
        }
        st.dataframe(
            pd.DataFrame(
                [(person, forms[0]) for person, forms in imperative.items()],
                columns=["Persona", "Forma"],
            ),
            hide_index=True,
            width="stretch",
        )
    edit, delete = st.columns(2)
    if edit.button("Modificar", key=f"dialog_edit_{item['id']}"):
        start_edit(item["id"])
        st.rerun()
    render_delete_action(delete, item, owner_id)

def render_help():
    st.header("Guida all'uso")
    st.caption("Tutto ciò che ti serve per consultare e ampliare il tuo quaderno personale di italiano.")
    with st.expander("Primo accesso", expanded=True):
        st.markdown(
            "1. Accedi con il tuo account Google tramite **Accedi con Google**.  \n"
            "2. Al primo accesso viene preparata automaticamente la tua biblioteca iniziale.  \n"
            "3. Le tue modifiche sono private: non cambiano il quaderno dell'amministratrice né quello di altri utenti."
        )
    with st.expander("Consultare la biblioteca"):
        st.markdown(
            "- Scegli **Grammatica**, **Verbi**, **Vocabolario** o **Espressioni** nella barra laterale.  \n"
            "- Usa **Cerca** per cercare in italiano, nella traduzione in castigliano o nelle note.  \n"
            "- Premi una scheda per aprirla. In **Verbi**, premi il nome del verbo per vedere la coniugazione completa."
        )
    with st.expander("Tradurre con IA"):
        st.markdown(
            "Sotto **Cerca**, scrivi una parola o un'espressione in **Parola o espressione da tradurre** "
            "e premi **Traducir con IA**. Vedrai i significati più frequenti e alcune espressioni di esempio nell'area principale. "
            "La ricerca non viene salvata automaticamente."
        )
    with st.expander("Aggiungere e modificare contenuti"):
        st.markdown(
            "- Apri **Aggiungi contenuto** e scegli il tipo di appunto.  \n"
            "- Completa il testo italiano, la traduzione e una nota se ti serve.  \n"
            "- Per un verbo, scrivi l'infinito e premi **Genera con IA e salva** per creare la coniugazione.  \n"
            "- Per modificare una scheda, aprile e premi **Modificar**. Per cancellarla, premi **Eliminar** e conferma."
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

st.title("Quaderno d’italiano")
st.caption("Regole, verbi, vocabolario ed espressioni in una biblioteca personale.")
owner_id = current_owner_id()
try:
    initial_items_copied = prepare_initial_library(
        owner_id, st.session_state.get("is_administrator", False)
    )
except Exception as error:
    st.error(f"Non è stato possibile preparare la biblioteca iniziale: {error}")
    st.stop()
if initial_items_copied:
    st.success(f"Biblioteca iniziale preparata: {initial_items_copied} appunti copiati.")
with st.sidebar:
    if auth_enabled():
        st.caption(f"Utente: {st.user.get('email', 'Google')}")
        st.button("Esci", on_click=st.logout)
    view = st.radio("Navigazione", ["Biblioteca", "Aggiungi contenuto", "Aiuto"], key="view")
    if view == "Biblioteca":
        section = st.radio("Sezione", SECTIONS, key="sezione", bind="query-params")
        query = st.text_input("Cerca")
        with st.form("translation_form", clear_on_submit=False, enter_to_submit=False, border=False):
            translation_query = st.text_input(
                "Parola o espressione da tradurre",
                placeholder="Ej.: avere voglia di",
            )
            translate = st.form_submit_button("Traducir con IA", use_container_width=True)
        if translate:
            if not translation_query.strip():
                st.warning("Scrivi una parola o un'espressione da tradurre.")
            else:
                try:
                    with st.spinner("Traduco…"):
                        st.session_state.translation_result = translate_with_ai(translation_query.strip())
                        st.session_state.translation_source = translation_query.strip()
                except Exception as error:
                    st.error(f"Non è stato possibile tradurre: {error}")
    elif view == "Aggiungi contenuto":
        editing_for_default = get_item(st.session_state["editing_id"], owner_id) if st.session_state.get("editing_id") else None
        default_section = editing_for_default["section"] if editing_for_default else "Grammatica"
        section = st.selectbox("Tipo di contenuto", SECTIONS, index=SECTIONS.index(default_section))
        query = ""

if view == "Aiuto":
    render_help()
    st.stop()

if view == "Aggiungi contenuto":
    editing = get_item(st.session_state["editing_id"], owner_id) if st.session_state.get("editing_id") else None
    st.subheader("Modifica contenuto" if editing else "Aggiungi contenuto")
    hints = {"Grammatica":"Titolo della regola", "Verbi":"Verbo all’infinito", "Vocabolario":"Parola in italiano", "Espressioni":"Espressione in italiano"}
    with st.form("item_form"):
        italian = st.text_input(hints[section], value=editing["italian"] if editing else "")
        translation = st.text_input("Traducción al castellano", value=(editing["translation"] or "") if editing else "")
        note_label = "Regola, spiegazione o esempio" if section == "Grammatica" else "Nota o ejemplo (opcional)"
        note = st.text_area(note_label, value=(editing["note"] or "") if editing else "")
        action = st.form_submit_button("Genera con IA e salva" if section == "Verbi" else "Salva")
    if action:
        if not italian.strip(): st.error("Inserisci il testo in italiano.")
        elif section == "Verbi":
            with st.spinner("Genero la coniugazione…"):
                infinitive, translated, rows = generate_verb(italian, translation)
                save_item(section, infinitive, translated, note, owner_id, rows, editing["id"] if editing else None)
                st.session_state.pop("editing_id", None); st.success("Verbo salvato.")
        else:
            save_item(section, italian, translation, note, owner_id, item_id=editing["id"] if editing else None)
            st.session_state.pop("editing_id", None); st.success("Contenuto salvato.")
    if editing and st.button("Elimina contenuto", type="secondary"):
        delete_item(editing["id"], owner_id); st.session_state.pop("editing_id", None); st.rerun()
    st.stop()

try:
    items = list_items(section, query, owner_id)
except Exception as error:
    st.error(f"La base de datos no está configurada o no responde: {error}")
    st.stop()

if st.session_state.get("translation_result"):
    result = st.session_state.translation_result
    with st.container(border=True):
        translation_title, close_translation = st.columns([6, 1])
        translation_title.subheader("Traducción con IA")
        if close_translation.button("Cerrar", key="clear_translation"):
            st.session_state.pop("translation_result", None)
            st.session_state.pop("translation_source", None)
            st.rerun()
        source = st.session_state.get("translation_source", "")
        if source:
            st.markdown(f"**{source}**")
        st.caption(f"{result['from_language']} → {result['to_language']}")
        st.markdown("**Significados frecuentes**")
        for sense in result["senses"]:
            st.markdown(f"- **{sense['translation']}** — {sense['context']}")
        st.markdown("**Expresiones de ejemplo**")
        for example in result["examples"]:
            st.markdown(f"- *{example['source']}*  \n  {example['translation']}")

st.subheader(section)
if not items: st.info("Ancora nessun appunto in questa sezione.")
page_size = 12
page_key = f"list_page_{section}_{query}"
current_page = min(st.session_state.get(page_key, 0), max(0, (len(items) - 1) // page_size))
start = current_page * page_size
total_pages = max(1, (len(items) + page_size - 1) // page_size)
st.caption(f"{start + 1 if items else 0}–{min(start + page_size, len(items))} di {len(items)}")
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
                    if item["translation"]: st.markdown(f"**Castellano:** {item['translation']}")
                    if item["note"]: st.caption(item["note"])
                    edit, delete = st.columns(2)
                    edit.button("Modificar", key=f"edit_{item['id']}", on_click=start_edit, args=(item["id"],))
                    render_delete_action(delete, item, owner_id)
if total_pages > 1:
    previous, indicator, following = st.columns([1, 2, 1])
    if previous.button("←", disabled=current_page == 0, key=f"previous_{page_key}"):
        st.session_state[page_key] = current_page - 1; st.rerun()
    indicator.caption(f"Pagina {current_page + 1} / {total_pages}")
    if following.button("→", disabled=current_page >= total_pages - 1, key=f"following_{page_key}"):
        st.session_state[page_key] = current_page + 1; st.rerun()
