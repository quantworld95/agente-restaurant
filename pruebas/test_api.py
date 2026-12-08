"""F9 · API del agente (:8001) con TestClient: el Analista usa ClienteGuion y la API falsa."""

import pytest
from fastapi.testclient import TestClient

from agente.agente import Analista
from agente.auditoria import Auditoria
from api import crear_app
from pruebas.guiones import guion, pide


@pytest.fixture
def cliente_http(servicio, tmp_path):
    def crear(cliente_llm):
        analista = Analista(cliente_llm, servicio, auditoria=Auditoria(tmp_path / "e.jsonl"))
        return TestClient(crear_app(analista))

    return crear


def test_post_agente_devuelve_informe_y_ejecucion(cliente_http):
    with cliente_http(guion(pide("Mangos Restaurante"))) as http:
        r = http.post("/agente", json={"mensaje": "¿Cómo está Mangos Restaurante?"})
    assert r.status_code == 200
    datos = r.json()
    assert datos["tipo"] == "informe"
    assert datos["markdown"].startswith("# Reputación de Mangos Restaurante")
    assert datos["ejecucion"]["id_ejecucion"] == datos["id_ejecucion"]
    assert datos["ejecucion"]["costo"]["llamadas_modelo"] == 9
    assert datos["datos"]["tipo"] == "individual"
    assert datos["datos"]["restaurantes"][0]["nombre"] == "Mangos Restaurante"


def test_flujo_ambiguo_con_el_pendiente_que_reenvia_el_frontend(cliente_http):
    with cliente_http(guion(pide("Mangos"))) as http:
        pregunta = http.post("/agente", json={"mensaje": "¿Cómo está Mangos?"}).json()
        assert pregunta["tipo"] == "pregunta"
        historial = [{"rol": "dueno", "texto": "¿Cómo está Mangos?"}, {"rol": "agente", "texto": pregunta["markdown"]}]
        r = http.post("/agente", json={
            "mensaje": "Mangos Restaurante", "historial": historial, "pendiente": pregunta["pendiente"],
        }).json()
    assert r["tipo"] == "informe" and r["pendiente"] is None
    assert r["ejecucion"]["decision"]["origen"] == "pendiente"


def test_mensaje_largo_no_da_422_sino_respuesta_del_agente(cliente_http):
    with cliente_http(guion()) as http:
        r = http.post("/agente", json={"mensaje": "x" * 600})
    assert r.status_code == 200
    assert r.json()["motivo"] == "entrada_invalida"
    assert r.json()["datos"] is None  # sin informe: la web muestra el texto


def test_cuerpo_mal_formado_da_422(cliente_http):
    with cliente_http(guion()) as http:
        assert http.post("/agente", json={"texto": "falta mensaje"}).status_code == 422


def test_ejecuciones_las_ultimas_primero(cliente_http):
    with cliente_http(guion()) as http:
        for mensaje in ("", "!!!", "a" * 501):
            http.post("/agente", json={"mensaje": mensaje})
        datos = http.get("/agente/ejecuciones", params={"ultimas": 2}).json()
    assert datos["total"] == 2
    assert [e["entrada"]["validacion"] for e in datos["ejecuciones"]] == ["muy_largo", "sin_texto"]


def test_salud_informa_la_api_de_sentimiento(cliente_http, api_falsa):
    with cliente_http(guion()) as http:
        assert http.get("/agente/salud").json()["api_sentimiento"] == "ok"
        api_falsa.caida = True
        datos = http.get("/agente/salud").json()
    assert datos["status"] == "ok" and datos["api_sentimiento"] == "sin_conexion"
    assert datos["tope_llamadas"] == 15


def test_cors_permite_el_frontend(cliente_http):
    with cliente_http(guion()) as http:
        r = http.options("/agente", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
        })
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
