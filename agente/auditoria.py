"""Auditoría: una línea JSON por consulta en `salidas/ejecuciones.jsonl`, también si falla.

Registra la ruta, las llamadas a la API de sentimiento, los pasos de la cadena, el paralelo, lo
que descartaron las compuertas, la salida, el costo y los errores (sección 9 del PLAN).
Guarda resúmenes, nunca las reseñas completas. No vuelve al modelo: es para el humano.
"""

from __future__ import annotations

import json
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agente import config

if TYPE_CHECKING:
    from agente.decisor import Decision
    from agente.plantilla import Informe
    from agente.servicio_sentimiento import LlamadaApi

RUTA_POR_DEFECTO = config.RAIZ / "salidas" / "ejecuciones.jsonl"
LARGO_RESPUESTA = 300  # caracteres de la respuesta que se guardan


def _ms(segundos: float) -> int:
    return round(segundos * 1000)


def _recortar(texto: str, largo: int = LARGO_RESPUESTA) -> str:
    texto = " ".join(texto.split())
    return texto if len(texto) <= largo else texto[:largo] + "…"


@dataclass
class Ejecucion:
    """Lo que pasó en una consulta. El orquestador la va llenando paso a paso."""

    id_ejecucion: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    fecha: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    entrada: dict[str, Any] = field(default_factory=dict)
    decision: dict[str, Any] = field(default_factory=dict)
    api: list[dict[str, Any]] = field(default_factory=list)
    cadena: list[dict[str, Any]] = field(default_factory=list)
    paralelo: dict[str, Any] = field(default_factory=dict)
    compuertas: dict[str, Any] = field(default_factory=dict)
    salida: dict[str, Any] = field(default_factory=dict)
    costo: dict[str, Any] = field(default_factory=dict)
    errores: list[str] = field(default_factory=list)
    segundos: float = 0.0

    # ------------------------------------------------------------- llenado

    def anotar_decision(self, d: Decision) -> None:
        self.decision = {
            "ruta": d.ruta,
            "motivo": d.motivo,
            "foco": d.args.foco if d.args else None,
            "restaurantes": d.args.restaurantes if d.args else [],
            "restaurante_dueno": d.args.restaurante_dueno if d.args else None,
            "razonamiento": _recortar(" ".join(d.razonamiento)),
            "entradas_herramienta": d.entradas_herramienta,
        }
        if d.error:
            self.errores.append(f"argumentos_invalidos: {d.error}")

    def anotar_api(self, llamadas: list[LlamadaApi]) -> None:
        self.api = [
            {"endpoint": ll.endpoint, "ok": ll.ok, "ms": ll.ms, "resumen": ll.resumen or ll.error}
            for ll in llamadas
        ]

    def anotar_informe(self, informe: Informe) -> None:
        """Pasos de la cadena, paralelo y compuertas, sacados del contexto que dejó la cadena."""
        if informe.cadena is None:
            return
        ctx = informe.cadena.contexto
        self.cadena = [
            {"paso": r.nombre, "tipo": r.tipo, "modelo": r.modelo, "ms": _ms(r.segundos)}
            for r in informe.cadena.registros
        ]
        if extraccion := ctx.get("extraer"):
            panel = extraccion.panel
            self.paralelo = {
                "ms_paralelo": _ms(panel.segundos),
                "ms_suma_individual": _ms(panel.suma_individual),
                "extractores": len(panel.resultados),
                "extractores_fallidos": [
                    {"id_restaurante": r.id_restaurante, "aspecto": r.aspecto, "error": r.error}
                    for r in panel.fallidos
                ],
                "desde_cache": extraccion.desde_cache,
            }
        verificacion = informe.verificacion
        self.compuertas = {
            "hallazgos": len(verificacion.hallazgos) if verificacion else 0,
            "descartes": [
                {
                    "restaurante": x.restaurante,
                    "aspecto": x.aspecto,
                    "resena": x.mencion.resena,
                    "cita": x.mencion.cita,
                    "motivo": x.motivo,
                }
                for x in (verificacion.descartes if verificacion else [])
            ],
            "acciones_plan": len(informe.plan),
            "avisos": informe.avisos,
            "corte": informe.motivo or None,
        }

    def anotar_costo(self, antes: Any, despues: Any) -> None:
        """Lo que gastó ESTA consulta: diferencia del contador del cliente entre inicio y fin."""
        self.costo = {
            "llamadas_modelo": despues.llamadas - antes.llamadas,
            "tokens_entrada": despues.tokens_entrada - antes.tokens_entrada,
            "tokens_salida": despues.tokens_salida - antes.tokens_salida,
            "costo_usd": round(despues.costo_usd - antes.costo_usd, 6),
        }

    def anotar_salida(self, tipo: str, texto: str, motivo: str | None) -> None:
        self.salida = {"tipo": tipo, "motivo": motivo, "respuesta": _recortar(texto)}

    def a_dict(self) -> dict[str, Any]:
        return asdict(self)


class Auditoria:
    """Escribe y lee el archivo JSONL. `ruta=None` la desactiva (útil en pruebas)."""

    def __init__(self, ruta: Path | str | None = RUTA_POR_DEFECTO) -> None:
        self.ruta = Path(ruta) if ruta else None
        self._candado = threading.Lock()  # la API puede atender consultas a la vez

    def escribir(self, ejecucion: Ejecucion) -> None:
        if self.ruta is None:
            return
        linea = json.dumps(ejecucion.a_dict(), ensure_ascii=False, default=str)
        with self._candado:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            with self.ruta.open("a", encoding="utf-8") as archivo:
                archivo.write(linea + "\n")

    def leer(self, ultimas: int = 20) -> list[dict[str, Any]]:
        """Las últimas ejecuciones, la más reciente primero (para el panel de la web)."""
        if self.ruta is None or not self.ruta.exists():
            return []
        lineas = self.ruta.read_text(encoding="utf-8").splitlines()
        return [json.loads(linea) for linea in reversed(lineas[-ultimas:]) if linea.strip()]
