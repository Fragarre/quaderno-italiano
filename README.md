# Quaderno d’italiano (Streamlit)

Aplicación personal para vocabulario, expresiones y conjugaciones italianas.

## Desarrollo local

1. Crea una base PostgreSQL gratuita en Neon y ejecuta `sql/schema.sql` en su consola SQL.
2. Copia `.streamlit/secrets.toml.example` a `.streamlit/secrets.toml` y completa `OPENAI_API_KEY` y `DATABASE_URL`. `APP_PASSWORD` ya no es necesario.
3. Instala dependencias y arranca la app:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

## Despliegue

En Streamlit Community Cloud selecciona `streamlit_app.py` como entrypoint y copia los valores de `.streamlit/secrets.toml` en **Secrets**. No subas nunca ese archivo ni claves al repositorio.

## Usuarios y espacios personales

La aplicación puede utilizar Google para iniciar sesión. Los apuntes se guardan en la misma base Neon, pero cada consulta y cambio queda limitado al identificador de Google del usuario: nadie ve ni puede modificar los apuntes de otra persona.

Al entrar por primera vez, una biblioteca vacía recibe una copia de la biblioteca inicial de la administradora. Esa copia es única e independiente: las modificaciones posteriores de cada usuario no se sincronizan con la plantilla ni con otros usuarios.

Por compatibilidad, la función queda desactivada mientras `AUTH_ENABLED = false`. Actívala cuando hayas configurado un cliente OAuth de Google:

1. En [Google Cloud Console](https://console.cloud.google.com/apis/credentials), crea un cliente OAuth de tipo **Aplicación web**. En sus *Authorized redirect URIs* añade exactamente `https://TU-APP.streamlit.app/oauth2callback`.
2. En los **Secrets** de Streamlit Cloud, añade los valores del bloque `[auth]` de `.streamlit/secrets.toml.example`; cambia `redirect_uri` por esa misma URL pública, usa un `cookie_secret` largo y aleatorio, y pega `client_id` y `client_secret` de Google.
3. Define `AUTH_ENABLED = true` y `ADMIN_EMAIL` con tu correo de Google. El primer acceso con ese correo trasladará automáticamente los apuntes existentes a tu espacio privado. Los demás usuarios empezarán con una biblioteca vacía y aislada.

No compartas ni subas a Git el `client_secret`, `cookie_secret`, `DATABASE_URL` ni la clave de OpenAI. Para restaurar esta migración de forma manual en una base distinta, ejecuta `python scripts/migrate_user_spaces.py` con `DATABASE_URL` configurada.
