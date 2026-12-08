"""F7 · Orquestador: validación, pendiente resuelto en código, decisión, herramienta, cadena,
tope de llamadas, caché y auditoría siempre escrita. ClienteGuion + API falsa: sin red ni tokens.

Catálogo de prueba: «Mangos» coincide con Mangos (101) y Mangos Restaurante (102): es ambiguo.
"""

import json
import re

import pytest

from agente.agente import (
    MENSAJE_ERROR_INTERNO,
    Analista,
    ClienteConTope,
    LimiteLlamadas,
    args_desde_pendiente,
    resolver_pendiente,
)
from agente.auditoria import Auditoria
from agente.decisor import MENSAJE_REFORMULAR
from agente.modelos_reputacion import (
    Consulta,
    ExtraccionAspecto,
    OpcionPendiente,
    Pendiente,
    PlanAccion,
)
from comun.pruebas import ClienteGuion, respuesta_herramienta, respuesta_texto

RESUMEN = "Sus clientes valoran la comida, pero les molesta la espera."


def menciones(aspecto, mensajes):
    if "Mangos Restaurante" not in mensajes:
        return []
    return {
        "demora": [
            {"resena": 2, "tipo": "queja", "cita": "Esperamos casi una hora"},
            {"resena": 8, "tipo": "queja", "cita": "Servicio lento"},
        ],
        "comida": [
            {"resena": 6, "tipo": "elogio", "cita": "La comida rica"},
            {"resena": 8, "tipo": "elogio", "cita": "la comida rica"},
        ],
    }.get(aspecto, [])


def guion(decision=None, extraccion=menciones):
    """`decision` es lo que contesta Haiku en el decisor (texto o pedido de herramienta)."""

    def responder(tipo, mensajes, opciones):
        if opciones.get("herramientas"):
            if isinstance(decision, Exception):
                raise decision
            return decision
        esquema = opciones.get("esquema")
        if esquema is ExtraccionAspecto:
            aspecto = re.search(r"Tu único aspecto es (\w+)", opciones["sistema"]).group(1)
            return {"menciones": extraccion(aspecto, mensajes)}
        if esquema is PlanAccion:
            return {"acciones": [{"id_problema": "demora", "accion": "Más personal.", "por_que": "Esperas."}]}
        return respuesta_texto(RESUMEN)

    return ClienteGuion(responder=responder)


def pide(*restaurantes, **extra):
    return respuesta_herramienta("analizar_reputacion", {"restaurantes": list(restaurantes), **extra})


@pytest.fixture
def ruta_log(tmp_path):
    return tmp_path / "ejecuciones.jsonl"


@pytest.fixture
def armar(servicio, ruta_log):
    def _armar(cliente):
        return Analista(cliente, servicio, auditoria=Auditoria(ruta_log))

    return _armar


def lineas(ruta):
    return [json.loads(x) for x in ruta.read_text(encoding="utf-8").splitlines()]


def decisor_llamado(cliente):
    return sum(1 for ll in cliente.llamadas if ll.get("herramientas"))


# ------------------------------------------------------------- ① validación


@pytest.mark.parametrize("mensaje, motivo", [("", "vacio"), ("x" * 501, "muy_largo"), ("!!! ???", "sin_texto")])
def test_entrada_invalida_no_llama_a_nada_pero_se_audita(armar, api_falsa, ruta_log, mensaje, motivo):
    cliente = guion()
    r = armar(cliente).responder(mensaje)
    assert r.tipo == "texto" and r.motivo == "entrada_invalida"
    assert cliente.llamadas == [] and api_falsa.peticiones == []
    [linea] = lineas(ruta_log)
    assert linea["entrada"]["validacion"] == motivo
    assert linea["costo"]["llamadas_modelo"] == 0


# ------------------------------------------------------- ③ respuesta directa


def test_respuesta_directa_no_toca_la_api(armar, api_falsa):
    cliente = guion(respuesta_texto("¿De qué restaurante desea saber?"))
    r = armar(cliente).responder("¿Cómo está mi reputación?")
    assert r.tipo == "texto" and r.markdown == "¿De qué restaurante desea saber?"
    assert len(cliente.llamadas) == 1 and api_falsa.peticiones == []
    assert r.ejecucion["decision"]["ruta"] == "respuesta_directa"


def test_argumentos_invalidos_pide_reformular_y_registra_el_error(armar):
    r = armar(guion(pide("A", "B", "C"))).responder("Compara A, B y C")
    assert r.markdown == MENSAJE_REFORMULAR and r.motivo == "argumentos_invalidos"
    assert r.ejecucion["errores"]


# ------------------------------------------------------------ análisis completo


def test_informe_completo_con_ruta_api_cadena_y_costo(armar, ruta_log):
    cliente = guion(pide("Mangos Restaurante"))
    r = armar(cliente).responder("¿Cómo está Mangos Restaurante?")
    assert r.tipo == "informe" and r.motivo is None
    assert r.markdown.startswith("# Reputación de Mangos Restaurante") and RESUMEN in r.markdown
    assert len(cliente.llamadas) == 9  # decisor + 6 extractores + plan + resumen

    [linea] = lineas(ruta_log)
    assert linea["id_ejecucion"] == r.id_ejecucion
    assert linea["decision"] | {"origen": "decisor"} == linea["decision"]
    assert linea["decision"]["restaurantes"] == ["Mangos Restaurante"]
    assert [a["endpoint"] for a in linea["api"]] == [
        "GET /restaurantes", "GET /restaurantes/102", "POST /predict/batch",
    ]
    assert [p["paso"] for p in linea["cadena"]] == [
        "extraer", "hallazgos", "priorizar", "plan", "plan_valido", "resumen", "informe",
    ]
    assert linea["paralelo"]["extractores"] == 6
    assert linea["compuertas"]["hallazgos"] == 2 and linea["compuertas"]["acciones_plan"] == 1
    assert linea["costo"]["llamadas_modelo"] == 9
    assert linea["salida"]["tipo"] == "informe"


def test_la_auditoria_no_guarda_resenas_completas(armar, ruta_log):
    armar(guion(pide("Mangos Restaurante"))).responder("¿Cómo está Mangos Restaurante?")
    texto = ruta_log.read_text(encoding="utf-8")
    assert "Fuimos un martes por la noche" not in texto  # reseña sin menciones: no aparece


def test_sin_hallazgos_da_informe_parcial(armar):
    r = armar(guion(pide("Mangos Restaurante"), extraccion=lambda a, m: [])).responder("¿Cómo está Mangos Restaurante?")
    assert r.tipo == "informe_parcial" and r.motivo == "sin_hallazgos"
    assert r.ejecucion["compuertas"]["corte"] == "sin_hallazgos"


# ------------------------------------------------- ④ estados de la herramienta


def test_no_encontrado(armar):
    r = armar(guion(pide("La Casa de Pepe"))).responder("¿Cómo está La Casa de Pepe?")
    assert r.tipo == "texto" and r.motivo == "no_encontrado"


def test_api_caida_es_error_servicio_y_queda_en_el_log(armar, api_falsa, ruta_log):
    api_falsa.caida = True
    cliente = guion(pide("Mangos Restaurante"))
    r = armar(cliente).responder("¿Cómo está Mangos Restaurante?")
    assert r.tipo == "error" and r.motivo == "error_servicio"
    assert len(cliente.llamadas) == 1  # solo el decisor: la cadena no corre sin datos
    [linea] = lineas(ruta_log)
    assert linea["api"][0]["ok"] is False
    assert linea["errores"][0].startswith("error_servicio")


# --------------------------------------------- ② ambiguo + pendiente en código


def test_ambiguo_devuelve_pregunta_numerada_y_pendiente(armar):
    r = armar(guion(pide("Mangos", foco="atencion"))).responder("¿Cómo está Mangos en atención?")
    assert r.tipo == "pregunta" and r.motivo == "ambiguo"
    assert "1) Mangos" in r.markdown and "2) Mangos Restaurante" in r.markdown
    assert [o.id for o in r.pendiente.opciones] == [101, 102]
    assert r.pendiente.foco == "atencion"


def test_responder_al_pendiente_no_vuelve_a_llamar_al_decisor(armar, ruta_log):
    analista = armar(guion(pide("Mangos", foco="atencion")))
    pregunta = analista.responder("¿Cómo está Mangos en atención?")

    cliente = guion(decision=AssertionError("no debía llamarse al decisor"))
    analista.cliente = cliente
    r = analista.responder(Consulta(mensaje="el segundo", pendiente=pregunta.pendiente))

    assert r.tipo == "informe"
    assert decisor_llamado(cliente) == 0 and len(cliente.llamadas) == 8
    assert r.markdown.startswith("# Reputación de Mangos Restaurante")
    assert r.markdown.index("| Atención |") < r.markdown.index("| Comida |")  # conserva el foco
    linea = lineas(ruta_log)[-1]
    assert linea["entrada"]["pendiente_resuelto"] == "Mangos Restaurante"
    assert linea["decision"]["origen"] == "pendiente"


def test_si_no_elige_una_opcion_decide_el_modelo(armar):
    pendiente = armar(guion(pide("Mangos"))).responder("Mangos").pendiente
    cliente = guion(respuesta_texto("Puedo analizar su restaurante."))
    r = Analista(cliente, armar(cliente).servicio, auditoria=Auditoria(None)).responder(
        Consulta(mensaje="mejor dime cómo funciona esto", pendiente=pendiente)
    )
    assert decisor_llamado(cliente) == 1 and r.tipo == "texto"


PENDIENTE = Pendiente(
    nombre_ambiguo="Mangos",
    opciones=[OpcionPendiente(id=101, nombre="Mangos"), OpcionPendiente(id=102, nombre="Mangos Restaurante")],
    otros_restaurantes=["Cala Restaurante"],
    restaurante_dueno="Mangos",
    foco="demora",
)


@pytest.mark.parametrize(
    "mensaje, id_esperado",
    [
        ("Mangos Restaurante", 102),
        ("el de mangos restaurante, por favor", 102),
        ("Mangos", 101),
        ("2", 102),
        ("el segundo", 102),
        ("la primera", 101),
        ("el último", 102),
        ("opción 1", 101),
    ],
)
def test_resolver_pendiente(mensaje, id_esperado):
    assert resolver_pendiente(mensaje, PENDIENTE).id == id_esperado


@pytest.mark.parametrize("mensaje", ["7", "¿y la atención?", "quiero comparar con 2 restaurantes más de la zona"])
def test_resolver_pendiente_no_adivina(mensaje):
    assert resolver_pendiente(mensaje, PENDIENTE) is None


def test_args_desde_pendiente_conserva_comparacion_dueno_y_foco():
    args, resueltos = args_desde_pendiente(PENDIENTE, PENDIENTE.opciones[1])
    assert args.restaurantes == ["Mangos Restaurante", "Cala Restaurante"]
    assert args.restaurante_dueno == "Mangos Restaurante"
    assert args.foco == "demora"
    assert resueltos["Mangos Restaurante"].id == 102


def test_comparacion_ambigua_resuelta_mantiene_al_dueno_primero(armar):
    analista = armar(guion(pide("Cala Restaurante", "Mangos")))
    pregunta = analista.responder("Compara Cala Restaurante con Mangos")
    assert pregunta.pendiente.restaurante_dueno == "Cala Restaurante"

    analista.cliente = guion()
    r = analista.responder(Consulta(mensaje="2", pendiente=pregunta.pendiente))
    assert r.markdown.startswith("# Cala Restaurante frente a Mangos Restaurante")


# ----------------------------------------------------------- tope y errores


def test_cliente_con_tope_corta_al_pasarse():
    tope = ClienteConTope(ClienteGuion([respuesta_texto("a"), respuesta_texto("b")]), tope=1)
    tope.completar("hola")
    with pytest.raises(LimiteLlamadas):
        tope.completar("otra")


def test_superar_el_tope_responde_y_audita(servicio, ruta_log):
    cliente = guion(pide("Mangos Restaurante"))
    analista = Analista(cliente, servicio, auditoria=Auditoria(ruta_log), tope=7)
    r = analista.responder("¿Cómo está Mangos Restaurante?")
    # decisor + 6 extractores = 7; el plan sería la 8.ª y se corta antes de llamar al modelo
    assert len(cliente.llamadas) == 7
    assert r.tipo == "error" and r.motivo == "limite_llamadas"
    assert lineas(ruta_log)[0]["errores"][0].startswith("limite_llamadas")


def test_error_inesperado_igual_se_audita(armar, ruta_log):
    r = armar(guion(RuntimeError("se cayó Anthropic"))).responder("¿Cómo está Mangos Restaurante?")
    assert r.tipo == "error" and r.markdown == MENSAJE_ERROR_INTERNO
    [linea] = lineas(ruta_log)
    assert linea["errores"] == ["RuntimeError: se cayó Anthropic"]
    assert linea["salida"]["motivo"] == "error_interno"


# -------------------------------------------------------------------- caché


def test_la_cache_evita_extraer_dos_veces_el_mismo_restaurante(armar, ruta_log):
    analista = armar(guion(pide("Mangos Restaurante")))
    primera = analista.responder("¿Cómo está Mangos Restaurante?")

    cliente = guion(pide("Mangos Restaurante", foco="fortalezas"))
    analista.cliente = cliente
    segunda = analista.responder("¿Qué elogian de Mangos Restaurante?")

    assert len(cliente.llamadas) == 3  # decisor + plan + resumen: 0 extractores
    tabla = lambda md: md[md.index("## Por aspecto"):md.index("## ", md.index("## Por aspecto") + 3)]
    assert tabla(primera.markdown) == tabla(segunda.markdown)
    assert lineas(ruta_log)[-1]["paralelo"]["desde_cache"] == ["Mangos Restaurante"]


def test_la_cache_no_guarda_extracciones_con_fallas(armar):
    def con_falla(aspecto, mensajes):
        if aspecto == "precio":
            raise RuntimeError("timeout")
        return menciones(aspecto, mensajes)

    analista = armar(guion(pide("Mangos Restaurante"), extraccion=con_falla))
    analista.responder("¿Cómo está Mangos Restaurante?")
    assert len(analista.cache) == 0
