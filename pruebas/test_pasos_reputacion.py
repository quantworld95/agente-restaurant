"""F6 · Pasos en código de la cadena: priorizar (orden y foco), comparar, qué ataca el plan,
compuerta «¿plan válido?» y que el resumen no reciba números. Sin modelo ni red.

Mangos Restaurante (102): [2] demora, [8] demora + comida rica, [6] comida rica y ambiente.
Cala Restaurante (202): [1] «El ceviche excelente.», [2] «El baño estaba sucio.».
"""

import re

import pytest

from agente.agregador import armar_tablas
from agente.compuertas import verificar_hallazgos
from agente.extractores import ResultadoExtractor
from agente.modelos_reputacion import ASPECTOS, Accion, Mencion, PlanAccion
from agente.pasos_reputacion import (
    EntradaCadena,
    comparar,
    etiqueta_general,
    mensaje_plan,
    mensaje_resumen,
    priorizar,
    verificar_plan,
)
from agente.servicio_sentimiento import Restaurante


@pytest.fixture
def mangos(servicio):
    return servicio.analizar(Restaurante(id=102, nombre="Mangos Restaurante"))


@pytest.fixture
def cala(servicio):
    return servicio.analizar(Restaurante(id=202, nombre="Cala Restaurante"))


def m(resena, tipo, cita):
    return Mencion(resena=resena, tipo=tipo, cita=cita)


def ext(id_restaurante, aspecto, *menciones):
    return ResultadoExtractor(id_restaurante, aspecto, list(menciones))


MANGOS = [
    ext(102, "demora", m(2, "queja", "Esperamos casi una hora"), m(8, "queja", "Servicio lento")),
    ext(102, "comida", m(6, "elogio", "La comida rica"), m(8, "elogio", "la comida rica")),
    ext(102, "atencion", m(3, "queja", "nos atendió de mala gana")),  # una sola: no es hallazgo
]
CALA = [ext(202, "comida", m(1, "elogio", "El ceviche excelente"))]


def verificacion(restaurantes, resultados, foco="general"):
    dados = {(r.id_restaurante, r.aspecto) for r in resultados}
    vacios = [ext(d.restaurante.id, a) for d in restaurantes for a in ASPECTOS if (d.restaurante.id, a) not in dados]
    return verificar_hallazgos(armar_tablas(restaurantes, resultados + vacios), foco)


def prior_de(restaurantes, resultados, foco="general"):
    entrada = EntradaCadena(restaurantes, foco, "¿Cómo me ven?")
    return entrada, priorizar(entrada, verificacion(restaurantes, resultados, foco))


# ---------------------------------------------------------------- priorizar


def test_priorizar_separa_quejas_y_fortalezas_del_dueno(mangos):
    _, p = prior_de([mangos], MANGOS)
    assert [h.aspecto for h in p.quejas] == ["demora"]
    assert [h.aspecto for h in p.fortalezas] == ["comida"]
    assert p.comparacion is None
    assert p.tipo_plan == "queja" and [x.id for x in p.problemas] == ["demora"]


def test_el_foco_pone_su_aspecto_primero_en_la_tabla(mangos):
    _, p = prior_de([mangos], MANGOS, foco="atencion")
    assert p.orden_aspectos[0] == "atencion"
    assert sorted(p.orden_aspectos) == sorted(ASPECTOS)


def test_sin_quejas_el_plan_trabaja_sobre_las_fortalezas(mangos):
    _, p = prior_de([mangos], MANGOS[1:])
    assert p.quejas == []
    assert p.tipo_plan == "elogio" and [x.id for x in p.problemas] == ["comida"]


# ---------------------------------------------------------------- comparar


def test_comparar_usa_el_balance_y_exige_diferencia_minima(mangos, cala):
    c = comparar(verificacion([mangos, cala], MANGOS + CALA).tablas, "general")
    filas = {f.aspecto: f for f in c.filas}
    assert (filas["demora"].balance_dueno, filas["demora"].balance_otro) == (-2, 0)
    assert filas["demora"].mejor == "otro"      # diferencia 2: ventaja de Cala
    assert filas["comida"].mejor == "parejo"    # +2 vs +1: diferencia 1, no alcanza
    assert filas["atencion"].mejor == "parejo"  # −1 vs 0
    assert c.desventajas == ["demora"] and c.ventajas == []


def test_en_comparacion_el_plan_ataca_las_desventajas(mangos, cala):
    entrada, p = prior_de([mangos, cala], MANGOS + CALA)
    assert p.tipo_plan == "desventaja"
    assert [x.id for x in p.problemas] == ["demora"]
    assert "Cala Restaurante" in mensaje_plan(entrada, p)


def test_veredicto_general_moderado_o_claro(mangos, cala):
    c = comparar(verificacion([mangos, cala], MANGOS + CALA).tablas, "general")
    assert c.diferencia == round(mangos.porcentajes["positivo"] - cala.porcentajes["positivo"], 1)
    assert ("moderada" in c.veredicto) == (abs(c.diferencia) < 10)


# -------------------------------------------------- compuerta «¿plan válido?»


def plan(*ids):
    return PlanAccion(acciones=[Accion(id_problema=i, accion=f"hacer {i}", por_que="porque sí") for i in ids])


def test_plan_valido_quita_acciones_sin_problema(mangos):
    _, p = prior_de([mangos], MANGOS)
    v = verificar_plan(plan("demora", "precio"), p)
    assert v.continuar
    assert [a.id_problema for a in v.datos] == ["demora"]
    assert v.avisos == ["Se quitó 1 acción del plan que no correspondía a un problema verificado."]


def test_plan_valido_tolera_tildes_y_mayusculas_y_quita_duplicados(mangos):
    _, p = prior_de([mangos], MANGOS, foco="general")
    v = verificar_plan(plan("Demora", "DEMORA"), p)
    assert [a.id_problema for a in v.datos] == ["demora"]


def test_plan_sin_acciones_validas_no_detiene_la_cadena(mangos):
    _, p = prior_de([mangos], MANGOS)
    v = verificar_plan(plan("limpieza"), p)
    assert v.continuar and v.datos == []
    assert "no se incluye" in v.avisos[0]


def test_sin_plan_no_hay_acciones_ni_avisos(mangos):
    _, p = prior_de([mangos], MANGOS)
    v = verificar_plan(None, p)
    assert v.continuar and v.datos == [] and v.avisos == []


# ---------------------------------------------------------------- resumen


def test_el_resumen_no_recibe_ningun_numero(mangos, cala):
    for restaurantes, resultados in (([mangos], MANGOS), ([mangos, cala], MANGOS + CALA)):
        entrada, p = prior_de(restaurantes, resultados)
        texto = mensaje_resumen(entrada, p)
        assert not re.search(r"\d", texto), texto
        assert "demora" in texto


@pytest.mark.parametrize(
    "neg, pos, etiqueta",
    [(10, 70, "mayoría positiva"), (50, 30, "mayoría negativa"), (30, 40, "opiniones divididas")],
)
def test_etiqueta_general(neg, pos, etiqueta):
    class Datos:
        porcentajes = {"negativo": neg, "neutro": 100 - neg - pos, "positivo": pos}

    assert etiqueta_general(Datos()) == etiqueta


def test_el_prompt_del_resumen_prohibe_numeros_citas_y_saludo():
    from agente.pasos_reputacion import PROMPT_RESUMEN

    assert "NO escribas porcentajes" in PROMPT_RESUMEN and "citas" in PROMPT_RESUMEN
    assert "Sin saludo" in PROMPT_RESUMEN and "usted" in PROMPT_RESUMEN
