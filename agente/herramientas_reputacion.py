"""Tool use · la herramienta `analizar_reputacion`.

Tiene las dos partes de toda herramienta (ver `comun/herramientas.py`):
- La **definición** que lee el modelo: nombre, descripción y parámetros. Los parámetros se generan
  desde `ArgsAnalizar`, así lo que ve el modelo y lo que valida el código salen de lo mismo.
- La **función** que ejecuta nuestro código: buscar los restaurantes y clasificar sus reseñas en
  vivo con el servicio de predicción del primer parcial (`POST /predict/batch`).

No se pasa por `RegistroHerramientas.ejecutar`, que devuelve texto para enviárselo de vuelta al
modelo dentro de un bucle. Aquí no hay bucle: el resultado (datos estructurados) va a la cadena.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from comun import Herramienta
from agente.modelos_reputacion import ArgsAnalizar, Foco, OpcionPendiente, Pendiente
from agente.servicio_sentimiento import (
    ErrorServicio,
    Restaurante,
    ResenasClasificadas,
    ServicioSentimiento,
    normalizar_nombre,
)

Estado = Literal["datos_listos", "ambiguo", "no_encontrado", "error_servicio"]

MENSAJE_ERROR_SERVICIO = (
    "No pude consultar el servicio de clasificación de reseñas en este momento. "
    "Intente de nuevo en unos minutos."
)


@dataclass
class ResultadoAnalisis:
    """Lo que devuelve la herramienta. Solo `datos_listos` sigue a la cadena."""

    estado: Estado
    restaurantes: list[ResenasClasificadas] = field(default_factory=list)  # el del dueño va primero
    foco: Foco = "general"
    pendiente: Pendiente | None = None
    mensaje: str = ""   # qué se le dice al dueño cuando no hay datos
    error: str = ""     # detalle técnico para la auditoría

    @property
    def motivo(self) -> str | None:
        return None if self.estado == "datos_listos" else self.estado

    @property
    def dueno(self) -> ResenasClasificadas | None:
        return self.restaurantes[0] if self.restaurantes else None


def _describir(r: Restaurante) -> str:
    return f"{r.nombre} ({r.distrito})" if r.distrito else r.nombre


Encontrados = dict[str, list[Restaurante]]  # nombre como lo escribió el dueño → coincidencias


def ejecutar_analisis(
    args: ArgsAnalizar,
    servicio: ServicioSentimiento,
    resueltos: dict[str, Restaurante] | None = None,
) -> ResultadoAnalisis:
    """Busca los restaurantes y, si todos existen sin ambigüedad, clasifica sus reseñas.

    `resueltos` permite indicar el restaurante exacto de un nombre ya aclarado por el dueño
    (cuando responde a una pregunta de ambigüedad); se usa en el orquestador (F7).
    """
    try:
        encontrados = _buscar_todos(args.restaurantes, servicio, resueltos or {})
        if faltan := [nombre for nombre, r in encontrados.items() if not r]:
            return _no_encontrado(faltan, args)
        if ambiguo := next((nombre for nombre, r in encontrados.items() if len(r) > 1), None):
            return _ambiguo(ambiguo, encontrados[ambiguo], args)
        datos = [servicio.analizar(r) for r in _ordenar_por_dueno(encontrados, args)]
    except ErrorServicio as e:
        return ResultadoAnalisis(
            estado="error_servicio", foco=args.foco, mensaje=MENSAJE_ERROR_SERVICIO, error=str(e)
        )
    return ResultadoAnalisis(estado="datos_listos", restaurantes=datos, foco=args.foco)


def _buscar_todos(
    nombres: list[str], servicio: ServicioSentimiento, resueltos: dict[str, Restaurante]
) -> Encontrados:
    """Busca TODOS los nombres antes de clasificar nada (si uno falla, no se gasta en los demás)."""
    resueltos = {normalizar_nombre(k): v for k, v in resueltos.items()}
    return {
        nombre: [resueltos[clave]] if (clave := normalizar_nombre(nombre)) in resueltos
        else servicio.buscar(nombre)
        for nombre in nombres
    }


def _no_encontrado(faltan: list[str], args: ArgsAnalizar) -> ResultadoAnalisis:
    lista = " ni ".join(f"«{n}»" for n in faltan)
    return ResultadoAnalisis(
        estado="no_encontrado",
        foco=args.foco,
        mensaje=f"No encontré {lista} en el catálogo. Revise el nombre o escríbalo completo.",
    )


def _ambiguo(nombre: str, opciones: list[Restaurante], args: ArgsAnalizar) -> ResultadoAnalisis:
    """Pregunta cuál es y guarda lo demás de la consulta en el `pendiente`."""
    nombres = " · ".join(f"{i}) {_describir(r)}" for i, r in enumerate(opciones, start=1))
    return ResultadoAnalisis(
        estado="ambiguo",
        foco=args.foco,
        pendiente=Pendiente(
            nombre_ambiguo=nombre,
            opciones=[OpcionPendiente(id=r.id, nombre=r.nombre, distrito=r.distrito) for r in opciones],
            otros_restaurantes=[n for n in args.restaurantes if n != nombre],
            restaurante_dueno=args.restaurante_dueno or args.restaurantes[0],  # el orden se conserva
            foco=args.foco,
        ),
        mensaje=(
            f"Encontré varios restaurantes con «{nombre}»: {nombres}. "
            "¿A cuál se refiere? Puede responder con el número o el nombre."
        ),
    )


def _ordenar_por_dueno(encontrados: Encontrados, args: ArgsAnalizar) -> list[Restaurante]:
    """El del dueño primero (el indicado o, si no lo dijo, el primero que nombró), sin repetidos."""
    orden = list(args.restaurantes)
    if args.restaurante_dueno:
        dueno = normalizar_nombre(args.restaurante_dueno)
        orden.sort(key=lambda n: normalizar_nombre(n) != dueno)

    elegidos: list[Restaurante] = []
    for nombre in orden:
        r = encontrados[nombre][0]
        if r.id not in {e.id for e in elegidos}:  # dos nombres que llevan al mismo restaurante
            elegidos.append(r)
    return elegidos


def _parametros() -> dict[str, dict]:
    """Propiedades del esquema de `ArgsAnalizar`, sin los títulos que agrega Pydantic."""
    propiedades = ArgsAnalizar.model_json_schema()["properties"]
    return {nombre: {k: v for k, v in p.items() if k != "title"} for nombre, p in propiedades.items()}


ANALIZAR_REPUTACION = Herramienta(
    nombre="analizar_reputacion",
    descripcion=(
        "Analiza las reseñas de uno o dos restaurantes del catálogo con el modelo de sentimiento "
        "entrenado: porcentaje de reseñas negativas, neutras y positivas, quejas y fortalezas por "
        "aspecto, y un plan de mejora. Úsala cuando el dueño nombra al menos un restaurante y quiere "
        "saber cómo lo ven sus clientes. Con dos restaurantes, compara el del dueño con el otro."
    ),
    funcion=ejecutar_analisis,
    parametros=_parametros(),
    requeridos=["restaurantes"],
)
