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
from sat_scrapper import descargar_cfdis


from users.database import init_db
from users.models import crear_usuario

init_db()

from users.database import init_descargas_db
init_descargas_db()

# === Crear la app ===
app = FastAPI()
templates = Jinja2Templates(directory="templates")

from fastapi.staticfiles import StaticFiles
import os

if not os.path.exists("descargas_sat"):
    os.makedirs("descargas_sat")

app.mount("/descargas_sat", StaticFiles(directory="descargas_sat"), name="descargas_sat")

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


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    usuario = request.cookies.get("usuario")
    if usuario:
        return RedirectResponse(url="/panel")
    else:
        return RedirectResponse(url="/login")

@app.get("/descarga_masiva", response_class=HTMLResponse)
def descarga_masiva(request: Request):
    usuario = request.cookies.get("usuario")
    if not usuario:
        return RedirectResponse(url="/login")
    return templates.TemplateResponse("descarga_masiva.html", {"request": request})

@app.get("/crear_admin")
def crear_admin():
    from users.models import crear_usuario
    crear_usuario("admin", "1234", "ADMIN")
    return {"ok": True, "mensaje": "Usuario admin creado"}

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

        # Si la cookie no existe, generar una nueva y reemplazar el registro
        if not device_cookie:
            device_cookie = str(uuid.uuid4())
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute("UPDATE usuarios SET dispositivo_id = ? WHERE id = ?", (device_cookie, user["id"]))
            conn.commit()
            conn.close()
            print(f"⚠️ Se actualizó el dispositivo registrado (cookie faltante) para {usuario}")
        elif registrado != device_cookie:
            # Si la cookie cambió, simplemente reautoriza este equipo
            device_cookie = str(uuid.uuid4())
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute("UPDATE usuarios SET dispositivo_id = ? WHERE id = ?", (device_cookie, user["id"]))
            conn.commit()
            conn.close()
            print(f"⚠️ Se actualizó el dispositivo registrado (cambio detectado) para {usuario}")

    # === 4️⃣ Login exitoso → guardar cookies ===
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(key="usuario", value=user["usuario"], httponly=True)
    response.set_cookie(key="device_id", value=device_cookie, httponly=True)
    return response

# === Panel principal ===
@app.get("/panel", response_class=HTMLResponse)
def panel(request: Request):
    usuario = request.cookies.get("usuario")
    if not usuario:
        return RedirectResponse(url="/login")

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT plan FROM usuarios WHERE usuario = ?", (usuario,))
    user = cursor.fetchone()
    conn.close()

    if not user:
        return RedirectResponse(url="/login")

    plan = user["plan"]
    return templates.TemplateResponse("panel.html", {"request": request, "usuario": usuario, "plan": plan})

# === Logout ===
@app.get("/logout")
def logout():
    response = RedirectResponse(url="/login")
    response.delete_cookie("usuario")
    response.delete_cookie("device_id")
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

# === Paso 1: Iniciar descarga directa (según tipo elegido) ===
@app.post("/start_session", response_class=HTMLResponse)
def start_session(
    request: Request,
    rfc: str = Form(...),
    ciec: str = Form(...),
    tipo: str = Form(...),
    mes_ini: str = Form(...),
    mes_fin: str = Form(...)
):
    print(f"🚀 Iniciando sesión SAT (modo background) para {rfc}")

    driver = start_driver()
    wait = WebDriverWait(driver, 20)
    driver.get("https://portalcfdi.facturaelectronica.sat.gob.mx/")

    # === Llenar RFC y CIEC ===
    try:
        rfc_input = wait.until(EC.presence_of_element_located((By.ID, "rfc")))
        pass_input = driver.find_element(By.ID, "password")
        rfc_input.send_keys(rfc)
        pass_input.send_keys(ciec)
        print("✅ RFC y CIEC ingresados correctamente.")
    except Exception as e:
        print("❌ Error al cargar campos de login:", e)
        driver.quit()
        raise SystemExit

    # === Obtener imagen del captcha ===
    captcha_img = wait.until(EC.presence_of_element_located((By.XPATH, "//img[contains(@src, 'data:image/jpeg')]")))
    captcha_src = captcha_img.get_attribute("src")
    captcha_b64 = captcha_src.split(",")[1]

    session_id = str(uuid.uuid4())
    DRIVERS[session_id] = {
        "driver": driver,
        "wait": wait,
        "rfc": rfc,
        "ciec": ciec,
        "tipo": tipo,
        "mes_ini": mes_ini,
        "mes_fin": mes_fin
    }

    print("🧩 Captcha capturado, mostrando pantalla para que el usuario lo escriba.")
    return templates.TemplateResponse("captcha.html", {
        "request": request,
        "captcha_b64": captcha_b64,
        "session_id": session_id
    })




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
def submit_captcha(request: Request, session_id: str = Form(...), captcha_text: str = Form(...)):
    """
    Recibe el texto del captcha, lo envía al SAT y valida el resultado.
    Si es incorrecto, muestra un nuevo captcha.
    Si es correcto, ejecuta la descarga en segundo plano.
    """
    info = DRIVERS.get(session_id)
    if not info:
        return HTMLResponse("<h3>❌ Sesión no encontrada o expirada.</h3>", status_code=400)

    driver = info["driver"]
    wait = info["wait"]

    try:
        # === Buscar iframe y cambiar de contexto ===
        iframes = driver.find_elements(By.TAG_NAME, "iframe")
        captcha_input = None

        if len(iframes) > 0:
            for frame in iframes:
                driver.switch_to.frame(frame)
                try:
                    captcha_input = driver.find_element(By.ID, "userCaptcha")
                    print("✅ Captcha encontrado dentro de un iframe (ID correcto: userCaptcha).")
                    break
                except:
                    driver.switch_to.default_content()
        else:
            print("ℹ️ No se encontró iframe, intentando en la raíz.")

        # === Escribir captcha (ID real: userCaptcha) ===
        captcha_input = wait.until(EC.presence_of_element_located((By.ID, "userCaptcha")))
        captcha_input.clear()
        captcha_input.send_keys(captcha_text)
        print("🧩 CAPTCHA escrito correctamente en el campo 'userCaptcha'.")

        # === Enviar formulario ===
        try:
            btn_enviar = driver.find_element(By.ID, "submit")
        except:
            btn_enviar = driver.find_element(By.XPATH, "//input[@type='submit']")
        driver.execute_script("arguments[0].click();", btn_enviar)
        print("🚀 Enviando formulario...")

        # === Volver al contexto principal ===
        driver.switch_to.default_content()
        print("⏳ Esperando validación del CAPTCHA y redirección...")

        # Esperar a que cambie la URL o reaparezca el captcha
        try:
            WebDriverWait(driver, 20).until(
                EC.any_of(
                    EC.url_contains("portalcfdi.facturaelectronica.sat.gob.mx"),
                    EC.presence_of_element_located((By.ID, "userCaptcha"))
                )
            )
        except Exception:
            print("⚠️ Tiempo de espera agotado durante la validación del captcha.")

        # === Verificar si el captcha fue incorrecto ===
        if "userCaptcha" in driver.page_source:
            print("❌ CAPTCHA incorrecto o no enviado. Regenerando imagen...")
            try:
                captcha_img = wait.until(
                    EC.presence_of_element_located(
                        (By.XPATH, "//img[contains(@src, 'data:image/jpeg')]")
                    )
                )
                captcha_src = captcha_img.get_attribute("src").split(",")[1]

                return templates.TemplateResponse("captcha.html", {
                    "request": request,
                    "captcha_b64": captcha_src,
                    "session_id": session_id,
                    "error": "❌ CAPTCHA incorrecto o expirado. Intenta nuevamente."
                })
            except Exception as e:
                print("⚠️ No se pudo regenerar captcha:", e)
                raise Exception("No se pudo regenerar captcha.")
        else:
            print("✅ CAPTCHA correcto. Redirección completada al portal CFDI.")

        # === Si llegaste aquí, el login fue exitoso ===
        print("✅ CAPTCHA correcto, procediendo a descargar CFDIs...")

        from sat_scrapper import descargar_cfdis
        usuario = request.cookies.get("usuario")
        ruta_zip = descargar_cfdis(
            driver,
            info["tipo"],
            info["mes_ini"],
            info["mes_fin"],
            usuario  # 👈 nuevo argumento
        )

        mensaje = f"""
        <h2 style='color:green;'>✅ Descarga completada correctamente</h2>
        <p>Archivo generado:</p>
        <code>{ruta_zip}</code>
        <br><br>
        <a href="/panel">← Volver al panel</a>
        """
        return HTMLResponse(content=mensaje)

    except Exception as e:
        print("⚠️ Error al procesar CAPTCHA:", e)
        return HTMLResponse(f"<h3>Error durante la validación del captcha: {e}</h3>", status_code=500)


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

@app.get("/mis_descargas", response_class=HTMLResponse)
def mis_descargas(request: Request):
    from users.database import obtener_descargas
    usuario = request.cookies.get("usuario")
    if not usuario:
        return RedirectResponse(url="/login")

    descargas = obtener_descargas(usuario)
    return templates.TemplateResponse(
        "mis_descargas.html",
        {"request": request, "descargas": descargas, "usuario": usuario}
    )

from fastapi.responses import JSONResponse

@app.post("/eliminar_descarga/{id_descarga}")
def eliminar_descarga(id_descarga: int, request: Request):
    from users.database import get_connection
    import os

    usuario = request.cookies.get("usuario")
    if not usuario:
        return JSONResponse({"ok": False, "msg": "Sesión no válida."}, status_code=401)

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT archivo_zip FROM descargas WHERE id = ? AND usuario = ?", (id_descarga, usuario))
    registro = cursor.fetchone()

    if not registro:
        conn.close()
        return JSONResponse({"ok": False, "msg": "Descarga no encontrada."}, status_code=404)

    archivo_zip = registro["archivo_zip"]
    ruta_absoluta = os.path.join(os.getcwd(), archivo_zip.lstrip("/"))
    print(f"🗑️ Eliminando archivo: {ruta_absoluta}")

    # Eliminar el archivo físico si existe
    if os.path.exists(ruta_absoluta):
        os.remove(ruta_absoluta)

    # Eliminar el registro de la base
    cursor.execute("DELETE FROM descargas WHERE id = ? AND usuario = ?", (id_descarga, usuario))
    conn.commit()
    conn.close()

    return JSONResponse({"ok": True, "msg": "Descarga eliminada correctamente."})

from fastapi.responses import FileResponse

@app.get("/convertir_zip", response_class=HTMLResponse)
def convertir_zip_panel(request: Request):
    from users.database import obtener_descargas
    usuario = request.cookies.get("usuario")
    if not usuario:
        return RedirectResponse(url="/login")

    descargas = obtener_descargas(usuario)
    return templates.TemplateResponse(
        "convertir_zip.html",
        {"request": request, "descargas": descargas, "usuario": usuario}
    )

@app.post("/procesar_zip")
def procesar_zip(request: Request, zip_path: str = Form(...)):
    import os, zipfile, xml.etree.ElementTree as ET, pandas as pd
    from fastapi.responses import HTMLResponse, FileResponse

    try:
        # ============================================================
        # 🔧 1. Normalizar ruta (asegurarse de que sea absoluta)
        # ============================================================
        base_dir = os.getcwd()
        zip_path = zip_path.strip("\\/")

        # Si viene en formato relativo (ej. \descargas_sat\admin2\archivo.zip)
        if not os.path.isabs(zip_path):
            zip_path = os.path.join(base_dir, zip_path)

        print(f"📁 Procesando ZIP: {zip_path}")

        if not os.path.exists(zip_path):
            return HTMLResponse(f"<h3>❌ No se encontró el archivo ZIP:<br>{zip_path}</h3>", status_code=404)

        # ============================================================
        # 📦 2. Preparar carpetas de extracción y salida
        # ============================================================
        extract_dir = os.path.join(os.path.dirname(zip_path), "xmls_extraidos")
        output_excel = os.path.join(os.path.dirname(zip_path), "resumen_cfdis.xlsx")

        if not os.path.exists(extract_dir):
            os.makedirs(extract_dir)

        # ============================================================
        # 🗂️ 3. Extraer XMLs del ZIP
        # ============================================================
        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            zip_ref.extractall(extract_dir)

        print(f"✅ Archivos extraídos en: {extract_dir}")

        # ============================================================
        # 🧾 4. Leer y procesar XMLs
        # ============================================================
        rows = []
        for root_dir, _, files in os.walk(extract_dir):
            for file in files:
                if not file.lower().endswith(".xml"):
                    continue
                xml_path = os.path.join(root_dir, file)
                try:
                    tree = ET.parse(xml_path)
                    root = tree.getroot()
                    ns = {"cfdi": root.tag.split("}")[0].strip("{")}
                    comp = root.attrib

                    version = comp.get("Version", "")
                    fecha = comp.get("Fecha", "")
                    subtotal = comp.get("SubTotal", "")
                    total = comp.get("Total", "")
                    tipo = comp.get("TipoDeComprobante", "")
                    metodo = comp.get("MetodoPago", "")
                    forma = comp.get("FormaPago", "")

                    emisor = root.find("cfdi:Emisor", ns)
                    receptor = root.find("cfdi:Receptor", ns)
                    rfc_emisor = emisor.attrib.get("Rfc", "") if emisor is not None else ""
                    nombre_emisor = emisor.attrib.get("Nombre", "") if emisor is not None else ""
                    rfc_receptor = receptor.attrib.get("Rfc", "") if receptor is not None else ""
                    nombre_receptor = receptor.attrib.get("Nombre", "") if receptor is not None else ""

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

        # ============================================================
        # 📊 5. Exportar resultados a Excel
        # ============================================================
        if not rows:
            return HTMLResponse("<h3>❌ No se encontraron XML válidos en el ZIP.</h3>", status_code=400)

        df = pd.DataFrame(rows)
        df.to_excel(output_excel, index=False)

        print(f"✅ Archivo Excel generado: {output_excel}")

        # ============================================================
        # 📤 6. Enviar archivo al usuario
        # ============================================================
        return FileResponse(
            output_excel,
            filename=os.path.basename(output_excel),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    except Exception as e:
        print("⚠️ Error en procesar_zip:", e)
        return HTMLResponse(f"<h3>Error procesando ZIP: {e}</h3>", status_code=500)
