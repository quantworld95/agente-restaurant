"""Parámetros del Analista de reputación (sección 10 del PLAN).

La llave y los modelos los lee `comun.config`; aquí van los topes y umbrales propios del caso
y la URL de la API de sentimiento del primer parcial.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values

RAIZ = Path(__file__).resolve().parent.parent

# Entrada y memoria
MAX_CARACTERES = 500        # longitud máxima del mensaje del dueño
MAX_TURNOS = 6              # tope del historial que envía el frontend
MAX_RESTAURANTES = 2        # análisis de 1 o comparación de 2

# Llamadas
MAX_LLAMADAS_LLM = 15       # 1 decisión + 12 extractores + plan + resumen
TIMEOUT_API_S = 10.0        # tiempo máximo por llamada a la API de sentimiento
MAX_PARALELO = 6            # semáforo de los extractores

# Cadena
MIN_MENCIONES = 2           # compuerta: un aspecto necesita al menos 2 reseñas
UMBRAL_DIFERENCIA = 10      # puntos de % positivo bajo los que no hay "ganador"

URL_API_POR_DEFECTO = "http://localhost:8000"


def url_api_sentimiento() -> str:
    """URL de la API: variable de entorno > .env de la raíz > valor por defecto."""
    valor = os.environ.get("URL_API_SENTIMIENTO") or dotenv_values(RAIZ / ".env").get(
        "URL_API_SENTIMIENTO"
    )
    return (valor or URL_API_POR_DEFECTO).rstrip("/")
