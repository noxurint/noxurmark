import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_RUTA_DB_ENV = os.environ.get('DB_PATH', '').strip()
if _RUTA_DB_ENV:
    DB_PATH = _RUTA_DB_ENV if os.path.isabs(_RUTA_DB_ENV) else os.path.join(BASE_DIR, _RUTA_DB_ENV)
else:
    DB_PATH = os.path.join(BASE_DIR, 'datamark.db')


def crear_base_datos():
    carpeta_db = os.path.dirname(DB_PATH)
    if carpeta_db:
        os.makedirs(carpeta_db, exist_ok=True)

    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON;')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS comercios (
            cuit TEXT PRIMARY KEY,
            razonsocial TEXT NOT NULL,
            nombrecomercial TEXT NOT NULL,
            direccion TEXT,
            direccioncomercial TEXT,
            telefonos TEXT,
            celular TEXT,
            whatsapp TEXT,
            mail TEXT,
            paginaweb TEXT DEFAULT '',
            entrecalle1 TEXT,
            entrecalle2 TEXT,
            rubro TEXT DEFAULT 'General',
            subrubro TEXT DEFAULT '',
            resumen_oferta TEXT DEFAULT '',
            mensaje_ia_wsp TEXT DEFAULT '',
            horario_apertura TEXT DEFAULT '09:00',
            horario_cierre TEXT DEFAULT '19:00',
            dias_atencion TEXT DEFAULT 'Lun a Sáb',
            foto_url TEXT DEFAULT '',
            video_url TEXT DEFAULT '',
            plan_publicidad TEXT DEFAULT 'standar',
            estado_plan TEXT DEFAULT 'activo',
            vencimiento_plan TEXT DEFAULT '',
            visitas INTEGER DEFAULT 0,
            reaccion_me_gusta INTEGER DEFAULT 0,
            reaccion_me_encanta INTEGER DEFAULT 0,
            reaccion_no_me_gusta INTEGER DEFAULT 0,
            recomendado INTEGER DEFAULT 0,
            activo INTEGER DEFAULT 1,
            fecha_alta TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    columnas = [col[1] for col in cursor.execute('PRAGMA table_info(comercios)').fetchall()]
    if 'subrubro' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN subrubro TEXT DEFAULT ''")
    if 'paginaweb' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN paginaweb TEXT DEFAULT ''")
    if 'resumen_oferta' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN resumen_oferta TEXT DEFAULT ''")
    if 'mensaje_ia_wsp' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN mensaje_ia_wsp TEXT DEFAULT ''")
    if 'horario_apertura' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN horario_apertura TEXT DEFAULT '09:00'")
    if 'horario_cierre' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN horario_cierre TEXT DEFAULT '19:00'")
    if 'dias_atencion' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN dias_atencion TEXT DEFAULT 'Lun a Sáb'")
    if 'foto_url' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN foto_url TEXT DEFAULT ''")
    if 'video_url' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN video_url TEXT DEFAULT ''")
    if 'estado_plan' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN estado_plan TEXT DEFAULT 'activo'")
    if 'vencimiento_plan' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN vencimiento_plan TEXT DEFAULT ''")
    if 'visitas' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN visitas INTEGER DEFAULT 0")
    if 'reaccion_me_gusta' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN reaccion_me_gusta INTEGER DEFAULT 0")
    if 'reaccion_me_encanta' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN reaccion_me_encanta INTEGER DEFAULT 0")
    if 'reaccion_no_me_gusta' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN reaccion_no_me_gusta INTEGER DEFAULT 0")
    if 'recomendado' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN recomendado INTEGER DEFAULT 0")

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS representante (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            comercio_cuit TEXT NOT NULL,
            dni TEXT NOT NULL,
            apellidos TEXT NOT NULL,
            nombres TEXT NOT NULL,
            direccion TEXT,
            telefono TEXT,
            mail TEXT,
            FOREIGN KEY (comercio_cuit) REFERENCES comercios(cuit) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clientes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cuit TEXT DEFAULT '',
            dni TEXT UNIQUE NOT NULL,
            apellidos TEXT NOT NULL,
            nombres TEXT NOT NULL,
            telefonos TEXT,
            mail TEXT,
            clave TEXT,
            direccion TEXT,
            FOREIGN KEY (cuit) REFERENCES comercios(cuit) ON DELETE SET NULL
        )
    ''')

    cols_clientes = [col[1] for col in cursor.execute('PRAGMA table_info(clientes)').fetchall()]
    if 'cuit' not in cols_clientes:
        cursor.execute("ALTER TABLE clientes ADD COLUMN cuit TEXT DEFAULT ''")
        if 'cuit_comercio' in cols_clientes:
            cursor.execute(
                "UPDATE clientes SET cuit = COALESCE(cuit_comercio, '') WHERE cuit = '' OR cuit IS NULL"
            )

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS citas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cuit_comercio TEXT NOT NULL,
            rubro TEXT DEFAULT '',
            subrubro TEXT DEFAULT '',
            servicio_consulta TEXT DEFAULT '',
            cliente_id INTEGER,
            cliente_dni TEXT NOT NULL,
            cliente_nombre TEXT NOT NULL,
            cliente_telefono TEXT NOT NULL,
            fecha TEXT NOT NULL,
            hora TEXT NOT NULL,
            estado TEXT DEFAULT 'Pendiente',
            fecha_creacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (cuit_comercio) REFERENCES comercios(cuit) ON DELETE CASCADE,
            FOREIGN KEY (cliente_id) REFERENCES clientes(id) ON DELETE SET NULL,
            FOREIGN KEY (cliente_dni) REFERENCES clientes(dni) ON DELETE SET NULL
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS codigos_turno (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id INTEGER NOT NULL,
            cliente_dni TEXT NOT NULL,
            cuit_comercio TEXT NOT NULL,
            codigo TEXT NOT NULL,
            verificado INTEGER DEFAULT 0,
            expira_en TIMESTAMP DEFAULT (DATETIME('now', '+10 minutes')),
            FOREIGN KEY (cliente_id) REFERENCES clientes(id) ON DELETE CASCADE,
            FOREIGN KEY (cuit_comercio) REFERENCES comercios(cuit) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS usuarios_comercio (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cuit TEXT UNIQUE NOT NULL,
            usuario TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            fecha_creacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS mensajes_comercio (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cuit_comercio TEXT NOT NULL,
            remitente_nombre TEXT NOT NULL,
            remitente_contacto TEXT NOT NULL,
            mensaje TEXT NOT NULL,
            canal TEXT DEFAULT 'Web/Correo',
            fecha_envio TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (cuit_comercio) REFERENCES comercios(cuit) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reacciones_comercio (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cuit_comercio TEXT NOT NULL,
            cliente_dni TEXT NOT NULL,
            tipo_reaccion TEXT NOT NULL,
            es_cliente_verificado INTEGER DEFAULT 0,
            fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(cuit_comercio, cliente_dni),
            FOREIGN KEY (cuit_comercio) REFERENCES comercios(cuit) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS publicidades_portada (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cuit_comercio TEXT DEFAULT '',
            temporada TEXT DEFAULT 'Navidad',
            titulo TEXT NOT NULL,
            subtitulo TEXT DEFAULT '',
            imagen_url TEXT DEFAULT '',
            video_url TEXT DEFAULT '',
            enlace_url TEXT DEFAULT '/comercios',
            orden INTEGER DEFAULT 1,
            activa INTEGER DEFAULT 1
        )
    ''')

    cols_pub = [col[1] for col in cursor.execute('PRAGMA table_info(publicidades_portada)').fetchall()]
    if 'video_url' not in cols_pub:
        cursor.execute("ALTER TABLE publicidades_portada ADD COLUMN video_url TEXT DEFAULT ''")

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS usuarios_publicos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dni TEXT NOT NULL UNIQUE,
            nombre TEXT NOT NULL,
            apellido TEXT NOT NULL,
            mail TEXT NOT NULL UNIQUE,
            telefono TEXT DEFAULT '',
            password_hash TEXT NOT NULL,
            activo INTEGER DEFAULT 1,
            fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reacciones_publicidad (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            publicidad_id INTEGER NOT NULL,
            usuario_id INTEGER NOT NULL,
            tipo_reaccion TEXT NOT NULL,
            fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(publicidad_id, usuario_id),
            FOREIGN KEY (publicidad_id) REFERENCES publicidades_portada(id) ON DELETE CASCADE,
            FOREIGN KEY (usuario_id) REFERENCES usuarios_publicos(id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS comentarios_publicidad (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            publicidad_id INTEGER NOT NULL,
            cuit_comercio TEXT DEFAULT '',
            usuario_id INTEGER NOT NULL,
            autor_nombre TEXT NOT NULL,
            autor_dni TEXT DEFAULT '',
            es_verificado INTEGER DEFAULT 0,
            comentario TEXT NOT NULL,
            visible INTEGER DEFAULT 1,
            fecha_creacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (publicidad_id) REFERENCES publicidades_portada(id) ON DELETE CASCADE,
            FOREIGN KEY (usuario_id) REFERENCES usuarios_publicos(id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pagos_publicidad (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cuit_comercio TEXT NOT NULL,
            plan_solicitado TEXT NOT NULL,
            monto TEXT NOT NULL,
            moneda TEXT DEFAULT 'USD',
            paypal_order_id TEXT NOT NULL UNIQUE,
            payer_email TEXT DEFAULT '',
            estado_pago TEXT DEFAULT 'COMPLETED',
            fecha_pago TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (cuit_comercio) REFERENCES comercios(cuit) ON DELETE CASCADE
        )
    ''')

    cursor.execute('CREATE INDEX IF NOT EXISTS idx_pagos_cuit ON pagos_publicidad(cuit_comercio)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_rep_cuit ON representante(comercio_cuit)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_citas_cuit ON citas(cuit_comercio)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_citas_dni ON citas(cliente_dni)')

    # Trazabilidad anti-plagio y auditoría de archivos multimedia subidos
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS auditoria_archivos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            archivo_guardado TEXT NOT NULL UNIQUE,
            tipo_media TEXT NOT NULL,
            sha256_hash TEXT NOT NULL,
            autor_sesion TEXT DEFAULT '',
            tamano_bytes INTEGER DEFAULT 0,
            fecha_subida TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('SELECT COUNT(*) FROM publicidades_portada')
    if cursor.fetchone()[0] == 0:
        cursor.executemany('''
            INSERT INTO publicidades_portada (
                cuit_comercio, temporada, titulo, subtitulo, imagen_url, video_url, enlace_url, orden, activa
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
        ''', [
            (
                '', 'Navidad',
                '🎄 Especial Navidad en NoxurMark',
                'Encontrá regalos, estética, gastronomía y servicios cerca tuyo para estas fiestas.',
                'https://images.unsplash.com/photo-1512389142860-9c449e58a543?auto=format&fit=crop&w=900&q=75',
                '',
                '/comercios',
                1
            ),
            (
                '', 'Navidad',
                '✨ Reservá tus Turnos antes de las Fiestas',
                'Odontología, peluquería, estética y atención médica con turno online verificado.',
                'https://images.unsplash.com/photo-1543589077-47d81606c1bf?auto=format&fit=crop&w=900&q=75',
                '',
                '/comercios?rubro=Belleza y Cuidado Personal',
                2
            ),
            (
                '', 'Navidad',
                '🎁 Sumá tu Comercio y Destacá tus Ofertas Navideñas',
                'Publicá fotos, videos y promociones de temporada directamente en el mapa.',
                'https://images.unsplash.com/photo-1513885535751-8b9238bd345a?auto=format&fit=crop&w=900&q=75',
                '',
                '/acceso',
                3
            )
        ])

    cursor.execute('SELECT COUNT(*) FROM comercios')
    if cursor.fetchone()[0] == 0:
        comercios_ejemplo = [
            (
                '30-71234567-9',
                'Salud del Sur S.R.L.',
                'Centro Médico y Odontología Sur',
                'Av. Hipólito Yrigoyen 4520',
                'Av. Hipólito Yrigoyen 4520, Lanús',
                '11-4240-1122',
                '11-5566-7788',
                '5491142401122',
                'contacto@centromedicosur.com',
                'https://centromedicosur.com',
                'Sitio de Montevideo',
                'Cnel. Lynch',
                'Médico',
                'Odontólogo',
                'Atención médica integral, odontología general, estética dental y turnos programados.',
                'Hola! Vi Centro Médico y Odontología Sur en NoxurMark. Me gustaría consultar por turnos y especialidades disponibles.',
                '08:30', '20:00', 'Lun a Sáb', '', '',
                'premium',
                'activo',
                '',
                0, 0, 0, 0, 0,
                1
            ),
            (
                '30-71555888-4',
                'Lic. Mariana Pellegrini',
                'Espacio Psi & Bienestar',
                '9 de Julio 410',
                '9 de Julio 410, Monte Chingolo',
                '11-4220-8811',
                '11-6011-2233',
                '5491160112233',
                'consultas@espaciopsi.com.ar',
                '',
                'Bueras',
                'General Pinto',
                'Médico',
                'Psicólogo',
                'Terapia psicológica individual, orientación y acompañamiento en salud mental.',
                'Hola! Vi Espacio Psi & Bienestar en NoxurMark. Quisiera consultar disponibilidad de turnos y modalidades de atención.',
                '09:00', '19:00', 'Lun a Vie', '', '',
                'destacado',
                'activo',
                '',
                0, 0, 0, 0, 0,
                1
            ),
            (
                '30-70888999-5',
                'Librería y Copias del Sur S.R.L.',
                'Librería & Gráfica del Sur',
                'Av. Roca 1450',
                'Av. Roca 1450, Monte Chingolo',
                '11-4220-7788',
                '11-5511-2233',
                '5491155112233',
                'ventas@libreriadelsur.com.ar',
                '',
                'General Pinto',
                'Sitio de Montevideo',
                'Comercios y Tiendas',
                'Librería',
                'Artículos de librería, útiles escolares, impresiones, fotocopias y gráfica comercial.',
                'Hola! Vi Librería & Gráfica del Sur en NoxurMark. ¿Me podrían pasar información sobre productos, impresiones o presupuestos?',
                '09:00', '18:30', 'Lun a Sáb', '', '',
                'standar',
                'activo',
                '',
                0, 0, 0, 0, 0,
                1
            )
        ]

        cursor.executemany('''
            INSERT INTO comercios (
                cuit, razonsocial, nombrecomercial, direccion, direccioncomercial,
                telefonos, celular, whatsapp, mail, paginaweb, entrecalle1, entrecalle2,
                rubro, subrubro, resumen_oferta, mensaje_ia_wsp,
                horario_apertura, horario_cierre, dias_atencion, foto_url, video_url,
                plan_publicidad, estado_plan, vencimiento_plan,
                visitas, reaccion_me_gusta, reaccion_me_encanta, reaccion_no_me_gusta, recomendado,
                activo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', comercios_ejemplo)

        representantes_ejemplo = [
            ('30-71234567-9', '28456789', 'Gómez', 'Martín Eduardo', 'Salta 320, Lanús', '11-4455-6677', 'mgomez@centromedicosur.com'),
            ('30-71555888-4', '33112233', 'Pellegrini', 'Mariana Soledad', 'Salta 190, Monte Chingolo', '11-4455-1122', 'mpellegrini@espaciopsi.com.ar'),
            ('30-70888999-5', '30445566', 'Álvarez', 'Diego Hernán', 'Roca 1450, Monte Chingolo', '11-4220-7788', 'dalvarez@libreriadelsur.com.ar')
        ]

        cursor.executemany('''
            INSERT INTO representante (
                comercio_cuit, dni, apellidos, nombres, direccion, telefono, mail
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', representantes_ejemplo)

    conn.commit()
    conn.close()
    print(f"Base de datos lista en: {DB_PATH}")


if __name__ == '__main__':
    crear_base_datos()