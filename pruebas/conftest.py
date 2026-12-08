"""Piezas compartidas por las pruebas: una API de sentimiento falsa, sin red.

`pytest.ini` ya hace importables `comun` y `agente` (pythonpath = .).

La API falsa imita lo que hace la real (sentimientoAnalisisv6/api):
- GET /restaurantes          → listado sin reseñas
- GET /restaurantes/{id}     → detalle con reseñas (y un sentimiento precalculado que hay que ignorar)
- POST /predict/batch        → lee el CSV subido, quita bordes, descarta filas sin palabras y clasifica
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

import httpx
import pytest

from agente.servicio_sentimiento import ServicioSentimiento

DATOS = Path(__file__).resolve().parent / "datos"


def cargar_catalogo() -> list[dict]:
    return json.loads((DATOS / "restaurantes.json").read_text(encoding="utf-8"))


def clasificar_falso(texto: str) -> str:
    """Regla fija para que las pruebas sean predecibles (no es el modelo real)."""
    t = texto.lower()
    if any(p in t for p in ("mal", "lento", "caro", "esperamos", "sucio", "frío")):
        return "negativo"
    if any(p in t for p in ("rico", "rica", "buenísimo", "excelente", "increíble", "amable")):
        return "positivo"
    return "neutro"


def _archivo_subido(peticion: httpx.Request) -> str:
    """Saca el contenido del archivo de una petición multipart (lo que hace UploadFile)."""
    limite = peticion.headers["content-type"].split("boundary=")[1].encode()
    for parte in peticion.content.split(b"--" + limite):
        if b"filename=" in parte:
            cuerpo = parte.split(b"\r\n\r\n", 1)[1]
            return cuerpo.removesuffix(b"\r\n").decode("utf-8-sig")
    raise AssertionError("la petición no trae archivo")


class ApiFalsa:
    """Responde como la API real. `caida=True` simula que está apagada; `estado` fuerza un error HTTP."""

    def __init__(self, catalogo: list[dict] | None = None) -> None:
        self.catalogo = {r["id"]: r for r in (catalogo or cargar_catalogo())}
        self.caida = False
        self.estado: int | None = None
        self.peticiones: list[str] = []

    def __call__(self, peticion: httpx.Request) -> httpx.Response:
        ruta = peticion.url.path
        self.peticiones.append(f"{peticion.method} {ruta}")
        if self.caida:
            raise httpx.ConnectError("conexión rechazada", request=peticion)
        if self.estado:
            return httpx.Response(self.estado, json={"detail": "error forzado"})

        if peticion.method == "GET" and ruta == "/health":
            return httpx.Response(200, json={"status": "ok", "modelo": "modelo-falso"})

        if peticion.method == "GET" and ruta == "/restaurantes":
            lista = [{k: v for k, v in r.items() if k != "resenas"} for r in self.catalogo.values()]
            return httpx.Response(200, json={"total": len(lista), "restaurantes": lista})

        if peticion.method == "GET" and (m := re.fullmatch(r"/restaurantes/(\d+)", ruta)):
            r = self.catalogo.get(int(m.group(1)))
            if r is None:
                return httpx.Response(404, json={"detail": "restaurante no encontrado"})
            # La API real agrega un sentimiento precalculado: el agente debe ignorarlo
            resenas = [{**res, "sentimiento": "positivo"} for res in r["resenas"]]
            return httpx.Response(200, json={**r, "resenas": resenas})

        if peticion.method == "POST" and ruta == "/predict/batch":
            filas = [f["texto"].strip() for f in csv.DictReader(io.StringIO(_archivo_subido(peticion)))]
            validas = [f[:2000] for f in filas if f and re.search(r"[a-záéíóúñ]", f.lower())]
            resultados = [
                {"texto": t, "clase": clasificar_falso(t), "probabilidad": 0.9} for t in validas
            ]
            return httpx.Response(
                200,
                json={
                    "total": len(resultados),
                    "descartadas": len([f for f in filas if f]) - len(validas),
                    "resultados": resultados,
                    "modelo": "modelo-falso",
                },
            )

        return httpx.Response(404, json={"detail": "ruta no existe"})


@pytest.fixture
def api_falsa() -> ApiFalsa:
    return ApiFalsa()


@pytest.fixture
def servicio(api_falsa: ApiFalsa) -> ServicioSentimiento:
    return ServicioSentimiento(url_base="http://api-falsa", transporte=httpx.MockTransport(api_falsa))
