"""F4 · Extractores por aspecto en paralelo. El modelo se reemplaza por ClienteGuion (sin red)."""

import asyncio
import re
import time
from types import SimpleNamespace

import pytest

from comun.pruebas import ClienteGuion
from agente.extractores import (
    DEFINICIONES,
    PROMPT_EXTRACTOR,
    PanelExtractores,
    formatear_resenas,
)
from agente.modelos_reputacion import ASPECTOS, ExtraccionAspecto
from agente.servicio_sentimiento import Restaurante


@pytest.fixture
def mangos(servicio):
    return servicio.analizar(Restaurante(id=102, nombre="Mangos Restaurante"))


@pytest.fixture
def cala(servicio):
    return servicio.analizar(Restaurante(id=202, nombre="Cala Restaurante"))


def aspecto_de(opciones) -> str:
    return re.search(r"Tu único aspecto es (\w+)", opciones["sistema"]).group(1)


def responder(tipo, mensajes, opciones):
    """Contesta según el aspecto del prompt, porque en paralelo el orden de llegada no es fijo."""
    aspecto = aspecto_de(opciones)
    if aspecto == "demora":
        return {"menciones": [
            {"resena": 2, "tipo": "queja", "cita": "Esperamos casi una hora por los platos"},
            {"resena": 8, "tipo": "queja", "cita": "Servicio lento"},
        ]}
    if aspecto == "comida":
        # [8] es negativa para el modelo, pero sobre la comida es un elogio
        return {"menciones": [{"resena": 8, "tipo": "elogio", "cita": "la comida rica"}]}
    return {"menciones": []}


def extraer(cliente, restaurantes, en_serie=False, concurrencia=6):
    panel = PanelExtractores(cliente, concurrencia=concurrencia)
    return asyncio.run(panel.extraer_en_serie(restaurantes) if en_serie else panel.extraer(restaurantes))


# ---------------------------------------------------------------- formato


def test_formato_numera_y_pone_el_sentimiento_del_modelo(mangos):
    lineas = formatear_resenas(mangos).splitlines()

    assert lineas[0] == "[1] (positivo) El lomo saltado estaba buenísimo y la vista al mar es increíble."
    assert lineas[1] == "[2] (negativo) Esperamos casi una hora por los platos."


def test_formato_omite_las_no_clasificadas_y_quita_saltos_de_linea(mangos):
    texto = formatear_resenas(mangos)

    assert len(texto.splitlines()) == 7  # 8 reseñas, 1 descartada por la API
    assert "[4]" not in texto
    assert "[3] (negativo) El mozo nos atendió de mala gana. No volvemos." in texto
    assert "[5] (negativo) Muy caro para lo poco que sirven." in texto  # sin espacios de borde


# ---------------------------------------------------------------- prompts


def test_prompt_pide_juzgar_el_aspecto_y_no_el_sentimiento_general():
    assert "no el sentimiento general" in PROMPT_EXTRACTOR
    assert "EXACTAMENTE" in PROMPT_EXTRACTOR
    assert set(DEFINICIONES) == set(ASPECTOS)


def test_seis_llamadas_a_haiku_una_por_aspecto(mangos):
    cliente = ClienteGuion(responder=responder)
    panel = extraer(cliente, [mangos])

    assert len(cliente.llamadas) == 6
    assert sorted(aspecto_de(ll) for ll in cliente.llamadas) == sorted(ASPECTOS)
    assert all(ll["modelo"] == cliente.config.modelo_rapido for ll in cliente.llamadas)
    assert all(ll["esquema"] is ExtraccionAspecto for ll in cliente.llamadas)
    assert all("[1] (positivo)" in ll["mensajes"] for ll in cliente.llamadas)
    assert len(panel.resultados) == 6 and not panel.fallidos


def test_cada_prompt_lleva_su_definicion(mangos):
    cliente = ClienteGuion(responder=responder)
    extraer(cliente, [mangos])

    for llamada in cliente.llamadas:
        assert DEFINICIONES[aspecto_de(llamada)] in llamada["sistema"]


def test_dos_restaurantes_son_doce_llamadas(mangos, cala):
    cliente = ClienteGuion(responder=responder)
    panel = extraer(cliente, [mangos, cala])

    assert len(cliente.llamadas) == 12
    assert sorted({r.id_restaurante for r in panel.resultados}) == [102, 202]


def test_las_menciones_llegan_al_resultado(mangos):
    panel = extraer(ClienteGuion(responder=responder), [mangos])
    por_aspecto = {r.aspecto: r for r in panel.resultados}

    assert [m.resena for m in por_aspecto["demora"].menciones] == [2, 8]
    assert por_aspecto["comida"].menciones[0].tipo == "elogio"  # reseña negativa, elogio de comida
    assert por_aspecto["limpieza"].menciones == []


# ---------------------------------------------------------------- fallas


@pytest.mark.parametrize("en_serie", [False, True])
def test_un_extractor_que_falla_no_tumba_a_los_demas(mangos, en_serie):
    def con_falla(tipo, mensajes, opciones):
        if aspecto_de(opciones) == "precio":
            raise RuntimeError("tiempo de espera agotado")
        return responder(tipo, mensajes, opciones)

    panel = extraer(ClienteGuion(responder=con_falla), [mangos], en_serie=en_serie)

    assert [(r.aspecto, r.error) for r in panel.fallidos] == [
        ("precio", "RuntimeError: tiempo de espera agotado")
    ]
    assert len(panel.resultados) == 6


# ------------------------------------------------------- paralelismo real


class ClienteLento:
    """Cliente falso cuyas llamadas tardan 0,2 s cada una, como una API lenta."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(modelo_rapido="rapido")

    async def aestructurado(self, esquema, mensajes, **opciones):
        await asyncio.sleep(0.2)
        return ExtraccionAspecto()


def test_el_panel_corre_en_paralelo_y_el_serie_no(mangos):
    def medir(en_serie, concurrencia):
        inicio = time.perf_counter()
        panel = extraer(ClienteLento(), [mangos], en_serie=en_serie, concurrencia=concurrencia)
        return time.perf_counter() - inicio, panel

    paralelo, panel = medir(en_serie=False, concurrencia=6)
    serie, _ = medir(en_serie=True, concurrencia=6)
    limitado, _ = medir(en_serie=False, concurrencia=3)

    # Márgenes holgados: la PC puede estar ocupada, y en Windows `asyncio.sleep(0.2)` puede
    # terminar unas milésimas antes. Aun así los tres casos no se solapan.
    assert paralelo < 0.6                 # 6 × 0,2 s a la vez (≈ 0,2 s)
    assert serie >= 1.1                   # 6 × 0,2 s en fila (≈ 1,2 s)
    assert 0.35 <= limitado < 0.9         # el semáforo deja 3 a la vez: 2 tandas (≈ 0,4 s)
    assert panel.suma_individual >= 1.1   # lo que habría tardado en serie
    assert panel.en_serie is False
