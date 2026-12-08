"""Cliente mínimo sobre el SDK oficial de Anthropic.

Todos los proyectos hablan con Claude a través de `ClienteLLM`. Así cada patrón
muestra solo su lógica y los detalles de la API quedan en un único lugar:

- `completar`      -> una llamada normal (texto y, si se pasan, herramientas).
- `estructurado`   -> una llamada que devuelve un objeto Pydantic validado.
- `acompletar` / `aestructurado` -> las mismas, asíncronas (para paralelizar).

Además acumula el uso de tokens para mostrar cuánto costó cada ejecución.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel

from .config import Config

T = TypeVar("T", bound=BaseModel)

# Precio en dólares por millón de tokens (entrada, salida). Solo para estimar.
PRECIOS: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

# Modelos que aceptan el respaldo automático del servidor si declinan una petición.
MODELOS_CON_FALLBACK = ("claude-sonnet-5-5", "claude-opus-5-5")
BETA_FALLBACK = "server-side-fallback-2026-07-01"

Mensajes = str | list[dict[str, Any]]


class RespuestaRechazada(RuntimeError):
    """El modelo declinó responder (stop_reason == "refusal")."""


@dataclass
class Uso:
    """Contador de llamadas y tokens de una ejecución."""

    llamadas: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: float = 0.0
    por_modelo: dict[str, int] = field(default_factory=dict)

    def registrar(self, modelo: str, usage: Any) -> None:
        """Suma el uso de una respuesta de la API."""
        entrada = getattr(usage, "input_tokens", 0) or 0
        salida = getattr(usage, "output_tokens", 0) or 0
        precio_entrada, precio_salida = PRECIOS.get(modelo, (0.0, 0.0))
        self.llamadas += 1
        self.tokens_entrada += entrada
        self.tokens_salida += salida
        self.costo_usd += (entrada * precio_entrada + salida * precio_salida) / 1_000_000
        self.por_modelo[modelo] = self.por_modelo.get(modelo, 0) + 1


class ClienteLLM:
    """Envoltura delgada del SDK: una sola forma de llamar a Claude."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.uso = Uso()
        self._sync = anthropic.Anthropic(api_key=config.api_key)
        self._async = anthropic.AsyncAnthropic(api_key=config.api_key)

    # ------------------------------------------------------------------ #
    # Armado de la petición
    # ------------------------------------------------------------------ #
    def _parametros(
        self,
        mensajes: Mensajes,
        sistema: str | None,
        herramientas: list[dict] | None,
        modelo: str | None,
        esfuerzo: str | None,
        max_tokens: int,
    ) -> dict[str, Any]:
        """Traduce los argumentos en español al formato de la Messages API."""
        if isinstance(mensajes, str):
            mensajes = [{"role": "user", "content": mensajes}]

        modelo = modelo or self.config.modelo
        parametros: dict[str, Any] = {
            "model": modelo,
            "max_tokens": max_tokens,
            "messages": mensajes,
            # Pensamiento adaptativo: el modelo decide cuánto razonar.
            # "summarized" devuelve un resumen legible que mostramos en la traza.
            "thinking": {"type": "adaptive", "display": "summarized"},
            "output_config": {"effort": esfuerzo or self.config.esfuerzo},
        }
        if sistema:
            parametros["system"] = sistema
        if herramientas:
            parametros["tools"] = herramientas
        if self.config.usar_fallback and modelo in MODELOS_CON_FALLBACK:
            # Si un clasificador de seguridad declina la petición, el servidor
            # la reintenta en otro modelo dentro de la misma llamada.
            parametros["betas"] = [BETA_FALLBACK]
            parametros["fallbacks"] = "default"
        return parametros

    def _revisar(self, modelo: str, respuesta: Any) -> Any:
        """Registra el uso y convierte un rechazo en una excepción clara."""
        # Si respondió el modelo de respaldo, el costo se anota a su nombre.
        self.uso.registrar(getattr(respuesta, "model", None) or modelo, respuesta.usage)
        if respuesta.stop_reason == "refusal":
            detalle = getattr(respuesta, "stop_details", None)
            categoria = getattr(detalle, "category", None) or "sin categoría"
            raise RespuestaRechazada(f"El modelo declinó la petición ({categoria}).")
        return respuesta

    # ------------------------------------------------------------------ #
    # Llamadas síncronas
    # ------------------------------------------------------------------ #
    def completar(
        self,
        mensajes: Mensajes,
        *,
        sistema: str | None = None,
        herramientas: list[dict] | None = None,
        modelo: str | None = None,
        esfuerzo: str | None = None,
        max_tokens: int = 16000,
    ) -> Any:
        """Hace una llamada a Claude y devuelve el mensaje completo.

        El mensaje trae `content` (bloques de texto, pensamiento y uso de
        herramientas) y `stop_reason` ("end_turn", "tool_use", ...).
        """
        p = self._parametros(mensajes, sistema, herramientas, modelo, esfuerzo, max_tokens)
        respuesta = self._sync.beta.messages.create(**p)
        return self._revisar(p["model"], respuesta)

    def estructurado(
        self,
        esquema: type[T],
        mensajes: Mensajes,
        *,
        sistema: str | None = None,
        modelo: str | None = None,
        esfuerzo: str | None = None,
        max_tokens: int = 16000,
    ) -> T:
        """Hace una llamada y devuelve la respuesta como objeto `esquema`.

        La API garantiza que la salida cumple el esquema (salidas estructuradas),
        así que no hay que analizar texto ni reintentar por JSON inválido.
        """
        p = self._parametros(mensajes, sistema, None, modelo, esfuerzo, max_tokens)
        respuesta = self._sync.beta.messages.parse(output_format=esquema, **p)
        return self._revisar(p["model"], respuesta).parsed_output

    # ------------------------------------------------------------------ #
    # Llamadas asíncronas (mismas firmas)
    # ------------------------------------------------------------------ #
    async def acompletar(
        self,
        mensajes: Mensajes,
        *,
        sistema: str | None = None,
        herramientas: list[dict] | None = None,
        modelo: str | None = None,
        esfuerzo: str | None = None,
        max_tokens: int = 16000,
    ) -> Any:
        """Versión asíncrona de `completar`."""
        p = self._parametros(mensajes, sistema, herramientas, modelo, esfuerzo, max_tokens)
        respuesta = await self._async.beta.messages.create(**p)
        return self._revisar(p["model"], respuesta)

    async def aestructurado(
        self,
        esquema: type[T],
        mensajes: Mensajes,
        *,
        sistema: str | None = None,
        modelo: str | None = None,
        esfuerzo: str | None = None,
        max_tokens: int = 16000,
    ) -> T:
        """Versión asíncrona de `estructurado`."""
        p = self._parametros(mensajes, sistema, None, modelo, esfuerzo, max_tokens)
        respuesta = await self._async.beta.messages.parse(output_format=esquema, **p)
        return self._revisar(p["model"], respuesta).parsed_output


# ---------------------------------------------------------------------- #
# Lectura de un mensaje de respuesta
# ---------------------------------------------------------------------- #
def texto_de(mensaje: Any) -> str:
    """Une todos los bloques de texto de la respuesta."""
    return "\n".join(b.text for b in mensaje.content if b.type == "text").strip()


def pensamientos_de(mensaje: Any) -> list[str]:
    """Resúmenes del razonamiento del modelo (pueden venir vacíos)."""
    return [
        b.thinking.strip()
        for b in mensaje.content
        if b.type == "thinking" and getattr(b, "thinking", "").strip()
    ]


def llamadas_de(mensaje: Any) -> list[Any]:
    """Bloques `tool_use`: las herramientas que el modelo pidió ejecutar."""
    return [b for b in mensaje.content if b.type == "tool_use"]
