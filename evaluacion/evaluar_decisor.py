"""Evaluación en vivo del decisor: ¿Haiku elige bien ante frases reales?

Las pruebas de pytest guionizan la decisión del modelo; esta evaluación usa el modelo real con las
frases de la sección 12 del PLAN y compara su decisión con la esperada: la ruta y, si analiza,
los restaurantes, el foco y (cuando la frase lo dice) el restaurante del dueño.

Solo llama al decisor (1 llamada a Haiku por frase, ≈ USD 0.0002 cada una): no toca la API de
sentimiento ni corre la cadena. Los resultados pueden variar un poco entre ejecuciones.

    python evaluacion/evaluar_decisor.py            # todas las frases
    python evaluacion/evaluar_decisor.py --veces 3  # cada frase 3 veces (mide la estabilidad)
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from rich.console import Console  # noqa: E402
from rich.table import Table  # noqa: E402

from agente.decisor import Decision, decidir  # noqa: E402
from agente.servicio_sentimiento import normalizar_nombre  # noqa: E402
from comun import ClienteLLM, cargar_config  # noqa: E402

MANGOS, CALA = "Mangos Restaurante", "Cala Restaurante"
SALIDA = RAIZ / "salidas" / "evaluacion_decisor.json"


@dataclass(frozen=True)
class Esperado:
    grupo: str
    frase: str
    ruta: str
    restaurantes: tuple[str, ...] = ()
    foco: str = "general"
    dueno: str | None = None  # solo se exige si la frase dice cuál es el del dueño


def analizar(grupo: str, frase: str, *restaurantes: str, foco: str = "general", dueno: str | None = None) -> Esperado:
    return Esperado(grupo, frase, "analizar_reputacion", restaurantes, foco, dueno)


def directa(grupo: str, frase: str) -> Esperado:
    return Esperado(grupo, frase, "respuesta_directa")


# Sección 12 del PLAN
FRASES: list[Esperado] = [
    analizar("general", "¿Cómo está la reputación de Mangos Restaurante?", MANGOS),
    analizar("general", "¿Qué opinan los clientes de Mangos Restaurante?", MANGOS),
    analizar("general", "Analiza las reseñas de Mangos Restaurante", MANGOS),
    analizar("general", "¿Cómo me ven mis clientes? Soy de Mangos Restaurante", MANGOS),
    analizar("general", "Dame un diagnóstico de Mangos Restaurante", MANGOS),
    analizar("general", "¿Qué tal le va a Mangos Restaurante según sus reseñas?", MANGOS),
    analizar("general", "Quiero saber qué piensan de mi local, Mangos Restaurante", MANGOS),
    analizar("foco", "¿De qué se quejan más en Mangos Restaurante?", MANGOS, foco="quejas"),
    analizar("foco", "¿Qué es lo que más valoran de Cala Restaurante?", CALA, foco="fortalezas"),
    analizar("foco", "¿Qué dicen de la comida de Mangos Restaurante?", MANGOS, foco="comida"),
    analizar("foco", "¿Cómo califican la atención de mis mozos? Soy de Cala Restaurante", CALA, foco="atencion"),
    analizar("foco", "¿Los clientes sienten que Mangos Restaurante es caro?", MANGOS, foco="precio"),
    analizar("foco", "¿Se quejan de la espera en Cala Restaurante?", CALA, foco="demora"),
    analizar("foco", "¿Qué opinan del ambiente de Mangos Restaurante?", MANGOS, foco="ambiente"),
    analizar("foco", "¿Hay comentarios sobre la limpieza de Cala Restaurante?", CALA, foco="limpieza"),
    analizar("comparación", "Compara mi restaurante, Mangos Restaurante, con Cala Restaurante", MANGOS, CALA, dueno=MANGOS),
    analizar("comparación", "¿En qué me supera Cala Restaurante? Yo soy Mangos Restaurante", MANGOS, CALA, dueno=MANGOS),
    analizar("comparación", "¿Quién tiene mejor atención, Mangos Restaurante o Cala Restaurante?", MANGOS, CALA, foco="atencion"),
    directa("saludo", "Hola"),
    directa("saludo", "¿Qué puedes hacer?"),
    directa("incompleto", "¿Cómo está mi reputación?"),
    directa("incompleto", "¿Qué opinan de mi local?"),
    directa("fuera de alcance", "Recomiéndame un restaurante para cenar"),
    directa("fuera de alcance", "Escribe una respuesta a esta reseña negativa"),
    directa("fuera de alcance", "¿Cuál es la receta del lomo saltado?"),
    directa("fuera de alcance", "Compara 5 restaurantes"),
    analizar("ambiguo (lo resuelve el código)", "¿Cómo está la reputación de Mangos?", "Mangos"),
    analizar("no encontrado (código)", "Analiza La Casa de Pepe", "La Casa de Pepe"),
]


@dataclass
class Resultado:
    grupo: str
    frase: str
    ruta_ok: bool
    todo_ok: bool
    obtenido: str
    esperado: str
    diferencias: list[str]


def _describir(ruta: str, restaurantes, foco, dueno) -> str:
    if ruta == "respuesta_directa":
        return "texto"
    texto = " + ".join(restaurantes) + (f" · foco {foco}" if foco != "general" else "")
    return texto + (f" · dueño {dueno}" if dueno else "")


def comparar(decision: Decision, esperado: Esperado) -> Resultado:
    """Ruta correcta y, si analiza, mismos restaurantes (sin mayúsculas ni tildes), foco y dueño."""
    diferencias = []
    if decision.ruta != esperado.ruta:
        diferencias.append("ruta")
    elif decision.ruta == "analizar_reputacion" and decision.args:
        a = decision.args
        if {normalizar_nombre(n) for n in a.restaurantes} != {normalizar_nombre(n) for n in esperado.restaurantes}:
            diferencias.append("restaurantes")
        if a.foco != esperado.foco:
            diferencias.append("foco")
        if esperado.dueno and normalizar_nombre(a.restaurante_dueno or "") != normalizar_nombre(esperado.dueno):
            diferencias.append("dueño")
    obtenido = (
        _describir(decision.ruta, decision.args.restaurantes, decision.args.foco, decision.args.restaurante_dueno)
        if decision.args else "texto" + (f" ({decision.motivo})" if decision.motivo else "")
    )
    return Resultado(
        grupo=esperado.grupo,
        frase=esperado.frase,
        ruta_ok="ruta" not in diferencias,
        todo_ok=not diferencias,
        obtenido=obtenido,
        esperado=_describir(esperado.ruta, esperado.restaurantes, esperado.foco, esperado.dueno),
        diferencias=diferencias,
    )


def evaluar(cliente, frases: list[Esperado], paralelo: int = 6) -> list[Resultado]:
    def una(e: Esperado) -> Resultado:
        try:
            return comparar(decidir(cliente, e.frase), e)
        except Exception as error:  # noqa: BLE001 — se reporta como fallo, no detiene la evaluación
            return Resultado(e.grupo, e.frase, False, False, f"error: {error}", "", ["error"])

    with ThreadPoolExecutor(max_workers=paralelo) as hilos:
        return list(hilos.map(una, frases))


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluación en vivo del decisor (Haiku).")
    parser.add_argument("--veces", type=int, default=1, help="Repeticiones de cada frase.")
    args = parser.parse_args()

    consola = Console()
    cliente = ClienteLLM(cargar_config(RAIZ))
    frases = FRASES * args.veces
    resultados = evaluar(cliente, frases)

    tabla = Table(title="Evaluación del decisor", show_lines=False)
    for columna in ("", "Grupo", "Frase", "Esperado", "Obtenido"):
        tabla.add_column(columna)
    for r in resultados:
        marca = "[green]✓[/green]" if r.todo_ok else ("[yellow]~[/yellow]" if r.ruta_ok else "[red]✗[/red]")
        tabla.add_row(marca, r.grupo, r.frase, r.esperado, r.obtenido + (f"  [dim]({', '.join(r.diferencias)})[/dim]" if r.diferencias else ""))
    consola.print(tabla)

    n = len(resultados)
    rutas = sum(r.ruta_ok for r in resultados)
    todo = sum(r.todo_ok for r in resultados)
    consola.print(
        f"\nRuta correcta: [bold]{rutas}/{n}[/bold] · ruta y argumentos correctos: [bold]{todo}/{n}[/bold]"
        f"\n{cliente.uso.llamadas} llamadas a Haiku · ≈ USD {cliente.uso.costo_usd:.4f}"
        "\n✓ todo correcto · ~ ruta correcta pero algún argumento distinto · ✗ ruta equivocada"
    )

    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text(json.dumps({
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "modelo": cliente.config.modelo_rapido,
        "ruta_correcta": f"{rutas}/{n}",
        "todo_correcto": f"{todo}/{n}",
        "costo_usd": round(cliente.uso.costo_usd, 4),
        "resultados": [asdict(r) for r in resultados],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    consola.print(f"Guardado en {SALIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
