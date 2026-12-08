"""F1 · Cliente de la API de sentimiento: buscar, traer reseñas y clasificar en vivo."""

import httpx
import pytest

from agente.servicio_sentimiento import (
    ErrorServicio,
    Restaurante,
    ServicioSentimiento,
    normalizar_nombre,
)

MANGOS_RESTAURANTE = Restaurante(id=102, nombre="Mangos Restaurante")


# ------------------------------------------------------------------ buscar


def ids(restaurantes):
    return [r.id for r in restaurantes]


def test_buscar_por_nombre_completo(servicio):
    assert ids(servicio.buscar("Mangos Restaurante")) == [102]


def test_buscar_ignora_mayusculas_tildes_y_espacios(servicio):
    assert ids(servicio.buscar("  mangos   RESTAURANTE ")) == [102]
    assert ids(servicio.buscar("Cebichería La Mar")) == [301]  # en el catálogo va sin tilde


def test_buscar_nombre_ambiguo_devuelve_todas_con_la_exacta_primero(servicio):
    assert ids(servicio.buscar("Mangos")) == [101, 102]
    assert ids(servicio.buscar("cala")) == [201, 202]


def test_buscar_no_encontrado(servicio):
    assert servicio.buscar("La Casa de Pepe") == []


def test_buscar_no_compara_con_el_tipo_de_comida(servicio):
    # GET /restaurantes?buscar= sí lo haría; aquí solo cuenta el nombre
    assert servicio.buscar("Mariscos") == []


def test_buscar_vacio_no_llama_a_la_api(servicio, api_falsa):
    assert servicio.buscar("   ") == []
    assert api_falsa.peticiones == []


def test_el_catalogo_se_pide_una_sola_vez(servicio, api_falsa):
    servicio.buscar("Mangos")
    servicio.buscar("Cala")
    assert api_falsa.peticiones == ["GET /restaurantes"]


def test_normalizar_nombre():
    assert normalizar_nombre("  Cebichería   LA Mar ") == "cebicheria la mar"


# ------------------------------------------------------------- clasificar


def test_analizar_clasifica_en_vivo_con_predict_batch(servicio, api_falsa):
    datos = servicio.analizar(MANGOS_RESTAURANTE)

    assert api_falsa.peticiones == ["GET /restaurantes/102", "POST /predict/batch"]
    assert datos.modelo == "modelo-falso"
    # El detalle traía todo "positivo" precalculado: si se usara, esta reseña no sería negativa
    assert datos.resenas[1].sentimiento == "negativo"


def test_analizar_conserva_las_8_resenas_con_su_numero_y_texto_original(servicio):
    datos = servicio.analizar(MANGOS_RESTAURANTE)

    assert [r.numero for r in datos.resenas] == list(range(1, 9))
    # La reseña con salto de línea no se partió en dos
    assert datos.resenas[2].texto == "El mozo nos atendió de mala gana.\nNo volvemos."
    assert datos.resenas[2].sentimiento == "negativo"
    # El texto original se conserva tal cual (con sus espacios) para verificar citas después
    assert datos.resenas[4].texto == "   Muy caro para lo poco que sirven.   "
    assert datos.resenas[4].sentimiento == "negativo"


def test_analizar_marca_la_resena_que_la_api_descarta(servicio):
    datos = servicio.analizar(MANGOS_RESTAURANTE)

    assert datos.resenas[3].texto == "!!! ???"
    assert datos.resenas[3].sentimiento is None
    assert datos.sin_clasificar == 1
    # Las siguientes siguen bien emparejadas
    assert datos.resenas[5].sentimiento == "positivo"
    assert datos.resenas[6].sentimiento == "neutro"


def test_porcentajes_calculados_en_codigo_sobre_las_clasificadas(servicio):
    datos = servicio.analizar(MANGOS_RESTAURANTE)

    assert datos.conteo == {"negativo": 4, "neutro": 1, "positivo": 2}
    assert datos.porcentajes == {"negativo": 57.1, "neutro": 14.3, "positivo": 28.6}


# ----------------------------------------------------------------- fallas


def test_api_apagada_lanza_error_servicio(servicio, api_falsa):
    api_falsa.caida = True

    with pytest.raises(ErrorServicio, match="No se pudo conectar"):
        servicio.buscar("Mangos")
    assert servicio.registro[-1].ok is False


def test_api_con_error_http_lanza_error_servicio(servicio, api_falsa):
    api_falsa.estado = 500

    with pytest.raises(ErrorServicio, match="HTTP 500"):
        servicio.analizar(MANGOS_RESTAURANTE)


def test_tiempo_agotado_lanza_error_servicio():
    def lenta(peticion):
        raise httpx.ReadTimeout("demasiado lento", request=peticion)

    servicio = ServicioSentimiento(url_base="http://api-falsa", transporte=httpx.MockTransport(lenta))

    with pytest.raises(ErrorServicio, match="tardó demasiado"):
        servicio.buscar("Mangos")


def test_clasificacion_que_no_cuadra_lanza_error_servicio():
    resultados = [{"texto": "otra reseña", "clase": "positivo"}]

    with pytest.raises(ErrorServicio, match="emparejar"):
        ServicioSentimiento._emparejar(["una reseña"], resultados)


# -------------------------------------------------------------- auditoría


def test_cada_llamada_queda_registrada(servicio):
    servicio.buscar("Mangos Restaurante")
    servicio.analizar(MANGOS_RESTAURANTE)

    assert [(l.endpoint, l.ok) for l in servicio.registro] == [
        ("GET /restaurantes", True),
        ("GET /restaurantes/102", True),
        ("POST /predict/batch", True),
    ]
    assert servicio.registro[0].resumen == "5 restaurantes"
    assert servicio.registro[2].resumen == "7 clasificadas, 1 descartadas"


def test_formato_inesperado_queda_registrado_como_error():
    def rara(peticion):
        return httpx.Response(200, json={"otra_cosa": []})  # sin "restaurantes"

    servicio = ServicioSentimiento(url_base="http://api-falsa", transporte=httpx.MockTransport(rara))

    with pytest.raises(ErrorServicio, match="formato inesperado"):
        servicio.buscar("Mangos")
    assert len(servicio.registro) == 1  # una sola entrada, completa
    assert servicio.registro[0].ok is False
    assert "KeyError" in servicio.registro[0].error


def test_clasificacion_que_no_cuadra_queda_registrada_como_error():
    def desfasada(peticion):
        if peticion.method == "GET":
            return httpx.Response(200, json={"resenas": [{"texto": "una reseña"}]})
        return httpx.Response(200, json={"resultados": [{"texto": "otra reseña", "clase": "positivo"}]})

    servicio = ServicioSentimiento(url_base="http://api-falsa", transporte=httpx.MockTransport(desfasada))

    with pytest.raises(ErrorServicio, match="emparejar"):
        servicio.analizar(MANGOS_RESTAURANTE)
    assert servicio.registro[-1].endpoint == "POST /predict/batch"
    assert servicio.registro[-1].ok is False


def test_se_puede_usar_con_with_y_cierra_la_conexion(api_falsa):
    with ServicioSentimiento(url_base="http://api-falsa", transporte=httpx.MockTransport(api_falsa)) as s:
        assert s.buscar("Mangos Restaurante")
    assert s._http.is_closed
