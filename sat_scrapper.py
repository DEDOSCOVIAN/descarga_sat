from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait, Select  # ✅ ← agrega Select aquí
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import time, os


# -------------------------------------------------------------
# FUNCIÓN PRINCIPAL
# -------------------------------------------------------------
def descargar_cfdis(driver, tipo, mes_ini, mes_fin, usuario=None):
    URL_EMITIDAS = "https://portalcfdi.facturaelectronica.sat.gob.mx/ConsultaEmisor.aspx"
    URL_RECIBIDAS = "https://portalcfdi.facturaelectronica.sat.gob.mx/ConsultaReceptor.aspx"
    URL_DESCARGA_MASIVA = "https://portalcfdi.facturaelectronica.sat.gob.mx/ConsultaDescargaMasiva.aspx"

    # === Carpeta personalizada por usuario ===
    DOWNLOAD_BASE = os.path.join(os.getcwd(), "descargas_sat")

    rfc = usuario or "usuario_actual"

    USER_DIR = os.path.join(DOWNLOAD_BASE, rfc)

    os.makedirs(USER_DIR, exist_ok=True)

    DOWNLOAD_DIR = USER_DIR  # el navegador descargará dentro de esta carpeta

    # === Convertir los meses a fechas completas (DD/MM/YYYY)
    from calendar import monthrange
    import datetime

    def convertir_mes_a_fechas(mes_str):
        """Convierte 'YYYY-MM' a ('YYYY-MM-01', 'YYYY-MM-último_día')."""
        anio, mes = map(int, mes_str.split('-'))
        ultimo_dia = monthrange(anio, mes)[1]
        fecha_ini = f"{anio}-{mes:02d}-01"
        fecha_fin = f"{anio}-{mes:02d}-{ultimo_dia:02d}"
        return fecha_ini, fecha_fin

    # Si ambos meses existen, obtener rango
    fecha_ini, _ = convertir_mes_a_fechas(mes_ini)
    _, fecha_fin = convertir_mes_a_fechas(mes_fin)

    print(f"📆 Rango de meses seleccionado: {mes_ini} → {mes_fin}")
    print(f"📅 Se usarán fechas: {fecha_ini} → {fecha_fin}")

    wait = WebDriverWait(driver, 30)
    print("♻️ Usando sesión existente (ya autenticada en el SAT).")

    # -------------------------------------------------------------
    # FUNCIÓN INTERNA REUTILIZABLE
    # -------------------------------------------------------------
    def procesar_tipo(url_tipo, tipo_texto):
        print(f"\n📄 Procesando CFDIs {tipo_texto.upper()}...")
        driver.get(url_tipo)
        time.sleep(5)

        # === ACTIVAR RADIO DE FECHAS ===
        try:
            radio_fechas = driver.find_element(By.ID, "ctl00_MainContent_RdoFechas")
            driver.execute_script("arguments[0].click();", radio_fechas)
            print("✅ Filtro 'Por Fechas' seleccionado correctamente.")
        except Exception as e:
            print("⚠️ No se pudo seleccionar el radio de fechas:", e)

        # === ACTIVAR CAMPOS DE FECHA (quitar 'disabled') ===
        try:
            driver.execute_script(
                "document.getElementById('ctl00_MainContent_CldFechaInicial2_Calendario_text').removeAttribute('disabled');"
            )
            driver.execute_script(
                "document.getElementById('ctl00_MainContent_CldFechaFinal2_Calendario_text').removeAttribute('disabled');"
            )
            print("✅ Campos de fecha activados.")

            # === LLENAR FECHAS ===
            fecha_ini_input = wait.until(EC.presence_of_element_located(
                (By.ID, "ctl00_MainContent_CldFechaInicial2_Calendario_text")
            ))
            fecha_fin_input = wait.until(EC.presence_of_element_located(
                (By.ID, "ctl00_MainContent_CldFechaFinal2_Calendario_text")
            ))

            # Convertir formato YYYY-MM-DD → DD/MM/YYYY
            f_ini = f"{fecha_ini.split('-')[2]}/{fecha_ini.split('-')[1]}/{fecha_ini.split('-')[0]}"
            f_fin = f"{fecha_fin.split('-')[2]}/{fecha_fin.split('-')[1]}/{fecha_fin.split('-')[0]}"

            fecha_ini_input.clear()
            fecha_ini_input.send_keys(f_ini)
            fecha_fin_input.clear()
            fecha_fin_input.send_keys(f_fin)
            print(f"🗓️ Fechas llenadas correctamente: {f_ini} → {f_fin}")
        except Exception as e:
            print("⚠️ No se pudieron escribir las fechas:", e)

        # === CLIC EN BUSCAR CFDI ===
        try:
            btn_buscar = driver.find_element(By.ID, "ctl00_MainContent_BtnBusqueda")
            driver.execute_script("arguments[0].click();", btn_buscar)
            print("🔍 Buscando facturas...")
            time.sleep(10)
        except Exception as e:
            print("⚠️ No se pudo hacer clic en 'Buscar CFDI':", e)

        # === ESPERAR RESULTADOS Y DESCARGAR SELECCIONADOS ===
        try:
            print("⏳ Esperando resultados...")
            wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_tblResult")))
            print("✅ Tabla de resultados encontrada.")

            # Seleccionar todos
            checkbox_todos = wait.until(EC.element_to_be_clickable((By.ID, "seleccionador")))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", checkbox_todos)
            driver.execute_script("arguments[0].click();", checkbox_todos)
            print("✅ Todos los CFDIs seleccionados.")
            time.sleep(2)

            # Descargar seleccionados
            btn_descargar = wait.until(EC.element_to_be_clickable((By.ID, "ctl00_MainContent_BtnDescargar")))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn_descargar)
            driver.execute_script("arguments[0].click();", btn_descargar)
            print(f"⬇️ CFDIs {tipo_texto} descargándose...")
            time.sleep(6)
        except Exception as e:
            print("⚠️ Error en la descarga de CFDIs:", e)

        # === DESCARGA MASIVA ===
        try:
            print("📦 Abriendo 'Consulta Descarga Masiva'...")
            driver.get(URL_DESCARGA_MASIVA)
            wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_GridViewReporte")))

            rows = driver.find_elements(By.XPATH, "//table[@id='ctl00_MainContent_GridViewReporte']//tr")
            if len(rows) <= 1:
                print("⚠️ No hay paquetes disponibles para descargar aún.")
            else:
                primer_descarga = wait.until(EC.element_to_be_clickable(
                    (By.XPATH, "(//span[@id='BtnDescarga'])[1]")
                ))
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", primer_descarga)
                driver.execute_script("arguments[0].click();", primer_descarga)
                print(f"🎁 Descargando paquete {tipo_texto}.")
                time.sleep(8)
        except Exception as e:
            print("⚠️ No se pudo descargar paquete:", e)

    # -------------------------------------------------------------
    # SEGÚN EL TIPO SELECCIONADO
    # -------------------------------------------------------------
    if tipo == "emitidas":
        procesar_tipo(URL_EMITIDAS, "emitidas")

    elif tipo == "recibidas":
        print("\n📄 Procesando CFDIs RECIBIDAS...")

        from datetime import datetime
        from dateutil.relativedelta import relativedelta

        # Generar lista de meses entre mes_ini y mes_fin
        def generar_meses(inicio, fin):
            meses = []
            actual = datetime.strptime(inicio, "%Y-%m")
            fin_dt = datetime.strptime(fin, "%Y-%m")
            while actual <= fin_dt:
                meses.append(actual.strftime("%Y-%m"))
                actual += relativedelta(months=1)
            return meses

        meses_a_descargar = generar_meses(mes_ini, mes_fin)
        print(f"🗓️ Meses a descargar: {meses_a_descargar}")

        for mes_str in meses_a_descargar:
            anio, mes = mes_str.split("-")
            print(f"\n📦 Descargando mes {mes.zfill(2)} del año {anio}...")

            driver.get(URL_RECIBIDAS)
            time.sleep(5)

            # === ACTIVAR FILTRO POR FECHAS ===
            try:
                radio_fechas = wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_RdoFechas")))
                driver.execute_script("arguments[0].click();", radio_fechas)
                print("✅ Filtro 'Por Fechas' seleccionado.")
                time.sleep(1)
            except Exception as e:
                print("⚠️ No se pudo activar filtro por fechas:", e)

            # === SELECCIONAR AÑO Y MES ===
            try:
                anio_dropdown = driver.find_element(By.XPATH, "//select[contains(@id,'DdlAnio')]")
                mes_dropdown = driver.find_element(By.XPATH, "//select[contains(@id,'DdlMes')]")
                select_anio = Select(anio_dropdown)
                select_mes = Select(mes_dropdown)
                select_anio.select_by_value(anio)
                select_mes.select_by_value(str(int(mes)))
                print(f"🗓️ Año {anio}, mes {mes.zfill(2)} seleccionado.")
            except Exception as e:
                print("⚠️ Error al seleccionar año o mes:", e)

                driver.execute_script("asignaDia();")
                print("🔄 asignaDia() ejecutado.")
                time.sleep(0.5)

                try:
                    select_dia = Select(driver.find_element(By.ID, "ctl00_MainContent_CldFecha_DdlDia"))
                    select_dia.select_by_value("0")
                    print("📅 Día en blanco seleccionado (todo el mes).")
                except:
                    pass
            except Exception as e:
                print("⚠️ Error al seleccionar año o mes:", e)

            # === BUSCAR CFDI ===
            try:
                btn_buscar = wait.until(EC.element_to_be_clickable((By.ID, "ctl00_MainContent_BtnBusqueda")))
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn_buscar)
                driver.execute_script("arguments[0].click();", btn_buscar)
                print(f"🔍 Buscando facturas recibidas de {mes_str}...")
                time.sleep(10)
            except Exception as e:
                print("⚠️ No se pudo hacer clic en 'Buscar CFDI':", e)

            # === DESCARGAR CFDIs ===
            try:
                wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_tblResult")))
                checkbox_todos = wait.until(EC.element_to_be_clickable((By.ID, "seleccionador")))
                driver.execute_script("arguments[0].click();", checkbox_todos)
                print("✅ Todos los CFDIs seleccionados.")

                btn_descargar = wait.until(EC.element_to_be_clickable((By.ID, "ctl00_MainContent_BtnDescargar")))
                driver.execute_script("arguments[0].click();", btn_descargar)
                print("⬇️ Descargando CFDIs seleccionados...")
                time.sleep(6)

                # === CONSULTA DESCARGA MASIVA ===
                driver.get(URL_DESCARGA_MASIVA)
                wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_GridViewReporte")))

                primer_descarga = wait.until(EC.element_to_be_clickable((By.XPATH, "(//span[@id='BtnDescarga'])[1]")))
                driver.execute_script("arguments[0].click();", primer_descarga)
                print(f"🎁 Paquete de {mes_str} descargado correctamente.")
                time.sleep(8)

            except Exception as e:
                print(f"⚠️ Error en la descarga de CFDIs del mes {mes_str}:", e)

        # === BUSCAR CFDI ===
        try:
            btn_buscar = wait.until(EC.element_to_be_clickable((By.ID, "ctl00_MainContent_BtnBusqueda")))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn_buscar)
            time.sleep(1)
            driver.execute_script("arguments[0].click();", btn_buscar)
            print("🔍 Buscando facturas recibidas del mes completo...")
            time.sleep(10)
        except Exception as e:
            print("⚠️ No se pudo hacer clic en 'Buscar CFDI':", e)

        # === DESCARGAR SELECCIONADOS ===
        try:
            wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_tblResult")))
            print("✅ Resultados encontrados.")

            checkbox_todos = wait.until(EC.element_to_be_clickable((By.ID, "seleccionador")))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", checkbox_todos)
            driver.execute_script("arguments[0].click();", checkbox_todos)
            print("✅ Todos los CFDIs seleccionados.")
            time.sleep(1)

            btn_descargar = wait.until(EC.element_to_be_clickable((By.ID, "ctl00_MainContent_BtnDescargar")))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn_descargar)
            driver.execute_script("arguments[0].click();", btn_descargar)
            print("⬇️ Clic en 'Descargar Seleccionados' ejecutado.")
            time.sleep(6)

            # === CONSULTA DESCARGA MASIVA ===
            driver.get(URL_DESCARGA_MASIVA)
            wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_GridViewReporte")))
            print("📦 Página de 'Consulta Descarga Masiva' abierta.")

            primer_descarga = wait.until(EC.element_to_be_clickable((By.XPATH, "(//span[@id='BtnDescarga'])[1]")))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", primer_descarga)
            driver.execute_script("arguments[0].click();", primer_descarga)
            print("🎁 Descargando primer paquete disponible.")
            time.sleep(8)
        except Exception as e:
            print("⚠️ Error en la descarga de CFDIs recibidos:", e)

        print(f"\n✅ Descarga de facturas recibidas del mes {mes.zfill(2)} completada.")

    elif tipo == "ambas":
        # === 1️⃣ Emitidas ===
        print("\n📦 Descargando CFDIs EMITIDAS...")
        procesar_tipo(URL_EMITIDAS, "emitidas")

        # === 2️⃣ Recibidas ===
        print("\n📦 Descargando CFDIs RECIBIDAS...")
        driver.get(URL_RECIBIDAS)
        time.sleep(5)

        try:
            radio_fechas = wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_RdoFechas")))
            driver.execute_script("arguments[0].click();", radio_fechas)
            time.sleep(1)

            # Obtener año y mes del rango
            anio = fecha_ini.split('-')[0]
            mes = str(int(fecha_ini.split('-')[1]))
        except Exception as e:
            print("⚠️ No se pudo activar filtro de fechas en modo 'ambas':", e)

        try:
            anio_dropdown = driver.find_element(By.XPATH, "//select[contains(@id,'DdlAnio')]")
            mes_dropdown = driver.find_element(By.XPATH, "//select[contains(@id,'DdlMes')]")
            select_anio = Select(anio_dropdown)
            select_mes = Select(mes_dropdown)
            select_anio.select_by_value(anio)
            select_mes.select_by_value(mes)
            print(f"🗓️ Año {anio}, mes {mes.zfill(2)} (día en blanco).")
        except Exception as e:
            print("⚠️ Error al seleccionar año o mes en modo 'ambas':", e)
            try:
                driver.execute_script("asignaDia();")
                select_dia = Select(driver.find_element(By.ID, "ctl00_MainContent_CldFecha_DdlDia"))
                select_dia.select_by_value("0")
                print("📅 Día en blanco seleccionado (todo el mes).")
            except Exception as sub_e:
                print("⚠️ No se pudo ejecutar asignaDia():", sub_e)
            print(f"🗓️ Año {anio}, mes {mes.zfill(2)} (día en blanco).")

# === BUSCAR CFDI Y DESCARGAR ===
        try:
            btn_buscar = wait.until(EC.element_to_be_clickable((By.ID, "ctl00_MainContent_BtnBusqueda")))
            driver.execute_script("arguments[0].click();", btn_buscar)
            print("🔍 Buscando facturas recibidas...")
            time.sleep(10)

            checkbox_todos = wait.until(EC.element_to_be_clickable((By.ID, "seleccionador")))
            driver.execute_script("arguments[0].click();", checkbox_todos)
            btn_descargar = wait.until(EC.element_to_be_clickable((By.ID, "ctl00_MainContent_BtnDescargar")))
            driver.execute_script("arguments[0].click();", btn_descargar)
            print("⬇️ Descargando recibidas del mes completo...")
            time.sleep(6)

            driver.get(URL_DESCARGA_MASIVA)
            wait.until(EC.presence_of_element_located((By.ID, "ctl00_MainContent_GridViewReporte")))
            primer_descarga = wait.until(EC.element_to_be_clickable((By.XPATH, "(//span[@id='BtnDescarga'])[1]")))
            driver.execute_script("arguments[0].click();", primer_descarga)
            print("🎁 Paquete de recibidas descargado.")
            time.sleep(8)
        except Exception as e:
            print("⚠️ Error descargando CFDIs recibidas en modo 'ambas':", e)

    # -------------------------------------------------------------
    # FINALIZAR
    # -------------------------------------------------------------
    print("\n✅ Proceso completo de descarga.")
    print(f"📁 Archivos guardados en: {DOWNLOAD_DIR}")
    time.sleep(3)
    print("♻️ Sesión activa: el navegador permanecerá abierto para seguir trabajando en el SAT.")

    import shutil, zipfile
    from datetime import datetime

    # === Mover y extraer los ZIPs descargados del SAT al folder del usuario ===
    raiz_descargas = os.path.join(os.getcwd(), "descargas_sat")

    for archivo in os.listdir(raiz_descargas):
        if archivo.lower().endswith(".zip"):
            origen = os.path.join(raiz_descargas, archivo)
            destino = os.path.join(DOWNLOAD_DIR, archivo)
            try:
                shutil.move(origen, destino)
                print(f"📦 ZIP movido a carpeta del usuario: {archivo}")

                # Extraer su contenido (XMLs)
                with zipfile.ZipFile(destino, "r") as zip_ref:
                    zip_ref.extractall(DOWNLOAD_DIR)
                    print(f"📂 XMLs extraídos desde {archivo}")

                # Eliminar el ZIP intermedio
                os.remove(destino)
                print(f"🧹 ZIP intermedio eliminado: {archivo}")

            except Exception as e:
                print(f"⚠️ No se pudo mover o extraer {archivo}: {e}")

    # === Crear ZIP final limpio con solo los XMLs ===
    from datetime import datetime
    import zipfile, shutil

    # Definir nombre del ZIP final
    nombre_zip = f"CFDIs_{tipo}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
    zip_path = os.path.join(DOWNLOAD_DIR, nombre_zip)

    # 🧹 1️⃣ Eliminar ZIPs viejos (excepto este que estamos creando)
    for f in os.listdir(DOWNLOAD_DIR):
        if f.lower().endswith(".zip"):
            viejo = os.path.join(DOWNLOAD_DIR, f)
            try:
                if viejo != zip_path:
                    os.remove(viejo)
                    print(f"🧹 ZIP viejo eliminado: {f}")
            except:
                pass

    # 📦 2️⃣ Crear el ZIP nuevo con solo los XMLs
    xml_files = [f for f in os.listdir(DOWNLOAD_DIR) if f.lower().endswith(".xml")]
    if not xml_files:
        print("⚠️ No se encontraron XMLs para comprimir.")
    else:
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for file in xml_files:
                full_path = os.path.join(DOWNLOAD_DIR, file)
                zipf.write(full_path, arcname=file)
        print(f"✅ ZIP generado correctamente: {zip_path}")

    # 🧽 3️⃣ Eliminar XMLs sueltos (ya están dentro del ZIP)
    for file in os.listdir(DOWNLOAD_DIR):
        if file.lower().endswith(".xml"):
            try:
                os.remove(os.path.join(DOWNLOAD_DIR, file))
            except:
                pass

    # ✅ 4️⃣ Devolver ruta absoluta del ZIP
    zip_absoluto = os.path.abspath(zip_path)
    print(f"📁 ZIP final absoluto: {zip_absoluto}")

    # === Registrar la descarga en la base de datos ===
    try:
        from users.database import get_connection
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO descargas (usuario, tipo, mes_ini, mes_fin, fecha_descarga, archivo_zip)
            VALUES (?, ?, ?, ?, datetime('now', 'localtime'), ?)
        """, (
            rfc,          # el RFC del usuario actual
            tipo,         # emitidas / recibidas / ambas
            mes_ini,
            mes_fin,
            f"/descargas_sat/{rfc}/{nombre_zip}"
        ))
        conn.commit()
        conn.close()
        print("✅ Registro guardado en la base de datos de descargas.")
    except Exception as e:
        print("⚠️ No se pudo registrar la descarga en BD:", e)

    return zip_absoluto
