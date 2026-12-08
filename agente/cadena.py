"""Prompt chaining: cadena genérica de pasos en orden fijo con compuertas entre ellos.

Adaptada del ejemplo 04 del curso (`04-prompt-chaining/cadena.py`). No sabe nada de restaurantes:
recibe una lista de pasos y los recorre. Cada eslabón lee el contexto (las salidas anteriores) y
deja la suya; cada compuerta revisa el contexto con código y decide si la cadena sigue.

Dos ajustes respecto del original:
- Un eslabón puede ser asíncrono (el paso 1 es el panel de extractores en paralelo).
- Un veredicto puede traer `datos`: lo que la compuerta dejó verificado (por ejemplo, las citas que
  sobrevivieron) queda en el contexto con el nombre de la compuerta, para los pasos siguientes.
"""

from __future__ import annotations

import inspect
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from comun import Traza

Contexto = dict[str, Any]


@dataclass
class Veredicto:
    """Respuesta de una compuerta: si se sigue, avisos, el motivo de un corte y lo verificado."""

    continuar: bool
    avisos: list[str] = field(default_factory=list)
    motivo: str = ""
    datos: Any = None


@dataclass
class Eslabon:
    """Un paso de la cadena: una función (normal o async) que lee el contexto y devuelve un valor.

    `modelo` solo se usa para el registro (qué modelo hizo cada paso).
    """

    nombre: str
    funcion: Callable[[Contexto], Any]
    modelo: str = "código"


@dataclass
class Compuerta:
    """Control programático entre eslabones: no llama al modelo, solo verifica."""

    nombre: str
    verificar: Callable[[Contexto], Veredicto]


@dataclass
class RegistroPaso:
    """Una fila del registro: qué paso corrió, de qué tipo, con qué modelo y cuánto tardó."""

    nombre: str
    tipo: str
    modelo: str
    segundos: float


@dataclass
class ResultadoCadena:
    """Todo lo que dejó una ejecución: el contexto, los tiempos, los avisos y si terminó."""

    completada: bool
    contexto: Contexto
    registros: list[RegistroPaso]
    avisos: list[str]
    motivo_corte: str = ""

    @property
    def segundos_totales(self) -> float:
        return sum(r.segundos for r in self.registros)


class Cadena:
    """Recorre los pasos en orden; la salida de cada paso queda en el contexto con su nombre."""

    def __init__(self, pasos: list[Eslabon | Compuerta], traza: Traza | None = None) -> None:
        self.pasos = pasos
        self.traza = traza or Traza(activa=False)

    async def ejecutar(self, entrada: Any) -> ResultadoCadena:
        """Corre la cadena completa sobre `entrada` y se detiene si una compuerta lo pide."""
        avisos: list[str] = []
        contexto: Contexto = {"entrada": entrada, "avisos": avisos}  # los pasos ven los avisos previos
        registros: list[RegistroPaso] = []

        for numero, paso in enumerate(self.pasos, start=1):
            inicio = time.perf_counter()

            if isinstance(paso, Compuerta):
                self.traza.seccion(f"{numero}. Compuerta: {paso.nombre}")
                veredicto = paso.verificar(contexto)
                if veredicto.datos is not None:
                    contexto[paso.nombre] = veredicto.datos
                segundos = time.perf_counter() - inicio
                registros.append(RegistroPaso(paso.nombre, "compuerta", "código", segundos))
                for aviso in veredicto.avisos:
                    self.traza.nota("Aviso:", aviso, estilo="yellow")
                avisos.extend(veredicto.avisos)
                if not veredicto.continuar:
                    self.traza.nota("Cadena detenida:", veredicto.motivo, estilo="red")
                    return ResultadoCadena(False, contexto, registros, avisos, veredicto.motivo)
                self.traza.nota("Compuerta superada.", f"({segundos * 1000:.1f} ms)", estilo="green")
                continue

            self.traza.seccion(f"{numero}. Eslabón: {paso.nombre}")
            valor = paso.funcion(contexto)
            if inspect.isawaitable(valor):
                valor = await valor
            contexto[paso.nombre] = valor
            segundos = time.perf_counter() - inicio
            registros.append(RegistroPaso(paso.nombre, "eslabón", paso.modelo, segundos))
            self.traza.observacion(_vista_previa(valor), limite=400)
            self.traza.nota("Duración:", f"{segundos:.1f} s con {paso.modelo}", estilo="blue")

        return ResultadoCadena(True, contexto, registros, avisos)


def _vista_previa(valor: Any) -> str:
    """Texto corto para la traza: el valor tal cual, o su JSON si es un objeto Pydantic."""
    if hasattr(valor, "model_dump"):
        return json.dumps(valor.model_dump(), ensure_ascii=False)
    return str(valor)
