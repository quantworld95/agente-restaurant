"""F8 · La comparación de la evaluación en vivo del decisor (sin red): que mida lo que dice medir."""

from agente.decisor import Decision
from agente.modelos_reputacion import ArgsAnalizar
from evaluacion.evaluar_decisor import FRASES, analizar, comparar, directa


def decision(*restaurantes, foco="general", dueno=None):
    args = ArgsAnalizar(restaurantes=list(restaurantes), foco=foco, restaurante_dueno=dueno)
    return Decision(ruta="analizar_reputacion", args=args)


def test_todo_correcto_ignora_mayusculas_tildes_y_orden():
    esperado = analizar("c", "frase", "Mangos Restaurante", "Cala Restaurante", dueno="Mangos Restaurante")
    r = comparar(decision("cala restaurante", "MANGOS restaurante", dueno="mangos restaurante"), esperado)
    assert r.ruta_ok and r.todo_ok and r.diferencias == []


def test_detecta_foco_y_restaurantes_distintos():
    r = comparar(decision("Mangos", foco="quejas"), analizar("f", "frase", "Mangos Restaurante", foco="demora"))
    assert r.ruta_ok and not r.todo_ok
    assert r.diferencias == ["restaurantes", "foco"]


def test_el_dueno_solo_se_exige_si_la_frase_lo_dice():
    sin_dueno = analizar("c", "frase", "Mangos Restaurante", "Cala Restaurante")
    assert comparar(decision("Mangos Restaurante", "Cala Restaurante"), sin_dueno).todo_ok
    con_dueno = analizar("c", "frase", "Mangos Restaurante", "Cala Restaurante", dueno="Mangos Restaurante")
    assert comparar(decision("Mangos Restaurante", "Cala Restaurante"), con_dueno).diferencias == ["dueño"]


def test_ruta_equivocada():
    r = comparar(Decision(ruta="respuesta_directa", texto="Hola"), analizar("g", "frase", "Mangos Restaurante"))
    assert not r.ruta_ok and r.diferencias == ["ruta"]
    assert comparar(Decision(ruta="respuesta_directa", texto="Hola"), directa("s", "Hola")).todo_ok


def test_las_frases_cubren_todas_las_decisiones_del_plan():
    assert len(FRASES) == 28
    assert len({e.frase for e in FRASES}) == len(FRASES)
    rutas = {e.ruta for e in FRASES}
    assert rutas == {"analizar_reputacion", "respuesta_directa"}
    focos = {e.foco for e in FRASES if e.ruta == "analizar_reputacion"}
    assert focos == {"general", "quejas", "fortalezas", "comida", "atencion", "precio", "demora", "ambiente", "limpieza"}
