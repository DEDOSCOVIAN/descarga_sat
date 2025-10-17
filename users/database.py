import sqlite3
import os

DB_PATH = os.path.join(os.getcwd(), "usuarios.db")

def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT UNIQUE NOT NULL,
            contrasena_hash TEXT NOT NULL,
            dispositivo_id TEXT,
            plan TEXT DEFAULT 'BASICO',
            activo INTEGER DEFAULT 1
        )
    """)
    conn.commit()
    conn.close()

# -------------------------------------------------------------
# Módulo de DESCARGAS
# -------------------------------------------------------------

def init_descargas_db():
    """Crea la tabla 'descargas' si no existe."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS descargas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT NOT NULL,
            tipo TEXT,
            mes_ini TEXT,
            mes_fin TEXT,
            fecha_descarga TEXT,
            archivo_zip TEXT
        )
    """)
    conn.commit()
    conn.close()


def registrar_descarga(usuario: str, tipo: str, mes_ini: str, mes_fin: str, archivo_zip: str, fecha_descarga: str):
    """Inserta un registro de descarga en la base."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO descargas (usuario, tipo, mes_ini, mes_fin, fecha_descarga, archivo_zip)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (usuario, tipo, mes_ini, mes_fin, fecha_descarga, archivo_zip))
    conn.commit()
    conn.close()


def obtener_descargas(usuario: str):
    """Obtiene todas las descargas de un usuario."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, tipo, mes_ini, mes_fin, fecha_descarga, archivo_zip
        FROM descargas
        WHERE usuario = ?
        ORDER BY fecha_descarga DESC
    """, (usuario,))
    descargas = cursor.fetchall()
    conn.close()
    return descargas
