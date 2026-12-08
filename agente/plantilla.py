"""Plantilla: arma el informe para el dueño con los datos ya verificados.

Es código: los porcentajes salen del modelo del primer parcial y las citas y conteos pasaron la
compuerta. El LLM no escribe ningún número del informe; solo aporta el resumen y el plan.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from agente.modelos_reputacion import NOMBRE_ASPECTO, Accion
from agente.servicio_sentimiento import ResenasClasificadas

if TYPE_CHECKING:  # solo para las anotaciones: pasos_reputacion importa este módulo
    from agente.agregador import TablaAspectos
    from agente.cadena import Contexto, ResultadoCadena
    from agente.compuertas import Hallazgo, ResultadoVerificacion
    from agente.pasos_reputacion import EntradaCadena, Priorizacion

MEJOR = {"dueno": "{dueno}", "otro": "{otro}", "parejo": "parejo", "sin_datos": "sin datos"}


@dataclass
class Informe:
    """Lo que entrega la cadena: el markdown para el dueño y los datos para la web y la auditoría."""

    completo: bool
    markdown: str
    avisos: list[str] = field(default_factory=list)
    motivo: str = ""
    cadena: ResultadoCadena | None = None

    def _ctx(self, clave: str) -> Any:
        return self.cadena.contexto.get(clave) if self.cadena else None

    @property
    def verificacion(self) -> ResultadoVerificacion | None:
        return self._ctx("hallazgos")

    @property
    def priorizacion(self) -> Priorizacion | None:
        return self._ctx("priorizar")

    @property
    def plan(self) -> list[Accion]:
        return self._ctx("plan_valido") or []

    @property
    def resumen(self) -> str:
        return self._ctx("resumen") or ""


# ------------------------------------------------------------------ piezas


def _cuenta(n: int, palabra: str) -> str:
    return f"{n} {palabra}{'' if n == 1 else 's'}"


def _pct(valor: float) -> str:
    return f"{valor:.1f} %"


def _sentimiento(datos: ResenasClasificadas) -> str:
    p = datos.porcentajes
    return (
        f"**Sentimiento de {len(datos.clasificadas)} reseñas** (modelo {datos.modelo or 'del primer parcial'}): "
        f"{_pct(p['negativo'])} negativo · {_pct(p['neutro'])} neutro · {_pct(p['positivo'])} positivo"
    )


def _avisos(avisos: list[str]) -> list[str]:
    return [f"> ⚠ {a}" for a in avisos] + ([""] if avisos else [])


def _citas(hallazgo: Hallazgo, cuantas: int = 2) -> str:
    return " · ".join(f"«{m.cita}»" for m in hallazgo.menciones[:cuantas])


def _lista(hallazgos: list[Hallazgo], vacio: str) -> list[str]:
    if not hallazgos:
        return [f"_{vacio}_"]
    return [
        f"{i}. **{NOMBRE_ASPECTO[h.aspecto].capitalize()}** ({_cuenta(h.n, 'reseña')}): {_citas(h)}"
        for i, h in enumerate(hallazgos, start=1)
    ]


def _celda(tabla: TablaAspectos, aspecto: str, campo: str) -> str:
    fila = tabla.filas[aspecto]
    return "sin datos" if fila.sin_datos else str(getattr(fila, campo))


def _tabla_individual(tabla: TablaAspectos, orden: list[str]) -> list[str]:
    lineas = ["| Aspecto | Quejas | Elogios |", "|---|---|---|"]
    lineas += [
        f"| {NOMBRE_ASPECTO[a].capitalize()} | {_celda(tabla, a, 'n_quejas')} | {_celda(tabla, a, 'n_elogios')} |"
        for a in orden
    ]
    return lineas


def titulo_plan(prior: Priorizacion) -> str:
    return {
        "queja": "Plan de mejora",
        "desventaja": f"Qué aprender de {prior.comparacion.otro}" if prior.comparacion else "Plan de mejora",
        "elogio": "Cómo mantener sus fortalezas",
    }.get(prior.tipo_plan, "Plan de mejora")


def evidencia_del_otro(tablas: list[TablaAspectos], aspecto: str) -> tuple[str, list]:
    """Por qué el otro gana un aspecto: lo que le elogian; si no hay elogios, las quejas del dueño."""
    if elogios := tablas[1].filas[aspecto].elogios:
        return "elogios_otro", elogios
    return "quejas_dueno", tablas[0].filas[aspecto].quejas


def _plan(plan: list[Accion], prior: Priorizacion) -> list[str]:
    if not plan:
        return []
    lineas = ["", f"## {titulo_plan(prior)}"]
    for i, a in enumerate(plan, start=1):
        nombre = NOMBRE_ASPECTO.get(a.id_problema, a.id_problema).capitalize()
        lineas += [f"{i}. **{nombre}:** {a.accion}", f"   _Por qué:_ {a.por_que}"]
    return lineas


# ---------------------------------------------------------------- informes


def _individual(ctx: Contexto) -> list[str]:
    entrada: EntradaCadena = ctx["entrada"]
    prior: Priorizacion = ctx["priorizar"]
    tabla = ctx["hallazgos"].tablas[0]
    quejas = ["## Principales quejas", *_lista(prior.quejas, "No hay quejas respaldadas por al menos dos reseñas.")]
    fuertes = ["## Puntos fuertes", *_lista(prior.fortalezas, "No hay fortalezas respaldadas por al menos dos reseñas.")]
    secciones = fuertes + [""] + quejas if prior.foco == "fortalezas" else quejas + [""] + fuertes
    return [
        f"# Reputación de {entrada.dueno.restaurante.nombre}",
        "",
        _sentimiento(entrada.dueno),
        "",
        *_avisos(ctx.get("avisos", [])),
        ctx["resumen"],
        "",
        "## Por aspecto",
        "",
        *_tabla_individual(tabla, prior.orden_aspectos),
        "",
        *secciones,
        *_plan(ctx["plan_valido"], prior),
    ]


def _comparacion(ctx: Contexto) -> list[str]:
    entrada: EntradaCadena = ctx["entrada"]
    prior: Priorizacion = ctx["priorizar"]
    c = prior.comparacion
    dueno, otro = entrada.restaurantes[0], entrada.restaurantes[1]
    tablas = ctx["hallazgos"].tablas
    pd, po = dueno.porcentajes, otro.porcentajes

    def balance(valor: int | None, tabla: TablaAspectos, aspecto: str) -> str:
        if valor is None:
            return "sin datos"
        f = tabla.filas[aspecto]
        return f"{valor:+d} ({_cuenta(f.n_elogios, 'elogio')} / {_cuenta(f.n_quejas, 'queja')})"

    def citas(menciones: list) -> str:
        return " · ".join(f"«{m.cita}»" for m in menciones[:2])

    def por_que_gana_otro(aspecto: str) -> str:
        tipo, menciones = evidencia_del_otro(tablas, aspecto)
        if tipo == "elogios_otro":
            return f"lo que elogian de {c.otro}: {citas(menciones)}"
        return f"sus clientes se quejan: {citas(menciones)}"

    filas = {f.aspecto: f for f in c.filas}
    lineas = [
        f"# {c.dueno} frente a {c.otro}",
        "",
        f"| Reseñas | {c.dueno} | {c.otro} |",
        "|---|---|---|",
        f"| Negativas | {_pct(pd['negativo'])} | {_pct(po['negativo'])} |",
        f"| Neutras | {_pct(pd['neutro'])} | {_pct(po['neutro'])} |",
        f"| Positivas | {_pct(pd['positivo'])} | {_pct(po['positivo'])} |",
        "",
        f"**{c.veredicto}**",
        "",
        *_avisos(ctx.get("avisos", [])),
        ctx["resumen"],
        "",
        "## Por aspecto (balance = elogios − quejas)",
        "",
        f"| Aspecto | {c.dueno} | {c.otro} | Mejor |",
        "|---|---|---|---|",
    ]
    for a in prior.orden_aspectos:
        f = filas[a]
        lineas.append(
            f"| {NOMBRE_ASPECTO[a].capitalize()} | {balance(f.balance_dueno, tablas[0], a)} | "
            f"{balance(f.balance_otro, tablas[1], a)} | {MEJOR[f.mejor].format(dueno=c.dueno, otro=c.otro)} |"
        )
    lineas += ["", f"## Ventajas de {c.dueno}"]
    lineas += [f"- **{NOMBRE_ASPECTO[a].capitalize()}:** {citas(tablas[0].filas[a].elogios)}" for a in c.ventajas] or [
        "_Ningún aspecto con ventaja clara._"
    ]
    lineas += ["", f"## Donde {c.otro} es mejor"]
    lineas += [f"- **{NOMBRE_ASPECTO[a].capitalize()}:** {por_que_gana_otro(a)}" for a in c.desventajas] or ["_Ningún aspecto con desventaja clara._"]
    lineas += ["", f"## Principales quejas de {c.dueno}"]
    lineas += _lista(prior.quejas, "No hay quejas respaldadas por al menos dos reseñas.")
    lineas += _plan(ctx["plan_valido"], prior)
    return lineas


def markdown_completo(ctx: Contexto) -> str:
    """Último paso de la cadena: el informe completo (1 restaurante o comparación)."""
    lineas = _comparacion(ctx) if ctx["entrada"].es_comparacion else _individual(ctx)
    return "\n".join(lineas).strip() + "\n"


def markdown_parcial(entrada: EntradaCadena, avisos: list[str], mensaje: str) -> str:
    """Si la cadena se detuvo: lo que sí es válido (los porcentajes del modelo) y por qué no hay más."""
    lineas = [f"# Reputación de {' y '.join(r.restaurante.nombre for r in entrada.restaurantes)}", ""]
    for datos in entrada.restaurantes:
        if entrada.es_comparacion:
            lineas.append(f"**{datos.restaurante.nombre}**")
        lineas += [_sentimiento(datos), ""]
    lineas += _avisos(avisos)
    lineas.append(mensaje)
    return "\n".join(lineas).strip() + "\n"


def armar_informe(entrada: EntradaCadena, resultado: ResultadoCadena) -> Informe:
    """Informe completo si la cadena terminó; parcial si una compuerta la detuvo."""
    if resultado.completada:
        return Informe(True, resultado.contexto["informe"], resultado.avisos, cadena=resultado)
    verificacion = resultado.contexto.get("hallazgos")
    mensaje = getattr(verificacion, "mensaje", "") or "No se pudo completar el análisis."
    return Informe(
        False,
        markdown_parcial(entrada, resultado.avisos, mensaje),
        resultado.avisos,
        motivo=resultado.motivo_corte,
        cadena=resultado,
    )


# ------------------------------------------------- datos para la web (F9)
#
# Lo mismo que el markdown, pero estructurado: la pestaña «Agente» lo dibuja con colores
# (barras de sentimiento, quejas en rojo, fortalezas en verde, plan en azul). No calcula nada
# nuevo: toma lo que ya dejó la cadena.

CITAS_WEB = 3


def _restaurante_web(datos: ResenasClasificadas) -> dict[str, Any]:
    return {
        "id": datos.restaurante.id,
        "nombre": datos.restaurante.nombre,
        "distrito": datos.restaurante.distrito,
        "resenas": len(datos.clasificadas),
        "modelo": datos.modelo,
        "porcentajes": dict(datos.porcentajes),
    }


def _hallazgo_web(h: Hallazgo) -> dict[str, Any]:
    return {
        "aspecto": h.aspecto,
        "nombre": NOMBRE_ASPECTO[h.aspecto].capitalize(),
        "n": h.n,
        "citas": [m.cita for m in h.menciones[:CITAS_WEB]],
    }


def _aspectos_web(tabla: TablaAspectos, orden: list[str], foco: str) -> list[dict[str, Any]]:
    return [
        {
            "aspecto": a,
            "nombre": NOMBRE_ASPECTO[a].capitalize(),
            "quejas": tabla.filas[a].n_quejas,
            "elogios": tabla.filas[a].n_elogios,
            "sin_datos": tabla.filas[a].sin_datos,
            "foco": a == foco,
        }
        for a in orden
    ]


def _comparacion_web(prior: Priorizacion, tablas: list[TablaAspectos]) -> dict[str, Any]:
    c = prior.comparacion
    assert c is not None
    filas = {f.aspecto: f for f in c.filas}
    desventajas = []
    for a in c.desventajas:
        tipo, menciones = evidencia_del_otro(tablas, a)
        desventajas.append({
            "aspecto": a,
            "nombre": NOMBRE_ASPECTO[a].capitalize(),
            "evidencia": tipo,
            "citas": [m.cita for m in menciones[:CITAS_WEB]],
        })
    return {
        "dueno": c.dueno,
        "otro": c.otro,
        "veredicto": c.veredicto,
        "diferencia": c.diferencia,
        "ganador": None if c.moderada else (c.dueno if c.diferencia > 0 else c.otro),
        "filas": [
            {
                "aspecto": a,
                "nombre": NOMBRE_ASPECTO[a].capitalize(),
                "foco": a == prior.foco,
                "mejor": filas[a].mejor,
                "dueno": {"balance": filas[a].balance_dueno,
                          "elogios": tablas[0].filas[a].n_elogios, "quejas": tablas[0].filas[a].n_quejas},
                "otro": {"balance": filas[a].balance_otro,
                         "elogios": tablas[1].filas[a].n_elogios, "quejas": tablas[1].filas[a].n_quejas},
            }
            for a in prior.orden_aspectos
        ],
        "ventajas": [
            {"aspecto": a, "nombre": NOMBRE_ASPECTO[a].capitalize(),
             "citas": [m.cita for m in tablas[0].filas[a].elogios[:CITAS_WEB]]}
            for a in c.ventajas
        ],
        "desventajas": desventajas,
    }


def datos_informe(informe: Informe) -> dict[str, Any] | None:
    """El informe como datos para la web. None si no hay cadena (no debería pasar)."""
    if informe.cadena is None:
        return None
    ctx = informe.cadena.contexto
    entrada: EntradaCadena = ctx["entrada"]
    base = {
        "restaurantes": [_restaurante_web(d) for d in entrada.restaurantes],
        "foco": entrada.foco,
        "avisos": list(informe.avisos),
    }
    if not informe.completo:
        verificacion = ctx.get("hallazgos")
        mensaje = getattr(verificacion, "mensaje", "") or "No se pudo completar el análisis."
        return {"tipo": "parcial", **base, "mensaje": mensaje}

    prior: Priorizacion = ctx["priorizar"]
    tablas = ctx["hallazgos"].tablas
    return {
        "tipo": "comparacion" if entrada.es_comparacion else "individual",
        **base,
        "resumen": ctx["resumen"],
        "aspectos": _aspectos_web(tablas[0], prior.orden_aspectos, prior.foco),
        "quejas": [_hallazgo_web(h) for h in prior.quejas],
        "fortalezas": [_hallazgo_web(h) for h in prior.fortalezas],
        "plan": {
            "titulo": titulo_plan(prior),
            "acciones": [
                {"aspecto": a.id_problema,
                 "nombre": NOMBRE_ASPECTO.get(a.id_problema, a.id_problema).capitalize(),
                 "accion": a.accion, "por_que": a.por_que}
                for a in ctx["plan_valido"]
            ],
        },
        "comparacion": _comparacion_web(prior, tablas) if entrada.es_comparacion else None,
    }
