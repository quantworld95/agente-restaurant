"""Traza en consola: muestra en colores cada paso de un agente.

No forma parte de ningún patrón; existe para que en clase se vea qué piensa,
qué hace y qué observa el agente en cada momento.
"""

from __future__ import annotations

import json
from typing import Any

from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape
from rich.panel import Panel
from rich.rule import Rule


class Traza:
    """Imprime los eventos de un agente con un formato uniforme."""

    def __init__(self, activa: bool = True) -> None:
        self.activa = activa
        self.consola = Console()

    def _imprimir(self, *args: Any, **kwargs: Any) -> None:
        if self.activa:
            self.consola.print(*args, **kwargs)

    def titulo(self, texto: str, subtitulo: str | None = None) -> None:
        """Encabezado de la ejecución (nombre del patrón y del caso)."""
        self._imprimir(Panel.fit(f"[bold]{escape(texto)}[/bold]", subtitle=subtitulo, border_style="cyan"))

    def seccion(self, texto: str) -> None:
        """Separador para una etapa (por ejemplo, 'Paso 2' o 'Planificador')."""
        self._imprimir(Rule(f"[bold cyan]{escape(texto)}[/bold cyan]", align="left"))

    def entrada(self, texto: str) -> None:
        """Lo que pidió el usuario."""
        self._imprimir(f"[bold white]👤 Usuario:[/bold white] {escape(texto)}")

    def pensamiento(self, texto: str) -> None:
        """Resumen del razonamiento del modelo."""
        if texto:
            self._imprimir(f"[italic magenta]💭 Pensamiento:[/italic magenta] [dim]{escape(texto)}[/dim]")

    def accion(self, nombre: str, entrada: Any = None) -> None:
        """Herramienta (o código) que el modelo decidió ejecutar."""
        detalle = "" if entrada is None else json.dumps(entrada, ensure_ascii=False, default=str)
        self._imprimir(f"[bold yellow]🔧 Acción:[/bold yellow] {escape(nombre)} [dim]{escape(detalle)}[/dim]")

    def observacion(self, texto: str, es_error: bool = False, limite: int = 600) -> None:
        """Resultado que devolvió la herramienta."""
        recorte = escape(texto if len(texto) <= limite else texto[:limite] + " …")
        if es_error:
            self._imprimir(f"[bold red]⚠️  Observación (error):[/bold red] {recorte}")
        else:
            self._imprimir(f"[bold green]👁  Observación:[/bold green] [dim]{recorte}[/dim]")

    def nota(self, etiqueta: str, texto: str = "", estilo: str = "blue") -> None:
        """Mensaje libre con etiqueta (por ejemplo 'Ruta', 'Plan', 'Voto')."""
        self._imprimir(f"[bold {estilo}]{escape(etiqueta)}[/bold {estilo}] {escape(texto)}")

    def codigo(self, codigo: str, lenguaje: str = "python") -> None:
        """Bloque de código con resaltado."""
        from rich.syntax import Syntax

        self._imprimir(Syntax(codigo, lenguaje, theme="monokai", line_numbers=False))

    def respuesta(self, texto: str, titulo: str = "Respuesta final") -> None:
        """Respuesta final del agente (acepta Markdown)."""
        self._imprimir(Panel(Markdown(texto), title=titulo, border_style="green"))

    def uso(self, uso: Any) -> None:
        """Resumen de llamadas, tokens y costo estimado."""
        modelos = ", ".join(f"{m} ×{n}" for m, n in uso.por_modelo.items())
        self._imprimir(
            f"[dim]📊 {uso.llamadas} llamadas al modelo · "
            f"{uso.tokens_entrada:,} tokens de entrada · {uso.tokens_salida:,} de salida · "
            f"≈ ${uso.costo_usd:.4f} USD  ({modelos})[/dim]"
        )
