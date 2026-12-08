"""Analista de reputación por consola, con la traza de cada paso.

Uso:
    python main.py                                   # demo: conversación con los casos del PLAN
    python main.py "¿Cómo está Mangos Restaurante?"  # una sola consulta
    python main.py --chat                            # conversación libre (salir con Enter vacío)
    python main.py --sin-traza                       # solo las respuestas

Requiere la API de sentimiento del primer parcial (por defecto http://localhost:8000) y la llave
de Anthropic en .env. Cada consulta deja una línea en salidas/ejecuciones.jsonl.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field

from comun import ClienteLLM, Traza, cargar_config
from agente import config
from agente.agente import Analista, RespuestaAgente
from agente.auditoria import Auditoria
from agente.modelos_reputacion import Consulta, Pendiente, Turno
from agente.servicio_sentimiento import ServicioSentimiento

# Una conversación que recorre los casos del PLAN (sección 12)
DEMO = [
    "",                                                         # entrada inválida
    "¿Cómo está mi reputación?",                                # incompleto: pide el nombre
    "Recomiéndame dónde cenar esta noche",                      # fuera de alcance
    "¿Cómo está la reputación de Mangos?",                      # ambiguo: pregunta cuál
    "el segundo",                                               # el código resuelve el pendiente
    "Soy de Mangos Restaurante, compáralo con Cala Restaurante en atención",  # comparación (+ caché)
]


@dataclass
class Conversacion:
    """Lo que en la web guarda el frontend: el historial (con tope) y el pendiente."""

    historial: list[Turno] = field(default_factory=list)
    pendiente: Pendiente | None = None

    def consulta(self, mensaje: str) -> Consulta:
        return Consulta(mensaje=mensaje, historial=self.historial, pendiente=self.pendiente)

    def anotar(self, mensaje: str, respuesta: RespuestaAgente) -> None:
        self.pendiente = respuesta.pendiente
        if mensaje.strip():
            self.historial.append(Turno(rol="dueno", texto=mensaje))
            self.historial.append(Turno(rol="agente", texto=respuesta.markdown))
        self.historial = self.historial[-config.MAX_TURNOS:]


def leer_argumentos() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analista de reputación para dueños de restaurantes.")
    parser.add_argument("pregunta", nargs="?", help="Una consulta suelta (si no, corre la demo).")
    parser.add_argument("--chat", action="store_true", help="Conversación libre por consola.")
    parser.add_argument("--sin-traza", action="store_true", help="Muestra solo las respuestas.")
    return parser.parse_args()


def turno(analista: Analista, conversacion: Conversacion, mensaje: str, consola: Traza) -> None:
    consola.seccion(f"Dueño: {mensaje!r}")
    respuesta = analista.responder(conversacion.consulta(mensaje))
    conversacion.anotar(mensaje, respuesta)

    titulo = respuesta.tipo + (f" · {respuesta.motivo}" if respuesta.motivo else "")
    consola.respuesta(respuesta.markdown, titulo=titulo)
    e = respuesta.ejecucion
    consola.nota(
        "Auditoría:",
        f"{e['id_ejecucion']} · ruta {e['decision'].get('ruta', '—')}"
        f" ({e['decision'].get('origen', '—')}) · {len(e['api'])} llamadas a la API · "
        f"{e['costo']['llamadas_modelo']} al modelo · USD {e['costo']['costo_usd']:.4f} · {e['segundos']} s",
        estilo="magenta",
    )
    if respuesta.pendiente:
        consola.nota("Pendiente guardado:", ", ".join(o.nombre for o in respuesta.pendiente.opciones))


def main() -> None:
    args = leer_argumentos()
    consola = Traza()  # las respuestas siempre se muestran
    traza = Traza(activa=not args.sin_traza)
    cliente = ClienteLLM(cargar_config("."))
    auditoria = Auditoria()

    with ServicioSentimiento() as servicio:
        analista = Analista(cliente, servicio, auditoria=auditoria, traza=traza)
        conversacion = Conversacion()
        consola.titulo("Analista de reputación", "tool use · paralelización · prompt chaining")

        if args.pregunta:
            turno(analista, conversacion, args.pregunta, consola)
        elif args.chat:
            while mensaje := input("\nDueño> ").strip():
                turno(analista, conversacion, mensaje, consola)
        else:
            for mensaje in DEMO:
                turno(analista, conversacion, mensaje, consola)

    consola.uso(cliente.uso)
    consola.nota("Registro:", str(auditoria.ruta))


if __name__ == "__main__":
    main()
