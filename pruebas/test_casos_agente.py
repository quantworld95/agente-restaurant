"""F8 · Matriz de casos de prueba (sección 12 del PLAN y docs/casos_de_prueba.md).

Cada caso entra por la puerta principal (`Analista.responder`), igual que la web, y verifica:
la RUTA, las HERRAMIENTAS y llamadas a la API, el RESULTADO y la línea de AUDITORÍA.

Reproducibles: sin red ni tokens. El modelo es un ClienteGuion (pruebas/guiones.py) y la API de
sentimiento es un doble con datos fijos (pruebas/conftest.py y pruebas/datos/restaurantes.json).
La decisión del modelo está guionizada: aquí se prueba qué hace el CÓDIGO con cada decisión.
Si Haiku decide bien ante frases reales se mide aparte, en vivo (evaluacion/evaluar_decisor.py).

    pytest pruebas/test_casos_agente.py -v
"""

import json

import pytest

from agente.agente import Analista
from agente.auditoria import Auditoria
from agente.compuertas import MENSAJE_SIN_HALLAZGOS
from agente.herramientas_reputacion import MENSAJE_ERROR_SERVICIO
from agente.modelos_reputacion import Consulta
from comun.pruebas import respuesta_texto
from pruebas.guiones import MENCIONES_MANGOS, RESUMEN, guion, llamadas_por_tipo, pide

CATALOGO = "GET /restaurantes"


@pytest.fixture
def ruta_log(tmp_path):
    return tmp_path / "ejecuciones.jsonl"


@pytest.fixture
def agente(servicio, ruta_log):
    """Un Analista con la API falsa; la auditoría va a un archivo temporal."""

    def crear(cliente):
        return Analista(cliente, servicio, auditoria=Auditoria(ruta_log))

    return crear


def auditoria(ruta_log) -> list[dict]:
    return [json.loads(x) for x in ruta_log.read_text(encoding="utf-8").splitlines()]


def endpoints(linea: dict) -> list[str]:
    return [a["endpoint"] for a in linea["api"]]


# ============================================================ caso 1 · válido


def test_caso_1_valido(agente, ruta_log):
    """«¿Cómo está la reputación de Mangos Restaurante?» → informe con porcentajes del modelo,
    tabla por aspecto, quejas y fortalezas con citas, resumen y plan."""
    cliente = guion(pide("Mangos Restaurante"))
    r = agente(cliente).responder("¿Cómo está la reputación de Mangos Restaurante?")

    # ruta y herramientas
    [linea] = auditoria(ruta_log)
    assert linea["decision"]["ruta"] == "analizar_reputacion"
    assert endpoints(linea) == [CATALOGO, "GET /restaurantes/102", "POST /predict/batch"]
    assert llamadas_por_tipo(cliente) == {"decisor": 1, "extractores": 6, "plan": 1, "resumen": 1}
    # resultado
    assert r.tipo == "informe"
    md = r.markdown
    assert "57.1 % negativo · 14.3 % neutro · 28.6 % positivo" in md  # 7 reseñas, clasificador de prueba
    assert "| Demora | 2 | 0 |" in md and "| Comida | 0 | 2 |" in md
    assert "**Demora** (2 reseñas): «Esperamos casi una hora» · «Servicio lento»" in md
    assert "**Comida** (2 reseñas)" in md
    assert RESUMEN in md
    assert "## Plan de mejora" in md and "Acción sobre demora." in md
    # auditoría
    assert [p["paso"] for p in linea["cadena"]] == [
        "extraer", "hallazgos", "priorizar", "plan", "plan_valido", "resumen", "informe",
    ]
    assert linea["costo"]["llamadas_modelo"] == 9 and linea["errores"] == []


# ===================================================== caso 2 · comparación


def test_caso_2_comparacion_en_paralelo(agente, ruta_log):
    """«Compara Mangos Restaurante con Cala Restaurante» → dos restaurantes, 12 extractores en
    paralelo y un informe comparativo con un plan que aprende del otro."""
    cliente = guion(pide("Mangos Restaurante", "Cala Restaurante", restaurante_dueno="Mangos Restaurante"))
    r = agente(cliente).responder("Compara mi restaurante, Mangos Restaurante, con Cala Restaurante")

    [linea] = auditoria(ruta_log)
    assert linea["decision"]["restaurantes"] == ["Mangos Restaurante", "Cala Restaurante"]
    assert endpoints(linea) == [
        CATALOGO, "GET /restaurantes/102", "POST /predict/batch", "GET /restaurantes/202", "POST /predict/batch",
    ]
    assert llamadas_por_tipo(cliente) == {"decisor": 1, "extractores": 12, "plan": 1, "resumen": 1}
    assert linea["paralelo"]["extractores"] == 12
    assert {"ms_paralelo", "ms_suma_individual"} <= set(linea["paralelo"])

    assert r.tipo == "informe"
    assert r.markdown.startswith("# Mangos Restaurante frente a Cala Restaurante")
    assert "| Demora | -2 (0 elogios / 2 quejas) | +0 (0 elogios / 0 quejas) | Cala Restaurante |" in r.markdown
    assert "## Qué aprender de Cala Restaurante" in r.markdown


# ======================================================= caso 3 · incompleto


def test_caso_3_incompleto_pide_el_nombre(agente, api_falsa, ruta_log):
    """«¿Cómo está mi reputación?» → el modelo responde con texto pidiendo el nombre; no se
    llama a la API ni corre la cadena."""
    pregunta = "¿De qué restaurante desea conocer la reputación? Por ejemplo: «Mangos Restaurante»."
    cliente = guion(respuesta_texto(pregunta))
    r = agente(cliente).responder("¿Cómo está mi reputación?")

    assert r.tipo == "texto" and r.markdown == pregunta
    assert api_falsa.peticiones == []
    assert llamadas_por_tipo(cliente) == {"decisor": 1, "extractores": 0, "plan": 0, "resumen": 0}
    [linea] = auditoria(ruta_log)
    assert linea["decision"]["ruta"] == "respuesta_directa"
    assert linea["api"] == [] and linea["cadena"] == []


# ============================================= caso 4 · ambiguo + seguimiento


def test_caso_4_ambiguo_y_seguimiento(agente, ruta_log):
    """«¿Cómo está la reputación de Mangos?» → pregunta cuál (hay 2) y guarda el pendiente;
    «el segundo» → el código lo resuelve SIN volver a llamar al decisor y entrega el informe."""
    analista = agente(guion(pide("Mangos")))
    pregunta = analista.responder("¿Cómo está la reputación de Mangos?")

    assert pregunta.tipo == "pregunta" and pregunta.motivo == "ambiguo"
    assert "1) Mangos" in pregunta.markdown and "2) Mangos Restaurante" in pregunta.markdown
    assert [o.id for o in pregunta.pendiente.opciones] == [101, 102]

    analista.cliente = cliente = guion(decision=AssertionError("no debía llamarse al decisor"))
    r = analista.responder(Consulta(mensaje="el segundo", pendiente=pregunta.pendiente))

    assert r.tipo == "informe" and r.markdown.startswith("# Reputación de Mangos Restaurante")
    assert llamadas_por_tipo(cliente)["decisor"] == 0
    primera, segunda = auditoria(ruta_log)
    assert primera["salida"]["motivo"] == "ambiguo" and endpoints(primera) == [CATALOGO]
    assert segunda["entrada"]["pendiente_resuelto"] == "Mangos Restaurante"
    assert segunda["decision"]["origen"] == "pendiente"


# ================================================== caso 5 · fuera de alcance


def test_caso_5_fuera_de_alcance(agente, api_falsa, ruta_log):
    """«Recomiéndame dónde cenar» → explica qué sí puede hacer; 0 llamadas a la API."""
    explicacion = "No puedo recomendar restaurantes; sí puedo analizar la reputación del suyo."
    cliente = guion(respuesta_texto(explicacion))
    r = agente(cliente).responder("Recomiéndame un restaurante para cenar")

    assert r.tipo == "texto" and r.markdown == explicacion
    assert api_falsa.peticiones == []
    assert len(cliente.llamadas) == 1
    assert auditoria(ruta_log)[0]["decision"]["ruta"] == "respuesta_directa"


# ================================================= caso 6 · falla del servicio


def test_caso_6_api_caida(agente, api_falsa, ruta_log):
    """Análisis con la API de sentimiento apagada → error_servicio, sin inventar datos ni correr
    la cadena; la auditoría registra la llamada fallida y el error."""
    api_falsa.caida = True
    cliente = guion(pide("Mangos Restaurante"))
    r = agente(cliente).responder("¿Cómo está la reputación de Mangos Restaurante?")

    assert r.tipo == "error" and r.motivo == "error_servicio"
    assert r.markdown == MENSAJE_ERROR_SERVICIO
    assert llamadas_por_tipo(cliente) == {"decisor": 1, "extractores": 0, "plan": 0, "resumen": 0}
    [linea] = auditoria(ruta_log)
    assert linea["api"] == [{"endpoint": CATALOGO, "ok": False, "ms": linea["api"][0]["ms"],
                             "resumen": linea["api"][0]["resumen"]}]
    assert linea["errores"][0].startswith("error_servicio")
    assert linea["salida"]["motivo"] == "error_servicio"


# ========================================================= caso 7 · compuerta


def test_caso_7a_compuerta_descarta_cita_inventada(agente, ruta_log):
    """Un extractor devuelve una cita que NO está en la reseña → se descarta con aviso y no cuenta;
    el resto del informe sigue."""
    def con_inventada(aspecto, mensaje):
        if "Mangos Restaurante" in mensaje and aspecto == "atencion":
            return [{"resena": 1, "tipo": "queja", "cita": "el mozo fue muy grosero"}]  # inventada
        return MENCIONES_MANGOS.get(aspecto, []) if "Mangos Restaurante" in mensaje else []

    r = agente(guion(pide("Mangos Restaurante"), extraccion=con_inventada)).responder("¿Cómo está Mangos Restaurante?")

    assert r.tipo == "informe"
    assert "el mozo fue muy grosero" not in r.markdown
    assert "| Atención | 0 | 0 |" in r.markdown
    assert "> ⚠ Se descartó 1 cita" in r.markdown
    [linea] = auditoria(ruta_log)
    assert linea["compuertas"]["descartes"] == [{
        "restaurante": "Mangos Restaurante", "aspecto": "atencion", "resena": 1,
        "cita": "el mozo fue muy grosero", "motivo": "cita_no_literal",
    }]


def test_caso_7b_compuerta_detiene_si_no_queda_nada(agente, ruta_log):
    """Si tras verificar no queda ningún hallazgo (aspecto con 2+ reseñas), la cadena se detiene:
    informe parcial con los porcentajes del modelo, sin plan ni resumen (no se gastan llamadas)."""
    def solo_inventadas(aspecto, mensaje):
        return [{"resena": 2, "tipo": "queja", "cita": "nos cobraron de más"},
                {"resena": 99, "tipo": "queja", "cita": "Esperamos casi una hora"}]  # reseña inexistente

    cliente = guion(pide("Mangos Restaurante"), extraccion=solo_inventadas)
    r = agente(cliente).responder("¿Cómo está Mangos Restaurante?")

    assert r.tipo == "informe_parcial" and r.motivo == "sin_hallazgos"
    assert "28.6 % positivo" in r.markdown and MENSAJE_SIN_HALLAZGOS in r.markdown
    assert llamadas_por_tipo(cliente) == {"decisor": 1, "extractores": 6, "plan": 0, "resumen": 0}
    [linea] = auditoria(ruta_log)
    assert linea["compuertas"]["corte"] == "sin_hallazgos"
    assert {d["motivo"] for d in linea["compuertas"]["descartes"]} == {"cita_no_literal", "resena_inexistente"}


# ================================================== caso 8 · entrada inválida


@pytest.mark.parametrize("mensaje, motivo", [("", "vacio"), ("a" * 501, "muy_largo"), ("¿¿?? !!", "sin_texto")])
def test_caso_8_entrada_invalida(agente, api_falsa, ruta_log, mensaje, motivo):
    """Mensaje vacío, de más de 500 caracteres o sin texto → respuesta directa del código;
    no se llama al LLM ni a la API, pero queda registrada."""
    cliente = guion()
    r = agente(cliente).responder(mensaje)

    assert r.tipo == "texto" and r.motivo == "entrada_invalida"
    assert cliente.llamadas == [] and api_falsa.peticiones == []
    [linea] = auditoria(ruta_log)
    assert linea["entrada"]["validacion"] == motivo
    assert linea["costo"]["llamadas_modelo"] == 0


# ======================================================= pruebas adicionales


def _filas(md: str) -> set[str]:
    return {linea for linea in md.splitlines() if linea.startswith("| ") and "Aspecto" not in linea}


@pytest.mark.parametrize("foco", ["atencion", "quejas", "fortalezas"])
def test_adicional_mismo_restaurante_otro_foco_mismos_datos(servicio, foco):
    """Mismo restaurante con distinto foco → mismos porcentajes y misma tabla; cambia el énfasis
    (orden de la tabla y de las secciones)."""
    def informe(foco_):
        analista = Analista(guion(pide("Mangos Restaurante", foco=foco_)), servicio, auditoria=Auditoria(None))
        return analista.responder("¿Cómo está Mangos Restaurante?").markdown

    general, enfocado = informe("general"), informe(foco)
    sentimiento = [x for x in general.splitlines() if x.startswith("**Sentimiento")]
    assert sentimiento and sentimiento[0] in enfocado
    assert _filas(general) == _filas(enfocado)
    if foco == "atencion":
        assert enfocado.index("| Atención |") < enfocado.index("| Comida |")
    if foco == "fortalezas":
        assert enfocado.index("## Puntos fuertes") < enfocado.index("## Principales quejas")


def test_adicional_llamadas_maximas_dentro_del_tope(agente):
    """El peor caso (comparación) usa 1 + 12 + 1 + 1 = 15 llamadas: justo el tope."""
    cliente = guion(pide("Mangos Restaurante", "Cala Restaurante"))
    r = agente(cliente).responder("Compara Mangos Restaurante con Cala Restaurante")
    assert r.tipo == "informe" and len(cliente.llamadas) == 15
