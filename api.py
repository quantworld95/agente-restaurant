"""API del agente (puerto 8001): la usa la pestaña «Agente» del frontend del proyecto base.

    POST /agente                  consulta del dueño → respuesta + detalle de la ejecución
    GET  /agente/ejecuciones      últimas líneas de la auditoría (salidas/ejecuciones.jsonl)
    GET  /agente/salud            ¿está el agente? ¿responde la API de sentimiento (:8000)?

Levantar (con la API de sentimiento del primer parcial ya corriendo en :8000):

    python -m uvicorn api:app --port 8001

El backend no guarda la conversación: el frontend envía el historial y el pendiente en cada
consulta. Hay un solo Analista (comparte la caché de extracción) y atiende una consulta a la
vez, para que la auditoría de cada una no se mezcle con la de otra.
"""

from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

from agente import config
from agente.agente import Analista, RespuestaAgente
from agente.auditoria import Auditoria
from agente.modelos_reputacion import Consulta

ORIGENES = ["http://localhost:5173", "http://127.0.0.1:5173"]  # el frontend (Vite)


def _analista_real() -> Analista:
    from comun import ClienteLLM, cargar_config
    from agente.servicio_sentimiento import ServicioSentimiento

    return Analista(ClienteLLM(cargar_config(config.RAIZ)), ServicioSentimiento(), auditoria=Auditoria())


def crear_app(analista: Analista | None = None) -> FastAPI:
    """Arma la API. Las pruebas pasan un Analista con ClienteGuion y la API falsa."""

    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI):
        app.state.analista = analista or _analista_real()
        yield
        app.state.analista.servicio.cerrar()

    app = FastAPI(title="Analista de reputación", version="1.0", lifespan=ciclo_de_vida)
    app.add_middleware(CORSMiddleware, allow_origins=ORIGENES, allow_methods=["*"], allow_headers=["*"])
    candado = threading.Lock()

    @app.post("/agente", response_model=RespuestaAgente)
    def consultar(consulta: Consulta) -> RespuestaAgente:
        """Una consulta del dueño. La longitud del mensaje la valida el agente (no da 422)."""
        with candado:
            return app.state.analista.responder(consulta)

    @app.get("/agente/ejecuciones")
    def ejecuciones(ultimas: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
        lista = app.state.analista.auditoria.leer(ultimas)
        return {"total": len(lista), "ejecuciones": lista}

    @app.get("/agente/salud")
    def salud() -> dict[str, Any]:
        a: Analista = app.state.analista
        return {
            "status": "ok",
            "api_sentimiento": "ok" if a.servicio.disponible() else "sin_conexion",
            "modelos": {"decisor_extractores_resumen": a.cliente.config.modelo_rapido, "plan": a.cliente.config.modelo},
            "tope_llamadas": a.tope,
        }

    return app


app = crear_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001)
