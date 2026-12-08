"""F5 · Compuerta «¿hallazgos verificados?»: reseña existente, cita literal en ESA reseña,
recuento, mínimo de 2 reseñas por tipo y detener si no queda nada. Solo código, sin red.

Reseñas de prueba de Mangos Restaurante (id 102, ver pruebas/datos/restaurantes.json):
  [1] El lomo saltado estaba buenísimo y la vista al mar es increíble.
  [2] Esperamos casi una hora por los platos.
  [3] El mozo nos atendió de mala gana.\\nNo volvemos.
  [4] !!! ???                     (la API no la clasifica)
  [5]    Muy caro para lo poco que sirven.
  [6] La comida rica, el ambiente agradable.
  [7] Fuimos un martes por la noche.
  [8] Servicio lento pero la comida rica.
"""

import copy

import pytest

from agente.agregador import armar_tablas
from agente.compuertas import MENSAJE_SIN_HALLAZGOS, cita_literal, verificar_hallazgos
from agente.extractores import ResultadoExtractor
from agente.modelos_reputacion import ASPECTOS, Mencion
from agente.servicio_sentimiento import Restaurante


@pytest.fixture
def mangos(servicio):
    return servicio.analizar(Restaurante(id=102, nombre="Mangos Restaurante"))


@pytest.fixture
def cala(servicio):
    return servicio.analizar(Restaurante(id=202, nombre="Cala Restaurante"))


def m(resena, tipo, cita):
    return Mencion(resena=resena, tipo=tipo, cita=cita)


def ext(id_restaurante, aspecto, *menciones, error=None):
    return ResultadoExtractor(id_restaurante, aspecto, list(menciones), error=error)


# Dos quejas de demora válidas: con esto siempre hay al menos un hallazgo
DEMORA_OK = ext(102, "demora", m(2, "queja", "Esperamos casi una hora"), m(8, "queja", "Servicio lento"))


def completar(datos, resultados):
    """Como en una ejecución real: los aspectos no indicados respondieron sin menciones."""
    dados = {(r.id_restaurante, r.aspecto) for r in resultados}
    vacios = [ext(d.restaurante.id, a) for d in datos for a in ASPECTOS if (d.restaurante.id, a) not in dados]
    return resultados + vacios


def verificar(datos, resultados, foco="general"):
    return verificar_hallazgos(armar_tablas(datos, completar(datos, resultados)), foco)


# ----------------------------------------------------- cita literal (regla 2)


@pytest.mark.parametrize(
    "cita",
    [
        "Esperamos casi una hora",                # exacta
        "esperamos CASI una hora",                # mayúsculas
        "Esperamos   casi una hora",              # espacios
        "«Esperamos casi una hora…»",             # comillas y puntos suspensivos
        "Esperamos casi una hora por los platos.",  # con la puntuación final
    ],
)
def test_cita_literal_tolera_formato(cita):
    assert cita_literal(cita, "Esperamos casi una hora por los platos.")


def test_cita_literal_tolera_saltos_de_linea_del_texto():
    assert cita_literal("de mala gana. No volvemos", "El mozo nos atendió de mala gana.\nNo volvemos.")


@pytest.mark.parametrize(
    "cita",
    [
        "Esperamos casi dos horas",        # palabra cambiada
        "Esperamos casí una hora",         # tilde distinta
        "Esperamos una hora",              # palabra quitada
        "",                                # vacía
        "  …  ",                           # solo adornos
    ],
)
def test_cita_no_literal(cita):
    assert not cita_literal(cita, "Esperamos casi una hora por los platos.")


def test_no_se_corrigen_faltas_de_ortografia():
    texto = "Buen servicio y buena conida"
    assert cita_literal("buena conida", texto)
    assert not cita_literal("buena comida", texto)


# ------------------------------------------- reglas 1 y 2 sobre las menciones


def test_menciones_validas_pasan_y_forman_hallazgo(mangos):
    r = verificar([mangos], [DEMORA_OK])

    assert r.continuar and r.descartes == [] and r.avisos == []
    [h] = r.hallazgos
    assert (h.aspecto, h.tipo, h.n) == ("demora", "queja", 2)
    assert h.restaurante == "Mangos Restaurante"


def test_cita_real_pero_de_otra_resena_se_descarta(mangos):
    # "Servicio lento" está en la [8], no en la [2] (como el caso real de Panchita [11] / [22])
    r = verificar([mangos], [DEMORA_OK, ext(102, "atencion", m(2, "queja", "Servicio lento"))])

    [d] = r.descartes
    assert (d.aspecto, d.mencion.resena, d.motivo) == ("atencion", 2, "cita_no_literal")


def test_cita_parafraseada_se_descarta(mangos):
    r = verificar([mangos], [DEMORA_OK, ext(102, "precio", m(5, "queja", "Muy caro para lo que dan"))])
    assert [d.motivo for d in r.descartes] == ["cita_no_literal"]


def test_resena_inexistente_se_descarta(mangos):
    r = verificar([mangos], [DEMORA_OK, ext(102, "comida", m(99, "elogio", "Rico"))])
    assert [d.motivo for d in r.descartes] == ["resena_inexistente"]


def test_resena_que_la_api_no_clasifico_se_descarta(mangos):
    r = verificar([mangos], [DEMORA_OK, ext(102, "comida", m(4, "queja", "!!! ???"))])
    assert [d.motivo for d in r.descartes] == ["resena_inexistente"]


# ------------------------------------------------- reglas 3 y 4: recuento

def test_recuento_con_lo_que_sobrevive(mangos):
    demora = ext(
        102, "demora",
        m(2, "queja", "Esperamos casi una hora"),
        m(8, "queja", "Servicio lento"),
        m(3, "queja", "tardaron muchísimo"),  # inventada
    )
    r = verificar([mangos], [demora])

    assert r.tablas[0].filas["demora"].n_quejas == 2
    assert r.hallazgos[0].n == 2
    assert r.avisos[0] == "Se descartó 1 cita que no coincidía con el texto de la reseña."


def test_una_sola_mencion_queda_en_la_tabla_pero_no_es_hallazgo(mangos):
    precio = ext(102, "precio", m(5, "queja", "Muy caro para lo poco que sirven"))
    r = verificar([mangos], [DEMORA_OK, precio])

    assert r.tablas[0].filas["precio"].n_quejas == 1
    assert [(h.aspecto, h.tipo) for h in r.hallazgos] == [("demora", "queja")]


def test_minimo_por_tipo_no_por_aspecto(mangos):
    # comida: 2 elogios (hallazgo) y 1 queja (no hallazgo)
    comida = ext(
        102, "comida",
        m(6, "elogio", "La comida rica"),
        m(8, "elogio", "la comida rica"),
        m(1, "queja", "El lomo saltado"),
    )
    r = verificar([mangos], [comida])
    assert [(h.aspecto, h.tipo) for h in r.hallazgos] == [("comida", "elogio")]


# ------------------------------------------------------------------ avisos


def test_extractor_fallido_genera_aviso(mangos):
    r = verificar([mangos], [DEMORA_OK, ext(102, "precio", error="RuntimeError: tiempo agotado")])

    assert r.continuar
    assert "No se pudo analizar el aspecto precio de Mangos Restaurante." in r.avisos
    assert r.tablas[0].filas["precio"].sin_datos


def test_foco_sin_hallazgos_avisa_y_sigue(mangos):
    r = verificar([mangos], [DEMORA_OK], foco="limpieza")

    assert r.continuar
    assert r.avisos == ["No hay suficientes menciones sobre limpieza para sacar conclusiones."]


def test_foco_con_tilde_en_el_aviso(mangos):
    r = verificar([mangos], [DEMORA_OK], foco="atencion")
    assert r.avisos == ["No hay suficientes menciones sobre atención para sacar conclusiones."]


def test_foco_fortalezas_sin_elogios(mangos):
    r = verificar([mangos], [DEMORA_OK], foco="fortalezas")
    assert r.avisos == ["No hay fortalezas respaldadas por al menos dos reseñas."]


def test_foco_con_hallazgos_no_avisa(mangos):
    assert verificar([mangos], [DEMORA_OK], foco="demora").avisos == []
    assert verificar([mangos], [DEMORA_OK], foco="quejas").avisos == []


# --------------------------------------------------------- regla 5: detener


def test_sin_ningun_hallazgo_se_detiene(mangos):
    aisladas = [
        ext(102, "comida", m(6, "elogio", "La comida rica")),
        ext(102, "precio", m(5, "queja", "Muy caro")),
    ]
    r = verificar([mangos], aisladas)

    assert not r.continuar
    assert r.motivo == "sin_hallazgos"
    assert r.mensaje == MENSAJE_SIN_HALLAZGOS
    assert r.hallazgos == []
    assert r.tablas[0].filas["comida"].n_elogios == 1  # la tabla verificada igual se conserva


def test_resenas_genericas_sin_aspectos_se_detiene(mangos):
    assert not verificar([mangos], []).continuar


def test_todo_inventado_se_detiene_y_registra_los_descartes(mangos):
    r = verificar([mangos], [ext(102, "demora", m(2, "queja", "nunca llegó"), m(3, "queja", "horrible"))])

    assert not r.continuar
    assert len(r.descartes) == 2


# ----------------------------------------------------------- comparación


def test_cada_restaurante_se_verifica_con_sus_propias_resenas(mangos, cala):
    resultados = [
        DEMORA_OK,
        # "El baño estaba sucio" es la [2] de Cala, no de Mangos
        ext(102, "limpieza", m(2, "queja", "El baño estaba sucio")),
        ext(202, "limpieza", m(2, "queja", "El baño estaba sucio")),
    ]
    r = verificar([mangos, cala], resultados)

    assert [(d.restaurante, d.aspecto) for d in r.descartes] == [("Mangos Restaurante", "limpieza")]
    assert r.tablas[0].filas["limpieza"].n_quejas == 0
    assert r.tablas[1].filas["limpieza"].n_quejas == 1
    assert [t.nombre for t in r.tablas] == ["Mangos Restaurante", "Cala Restaurante"]


def test_sigue_si_al_menos_un_restaurante_tiene_hallazgos(mangos, cala):
    r = verificar([mangos, cala], [DEMORA_OK])
    assert r.continuar
    assert {h.restaurante for h in r.hallazgos} == {"Mangos Restaurante"}


# ------------------------------------------------- no modifica la entrada


def test_las_tablas_de_entrada_no_se_modifican(mangos):
    tablas = armar_tablas([mangos], [ext(102, "demora", m(2, "queja", "Esperamos"), m(3, "queja", "inventada"))])
    antes = copy.deepcopy([{a: (f.quejas, f.elogios) for a, f in t.filas.items()} for t in tablas])

    verificar_hallazgos(tablas)

    despues = [{a: (f.quejas, f.elogios) for a, f in t.filas.items()} for t in tablas]
    assert despues == antes
    assert tablas[0].filas["demora"].n_quejas == 2  # lo que dijo el LLM queda para la auditoría
