"""Validación de la entrada, antes de llamar al modelo. Solo código, sin LLM.

Si la entrada no es válida, el agente responde directo (motivo `entrada_invalida`) y no gasta
ninguna llamada al modelo ni a la API.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from agente import config
from agente.modelos_reputacion import Turno

MAX_CARACTERES_TURNO = 500  # cada turno del historial se recorta: el informe completo no hace falta


@dataclass(frozen=True)
class ResultadoValidacion:
    valido: bool
    texto: str = ""             # mensaje limpio (solo si es válido)
    motivo: str | None = None   # "vacio" | "muy_largo" | "sin_texto"
    respuesta: str | None = None  # qué se le dice al dueño (solo si no es válido)


def validar_mensaje(mensaje: str | None) -> ResultadoValidacion:
    """Rechaza mensajes vacíos, demasiado largos o sin letras ni números."""
    texto = (mensaje or "").strip()

    if not texto:
        return ResultadoValidacion(
            valido=False,
            motivo="vacio",
            respuesta="Escribe tu pregunta. Por ejemplo: «¿Cómo está la reputación de Mangos Restaurante?»",
        )
    if len(texto) > config.MAX_CARACTERES:
        return ResultadoValidacion(
            valido=False,
            motivo="muy_largo",
            respuesta=(
                f"Tu mensaje tiene {len(texto)} caracteres y el máximo es {config.MAX_CARACTERES}. "
                "Escríbelo más corto, indicando el restaurante y qué quieres saber."
            ),
        )
    if not re.search(r"\w", texto):
        return ResultadoValidacion(
            valido=False,
            motivo="sin_texto",
            respuesta="No entendí el mensaje. Escribe el nombre del restaurante y qué quieres saber.",
        )
    return ResultadoValidacion(valido=True, texto=texto)


def recortar_historial(historial: list[Turno]) -> list[Turno]:
    """Se quedan los últimos MAX_TURNOS turnos, cada uno recortado (memoria corta con tope)."""
    recientes = historial[-config.MAX_TURNOS:] if config.MAX_TURNOS > 0 else []
    return [
        Turno(rol=t.rol, texto=t.texto.strip()[:MAX_CARACTERES_TURNO])
        for t in recientes
        if t.texto.strip()
    ]
