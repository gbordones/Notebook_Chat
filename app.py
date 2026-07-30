import os
import html
import time
import secrets
import logging
from functools import wraps
from dotenv import load_dotenv
from flask import Flask, session, redirect, url_for, request, render_template, send_from_directory, Response, stream_with_context
from werkzeug.middleware.proxy_fix import ProxyFix
from authlib.integrations.flask_client import OAuth
from openai import OpenAI
import psycopg2
from flask_session import Session
from rag_utils import get_rag

# 1. Configuración Inicial
load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

# Configuración desde .env
MESSAGE_HISTORY_LIMIT = int(os.getenv("MESSAGE_HISTORY_LIMIT", "12"))
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

# Configuración de logging
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# Configuración de Sesión del servidor
app.config['SESSION_TYPE'] = os.getenv("SESSION_TYPE", "filesystem")
app.config['SESSION_PERMANENT'] = os.getenv("SESSION_PERMANENT", "False").lower() == "true"
Session(app)

# Google OAuth
oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id=os.getenv('GOOGLE_CLIENT_ID'),
    client_secret=os.getenv('GOOGLE_CLIENT_SECRET'),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'},
)
AUTHORIZED_EMAILS = [e.strip() for e in os.getenv('AUTHORIZED_EMAIL', '').split(',') if e.strip()]
# También carga correos desde el archivo authorized_emails.txt (uno por línea, # para comentarios)
emails_file = os.path.join(app.root_path, 'authorized_emails.txt')
if os.path.exists(emails_file):
    with open(emails_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                AUTHORIZED_EMAILS.append(line)

# 2. Configuración de DeepSeek
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
if DEEPSEEK_API_KEY:
    deepseek_client = OpenAI(
        api_key=DEEPSEEK_API_KEY,
        base_url="https://api.deepseek.com"
    )
else:
    deepseek_client = None
    app.logger.warning("No se encontró DEEPSEEK_API_KEY. La IA no funcionará.")

# 3. Inicializar RAG Local (Motor de búsqueda sobre PDFs)
documentos_path = os.path.join(app.root_path, 'documentos')
rag = get_rag(documentos_path)

# 4. Variables de Entorno y Configuración General
TITULO = os.getenv("TITULO", "NotebookLM RAG")
DESCRIPCION = os.getenv("DESCRIPCION", "Asistente con búsqueda semántica en documentos locales.")
CON_DOCUMENTO = os.getenv("CON_DOCUMENTO", "True").lower() == "true"

def get_db_connection():
    """Conexión a la base de datos PostgreSQL de registros."""
    try:
        return psycopg2.connect(
            host=os.getenv("DB_HOST"),
            port=os.getenv("DB_PORT"),
            database=os.getenv("DB_NAME"),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD")
        )
    except Exception as e:
        app.logger.error(f"Error DB: {e}")
        return None

def guardar_en_db(pregunta, respuesta, tpregunta=0, trespuesta=0, ttotal=0):
    """Guarda la interacción en la base de datos para auditoría."""
    conn = get_db_connection()
    if not conn: return False
    try:
        with conn.cursor() as cursor:
            query = """
            INSERT INTO public.preguntas_respuestas
            (nombre_ia, correo, pregunta, respuesta, tpregunta, trespuesta, ttotal, fecha)
            VALUES (%s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP);
            """
            cursor.execute(query, (TITULO, session.get('email', 'Anónimo/a'), pregunta, respuesta, tpregunta, trespuesta, ttotal))
            conn.commit()
        return True
    except Exception as e:
        app.logger.error(f"Error insert DB: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()

# 5. Configuración de Personalidad (Dinámica según archivos)
def obtener_instrucciones_sistema():
    archivos = rag.get_filenames()
    lista_archivos = "\n- ".join(archivos)
    return f"""
Eres {TITULO}, un asistente de IA especializado en responder preguntas basadas en documentos.
Tienes acceso a los siguientes {len(archivos)} documentos específicos en tu memoria:
- {lista_archivos}

REGLAS:
- Si recibes un 'Contexto extraído', debes basar tu respuesta en esa información y citar el nombre del documento exacto.
- Si el usuario pregunta cuántos o cuáles archivos tienes, responde basándote en esta lista de {len(archivos)} documentos.
- Si la información no está en los documentos, indícalo educadamente.
- Responde siempre en español, de forma profesional, clara y amigable.
"""

# 5b. Rate Limiter simple (en memoria, por IP)
_rate_limit_storage = {}

def rate_limit(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        ip = request.headers.get("X-Forwarded-For", request.remote_addr or "unknown")
        now = time.time()
        if ip not in _rate_limit_storage:
            _rate_limit_storage[ip] = []
        _rate_limit_storage[ip] = [t for t in _rate_limit_storage[ip] if now - t < 60]
        if len(_rate_limit_storage[ip]) >= RATE_LIMIT_PER_MINUTE:
            app.logger.warning(f"Rate limit excedido para {ip}")
            return "Demasiadas solicitudes. Intenta en un minuto.", 429
        _rate_limit_storage[ip].append(now)
        return f(*args, **kwargs)
    return decorated

# 6. Rutas de la Aplicación
@app.route('/')
def index():
    if 'email' not in session: return redirect(url_for('login'))

    documentos = []
    if os.path.exists(documentos_path):
        for filename in os.listdir(documentos_path):
            if filename.lower().endswith('.pdf'):
                documentos.append({
                    'nombre': filename,
                    'ruta': url_for('download_document', filename=filename)
                })

    return render_template(
        'index.html',
        email=session['email'],
        message_history=session.get('message_history', []),
        documentos=documentos,
        TITULO=TITULO,
        DESCRIPCION=DESCRIPCION,
        cache_buster=time.time()
    )

@app.route('/login')
def login():
    """Muestra página de inicio de sesión con Google."""
    return render_template('login.html', TITULO=TITULO, error=None)

@app.route('/login/google')
def login_google():
    """Redirige a Google para autenticación OAuth."""
    redirect_uri = url_for('auth_callback', _external=True)
    nonce = secrets.token_urlsafe(16)
    session['oauth_nonce'] = nonce
    session.modified = True
    return google.authorize_redirect(redirect_uri, nonce=nonce)

@app.route('/auth/callback')
def auth_callback():
    """Callback de Google OAuth."""
    try:
        token = google.authorize_access_token()
        nonce = session.pop('oauth_nonce', None)
        userinfo = google.parse_id_token(token, nonce=nonce) if nonce else google.parse_id_token(token)
        email = userinfo.get('email', '')

        if not email:
            return "No se pudo obtener el email de Google.", 400

        if AUTHORIZED_EMAILS and email not in AUTHORIZED_EMAILS:
            return render_template('login.html', TITULO=TITULO, error=f"Acceso denegado. El correo {email} no está autorizado.")

        session['email'] = email
        session['google_email'] = email
        session['name'] = userinfo.get('name', email)
        return redirect(url_for('index'))

    except Exception as e:
        app.logger.error(f"Error en OAuth callback: {e}")
        return render_template('login.html', TITULO=TITULO, error="Error al iniciar sesión con Google.")

@app.route('/logout')
def logout():
    """Cierra la sesión."""
    session.clear()
    return redirect(url_for('login'))

@app.route('/download_document/<filename>')
def download_document(filename):
    """Permite al usuario descargar los PDFs originales."""
    return send_from_directory(documentos_path, filename, as_attachment=True)

@app.route('/stream', methods=['POST'])
@rate_limit
def stream():
    """Endpoint principal de chat con soporte para streaming y RAG semántico."""
    if 'email' not in session: return "Unauthorized", 401
    if not deepseek_client: return "Error: DeepSeek no configurado", 500

    user_message = request.json.get('message', '').strip()
    if not user_message: return "Empty message", 400

    # Gestión de historial
    if 'message_history' not in session: session['message_history'] = []
    session['message_history'].append({'role': 'user', 'content': user_message})
    session.modified = True

    # búsqueda Semántica (RAG)
    contexto = rag.search(user_message) if CON_DOCUMENTO else ""
    prompt_final = f"{contexto}\n\nPregunta del usuario: {user_message}" if contexto else user_message

    def generate():
        full_response = ""
        last_usage = None
        try:
            messages = [{"role": "system", "content": obtener_instrucciones_sistema()}]

            for msg in session.get('message_history', [])[:-1]:
                role = 'user' if msg['role'] == 'user' else 'assistant'
                messages.append({"role": role, "content": msg['content']})

            messages.append({"role": "user", "content": prompt_final})

            response = deepseek_client.chat.completions.create(
                model=DEEPSEEK_MODEL,
                messages=messages,
                stream=True,
                stream_options={"include_usage": True}
            )

            for chunk in response:
                if chunk.choices and chunk.choices[0].delta.content:
                    full_response += chunk.choices[0].delta.content
                    yield chunk.choices[0].delta.content
                if hasattr(chunk, 'usage') and chunk.usage:
                    last_usage = chunk.usage

            # Tokens desde el último chunk de usage
            t_prompt = last_usage.prompt_tokens if last_usage else 0
            t_resp = last_usage.completion_tokens if last_usage else 0
            t_total = last_usage.total_tokens if last_usage else 0

            # Guardar respuesta final en historial
            session['message_history'].append({'role': 'assistant', 'content': full_response})
            session['message_history'] = session['message_history'][-MESSAGE_HISTORY_LIMIT:]
            session.modified = True

            # Forzar guardado de sesión tras el stream
            app.session_interface.save_session(app, session, Response())

            # Guardar en DB con los tokens reales
            guardar_en_db(user_message, full_response, t_prompt, t_resp, t_total)

        except Exception as e:
            app.logger.error(f"Stream error: {e}", exc_info=True)
            yield f"Error: {str(e)}"

    return Response(stream_with_context(generate()), mimetype='text/plain')

@app.route('/reset', methods=['POST'])
def reset():
    """Limpia el historial de la conversación actual."""
    session.pop('message_history', None)
    return redirect(url_for('index'))

@app.route('/download')
def download():
    """Descarga el historial de chat en formato HTML."""
    history = session.get('message_history', [])
    if not history: return "No hay historial."
    result = "<html><head><meta charset='utf-8'></head><body>"
    for m in history:
        safe_content = html.escape(m['content'])
        result += f"<p><strong>{m['role'].capitalize()}:</strong> {safe_content}</p>"
    result += "</body></html>"
    return result, {'Content-Disposition': 'attachment; filename=chat_history.html'}

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5002))
    if os.getenv("FLASK_ENV") == "production":
        app.logger.warning("Usando Flask dev server en producción. Ejecuta con gunicorn en su lugar.")
    app.run(host="0.0.0.0", port=port)
