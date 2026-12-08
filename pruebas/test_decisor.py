"""F3 · Decisor: una llamada a Haiku que pide la herramienta o responde con texto.

El modelo se reemplaza por ClienteGuion: estas pruebas verifican qué hace el CÓDIGO con cada
respuesta posible del modelo, sin red ni llave.
"""

from comun.pruebas import (
    ClienteGuion,
    respuesta_herramienta,
    respuesta_herramientas,
    respuesta_texto,
)
from agente.decisor import MENSAJE_AYUDA, MENSAJE_REFORMULAR, SISTEMA, armar_mensajes, decidir
from agente.modelos_reputacion import Turno


def decidir_con(respuesta, mensaje="mensaje del dueño", historial=()):
    cliente = ClienteGuion([respuesta])
    return decidir(cliente, mensaje, historial), cliente


def pide(entrada):
    return respuesta_herramienta("analizar_reputacion", entrada)


# ------------------------------------------------------ ruta: analizar


def test_un_restaurante():
    d, _ = decidir_con(pide({"restaurantes": ["Mangos Restaurante"]}))

    assert d.ruta == "analizar_reputacion"
    assert d.args.restaurantes == ["Mangos Restaurante"]
    assert d.args.foco == "general"
    assert d.motivo is None


def test_foco_de_la_pregunta():
    d, _ = decidir_con(pide({"restaurantes": ["Mangos Restaurante"], "foco": "quejas"}))
    assert d.args.foco == "quejas"


def test_comparacion_con_dueno():
    d, _ = decidir_con(
        pide({
            "restaurantes": ["Mangos Restaurante", "Cala Restaurante"],
            "restaurante_dueno": "Mangos Restaurante",
            "foco": "atencion",
        })
    )
    assert d.ruta == "analizar_reputacion"
    assert d.args.restaurante_dueno == "Mangos Restaurante"
    assert len(d.args.restaurantes) == 2


def test_dos_llamadas_separadas_se_unen_en_una():
    d, _ = decidir_con(
        respuesta_herramientas([
            ("analizar_reputacion", {"restaurantes": ["Mangos Restaurante"], "restaurante_dueno": "Mangos Restaurante"}, "t1"),
            ("analizar_reputacion", {"restaurantes": ["Cala Restaurante"], "foco": "atencion"}, "t2"),
        ])
    )
    assert d.ruta == "analizar_reputacion"
    assert d.args.restaurantes == ["Mangos Restaurante", "Cala Restaurante"]
    assert d.args.restaurante_dueno == "Mangos Restaurante"
    assert d.args.foco == "atencion"
    assert len(d.entradas_herramienta) == 2


# ---------------------------------------------- ruta: respuesta directa


def test_saludo_responde_con_el_texto_del_modelo():
    d, _ = decidir_con(respuesta_texto("¡Hola! Soy el Analista de reputación…"), "Hola")

    assert d.ruta == "respuesta_directa"
    assert d.texto.startswith("¡Hola!")
    assert d.args is None and d.motivo is None


def test_falta_el_restaurante_pide_el_nombre():
    d, _ = decidir_con(
        respuesta_texto("¿De qué restaurante? Por ejemplo: «¿Cómo está Mangos Restaurante?»"),
        "¿Cómo está mi reputación?",
    )
    assert d.ruta == "respuesta_directa"
    assert "restaurante" in d.texto


def test_respuesta_vacia_usa_el_mensaje_de_ayuda():
    d, _ = decidir_con(respuesta_texto(""))
    assert d.ruta == "respuesta_directa"
    assert d.texto == MENSAJE_AYUDA


def test_se_guarda_el_razonamiento_resumido():
    d, _ = decidir_con(respuesta_texto("Hola", pensamiento="Es un saludo, no hay restaurante."))
    assert d.razonamiento == ["Es un saludo, no hay restaurante."]


# ---------------------------------------------- argumentos inválidos


def test_tres_restaurantes_pide_reformular():
    d, _ = decidir_con(pide({"restaurantes": ["A", "B", "C"]}))

    assert d.ruta == "respuesta_directa"
    assert d.motivo == "argumentos_invalidos"
    assert d.texto == MENSAJE_REFORMULAR
    assert d.error
    assert d.entradas_herramienta == [{"restaurantes": ["A", "B", "C"]}]


def test_foco_inventado_pide_reformular():
    d, _ = decidir_con(pide({"restaurantes": ["Mangos"], "foco": "postres"}))
    assert d.motivo == "argumentos_invalidos"


def test_dos_llamadas_que_suman_mas_de_dos_restaurantes():
    d, _ = decidir_con(
        respuesta_herramientas([
            ("analizar_reputacion", {"restaurantes": ["A", "B"]}, "t1"),
            ("analizar_reputacion", {"restaurantes": ["C"]}, "t2"),
        ])
    )
    assert d.motivo == "argumentos_invalidos"


def test_herramienta_desconocida():
    d, _ = decidir_con(respuesta_herramienta("borrar_resenas", {"id": 1}))
    assert d.motivo == "argumentos_invalidos"
    assert "borrar_resenas" in d.error


# ------------------------------------------------------- la llamada


def test_una_sola_llamada_a_haiku_con_la_herramienta_y_el_sistema():
    _, cliente = decidir_con(respuesta_texto("Hola"), "Hola")

    assert len(cliente.llamadas) == 1
    llamada = cliente.llamadas[0]
    assert llamada["modelo"] == cliente.config.modelo_rapido
    assert llamada["sistema"] == SISTEMA
    assert [h["name"] for h in llamada["herramientas"]] == ["analizar_reputacion"]


def test_el_historial_llega_al_modelo():
    historial = [
        Turno(rol="dueno", texto="¿Cómo está Mangos Restaurante?"),
        Turno(rol="agente", texto="Informe de Mangos Restaurante…"),
    ]
    _, cliente = decidir_con(respuesta_texto("ok"), "¿y la atención?", historial)

    assert [m["role"] for m in cliente.llamadas[0]["mensajes"]] == ["user", "assistant", "user"]
    assert cliente.llamadas[0]["mensajes"][-1]["content"] == "¿y la atención?"


# ---------------------------------------------------- armar mensajes


def test_armar_mensajes_sin_historial():
    assert armar_mensajes("Hola") == [{"role": "user", "content": "Hola"}]


def test_armar_mensajes_alterna_roles_y_empieza_por_el_usuario():
    historial = [
        Turno(rol="agente", texto="bienvenida"),   # se descarta: la API exige empezar por el usuario
        Turno(rol="dueno", texto="uno"),
        Turno(rol="dueno", texto="dos"),           # se une con el anterior
        Turno(rol="agente", texto="respuesta"),
    ]
    assert armar_mensajes("tres", historial) == [
        {"role": "user", "content": "uno\n\ndos"},
        {"role": "assistant", "content": "respuesta"},
        {"role": "user", "content": "tres"},
    ]


def test_armar_mensajes_une_el_actual_si_el_ultimo_fue_del_dueno():
    historial = [Turno(rol="dueno", texto="hola")]
    assert armar_mensajes("¿Cómo está Mangos?", historial) == [
        {"role": "user", "content": "hola\n\n¿Cómo está Mangos?"}
    ]
