"""F0 · La base funciona: se importan `comun` y `agente`, y el doble de prueba responde sin red."""

from comun import ClienteLLM, RegistroHerramientas, Traza, texto_de
from comun.pruebas import ClienteGuion, respuesta_texto


def test_se_importan_las_piezas():
    import agente

    assert agente.__doc__
    assert ClienteLLM and RegistroHerramientas and Traza


def test_cliente_guion_responde_sin_red():
    cliente = ClienteGuion([respuesta_texto("hola")])

    respuesta = cliente.completar(mensajes=[{"role": "user", "content": "hola"}])

    assert texto_de(respuesta) == "hola"
