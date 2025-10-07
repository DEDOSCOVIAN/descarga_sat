from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import time
import os

def descargar_cfdis(RFC, CIEC, fecha_ini, fecha_fin):
    URL_LOGIN = "https://portalcfdi.facturaelectronica.sat.gob.mx/"
    DOWNLOAD_DIR = os.path.join(os.getcwd(), "descargas_sat")

    if not os.path.exists(DOWNLOAD_DIR):
        os.makedirs(DOWNLOAD_DIR)

    options = Options()
    options.add_argument("--headless=new")  # sin interfaz gráfica
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    prefs = {
        "download.default_directory": DOWNLOAD_DIR,
        "download.prompt_for_download": False,
        "safebrowsing.enabled": True
    }
    options.add_experimental_option("prefs", prefs)

    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    wait = WebDriverWait(driver, 30)
    driver.get(URL_LOGIN)

    # --- LOGIN ---
    rfc_input = wait.until(EC.presence_of_element_located((By.ID, "rfc")))
    pass_input = driver.find_element(By.ID, "password")
    rfc_input.send_keys(RFC)
    pass_input.send_keys(CIEC)

    print("Esperando que el usuario resuelva el captcha...")
    time.sleep(40)  # da tiempo a resolver el captcha manualmente

    # --- NAVEGAR A EMITIDAS ---
    driver.get("https://portalcfdi.facturaelectronica.sat.gob.mx/ConsultaEmisor.aspx")
    time.sleep(5)

    # --- FILTRO POR FECHAS ---
    driver.execute_script("document.getElementById('ctl00_MainContent_RdoFechas').click();")
    driver.execute_script("document.getElementById('ctl00_MainContent_CldFechaInicial2_Calendario_text').removeAttribute('disabled');")
    driver.execute_script("document.getElementById('ctl00_MainContent_CldFechaFinal2_Calendario_text').removeAttribute('disabled');")

    driver.find_element(By.ID, "ctl00_MainContent_CldFechaInicial2_Calendario_text").send_keys(fecha_ini)
    driver.find_element(By.ID, "ctl00_MainContent_CldFechaFinal2_Calendario_text").send_keys(fecha_fin)
    driver.find_element(By.ID, "ctl00_MainContent_BtnBusqueda").click()
    time.sleep(8)

    # --- SELECCIONAR TODOS Y DESCARGAR ---
    driver.find_element(By.ID, "seleccionador").click()
    driver.find_element(By.ID, "ctl00_MainContent_BtnDescargar").click()
    time.sleep(10)

    # --- IR A DESCARGAS MASIVAS ---
    driver.get("https://portalcfdi.facturaelectronica.sat.gob.mx/ConsultaDescargaMasiva.aspx")
    time.sleep(5)

    # --- DESCARGAR PRIMER PAQUETE DISPONIBLE ---
    try:
        primer_boton = wait.until(EC.element_to_be_clickable((By.XPATH, "(//span[@id='BtnDescarga'])[1]")))
        driver.execute_script("arguments[0].click();", primer_boton)
        print("✅ Descarga iniciada correctamente.")
    except Exception as e:
        print("⚠️ No se pudo hacer clic en el primer paquete:", e)

    time.sleep(15)
    driver.quit()

    # Busca el archivo ZIP más reciente
    zips = [os.path.join(DOWNLOAD_DIR, f) for f in os.listdir(DOWNLOAD_DIR) if f.endswith(".zip")]
    if not zips:
        raise Exception("No se encontró ningún archivo ZIP en descargas.")
    return max(zips, key=os.path.getctime)
