import sqlite3
from init_db import DB_PATH, crear_base_datos


def asegurar_columnas_oferta(cursor):
    columnas = [col[1] for col in cursor.execute('PRAGMA table_info(comercios)').fetchall()]
    if 'subrubro' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN subrubro TEXT DEFAULT ''")
    if 'paginaweb' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN paginaweb TEXT DEFAULT ''")
    if 'resumen_oferta' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN resumen_oferta TEXT DEFAULT ''")
    if 'mensaje_ia_wsp' not in columnas:
        cursor.execute("ALTER TABLE comercios ADD COLUMN mensaje_ia_wsp TEXT DEFAULT ''")


def cargar_comercios_con_oferta():
    crear_base_datos()

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON;')
    asegurar_columnas_oferta(cursor)

    comercios_completos = [
        (
            '30-71428910-4',
            'C.O.R.P. Odontología Integral S.R.L.',
            'C.O.R.P. Consultorio Odontológico Dr. Roberto Postigo',
            'Manuel Castro 3970, Lanús Oeste',
            'Manuel Castro 3970, Lanús Oeste',
            '+54 11 3065-1669',
            '11-3065-1669',
            '5491130651669',
            'turnos@corp-odontologia.com.ar',
            'https://www.corp-odontologia.com.ar',
            'Del Valle Iberlucea',
            'Salta',
            'Médico',
            'Clínica Dental',
            'Odontología general, estética dental, implantes, ortodoncia y urgencias odontológicas con turnos programados.',
            'Hola! Vi C.O.R.P. Consultorio Odontológico en NoxurMark. Me gustaría recibir información sobre turnos, tratamientos odontológicos y cobertura/aranceles.',
            'premium',
            1
        ),
        (
            '30-71589321-7',
            'Sushi Sun Cocina Oriental S.R.L.',
            'Sushi Sun',
            'Basavilbaso 1872, Lanús Este',
            'Basavilbaso 1872, Lanús Este',
            '11-4444-9518',
            '11-4444-9518',
            '5491144449518',
            'pedidos@sushisunlanus.com.ar',
            'https://www.sushisunlanus.com.ar',
            'Ituzaingó',
            'Sitio de Montevideo',
            'Restaurantes',
            'Sushi',
            'Rolls frescos, tablas combinadas, platos de cocina oriental, promociones y envíos a domicilio / retiro en local.',
            'Hola! Vi Sushi Sun en NoxurMark. ¿Me podrían enviar la carta/promos del día y consultar disponibilidad de delivery o retiro?',
            'destacado',
            1
        ),
        (
            '30-70945128-2',
            'Neumáticos y Servicios Anze S.A.',
            'Gomería - Lubricentro - Llantas Anze',
            'Av. Tte. Gral. Donato Álvarez 5446, Monte Chingolo',
            'Av. Tte. Gral. Donato Álvarez 5446, Monte Chingolo',
            '011 3673-3247',
            '11-3673-3247',
            '5491136733247',
            'info@llantasanze.com.ar',
            'https://www.llantasanze.com.ar',
            'Bueras',
            'General Pinto',
            'Automotor',
            'Gomería',
            'Reparación y venta de cubiertas, alineación y balanceo, reparación de llantas y servicio de lubricentro.',
            'Hola! Vi Gomería - Lubricentro - Llantas Anze en NoxurMark. Necesito consultar por servicios de gomería/lubricentro, disponibilidad y presupuestos.',
            'standar',
            1
        ),
        (
            '30-71620489-9',
            'Axion Fitness y Entrenamiento S.R.L.',
            'Axion Gym',
            'Blvd. de los Italianos 3511, Monte Chingolo',
            'Blvd. de los Italianos 3511, Monte Chingolo',
            '011 6854-8174',
            '11-6854-8174',
            '5491168548174',
            'contacto@axiongym.com.ar',
            'https://www.axiongym.com.ar',
            'General Pinto',
            'Coronel Quintana',
            'Salud',
            'Gimnasio',
            'Musculación, entrenamiento funcional, clases grupales, planes personalizados y seguimiento físico.',
            'Hola! Vi Axion Gym en NoxurMark. ¿Me podrían pasar información sobre abonos, horarios y actividades disponibles?',
            'destacado',
            1
        ),
        (
            '30-71298745-6',
            'Clínica Veterinaria Dra. Casco S.R.L.',
            'Dra. Casco Veterinaria',
            'Av. Gral. Pinto 4977, Monte Chingolo',
            'Av. Gral. Pinto 4977, Monte Chingolo',
            '11 3198-4755',
            '11-3198-4755',
            '5491131984755',
            'consultas@dracascoveterinaria.com.ar',
            'https://www.dracascoveterinaria.com.ar',
            'Blvd. de los Italianos',
            'General Paz',
            'Mascotas',
            'Veterinaria',
            'Atención clínica veterinaria, vacunación, desparasitación, controles preventivos y asesoramiento para mascotas.',
            'Hola! Vi Dra. Casco Veterinaria en NoxurMark. Quisiera consultar por atención veterinaria, horarios y disponibilidad de turnos.',
            'standar',
            1
        )
    ]

    representantes_completos = [
        ('30-71428910-4', '26412890', 'Postigo', 'Roberto', 'Manuel Castro 3970, Lanús Oeste', '11-3065-1669', 'rpostigo@corp-odontologia.com.ar'),
        ('30-71589321-7', '30884125', 'Mendoza', 'Lucas Nahuel', 'Basavilbaso 1872, Lanús Este', '11-4444-9518', 'lmendoza@sushisunlanus.com.ar'),
        ('30-70945128-2', '24998123', 'Anze', 'Gabriel Alejandro', 'Av. Tte. Gral. Donato Álvarez 5446, Monte Chingolo', '11-3673-3247', 'ganze@llantasanze.com.ar'),
        ('30-71620489-9', '32741963', 'Ríos', 'Matías Ezequiel', 'Blvd. de los Italianos 3511, Monte Chingolo', '11-6854-8174', 'mrios@axiongym.com.ar'),
        ('30-71298745-6', '29654321', 'Casco', 'Valeria Fernanda', 'Av. Gral. Pinto 4977, Monte Chingolo', '11-3198-4755', 'vcasco@dracascoveterinaria.com.ar')
    ]

    cursor.executemany('''
        INSERT INTO comercios (
            cuit, razonsocial, nombrecomercial, direccion, direccioncomercial,
            telefonos, celular, whatsapp, mail, paginaweb,
            entrecalle1, entrecalle2, rubro, subrubro, resumen_oferta, mensaje_ia_wsp,
            plan_publicidad, activo
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(cuit) DO UPDATE SET
            razonsocial = excluded.razonsocial,
            nombrecomercial = excluded.nombrecomercial,
            direccion = excluded.direccion,
            direccioncomercial = excluded.direccioncomercial,
            telefonos = excluded.telefonos,
            celular = excluded.celular,
            whatsapp = excluded.whatsapp,
            mail = excluded.mail,
            paginaweb = excluded.paginaweb,
            entrecalle1 = excluded.entrecalle1,
            entrecalle2 = excluded.entrecalle2,
            rubro = excluded.rubro,
            subrubro = excluded.subrubro,
            resumen_oferta = excluded.resumen_oferta,
            mensaje_ia_wsp = excluded.mensaje_ia_wsp,
            plan_publicidad = excluded.plan_publicidad,
            activo = excluded.activo
    ''', comercios_completos)

    for rep in representantes_completos:
        existe_rep = cursor.execute(
            'SELECT id FROM representante WHERE comercio_cuit = ?', (rep[0],)
        ).fetchone()
        if existe_rep:
            cursor.execute('''
                UPDATE representante SET
                    dni = ?, apellidos = ?, nombres = ?, direccion = ?, telefono = ?, mail = ?
                WHERE comercio_cuit = ?
            ''', (rep[1], rep[2], rep[3], rep[4], rep[5], rep[6], rep[0]))
        else:
            cursor.execute('''
                INSERT INTO representante (
                    comercio_cuit, dni, apellidos, nombres, direccion, telefono, mail
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', rep)

    conn.commit()
    conn.close()
    print(f"5 comercios y representantes actualizados con resumen y mensaje WhatsApp en: {DB_PATH}")


if __name__ == '__main__':
    cargar_comercios_con_oferta()