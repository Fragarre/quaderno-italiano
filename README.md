# Quaderno d’italiano (Streamlit)

Aplicación personal para vocabulario, expresiones y conjugaciones italianas.

## Desarrollo local

1. Crea una base PostgreSQL gratuita en Neon y ejecuta `sql/schema.sql` en su consola SQL.
2. Copia `.streamlit/secrets.toml.example` a `.streamlit/secrets.toml` y completa `OPENAI_API_KEY`, `DATABASE_URL` y `APP_PASSWORD`.
3. Instala dependencias y arranca la app:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

## Despliegue

En Streamlit Community Cloud selecciona `streamlit_app.py` como entrypoint y copia los valores de `.streamlit/secrets.toml` en **Secrets**. No subas nunca ese archivo ni claves al repositorio.
