"""F7 · La conversación de consola hace lo mismo que hará el frontend: historial con tope y pendiente."""

from agente import config
from agente.agente import RespuestaAgente
from agente.modelos_reputacion import OpcionPendiente, Pendiente
from main import Conversacion

PENDIENTE = Pendiente(
    nombre_ambiguo="Mangos",
    opciones=[OpcionPendiente(id=101, nombre="Mangos"), OpcionPendiente(id=102, nombre="Mangos Restaurante")],
)


def test_guarda_el_pendiente_solo_mientras_hay_pregunta():
    c = Conversacion()
    c.anotar("Mangos", RespuestaAgente(tipo="pregunta", markdown="¿Cuál?", pendiente=PENDIENTE))
    assert c.consulta("el segundo").pendiente == PENDIENTE
    c.anotar("el segundo", RespuestaAgente(tipo="informe", markdown="# Informe"))
    assert c.consulta("otra").pendiente is None


def test_historial_con_tope_y_sin_mensajes_vacios():
    c = Conversacion()
    c.anotar("", RespuestaAgente(tipo="texto", markdown="Escriba su pregunta."))
    assert c.historial == []
    for i in range(10):
        c.anotar(f"mensaje {i}", RespuestaAgente(tipo="texto", markdown=f"respuesta {i}"))
    assert len(c.historial) == config.MAX_TURNOS
    assert [t.rol for t in c.historial[-2:]] == ["dueno", "agente"]
    assert c.historial[-1].texto == "respuesta 9"
