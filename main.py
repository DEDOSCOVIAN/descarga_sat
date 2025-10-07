# main.py
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import uuid, time, os, glob

from users.database import init_db
from users.models import crear_usuario

init_db()

app = FastAPI()
templates = Jinja2Templates(directory="templates")

DRIVERS = {}
SAT_LOGIN = "https://portalcfdi.facturaelectronica.sat.gob.mx/"
DOWNLOAD_DIR = os.path.join(os.getcwd(), "descargas_sat")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)


def start_driver():
    options = Options()
    # === MODO INVISIBLE ===
    options.add_argument("--headless=new")  # navegador oculto (nuevo modo estable de Chrome)
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--disable-gpu")

    # === CONFIGURACIÓN NORMAL ===
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--no-sandbox")
    options.add_argument("--ignore-certificate-errors")

    # === CONFIGURACIÓN DE DESCARGAS ===
    prefs = {
        "download.default_directory": DOWNLOAD_DIR,
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "safebrowsing.enabled": True
    }
    options.add_experimental_option("prefs", prefs)

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    driver.set_window_size(1200, 900)
    return driver


# === Página principal (formulario RFC + CIEC) ===
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


from users.models import validar_login
from fastapi import Request, Form
from fastapi.responses import RedirectResponse

# === Página de login de usuario ===
@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("login_usuario.html", {"request": request})

# === Validar credenciales con control de dispositivo ===
@app.post("/login_usuario", response_class=HTMLResponse)
def login_usuario(request: Request, usuario: str = Form(...), contrasena: str = Form(...)):
    from users.database import get_connection
    import uuid

    user = validar_login(usuario, contrasena)
    if not user:
        return templates.TemplateResponse(
            "login_usuario.html",
            {"request": request, "error": "Usuario o contraseña incorrectos."}
        )

    # === 1️⃣ Verificar si el usuario ya tiene un dispositivo registrado ===
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT dispositivo_id FROM usuarios WHERE id = ?", (user["id"],))
    result = cursor.fetchone()
    conn.close()

    # Leer cookie del navegador
    device_cookie = request.cookies.get("device_id")

    # === 2️⃣ Si el usuario no tiene registrado dispositivo, guardamos este ===
    if not result["dispositivo_id"]:
        if not device_cookie:
            device_cookie = str(uuid.uuid4())  # generar ID único del equipo
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE usuarios SET dispositivo_id = ? WHERE id = ?", (device_cookie, user["id"]))
        conn.commit()
        conn.close()
        print(f"✅ Dispositivo registrado para {usuario}: {device_cookie}")

    # === 3️⃣ Si sí tiene dispositivo, verificar coincidencia ===
    else:
        registrado = result["dispositivo_id"]
        if not device_cookie:
            return templates.TemplateResponse(
                "login_usuario.html",
                {"request": request, "error": "⚠️ Este equipo no está autorizado para acceder a esta cuenta."}
            )
        if registrado != device_cookie:
            return templates.TemplateResponse(
                "login_usuario.html",
                {"request": request, "error": "🚫 Dispositivo no autorizado. Contacta al administrador."}
            )

    # === 4️⃣ Login exitoso → guardar cookies ===
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(key="usuario", value=user["usuario"], httponly=True)
    response.set_cookie(key="device_id", value=device_cookie, httponly=True)
    return response

from users.database import get_connection
from users.models import crear_usuario
from fastapi import Request, Form
from fastapi.responses import RedirectResponse

# === Panel de administración ===
@app.get("/admin/usuarios", response_class=HTMLResponse)
def ver_usuarios(request: Request):
    usuario = request.cookies.get("usuario")
    if not usuario:
        return RedirectResponse(url="/login")

    # Validar si el usuario es admin
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT plan FROM usuarios WHERE usuario = ?", (usuario,))
    user = cursor.fetchone()
    conn.close()

    if not user or user["plan"] != "ADMIN":
        return HTMLResponse("<h3>🚫 Acceso denegado. Solo administradores.</h3>", status_code=403)

    # Obtener lista de usuarios
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, usuario, plan, activo, dispositivo_id FROM usuarios")
    usuarios = cursor.fetchall()
    conn.close()

    return templates.TemplateResponse("admin_usuarios.html", {"request": request, "usuarios": usuarios})


# === Crear nuevo usuario desde panel ===
@app.post("/admin/crear_usuario")
def admin_crear_usuario(usuario: str = Form(...), contrasena: str = Form(...), plan: str = Form(...)):
    crear_usuario(usuario, contrasena, plan)
    return RedirectResponse(url="/admin/usuarios", status_code=303)


# === Eliminar usuario ===
@app.post("/admin/eliminar_usuario")
def admin_eliminar_usuario(id: int = Form(...)):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM usuarios WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin/usuarios", status_code=303)

@app.post("/admin/limpiar_dispositivo")
def admin_limpiar_dispositivo(id: int = Form(...)):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE usuarios SET dispositivo_id = NULL WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin/usuarios", status_code=303)

from passlib.hash import pbkdf2_sha256

@app.post("/admin/editar_usuario")
def admin_editar_usuario(id: int = Form(...), plan: str = Form(...), nueva_contrasena: str = Form("")):
    conn = get_connection()
    cursor = conn.cursor()

    if nueva_contrasena.strip():
        contrasena_hash = pbkdf2_sha256.hash(nueva_contrasena)
        cursor.execute("UPDATE usuarios SET plan = ?, contrasena_hash = ? WHERE id = ?", (plan, contrasena_hash, id))
    else:
        cursor.execute("UPDATE usuarios SET plan = ? WHERE id = ?", (plan, id))

    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin/usuarios", status_code=303)

# === Paso 1: iniciar sesión y mostrar CAPTCHA ===
@app.post("/start_session", response_class=HTMLResponse)
def start_session(request: Request, rfc: str = Form(...), ciec: str = Form(...)):
    session_id = str(uuid.uuid4())
    driver = start_driver()
    wait = WebDriverWait(driver, 20)
    driver.get(SAT_LOGIN)

    try:
        rfc_input = wait.until(EC.presence_of_element_located((By.ID, "rfc")))
        pass_input = driver.find_element(By.ID, "password")
        rfc_input.send_keys(rfc)
        pass_input.send_keys(ciec)
        print("✅ RFC y contraseña escritos correctamente.")
    except Exception as e:
        driver.quit()
        return HTMLResponse(f"<h3>No se pudo llenar el login del SAT: {e}</h3>", status_code=500)

    # Capturamos el captcha directamente
    try:
        captcha_div = wait.until(EC.presence_of_element_located((By.ID, "divCaptcha")))
        img_tag = captcha_div.find_element(By.TAG_NAME, "img")
        src_attr = img_tag.get_attribute("src")

        if src_attr and src_attr.startswith("data:image"):
            captcha_b64 = src_attr.split(",")[1]
            print("✅ CAPTCHA encontrado y extraído.")
        else:
            raise Exception("El atributo 'src' no contiene base64.")
    except Exception as e:
        driver.quit()
        return HTMLResponse(f"<h3>No se pudo capturar el CAPTCHA: {e}</h3>", status_code=500)

    # Guardamos driver en memoria asociado a la sesión
    DRIVERS[session_id] = {"driver": driver, "created": time.time(), "wait": wait}
    return templates.TemplateResponse("captcha.html", {"request": request, "captcha_b64": captcha_b64, "session_id": session_id, "rfc": rfc})


# === Función: descargar CFDIs en sesión autenticada ===
def descargar_cfdis_autenticado(driver, wait, fecha_ini: str, fecha_fin: str, timeout_secs: int = 60):
    """
    Usa el driver autenticado para:
    - ir a ConsultaEmisor.aspx
    - activar filtro por fechas
    - llenar fechas
    - buscar, seleccionar, descargar
    - ir a ConsultaDescargaMasiva.aspx y descargar el primer paquete
    Devuelve la ruta del zip descargado o None si no se encontró.
    """
    start_time = time.time()
    # snapshot inicial de zip existentes
    existing_zips = set(glob.glob(os.path.join(DOWNLOAD_DIR, "*.zip")))

    try:
        url_emitidas = "https://portalcfdi.facturaelectronica.sat.gob.mx/ConsultaEmisor.aspx"
        driver.get(url_emitidas)
        time.sleep(3)

        # Activar filtro por fechas y desbloquear inputs
        try:
            driver.execute_script("document.getElementById('ctl00_MainContent_RdoFechas').click();")
            driver.execute_script("document.getElementById('ctl00_MainContent_CldFechaInicial2_Calendario_text').removeAttribute('disabled');")
            driver.execute_script("document.getElementById('ctl00_MainContent_CldFechaFinal2_Calendario_text').removeAttribute('disabled');")
        except Exception as e:
            print("⚠️ No se pudo activar/desbloquear campos de fecha:", e)

        # Llenar fechas
        try:
            fecha_ini_input = wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_CldFechaInicial2_Calendario_text")))
            fecha_fin_input = driver.find_element(By.ID, "ctl00_MainContent_CldFechaFinal2_Calendario_text")
            fecha_ini_input.clear(); fecha_ini_input.send_keys(fecha_ini)
            fecha_fin_input.clear(); fecha_fin_input.send_keys(fecha_fin)
            print(f"🗓️ Fechas establecidas: {fecha_ini} - {fecha_fin}")
        except Exception as e:
            print("⚠️ No se pudieron escribir las fechas:", e)

        # Click Buscar
        try:
            btn_buscar = driver.find_element(By.ID, "ctl00_MainContent_BtnBusqueda")
            driver.execute_script("arguments[0].click();", btn_buscar)
            print("🔍 Buscando CFDIs...")
            time.sleep(6)
        except Exception as e:
            print("⚠️ No se pudo hacer clic en Buscar:", e)

        # Seleccionar todos y descargar (si existen resultados)
        try:
            checkbox_todos = wait.until(EC.presence_of_element_located((By.ID, "seleccionador")))
            driver.execute_script("arguments[0].click();", checkbox_todos)
            time.sleep(1)
            btn_descargar = wait.until(EC.element_to_be_clickable((By.ID, "ctl00_MainContent_BtnDescargar")))
            driver.execute_script("arguments[0].click();", btn_descargar)
            print("⬇️ Click en 'Descargar seleccionados' ejecutado.")
            time.sleep(4)
        except Exception as e:
            print("⚠️ No se pudo seleccionar/descargar desde emitidas:", e)

        # Ir a Descarga Masiva y descargar primer paquete
        try:
            driver.get("https://portalcfdi.facturaelectronica.sat.gob.mx/ConsultaDescargaMasiva.aspx")
            wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_GridViewReporte")))
            # intentar clicar el primer BtnDescarga
            primer_xpath = "(//span[@id='BtnDescarga'])[1]"
            try:
                primer_descarga = wait.until(EC.element_to_be_clickable((By.XPATH, primer_xpath)))
                driver.execute_script("arguments[0].click();", primer_descarga)
                print("🎁 Click en primer paquete de descarga.")
            except Exception as e:
                print("⚠️ No se pudo clicar el primer paquete:", e)
        except Exception as e:
            print("⚠️ Error al abrir Descarga Masiva:", e)

        # Esperar la aparición de un nuevo ZIP en la carpeta de descargas
        deadline = time.time() + timeout_secs
        while time.time() < deadline:
            zips = set(glob.glob(os.path.join(DOWNLOAD_DIR, "*.zip")))
            new = zips - existing_zips
            if new:
                latest = max(new, key=os.path.getctime)
                print("✅ Nuevo ZIP detectado:", latest)
                return latest
            time.sleep(1)
        print("⚠️ No se detectó nuevo ZIP dentro del tiempo límite.")
        return None

    except Exception as e:
        print("❌ Error en descargar_cfdis_autenticado:", e)
        return None


# === Paso 2: validar el captcha y continuar con descarga ===
@app.post("/submit_captcha", response_class=HTMLResponse)
def submit_captcha(request: Request, session_id: str = Form(...), captcha_text: str = Form(...),
                   fecha_ini: str = Form(None), fecha_fin: str = Form(None)):
    """
    captcha_text: texto escrito por el usuario
    fecha_ini / fecha_fin: opcionales (formulario puede enviarlas); si son None usamos valores por defecto
    """
    info = DRIVERS.get(session_id)
    if not info:
        return HTMLResponse("<h3>Sesión no encontrada o expirada.</h3>", status_code=400)

    driver = info["driver"]
    wait = info.get("wait") or WebDriverWait(driver, 10)

    try:
        captcha_input = wait.until(EC.presence_of_element_located((By.ID, "userCaptcha")))
        captcha_input.clear()
        captcha_input.send_keys(captcha_text)
        # intentar click en botón Submit si existe con id 'submit'
        try:
            btn = driver.find_element(By.ID, "submit")
            driver.execute_script("arguments[0].click();", btn)
        except Exception:
            # fallback: enviar ENTER desde el input
            captcha_input.send_keys("\n")
        print("🚀 CAPTCHA enviado al SAT.")
        time.sleep(4)

        # comprobar si estamos fuera de la página de login (heurística)
        current_url = driver.current_url.lower()
        still_in_login = ("login" in current_url) or driver.find_elements(By.ID, "rfc")
        if still_in_login:
            return HTMLResponse(f"<h3 style='text-align:center;margin-top:40px;'>❌ CAPTCHA incorrecto o fallo de inicio de sesión.</h3>")
        else:
            # login correcto --> procedemos a descargar
            # fechas: si no las pasaron, usar defaults (puedes cambiarlas desde el formulario captcha si quieres)
            if not fecha_ini:
                fecha_ini = "01/09/2025"
            if not fecha_fin:
                fecha_fin = "30/09/2025"

            # ejecuta la descarga usando el mismo driver autenticado
            zip_path = descargar_cfdis_autenticado(driver, wait, fecha_ini, fecha_fin, timeout_secs=90)

        # login correcto --> procedemos a descargar
        if not fecha_ini:
            fecha_ini = "01/09/2025"
        if not fecha_fin:
            fecha_fin = "30/09/2025"

        # ejecuta la descarga usando el mismo driver autenticado
        zip_path = descargar_cfdis_autenticado(driver, wait, fecha_ini, fecha_fin, timeout_secs=90)

        # === Si se descargó un ZIP, procesarlo automáticamente a Excel ===
        excel_path = None
        if zip_path:
            excel_path = procesar_zip_a_excel(zip_path)

        if zip_path:
            fname = os.path.basename(zip_path)
            if excel_path:
                msg = f"✅ Login, descarga y conversión a Excel completados.<br>Archivo ZIP: {fname}<br>Excel generado: resumen_cfdis.xlsx"
            else:
                msg = f"✅ Login y descarga completados. Archivo: {fname} (no se generó Excel)."
        else:
            msg = f"✅ Login correcto pero no se detectó ZIP en {DOWNLOAD_DIR}."

        # devolvemos un HTML con resultado + link para limpiar sesión
        html = f"""
        <html>
          <body style="font-family:Arial; text-align:center; margin-top:30px;">
            <h3>{msg}</h3>
            <p><a href="/cleanup/{session_id}">Cerrar sesión y cerrar navegador</a></p>
            <p>Carpeta de descargas: <code>{DOWNLOAD_DIR}</code></p>
          </body>
        </html>
        """
        return HTMLResponse(content=html)

    except Exception as e:
        return HTMLResponse(f"<h3>Error al enviar CAPTCHA o en la descarga: {e}</h3>", status_code=500)


# === Limpieza: cerrar navegador de la sesión ===
@app.get("/cleanup/{session_id}")
def cleanup(session_id: str):
    info = DRIVERS.pop(session_id, None)
    if info and info.get("driver"):
        try:
            info["driver"].quit()
        except:
            pass
    return {"ok": True, "message": "Sesión cerrada correctamente."}

import zipfile
import xml.etree.ElementTree as ET
import pandas as pd

def procesar_zip_a_excel(zip_path: str):
    """
    Extrae todos los XML del ZIP, lee los CFDI y genera un Excel resumen.
    Devuelve la ruta del Excel generado.
    """
    if not zip_path or not os.path.exists(zip_path):
        print("❌ No se encontró el archivo ZIP especificado.")
        return None

    extract_dir = os.path.join(os.path.dirname(zip_path), "xmls_extraidos")
    os.makedirs(extract_dir, exist_ok=True)

    print("📦 Extrayendo XMLs del ZIP...")
    with zipfile.ZipFile(zip_path, "r") as zip_ref:
        zip_ref.extractall(extract_dir)

    print(f"✅ Archivos extraídos en: {extract_dir}")

    rows = []
    for root_dir, _, files in os.walk(extract_dir):
        for file in files:
            if not file.lower().endswith(".xml"):
                continue

            xml_path = os.path.join(root_dir, file)
            try:
                tree = ET.parse(xml_path)
                root = tree.getroot()

                # Namespace dinámico
                ns = {"cfdi": root.tag.split("}")[0].strip("{")}
                comp = root.attrib

                # Datos generales
                version = comp.get("Version", "")
                fecha = comp.get("Fecha", "")
                subtotal = comp.get("SubTotal", "")
                total = comp.get("Total", "")
                tipo = comp.get("TipoDeComprobante", "")
                metodo = comp.get("MetodoPago", "")
                forma = comp.get("FormaPago", "")

                # Emisor y Receptor
                emisor = root.find("cfdi:Emisor", ns)
                receptor = root.find("cfdi:Receptor", ns)
                rfc_emisor = emisor.attrib.get("Rfc", "") if emisor is not None else ""
                nombre_emisor = emisor.attrib.get("Nombre", "") if emisor is not None else ""
                rfc_receptor = receptor.attrib.get("Rfc", "") if receptor is not None else ""
                nombre_receptor = receptor.attrib.get("Nombre", "") if receptor is not None else ""

                # Complemento de pago
                complemento = root.find("cfdi:Complemento", ns)
                es_pago = False
                if complemento is not None:
                    for child in complemento:
                        if "Pago" in child.tag or "Pagos" in child.tag:
                            es_pago = True
                            break

                rows.append({
                    "Archivo": file,
                    "Versión": version,
                    "Fecha": fecha,
                    "RFC Emisor": rfc_emisor,
                    "Nombre Emisor": nombre_emisor,
                    "RFC Receptor": rfc_receptor,
                    "Nombre Receptor": nombre_receptor,
                    "Tipo CFDI": tipo,
                    "Método Pago": metodo,
                    "Forma Pago": forma,
                    "Subtotal": subtotal,
                    "Total": total,
                    "¿Complemento de Pago?": "Sí" if es_pago else "No"
                })

            except Exception as e:
                print(f"⚠️ Error al leer {file}: {e}")

    if not rows:
        print("❌ No se encontraron CFDIs válidos.")
        return None

    df = pd.DataFrame(rows)
    output_excel = os.path.join(os.path.dirname(zip_path), "resumen_cfdis.xlsx")
    df.to_excel(output_excel, index=False)
    print(f"✅ Excel generado: {output_excel}")
    return output_excel
