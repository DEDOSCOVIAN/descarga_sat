from passlib.hash import pbkdf2_sha256
from .database import get_connection

def crear_usuario(usuario: str, contrasena: str, plan: str = "BASICO"):
    conn = get_connection()
    cursor = conn.cursor()
    contrasena_hash = pbkdf2_sha256.hash(contrasena)
    try:
        cursor.execute(
            "INSERT INTO usuarios (usuario, contrasena_hash, plan) VALUES (?, ?, ?)",
            (usuario, contrasena_hash, plan)
        )
        conn.commit()
        print(f"✅ Usuario '{usuario}' creado correctamente.")
    except Exception as e:
        print(f"⚠️ Error al crear usuario: {e}")
    finally:
        conn.close()

def validar_login(usuario: str, contrasena: str):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM usuarios WHERE usuario = ?", (usuario,))
    user = cursor.fetchone()
    conn.close()
    if not user:
        return None
    if pbkdf2_sha256.verify(contrasena, user["contrasena_hash"]):
        return dict(user)
    return None
