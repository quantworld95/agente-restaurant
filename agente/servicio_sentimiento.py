"""Cliente de la API de sentimiento del primer parcial.

Es lo que ejecuta la herramienta `analizar_reputacion`: buscar el restaurante en el catálogo,
traer sus reseñas y clasificarlas en vivo con el modelo entrenado (`POST /predict/batch`).

Decisiones que vienen de cómo está hecha la API (ver PLAN, sección 4):
- La búsqueda se hace aquí, solo por nombre, sin mayúsculas ni tildes. `GET /restaurantes?buscar=`
  también compara con el tipo de comida y es sensible a las tildes.
- Las reseñas se envían como CSV entrecomillado, no como .txt: muchas tienen saltos de línea y en
  un .txt se partirían en varias.
- La API descarta en silencio las filas sin palabras, así que cada resultado se vuelve a emparejar
  con su reseña original por el texto.
- `GET /restaurantes/{id}` ya trae un sentimiento precalculado: se ignora a propósito.

Todo error de red, tiempo o formato se convierte en `ErrorServicio`; el agente lo traduce en la
respuesta `error_servicio` sin inventar datos.
"""

from __future__ import annotations

import csv
import io
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

import httpx

from agente import config

T = TypeVar("T")

CLASES = ("negativo", "neutro", "positivo")
MAX_CARACTERES_API = 2000  # la API recorta cada reseña a este largo antes de clasificar


class ErrorServicio(Exception):
    """La API de sentimiento no respondió o respondió algo inesperado."""


@dataclass(frozen=True)
class Restaurante:
    id: int
    nombre: str
    distrito: str = ""


@dataclass(frozen=True)
class Resena:
    numero: int                    # posición original (1, 2, ...): la usan los extractores y la compuerta
    texto: str                     # texto original completo: contra él se verifican las citas
    sentimiento: str | None        # clase del modelo; None si la API la descartó
    probabilidad: float | None


@dataclass
class ResenasClasificadas:
    restaurante: Restaurante
    resenas: list[Resena]
    modelo: str = ""

    @property
    def clasificadas(self) -> list[Resena]:
        return [r for r in self.resenas if r.sentimiento is not None]

    @property
    def sin_clasificar(self) -> int:
        return len(self.resenas) - len(self.clasificadas)

    @property
    def conteo(self) -> dict[str, int]:
        c = Counter(r.sentimiento for r in self.clasificadas)
        return {clase: c.get(clase, 0) for clase in CLASES}

    @property
    def porcentajes(self) -> dict[str, float]:
        """Porcentaje por clase sobre las reseñas clasificadas (lo calcula el código, no el LLM)."""
        total = len(self.clasificadas) or 1
        return {clase: round(100 * n / total, 1) for clase, n in self.conteo.items()}


@dataclass(frozen=True)
class LlamadaApi:
    """Una llamada a la API, para la auditoría. Se registra una sola vez, ya completa."""

    endpoint: str
    ok: bool
    ms: int
    resumen: str = ""
    error: str = ""


def normalizar_nombre(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples: 'Cebichería  LA Mar' -> 'cebicheria la mar'."""
    sin_tildes = unicodedata.normalize("NFKD", texto)
    sin_tildes = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return " ".join(sin_tildes.lower().split())


def _clave_texto(texto: str) -> str:
    """Cómo queda una reseña en la respuesta de la API: sin espacios en los bordes y recortada."""
    return texto.strip()[:MAX_CARACTERES_API]


def _describir_falla(error: Exception) -> tuple[str, str]:
    """(detalle para la auditoría, mensaje de ErrorServicio) según el tipo de falla."""
    if isinstance(error, httpx.TimeoutException):
        return f"tiempo agotado: {error}", "La API de sentimiento tardó demasiado en responder."
    if isinstance(error, httpx.HTTPStatusError):
        detalle = f"HTTP {error.response.status_code}"
        return detalle, f"La API de sentimiento respondió con error ({detalle})."
    if isinstance(error, httpx.HTTPError):
        return f"sin conexión: {error}", "No se pudo conectar con la API de sentimiento."
    # KeyError, TypeError, ValueError: JSON inválido o campos que no están donde se esperan
    return (
        f"formato inesperado: {type(error).__name__}: {error}",
        "La API de sentimiento devolvió una respuesta con formato inesperado.",
    )


def _archivo_csv(textos: list[str]) -> bytes:
    """CSV entrecomillado con una columna `texto` (las reseñas con saltos de línea no se parten)."""
    archivo = io.StringIO()
    escritor = csv.writer(archivo, quoting=csv.QUOTE_ALL)
    escritor.writerow(["texto"])
    escritor.writerows([t] for t in textos)
    return archivo.getvalue().encode("utf-8")


class ServicioSentimiento:
    """Habla con la API del primer parcial. Guarda un registro de cada llamada para la auditoría.

    Se puede usar con `with ServicioSentimiento() as servicio:` para cerrar la conexión al terminar.
    """

    def __init__(
        self,
        url_base: str | None = None,
        timeout: float = config.TIMEOUT_API_S,
        transporte: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=url_base or config.url_api_sentimiento(),
            timeout=timeout,
            transport=transporte,
        )
        self._catalogo: list[Restaurante] | None = None
        self.registro: list[LlamadaApi] = []

    # ------------------------------------------------------------------ HTTP

    def _pedir(
        self,
        metodo: str,
        ruta: str,
        procesar: Callable[[Any], T],
        resumir: Callable[[T], str],
        **kwargs: Any,
    ) -> T:
        """Hace la petición, procesa el JSON y registra la llamada UNA vez, ya completa.

        Toda falla (red, tiempo, HTTP, JSON o formato al procesar) se registra como error y se
        convierte en ErrorServicio.
        """
        inicio = time.perf_counter()
        endpoint = f"{metodo} {ruta}"
        try:
            respuesta = self._http.request(metodo, ruta, **kwargs)
            respuesta.raise_for_status()
            resultado = procesar(respuesta.json())
        except ErrorServicio as e:
            self._registrar(endpoint, inicio, error=str(e))
            raise
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
            detalle, mensaje = _describir_falla(e)
            self._registrar(endpoint, inicio, error=detalle)
            raise ErrorServicio(mensaje) from e
        self._registrar(endpoint, inicio, resumen=resumir(resultado))
        return resultado

    def _registrar(self, endpoint: str, inicio: float, resumen: str = "", error: str = "") -> None:
        ms = round((time.perf_counter() - inicio) * 1000)
        self.registro.append(LlamadaApi(endpoint, ok=not error, ms=ms, resumen=resumen, error=error))

    # ------------------------------------------------------------ operaciones

    def catalogo(self) -> list[Restaurante]:
        """Todos los restaurantes (sin reseñas). Se pide una sola vez por instancia."""
        if self._catalogo is None:
            self._catalogo = self._pedir(
                "GET",
                "/restaurantes",
                procesar=lambda datos: [
                    Restaurante(id=int(r["id"]), nombre=r["nombre"], distrito=r.get("distrito", ""))
                    for r in datos["restaurantes"]
                ],
                resumir=lambda catalogo: f"{len(catalogo)} restaurantes",
            )
        return self._catalogo

    def buscar(self, nombre: str) -> list[Restaurante]:
        """Restaurantes cuyo nombre contiene `nombre` (sin mayúsculas ni tildes).

        0 resultados = no encontrado; 1 = encontrado; 2 o más = ambiguo (lo decide quien llama).
        Si hay una coincidencia exacta, va primero en la lista.
        """
        buscado = normalizar_nombre(nombre)
        if not buscado:
            return []
        coincidencias = [r for r in self.catalogo() if buscado in normalizar_nombre(r.nombre)]
        return sorted(coincidencias, key=lambda r: normalizar_nombre(r.nombre) != buscado)

    def resenas(self, id_restaurante: int) -> list[str]:
        """Textos originales de las reseñas, en su orden. El sentimiento precalculado se ignora."""
        return self._pedir(
            "GET",
            f"/restaurantes/{id_restaurante}",
            procesar=lambda datos: [r["texto"] for r in datos["resenas"]],
            resumir=lambda textos: f"{len(textos)} reseñas",
        )

    def clasificar(self, textos: list[str]) -> tuple[list[dict | None], str]:
        """Clasifica con `POST /predict/batch`. Devuelve un resultado por texto (None si se descartó)
        y el nombre del modelo usado."""
        if not textos:
            return [], ""

        def resumir(resultado: tuple[list[dict | None], str]) -> str:
            clasificadas = sum(r is not None for r in resultado[0])
            return f"{clasificadas} clasificadas, {len(textos) - clasificadas} descartadas"

        return self._pedir(
            "POST",
            "/predict/batch",
            procesar=lambda datos: (
                self._emparejar(textos, datos["resultados"]),
                datos.get("modelo", ""),
            ),
            resumir=resumir,
            files={"archivo": ("resenas.csv", _archivo_csv(textos), "text/csv")},
        )

    @staticmethod
    def _emparejar(textos: list[str], resultados: list[dict]) -> list[dict | None]:
        """Une cada texto original con su resultado. La API mantiene el orden pero quita las filas
        vacías o sin palabras, así que se avanza en paralelo comparando el texto."""
        alineados: list[dict | None] = []
        j = 0
        for texto in textos:
            if j < len(resultados) and resultados[j]["texto"] == _clave_texto(texto):
                alineados.append(resultados[j])
                j += 1
            else:
                alineados.append(None)
        if j != len(resultados):
            raise ErrorServicio("No se pudo emparejar la clasificación con las reseñas.")
        return alineados

    def analizar(self, restaurante: Restaurante) -> ResenasClasificadas:
        """Reseñas del restaurante clasificadas en vivo por el modelo del primer parcial."""
        textos = self.resenas(restaurante.id)
        resultados, modelo = self.clasificar(textos)
        resenas = [
            Resena(
                numero=i,
                texto=texto,
                sentimiento=r["clase"] if r else None,
                probabilidad=r.get("probabilidad") if r else None,
            )
            for i, (texto, r) in enumerate(zip(textos, resultados), start=1)
        ]
        return ResenasClasificadas(restaurante=restaurante, resenas=resenas, modelo=modelo)

    # ------------------------------------------------------------- conexión

    def disponible(self) -> bool:
        """¿Responde la API? (`GET /health`). No se registra: no es parte de ninguna consulta."""
        try:
            return self._http.get("/health", timeout=2.0).json().get("status") == "ok"
        except (httpx.HTTPError, ValueError, AttributeError):
            return False

    def cerrar(self) -> None:
        self._http.close()

    def __enter__(self) -> ServicioSentimiento:
        return self

    def __exit__(self, *_: object) -> None:
        self.cerrar()
