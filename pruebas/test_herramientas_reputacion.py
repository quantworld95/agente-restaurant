"""F3 · Herramienta analizar_reputacion: definición y ejecución (buscar → ambiguo / no existe /
error → clasificar). Usa la API falsa de conftest.py."""

from agente.herramientas_reputacion import ANALIZAR_REPUTACION, MENSAJE_ERROR_SERVICIO, ejecutar_analisis
from agente.modelos_reputacion import ArgsAnalizar
from agente.servicio_sentimiento import Restaurante


def analizar(servicio, *restaurantes, **otros):
    return ejecutar_analisis(ArgsAnalizar(restaurantes=list(restaurantes), **otros), servicio)


def ids(resultado):
    return [d.restaurante.id for d in resultado.restaurantes]


# --------------------------------------------------------------- definición


def test_definicion_que_ve_el_modelo():
    d = ANALIZAR_REPUTACION.a_api()
    assert d["name"] == "analizar_reputacion"
    assert "modelo de sentimiento" in d["description"]
    esquema = d["input_schema"]
    assert esquema["required"] == ["restaurantes"]
    assert set(esquema["properties"]) == {"restaurantes", "restaurante_dueno", "foco"}
    assert "quejas" in esquema["properties"]["foco"]["enum"]
    assert esquema["properties"]["restaurantes"]["maxItems"] == 2
    assert all("title" not in p for p in esquema["properties"].values())


# ------------------------------------------------------------ datos listos


def test_un_restaurante_queda_clasificado(servicio, api_falsa):
    r = analizar(servicio, "Mangos Restaurante", foco="quejas")

    assert r.estado == "datos_listos" and r.motivo is None
    assert ids(r) == [102]
    assert r.foco == "quejas"
    assert r.dueno.porcentajes == {"negativo": 57.1, "neutro": 14.3, "positivo": 28.6}
    assert "POST /predict/batch" in api_falsa.peticiones  # usó el servicio de predicción


def test_comparacion_pone_primero_al_del_dueno(servicio):
    r = analizar(
        servicio, "Cala Restaurante", "Mangos Restaurante", restaurante_dueno="mangos restaurante"
    )
    assert r.estado == "datos_listos"
    assert ids(r) == [102, 202]
    assert r.dueno.restaurante.nombre == "Mangos Restaurante"


def test_comparacion_sin_dueno_indicado_respeta_el_orden(servicio):
    r = analizar(servicio, "Cala Restaurante", "Mangos Restaurante")
    assert ids(r) == [202, 102]


def test_dos_nombres_del_mismo_restaurante_se_analizan_una_vez(servicio, api_falsa):
    r = analizar(servicio, "Cebicheria La Mar", "La Mar")
    assert ids(r) == [301]
    assert api_falsa.peticiones.count("POST /predict/batch") == 1


def test_restaurante_ya_resuelto_no_se_vuelve_a_buscar(servicio, api_falsa):
    r = ejecutar_analisis(
        ArgsAnalizar(restaurantes=["Mangos"]),
        servicio,
        resueltos={"mangos": Restaurante(id=101, nombre="Mangos")},
    )
    assert r.estado == "datos_listos"
    assert ids(r) == [101]
    assert api_falsa.peticiones == ["GET /restaurantes/101", "POST /predict/batch"]


# ------------------------------------------------------------------ ambiguo


def test_nombre_ambiguo_pregunta_y_guarda_el_pendiente(servicio, api_falsa):
    r = analizar(servicio, "Mangos", foco="precio")

    assert r.estado == "ambiguo" and r.motivo == "ambiguo"
    assert [o.id for o in r.pendiente.opciones] == [101, 102]
    assert r.pendiente.foco == "precio"
    assert "Mangos (Miraflores)" in r.mensaje and "Mangos Restaurante" in r.mensaje
    assert r.restaurantes == []
    assert api_falsa.peticiones == ["GET /restaurantes"]  # no clasificó nada


def test_comparacion_con_un_nombre_ambiguo_conserva_el_resto(servicio, api_falsa):
    r = analizar(
        servicio, "Mangos Restaurante", "Cala", restaurante_dueno="Mangos Restaurante", foco="atencion"
    )

    assert r.estado == "ambiguo"
    assert r.pendiente.nombre_ambiguo == "Cala"
    assert r.pendiente.otros_restaurantes == ["Mangos Restaurante"]
    assert r.pendiente.restaurante_dueno == "Mangos Restaurante"
    assert r.pendiente.foco == "atencion"
    assert "POST /predict/batch" not in api_falsa.peticiones


# ------------------------------------------------------------ no encontrado


def test_restaurante_que_no_existe(servicio):
    r = analizar(servicio, "La Casa de Pepe")
    assert r.estado == "no_encontrado"
    assert "«La Casa de Pepe»" in r.mensaje


def test_si_uno_no_existe_no_se_clasifica_ninguno(servicio, api_falsa):
    r = analizar(servicio, "Mangos Restaurante", "La Casa de Pepe")
    assert r.estado == "no_encontrado"
    assert "POST /predict/batch" not in api_falsa.peticiones


# -------------------------------------------------------------- API caída


def test_api_caida_responde_error_servicio_sin_inventar_datos(servicio, api_falsa):
    api_falsa.caida = True

    r = analizar(servicio, "Mangos Restaurante")

    assert r.estado == "error_servicio"
    assert r.mensaje == MENSAJE_ERROR_SERVICIO
    assert "conectar" in r.error
    assert r.restaurantes == []


def test_error_http_al_clasificar_responde_error_servicio(servicio, api_falsa):
    servicio.buscar("Mangos Restaurante")  # el catálogo ya está cargado
    api_falsa.estado = 500

    r = analizar(servicio, "Mangos Restaurante")

    assert r.estado == "error_servicio"
    assert "HTTP 500" in r.error
