"""F4 · Agregador: tabla por aspecto armada en código (agrupa, quita repetidos y cuenta)."""

import pytest

from agente.agregador import armar_tablas
from agente.extractores import ResultadoExtractor
from agente.modelos_reputacion import ASPECTOS, Mencion
from agente.servicio_sentimiento import Restaurante


@pytest.fixture
def mangos(servicio):
    return servicio.analizar(Restaurante(id=102, nombre="Mangos Restaurante"))


@pytest.fixture
def cala(servicio):
    return servicio.analizar(Restaurante(id=202, nombre="Cala Restaurante"))


def mencion(resena, tipo, cita="cita"):
    return Mencion(resena=resena, tipo=tipo, cita=cita)


def resultado(id_restaurante, aspecto, *menciones, error=None):
    return ResultadoExtractor(id_restaurante, aspecto, list(menciones), error=error)


def test_separa_quejas_y_elogios_y_cuenta(mangos):
    resultados = [
        resultado(102, "demora", mencion(2, "queja"), mencion(8, "queja")),
        resultado(102, "comida", mencion(1, "elogio"), mencion(6, "elogio"), mencion(8, "elogio")),
    ]
    [tabla] = armar_tablas([mangos], resultados)

    assert (tabla.filas["demora"].n_quejas, tabla.filas["demora"].n_elogios) == (2, 0)
    assert (tabla.filas["comida"].n_quejas, tabla.filas["comida"].n_elogios) == (0, 3)
    assert tabla.nombre == "Mangos Restaurante"


def test_la_misma_resena_cuenta_una_vez_por_tipo(mangos):
    resultados = [
        resultado(102, "demora", mencion(2, "queja", "Esperamos"), mencion(2, "queja", "casi una hora")),
    ]
    [tabla] = armar_tablas([mangos], resultados)

    assert tabla.filas["demora"].n_quejas == 1
    assert tabla.filas["demora"].quejas[0].cita == "Esperamos"  # se queda la primera


def test_una_resena_puede_ser_queja_y_elogio_del_mismo_aspecto(mangos):
    # "La comida muy rica pero llegó tibia": elogio y queja de comida en la misma reseña
    resultados = [resultado(102, "comida", mencion(6, "elogio"), mencion(6, "queja"))]
    [tabla] = armar_tablas([mangos], resultados)

    assert (tabla.filas["comida"].n_quejas, tabla.filas["comida"].n_elogios) == (1, 1)


def test_siempre_estan_los_seis_aspectos_en_orden(mangos):
    [tabla] = armar_tablas([mangos], [resultado(102, a) for a in ASPECTOS])

    assert list(tabla.filas) == list(ASPECTOS)
    assert all(f.n_quejas == f.n_elogios == 0 and not f.sin_datos for f in tabla.filas.values())


def test_extractor_fallido_o_ausente_queda_sin_datos(mangos):
    resultados = [resultado(102, "precio", error="RuntimeError: tiempo agotado")]
    [tabla] = armar_tablas([mangos], resultados)

    assert tabla.filas["precio"].sin_datos
    assert tabla.filas["precio"].error == "RuntimeError: tiempo agotado"
    assert tabla.filas["comida"].sin_datos  # no llegó su resultado


def test_dos_restaurantes_dan_dos_tablas_separadas_en_orden(mangos, cala):
    resultados = [
        resultado(202, "limpieza", mencion(2, "queja")),
        resultado(102, "demora", mencion(2, "queja")),
    ]
    tablas = armar_tablas([mangos, cala], resultados)

    assert [t.nombre for t in tablas] == ["Mangos Restaurante", "Cala Restaurante"]
    assert tablas[0].filas["demora"].n_quejas == 1 and tablas[0].filas["limpieza"].n_quejas == 0
    assert tablas[1].filas["limpieza"].n_quejas == 1 and tablas[1].filas["demora"].n_quejas == 0


def test_la_tabla_conserva_los_textos_originales_para_la_compuerta(mangos):
    [tabla] = armar_tablas([mangos], [])
    assert tabla.datos.resenas[2].texto == "El mozo nos atendió de mala gana.\nNo volvemos."
