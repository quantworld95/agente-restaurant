"""F7 · Auditoría: una línea JSON por ejecución, legible y acumulable. Sin red."""

import json
from types import SimpleNamespace

from agente.auditoria import Auditoria, Ejecucion
from agente.decisor import Decision
from agente.modelos_reputacion import ArgsAnalizar
from agente.servicio_sentimiento import LlamadaApi


def test_una_linea_por_ejecucion_y_se_acumulan(tmp_path):
    ruta = tmp_path / "sub" / "ejecuciones.jsonl"
    auditoria = Auditoria(ruta)
    for _ in range(3):
        auditoria.escribir(Ejecucion())
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 3
    assert all(json.loads(x)["id_ejecucion"] for x in lineas)


def test_leer_devuelve_las_ultimas_primero(tmp_path):
    auditoria = Auditoria(tmp_path / "e.jsonl")
    ids = []
    for _ in range(5):
        ej = Ejecucion()
        ids.append(ej.id_ejecucion)
        auditoria.escribir(ej)
    assert [e["id_ejecucion"] for e in auditoria.leer(ultimas=2)] == [ids[4], ids[3]]


def test_desactivada_no_escribe(tmp_path):
    auditoria = Auditoria(None)
    auditoria.escribir(Ejecucion())
    assert auditoria.leer() == []


def test_caracteres_en_espanol_sin_escapar(tmp_path):
    ruta = tmp_path / "e.jsonl"
    ej = Ejecucion()
    ej.anotar_salida("texto", "¿Cuál es su restaurante? Atención y limpieza.", None)
    Auditoria(ruta).escribir(ej)
    assert "¿Cuál" in ruta.read_text(encoding="utf-8")


def test_anotar_decision_api_costo_y_salida_recortada():
    ej = Ejecucion()
    ej.anotar_decision(Decision(
        ruta="analizar_reputacion",
        args=ArgsAnalizar(restaurantes=["Mangos Restaurante"], foco="precio"),
        razonamiento=["El dueño pide el precio."],
    ))
    ej.anotar_api([LlamadaApi("GET /restaurantes", ok=True, ms=12, resumen="6 restaurantes"),
                   LlamadaApi("POST /predict/batch", ok=False, ms=10000, error="timeout")])
    antes = SimpleNamespace(llamadas=1, tokens_entrada=100, tokens_salida=10, costo_usd=0.001)
    despues = SimpleNamespace(llamadas=9, tokens_entrada=900, tokens_salida=90, costo_usd=0.015)
    ej.anotar_costo(antes, despues)
    ej.anotar_salida("informe", "x" * 1000, None)

    d = ej.a_dict()
    assert d["decision"]["foco"] == "precio" and d["decision"]["restaurantes"] == ["Mangos Restaurante"]
    assert d["api"][1] == {"endpoint": "POST /predict/batch", "ok": False, "ms": 10000, "resumen": "timeout"}
    assert d["costo"] == {"llamadas_modelo": 8, "tokens_entrada": 800, "tokens_salida": 80, "costo_usd": 0.014}
    assert len(d["salida"]["respuesta"]) == 301


def test_decision_con_argumentos_invalidos_anota_error():
    ej = Ejecucion()
    ej.anotar_decision(Decision(ruta="respuesta_directa", motivo="argumentos_invalidos", error="3 restaurantes"))
    assert ej.errores == ["argumentos_invalidos: 3 restaurantes"]
