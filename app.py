import base64
import hashlib
import hmac
import io
import json
import os
import random
import smtplib
import sqlite3
import time
import urllib.error
import urllib.request
import uuid
from email.message import EmailMessage
from flask import Flask, render_template, request, redirect, url_for, jsonify, session, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from init_db import DB_PATH, crear_base_datos
from region_config import REGIONES, obtener_region_activa, traducir_texto

try:
    from PIL import Image, ImageDraw
    PIL_DISPONIBLE = True
except ImportError:
    PIL_DISPONIBLE = False

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'noxurmark_clave_secreta_2026')

# Endurecimiento de cookies de sesión
es_produccion = (
    os.environ.get('FLASK_ENV', '').strip().lower() == 'production'
    or os.environ.get('FORCE_HTTPS', '').strip() == '1'
)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=es_produccion,
    MAX_CONTENT_LENGTH=int(os.environ.get('MAX_UPLOAD_MB', '45')) * 1024 * 1024
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

HERO_CONFIG_FILE = os.path.join(UPLOAD_FOLDER, 'hero_config.json')
HERO_IMAGEN_DEFAULT = 'https://images.unsplash.com/photo-1519501025264-65ba15a82390?auto=format&fit=crop&w=1600&q=75'

ALLOWED_IMAGE_EXT = {'png', 'jpg', 'jpeg', 'webp', 'gif'}
ALLOWED_VIDEO_EXT = {'mp4', 'webm', 'ogg', 'mov'}
MAX_FOTO_BYTES = int(os.environ.get('MAX_FOTO_MB', '10')) * 1024 * 1024
MAX_VIDEO_BYTES = int(os.environ.get('MAX_VIDEO_MB', '40')) * 1024 * 1024

MARCA_AGUA_ACTIVA = os.environ.get('MARCA_AGUA_ACTIVA', '1').strip() == '1'
MARCA_AGUA_TEXTO = os.environ.get('MARCA_AGUA_TEXTO', 'NoxurMark').strip() or 'NoxurMark'

ADMIN_USER = os.environ.get('ADMIN_USER', 'admin_noxur').strip().lower()
ADMIN_PASS = os.environ.get('ADMIN_PASS', 'noxur2026').strip()

# Configuración de PayPal y precios de planes publicitarios
PAYPAL_CLIENT_ID = os.environ.get('PAYPAL_CLIENT_ID', '').strip()
PAYPAL_CLIENT_SECRET = os.environ.get('PAYPAL_CLIENT_SECRET', '').strip()
PAYPAL_ENV = os.environ.get('PAYPAL_ENV', 'sandbox').strip().lower()
PAYPAL_CURRENCY = os.environ.get('PAYPAL_CURRENCY', 'USD').strip().upper() or 'USD'

PRECIOS_PLANES = {
    'destacado': os.environ.get('PRECIO_PLAN_DESTACADO', '15.00').strip() or '15.00',
    'premium': os.environ.get('PRECIO_PLAN_PREMIUM', '30.00').strip() or '30.00'
}

# Control básico anti-fuerza bruta en memoria por clave (IP + usuario)
_INTENTOS_FALLIDOS = {}
MAX_INTENTOS_LOGIN = 6
VENTANA_BLOQUEO_SEG = 300
EXPIRACION_RECUPERO_SEG = 600

# Inicializa o migra todas las tablas desde init_db.py
crear_base_datos()


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON;')
    return conn


def solo_digitos(valor):
    return ''.join(ch for ch in (valor or '') if ch.isdigit())


def obtener_ip_cliente():
    forwarded = (request.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
    return forwarded or (request.remote_addr or '0.0.0.0')


def verificar_bloqueo_fuerza_bruta(scope, identificador):
    clave = f"{scope}:{obtener_ip_cliente()}:{(identificador or '').strip().lower()}"
    ahora = time.time()
    registro = _INTENTOS_FALLIDOS.get(clave)
    if not registro:
        return False, 0
    bloqueado_hasta = registro.get('bloqueado_hasta', 0)
    if bloqueado_hasta > ahora:
        return True, int(bloqueado_hasta - ahora) + 1
    if bloqueado_hasta and bloqueado_hasta <= ahora:
        _INTENTOS_FALLIDOS.pop(clave, None)
    return False, 0


def registrar_fallo_login(scope, identificador):
    clave = f"{scope}:{obtener_ip_cliente()}:{(identificador or '').strip().lower()}"
    ahora = time.time()
    registro = _INTENTOS_FALLIDOS.get(clave) or {'intentos': 0, 'bloqueado_hasta': 0}
    registro['intentos'] += 1
    if registro['intentos'] >= MAX_INTENTOS_LOGIN:
        registro['bloqueado_hasta'] = ahora + VENTANA_BLOQUEO_SEG
        registro['intentos'] = 0
    _INTENTOS_FALLIDOS[clave] = registro


def limpiar_fallos_login(scope, identificador):
    clave = f"{scope}:{obtener_ip_cliente()}:{(identificador or '').strip().lower()}"
    _INTENTOS_FALLIDOS.pop(clave, None)


def obtener_csrf_token():
    token = session.get('_csrf_token')
    if not token:
        token = uuid.uuid4().hex
        session['_csrf_token'] = token
    return token


def validar_csrf_peticion():
    if request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return True
    token_sesion = session.get('_csrf_token') or ''
    if not token_sesion:
        return True
    token_recibido = (
        request.headers.get('X-CSRF-Token')
        or request.headers.get('X-CSRFToken')
        or request.form.get('csrf_token')
        or ''
    )
    if not token_recibido and request.is_json:
        data_json = request.get_json(silent=True) or {}
        token_recibido = str(data_json.get('csrf_token') or '')
    return bool(token_recibido) and hmac.compare_digest(token_sesion, token_recibido)


@app.context_processor
def inyectar_contexto_seguridad():
    region = obtener_region_activa()
    return {
        'csrf_token': obtener_csrf_token(),
        'marca_agua_texto': MARCA_AGUA_TEXTO,
        'region': region,
        't': lambda clave, **kw: traducir_texto(clave, region=region, **kw),
        'paises_disponibles': REGIONES,
    }


@app.route('/cambiar-pais/<codigo_pais>')
def cambiar_pais(codigo_pais):
    cod = (codigo_pais or 'AR').strip().upper()
    if cod in REGIONES:
        session['pais'] = cod
    destino = request.referrer or url_for('inicio')
    return redirect(destino)


@app.before_request
def filtrar_seguridad_peticion():
    obtener_csrf_token()
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        if not validar_csrf_peticion():
            if request.path.startswith('/api/'):
                return jsonify({'ok': False, 'error': 'Token de seguridad CSRF inválido o vencido.'}), 403
            abort(403)


@app.after_request
def aplicar_cabeceras_seguridad(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Permissions-Policy'] = 'geolocation=(self), microphone=(), camera=()'
    if es_produccion:
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    return response


def es_video_valido(contenido_bytes, ext):
    if len(contenido_bytes) < 12:
        return False
    if ext in ('mp4', 'mov') and b'ftyp' in contenido_bytes[:32]:
        return True
    if ext == 'webm' and contenido_bytes.startswith(b'\x1a\x45\xdf\xa3'):
        return True
    if ext == 'ogg' and contenido_bytes.startswith(b'OggS'):
        return True
    return False


def aplicar_marca_agua_imagen(contenido_bytes, ext):
    if not MARCA_AGUA_ACTIVA or not PIL_DISPONIBLE:
        return contenido_bytes, ext
    try:
        with Image.open(io.BytesIO(contenido_bytes)) as img:
            if ext == 'gif':
                return contenido_bytes, ext
            rgba = img.convert('RGBA')
            overlay = Image.new('RGBA', rgba.size, (255, 255, 255, 0))
            draw = ImageDraw.Draw(overlay)
            ancho, alto = rgba.size
            marca = MARCA_AGUA_TEXTO
            x = max(12, ancho - max(110, len(marca) * 9) - 14)
            y = max(12, alto - 30)
            draw.text((x + 1, y + 1), marca, fill=(0, 0, 0, 130))
            draw.text((x, y), marca, fill=(255, 255, 255, 165))
            combinada = Image.alpha_composite(rgba, overlay)
            salida = io.BytesIO()
            if ext in ('jpg', 'jpeg'):
                combinada.convert('RGB').save(salida, format='JPEG', quality=88, optimize=True)
                return salida.getvalue(), 'jpg'
            if ext == 'webp':
                combinada.save(salida, format='WEBP', quality=86)
                return salida.getvalue(), 'webp'
            combinada.save(salida, format='PNG', optimize=True)
            return salida.getvalue(), 'png'
    except Exception:
        return contenido_bytes, ext


def registrar_auditoria_archivo(ruta_web, tipo_media, contenido_bytes):
    sha_hex = hashlib.sha256(contenido_bytes).hexdigest()
    autor = session.get('usuario_nombre') or session.get('usuario_publico_nombre') or 'anonimo'
    conn = get_db_connection()
    try:
        conn.execute(
            '''
            INSERT OR IGNORE INTO auditoria_archivos (
                archivo_guardado, tipo_media, sha256_hash, autor_sesion, tamano_bytes
            ) VALUES (?, ?, ?, ?, ?)
            ''',
            (ruta_web, tipo_media, sha_hex, autor, len(contenido_bytes))
        )
        conn.commit()
    finally:
        conn.close()


def guardar_archivo_multimedia(file_storage, extensiones_permitidas, prefijo='media'):
    if not file_storage or not file_storage.filename:
        return ''
    nombre_seguro = secure_filename(file_storage.filename)
    if '.' not in nombre_seguro:
        return ''
    ext = nombre_seguro.rsplit('.', 1)[1].lower()
    if ext not in extensiones_permitidas:
        return ''

    contenido = file_storage.read()
    if not contenido:
        return ''

    es_imagen = ext in ALLOWED_IMAGE_EXT
    max_bytes = MAX_FOTO_BYTES if es_imagen else MAX_VIDEO_BYTES
    if len(contenido) > max_bytes:
        return ''

    if es_imagen:
        if PIL_DISPONIBLE:
            try:
                with Image.open(io.BytesIO(contenido)) as im:
                    im.verify()
            except Exception:
                return ''
        contenido, ext = aplicar_marca_agua_imagen(contenido, ext)
        tipo_media = 'imagen'
    else:
        if not es_video_valido(contenido, ext):
            return ''
        tipo_media = 'video'

    nombre_final = f"{prefijo}_{int(time.time())}_{uuid.uuid4().hex[:10]}.{ext}"
    ruta_destino = os.path.join(UPLOAD_FOLDER, nombre_final)
    with open(ruta_destino, 'wb') as out_f:
        out_f.write(contenido)

    ruta_web = f"/static/uploads/{nombre_final}"
    registrar_auditoria_archivo(ruta_web, tipo_media, contenido)
    return ruta_web


def guardar_multiples_archivos(lista_archivos, extensiones_permitidas, prefijo='media'):
    rutas = []
    for f in (lista_archivos or []):
        ruta = guardar_archivo_multimedia(f, extensiones_permitidas, prefijo=prefijo)
        if ruta:
            rutas.append(ruta)
    return rutas


def separar_items_multimedia(texto):
    if not texto:
        return []
    partes = []
    for linea in str(texto).replace(',', '\n').splitlines():
        item = linea.strip()
        if item:
            partes.append(item)
    return partes


def unir_listas_multimedia(existente_str='', manual_str='', nuevos_archivos=None, conservar_existentes=False, max_items=None):
    resultado = []
    if conservar_existentes:
        for item in separar_items_multimedia(existente_str):
            if item not in resultado:
                resultado.append(item)

    for item in separar_items_multimedia(manual_str):
        if item not in resultado:
            resultado.append(item)

    for ruta in (nuevos_archivos or []):
        if ruta and ruta not in resultado:
            resultado.append(ruta)

    if max_items is not None:
        resultado = resultado[:max_items]

    return ', '.join(resultado)


def obtener_config_hero():
    base = {
        'tipo': 'imagen',
        'temporada': 'General',
        'imagenes': [HERO_IMAGEN_DEFAULT],
        'imagen_url': HERO_IMAGEN_DEFAULT,
        'video_url': '',
        'intervalo_seg': 6
    }
    if os.path.exists(HERO_CONFIG_FILE):
        try:
            with open(HERO_CONFIG_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f) or {}
            tipo = (data.get('tipo') or 'imagen').strip().lower()
            base['tipo'] = 'video' if tipo == 'video' else 'imagen'
            base['temporada'] = (data.get('temporada') or 'General').strip() or 'General'

            lista_imgs = []
            raw_imgs = data.get('imagenes')
            if isinstance(raw_imgs, list):
                for u in raw_imgs:
                    u_clean = str(u or '').strip()
                    if u_clean and u_clean not in lista_imgs:
                        lista_imgs.append(u_clean)
            if not lista_imgs:
                for u in separar_items_multimedia(data.get('imagen_url') or ''):
                    if u not in lista_imgs:
                        lista_imgs.append(u)
            if not lista_imgs:
                lista_imgs = [HERO_IMAGEN_DEFAULT]

            base['imagenes'] = lista_imgs[:10]
            base['imagen_url'] = ', '.join(base['imagenes'])
            base['video_url'] = (data.get('video_url') or '').strip()
            try:
                seg = int(data.get('intervalo_seg') or 6)
            except (ValueError, TypeError):
                seg = 6
            base['intervalo_seg'] = max(2, min(60, seg))
        except Exception:
            pass
    return base


def guardar_config_hero(payload):
    with open(HERO_CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def usuario_es_cliente_verificado(conn, dni_num):
    if not dni_num:
        return 0
    for cli in conn.execute('SELECT dni FROM clientes').fetchall():
        if solo_digitos(cli['dni']) == dni_num:
            return 1
    for cita in conn.execute('SELECT cliente_dni FROM citas').fetchall():
        if solo_digitos(cita['cliente_dni']) == dni_num:
            return 1
    return 0


def obtener_usuario_publico_sesion(conn):
    uid = session.get('usuario_publico_id')
    if not uid:
        return None
    fila = conn.execute(
        'SELECT id, dni, nombre, apellido, mail, telefono FROM usuarios_publicos WHERE id = ? AND COALESCE(activo, 1) = 1',
        (uid,)
    ).fetchone()
    if not fila:
        session.pop('usuario_publico_id', None)
        session.pop('usuario_publico_nombre', None)
        session.pop('usuario_publico_dni', None)
        return None
    d = dict(fila)
    d['nombre_completo'] = f"{d['nombre']} {d['apellido']}".strip()
    d['es_verificado'] = bool(usuario_es_cliente_verificado(conn, solo_digitos(d['dni'])))
    return d


def sincronizar_publicidad_comercio(conn, cuit, plan_comercio, nombre_comercio, resumen_comercio,
                                   pub_titulo, pub_subtitulo, pub_temporada,
                                   pub_fotos_manual, pub_videos_manual,
                                   pub_fotos_subidas, pub_videos_subidas):
    plan_norm = (plan_comercio or 'standar').strip().lower()
    if plan_norm not in ('destacado', 'premium'):
        return

    cuit_num = solo_digitos(cuit)
    fila_pub = None
    for row in conn.execute('SELECT * FROM publicidades_portada ORDER BY id ASC').fetchall():
        if solo_digitos(row['cuit_comercio']) == cuit_num:
            fila_pub = row
            break

    titulo_final = (pub_titulo or nombre_comercio or '').strip()
    if not titulo_final:
        return

    subtitulo_final = (pub_subtitulo or resumen_comercio or '').strip()
    temporada_final = (pub_temporada or 'Destacados').strip() or 'Destacados'
    enlace_final = f"/comercios?q={nombre_comercio}" if nombre_comercio else '/comercios'

    fotos_existentes = fila_pub['imagen_url'] if fila_pub else ''
    videos_existentes = (fila_pub['video_url'] if fila_pub and 'video_url' in fila_pub.keys() else '')

    fotos_final = unir_listas_multimedia(
        fotos_existentes, pub_fotos_manual, pub_fotos_subidas,
        conservar_existentes=bool(fila_pub and not pub_fotos_manual and not pub_fotos_subidas),
        max_items=10
    )
    videos_final = unir_listas_multimedia(
        videos_existentes, pub_videos_manual, pub_videos_subidas,
        conservar_existentes=bool(fila_pub and not pub_videos_manual and not pub_videos_subidas),
        max_items=2
    )

    if not fotos_final:
        com_media = conn.execute('SELECT foto_url FROM comercios WHERE cuit = ?', (cuit,)).fetchone()
        if com_media and (com_media['foto_url'] or '').strip():
            fotos_final = ', '.join(separar_items_multimedia(com_media['foto_url'])[:10])

    if not videos_final:
        com_vid = conn.execute('SELECT video_url FROM comercios WHERE cuit = ?', (cuit,)).fetchone()
        if com_vid and (com_vid['video_url'] or '').strip():
            videos_final = ', '.join(separar_items_multimedia(com_vid['video_url'])[:2])

    tiene_contenido_pub = bool(
        (pub_titulo or '').strip() or (pub_subtitulo or '').strip() or
        pub_fotos_manual or pub_videos_manual or pub_fotos_subidas or pub_videos_subidas
    )

    if fila_pub:
        conn.execute(
            '''
            UPDATE publicidades_portada
            SET cuit_comercio = ?,
                temporada = ?,
                titulo = ?,
                subtitulo = ?,
                imagen_url = ?,
                video_url = ?,
                enlace_url = ?,
                activa = 1
            WHERE id = ?
            ''',
            (cuit, temporada_final, titulo_final, subtitulo_final, fotos_final, videos_final, enlace_final, fila_pub['id'])
        )
    elif tiene_contenido_pub:
        max_orden = conn.execute('SELECT COALESCE(MAX(orden), 0) + 1 FROM publicidades_portada').fetchone()[0]
        conn.execute(
            '''
            INSERT INTO publicidades_portada (
                cuit_comercio, temporada, titulo, subtitulo, imagen_url, video_url, enlace_url, orden, activa
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
            ''',
            (cuit, temporada_final, titulo_final, subtitulo_final, fotos_final, videos_final, enlace_final, max_orden)
        )


def paypal_base_url():
    return 'https://api-m.paypal.com' if PAYPAL_ENV == 'live' else 'https://api-m.sandbox.paypal.com'


def paypal_obtener_token():
    if not PAYPAL_CLIENT_ID or not PAYPAL_CLIENT_SECRET:
        return None
    credenciales = f"{PAYPAL_CLIENT_ID}:{PAYPAL_CLIENT_SECRET}".encode('utf-8')
    auth_b64 = base64.b64encode(credenciales).decode('ascii')
    req = urllib.request.Request(
        f"{paypal_base_url()}/v1/oauth2/token",
        data=b"grant_type=client_credentials",
        headers={
            'Authorization': f'Basic {auth_b64}',
            'Content-Type': 'application/x-www-form-urlencoded'
        },
        method='POST'
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode('utf-8'))
        return data.get('access_token')


def paypal_peticion_json(ruta, token, payload=None, metodo='POST'):
    cuerpo = json.dumps(payload).encode('utf-8') if payload is not None else b''
    headers = {
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    req = urllib.request.Request(
        f"{paypal_base_url()}{ruta}",
        data=cuerpo if metodo != 'GET' else None,
        headers=headers,
        method=metodo
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode('utf-8')
        return json.loads(raw) if raw else {}


def guardar_imagen_subida(file_storage, prefijo='pub'):
    return guardar_archivo_multimedia(file_storage, ALLOWED_IMAGE_EXT, prefijo=prefijo)


def smtp_esta_configurado():
    smtp_host = os.environ.get('SMTP_HOST', '').strip()
    smtp_user = os.environ.get('SMTP_USER', '').strip()
    smtp_pass = os.environ.get('SMTP_PASS', '').strip()
    return bool(smtp_host and smtp_user and smtp_pass)


def enviar_correo_smtp(destinatario, asunto, cuerpo):
    smtp_host = os.environ.get('SMTP_HOST', '').strip() or 'smtp.gmail.com'
    smtp_port = int(os.environ.get('SMTP_PORT', '587'))
    smtp_user = os.environ.get('SMTP_USER', '').strip()
    smtp_pass = os.environ.get('SMTP_PASS', '').strip()
    smtp_from = (os.environ.get('SMTP_FROM') or smtp_user).strip()

    if not smtp_user or not smtp_pass:
        print(f"[NOXURMARK TEST MAIL] Para: {destinatario} | Asunto: {asunto}")
        return False

    msg = EmailMessage()
    msg['Subject'] = asunto
    msg['From'] = smtp_from
    msg['To'] = destinatario
    msg.set_content(cuerpo)

    with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)

    return True


def enviar_codigo_correo(destinatario, nombre_cliente, nombre_comercio, codigo):
    if not smtp_esta_configurado():
        print(f"[NOXURMARK TEST MAIL] Para: {destinatario} | Comercio: {nombre_comercio} | Código: {codigo}")
        return True, codigo

    enviar_correo_smtp(
        destinatario,
        f'Código de acceso para turnos - {nombre_comercio}',
        f'Hola {nombre_cliente},\n\n'
        f'Solicitaste acceso para tomar turno en {nombre_comercio}.\n'
        f'Tu código de verificación es: {codigo}\n\n'
        f'Este código vence en 10 minutos.'
    )
    return True, None


def enviar_codigo_recuperacion_correo(destinatario, etiqueta_cuenta, codigo):
    if not smtp_esta_configurado():
        print(f"[NOXURMARK RECUPERO] Para: {destinatario} | Cuenta: {etiqueta_cuenta} | Código: {codigo}")
        return True, codigo

    enviar_correo_smtp(
        destinatario,
        'Recuperación de contraseña - NoxurMark',
        f'Hola {etiqueta_cuenta},\n\n'
        f'Recibimos una solicitud para restablecer tu contraseña en NoxurMark.\n'
        f'Tu código de recuperación es: {codigo}\n\n'
        f'Este código vence en 10 minutos. Si no solicitaste este cambio, ignorá este correo.'
    )
    return True, None


def mascarar_correo(correo):
    c = (correo or '').strip()
    if '@' not in c:
        return c
    local, dominio = c.split('@', 1)
    if len(local) <= 2:
        visible = local[:1] + '*'
    else:
        visible = local[:2] + ('*' * (len(local) - 2))
    return f"{visible}@{dominio}"


def buscar_correo_comercio(conn, cuit_num, cuenta_row=None):
    if cuenta_row and 'mail' in cuenta_row.keys():
        m = (cuenta_row['mail'] or '').strip()
        if m:
            return m, cuenta_row['usuario']

    nombre_ref = cuenta_row['usuario'] if cuenta_row else ''
    for row in conn.execute('SELECT cuit, nombrecomercial, mail FROM comercios').fetchall():
        if cuit_num and solo_digitos(row['cuit']) == cuit_num:
            nombre_ref = row['nombrecomercial'] or nombre_ref
            if (row['mail'] or '').strip():
                return row['mail'].strip(), nombre_ref

    for rep in conn.execute('SELECT comercio_cuit, mail, nombres, apellidos FROM representante ORDER BY id DESC').fetchall():
        if cuit_num and solo_digitos(rep['comercio_cuit']) == cuit_num:
            if (rep['mail'] or '').strip():
                rep_nom = f"{rep['nombres'] or ''} {rep['apellidos'] or ''}".strip() or nombre_ref
                return rep['mail'].strip(), rep_nom

    return '', nombre_ref


def evaluar_promocion_comercio(conn, cuit):
    fila = conn.execute(
        '''
        SELECT cuit, plan_publicidad, visitas,
               reaccion_me_gusta, reaccion_me_encanta, reaccion_no_me_gusta, recomendado
        FROM comercios
        WHERE cuit = ?
        ''',
        (cuit,)
    ).fetchone()
    if not fila:
        return None

    plan_actual = (fila['plan_publicidad'] or 'standar').strip().lower()
    visitas = fila['visitas'] or 0
    me_gusta = fila['reaccion_me_gusta'] or 0
    me_encanta = fila['reaccion_me_encanta'] or 0
    no_me_gusta = fila['reaccion_no_me_gusta'] or 0

    positivas = me_gusta + me_encanta
    cumple_destacado = (visitas >= 25 and positivas >= 10 and (positivas - no_me_gusta) >= 5)

    nuevo_plan = plan_actual
    nuevo_recomendado = 1 if cumple_destacado else 0

    if plan_actual == 'standar' and cumple_destacado:
        nuevo_plan = 'destacado'

    conn.execute(
        '''
        UPDATE comercios
        SET plan_publicidad = ?, recomendado = ?
        WHERE cuit = ?
        ''',
        (nuevo_plan, nuevo_recomendado, cuit)
    )
    return {
        'plan_publicidad': nuevo_plan,
        'recomendado': nuevo_recomendado,
        'visitas': visitas,
        'me_gusta': me_gusta,
        'me_encanta': me_encanta,
        'no_me_gusta': no_me_gusta
    }


@app.route('/')
def inicio():
    busqueda = request.args.get('q', '').strip()
    rubro = request.args.get('rubro', '').strip()

    if busqueda or rubro:
        return redirect(url_for('index', q=busqueda, rubro=rubro))

    conn = get_db_connection()
    total_comercios = conn.execute(
        'SELECT COUNT(*) FROM comercios WHERE activo = 1'
    ).fetchone()[0]
    total_rubros_activos = conn.execute(
        "SELECT COUNT(DISTINCT rubro) FROM comercios WHERE activo = 1 AND rubro != ''"
    ).fetchone()[0]
    comercios_destacados = conn.execute(
        '''
        SELECT cuit, nombrecomercial, rubro, subrubro, direccioncomercial, direccion, resumen_oferta, plan_publicidad
        FROM comercios
        WHERE activo = 1
          AND LOWER(TRIM(plan_publicidad)) IN ('premium', 'destacado')
          AND LOWER(TRIM(COALESCE(estado_plan, 'activo'))) != 'suspendido'
        ORDER BY
            CASE LOWER(TRIM(plan_publicidad))
                WHEN 'premium' THEN 1
                WHEN 'destacado' THEN 2
                ELSE 3
            END,
            nombrecomercial ASC
        LIMIT 6
        '''
    ).fetchall()
    publicidades_temporada = conn.execute(
        '''
        SELECT *
        FROM publicidades_portada
        WHERE activa = 1
        ORDER BY orden ASC, id ASC
        '''
    ).fetchall()
    usuario_publico = obtener_usuario_publico_sesion(conn)
    conn.close()

    return render_template(
        'inicio.html',
        total_comercios=total_comercios,
        total_rubros_activos=total_rubros_activos,
        comercios_destacados=comercios_destacados,
        publicidades_temporada=publicidades_temporada,
        usuario_publico=usuario_publico,
        hero_config=obtener_config_hero()
    )


# --- APIs de Pagos PayPal para Clasificación de Comercio ---
@app.route('/api/pagos/paypal/config')
def api_paypal_config():
    return jsonify({
        'ok': True,
        'env': PAYPAL_ENV,
        'currency': PAYPAL_CURRENCY,
        'client_id': PAYPAL_CLIENT_ID,
        'configurado': bool(PAYPAL_CLIENT_ID and PAYPAL_CLIENT_SECRET),
        'precios': PRECIOS_PLANES
    })


@app.route('/api/pagos/paypal/crear-orden', methods=['POST'])
def api_paypal_crear_orden():
    data = request.get_json(silent=True) or {}
    cuit_num = solo_digitos(data.get('cuit') or '')
    plan = (data.get('plan') or '').strip().lower()

    if not cuit_num or plan not in ('destacado', 'premium'):
        return jsonify({'ok': False, 'error': 'Indicá un CUIT válido y el plan (destacado o premium).'}), 400

    conn = get_db_connection()
    comercio = None
    for row in conn.execute('SELECT cuit, nombrecomercial FROM comercios').fetchall():
        if solo_digitos(row['cuit']) == cuit_num:
            comercio = row
            break
    conn.close()

    if not comercio:
        return jsonify({'ok': False, 'error': 'Comercio no encontrado para ese CUIT.'}), 404

    monto = PRECIOS_PLANES[plan]

    if not PAYPAL_CLIENT_ID or not PAYPAL_CLIENT_SECRET:
        orden_sim = f"NX-PP-{cuit_num}-{int(time.time())}"
        return jsonify({
            'ok': True,
            'simulado': True,
            'order_id': orden_sim,
            'monto': monto,
            'moneda': PAYPAL_CURRENCY,
            'plan': plan,
            'comercio': comercio['nombrecomercial']
        })

    try:
        token = paypal_obtener_token()
        orden = paypal_peticion_json(
            '/v2/checkout/orders',
            token,
            payload={
                'intent': 'CAPTURE',
                'purchase_units': [{
                    'reference_id': f"{comercio['cuit']}:{plan}",
                    'description': f"NoxurMark Plan {plan.upper()} - {comercio['nombrecomercial']}",
                    'amount': {
                        'currency_code': PAYPAL_CURRENCY,
                        'value': monto
                    }
                }]
            },
            metodo='POST'
        )
        return jsonify({
            'ok': True,
            'simulado': False,
            'order_id': orden.get('id'),
            'monto': monto,
            'moneda': PAYPAL_CURRENCY,
            'plan': plan
        })
    except (urllib.error.URLError, Exception) as exc:
        return jsonify({'ok': False, 'error': f'Error al crear orden en PayPal: {exc}'}), 502


@app.route('/api/pagos/paypal/capturar-orden', methods=['POST'])
def api_paypal_capturar_orden():
    data = request.get_json(silent=True) or {}
    order_id = (data.get('order_id') or '').strip()
    cuit_num = solo_digitos(data.get('cuit') or '')
    plan = (data.get('plan') or '').strip().lower()
    simulado = bool(data.get('simulado', False))

    if not order_id or not cuit_num or plan not in ('destacado', 'premium'):
        return jsonify({'ok': False, 'error': 'Datos de pago incompletos.'}), 400

    conn = get_db_connection()
    comercio = None
    for row in conn.execute('SELECT cuit, nombrecomercial FROM comercios').fetchall():
        if solo_digitos(row['cuit']) == cuit_num:
            comercio = row
            break

    if not comercio:
        conn.close()
        return jsonify({'ok': False, 'error': 'Comercio no encontrado.'}), 404

    monto = PRECIOS_PLANES[plan]
    moneda = PAYPAL_CURRENCY
    payer_email = ''
    estado_pago = 'COMPLETED'

    if not simulado and PAYPAL_CLIENT_ID and PAYPAL_CLIENT_SECRET:
        try:
            token = paypal_obtener_token()
            captura = paypal_peticion_json(
                f'/v2/checkout/orders/{order_id}/capture',
                token,
                payload={},
                metodo='POST'
            )
            estado_pago = (captura.get('status') or '').upper()
            if estado_pago != 'COMPLETED':
                conn.close()
                return jsonify({'ok': False, 'error': f'PayPal no completó el pago (estado: {estado_pago}).'}), 400
            payer = captura.get('payer') or {}
            payer_email = (payer.get('email_address') or '').strip()
        except (urllib.error.URLError, Exception) as exc:
            conn.close()
            return jsonify({'ok': False, 'error': f'No se pudo confirmar el pago con PayPal: {exc}'}), 502
    else:
        estado_pago = 'SIMULATED_COMPLETED'
        payer_email = 'sandbox-test@paypal.local'

    try:
        conn.execute(
            '''
            INSERT OR IGNORE INTO pagos_publicidad (
                cuit_comercio, plan_solicitado, monto, moneda, paypal_order_id, payer_email, estado_pago
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ''',
            (comercio['cuit'], plan, monto, moneda, order_id, payer_email, estado_pago)
        )
        conn.execute(
            '''
            UPDATE comercios
            SET plan_publicidad = ?, estado_plan = 'activo'
            WHERE cuit = ?
            ''',
            (plan, comercio['cuit'])
        )
        conn.commit()
    except sqlite3.Error as e:
        conn.rollback()
        conn.close()
        return jsonify({'ok': False, 'error': f'Error al actualizar el plan: {e}'}), 500

    conn.close()
    return jsonify({
        'ok': True,
        'plan_publicidad': plan,
        'order_id': order_id,
        'mensaje': f"Pago confirmado. '{comercio['nombrecomercial']}' ahora es {plan.upper()}."
    })


# --- APIs de Registro / Login / Recuperación Rápida de Usuarios Públicos ---
@app.route('/api/usuarios_publicos/estado')
def api_estado_usuario_publico():
    conn = get_db_connection()
    u = obtener_usuario_publico_sesion(conn)
    conn.close()
    return jsonify({'ok': True, 'autenticado': bool(u), 'usuario': u})


@app.route('/api/usuarios_publicos/registro', methods=['POST'])
def api_registro_usuario_publico():
    data = request.get_json(silent=True) or {}
    nombre = (data.get('nombre') or '').strip()
    apellido = (data.get('apellido') or '').strip()
    dni_num = solo_digitos(data.get('dni') or '')
    mail = (data.get('mail') or '').strip().lower()
    telefono = (data.get('telefono') or '').strip()
    password = (data.get('password') or '').strip()

    if not nombre or not apellido:
        return jsonify({'ok': False, 'error': 'Completá tu Nombre y Apellido.'}), 400
    if len(dni_num) < 6:
        return jsonify({'ok': False, 'error': 'Ingresá un DNI válido de al menos 6 dígitos.'}), 400
    if not mail or '@' not in mail or '.' not in mail.split('@')[-1]:
        return jsonify({'ok': False, 'error': 'Ingresá un correo electrónico válido (ej: nombre@correo.com).'}), 400
    if len(password) < 4:
        return jsonify({'ok': False, 'error': 'La contraseña debe tener al menos 4 caracteres.'}), 400

    conn = get_db_connection()
    try:
        existe_dni = conn.execute('SELECT id FROM usuarios_publicos WHERE dni = ?', (dni_num,)).fetchone()
        if existe_dni:
            return jsonify({'ok': False, 'error': 'Ese DNI ya está registrado. Usá "Ya tengo cuenta" para ingresar.'}), 409

        existe_mail = conn.execute('SELECT id FROM usuarios_publicos WHERE LOWER(mail) = ?', (mail,)).fetchone()
        if existe_mail:
            return jsonify({'ok': False, 'error': 'Ese correo ya está registrado. Usá "Ya tengo cuenta" para ingresar.'}), 409

        cur = conn.execute(
            '''
            INSERT INTO usuarios_publicos (dni, nombre, apellido, mail, telefono, password_hash, activo)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            ''',
            (dni_num, nombre, apellido, mail, telefono, generate_password_hash(password))
        )
        conn.commit()
        uid = cur.lastrowid
        session['usuario_publico_id'] = uid
        session['usuario_publico_nombre'] = f"{nombre} {apellido}".strip()
        session['usuario_publico_dni'] = dni_num
        u = obtener_usuario_publico_sesion(conn)
    except sqlite3.Error as e:
        conn.rollback()
        return jsonify({'ok': False, 'error': f'Error al guardar el usuario: {e}'}), 500
    finally:
        conn.close()

    return jsonify({'ok': True, 'usuario': u})


@app.route('/api/usuarios_publicos/login', methods=['POST'])
def api_login_usuario_publico():
    data = request.get_json(silent=True) or {}
    identificador = (data.get('identificador') or '').strip()
    password = (data.get('password') or '').strip()
    id_num = solo_digitos(identificador)

    bloqueado, seg_restantes = verificar_bloqueo_fuerza_bruta('pub_login', identificador)
    if bloqueado:
        return jsonify({
            'ok': False,
            'error': f'Demasiados intentos fallidos. Esperá {seg_restantes} segundos para reintentar.'
        }), 429

    if not identificador or not password:
        return jsonify({'ok': False, 'error': 'Ingresá tu DNI o Correo y tu contraseña.'}), 400

    conn = get_db_connection()
    try:
        fila = conn.execute(
            '''
            SELECT * FROM usuarios_publicos
            WHERE COALESCE(activo, 1) = 1
              AND (LOWER(mail) = ? OR (? != '' AND dni = ?))
            ''',
            (identificador.lower(), id_num, id_num)
        ).fetchone()

        if not fila or not check_password_hash(fila['password_hash'], password):
            registrar_fallo_login('pub_login', identificador)
            return jsonify({'ok': False, 'error': 'DNI/Correo o contraseña incorrectos.'}), 401

        limpiar_fallos_login('pub_login', identificador)
        session['usuario_publico_id'] = fila['id']
        session['usuario_publico_nombre'] = f"{fila['nombre']} {fila['apellido']}".strip()
        session['usuario_publico_dni'] = fila['dni']
        u = obtener_usuario_publico_sesion(conn)
    finally:
        conn.close()

    return jsonify({'ok': True, 'usuario': u})


@app.route('/api/usuarios_publicos/recuperar/solicitar', methods=['POST'])
def api_solicitar_recupero_publico():
    data = request.get_json(silent=True) or {}
    identificador = (data.get('identificador') or '').strip()
    id_num = solo_digitos(identificador)

    if not identificador:
        return jsonify({'ok': False, 'error': 'Ingresá tu DNI o correo registrado.'}), 400

    conn = get_db_connection()
    try:
        fila = conn.execute(
            '''
            SELECT id, dni, nombre, apellido, mail
            FROM usuarios_publicos
            WHERE COALESCE(activo, 1) = 1
              AND (LOWER(mail) = ? OR (? != '' AND dni = ?))
            ''',
            (identificador.lower(), id_num, id_num)
        ).fetchone()
    finally:
        conn.close()

    if not fila or not (fila['mail'] or '').strip():
        return jsonify({'ok': False, 'error': 'No se encontró una cuenta pública con correo registrado para ese dato.'}), 404

    codigo = f"{random.randint(100000, 999999)}"
    correo_destino = fila['mail'].strip()
    nombre_completo = f"{fila['nombre']} {fila['apellido']}".strip() or correo_destino

    session['recuperar_clave_publico'] = {
        'usuario_id': fila['id'],
        'codigo': codigo,
        'expira_en': time.time() + EXPIRACION_RECUPERO_SEG
    }

    try:
        _, codigo_debug = enviar_codigo_recuperacion_correo(correo_destino, nombre_completo, codigo)
    except Exception as exc:
        return jsonify({'ok': False, 'error': f'No se pudo enviar el correo de recuperación: {exc}'}), 500

    return jsonify({
        'ok': True,
        'correo_mascarado': mascarar_correo(correo_destino),
        'codigo_prueba': codigo_debug,
        'mensaje': f"Enviamos un código de 6 dígitos a {mascarar_correo(correo_destino)}."
    })


@app.route('/api/usuarios_publicos/recuperar/confirmar', methods=['POST'])
def api_confirmar_recupero_publico():
    data = request.get_json(silent=True) or {}
    codigo = (data.get('codigo') or '').strip()
    nueva_clave = (data.get('nueva_clave') or '').strip()

    pendiente = session.get('recuperar_clave_publico')
    if not pendiente or time.time() > pendiente.get('expira_en', 0):
        session.pop('recuperar_clave_publico', None)
        return jsonify({'ok': False, 'error': 'El código venció o no fue solicitado. Pedí uno nuevo.'}), 400

    if not codigo or not hmac.compare_digest(codigo, str(pendiente.get('codigo') or '')):
        return jsonify({'ok': False, 'error': 'El código ingresado no es correcto.'}), 400

    if len(nueva_clave) < 4:
        return jsonify({'ok': False, 'error': 'La nueva contraseña debe tener al menos 4 caracteres.'}), 400

    uid = pendiente.get('usuario_id')
    conn = get_db_connection()
    try:
        conn.execute(
            'UPDATE usuarios_publicos SET password_hash = ? WHERE id = ?',
            (generate_password_hash(nueva_clave), uid)
        )
        conn.commit()
        session.pop('recuperar_clave_publico', None)
        session['usuario_publico_id'] = uid
        u = obtener_usuario_publico_sesion(conn)
        if u:
            session['usuario_publico_nombre'] = u['nombre_completo']
            session['usuario_publico_dni'] = u['dni']
    finally:
        conn.close()

    return jsonify({
        'ok': True,
        'usuario': u,
        'mensaje': 'Contraseña actualizada. Ya iniciaste sesión.'
    })


@app.route('/api/usuarios_publicos/logout', methods=['POST'])
def api_logout_usuario_publico():
    session.pop('usuario_publico_id', None)
    session.pop('usuario_publico_nombre', None)
    session.pop('usuario_publico_dni', None)
    return jsonify({'ok': True})


# --- APIs de Likes / Reacciones y Comentarios en Placas de Portada ---
def calcular_resumen_interaccion_pub(conn, pub_id, usuario_id=None):
    totales = conn.execute(
        '''
        SELECT
            SUM(CASE WHEN tipo_reaccion = 'me_gusta' THEN 1 ELSE 0 END) AS mg,
            SUM(CASE WHEN tipo_reaccion = 'me_encanta' THEN 1 ELSE 0 END) AS me,
            SUM(CASE WHEN tipo_reaccion = 'no_me_gusta' THEN 1 ELSE 0 END) AS nmg
        FROM reacciones_publicidad
        WHERE publicidad_id = ?
        ''',
        (pub_id,)
    ).fetchone()

    mi_reaccion = ''
    if usuario_id:
        r_user = conn.execute(
            'SELECT tipo_reaccion FROM reacciones_publicidad WHERE publicidad_id = ? AND usuario_id = ?',
            (pub_id, usuario_id)
        ).fetchone()
        if r_user:
            mi_reaccion = r_user['tipo_reaccion']

    comentarios_rows = conn.execute(
        '''
        SELECT id, autor_nombre, es_verificado, comentario,
               strftime('%d/%m/%Y %H:%M', fecha_creacion, 'localtime') AS fecha_fmt
        FROM comentarios_publicidad
        WHERE publicidad_id = ? AND COALESCE(visible, 1) = 1
        ORDER BY id DESC
        LIMIT 50
        ''',
        (pub_id,)
    ).fetchall()

    return {
        'me_gusta': totales['mg'] or 0,
        'me_encanta': totales['me'] or 0,
        'no_me_gusta': totales['nmg'] or 0,
        'mi_reaccion': mi_reaccion,
        'comentarios': [dict(c) for c in comentarios_rows]
    }


@app.route('/api/publicidades/<int:pub_id>/interaccion')
def api_obtener_interaccion_publicidad(pub_id):
    conn = get_db_connection()
    u = obtener_usuario_publico_sesion(conn)
    resumen = calcular_resumen_interaccion_pub(conn, pub_id, u['id'] if u else None)
    conn.close()
    return jsonify({
        'ok': True,
        'autenticado': bool(u),
        'usuario': u,
        **resumen
    })


@app.route('/api/publicidades/<int:pub_id>/reaccion', methods=['POST'])
def api_reaccionar_publicidad(pub_id):
    conn = get_db_connection()
    u = obtener_usuario_publico_sesion(conn)
    if not u:
        conn.close()
        return jsonify({'ok': False, 'requiere_registro': True, 'error': 'Iniciá sesión o registrate para reaccionar.'}), 401

    data = request.get_json(silent=True) or {}
    tipo = (data.get('tipo') or '').strip().lower()
    if tipo not in ('me_gusta', 'me_encanta', 'no_me_gusta'):
        conn.close()
        return jsonify({'ok': False, 'error': 'Reacción no válida.'}), 400

    pub = conn.execute('SELECT id, cuit_comercio FROM publicidades_portada WHERE id = ?', (pub_id,)).fetchone()
    if not pub:
        conn.close()
        return jsonify({'ok': False, 'error': 'Publicidad no encontrada.'}), 404

    conn.execute(
        '''
        INSERT INTO reacciones_publicidad (publicidad_id, usuario_id, tipo_reaccion, fecha_actualizacion)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(publicidad_id, usuario_id)
        DO UPDATE SET
            tipo_reaccion = excluded.tipo_reaccion,
            fecha_actualizacion = CURRENT_TIMESTAMP
        ''',
        (pub_id, u['id'], tipo)
    )

    cuit_pub = (pub['cuit_comercio'] or '').strip()
    if cuit_pub:
        com = conn.execute('SELECT cuit FROM comercios WHERE cuit = ?', (cuit_pub,)).fetchone()
        if com:
            es_cli = 1 if u.get('es_verificado') else 0
            conn.execute(
                '''
                INSERT INTO reacciones_comercio (cuit_comercio, cliente_dni, tipo_reaccion, es_cliente_verificado, fecha_actualizacion)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(cuit_comercio, cliente_dni)
                DO UPDATE SET
                    tipo_reaccion = excluded.tipo_reaccion,
                    es_cliente_verificado = excluded.es_cliente_verificado,
                    fecha_actualizacion = CURRENT_TIMESTAMP
                ''',
                (com['cuit'], solo_digitos(u['dni']), tipo, es_cli)
            )
            tot_com = conn.execute(
                '''
                SELECT
                    SUM(CASE WHEN tipo_reaccion = 'me_gusta' THEN 1 ELSE 0 END) AS mg,
                    SUM(CASE WHEN tipo_reaccion = 'me_encanta' THEN 1 ELSE 0 END) AS me,
                    SUM(CASE WHEN tipo_reaccion = 'no_me_gusta' THEN 1 ELSE 0 END) AS nmg
                FROM reacciones_comercio
                WHERE cuit_comercio = ?
                ''',
                (com['cuit'],)
            ).fetchone()
            conn.execute(
                '''
                UPDATE comercios
                SET reaccion_me_gusta = ?, reaccion_me_encanta = ?, reaccion_no_me_gusta = ?
                WHERE cuit = ?
                ''',
                (tot_com['mg'] or 0, tot_com['me'] or 0, tot_com['nmg'] or 0, com['cuit'])
            )
            evaluar_promocion_comercio(conn, com['cuit'])

    conn.commit()
    resumen = calcular_resumen_interaccion_pub(conn, pub_id, u['id'])
    conn.close()
    return jsonify({'ok': True, **resumen})


@app.route('/api/publicidades/<int:pub_id>/comentario', methods=['POST'])
def api_comentar_publicidad(pub_id):
    conn = get_db_connection()
    u = obtener_usuario_publico_sesion(conn)
    if not u:
        conn.close()
        return jsonify({'ok': False, 'requiere_registro': True, 'error': 'Iniciá sesión o registrate para comentar.'}), 401

    data = request.get_json(silent=True) or {}
    texto = (data.get('comentario') or '').strip()
    if len(texto) < 2:
        conn.close()
        return jsonify({'ok': False, 'error': 'Escribí un comentario un poco más detallado.'}), 400
    if len(texto) > 400:
        texto = texto[:400]

    pub = conn.execute('SELECT id, cuit_comercio FROM publicidades_portada WHERE id = ?', (pub_id,)).fetchone()
    if not pub:
        conn.close()
        return jsonify({'ok': False, 'error': 'Publicidad no encontrada.'}), 404

    conn.execute(
        '''
        INSERT INTO comentarios_publicidad (
            publicidad_id, cuit_comercio, usuario_id, autor_nombre, autor_dni, es_verificado, comentario, visible
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
        ''',
        (
            pub_id,
            (pub['cuit_comercio'] or '').strip(),
            u['id'],
            u['nombre_completo'],
            solo_digitos(u['dni']),
            1 if u.get('es_verificado') else 0,
            texto
        )
    )
    conn.commit()
    resumen = calcular_resumen_interaccion_pub(conn, pub_id, u['id'])
    conn.close()
    return jsonify({'ok': True, **resumen})


@app.route('/index')
@app.route('/comercios')
def index():
    busqueda = request.args.get('q', '').strip()
    rubro = request.args.get('rubro', '').strip()
    subrubro = request.args.get('subrubro', '').strip()
    registrado = request.args.get('registrado', '').strip()

    conn = get_db_connection()

    query = '''
        SELECT
            c.*,
            r.apellidos AS rep_apellidos,
            r.nombres AS rep_nombres,
            r.telefono AS rep_telefono,
            r.mail AS rep_mail
        FROM comercios c
        LEFT JOIN representante r ON r.comercio_cuit = c.cuit
        WHERE c.activo = 1
          AND LOWER(TRIM(COALESCE(c.estado_plan, 'activo'))) != 'suspendido'
    '''
    params = []

    if busqueda:
        query += '''
            AND (
                c.nombrecomercial LIKE ?
                OR c.razonsocial LIKE ?
                OR c.direccioncomercial LIKE ?
                OR c.rubro LIKE ?
                OR c.subrubro LIKE ?
                OR c.resumen_oferta LIKE ?
                OR c.cuit LIKE ?
            )
        '''
        term = f'%{busqueda}%'
        params.extend([term, term, term, term, term, term, term])

    if rubro:
        query += ' AND c.rubro = ?'
        params.append(rubro)

    if subrubro:
        query += ' AND c.subrubro = ?'
        params.append(subrubro)

    query += '''
        ORDER BY
            CASE LOWER(TRIM(c.plan_publicidad))
                WHEN 'premium' THEN 1
                WHEN 'destacado' THEN 2
                ELSE 3
            END,
            c.nombrecomercial ASC
    '''

    comercios = conn.execute(query, params).fetchall()
    conn.close()

    return render_template(
        'index.html',
        comercios=comercios,
        busqueda=busqueda,
        rubro_actual=rubro,
        subrubro_actual=subrubro,
        registrado=registrado
    )


@app.route('/api/comercios/<cuit>/visita', methods=['POST'])
def api_registrar_visita(cuit):
    cuit_num = solo_digitos(cuit)
    conn = get_db_connection()
    comercio = None
    for row in conn.execute('SELECT cuit FROM comercios').fetchall():
        if solo_digitos(row['cuit']) == cuit_num:
            comercio = row
            break

    if not comercio:
        conn.close()
        return jsonify({'ok': False, 'error': 'Comercio no encontrado'}), 404

    conn.execute('UPDATE comercios SET visitas = COALESCE(visitas, 0) + 1 WHERE cuit = ?', (comercio['cuit'],))
    estado = evaluar_promocion_comercio(conn, comercio['cuit'])
    conn.commit()
    conn.close()
    return jsonify({'ok': True, 'datos': estado})


@app.route('/api/comercios/<cuit>/reaccion', methods=['POST'])
def api_registrar_reaccion(cuit):
    data = request.get_json(silent=True) or {}
    tipo = (data.get('tipo') or '').strip().lower()
    dni_num = solo_digitos(data.get('dni') or '')
    solo_clientes = bool(data.get('solo_clientes', False))

    if tipo not in ('me_gusta', 'me_encanta', 'no_me_gusta'):
        return jsonify({'ok': False, 'error': 'Tipo de reacción inválido'}), 400

    if len(dni_num) < 6:
        return jsonify({'ok': False, 'error': 'Ingresá un DNI válido para certificar tu reacción.'}), 400

    cuit_num = solo_digitos(cuit)
    conn = get_db_connection()
    comercio = None
    for row in conn.execute('SELECT cuit FROM comercios').fetchall():
        if solo_digitos(row['cuit']) == cuit_num:
            comercio = row
            break

    if not comercio:
        conn.close()
        return jsonify({'ok': False, 'error': 'Comercio no encontrado'}), 404

    es_cliente = usuario_es_cliente_verificado(conn, dni_num)

    if solo_clientes and not es_cliente:
        conn.close()
        return jsonify({
            'ok': False,
            'error': 'Solo los clientes registrados o con turnos pueden emitir reacciones.'
        }), 403

    conn.execute(
        '''
        INSERT INTO reacciones_comercio (cuit_comercio, cliente_dni, tipo_reaccion, es_cliente_verificado, fecha_actualizacion)
        VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(cuit_comercio, cliente_dni)
        DO UPDATE SET
            tipo_reaccion = excluded.tipo_reaccion,
            es_cliente_verificado = excluded.es_cliente_verificado,
            fecha_actualizacion = CURRENT_TIMESTAMP
        ''',
        (comercio['cuit'], dni_num, tipo, es_cliente)
    )

    totales = conn.execute(
        '''
        SELECT
            SUM(CASE WHEN tipo_reaccion = 'me_gusta' THEN 1 ELSE 0 END) AS mg,
            SUM(CASE WHEN tipo_reaccion = 'me_encanta' THEN 1 ELSE 0 END) AS me,
            SUM(CASE WHEN tipo_reaccion = 'no_me_gusta' THEN 1 ELSE 0 END) AS nmg
        FROM reacciones_comercio
        WHERE cuit_comercio = ?
        ''',
        (comercio['cuit'],)
    ).fetchone()

    mg = totales['mg'] or 0
    me = totales['me'] or 0
    nmg = totales['nmg'] or 0

    conn.execute(
        '''
        UPDATE comercios
        SET reaccion_me_gusta = ?, reaccion_me_encanta = ?, reaccion_no_me_gusta = ?
        WHERE cuit = ?
        ''',
        (mg, me, nmg, comercio['cuit'])
    )

    estado = evaluar_promocion_comercio(conn, comercio['cuit'])
    conn.commit()
    conn.close()

    return jsonify({
        'ok': True,
        'es_cliente_verificado': bool(es_cliente),
        'datos': estado
    })


@app.route('/api/comercios/enviar_mensaje', methods=['POST'])
def api_enviar_mensaje_comercio():
    data = request.get_json(silent=True) or {}
    cuit = (data.get('cuit') or '').strip()
    cuit_num = solo_digitos(cuit)
    remitente_nombre = (data.get('nombre') or '').strip()
    remitente_contacto = (data.get('contacto') or '').strip()
    mensaje_texto = (data.get('mensaje') or '').strip()

    if not cuit_num or not remitente_nombre or not remitente_contacto or not mensaje_texto:
        return jsonify({
            'ok': False,
            'mensaje': 'Completá tu nombre, teléfono/correo y el mensaje.'
        }), 400

    conn = get_db_connection()
    comercio = None
    for row in conn.execute('SELECT cuit, nombrecomercial, mail FROM comercios').fetchall():
        if solo_digitos(row['cuit']) == cuit_num:
            comercio = row
            break

    if not comercio:
        conn.close()
        return jsonify({'ok': False, 'mensaje': 'Comercio no encontrado.'}), 404

    conn.execute(
        '''
        INSERT INTO mensajes_comercio (cuit_comercio, remitente_nombre, remitente_contacto, mensaje, canal)
        VALUES (?, ?, ?, ?, 'Web/Correo')
        ''',
        (comercio['cuit'], remitente_nombre, remitente_contacto, mensaje_texto)
    )
    conn.commit()
    conn.close()

    correo_comercio = (comercio['mail'] or '').strip()
    if correo_comercio:
        try:
            enviar_correo_smtp(
                correo_comercio,
                f'Nueva consulta desde NoxurMark - {comercio["nombrecomercial"]}',
                f'Hola {comercio["nombrecomercial"]},\n\n'
                f'Recibiste una consulta desde el mapa de NoxurMark:\n'
                f'- Cliente: {remitente_nombre}\n'
                f'- Contacto: {remitente_contacto}\n'
                f'- Mensaje:\n{mensaje_texto}'
            )
        except Exception as exc:
            print(f"[NOXURMARK] Mensaje guardado en BD, aviso SMTP pendiente: {exc}")

    return jsonify({
        'ok': True,
        'mensaje': f'Tu mensaje fue enviado a {comercio["nombrecomercial"]}.'
    })


@app.route('/api/comercios/<cuit>/mensajes')
def api_mensajes_comercio(cuit):
    if not session.get('usuario_comercio_id') and not session.get('es_admin'):
        return jsonify({'ok': False, 'error': 'No autorizado'}), 401

    cuit_num = solo_digitos(cuit)
    conn = get_db_connection()
    filas = conn.execute(
        'SELECT * FROM mensajes_comercio ORDER BY fecha_envio DESC, id DESC'
    ).fetchall()
    conn.close()

    mensajes = [dict(f) for f in filas if solo_digitos(f['cuit_comercio']) == cuit_num]
    return jsonify({'ok': True, 'mensajes': mensajes})


@app.route('/api/verificar_cuenta')
def api_verificar_cuenta():
    identificador = request.args.get('identificador', '').strip()
    id_num = solo_digitos(identificador)
    if not identificador:
        return jsonify({'existe': False})

    conn = get_db_connection()
    cuenta = None
    for row in conn.execute('SELECT id, cuit, usuario FROM usuarios_comercio').fetchall():
        if row['usuario'].lower() == identificador.lower() or (id_num and solo_digitos(row['cuit']) == id_num):
            cuenta = dict(row)
            break

    comercio_nombre = ''
    if cuenta:
        for com in conn.execute('SELECT cuit, nombrecomercial FROM comercios').fetchall():
            if solo_digitos(com['cuit']) == solo_digitos(cuenta['cuit']):
                comercio_nombre = com['nombrecomercial']
                break
    conn.close()

    if not cuenta:
        return jsonify({'existe': False})

    return jsonify({
        'existe': True,
        'cuit': cuenta['cuit'],
        'usuario': cuenta['usuario'],
        'nombrecomercial': comercio_nombre
    })


@app.route('/api/recuperar_clave/solicitar', methods=['POST'])
def api_solicitar_recupero_comercio():
    data = request.get_json(silent=True) or {}
    identificador = (data.get('identificador') or '').strip()
    id_num = solo_digitos(identificador)

    if not identificador:
        return jsonify({'ok': False, 'error': 'Ingresá tu CUIT o usuario registrado.'}), 400

    conn = get_db_connection()
    try:
        cuenta = None
        for row in conn.execute('SELECT * FROM usuarios_comercio').fetchall():
            if row['usuario'].lower() == identificador.lower() or (id_num and solo_digitos(row['cuit']) == id_num):
                cuenta = row
                break

        if not cuenta:
            return jsonify({'ok': False, 'error': 'No se encontró una cuenta de comercio con ese CUIT o usuario.'}), 404

        cuit_num = solo_digitos(cuenta['cuit'])
        correo_destino, etiqueta = buscar_correo_comercio(conn, cuit_num, cuenta)
    finally:
        conn.close()

    if not correo_destino:
        return jsonify({
            'ok': False,
            'error': 'Esta cuenta no tiene un correo cargado en el comercio ni en el representante. Contactá al administrador.'
        }), 400

    codigo = f"{random.randint(100000, 999999)}"
    session['recuperar_clave_comercio'] = {
        'cuenta_id': cuenta['id'],
        'cuit': cuenta['cuit'],
        'usuario': cuenta['usuario'],
        'codigo': codigo,
        'expira_en': time.time() + EXPIRACION_RECUPERO_SEG
    }

    try:
        _, codigo_debug = enviar_codigo_recuperacion_correo(correo_destino, etiqueta, codigo)
    except Exception as exc:
        return jsonify({'ok': False, 'error': f'No se pudo enviar el correo de recuperación: {exc}'}), 500

    return jsonify({
        'ok': True,
        'correo_mascarado': mascarar_correo(correo_destino),
        'codigo_prueba': codigo_debug,
        'mensaje': f"Enviamos un código de 6 dígitos a {mascarar_correo(correo_destino)}."
    })


@app.route('/api/recuperar_clave/confirmar', methods=['POST'])
def api_confirmar_recupero_comercio():
    data = request.get_json(silent=True) or {}
    codigo = (data.get('codigo') or '').strip()
    nueva_clave = (data.get('nueva_clave') or '').strip()

    pendiente = session.get('recuperar_clave_comercio')
    if not pendiente or time.time() > pendiente.get('expira_en', 0):
        session.pop('recuperar_clave_comercio', None)
        return jsonify({'ok': False, 'error': 'El código venció o no fue solicitado. Pedí uno nuevo.'}), 400

    if not codigo or not hmac.compare_digest(codigo, str(pendiente.get('codigo') or '')):
        return jsonify({'ok': False, 'error': 'El código ingresado no es correcto.'}), 400

    if len(nueva_clave) < 4:
        return jsonify({'ok': False, 'error': 'La nueva contraseña debe tener al menos 4 caracteres.'}), 400

    cuenta_id = pendiente.get('cuenta_id')
    conn = get_db_connection()
    try:
        conn.execute(
            'UPDATE usuarios_comercio SET password_hash = ? WHERE id = ?',
            (generate_password_hash(nueva_clave), cuenta_id)
        )
        conn.commit()
    finally:
        conn.close()

    session.pop('recuperar_clave_comercio', None)
    session['usuario_comercio_id'] = cuenta_id
    session['usuario_cuit'] = pendiente.get('cuit', '')
    session['usuario_nombre'] = pendiente.get('usuario', '')
    session['es_admin'] = False

    return jsonify({
        'ok': True,
        'redirect_url': url_for('registrar'),
        'mensaje': 'Contraseña actualizada correctamente.'
    })


@app.route('/acceso', methods=['GET', 'POST'])
def acceso():
    if session.get('es_admin'):
        return redirect(url_for('admin_panel'))
    if session.get('usuario_comercio_id'):
        return redirect(url_for('registrar'))

    error = None
    modo = 'ingresar'

    if request.method == 'POST':
        modo = request.form.get('modo', 'ingresar').strip()
        cuit = request.form.get('cuit', '').strip()
        usuario = request.form.get('usuario', '').strip()
        password = request.form.get('password', '').strip()
        password_confirm = request.form.get('password_confirm', '').strip()

        identificador_login = (request.form.get('identificador') or usuario or cuit).strip()

        if modo != 'crear':
            bloqueado, seg_restantes = verificar_bloqueo_fuerza_bruta('acceso', identificador_login)
            if bloqueado:
                error = f'Demasiados intentos fallidos. Esperá {seg_restantes} segundos para reintentar.'
                return render_template('acceso.html', error=error, modo=modo, form_data=request.form)

        if modo != 'crear' and identificador_login.lower() == ADMIN_USER:
            if password == ADMIN_PASS:
                limpiar_fallos_login('acceso', identificador_login)
                session.clear()
                session['es_admin'] = True
                session['usuario_nombre'] = ADMIN_USER
                return redirect(url_for('admin_panel'))
            registrar_fallo_login('acceso', identificador_login)
            error = 'Usuario/CUIT o contraseña de administrador incorrectos.'
            return render_template('acceso.html', error=error, modo=modo, form_data=request.form)

        conn = get_db_connection()
        try:
            if modo == 'crear':
                if not cuit or not usuario or not password:
                    error = 'Completá CUIT, Usuario y Contraseña para crear tu cuenta.'
                elif usuario.strip().lower() == ADMIN_USER:
                    error = 'Ese nombre de usuario está reservado para administración.'
                elif password != password_confirm:
                    error = 'Las contraseñas no coinciden.'
                elif len(password) < 4:
                    error = 'La contraseña debe tener al menos 4 caracteres.'
                else:
                    cuit_num = solo_digitos(cuit)
                    ya_existe = False
                    for row in conn.execute('SELECT cuit, usuario FROM usuarios_comercio').fetchall():
                        if solo_digitos(row['cuit']) == cuit_num or row['usuario'].lower() == usuario.lower():
                            ya_existe = True
                            break

                    if ya_existe:
                        error = 'Este CUIT o Usuario ya existe. Ingresá tu contraseña para entrar.'
                        modo = 'ingresar'
                    else:
                        cur = conn.execute(
                            '''
                            INSERT INTO usuarios_comercio (cuit, usuario, password_hash)
                            VALUES (?, ?, ?)
                            ''',
                            (cuit, usuario, generate_password_hash(password))
                        )
                        conn.commit()
                        session['usuario_comercio_id'] = cur.lastrowid
                        session['usuario_cuit'] = cuit
                        session['usuario_nombre'] = usuario
                        session['es_admin'] = False
                        conn.close()
                        return redirect(url_for('registrar'))
            else:
                identificador = identificador_login
                id_num = solo_digitos(identificador)
                cuenta = None
                for row in conn.execute('SELECT * FROM usuarios_comercio').fetchall():
                    if row['usuario'].lower() == identificador.lower() or (id_num and solo_digitos(row['cuit']) == id_num):
                        cuenta = row
                        break

                if not cuenta or not check_password_hash(cuenta['password_hash'], password):
                    registrar_fallo_login('acceso', identificador)
                    error = 'Usuario/CUIT o contraseña incorrectos.'
                else:
                    limpiar_fallos_login('acceso', identificador)
                    session['usuario_comercio_id'] = cuenta['id']
                    session['usuario_cuit'] = cuenta['cuit']
                    session['usuario_nombre'] = cuenta['usuario']
                    session['es_admin'] = False
                    conn.close()
                    return redirect(url_for('registrar'))
        finally:
            if conn:
                conn.close()

    return render_template('acceso.html', error=error, modo=modo, form_data=request.form)


@app.route('/admin', methods=['GET', 'POST'])
def admin_panel():
    if not session.get('es_admin'):
        return redirect(url_for('acceso'))

    mensaje = None
    error = None
    solapa_admin = request.args.get('tab', 'comercios').strip()
    filtro_cuit = request.args.get('cuit', '').strip()

    conn = get_db_connection()
    try:
        if request.method == 'POST':
            accion_admin = (request.form.get('accion_admin') or 'cambiar_plan').strip()

            if accion_admin == 'cambiar_plan':
                solapa_admin = 'comercios'
                cuit_objetivo = (request.form.get('cuit_comercio') or '').strip()
                nuevo_plan = (request.form.get('plan_publicidad') or 'standar').strip().lower()
                if nuevo_plan not in ('standar', 'destacado', 'premium'):
                    error = 'Clasificación de plan no válida.'
                elif not cuit_objetivo:
                    error = 'No se indicó el CUIT del comercio.'
                else:
                    existe = conn.execute(
                        'SELECT nombrecomercial FROM comercios WHERE cuit = ?',
                        (cuit_objetivo,)
                    ).fetchone()
                    if not existe:
                        error = f'No se encontró el comercio con CUIT {cuit_objetivo}.'
                    else:
                        conn.execute(
                            'UPDATE comercios SET plan_publicidad = ? WHERE cuit = ?',
                            (nuevo_plan, cuit_objetivo)
                        )
                        conn.commit()
                        mensaje = f"Plan de '{existe['nombrecomercial']}' actualizado a {nuevo_plan.upper()}."

            elif accion_admin == 'guardar_hero':
                solapa_admin = 'publicidades'
                hero_actual = obtener_config_hero()
                tipo_sel = (request.form.get('hero_tipo') or 'imagen').strip().lower()
                temporada_hero = (request.form.get('hero_temporada') or 'General').strip() or 'General'
                img_manual = (request.form.get('hero_imagen_url') or '').strip()
                vid_manual = (request.form.get('hero_video_url') or '').strip()

                try:
                    intervalo_hero = int(request.form.get('hero_intervalo') or hero_actual.get('intervalo_seg') or 6)
                except (ValueError, TypeError):
                    intervalo_hero = 6
                intervalo_hero = max(2, min(60, intervalo_hero))

                imgs_subidas = guardar_multiples_archivos(
                    request.files.getlist('hero_imagen_archivo'), ALLOWED_IMAGE_EXT, prefijo='hero_img'
                )
                vid_subido = guardar_archivo_multimedia(
                    request.files.get('hero_video_archivo'), ALLOWED_VIDEO_EXT, prefijo='hero_vid'
                )

                lista_imgs = []
                for u in separar_items_multimedia(img_manual):
                    if u not in lista_imgs:
                        lista_imgs.append(u)
                for r in imgs_subidas:
                    if r not in lista_imgs:
                        lista_imgs.append(r)

                if not lista_imgs:
                    lista_imgs = list(hero_actual.get('imagenes') or [HERO_IMAGEN_DEFAULT])

                lista_imgs = lista_imgs[:10]
                nueva_img = ', '.join(lista_imgs)
                nuevo_vid = vid_subido or vid_manual or hero_actual.get('video_url') or ''

                if tipo_sel == 'video' and not nuevo_vid:
                    error = 'Subí un archivo de video o ingresá una URL de video para activar el fondo en video.'
                else:
                    guardar_config_hero({
                        'tipo': 'video' if tipo_sel == 'video' else 'imagen',
                        'temporada': temporada_hero,
                        'imagenes': lista_imgs,
                        'imagen_url': nueva_img,
                        'video_url': nuevo_vid,
                        'intervalo_seg': intervalo_hero
                    })
                    if tipo_sel == 'video':
                        mensaje = f"Fondo principal actualizado (Video · {temporada_hero})."
                    else:
                        mensaje = f"Fondo principal actualizado ({len(lista_imgs)} imagen(es) cada {intervalo_hero}s · {temporada_hero})."

            elif accion_admin == 'crear_publicidad':
                solapa_admin = 'publicidades'
                cuit_com = (request.form.get('cuit_comercio') or '').strip()
                temporada = (request.form.get('temporada') or 'Navidad').strip() or 'Navidad'
                titulo = (request.form.get('titulo') or '').strip()
                subtitulo = (request.form.get('subtitulo') or '').strip()
                imagen_manual = (request.form.get('imagen_url') or '').strip()
                video_manual = (request.form.get('video_url') or '').strip()
                enlace_url = (request.form.get('enlace_url') or '').strip() or '/comercios'
                try:
                    orden = int(request.form.get('orden') or 1)
                except ValueError:
                    orden = 1

                fotos_subidas = guardar_multiples_archivos(
                    request.files.getlist('imagen_archivo'), ALLOWED_IMAGE_EXT, prefijo='banner'
                )
                videos_subidos = guardar_multiples_archivos(
                    request.files.getlist('video_archivo'), ALLOWED_VIDEO_EXT, prefijo='banner_video'
                )

                imagen_url = unir_listas_multimedia('', imagen_manual, fotos_subidas, conservar_existentes=False, max_items=10)
                video_url = unir_listas_multimedia('', video_manual, videos_subidos, conservar_existentes=False, max_items=2)

                if not titulo:
                    error = 'Completá el título de la placa publicitaria.'
                else:
                    if cuit_com:
                        com_ref = conn.execute(
                            'SELECT nombrecomercial, foto_url, video_url FROM comercios WHERE cuit = ?',
                            (cuit_com,)
                        ).fetchone()
                        if com_ref:
                            if enlace_url == '/comercios':
                                enlace_url = f"/comercios?q={com_ref['nombrecomercial']}"
                            if not imagen_url and (com_ref['foto_url'] or '').strip():
                                imagen_url = ', '.join(separar_items_multimedia(com_ref['foto_url'])[:10])
                            if not video_url and (com_ref['video_url'] or '').strip():
                                video_url = ', '.join(separar_items_multimedia(com_ref['video_url'])[:2])

                    conn.execute(
                        '''
                        INSERT INTO publicidades_portada (
                            cuit_comercio, temporada, titulo, subtitulo, imagen_url, video_url, enlace_url, orden, activa
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                        ''',
                        (cuit_com, temporada, titulo, subtitulo, imagen_url, video_url, enlace_url, orden)
                    )
                    conn.commit()
                    mensaje = f"Publicidad '{titulo}' publicada en la portada."

            elif accion_admin == 'editar_publicidad':
                solapa_admin = 'publicidades'
                pub_id = request.form.get('pub_id', '').strip()
                cuit_com = (request.form.get('cuit_comercio') or '').strip()
                temporada = (request.form.get('temporada') or 'Navidad').strip() or 'Navidad'
                titulo = (request.form.get('titulo') or '').strip()
                subtitulo = (request.form.get('subtitulo') or '').strip()
                imagen_manual = (request.form.get('imagen_url') or '').strip()
                video_manual = (request.form.get('video_url') or '').strip()
                enlace_url = (request.form.get('enlace_url') or '/comercios').strip() or '/comercios'
                try:
                    orden = int(request.form.get('orden') or 1)
                except ValueError:
                    orden = 1

                fotos_subidas = guardar_multiples_archivos(
                    request.files.getlist('imagen_archivo'), ALLOWED_IMAGE_EXT, prefijo='banner'
                )
                videos_subidos = guardar_multiples_archivos(
                    request.files.getlist('video_archivo'), ALLOWED_VIDEO_EXT, prefijo='banner_video'
                )

                pub_actual = conn.execute(
                    'SELECT imagen_url, video_url FROM publicidades_portada WHERE id = ?',
                    (pub_id,)
                ).fetchone()

                imagen_url = unir_listas_multimedia(
                    pub_actual['imagen_url'] if pub_actual else '',
                    imagen_manual,
                    fotos_subidas,
                    conservar_existentes=False,
                    max_items=10
                )
                video_url = unir_listas_multimedia(
                    pub_actual['video_url'] if pub_actual and 'video_url' in pub_actual.keys() else '',
                    video_manual,
                    videos_subidos,
                    conservar_existentes=False,
                    max_items=2
                )

                if not pub_id or not titulo:
                    error = 'Indicá el ID y el título de la publicidad a actualizar.'
                else:
                    conn.execute(
                        '''
                        UPDATE publicidades_portada
                        SET cuit_comercio = ?,
                            temporada = ?,
                            titulo = ?,
                            subtitulo = ?,
                            imagen_url = ?,
                            video_url = ?,
                            enlace_url = ?,
                            orden = ?
                        WHERE id = ?
                        ''',
                        (cuit_com, temporada, titulo, subtitulo, imagen_url, video_url, enlace_url, orden, pub_id)
                    )
                    conn.commit()
                    mensaje = f"Publicidad #{pub_id} actualizada correctamente."

            elif accion_admin == 'toggle_publicidad':
                solapa_admin = 'publicidades'
                pub_id = request.form.get('pub_id', '').strip()
                if pub_id:
                    conn.execute(
                        '''
                        UPDATE publicidades_portada
                        SET activa = CASE WHEN COALESCE(activa, 1) = 1 THEN 0 ELSE 1 END
                        WHERE id = ?
                        ''',
                        (pub_id,)
                    )
                    conn.commit()
                    mensaje = f"Estado de visibilidad actualizado para la publicidad #{pub_id}."

            elif accion_admin == 'eliminar_publicidad':
                solapa_admin = 'publicidades'
                pub_id = request.form.get('pub_id', '').strip()
                if pub_id:
                    conn.execute('DELETE FROM publicidades_portada WHERE id = ?', (pub_id,))
                    conn.commit()
                    mensaje = f"Publicidad #{pub_id} eliminada de la portada."

            elif accion_admin == 'toggle_comentario':
                solapa_admin = 'comunidad'
                com_id = request.form.get('comentario_id', '').strip()
                if com_id:
                    conn.execute(
                        '''
                        UPDATE comentarios_publicidad
                        SET visible = CASE WHEN COALESCE(visible, 1) = 1 THEN 0 ELSE 1 END
                        WHERE id = ?
                        ''',
                        (com_id,)
                    )
                    conn.commit()
                    mensaje = f"Visibilidad del comentario #{com_id} actualizada."

            elif accion_admin == 'eliminar_comentario':
                solapa_admin = 'comunidad'
                com_id = request.form.get('comentario_id', '').strip()
                if com_id:
                    conn.execute('DELETE FROM comentarios_publicidad WHERE id = ?', (com_id,))
                    conn.commit()
                    mensaje = f"Comentario #{com_id} eliminado."

        comercios = conn.execute(
            '''
            SELECT *
            FROM comercios
            ORDER BY
                CASE LOWER(TRIM(plan_publicidad))
                    WHEN 'premium' THEN 1
                    WHEN 'destacado' THEN 2
                    ELSE 3
                END,
                nombrecomercial ASC
            '''
        ).fetchall()

        representantes = conn.execute(
            '''
            SELECT r.*, c.nombrecomercial
            FROM representante r
            LEFT JOIN comercios c ON c.cuit = r.comercio_cuit
            ORDER BY r.apellidos ASC, r.nombres ASC
            '''
        ).fetchall()

        clientes = conn.execute(
            '''
            SELECT cl.*, c.nombrecomercial
            FROM clientes cl
            LEFT JOIN comercios c ON c.cuit = cl.cuit
            ORDER BY cl.apellidos ASC, cl.nombres ASC
            '''
        ).fetchall()

        publicidades = conn.execute(
            '''
            SELECT p.*, c.nombrecomercial
            FROM publicidades_portada p
            LEFT JOIN comercios c ON c.cuit = p.cuit_comercio
            ORDER BY p.orden ASC, p.id ASC
            '''
        ).fetchall()

        usuarios_publicos = conn.execute(
            '''
            SELECT id, dni, nombre, apellido, mail, telefono, activo,
                   strftime('%d/%m/%Y %H:%M', fecha_registro, 'localtime') AS fecha_fmt
            FROM usuarios_publicos
            ORDER BY id DESC
            '''
        ).fetchall()

        comentarios_portada = conn.execute(
            '''
            SELECT cp.*, p.titulo AS publicidad_titulo,
                   strftime('%d/%m/%Y %H:%M', cp.fecha_creacion, 'localtime') AS fecha_fmt
            FROM comentarios_publicidad cp
            LEFT JOIN publicidades_portada p ON p.id = cp.publicidad_id
            ORDER BY cp.id DESC
            '''
        ).fetchall()

        pagos_publicidad = conn.execute(
            '''
            SELECT pg.*, c.nombrecomercial,
                   strftime('%d/%m/%Y %H:%M', pg.fecha_pago, 'localtime') AS fecha_fmt
            FROM pagos_publicidad pg
            LEFT JOIN comercios c ON c.cuit = pg.cuit_comercio
            ORDER BY pg.id DESC
            '''
        ).fetchall()
    finally:
        conn.close()

    return render_template(
        'admin.html',
        comercios=comercios,
        representantes=representantes,
        clientes=clientes,
        publicidades=publicidades,
        usuarios_publicos=usuarios_publicos,
        comentarios_portada=comentarios_portada,
        pagos_publicidad=pagos_publicidad,
        solapa_admin=solapa_admin,
        filtro_cuit=filtro_cuit,
        mensaje=mensaje,
        error=error,
        usuario_sesion=session.get('usuario_nombre', ADMIN_USER),
        hero_config=obtener_config_hero()
    )


@app.route('/cerrar_sesion')
def cerrar_sesion():
    session.clear()
    return redirect(url_for('inicio'))


@app.route('/api/buscar_cuit')
def api_buscar_cuit():
    cuit = request.args.get('cuit', '').strip()
    cuit_num = solo_digitos(cuit)
    if not cuit_num:
        return jsonify({'existe': False})

    conn = get_db_connection()
    comercio = None
    for row in conn.execute('SELECT * FROM comercios').fetchall():
        if solo_digitos(row['cuit']) == cuit_num:
            comercio = row
            break

    if not comercio:
        conn.close()
        return jsonify({'existe': False})

    rep = None
    for r_row in conn.execute('SELECT * FROM representante ORDER BY id DESC').fetchall():
        if solo_digitos(r_row['comercio_cuit']) == cuit_num:
            rep = r_row
            break

    clientes_comercio = []
    for cli_row in conn.execute('SELECT * FROM clientes ORDER BY apellidos ASC, nombres ASC').fetchall():
        c_val = cli_row['cuit'] if 'cuit' in cli_row.keys() else ''
        if solo_digitos(c_val) == cuit_num:
            clientes_comercio.append(dict(cli_row))

    pub_comercio = None
    for p_row in conn.execute('SELECT * FROM publicidades_portada ORDER BY id ASC').fetchall():
        if solo_digitos(p_row['cuit_comercio']) == cuit_num:
            pub_comercio = dict(p_row)
            break

    conn.close()

    return jsonify({
        'existe': True,
        'comercio': dict(comercio),
        'representante': dict(rep) if rep else None,
        'clientes': clientes_comercio,
        'publicidad_portada': pub_comercio
    })


@app.route('/api/buscar_dni')
def api_buscar_dni():
    dni_num = solo_digitos(request.args.get('dni', ''))
    if not dni_num:
        return jsonify({'existe': False})

    conn = get_db_connection()
    comercios_map = {solo_digitos(c['cuit']): c['nombrecomercial'] for c in conn.execute('SELECT cuit, nombrecomercial FROM comercios').fetchall()}
    rep_encontrado = None

    for row in conn.execute('SELECT * FROM representante ORDER BY id DESC').fetchall():
        if solo_digitos(row['dni']) == dni_num:
            rep_dict = dict(row)
            rep_dict['nombrecomercial'] = comercios_map.get(solo_digitos(row['comercio_cuit']), '')
            rep_encontrado = rep_dict
            break

    conn.close()

    if not rep_encontrado:
        return jsonify({'existe': False})

    return jsonify({
        'existe': True,
        'representante': rep_encontrado
    })


@app.route('/api/buscar_cliente')
def api_buscar_cliente():
    dni_num = solo_digitos(request.args.get('dni', ''))
    if not dni_num:
        return jsonify({'existe': False})

    conn = get_db_connection()
    comercios_map = {solo_digitos(c['cuit']): c['nombrecomercial'] for c in conn.execute('SELECT cuit, nombrecomercial FROM comercios').fetchall()}
    cli_encontrado = None

    for row in conn.execute('SELECT * FROM clientes ORDER BY id DESC').fetchall():
        if solo_digitos(row['dni']) == dni_num:
            cli_dict = dict(row)
            c_val = cli_dict.get('cuit') or cli_dict.get('cuit_comercio') or ''
            cli_dict['cuit'] = c_val
            cli_dict['nombre_comercio'] = comercios_map.get(solo_digitos(c_val), '')
            cli_encontrado = cli_dict
            break

    conn.close()

    if not cli_encontrado:
        return jsonify({'existe': False})

    return jsonify({
        'existe': True,
        'cliente': cli_encontrado
    })


@app.route('/api/clientes/<dni>/turnos')
def api_turnos_cliente(dni):
    if not session.get('usuario_comercio_id') and not session.get('es_admin'):
        return jsonify({'ok': False, 'error': 'No autorizado'}), 401

    dni_num = solo_digitos(dni)
    if not dni_num:
        return jsonify({'ok': False, 'turnos': [], 'total': 0})

    todos = request.args.get('todos', '0').strip() == '1'
    cuit_filtro = request.args.get('cuit', '').strip()
    cuit_num = solo_digitos(cuit_filtro)

    conn = get_db_connection()
    filas = conn.execute(
        '''
        SELECT
            ci.id,
            ci.cuit_comercio,
            ci.rubro,
            ci.subrubro,
            ci.servicio_consulta,
            ci.cliente_dni,
            ci.cliente_nombre,
            ci.cliente_telefono,
            ci.fecha,
            ci.hora,
            ci.estado,
            ci.fecha_creacion,
            co.nombrecomercial AS nombre_comercio
        FROM citas ci
        LEFT JOIN comercios co ON co.cuit = ci.cuit_comercio
        ORDER BY ci.fecha DESC, ci.hora DESC, ci.id DESC
        '''
    ).fetchall()
    conn.close()

    coincidencias = []
    for f in filas:
        if solo_digitos(f['cliente_dni']) == dni_num:
            if not cuit_num or solo_digitos(f['cuit_comercio']) == cuit_num:
                coincidencias.append(dict(f))

    total = len(coincidencias)
    turnos_resultado = coincidencias if todos else coincidencias[:10]

    return jsonify({
        'ok': True,
        'dni': dni_num,
        'total': total,
        'mostrando_todos': todos,
        'turnos': turnos_resultado
    })


@app.route('/api/turnos/solicitar_codigo', methods=['POST'])
def api_solicitar_codigo_turno():
    data = request.get_json(silent=True) or {}
    dni_num = solo_digitos(data.get('dni') or '')
    cuit_num = solo_digitos(data.get('cuit') or '')

    if not dni_num or not cuit_num:
        return jsonify({
            'ok': False,
            'suscrito': False,
            'mensaje': 'Debe indicar el DNI y el comercio.'
        }), 400

    conn = get_db_connection()
    comercio = None
    for row in conn.execute('SELECT * FROM comercios WHERE activo = 1').fetchall():
        if solo_digitos(row['cuit']) == cuit_num:
            comercio = row
            break

    if not comercio:
        conn.close()
        return jsonify({
            'ok': False,
            'suscrito': False,
            'mensaje': 'Lo siento, usted no está suscrito a este comercio. debe ponerse en contacto con su comercio para suscribirse'
        })

    cliente = None
    for cli_row in conn.execute('SELECT * FROM clientes').fetchall():
        if solo_digitos(cli_row['dni']) == dni_num:
            cliente = cli_row
            break

    cuit_cliente_num = ''
    if cliente:
        cols = cliente.keys()
        c_raw = cliente['cuit'] if 'cuit' in cols and cliente['cuit'] else (
            cliente['cuit_comercio'] if 'cuit_comercio' in cols and cliente['cuit_comercio'] else ''
        )
        cuit_cliente_num = solo_digitos(c_raw)

    if not cliente or cuit_cliente_num != cuit_num:
        conn.close()
        return jsonify({
            'ok': True,
            'suscrito': False,
            'mensaje': 'Lo siento, usted no está suscrito a este comercio. debe ponerse en contacto con su comercio para suscribirse'
        })

    if not (cliente['mail'] or '').strip():
        conn.close()
        return jsonify({
            'ok': False,
            'suscrito': True,
            'mensaje': 'Su cliente está registrado pero no tiene un correo electrónico cargado.'
        })

    codigo = f'{random.randint(100000, 999999)}'
    nombre_completo = f"{cliente['apellidos']} {cliente['nombres']}".strip()

    conn.execute(
        '''
        INSERT INTO codigos_turno (cliente_id, cliente_dni, cuit_comercio, codigo, verificado)
        VALUES (?, ?, ?, ?, 0)
        ''',
        (cliente['id'], cliente['dni'], comercio['cuit'], codigo)
    )
    conn.commit()
    conn.close()

    try:
        _, codigo_debug = enviar_codigo_correo(
            cliente['mail'].strip(),
            nombre_completo,
            comercio['nombrecomercial'],
            codigo
        )
    except Exception as exc:
        return jsonify({
            'ok': False,
            'suscrito': True,
            'mensaje': f'No se pudo enviar el correo: {exc}'
        }), 500

    return jsonify({
        'ok': True,
        'suscrito': True,
        'correo_destino': cliente['mail'].strip(),
        'codigo_prueba': codigo_debug,
        'mensaje': f"Se envió un código de verificación a {cliente['mail'].strip()}."
    })


@app.route('/turnos/verificar')
def verificar_codigo_vista():
    cuit = request.args.get('cuit', '').strip()
    dni = request.args.get('dni', '').strip()
    correo = request.args.get('correo', '').strip()
    codigo_prueba = request.args.get('demo_code', '').strip()

    conn = get_db_connection()
    comercio = conn.execute('SELECT * FROM comercios WHERE cuit = ?', (cuit,)).fetchone()
    conn.close()

    return render_template(
        'verificar_codigo.html',
        comercio=comercio,
        cuit=cuit,
        dni=dni,
        correo=correo,
        codigo_prueba=codigo_prueba,
        error=None
    )


@app.route('/turnos/verificar', methods=['POST'])
def validar_codigo_post():
    cuit = request.form.get('cuit', '').strip()
    dni = request.form.get('dni', '').strip()
    correo = request.form.get('correo', '').strip()
    codigo_ingresado = request.form.get('codigo', '').strip()

    conn = get_db_connection()
    comercio = conn.execute('SELECT * FROM comercios WHERE cuit = ?', (cuit,)).fetchone()

    fila = conn.execute(
        '''
        SELECT id
        FROM codigos_turno
        WHERE cliente_dni = ?
          AND cuit_comercio = ?
          AND codigo = ?
          AND verificado = 0
          AND DATETIME(expira_en) >= DATETIME('now')
        ORDER BY id DESC LIMIT 1
        ''',
        (dni, cuit, codigo_ingresado)
    ).fetchone()

    if not fila:
        conn.close()
        return render_template(
            'verificar_codigo.html',
            comercio=comercio,
            cuit=cuit,
            dni=dni,
            correo=correo,
            codigo_prueba='',
            error='El código ingresado es incorrecto o venció. Revisá tu correo e intentá nuevamente.'
        )

    conn.execute('UPDATE codigos_turno SET verificado = 1 WHERE id = ?', (fila['id'],))
    conn.commit()
    conn.close()

    return redirect(url_for('turnos', cuit=cuit, dni=dni, verificado='1'))


def guardar_o_actualizar_cliente(
    conn, cli_dni, cli_apellidos, cli_nombres,
    cli_telefonos, cli_mail, cli_clave, cli_direccion,
    cuit='', es_modificar=False
):
    dni_limpio = solo_digitos(cli_dni)
    if not dni_limpio:
        return None
    if not cli_apellidos or not cli_nombres:
        return 'Completá Apellidos y Nombres del cliente.'

    existe_cli = conn.execute('SELECT id FROM clientes WHERE dni = ?', (dni_limpio,)).fetchone()
    if existe_cli:
        if not es_modificar:
            return f'El cliente con DNI {dni_limpio} ya está registrado. Usá "Modificar" para actualizar sus datos.'
        conn.execute('''
            UPDATE clientes SET
                cuit = CASE WHEN ? != '' THEN ? ELSE cuit END,
                apellidos = ?,
                nombres = ?,
                telefonos = ?,
                mail = ?,
                clave = ?,
                direccion = ?
            WHERE dni = ?
        ''', (
            cuit, cuit, cli_apellidos, cli_nombres,
            cli_telefonos, cli_mail, cli_clave, cli_direccion, dni_limpio
        ))
    else:
        conn.execute('''
            INSERT INTO clientes (
                cuit, dni, apellidos, nombres, telefonos, mail, clave, direccion
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            cuit, dni_limpio, cli_apellidos, cli_nombres,
            cli_telefonos, cli_mail, cli_clave, cli_direccion
        ))

    return None


@app.route('/registrar', methods=['GET', 'POST'])
def registrar():
    if not session.get('usuario_comercio_id'):
        if session.get('es_admin'):
            return redirect(url_for('admin_panel'))
        return redirect(url_for('acceso'))

    error = None
    mensaje = None
    solapa_activa = 'comercio'
    cuit_sesion = (session.get('usuario_cuit') or '').strip()

    if request.method == 'POST':
        accion = request.form.get('accion', 'guardar').strip()
        solapa_activa = request.form.get('solapa_activa', 'comercio').strip()

        cuit = (request.form.get('cuit', '') or cuit_sesion).strip()
        razonsocial = request.form.get('razonsocial', '').strip()
        nombrecomercial = request.form.get('nombrecomercial', '').strip()
        direccion = request.form.get('direccion', '').strip()
        direccioncomercial = request.form.get('direccioncomercial', '').strip()
        telefonos = request.form.get('telefonos', '').strip()
        celular = request.form.get('celular', '').strip()
        whatsapp = request.form.get('whatsapp', '').strip()
        mail = request.form.get('mail', '').strip()
        paginaweb = request.form.get('paginaweb', '').strip()
        entrecalle1 = request.form.get('entrecalle1', '').strip()
        entrecalle2 = request.form.get('entrecalle2', '').strip()
        rubro = request.form.get('rubro', 'General').strip()
        subrubro = request.form.get('subrubro', '').strip()
        resumen_oferta = request.form.get('resumen_oferta', '').strip()
        mensaje_ia_wsp = request.form.get('mensaje_ia_wsp', '').strip()
        horario_apertura = request.form.get('horario_apertura', '09:00').strip() or '09:00'
        horario_cierre = request.form.get('horario_cierre', '19:00').strip() or '19:00'
        dias_atencion = request.form.get('dias_atencion', 'Lun a Sáb').strip() or 'Lun a Sáb'

        foto_manual = request.form.get('foto_url', '').strip()
        video_manual = request.form.get('video_url', '').strip()

        fotos_subidas = guardar_multiples_archivos(
            request.files.getlist('foto_archivo'), ALLOWED_IMAGE_EXT, prefijo='comercio_foto'
        )
        videos_subidas = guardar_multiples_archivos(
            request.files.getlist('video_archivo'), ALLOWED_VIDEO_EXT, prefijo='comercio_video'
        )

        pub_titulo = request.form.get('pub_titulo', '').strip()
        pub_subtitulo = request.form.get('pub_subtitulo', '').strip()
        pub_temporada = request.form.get('pub_temporada', '').strip()
        pub_fotos_manual = request.form.get('pub_fotos_url', '').strip()
        pub_videos_manual = request.form.get('pub_videos_url', '').strip()
        pub_fotos_subidas = guardar_multiples_archivos(
            request.files.getlist('pub_fotos_archivo'), ALLOWED_IMAGE_EXT, prefijo='portada_comercio_foto'
        )
        pub_videos_subidas = guardar_multiples_archivos(
            request.files.getlist('pub_videos_archivo'), ALLOWED_VIDEO_EXT, prefijo='portada_comercio_video'
        )

        estado_plan = request.form.get('estado_plan', 'activo').strip().lower()
        vencimiento_plan = request.form.get('vencimiento_plan', '').strip()

        rep_dni = solo_digitos(request.form.get('rep_dni', ''))
        rep_apellidos = request.form.get('rep_apellidos', '').strip()
        rep_nombres = request.form.get('rep_nombres', '').strip()
        rep_direccion = request.form.get('rep_direccion', '').strip()
        rep_telefono = request.form.get('rep_telefono', '').strip()
        rep_mail = request.form.get('rep_mail', '').strip()

        cli_cuit = request.form.get('cli_cuit', '').strip() or cuit or cuit_sesion
        cli_dni = solo_digitos(request.form.get('cli_dni', ''))
        cli_apellidos = request.form.get('cli_apellidos', '').strip()
        cli_nombres = request.form.get('cli_nombres', '').strip()
        cli_telefonos = request.form.get('cli_telefonos', '').strip()
        cli_mail = request.form.get('cli_mail', '').strip()
        cli_clave = request.form.get('cli_clave', '').strip()
        cli_direccion = request.form.get('cli_direccion', '').strip()

        solo_cliente = (solapa_activa == 'cliente' and not cuit)

        conn = get_db_connection()
        try:
            if accion == 'eliminar':
                if solo_cliente:
                    if not cli_dni:
                        error = 'Ingresá el DNI del cliente que querés eliminar.'
                    else:
                        existe_cli = conn.execute(
                            'SELECT apellidos, nombres FROM clientes WHERE dni = ?', (cli_dni,)
                        ).fetchone()
                        if not existe_cli:
                            error = f'No se encontró ningún cliente con el DNI {cli_dni} para eliminar.'
                        else:
                            conn.execute('DELETE FROM clientes WHERE dni = ?', (cli_dni,))
                            conn.commit()
                            mensaje = f"Cliente ({existe_cli['apellidos']}, {existe_cli['nombres']}) eliminado correctamente."
                else:
                    if not cuit:
                        error = 'Ingresá el CUIT del comercio que querés eliminar.'
                    else:
                        existe = conn.execute(
                            'SELECT nombrecomercial FROM comercios WHERE cuit = ?', (cuit,)
                        ).fetchone()
                        if not existe:
                            error = f'No se encontró ningún comercio con el CUIT {cuit} para eliminar.'
                        else:
                            conn.execute('DELETE FROM comercios WHERE cuit = ?', (cuit,))
                            conn.commit()
                            mensaje = f"Registro de {existe['nombrecomercial']} eliminado correctamente."

            elif accion == 'modificar':
                if solo_cliente:
                    error = guardar_o_actualizar_cliente(
                        conn, cli_dni, cli_apellidos, cli_nombres,
                        cli_telefonos, cli_mail, cli_clave, cli_direccion,
                        cuit=cli_cuit, es_modificar=True
                    )
                    if not error:
                        conn.commit()
                        mensaje = f"Cliente {cli_apellidos}, {cli_nombres} modificado correctamente."
                else:
                    if not cuit or not razonsocial or not nombrecomercial:
                        error = 'Completá CUIT, Razón Social y Nombre Comercial para modificar.'
                    elif not rep_dni or not rep_apellidos or not rep_nombres:
                        error = 'Completá DNI, Apellidos y Nombres del Representante para modificar.'
                    else:
                        existe = conn.execute(
                            'SELECT cuit, plan_publicidad, foto_url, video_url FROM comercios WHERE cuit = ?',
                            (cuit,)
                        ).fetchone()
                        if not existe:
                            error = f'El CUIT {cuit} no existe en la base. Usá "Guardar" para crearlo.'
                        else:
                            plan_actual = (existe['plan_publicidad'] or 'standar').strip().lower()
                            foto_url = unir_listas_multimedia(
                                existe['foto_url'] or '', foto_manual, fotos_subidas,
                                conservar_existentes=True
                            )
                            video_url = unir_listas_multimedia(
                                existe['video_url'] or '', video_manual, videos_subidas,
                                conservar_existentes=True
                            )

                            err_cli = guardar_o_actualizar_cliente(
                                conn, cli_dni, cli_apellidos, cli_nombres,
                                cli_telefonos, cli_mail, cli_clave, cli_direccion,
                                cuit=cli_cuit, es_modificar=True
                            )
                            if err_cli:
                                error = err_cli
                            else:
                                conn.execute('''
                                    UPDATE comercios SET
                                        razonsocial = ?,
                                        nombrecomercial = ?,
                                        direccion = ?,
                                        direccioncomercial = ?,
                                        telefonos = ?,
                                        celular = ?,
                                        whatsapp = ?,
                                        mail = ?,
                                        paginaweb = ?,
                                        entrecalle1 = ?,
                                        entrecalle2 = ?,
                                        rubro = ?,
                                        subrubro = ?,
                                        resumen_oferta = ?,
                                        mensaje_ia_wsp = ?,
                                        horario_apertura = ?,
                                        horario_cierre = ?,
                                        dias_atencion = ?,
                                        foto_url = ?,
                                        video_url = ?,
                                        plan_publicidad = ?,
                                        estado_plan = ?,
                                        vencimiento_plan = ?
                                    WHERE cuit = ?
                                ''', (
                                    razonsocial, nombrecomercial, direccion, direccioncomercial,
                                    telefonos, celular, whatsapp, mail, paginaweb,
                                    entrecalle1, entrecalle2, rubro, subrubro,
                                    resumen_oferta, mensaje_ia_wsp,
                                    horario_apertura, horario_cierre, dias_atencion,
                                    foto_url, video_url,
                                    plan_actual, estado_plan, vencimiento_plan, cuit
                                ))

                                rep_existe = conn.execute(
                                    'SELECT id FROM representante WHERE comercio_cuit = ?', (cuit,)
                                ).fetchone()

                                if rep_existe:
                                    conn.execute('''
                                        UPDATE representante SET
                                            dni = ?,
                                            apellidos = ?,
                                            nombres = ?,
                                            direccion = ?,
                                            telefono = ?,
                                            mail = ?
                                        WHERE comercio_cuit = ?
                                    ''', (
                                        rep_dni, rep_apellidos, rep_nombres,
                                        rep_direccion, rep_telefono, rep_mail, cuit
                                    ))
                                else:
                                    conn.execute('''
                                        INSERT INTO representante (
                                            comercio_cuit, dni, apellidos, nombres, direccion, telefono, mail
                                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                                    ''', (
                                        cuit, rep_dni, rep_apellidos, rep_nombres,
                                        rep_direccion, rep_telefono, rep_mail
                                    ))

                                sincronizar_publicidad_comercio(
                                    conn, cuit, plan_actual, nombrecomercial, resumen_oferta,
                                    pub_titulo, pub_subtitulo, pub_temporada,
                                    pub_fotos_manual, pub_videos_manual,
                                    pub_fotos_subidas, pub_videos_subidas
                                )

                                conn.commit()
                                mensaje = f"Registro de {nombrecomercial} modificado correctamente."

            else:  # accion == 'guardar'
                if solo_cliente:
                    error = guardar_o_actualizar_cliente(
                        conn, cli_dni, cli_apellidos, cli_nombres,
                        cli_telefonos, cli_mail, cli_clave, cli_direccion,
                        cuit=cli_cuit, es_modificar=False
                    )
                    if not error:
                        conn.commit()
                        mensaje = f"Cliente {cli_apellidos}, {cli_nombres} guardado correctamente."
                else:
                    if not cuit or not razonsocial or not nombrecomercial:
                        error = 'Por favor completá CUIT, Razón Social y Nombre Comercial en la solapa del Comercio.'
                    elif not rep_dni or not rep_apellidos or not rep_nombres:
                        error = 'Por favor completá DNI, Apellidos y Nombres en la solapa del Representante.'
                    else:
                        existe = conn.execute(
                            'SELECT cuit FROM comercios WHERE cuit = ?', (cuit,)
                        ).fetchone()
                        if existe:
                            error = f'El CUIT {cuit} ya existe y el comercio ya fue registrado. Podés usar "Modificar" o "Eliminar".'
                        else:
                            err_cli = guardar_o_actualizar_cliente(
                                conn, cli_dni, cli_apellidos, cli_nombres,
                                cli_telefonos, cli_mail, cli_clave, cli_direccion,
                                cuit=cli_cuit, es_modificar=False
                            )
                            if err_cli:
                                error = err_cli
                            else:
                                foto_url = unir_listas_multimedia('', foto_manual, fotos_subidas, conservar_existentes=False)
                                video_url = unir_listas_multimedia('', video_manual, videos_subidas, conservar_existentes=False)

                                conn.execute('''
                                    INSERT INTO comercios (
                                        cuit, razonsocial, nombrecomercial, direccion, direccioncomercial,
                                        telefonos, celular, whatsapp, mail, paginaweb,
                                        entrecalle1, entrecalle2, rubro, subrubro,
                                        resumen_oferta, mensaje_ia_wsp,
                                        horario_apertura, horario_cierre, dias_atencion,
                                        foto_url, video_url,
                                        plan_publicidad, estado_plan, vencimiento_plan, activo
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'standar', ?, ?, 1)
                                ''', (
                                    cuit, razonsocial, nombrecomercial, direccion, direccioncomercial,
                                    telefonos, celular, whatsapp, mail, paginaweb,
                                    entrecalle1, entrecalle2, rubro, subrubro,
                                    resumen_oferta, mensaje_ia_wsp,
                                    horario_apertura, horario_cierre, dias_atencion,
                                    foto_url, video_url,
                                    estado_plan, vencimiento_plan
                                ))

                                conn.execute('''
                                    INSERT INTO representante (
                                        comercio_cuit, dni, apellidos, nombres, direccion, telefono, mail
                                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                                ''', (
                                    cuit, rep_dni, rep_apellidos, rep_nombres,
                                    rep_direccion, rep_telefono, rep_mail
                                ))

                                conn.commit()
                                mensaje = f"Registro de {nombrecomercial} guardado correctamente."
        except sqlite3.Error as e:
            conn.rollback()
            error = f'Error en la base de datos: {e}'
        finally:
            if conn:
                conn.close()

    return render_template(
        'registrar.html',
        error=error,
        mensaje=mensaje,
        solapa_activa=solapa_activa,
        cuit_sesion=cuit_sesion,
        usuario_sesion=session.get('usuario_nombre', ''),
        form_data=request.form
    )


@app.route('/turnos')
def turnos():
    cuit = request.args.get('cuit', '').strip()
    dni_verificado = request.args.get('dni', '').strip()
    verificado = request.args.get('verificado', '').strip()
    mensaje_ok = request.args.get('ok', '').strip()
    error_turno = None

    if verificado != '1' or not dni_verificado:
        return redirect(url_for('index'))

    conn = get_db_connection()
    codigo_ok = conn.execute(
        '''
        SELECT id
        FROM codigos_turno
        WHERE cliente_dni = ?
          AND cuit_comercio = ?
          AND verificado = 1
        ORDER BY id DESC LIMIT 1
        ''',
        (dni_verificado, cuit)
    ).fetchone()

    if not codigo_ok:
        conn.close()
        return redirect(url_for('index'))

    cliente_verificado = conn.execute(
        'SELECT * FROM clientes WHERE dni = ? LIMIT 1',
        (dni_verificado,)
    ).fetchone()

    comercios_activos = conn.execute(
        '''
        SELECT cuit, nombrecomercial, rubro, subrubro, resumen_oferta
        FROM comercios
        WHERE activo = 1
        ORDER BY nombrecomercial ASC
        '''
    ).fetchall()

    comercio_actual = None
    citas_comercio = []

    if cuit:
        comercio_actual = conn.execute(
            'SELECT * FROM comercios WHERE cuit = ?', (cuit,)
        ).fetchone()
        if comercio_actual:
            citas_comercio = conn.execute(
                '''
                SELECT *
                FROM citas
                WHERE cuit_comercio = ?
                ORDER BY fecha ASC, hora ASC, id DESC
                ''',
                (cuit,)
            ).fetchall()

    conn.close()

    return render_template(
        'turnos.html',
        comercios_activos=comercios_activos,
        comercio=comercio_actual,
        cliente=cliente_verificado,
        citas=citas_comercio,
        error=error_turno,
        mensaje_ok=mensaje_ok
    )


@app.route('/turnos/agendar', methods=['POST'])
def agendar_turno():
    cuit_comercio = request.form.get('cuit_comercio', '').strip()
    servicio_consulta = request.form.get('servicio_consulta', '').strip()
    cliente_dni = solo_digitos(request.form.get('cliente_dni', ''))
    cliente_nombre = request.form.get('cliente_nombre', '').strip()
    cliente_telefono = request.form.get('cliente_telefono', '').strip()
    fecha = request.form.get('fecha', '').strip()
    hora = request.form.get('hora', '').strip()

    if not cuit_comercio or not cliente_dni or not cliente_nombre or not cliente_telefono or not fecha or not hora:
        return redirect(url_for('turnos', cuit=cuit_comercio, dni=cliente_dni, verificado='1', ok='Completá DNI, nombre, teléfono, fecha y hora.'))

    conn = get_db_connection()
    correo_cliente = ''
    nombre_comercio = ''
    servicio_final = ''
    try:
        comercio = conn.execute(
            'SELECT cuit, nombrecomercial, rubro, subrubro FROM comercios WHERE cuit = ?', (cuit_comercio,)
        ).fetchone()
        if not comercio:
            conn.close()
            return redirect(url_for('index'))

        nombre_comercio = comercio['nombrecomercial'] or cuit_comercio
        servicio_final = servicio_consulta or (comercio['subrubro'] or comercio['rubro'] or 'Consulta general')

        cliente = conn.execute(
            'SELECT id, mail FROM clientes WHERE dni = ?', (cliente_dni,)
        ).fetchone()

        if cliente:
            cliente_id = cliente['id']
            correo_cliente = (cliente['mail'] or '').strip()
            conn.execute(
                '''
                UPDATE clientes
                SET telefonos = COALESCE(NULLIF(?, ''), telefonos),
                    cuit = COALESCE(NULLIF(cuit, ''), ?)
                WHERE id = ?
                ''',
                (cliente_telefono, cuit_comercio, cliente_id)
            )
        else:
            partes = cliente_nombre.split(' ', 1)
            apellidos = partes[0]
            nombres = partes[1] if len(partes) > 1 else ''
            cur = conn.execute(
                '''
                INSERT INTO clientes (cuit, dni, apellidos, nombres, telefonos)
                VALUES (?, ?, ?, ?, ?)
                ''',
                (cuit_comercio, cliente_dni, apellidos, nombres, cliente_telefono)
            )
            cliente_id = cur.lastrowid

        conn.execute(
            '''
            INSERT INTO citas (
                cuit_comercio, rubro, subrubro, servicio_consulta,
                cliente_id, cliente_dni, cliente_nombre, cliente_telefono,
                fecha, hora, estado
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pendiente')
            ''',
            (
                cuit_comercio,
                comercio['rubro'] or '',
                comercio['subrubro'] or '',
                servicio_final,
                cliente_id,
                cliente_dni,
                cliente_nombre,
                cliente_telefono,
                fecha,
                hora
            )
        )
        conn.commit()
    finally:
        conn.close()

    if correo_cliente:
        try:
            enviar_correo_smtp(
                correo_cliente,
                f'Turno registrado en {nombre_comercio}',
                f'Hola {cliente_nombre},\n\n'
                f'Tu turno fue registrado en {nombre_comercio}.\n'
                f'- Servicio / Consulta: {servicio_final}\n'
                f'- Fecha: {fecha}\n'
                f'- Hora: {hora}\n'
                f'- Estado: Pendiente'
            )
        except Exception as exc:
            print(f"[NOXURMARK] Aviso de turno pendiente por SMTP: {exc}")

    return redirect(url_for('turnos', cuit=cuit_comercio, dni=cliente_dni, verificado='1', ok='Turno agendado correctamente.'))


@app.route('/turnos/estado/<int:cita_id>', methods=['POST'])
def cambiar_estado_turno(cita_id):
    nuevo_estado = request.form.get('estado', 'Confirmada').strip()
    if nuevo_estado not in ('Pendiente', 'Confirmada', 'Cancelada'):
        nuevo_estado = 'Pendiente'

    conn = get_db_connection()
    cita = conn.execute(
        '''
        SELECT ci.cuit_comercio, ci.cliente_dni, ci.cliente_nombre, ci.fecha, ci.hora,
               ci.servicio_consulta, co.nombrecomercial, cl.mail AS cliente_mail
        FROM citas ci
        LEFT JOIN comercios co ON co.cuit = ci.cuit_comercio
        LEFT JOIN clientes cl ON cl.dni = ci.cliente_dni
        WHERE ci.id = ?
        ''',
        (cita_id,)
    ).fetchone()
    cuit_ref = cita['cuit_comercio'] if cita else ''
    dni_ref = cita['cliente_dni'] if cita else ''
    if cita:
        conn.execute('UPDATE citas SET estado = ? WHERE id = ?', (nuevo_estado, cita_id))
        conn.commit()
    conn.close()

    if cita and (cita['cliente_mail'] or '').strip():
        try:
            enviar_correo_smtp(
                cita['cliente_mail'].strip(),
                f'Turno {nuevo_estado} - {cita["nombrecomercial"] or cuit_ref}',
                f'Hola {cita["cliente_nombre"]},\n\n'
                f'El estado de tu turno en {cita["nombrecomercial"] or cuit_ref} cambió a: {nuevo_estado}.\n'
                f'- Servicio: {cita["servicio_consulta"]}\n'
                f'- Fecha: {cita["fecha"]}\n'
                f'- Hora: {cita["hora"]}'
            )
        except Exception as exc:
            print(f"[NOXURMARK] Aviso de estado pendiente por SMTP: {exc}")

    return redirect(url_for('turnos', cuit=cuit_ref, dni=dni_ref, verificado='1', ok=f'Estado actualizado a {nuevo_estado}.'))


if __name__ == '__main__':
    app.run(debug=True, port=5005)