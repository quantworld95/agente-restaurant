"""Paralelización (seccionamiento): seis extractores, uno por aspecto, leen las mismas reseñas a la vez.

Cada extractor atiende un solo aspecto (comida, atención, precio, demora, ambiente o limpieza).
Las seis extracciones no dependen entre sí, así que el panel las lanza juntas con
`asyncio.gather` y espera a que terminen todas. Con dos restaurantes son doce.

Las reseñas llegan YA clasificadas por el modelo del primer parcial: la etiqueta (positivo,
neutro, negativo) es de la reseña completa. El extractor la usa como contexto, pero juzga solo su
aspecto: una reseña positiva puede traer una queja de precio, y una negativa un elogio del lugar.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass, field
from typing import Any

from agente import config
from agente.modelos_reputacion import ASPECTOS, Aspecto, ExtraccionAspecto, Mencion
from agente.servicio_sentimiento import ResenasClasificadas

DEFINICIONES: dict[Aspecto, str] = {
    "comida": "sabor, calidad, temperatura, presentación y variedad de los platos y bebidas",
    "atencion": "trato, amabilidad y disposición del personal (mozos, anfitriones, cajeros)",
    "precio": "costo, relación calidad-precio y tamaño de las porciones respecto a lo que se paga",
    "demora": "tiempo de espera, lentitud del servicio, de los platos o de la cuenta",
    "ambiente": "local, decoración, vista, ubicación, música, ruido y comodidad",
    "limpieza": "higiene del local, la vajilla, las mesas y los baños",
}

PROMPT_EXTRACTOR = """\
Lees reseñas de clientes de un restaurante. Cada reseña trae su número entre corchetes y, entre \
paréntesis, el sentimiento GENERAL que predijo un modelo de clasificación para la reseña completa.

Tu único aspecto es {aspecto}: {definicion}.
Los demás aspectos los revisan otros extractores; ignóralos.

Para cada reseña que hable de tu aspecto, indica:
- resena: su número.
- tipo: "queja" o "elogio" SOBRE TU ASPECTO. Juzga solo lo que dice de tu aspecto, no el sentimiento \
general: una reseña positiva puede tener una queja de tu aspecto, y una negativa, un elogio.
- cita: una frase copiada EXACTAMENTE de esa reseña (máximo 15 palabras, mismas palabras, tildes y \
errores de escritura; sin comillas ni "…").

Si una reseña elogia y también se queja de tu aspecto, devuelve las dos menciones.
No inventes nada. Si ninguna reseña habla de tu aspecto, devuelve la lista vacía."""

MAX_TOKENS_EXTRACTOR = 6000  # incluye el razonamiento adaptativo


def formatear_resenas(datos: ResenasClasificadas) -> str:
    """Una reseña por línea: `[número] (sentimiento) texto`.

    Se omiten las que la API no pudo clasificar, y los saltos de línea se cambian por espacios
    (la compuerta compara las citas ignorando esas diferencias de espacios).
    """
    return "\n".join(
        f"[{r.numero}] ({r.sentimiento}) {' '.join(r.texto.split())}" for r in datos.clasificadas
    )


@dataclass
class ResultadoExtractor:
    """Lo que dejó un extractor: sus menciones, cuánto tardó y, si falló, el error."""

    id_restaurante: int
    aspecto: Aspecto
    menciones: list[Mencion] = field(default_factory=list)
    segundos: float = 0.0
    error: str | None = None


@dataclass
class ResultadoPanel:
    """Todas las extracciones y el tiempo total (para comparar paralelo contra serie)."""

    resultados: list[ResultadoExtractor]
    segundos: float
    en_serie: bool

    @property
    def suma_individual(self) -> float:
        """Lo que habría tardado en serie: la suma de los tiempos de cada extractor."""
        return sum(r.segundos for r in self.resultados)

    @property
    def fallidos(self) -> list[ResultadoExtractor]:
        return [r for r in self.resultados if r.error]


class Extractor:
    """Un extractor especializado: una llamada al modelo rápido con su aspecto y su definición."""

    def __init__(self, aspecto: Aspecto, cliente: Any) -> None:
        self.aspecto = aspecto
        self.cliente = cliente

    @property
    def sistema(self) -> str:
        return PROMPT_EXTRACTOR.format(aspecto=self.aspecto, definicion=DEFINICIONES[self.aspecto])

    async def extraer(self, datos: ResenasClasificadas, resenas: str) -> ResultadoExtractor:
        """Extrae las menciones de su aspecto y mide cuánto tardó.

        No atrapa excepciones: decidir qué hacer si falla es tarea del panel.
        """
        inicio = time.perf_counter()
        respuesta = await self.cliente.aestructurado(
            ExtraccionAspecto,
            f"Reseñas de {datos.restaurante.nombre}:\n\n{resenas}",
            sistema=self.sistema,
            modelo=self.cliente.config.modelo_rapido,
            esfuerzo="low",
            max_tokens=MAX_TOKENS_EXTRACTOR,
        )
        return ResultadoExtractor(
            id_restaurante=datos.restaurante.id,
            aspecto=self.aspecto,
            menciones=respuesta.menciones,
            segundos=time.perf_counter() - inicio,
        )


Tarea = tuple[Extractor, ResenasClasificadas, str]  # extractor, restaurante, reseñas ya formateadas


class PanelExtractores:
    """Lanza los seis extractores por restaurante en paralelo (o en fila, para comparar tiempos)."""

    def __init__(self, cliente: Any, concurrencia: int = config.MAX_PARALELO) -> None:
        self.extractores = [Extractor(aspecto, cliente) for aspecto in ASPECTOS]
        # El semáforo limita cuántas llamadas hay en vuelo a la vez (cuotas de la API).
        self.limite = asyncio.Semaphore(concurrencia)

    def _tareas(self, restaurantes: list[ResenasClasificadas]) -> list[Tarea]:
        tareas: list[Tarea] = []
        for datos in restaurantes:
            resenas = formatear_resenas(datos)  # se arma una vez por restaurante
            tareas.extend((extractor, datos, resenas) for extractor in self.extractores)
        return tareas

    async def extraer(self, restaurantes: list[ResenasClasificadas]) -> ResultadoPanel:
        """Corre todas las extracciones a la vez; el fallo de una no tumba a las demás."""

        async def con_limite(extractor: Extractor, datos: ResenasClasificadas, resenas: str):
            async with self.limite:
                return await extractor.extraer(datos, resenas)

        tareas = self._tareas(restaurantes)
        inicio = time.perf_counter()
        # return_exceptions=True: una excepción vuelve como valor en su posición
        # en vez de cancelar el gather completo.
        valores = await asyncio.gather(*(con_limite(*t) for t in tareas), return_exceptions=True)
        resultados = [_a_resultado(t, v) for t, v in zip(tareas, valores)]
        return ResultadoPanel(resultados, time.perf_counter() - inicio, en_serie=False)

    async def extraer_en_serie(self, restaurantes: list[ResenasClasificadas]) -> ResultadoPanel:
        """Las mismas extracciones, una tras otra: sirve para medir cuánto se gana en paralelo."""
        inicio = time.perf_counter()
        resultados = []
        for tarea in self._tareas(restaurantes):
            extractor, datos, resenas = tarea
            try:
                valor: ResultadoExtractor | BaseException = await extractor.extraer(datos, resenas)
            except Exception as error:
                valor = error
            resultados.append(_a_resultado(tarea, valor))
        return ResultadoPanel(resultados, time.perf_counter() - inicio, en_serie=True)


def _a_resultado(tarea: Tarea, valor: ResultadoExtractor | BaseException) -> ResultadoExtractor:
    """Convierte una excepción en un resultado vacío que dice qué extractor falló y por qué."""
    if isinstance(valor, BaseException):
        extractor, datos, _ = tarea
        return ResultadoExtractor(
            id_restaurante=datos.restaurante.id,
            aspecto=extractor.aspecto,
            error=f"{type(valor).__name__}: {valor}",
        )
    return valor


class CacheExtraccion:
    """Guarda lo que extrajeron los seis extractores de cada restaurante mientras el proceso vive.

    Volver a preguntar por el mismo restaurante (por ejemplo, con otro foco) reutiliza la
    extracción: misma tabla, sin gastar llamadas y sin la pequeña variación entre ejecuciones.
    La clave es el id + una huella del texto de las reseñas: si cambian, se extrae de nuevo.
    Solo se guarda una extracción completa (si algún extractor falló, se reintenta la próxima vez).
    Es una caché de cálculo; la conversación sigue viajando con el frontend.
    """

    def __init__(self) -> None:
        self._guardadas: dict[tuple[int, str], list[ResultadoExtractor]] = {}

    @staticmethod
    def clave(datos: ResenasClasificadas) -> tuple[int, str]:
        huella = hashlib.sha256(formatear_resenas(datos).encode("utf-8")).hexdigest()[:16]
        return datos.restaurante.id, huella

    def obtener(self, datos: ResenasClasificadas) -> list[ResultadoExtractor] | None:
        return self._guardadas.get(self.clave(datos))

    def guardar(self, datos: ResenasClasificadas, resultados: list[ResultadoExtractor]) -> None:
        propios = [r for r in resultados if r.id_restaurante == datos.restaurante.id]
        if len(propios) == len(ASPECTOS) and not any(r.error for r in propios):
            self._guardadas[self.clave(datos)] = propios

    def __len__(self) -> int:
        return len(self._guardadas)
