#!/usr/bin/env bash
# === Instalación de dependencias del sistema ===
apt-get update && apt-get install -y wget unzip curl chromium chromium-driver

# === Variables necesarias para Selenium ===
export CHROME_BIN=/usr/bin/chromium
export CHROMEDRIVER_PATH=/usr/bin/chromedriver

# === Ejecutar la app con FastAPI en el puerto 10000 ===
uvicorn main:app --host 0.0.0.0 --port 10000