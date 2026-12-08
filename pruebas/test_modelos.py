"""F2 · Esquemas: lo que devuelve el LLM se valida antes de que el código lo use."""

import pytest
from pydantic import ValidationError

from agente.modelos_reputacion import (
    ArgsAnalizar,
    ArgsResponder,
    Consulta,
    ExtraccionAspecto,
    Pendiente,
    PlanAccion,
)

# ------------------------------------------------------------ analizar


def test_analizar_un_restaurante_con_valores_por_defecto():
    args = ArgsAnalizar(restaurantes=["Mangos Restaurante"])
    assert args.foco == "general"
    assert args.restaurante_dueno is None


def test_analizar_comparacion_con_dueno_y_foco():
    args = ArgsAnalizar(
        restaurantes=["Mangos Restaurante", "Cala Restaurante"],
        restaurante_dueno="mangos restaurante",  # sin mayúsculas también vale
        foco="atencion",
    )
    assert len(args.restaurantes) == 2


def test_analizar_limpia_espacios_de_los_nombres():
    args = ArgsAnalizar(restaurantes=["  Mangos   Restaurante "])
    assert args.restaurantes == ["Mangos Restaurante"]


@pytest.mark.parametrize(
    "datos",
    [
        {"restaurantes": []},                                         # ninguno
        {"restaurantes": ["A", "B", "C"]},                            # más de 2
        {"restaurantes": ["  "]},                                     # nombre vacío
        {"restaurantes": ["Mangos", "mangos"]},                       # repetido
        {"restaurantes": ["Mangos"], "foco": "postres"},              # foco fuera de la lista
        {"restaurantes": ["Mangos"], "restaurante_dueno": "Cala"},    # dueño que no está en la lista
    ],
)
def test_analizar_rechaza_argumentos_invalidos(datos):
    with pytest.raises(ValidationError):
        ArgsAnalizar(**datos)


# ------------------------------------------------------------ responder


def test_responder_acepta_solo_motivos_del_modelo():
    assert ArgsResponder(motivo="saludo", mensaje="Hola").motivo == "saludo"
    # "ambiguo" o "error_servicio" los decide el código, no el modelo
    for motivo in ("ambiguo", "error_servicio", "otro"):
        with pytest.raises(ValidationError):
            ArgsResponder(motivo=motivo, mensaje="x")


def test_responder_exige_mensaje():
    with pytest.raises(ValidationError):
        ArgsResponder(motivo="saludo", mensaje="")


# ------------------------------------------------------- extractor y plan


def test_extraccion_vacia_es_valida():
    assert ExtraccionAspecto().menciones == []
    assert ExtraccionAspecto.model_validate({"menciones": []}).menciones == []


def test_extraccion_valida_numero_y_tipo():
    ok = ExtraccionAspecto.model_validate(
        {"menciones": [{"resena": 3, "tipo": "queja", "cita": "Esperamos casi una hora"}]}
    )
    assert ok.menciones[0].resena == 3
    for mala in ({"resena": 0, "tipo": "queja", "cita": "x"}, {"resena": 1, "tipo": "neutro", "cita": "x"}):
        with pytest.raises(ValidationError):
            ExtraccionAspecto.model_validate({"menciones": [mala]})


def test_plan_de_1_a_3_acciones():
    accion = {"id_problema": "demora", "accion": "Más personal en hora punta", "por_que": "6 quejas"}
    assert len(PlanAccion.model_validate({"acciones": [accion] * 3}).acciones) == 3
    for n in (0, 4):
        with pytest.raises(ValidationError):
            PlanAccion.model_validate({"acciones": [accion] * n})


# ---------------------------------------------------- entrada del agente


def test_consulta_minima():
    c = Consulta(mensaje="Hola")
    assert c.historial == [] and c.pendiente is None


def test_consulta_no_limita_longitud_eso_lo_hace_la_validacion():
    assert Consulta(mensaje="a" * 5000).mensaje


def test_consulta_con_pendiente_desde_json():
    c = Consulta.model_validate(
        {
            "mensaje": "Mangos Restaurante",
            "historial": [{"rol": "dueno", "texto": "¿Cómo está Mangos?"}],
            "pendiente": {
                "nombre_ambiguo": "Mangos",
                "opciones": [{"id": 242558, "nombre": "Mangos"}, {"id": 88396, "nombre": "Mangos Restaurante"}],
                "foco": "quejas",
            },
        }
    )
    assert c.pendiente.opciones[1].id == 88396
    assert c.pendiente.foco == "quejas"


def test_pendiente_necesita_al_menos_dos_opciones():
    with pytest.raises(ValidationError):
        Pendiente(nombre_ambiguo="Mangos", opciones=[{"id": 1, "nombre": "Mangos"}])
