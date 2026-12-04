import os
import sqlite3
from init_db import DB_PATH, crear_base_datos


def cargar_comercios_iniciales():
    # Asegura que la base y las tablas existan antes de insertar
    crear_base_datos()

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('PRAGMA foreign_keys = ON;')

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
        INSERT OR IGNORE INTO comercios (
            cuit, razonsocial, nombrecomercial, direccion, direccioncomercial,
            telefonos, celular, whatsapp, mail, paginaweb,
            entrecalle1, entrecalle2, rubro, subrubro, plan_publicidad, activo
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', comercios_completos)

    cursor.executemany('''
        INSERT OR IGNORE INTO representante (
            comercio_cuit, dni, apellidos, nombres, direccion, telefono, mail
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', representantes_completos)

    conn.commit()
    conn.close()
    print(f"Datos cargados correctamente en: {DB_PATH}")


if __name__ == '__main__':
    cargar_comercios_iniciales()