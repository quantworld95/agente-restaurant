"""Fase 1 · Tool use: una sola llamada a Haiku que decide qué hacer con el mensaje.

Igual que el ejemplo 01 del curso, el modelo tiene dos caminos:
- pedir la herramienta `analizar_reputacion` (`stop_reason = tool_use`), o
- responder directamente con texto (`end_turn`): saludar, pedir el nombre del restaurante o
  explicar que algo está fuera de alcance.

No hay bucle: la herramienta no necesita que el modelo vea su resultado para seguir. Tampoco se
fuerza la herramienta: responder con texto es un camino válido.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from comun import llamadas_de, pensamientos_de, texto_de
from agente.herramientas_reputacion import ANALIZAR_REPUTACION
from agente.modelos_reputacion import ArgsAnalizar, Motivo, Ruta, Turno
from agente.validacion import recortar_historial

SISTEMA = """\
Eres el Analista de reputación, un asistente para DUEÑOS de restaurantes. Puedes analizar la \
reputación de un restaurante del catálogo o comparar dos (el del dueño frente a otro), usando las \
reseñas de sus clientes.

Decide qué hacer con el mensaje:
- Si nombra uno o dos restaurantes y quiere saber cómo los ven sus clientes, usa la herramienta \
analizar_reputacion. Pide todos los restaurantes en UNA sola llamada, indica cuál es del dueño si \
lo dice, y el foco de la pregunta (general si no hay uno).
- Si falta el nombre del restaurante, no uses la herramienta: pide el nombre con un ejemplo, como \
«¿Cómo está la reputación de Mangos Restaurante?».
- Si es un saludo, preséntate en una frase y da un ejemplo de pregunta.
- Si pide otra cosa (recomendar dónde comer, recetas, escribir o borrar reseñas, analizar más de \
dos restaurantes), explica en una frase qué sí puedes hacer.

Usa el historial para entender mensajes cortos como «¿y la atención?». Escribe los nombres de los \
restaurantes tal como los escribió el dueño. Responde en español, en 1 a 3 frases, tratando \
al dueño de usted. Nunca inventes datos de restaurantes."""

MENSAJE_AYUDA = (
    "Puedo analizar cómo ven los clientes a su restaurante o compararlo con otro. "
    "Por ejemplo: «¿Cómo está la reputación de Mangos Restaurante?»"
)
MENSAJE_REFORMULAR = (
    "No pude entender bien la consulta. ¿Puede reformularla indicando uno o dos restaurantes? "
    "Por ejemplo: «Compara Mangos Restaurante con Cala Restaurante»."
)

MAX_TOKENS_DECISION = 4000  # incluye el razonamiento adaptativo; la respuesta en sí es corta
ROLES = {"dueno": "user", "agente": "assistant"}


@dataclass
class Decision:
    ruta: Ruta
    args: ArgsAnalizar | None = None          # solo si ruta = analizar_reputacion
    texto: str = ""                           # solo si ruta = respuesta_directa
    motivo: Motivo | None = None              # solo si lo puso el código (argumentos_invalidos)
    error: str = ""
    entradas_herramienta: list[dict] = field(default_factory=list)  # lo que pidió el modelo, crudo
    razonamiento: list[str] = field(default_factory=list)


def armar_mensajes(mensaje: str, historial: list[Turno] | tuple = ()) -> list[dict[str, Any]]:
    """Historial (recortado) + mensaje actual, alternando roles como exige la API.

    Los turnos seguidos del mismo rol se unen, y el primer mensaje siempre es del usuario.
    """
    mensajes: list[dict[str, Any]] = []
    for turno in [*recortar_historial(list(historial)), Turno(rol="dueno", texto=mensaje)]:
        rol = ROLES[turno.rol]
        if not mensajes and rol == "assistant":
            continue
        if mensajes and mensajes[-1]["role"] == rol:
            mensajes[-1]["content"] += "\n\n" + turno.texto
        else:
            mensajes.append({"role": rol, "content": turno.texto})
    return mensajes


def _unir_llamadas(entradas: list[dict]) -> dict:
    """Si el modelo pidió la herramienta una vez por restaurante, se une en una sola petición."""
    if len(entradas) == 1:
        return entradas[0]
    restaurantes: list = []
    for e in entradas:
        restaurantes.extend(e.get("restaurantes") or [])
    duenos = [e["restaurante_dueno"] for e in entradas if e.get("restaurante_dueno")]
    focos = [e["foco"] for e in entradas if e.get("foco") and e["foco"] != "general"]
    unida: dict = {"restaurantes": restaurantes, "foco": focos[0] if focos else "general"}
    if duenos:
        unida["restaurante_dueno"] = duenos[0]
    return unida


def decidir(cliente: Any, mensaje: str, historial: list[Turno] | tuple = ()) -> Decision:
    """Una llamada a Haiku. Devuelve la ruta elegida y, si analiza, los argumentos ya validados."""
    respuesta = cliente.completar(
        armar_mensajes(mensaje, historial),
        sistema=SISTEMA,
        herramientas=[ANALIZAR_REPUTACION.a_api()],
        modelo=cliente.config.modelo_rapido,
        esfuerzo="low",
        max_tokens=MAX_TOKENS_DECISION,
    )
    razonamiento = pensamientos_de(respuesta)
    llamadas = llamadas_de(respuesta)

    if not llamadas:
        return Decision(
            ruta="respuesta_directa",
            texto=texto_de(respuesta) or MENSAJE_AYUDA,
            razonamiento=razonamiento,
        )

    entradas = [dict(ll.input) for ll in llamadas]
    desconocidas = [ll.name for ll in llamadas if ll.name != ANALIZAR_REPUTACION.nombre]
    try:
        if desconocidas:
            raise ValueError(f"herramienta desconocida: {', '.join(desconocidas)}")
        args = ArgsAnalizar.model_validate(_unir_llamadas(entradas))
    except (ValidationError, ValueError) as e:
        return Decision(
            ruta="respuesta_directa",
            texto=MENSAJE_REFORMULAR,
            motivo="argumentos_invalidos",
            error=str(e),
            entradas_herramienta=entradas,
            razonamiento=razonamiento,
        )

    return Decision(
        ruta="analizar_reputacion",
        args=args,
        entradas_herramienta=entradas,
        razonamiento=razonamiento,
    )
