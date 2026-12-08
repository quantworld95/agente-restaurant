"""Esquemas Pydantic del Analista de reputación.

Hay dos grupos:
- Lo que **produce el LLM**: los argumentos de la herramienta de la fase 1, lo que devuelve cada
  extractor y el plan de acción. Pydantic valida esa salida antes de que el código la use.
- Lo que **entra al agente** desde la web o la consola: mensaje, historial y `pendiente`.

La tabla por aspecto, el informe y la auditoría se definen en las fases que los construyen
(F4, F6 y F7).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from agente import config
from agente.servicio_sentimiento import normalizar_nombre

# --------------------------------------------------------------- vocabulario

Foco = Literal[
    "general", "quejas", "fortalezas",
    "comida", "atencion", "precio", "demora", "ambiente", "limpieza",
]

Aspecto = Literal["comida", "atencion", "precio", "demora", "ambiente", "limpieza"]
ASPECTOS: tuple[Aspecto, ...] = ("comida", "atencion", "precio", "demora", "ambiente", "limpieza")

# Cómo se escribe cada aspecto en los textos para el dueño
NOMBRE_ASPECTO: dict[Aspecto, str] = {
    "comida": "comida", "atencion": "atención", "precio": "precio",
    "demora": "demora", "ambiente": "ambiente", "limpieza": "limpieza",
}

# Ruta que decide el modelo en la fase 1: pedir la herramienta o responder con texto
Ruta = Literal["analizar_reputacion", "respuesta_directa"]

# Motivos que pone el CÓDIGO cuando no se entrega un informe (el modelo no elige motivos)
Motivo = Literal[
    "ambiguo", "no_encontrado", "error_servicio",   # al ejecutar la herramienta (buscar / clasificar)
    "entrada_invalida",                             # validación, antes del modelo
    "argumentos_invalidos",                         # el modelo pidió la herramienta mal
    "sin_hallazgos",                                # la compuerta detuvo la cadena
]


# --------------------------------------------------- fase 1: herramienta (LLM)


class ArgsAnalizar(BaseModel):
    """Argumentos de `analizar_reputacion`."""

    restaurantes: list[str] = Field(
        min_length=1,
        max_length=config.MAX_RESTAURANTES,
        description="Nombres de 1 o 2 restaurantes tal como los escribió el dueño.",
    )
    restaurante_dueno: str | None = Field(
        default=None,
        description="Cuál de los restaurantes es del dueño, si lo dice. Debe estar en la lista.",
    )
    foco: Foco = Field(default="general", description="Qué le interesa al dueño.")

    @field_validator("restaurantes")
    @classmethod
    def nombres_limpios(cls, nombres: list[str]) -> list[str]:
        limpios = [" ".join(n.split()) for n in nombres]
        if any(not n for n in limpios):
            raise ValueError("hay un nombre de restaurante vacío")
        if len({normalizar_nombre(n) for n in limpios}) != len(limpios):
            raise ValueError("el mismo restaurante aparece dos veces")
        return limpios

    @model_validator(mode="after")
    def dueno_en_la_lista(self) -> ArgsAnalizar:
        if self.restaurante_dueno is not None:
            buscado = normalizar_nombre(self.restaurante_dueno)
            if buscado not in {normalizar_nombre(n) for n in self.restaurantes}:
                raise ValueError("restaurante_dueno no está entre los restaurantes")
        return self


# --------------------------------------------- fase 2: extractores y plan (LLM)


class Mencion(BaseModel):
    """Una reseña que habla del aspecto del extractor."""

    resena: int = Field(ge=1, description="Número de la reseña, tal como aparece entre corchetes.")
    tipo: Literal["queja", "elogio"]
    cita: str = Field(
        min_length=1,
        description="Frase copiada exactamente de esa reseña, máximo 15 palabras.",
    )


class ExtraccionAspecto(BaseModel):
    """Salida de un extractor: todas las menciones de su aspecto (puede estar vacía)."""

    menciones: list[Mencion] = Field(default_factory=list)


class Accion(BaseModel):
    id_problema: str = Field(description="Id del problema de la lista que ataca esta acción.")
    accion: str = Field(min_length=1)
    por_que: str = Field(min_length=1)


class PlanAccion(BaseModel):
    acciones: list[Accion] = Field(min_length=1, max_length=3)


# ------------------------------------------------- entrada del agente (web)


class Turno(BaseModel):
    rol: Literal["dueno", "agente"]
    texto: str


class OpcionPendiente(BaseModel):
    id: int
    nombre: str
    distrito: str = ""  # solo para mostrarlo en la web


class Pendiente(BaseModel):
    """Lo que quedó a medias cuando un nombre fue ambiguo.

    Guarda referencias (ids y nombres), no datos: los datos se vuelven a pedir a la API.
    """

    nombre_ambiguo: str
    opciones: list[OpcionPendiente] = Field(min_length=2)
    otros_restaurantes: list[str] = Field(
        default_factory=list, description="Los demás nombres de la consulta (comparación)."
    )
    restaurante_dueno: str | None = None
    foco: Foco = "general"


class Consulta(BaseModel):
    """Lo que envía el frontend en cada mensaje.

    La longitud del mensaje NO se limita aquí sino en `validacion.py`: así una entrada inválida
    recibe una respuesta clara y queda registrada en la auditoría, en vez de un error 422.
    """

    mensaje: str
    historial: list[Turno] = Field(default_factory=list)
    pendiente: Pendiente | None = None
