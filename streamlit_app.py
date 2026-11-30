import json
import hmac
from contextlib import contextmanager

import streamlit as st
from openai import OpenAI
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row

st.set_page_config(page_title="Quaderno d’italiano", page_icon="🇮🇹", layout="wide")
SECTIONS = ["Grammatica", "Verbi", "Vocabolario", "Espressioni"]
PEOPLE = ["io", "tu", "lui/lei", "noi", "voi", "loro"]
HEADERS = ["Persona", "Presente", "Passato prossimo", "Imperfetto", "Futuro", "Condizionale"]

def secret(name, default=None):
    return st.secrets.get(name, default)

@st.cache_resource
def db_pool(url):
    return ConnectionPool(conninfo=url, kwargs={"autocommit": True, "row_factory": dict_row})

@contextmanager
def db():
    url = secret("DATABASE_URL")
    if not url:
        raise RuntimeError("Falta DATABASE_URL en los Secrets.")
    with db_pool(url).connection() as conn:
        yield conn

def list_items(section, query):
    sql = "select * from study_items where section=%s"
    params = [section]
    if query:
        sql += " and (italian ilike %s or coalesce(translation,'') ilike %s or coalesce(note,'') ilike %s)"
        params += [f"%{query}%"] * 3
    sql += " order by italian"
    with db() as conn:
        return conn.execute(sql, params).fetchall()

def save_item(section, italian, translation, note, conjugations=None, item_id=None):
    with db() as conn:
        if item_id:
            conn.execute("update study_items set section=%s, italian=%s, translation=%s, note=%s, conjugations=%s, updated_at=now() where id=%s", (section, italian, translation or None, note or None, json.dumps(conjugations) if conjugations else None, item_id))
        else:
            conn.execute("insert into study_items (section, italian, translation, note, conjugations) values (%s,%s,%s,%s,%s)", (section, italian, translation or None, note or None, json.dumps(conjugations) if conjugations else None))

def delete_item(item_id):
    with db() as conn:
        conn.execute("delete from study_items where id=%s", (item_id,))

def generate_verb(verb, translation):
    client = OpenAI(api_key=secret("OPENAI_API_KEY"), timeout=45, max_retries=0)
    schema = {"type":"object","additionalProperties":False,"required":["infinitive","translation","conjugations"],"properties":{"infinitive":{"type":"string"},"translation":{"type":"string"},"conjugations":{"type":"array","minItems":6,"maxItems":6,"items":{"type":"object","additionalProperties":False,"required":["person","presente","passatoProssimo","imperfetto","futuro","condizionale"],"properties":{"person":{"type":"string","enum":PEOPLE},"presente":{"type":"string"},"passatoProssimo":{"type":"string"},"imperfetto":{"type":"string"},"futuro":{"type":"string"},"condizionale":{"type":"string"}}}}}}
    response = client.responses.create(model=secret("OPENAI_MODEL", "gpt-4.1-mini"), instructions="Conjuga rigurosamente il verbo italiano per io, tu, lui/lei, noi, voi, loro in quest’ordine. Includi presente, passato prossimo con ausiliare e participio, imperfetto, futuro e condizionale.", input=f"Verbo: {verb}\nTraduzione suggerita: {translation or 'non indicata'}", text={"format":{"type":"json_schema","name":"verb","strict":True,"schema":schema}})
    result = json.loads(response.output_text)
    if [row["person"] for row in result["conjugations"]] != PEOPLE:
        raise ValueError("La IA ha devuelto un formato de conjugación inválido.")
    rows = [HEADERS] + [[r["person"], r["presente"], r["passatoProssimo"], r["imperfetto"], r["futuro"], r["condizionale"]] for r in result["conjugations"]]
    return result["infinitive"], result["translation"], rows

st.title("Quaderno d’italiano")
st.caption("Regole, verbi, vocabolario ed espressioni in una biblioteca personale.")
password = secret("APP_PASSWORD")
with st.sidebar:
    section = st.radio("Sezione", SECTIONS)
    query = st.text_input("Cerca")
    if password:
        entered_password = st.text_input("Password per modificare", type="password")
        if st.button("Accedi alla modifica", use_container_width=True):
            st.session_state.can_edit = hmac.compare_digest(entered_password, str(password))
            if not st.session_state.can_edit:
                st.error("Password non corretta.")
        can_edit = st.session_state.get("can_edit", False)
        if can_edit:
            st.success("Modalità modifica attiva.")
    else:
        can_edit = True

try:
    items = list_items(section, query)
except Exception as error:
    st.error(f"La base de datos no está configurada o no responde: {error}")
    st.stop()

left, right = st.columns([1, 2])
with left:
    st.subheader(section)
    if not items: st.info("Ancora nessun appunto in questa sezione.")
    page_size = 12
    page_key = f"list_page_{section}_{query}"
    current_page = st.session_state.get(page_key, 0)
    total_pages = max(1, (len(items) + page_size - 1) // page_size)
    current_page = min(current_page, total_pages - 1)
    start = current_page * page_size
    st.caption(f"{start + 1 if items else 0}–{min(start + page_size, len(items))} di {len(items)}")
    for item in items[start:start + page_size]:
        with st.popover(item["italian"], use_container_width=True):
            st.markdown(f"**Italiano:** {item['italian']}")
            if item["translation"]:
                st.markdown(f"**Castellano:** {item['translation']}")
            if item["note"]:
                st.caption(item["note"])
            if item["conjugations"]:
                st.dataframe(item["conjugations"][1:], column_config={header: header for header in HEADERS}, hide_index=True, use_container_width=True)
    if total_pages > 1:
        previous, indicator, following = st.columns([1, 2, 1])
        if previous.button("←", disabled=current_page == 0, key=f"previous_{page_key}"):
            st.session_state[page_key] = current_page - 1
            st.rerun()
        indicator.caption(f"Pagina {current_page + 1} / {total_pages}")
        if following.button("→", disabled=current_page >= total_pages - 1, key=f"following_{page_key}"):
            st.session_state[page_key] = current_page + 1
            st.rerun()
selected = next((item for item in items if item["id"] == st.session_state.get("selected")), items[0] if items else None)
with right:
    if selected:
        st.header(selected["italian"])
        if selected["translation"]: st.write(f"**Castellano:** {selected['translation']}")
        if selected["conjugations"]: st.dataframe(selected["conjugations"][1:], column_config={header: header for header in HEADERS}, hide_index=True, use_container_width=True)
        if selected["note"]: st.write(selected["note"])
    if can_edit:
        st.divider(); st.subheader("Aggiungi o modifica")
        edit_existing = st.checkbox("Modificar el apunte seleccionado", value=False, disabled=not selected)
        with st.form("item_form"):
            italian = st.text_input("Italiano", value=selected["italian"] if selected and edit_existing else "")
            translation = st.text_input("Traducción al castellano", value=(selected["translation"] or "") if selected and edit_existing else "")
            note = st.text_area("Nota", value=(selected["note"] or "") if selected and edit_existing else "")
            action = st.form_submit_button("Genera con IA e salva" if section == "Verbi" else "Salva")
        if action:
            if not italian.strip(): st.error("Inserisci il testo in italiano.")
            elif section == "Verbi":
                with st.spinner("Genero la coniugazione…"):
                    infinitive, translated, rows = generate_verb(italian, translation)
                    save_item(section, infinitive, translated, note, rows, selected["id"] if edit_existing else None)
                    st.rerun()
            else:
                save_item(section, italian, translation, note, item_id=selected["id"] if edit_existing else None); st.rerun()
        if selected and st.button("Elimina appunto", type="secondary"):
            delete_item(selected["id"]); st.session_state.pop("selected", None); st.rerun()
    else:
        st.caption("Introduce la contraseña en la barra lateral para modificar tus apuntes.")
