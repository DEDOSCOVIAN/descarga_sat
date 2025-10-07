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
