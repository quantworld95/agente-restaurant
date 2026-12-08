"""Compuerta «¿hallazgos verificados?»: control con código entre el paso 1 y el resto de la cadena.

Los extractores (Haiku) son lo único generado por el LLM que llega al dueño como dato: citas y
conteos. En una medición sobre 537 menciones reales, 2 citas no estaban en la reseña indicada
(una parafraseada y otra tomada de otra reseña) y 4 aspectos tenían una sola mención. Esta
compuerta lo detecta sin LLM y sin costo de tokens:

1. La reseña citada existe y fue clasificada por el modelo del primer parcial.
2. La cita está, literal, en ESA reseña (se toleran mayúsculas, espacios y comillas).
3. El código vuelve a contar con lo que sobrevivió.
4. Un hallazgo (aspecto + queja/elogio) necesita al menos MIN_MENCIONES reseñas distintas.
5. Si no queda ningún hallazgo, la cadena se detiene: no hay diagnóstico que hacer.

No modifica las tablas que recibe: arma tablas nuevas, así la auditoría conserva lo que dijo el
LLM y lo que quedó.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from agente import config
from agente.agregador import FilaAspecto, TablaAspectos
from agente.modelos_reputacion import ASPECTOS, NOMBRE_ASPECTO, Aspecto, Foco, Mencion

COMILLAS = "\"'«»“”‘’…"
PUNTUACION_FINAL = ".,;:!¡?¿"

MENSAJE_SIN_HALLAZGOS = (
    "Las reseñas no tienen suficientes menciones concretas (comida, atención, precio, demora, "
    "ambiente o limpieza) para un diagnóstico por aspecto."
)

MotivoDescarte = Literal["resena_inexistente", "cita_no_literal"]
TipoMencion = Literal["queja", "elogio"]


# ------------------------------------------------------------ comparar citas


def normalizar(texto: str) -> str:
    """Minúsculas y espacios simples (los saltos de línea cuentan como espacio)."""
    return " ".join(texto.split()).lower()


def _limpiar_cita(cita: str) -> str:
    """Quita comillas y «…» de los bordes y la puntuación final; luego normaliza."""
    limpia = cita.strip().strip(COMILLAS).strip().rstrip(PUNTUACION_FINAL + COMILLAS).strip()
    return normalizar(limpia)


def cita_literal(cita: str, texto: str) -> bool:
    """¿La cita está, palabra por palabra, dentro del texto?

    Se toleran mayúsculas, espacios, comillas y la puntuación final de la cita. No se toleran
    palabras cambiadas, tildes distintas ni faltas corregidas.
    """
    limpia = _limpiar_cita(cita)
    return bool(limpia) and limpia in normalizar(texto)


# ------------------------------------------------------------------ resultado


@dataclass(frozen=True)
class Hallazgo:
    """Un aspecto con queja o elogio respaldado por al menos MIN_MENCIONES reseñas verificadas."""

    id_restaurante: int
    restaurante: str
    aspecto: Aspecto
    tipo: TipoMencion
    menciones: tuple[Mencion, ...]

    @property
    def n(self) -> int:
        return len(self.menciones)


@dataclass(frozen=True)
class Descarte:
    """Una mención que no pasó la compuerta, con su motivo (para la auditoría)."""

    restaurante: str
    aspecto: Aspecto
    mencion: Mencion
    motivo: MotivoDescarte


@dataclass
class ResultadoVerificacion:
    continuar: bool
    tablas: list[TablaAspectos]                 # solo menciones verificadas, recontadas
    hallazgos: list[Hallazgo] = field(default_factory=list)
    descartes: list[Descarte] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    motivo: str = ""                            # "sin_hallazgos" si se detuvo
    mensaje: str = ""                           # qué se le dice al dueño si se detuvo


# -------------------------------------------------------------- la compuerta


def _validas(
    menciones: list[Mencion],
    textos: dict[int, str],
    restaurante: str,
    aspecto: Aspecto,
    descartes: list[Descarte],
) -> list[Mencion]:
    """Reglas 1 y 2: la reseña existe y la cita está en ella. Lo demás va a `descartes`."""
    validas = []
    for m in menciones:
        if m.resena not in textos:
            descartes.append(Descarte(restaurante, aspecto, m, "resena_inexistente"))
        elif not cita_literal(m.cita, textos[m.resena]):
            descartes.append(Descarte(restaurante, aspecto, m, "cita_no_literal"))
        else:
            validas.append(m)
    return validas


def _verificar_tabla(
    tabla: TablaAspectos, minimo: int, descartes: list[Descarte], avisos: list[str]
) -> tuple[TablaAspectos, list[Hallazgo]]:
    """Reglas 1 a 4 sobre un restaurante, contra SUS propias reseñas."""
    textos = {r.numero: r.texto for r in tabla.datos.clasificadas}
    filas: dict[Aspecto, FilaAspecto] = {}
    hallazgos: list[Hallazgo] = []

    for aspecto, fila in tabla.filas.items():
        if fila.sin_datos:
            avisos.append(f"No se pudo analizar el aspecto {NOMBRE_ASPECTO[aspecto]} de {tabla.nombre}.")
            filas[aspecto] = FilaAspecto(aspecto, error=fila.error)
            continue

        nueva = FilaAspecto(
            aspecto,
            quejas=_validas(fila.quejas, textos, tabla.nombre, aspecto, descartes),
            elogios=_validas(fila.elogios, textos, tabla.nombre, aspecto, descartes),
        )
        filas[aspecto] = nueva
        for tipo, menciones in (("queja", nueva.quejas), ("elogio", nueva.elogios)):
            if len(menciones) >= minimo:
                hallazgos.append(
                    Hallazgo(tabla.datos.restaurante.id, tabla.nombre, aspecto, tipo, tuple(menciones))
                )

    return TablaAspectos(datos=tabla.datos, filas=filas), hallazgos


def _aviso_foco(foco: Foco, hallazgos: list[Hallazgo]) -> str | None:
    """Si el dueño preguntó por algo que no quedó respaldado, se le avisa (sin detener)."""
    if foco in ASPECTOS and not any(h.aspecto == foco for h in hallazgos):
        return f"No hay suficientes menciones sobre {NOMBRE_ASPECTO[foco]} para sacar conclusiones."
    if foco == "quejas" and not any(h.tipo == "queja" for h in hallazgos):
        return "No hay quejas respaldadas por al menos dos reseñas."
    if foco == "fortalezas" and not any(h.tipo == "elogio" for h in hallazgos):
        return "No hay fortalezas respaldadas por al menos dos reseñas."
    return None


def verificar_hallazgos(
    tablas: list[TablaAspectos], foco: Foco = "general", minimo: int = config.MIN_MENCIONES
) -> ResultadoVerificacion:
    """La compuerta: verifica, recuenta, arma los hallazgos y decide si la cadena sigue."""
    descartes: list[Descarte] = []
    avisos: list[str] = []
    verificadas: list[TablaAspectos] = []
    hallazgos: list[Hallazgo] = []

    for tabla in tablas:
        verificada, propios = _verificar_tabla(tabla, minimo, descartes, avisos)
        verificadas.append(verificada)
        hallazgos.extend(propios)

    if descartes:
        n = len(descartes)
        avisos.insert(
            0,
            "Se descartó 1 cita que no coincidía con el texto de la reseña."
            if n == 1
            else f"Se descartaron {n} citas que no coincidían con el texto de la reseña.",
        )

    # Regla 5: sin ningún hallazgo no hay diagnóstico (el plan tendría que inventarlo)
    if not hallazgos:
        return ResultadoVerificacion(
            continuar=False,
            tablas=verificadas,
            descartes=descartes,
            avisos=avisos,
            motivo="sin_hallazgos",
            mensaje=MENSAJE_SIN_HALLAZGOS,
        )

    if aviso := _aviso_foco(foco, hallazgos):
        avisos.append(aviso)
    return ResultadoVerificacion(
        continuar=True, tablas=verificadas, hallazgos=hallazgos, descartes=descartes, avisos=avisos
    )
