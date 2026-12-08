"""Guion del modelo para las pruebas del agente completo (F7 y F8): sin red ni tokens.

`guion(decision)` arma un ClienteGuion que contesta según lo que se le pide:
- el decisor (lleva `herramientas`) → `decision` (texto o pedido de herramienta);
- cada extractor (esquema ExtraccionAspecto) → `extraccion(aspecto, mensaje)`;
- el plan (esquema PlanAccion) → una acción sobre la demora;
- el resumen → RESUMEN.
Responde por contenido y no por orden porque los extractores corren en paralelo.
"""

import re

from agente.modelos_reputacion import ExtraccionAspecto, PlanAccion
from comun.pruebas import ClienteGuion, respuesta_herramienta, respuesta_texto

RESUMEN = "Sus clientes valoran la comida, pero les molesta la espera."

# Citas reales de pruebas/datos/restaurantes.json
MENCIONES_MANGOS = {
    "demora": [
        {"resena": 2, "tipo": "queja", "cita": "Esperamos casi una hora"},
        {"resena": 8, "tipo": "queja", "cita": "Servicio lento"},
    ],
    "comida": [
        {"resena": 6, "tipo": "elogio", "cita": "La comida rica"},
        {"resena": 8, "tipo": "elogio", "cita": "la comida rica"},
    ],
}


def menciones(aspecto: str, mensaje: str) -> list[dict]:
    """Lo que «encuentra» cada extractor: solo hay menciones en Mangos Restaurante."""
    return MENCIONES_MANGOS.get(aspecto, []) if "Mangos Restaurante" in mensaje else []


def guion(decision=None, extraccion=menciones, plan=("demora",)) -> ClienteGuion:
    def responder(tipo, mensajes, opciones):
        if opciones.get("herramientas"):
            if isinstance(decision, Exception):
                raise decision
            return decision
        esquema = opciones.get("esquema")
        if esquema is ExtraccionAspecto:
            aspecto = re.search(r"Tu único aspecto es (\w+)", opciones["sistema"]).group(1)
            return {"menciones": extraccion(aspecto, mensajes)}
        if esquema is PlanAccion:
            return {"acciones": [
                {"id_problema": i, "accion": f"Acción sobre {i}.", "por_que": "Lo dicen las reseñas."}
                for i in plan
            ]}
        return respuesta_texto(RESUMEN)

    return ClienteGuion(responder=responder)


def pide(*restaurantes: str, **extra) -> object:
    """El decisor pide la herramienta con estos restaurantes (y foco o dueño, si se dan)."""
    return respuesta_herramienta("analizar_reputacion", {"restaurantes": list(restaurantes), **extra})


def llamadas_por_tipo(cliente: ClienteGuion) -> dict[str, int]:
    """Cuántas llamadas hubo de cada clase: decisor, extractores, plan y resumen."""
    cuenta = {"decisor": 0, "extractores": 0, "plan": 0, "resumen": 0}
    for ll in cliente.llamadas:
        if ll.get("herramientas"):
            cuenta["decisor"] += 1
        elif ll.get("esquema") is ExtraccionAspecto:
            cuenta["extractores"] += 1
        elif ll.get("esquema") is PlanAccion:
            cuenta["plan"] += 1
        else:
            cuenta["resumen"] += 1
    return cuenta
