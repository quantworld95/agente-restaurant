"""F2 · Validación de la entrada: se decide en código, antes de llamar al modelo."""

from agente import config
from agente.modelos_reputacion import Turno
from agente.validacion import MAX_CARACTERES_TURNO, recortar_historial, validar_mensaje


def test_mensaje_valido_se_limpia():
    r = validar_mensaje("   ¿Cómo está Mangos Restaurante?  ")
    assert r.valido
    assert r.texto == "¿Cómo está Mangos Restaurante?"
    assert r.respuesta is None


def test_mensaje_vacio_o_solo_espacios():
    for mensaje in ("", "    ", "\n\t", None):
        r = validar_mensaje(mensaje)
        assert not r.valido
        assert r.motivo == "vacio"
        assert "Escriba su pregunta" in r.respuesta


def test_mensaje_demasiado_largo():
    r = validar_mensaje("a" * (config.MAX_CARACTERES + 1))
    assert not r.valido
    assert r.motivo == "muy_largo"
    assert str(config.MAX_CARACTERES) in r.respuesta


def test_mensaje_justo_en_el_limite_es_valido():
    assert validar_mensaje("a" * config.MAX_CARACTERES).valido


def test_los_espacios_de_los_bordes_no_cuentan_para_el_limite():
    assert validar_mensaje("  " + "a" * config.MAX_CARACTERES + "  ").valido


def test_mensaje_sin_letras_ni_numeros():
    r = validar_mensaje("??? !!! ...")
    assert not r.valido
    assert r.motivo == "sin_texto"


def test_historial_se_queda_con_los_ultimos_turnos():
    historial = [Turno(rol="dueno", texto=f"mensaje {i}") for i in range(10)]
    recortado = recortar_historial(historial)
    assert len(recortado) == config.MAX_TURNOS
    assert recortado[-1].texto == "mensaje 9"
    assert recortado[0].texto == f"mensaje {10 - config.MAX_TURNOS}"


def test_historial_recorta_turnos_largos_y_quita_vacios():
    historial = [
        Turno(rol="agente", texto="x" * 3000),  # p. ej. un informe completo
        Turno(rol="dueno", texto="   "),
    ]
    recortado = recortar_historial(historial)
    assert len(recortado) == 1
    assert len(recortado[0].texto) == MAX_CARACTERES_TURNO


def test_historial_vacio():
    assert recortar_historial([]) == []
