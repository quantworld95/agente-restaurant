"""El Analista de reputación: une todas las piezas en un solo punto de entrada.

    Consulta (mensaje + historial + pendiente)
      ① validar ─────────────── inválida → respuesta directa, 0 llamadas
      ② ¿el mensaje resuelve el pendiente? → argumentos armados en CÓDIGO, sin decisor
      ③ decidir (Haiku, tool use) → respuesta_directa | analizar_reputacion
      ④ ejecutar_analisis (API del primer parcial) → ambiguo | no_encontrado | error | datos
      ⑤ cadena (paralelización + prompt chaining) → informe completo o parcial
      ⑥ auditoría: SIEMPRE una línea en el JSONL, también si algo falla

El backend no guarda la conversación: el historial y el pendiente viajan con cada consulta.
Lo único que vive en el proceso es la caché de extracción (cálculo, no conversación).
"""

from __future__ import annotations

import asyncio
import copy
import re
import time
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from comun import Traza
from agente import config
from agente.auditoria import Auditoria, Ejecucion
from agente.decisor import decidir
from agente.extractores import CacheExtraccion
from agente.herramientas_reputacion import ejecutar_analisis
from agente.modelos_reputacion import ArgsAnalizar, Consulta, OpcionPendiente, Pendiente
from agente.pasos_reputacion import EntradaCadena, ejecutar_cadena
from agente.plantilla import datos_informe
from agente.servicio_sentimiento import Restaurante, ServicioSentimiento, normalizar_nombre
from agente.validacion import recortar_historial, validar_mensaje

TipoRespuesta = Literal["texto", "pregunta", "informe", "informe_parcial", "error"]

MENSAJE_ERROR_INTERNO = (
    "No pude completar el análisis por un problema interno. Intente de nuevo en unos minutos."
)
MENSAJE_LIMITE = (
    "La consulta superó el máximo de llamadas al modelo permitido y se detuvo. "
    "Intente con una pregunta más simple (uno o dos restaurantes)."
)


class RespuestaAgente(BaseModel):
    """Lo que recibe el dueño (y la web en F9)."""

    tipo: TipoRespuesta
    markdown: str
    motivo: str | None = None
    pendiente: Pendiente | None = None  # solo si tipo = pregunta: el frontend lo reenvía
    datos: dict[str, Any] | None = None  # el informe estructurado, para dibujarlo en la web
    id_ejecucion: str = ""
    ejecucion: dict[str, Any] = Field(default_factory=dict)  # la misma línea de la auditoría


# ======================================================= tope de llamadas


class LimiteLlamadas(RuntimeError):
    """Se intentó pasar de MAX_LLAMADAS_LLM en una consulta."""


class ClienteConTope:
    """Envoltura del cliente que cuenta las llamadas de UNA consulta y corta al pasar el tope.

    Por diseño el máximo es 1 + 12 + 1 + 1 = 15; el contador lo hace explícito y comprobable.
    """

    def __init__(self, cliente: Any, tope: int = config.MAX_LLAMADAS_LLM) -> None:
        self._cliente = cliente
        self.tope = tope
        self.llamadas = 0

    @property
    def config(self) -> Any:
        return self._cliente.config

    @property
    def uso(self) -> Any:
        return self._cliente.uso

    def _contar(self) -> None:
        self.llamadas += 1
        if self.llamadas > self.tope:
            raise LimiteLlamadas(f"se pidió la llamada {self.llamadas} y el tope es {self.tope}")

    def completar(self, *args: Any, **kwargs: Any) -> Any:
        self._contar()
        return self._cliente.completar(*args, **kwargs)

    def estructurado(self, *args: Any, **kwargs: Any) -> Any:
        self._contar()
        return self._cliente.estructurado(*args, **kwargs)

    async def acompletar(self, *args: Any, **kwargs: Any) -> Any:
        self._contar()
        return await self._cliente.acompletar(*args, **kwargs)

    async def aestructurado(self, *args: Any, **kwargs: Any) -> Any:
        self._contar()
        return await self._cliente.aestructurado(*args, **kwargs)


# =============================================== pendiente (memoria corta)

ORDINALES = {
    "primero": 1, "primera": 1, "segundo": 2, "segunda": 2, "tercero": 3, "tercera": 3,
    "cuarto": 4, "cuarta": 4, "quinto": 5, "quinta": 5,
}
MAX_PALABRAS_NUMERO = 4  # «el 2», «el segundo», «la primera opción»; no frases largas con números


def resolver_pendiente(mensaje: str, pendiente: Pendiente) -> OpcionPendiente | None:
    """¿El dueño eligió una de las opciones? Por nombre («Mangos Restaurante») o por número
    («2», «el segundo», «el último»). Si no se reconoce, devuelve None y decide el modelo."""
    texto = normalizar_nombre(mensaje)
    por_nombre = [o for o in pendiente.opciones if normalizar_nombre(o.nombre) in texto]
    if por_nombre:
        return max(por_nombre, key=lambda o: len(o.nombre))  # «Mangos Restaurante» gana a «Mangos»

    palabras = re.findall(r"\w+", texto)
    if len(palabras) > MAX_PALABRAS_NUMERO:
        return None
    for palabra in palabras:
        n = (
            int(palabra) if palabra.isdigit()
            else ORDINALES.get(palabra) or (len(pendiente.opciones) if palabra in ("ultimo", "ultima") else None)
        )
        if n and 1 <= n <= len(pendiente.opciones):
            return pendiente.opciones[n - 1]
    return None


def args_desde_pendiente(
    pendiente: Pendiente, elegida: OpcionPendiente
) -> tuple[ArgsAnalizar, dict[str, Restaurante]]:
    """Rearma la consulta original con el restaurante ya elegido (por id, sin volver a buscar)."""
    ambiguo = normalizar_nombre(pendiente.nombre_ambiguo)
    dueno = pendiente.restaurante_dueno
    if dueno and normalizar_nombre(dueno) == ambiguo:
        dueno = elegida.nombre
    args = ArgsAnalizar(
        restaurantes=[elegida.nombre, *pendiente.otros_restaurantes],
        restaurante_dueno=dueno,
        foco=pendiente.foco,
    )
    return args, {elegida.nombre: Restaurante(id=elegida.id, nombre=elegida.nombre)}


# ================================================================ el agente


class Analista:
    """El agente. Una instancia atiende muchas consultas; cada una deja su línea de auditoría."""

    def __init__(
        self,
        cliente: Any,
        servicio: ServicioSentimiento,
        auditoria: Auditoria | None = None,
        traza: Traza | None = None,
        cache: CacheExtraccion | None = None,
        tope: int = config.MAX_LLAMADAS_LLM,
    ) -> None:
        self.cliente = cliente
        self.tope = tope
        self.servicio = servicio
        self.auditoria = auditoria or Auditoria()
        self.traza = traza or Traza(activa=False)
        self.cache = cache if cache is not None else CacheExtraccion()

    def responder(self, consulta: Consulta | str) -> RespuestaAgente:
        """Versión síncrona (consola y pruebas)."""
        return asyncio.run(self.aresponder(consulta))

    async def aresponder(self, consulta: Consulta | str) -> RespuestaAgente:
        if isinstance(consulta, str):
            consulta = Consulta(mensaje=consulta)
        ej = Ejecucion()
        inicio = time.perf_counter()
        uso_antes = copy.copy(self.cliente.uso)
        api_antes = len(self.servicio.registro)
        ej.entrada = {
            "mensaje": consulta.mensaje[: config.MAX_CARACTERES + 50],
            "validacion": "ok",
            "turnos_historial": len(consulta.historial),
            "pendiente": consulta.pendiente.nombre_ambiguo if consulta.pendiente else None,
            "pendiente_resuelto": None,
        }

        try:
            tipo, texto, motivo, pendiente, datos = await self._atender(consulta, ej)
        except LimiteLlamadas as e:
            ej.errores.append(f"limite_llamadas: {e}")
            tipo, texto, motivo, pendiente, datos = "error", MENSAJE_LIMITE, "limite_llamadas", None, None
        except Exception as e:  # noqa: BLE001 — cualquier falla se informa y se audita
            ej.errores.append(f"{type(e).__name__}: {e}")
            tipo, texto, motivo, pendiente, datos = "error", MENSAJE_ERROR_INTERNO, "error_interno", None, None
            self.traza.observacion(f"{type(e).__name__}: {e}", es_error=True)

        ej.anotar_api(self.servicio.registro[api_antes:])
        ej.anotar_costo(uso_antes, self.cliente.uso)
        ej.anotar_salida(tipo, texto, motivo)
        ej.segundos = round(time.perf_counter() - inicio, 2)
        self.auditoria.escribir(ej)
        return RespuestaAgente(
            tipo=tipo,
            markdown=texto,
            motivo=motivo,
            pendiente=pendiente,
            datos=datos,
            id_ejecucion=ej.id_ejecucion,
            ejecucion=ej.a_dict(),
        )

    async def _atender(
        self, consulta: Consulta, ej: Ejecucion
    ) -> tuple[TipoRespuesta, str, str | None, Pendiente | None, dict[str, Any] | None]:
        # ① validar: sin LLM ni API
        validacion = validar_mensaje(consulta.mensaje)
        if not validacion.valido:
            ej.entrada["validacion"] = validacion.motivo
            self.traza.nota("Entrada inválida:", validacion.motivo or "", estilo="red")
            return "texto", validacion.respuesta or "", "entrada_invalida", None, None
        mensaje = validacion.texto
        self.traza.entrada(mensaje)
        cliente = ClienteConTope(self.cliente, self.tope)

        # ② pendiente resuelto en código, o ③ decisión del modelo
        args, resueltos = self._desde_pendiente(consulta.pendiente, mensaje, ej)
        if args is None:
            decision = decidir(cliente, mensaje, recortar_historial(consulta.historial))
            ej.anotar_decision(decision)
            ej.decision["origen"] = "decisor"
            for pensamiento in decision.razonamiento:
                self.traza.pensamiento(pensamiento)
            self.traza.nota("Ruta:", decision.ruta + (f" ({decision.motivo})" if decision.motivo else ""))
            if decision.ruta == "respuesta_directa" or decision.args is None:
                return "texto", decision.texto, decision.motivo, None, None
            args = decision.args

        # ④ la herramienta: buscar y clasificar con la API del primer parcial
        self.traza.accion("analizar_reputacion", args.model_dump())
        resultado = ejecutar_analisis(args, self.servicio, resueltos)
        if resultado.estado != "datos_listos":
            if resultado.error:
                ej.errores.append(f"{resultado.estado}: {resultado.error}")
            self.traza.observacion(resultado.mensaje, es_error=resultado.estado == "error_servicio")
            tipo: TipoRespuesta = {"ambiguo": "pregunta", "error_servicio": "error"}.get(resultado.estado, "texto")
            return tipo, resultado.mensaje, resultado.motivo, resultado.pendiente, None
        self.traza.observacion(
            " · ".join(f"{d.restaurante.nombre}: {len(d.clasificadas)} reseñas clasificadas" for d in resultado.restaurantes)
        )

        # ⑤ la cadena
        entrada = EntradaCadena(resultado.restaurantes, resultado.foco, mensaje)
        informe = await ejecutar_cadena(cliente, entrada, self.traza, self.cache)
        ej.anotar_informe(informe)
        tipo_informe: TipoRespuesta = "informe" if informe.completo else "informe_parcial"
        return tipo_informe, informe.markdown, informe.motivo or None, None, datos_informe(informe)

    def _desde_pendiente(
        self, pendiente: Pendiente | None, mensaje: str, ej: Ejecucion
    ) -> tuple[ArgsAnalizar | None, dict[str, Restaurante]]:
        if pendiente is None or (elegida := resolver_pendiente(mensaje, pendiente)) is None:
            return None, {}
        try:
            args, resueltos = args_desde_pendiente(pendiente, elegida)
        except ValidationError:  # p. ej. eligió el mismo restaurante con el que comparaba
            return None, {}
        ej.entrada["pendiente_resuelto"] = elegida.nombre
        ej.decision = {
            "ruta": "analizar_reputacion",
            "origen": "pendiente",
            "motivo": None,
            "foco": args.foco,
            "restaurantes": args.restaurantes,
            "restaurante_dueno": args.restaurante_dueno,
        }
        self.traza.nota("Pendiente resuelto en código:", f"«{mensaje}» → {elegida.nombre}", estilo="green")
        return args, resueltos
