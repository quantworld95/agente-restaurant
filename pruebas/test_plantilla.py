"""F6 · Cadena completa con ClienteGuion y el informe que arma la plantilla.

Un restaurante: 6 extractores + plan (Sonnet) + resumen (Haiku) = 8 llamadas.
Dos restaurantes: 12 + 1 + 1 = 14. Si la compuerta detiene: solo los extractores.
"""

import asyncio
import re

import pytest

from agente.compuertas import MENSAJE_SIN_HALLAZGOS
from agente.modelos_reputacion import ExtraccionAspecto, PlanAccion
from agente.pasos_reputacion import EntradaCadena, ejecutar_cadena
from agente.servicio_sentimiento import Restaurante
from comun.pruebas import ClienteGuion, respuesta_texto

RESUMEN = "Sus clientes valoran la comida, pero les molesta la espera."


@pytest.fixture
def mangos(servicio):
    return servicio.analizar(Restaurante(id=102, nombre="Mangos Restaurante"))


@pytest.fixture
def cala(servicio):
    return servicio.analizar(Restaurante(id=202, nombre="Cala Restaurante"))


def menciones_mangos(aspecto):
    return {
        "demora": [
            {"resena": 2, "tipo": "queja", "cita": "Esperamos casi una hora"},
            {"resena": 8, "tipo": "queja", "cita": "Servicio lento"},
            {"resena": 3, "tipo": "queja", "cita": "una cita inventada"},  # la compuerta la descarta
        ],
        "comida": [
            {"resena": 6, "tipo": "elogio", "cita": "La comida rica"},
            {"resena": 8, "tipo": "elogio", "cita": "la comida rica"},
        ],
    }.get(aspecto, [])


def guion(extraccion=menciones_mangos, plan_ids=("demora", "precio")):
    """Responde según lo que se pide, porque los extractores llegan en cualquier orden."""

    def responder(tipo, mensajes, opciones):
        esquema = opciones.get("esquema")
        if esquema is ExtraccionAspecto:
            aspecto = re.search(r"Tu único aspecto es (\w+)", opciones["sistema"]).group(1)
            return {"menciones": extraccion(aspecto) if "Mangos" in mensajes else []}
        if esquema is PlanAccion:
            return {"acciones": [
                {"id_problema": i, "accion": f"Acción sobre {i}.", "por_que": "Lo piden las reseñas."}
                for i in plan_ids
            ]}
        return respuesta_texto(RESUMEN)

    return ClienteGuion(responder=responder)


def correr(cliente, restaurantes, foco="general"):
    return asyncio.run(ejecutar_cadena(cliente, EntradaCadena(restaurantes, foco, "¿Cómo me ven?")))


def por_tipo(cliente):
    tipos = [ll.get("esquema", ll["tipo"]) for ll in cliente.llamadas]
    return {
        "extractores": sum(t is ExtraccionAspecto for t in tipos),
        "plan": sum(t is PlanAccion for t in tipos),
        "resumen": tipos.count("completar"),
    }


# ------------------------------------------------------------ un restaurante


def test_cadena_completa_hace_ocho_llamadas_con_el_modelo_que_toca(mangos):
    cliente = guion()
    informe = correr(cliente, [mangos])
    assert informe.completo
    assert por_tipo(cliente) == {"extractores": 6, "plan": 1, "resumen": 1}
    modelos = {ll.get("esquema", ll["tipo"]): ll["modelo"] for ll in cliente.llamadas}
    assert modelos[PlanAccion] == "modelo-de-prueba"              # Sonnet
    assert modelos["completar"] == "modelo-rapido-de-prueba"       # Haiku
    assert modelos[ExtraccionAspecto] == "modelo-rapido-de-prueba"


def test_informe_individual_con_datos_verificados(mangos):
    informe = correr(guion(), [mangos])
    md = informe.markdown
    p = mangos.porcentajes
    assert md.startswith("# Reputación de Mangos Restaurante")
    assert f"{p['negativo']:.1f} % negativo" in md and f"{p['positivo']:.1f} % positivo" in md
    assert RESUMEN in md
    assert "| Demora | 2 | 0 |" in md                       # la cita inventada no cuenta
    assert "**Demora** (2 reseñas): «Esperamos casi una hora» · «Servicio lento»" in md
    assert "**Comida** (2 reseñas)" in md
    assert "una cita inventada" not in md
    assert "## Plan de mejora" in md and "Acción sobre demora." in md
    assert "Acción sobre precio." not in md                  # la compuerta del plan la quitó


def test_los_avisos_de_ambas_compuertas_llegan_al_informe(mangos):
    informe = correr(guion(), [mangos])
    assert any("descart" in a for a in informe.avisos)
    assert any("Se quitó 1 acción" in a for a in informe.avisos)
    for aviso in informe.avisos:
        assert f"> ⚠ {aviso}" in informe.markdown
    assert [a.id_problema for a in informe.plan] == ["demora"]
    assert informe.resumen == RESUMEN


def test_el_foco_fortalezas_pone_los_puntos_fuertes_primero(mangos):
    md = correr(guion(), [mangos], foco="fortalezas").markdown
    assert md.index("## Puntos fuertes") < md.index("## Principales quejas")


def test_extractor_caido_aparece_como_sin_datos(mangos):
    def con_falla(aspecto):
        if aspecto == "precio":
            raise RuntimeError("timeout")
        return menciones_mangos(aspecto)

    informe = correr(guion(con_falla), [mangos])
    assert informe.completo
    assert "| Precio | sin datos | sin datos |" in informe.markdown
    assert any("precio" in a for a in informe.avisos)


# ----------------------------------------------------------------- compuerta


def test_sin_hallazgos_se_detiene_e_informe_parcial(mangos):
    cliente = guion(extraccion=lambda aspecto: [])
    informe = correr(cliente, [mangos])
    assert not informe.completo
    assert informe.motivo == "sin_hallazgos"
    assert por_tipo(cliente) == {"extractores": 6, "plan": 0, "resumen": 0}
    assert f"{mangos.porcentajes['positivo']:.1f} % positivo" in informe.markdown
    assert MENSAJE_SIN_HALLAZGOS in informe.markdown
    assert informe.plan == [] and informe.resumen == ""


# ------------------------------------------------------------- comparación


def test_comparacion_hace_catorce_llamadas_y_arma_el_informe(mangos, cala):
    cliente = guion(plan_ids=("demora",))
    informe = correr(cliente, [mangos, cala], foco="demora")
    md = informe.markdown
    assert informe.completo
    assert por_tipo(cliente) == {"extractores": 12, "plan": 1, "resumen": 1}
    assert md.startswith("# Mangos Restaurante frente a Cala Restaurante")
    assert "| Positivas |" in md
    assert "| Demora | -2 (0 elogios / 2 quejas) | +0 (0 elogios / 0 quejas) | Cala Restaurante |" in md
    assert "## Donde Cala Restaurante es mejor" in md
    assert "- **Demora:** sus clientes se quejan: «Esperamos casi una hora» · «Servicio lento»" in md
    assert "## Qué aprender de Cala Restaurante" in md
    assert md.index("| Demora |") < md.index("| Comida |")      # el foco va primero


def test_singular_y_plural_en_los_conteos(mangos, cala):
    def una_queja(aspecto):
        return [{"resena": 5, "tipo": "queja", "cita": "Muy caro"}] if aspecto == "precio" else menciones_mangos(aspecto)

    md = correr(guion(una_queja, plan_ids=("demora",)), [mangos, cala]).markdown
    assert "| Precio | -1 (0 elogios / 1 queja) |" in md


# ------------------------------------------------- datos para la web (F9)

from agente.plantilla import datos_informe  # noqa: E402


def test_datos_individual_para_la_web(mangos):
    d = datos_informe(correr(guion(), [mangos], foco="demora"))
    assert d["tipo"] == "individual" and d["comparacion"] is None
    [r] = d["restaurantes"]
    assert r["nombre"] == "Mangos Restaurante" and r["resenas"] == 7
    assert r["porcentajes"] == mangos.porcentajes
    assert d["resumen"] == RESUMEN
    assert d["aspectos"][0] == {"aspecto": "demora", "nombre": "Demora", "quejas": 2, "elogios": 0,
                                "sin_datos": False, "foco": True}
    assert d["quejas"] == [{"aspecto": "demora", "nombre": "Demora", "n": 2,
                            "citas": ["Esperamos casi una hora", "Servicio lento"]}]
    assert [f["aspecto"] for f in d["fortalezas"]] == ["comida"]
    assert d["plan"]["titulo"] == "Plan de mejora"
    assert [a["aspecto"] for a in d["plan"]["acciones"]] == ["demora"]  # «precio» lo quitó la compuerta
    assert any("descart" in a for a in d["avisos"])


def test_datos_comparacion_para_la_web(mangos, cala):
    d = datos_informe(correr(guion(plan_ids=("demora",)), [mangos, cala], foco="demora"))
    c = d["comparacion"]
    assert d["tipo"] == "comparacion" and len(d["restaurantes"]) == 2
    assert c["dueno"] == "Mangos Restaurante" and c["otro"] == "Cala Restaurante"
    assert c["ganador"] in (None, "Mangos Restaurante", "Cala Restaurante")
    demora = c["filas"][0]
    assert demora["aspecto"] == "demora" and demora["foco"] and demora["mejor"] == "otro"
    assert demora["dueno"] == {"balance": -2, "elogios": 0, "quejas": 2}
    assert c["desventajas"] == [{"aspecto": "demora", "nombre": "Demora", "evidencia": "quejas_dueno",
                                 "citas": ["Esperamos casi una hora", "Servicio lento"]}]
    assert d["plan"]["titulo"] == "Qué aprender de Cala Restaurante"


def test_datos_parcial_para_la_web(mangos):
    d = datos_informe(correr(guion(extraccion=lambda aspecto: []), [mangos]))
    assert d["tipo"] == "parcial"
    assert d["restaurantes"][0]["porcentajes"] == mangos.porcentajes
    assert d["mensaje"] == MENSAJE_SIN_HALLAZGOS
    assert "plan" not in d
