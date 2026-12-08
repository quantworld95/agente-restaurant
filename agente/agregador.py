"""Agregador: junta lo que produjeron los extractores en una tabla por aspecto.

Es trabajo mecánico (agrupar, quitar repetidos, contar), así que lo hace el código: es exacto y
no cuesta tokens. El agregador JUNTA; no verifica. Que las citas sean literales y que cada aspecto
tenga suficientes menciones lo decide la compuerta (F5), después.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agente.extractores import ResultadoExtractor
from agente.modelos_reputacion import ASPECTOS, Aspecto, Mencion
from agente.servicio_sentimiento import ResenasClasificadas


@dataclass
class FilaAspecto:
    """Quejas y elogios de un aspecto. El conteo es el número de reseñas distintas."""

    aspecto: Aspecto
    quejas: list[Mencion] = field(default_factory=list)
    elogios: list[Mencion] = field(default_factory=list)
    error: str | None = None  # el extractor de este aspecto falló

    @property
    def n_quejas(self) -> int:
        return len(self.quejas)

    @property
    def n_elogios(self) -> int:
        return len(self.elogios)

    @property
    def sin_datos(self) -> bool:
        return self.error is not None


@dataclass
class TablaAspectos:
    """La tabla de un restaurante: siempre los seis aspectos, en el mismo orden."""

    datos: ResenasClasificadas  # se conserva: la compuerta verifica las citas contra estos textos
    filas: dict[Aspecto, FilaAspecto]

    @property
    def nombre(self) -> str:
        return self.datos.restaurante.nombre


def _sin_repetir(menciones: list[Mencion]) -> list[Mencion]:
    """Una mención por reseña: si el extractor citó dos veces la misma reseña, cuenta una."""
    vistas: set[int] = set()
    unicas = []
    for m in menciones:
        if m.resena not in vistas:
            vistas.add(m.resena)
            unicas.append(m)
    return unicas


def _fila(aspecto: Aspecto, resultado: ResultadoExtractor | None) -> FilaAspecto:
    if resultado is None:
        return FilaAspecto(aspecto, error="no se ejecutó el extractor")
    if resultado.error:
        return FilaAspecto(aspecto, error=resultado.error)
    return FilaAspecto(
        aspecto,
        quejas=_sin_repetir([m for m in resultado.menciones if m.tipo == "queja"]),
        elogios=_sin_repetir([m for m in resultado.menciones if m.tipo == "elogio"]),
    )


def armar_tablas(
    restaurantes: list[ResenasClasificadas], resultados: list[ResultadoExtractor]
) -> list[TablaAspectos]:
    """Una tabla por restaurante (en el mismo orden: el del dueño primero)."""
    por_clave = {(r.id_restaurante, r.aspecto): r for r in resultados}
    return [
        TablaAspectos(
            datos=datos,
            filas={a: _fila(a, por_clave.get((datos.restaurante.id, a))) for a in ASPECTOS},
        )
        for datos in restaurantes
    ]
