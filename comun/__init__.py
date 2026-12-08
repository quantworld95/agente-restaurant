"""Piezas compartidas: configuración, cliente, herramientas y traza.

Atribución: esta carpeta se copió sin cambios de lógica del repositorio del curso
«Patrones de diseño agénticos» (carpeta `comun/`). Se reutiliza como infraestructura
base; el código propio del Analista de reputación está en `agente/`.
"""

from .cliente import (
    ClienteLLM,
    RespuestaRechazada,
    Uso,
    llamadas_de,
    pensamientos_de,
    texto_de,
)
from .config import Config, cargar_config
from .herramientas import Herramienta, RegistroHerramientas, resultado_herramienta
from .traza import Traza

__all__ = [
    "ClienteLLM",
    "Config",
    "Herramienta",
    "RegistroHerramientas",
    "RespuestaRechazada",
    "Traza",
    "Uso",
    "cargar_config",
    "llamadas_de",
    "pensamientos_de",
    "resultado_herramienta",
    "texto_de",
]
