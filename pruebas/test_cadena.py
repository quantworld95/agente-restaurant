"""F6 · Motor de prompt chaining: orden de los pasos, eslabones sync/async, compuertas que
detienen, compuertas que dejan datos verificados y avisos acumulados. Sin modelo ni red."""

import asyncio

from agente.cadena import Cadena, Compuerta, Eslabon, Veredicto


def correr(pasos, entrada=1):
    return asyncio.run(Cadena(pasos).ejecutar(entrada))


def test_cada_paso_lee_lo_anterior_y_deja_su_salida_con_su_nombre():
    r = correr([
        Eslabon("doble", lambda ctx: ctx["entrada"] * 2),
        Eslabon("mas_uno", lambda ctx: ctx["doble"] + 1),
    ], entrada=5)
    assert r.completada
    assert r.contexto["doble"] == 10 and r.contexto["mas_uno"] == 11


def test_un_eslabon_puede_ser_async():
    async def lento(ctx):
        await asyncio.sleep(0)
        return "listo"

    r = correr([Eslabon("lento", lento), Eslabon("despues", lambda ctx: ctx["lento"].upper())])
    assert r.contexto["despues"] == "LISTO"


def test_la_compuerta_detiene_y_no_corre_lo_siguiente():
    corrio = []
    r = correr([
        Eslabon("a", lambda ctx: 1),
        Compuerta("revisar", lambda ctx: Veredicto(False, ["sin datos"], motivo="sin_hallazgos")),
        Eslabon("b", lambda ctx: corrio.append("b")),
    ])
    assert not r.completada
    assert r.motivo_corte == "sin_hallazgos"
    assert r.avisos == ["sin datos"]
    assert corrio == [] and "b" not in r.contexto
    assert [x.nombre for x in r.registros] == ["a", "revisar"]


def test_la_compuerta_deja_lo_verificado_en_el_contexto():
    r = correr([
        Eslabon("crudo", lambda ctx: [1, -2, 3]),
        Compuerta("filtrado", lambda ctx: Veredicto(True, datos=[x for x in ctx["crudo"] if x > 0])),
        Eslabon("suma", lambda ctx: sum(ctx["filtrado"])),
    ])
    assert r.contexto["filtrado"] == [1, 3]
    assert r.contexto["suma"] == 4


def test_compuerta_sin_datos_no_ocupa_clave():
    r = correr([Compuerta("solo_revisa", lambda ctx: Veredicto(True))])
    assert r.completada and "solo_revisa" not in r.contexto


def test_los_avisos_se_acumulan_y_los_pasos_los_ven():
    r = correr([
        Compuerta("c1", lambda ctx: Veredicto(True, ["uno"])),
        Compuerta("c2", lambda ctx: Veredicto(True, ["dos"])),
        Eslabon("ve", lambda ctx: list(ctx["avisos"])),
    ])
    assert r.avisos == ["uno", "dos"]
    assert r.contexto["ve"] == ["uno", "dos"]


def test_el_registro_dice_tipo_y_modelo_de_cada_paso():
    r = correr([
        Eslabon("llm", lambda ctx: "x", modelo="haiku"),
        Compuerta("puerta", lambda ctx: Veredicto(True)),
        Eslabon("codigo", lambda ctx: "y"),
    ])
    assert [(x.nombre, x.tipo, x.modelo) for x in r.registros] == [
        ("llm", "eslabón", "haiku"),
        ("puerta", "compuerta", "código"),
        ("codigo", "eslabón", "código"),
    ]
    assert r.segundos_totales >= 0
