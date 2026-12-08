"""Configuración compartida por los nueve proyectos.

Lee la llave y los modelos desde archivos .env. Orden de prioridad:

1. Variables de entorno ya definidas en la terminal.
2. El .env del proyecto que se está ejecutando (por ejemplo 03-react/.env).
3. El .env de la raíz del repositorio.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

RAIZ = Path(__file__).resolve().parent.parent

MODELO_POR_DEFECTO = "claude-sonnet-5-5"
MODELO_RAPIDO_POR_DEFECTO = "claude-haiku-5-5"
ESFUERZO_POR_DEFECTO = "medium"


@dataclass(frozen=True)
class Config:
    """Valores que necesita cualquier agente para hablar con Claude."""

    api_key: str
    modelo: str
    modelo_rapido: str
    esfuerzo: str
    usar_fallback: bool


def _leer_env(ruta: Path) -> dict[str, str]:
    """Devuelve las variables no vacías de un archivo .env (o {} si no existe)."""
    if not ruta.exists():
        return {}
    return {clave: valor for clave, valor in dotenv_values(ruta).items() if valor}


def cargar_config(carpeta_proyecto: str | Path | None = None) -> Config:
    """Combina los .env y las variables de entorno en un objeto Config.

    Termina el programa con un mensaje claro si no encuentra la llave.
    """
    valores: dict[str, str] = {}
    valores.update(_leer_env(RAIZ / ".env"))
    if carpeta_proyecto is not None:
        valores.update(_leer_env(Path(carpeta_proyecto) / ".env"))
    valores.update({clave: valor for clave, valor in os.environ.items() if valor})

    api_key = valores.get("ANTHROPIC_API_KEY") or valores.get("CLAUDE_API_KEY") or ""
    if not api_key:
        raise SystemExit(
            "Falta la llave de Anthropic.\n"
            "Copia .env.example como .env (en la raíz o en la carpeta del proyecto) "
            "y pega tu llave en ANTHROPIC_API_KEY."
        )

    return Config(
        api_key=api_key,
        modelo=valores.get("MODELO", MODELO_POR_DEFECTO),
        modelo_rapido=valores.get("MODELO_RAPIDO", MODELO_RAPIDO_POR_DEFECTO),
        esfuerzo=valores.get("ESFUERZO", ESFUERZO_POR_DEFECTO),
        usar_fallback=valores.get("USAR_FALLBACK", "1").strip().lower() not in ("0", "false", "no"),
    )
