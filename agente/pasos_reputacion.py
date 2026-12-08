"""Los pasos de la cadena del Analista de reputación y cómo se arma.

    ① extraer ········ Haiku ×6/12 en paralelo + agregador     (paralelización, F4)
    ◆ hallazgos ······ compuerta: citas literales, recuento, mínimo de reseñas (F5)
    ② priorizar ······ código: ordenar (1 restaurante) o comparar (2) + foco
    ③ plan ··········· Sonnet: hasta 3 acciones, cada una ligada a un problema verificado
    ◆ plan_valido ···· compuerta: quita acciones cuyo problema no existe
    ④ resumen ········ Haiku: 2–3 frases SIN números (no se le dan: no puede equivocarse con ellos)
    ⑤ informe ········ código: plantilla con los datos verificados (plantilla.py)

Lo que se puede contar, ordenar o comparar lo hace el código. El LLM solo hace lo que el código no
puede: entender las reseñas, proponer acciones y redactar.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from comun import Traza, texto_de
from agente import config, plantilla
from agente.agregador import TablaAspectos, armar_tablas
from agente.cadena import Cadena, Compuerta, Contexto, Eslabon, Veredicto
from agente.compuertas import Hallazgo, ResultadoVerificacion, verificar_hallazgos
from agente.extractores import CacheExtraccion, PanelExtractores, ResultadoExtractor, ResultadoPanel
from agente.modelos_reputacion import ASPECTOS, NOMBRE_ASPECTO, Accion, Aspecto, Foco, PlanAccion
from agente.servicio_sentimiento import ResenasClasificadas, normalizar_nombre

TOP = 3  # cuántas quejas, fortalezas y problemas se destacan


# =============================================================== estructuras


@dataclass
class EntradaCadena:
    """Lo que recibe la cadena: los restaurantes ya clasificados (el del dueño primero)."""

    restaurantes: list[ResenasClasificadas]
    foco: Foco = "general"
    mensaje: str = ""  # la pregunta del dueño: el resumen le responde

    @property
    def dueno(self) -> ResenasClasificadas:
        return self.restaurantes[0]

    @property
    def es_comparacion(self) -> bool:
        return len(self.restaurantes) > 1


@dataclass
class Extraccion:
    panel: ResultadoPanel           # solo lo que se extrajo en esta ejecución
    tablas: list[TablaAspectos]
    desde_cache: list[str] = field(default_factory=list)  # restaurantes que no se volvieron a extraer

    def __str__(self) -> str:  # lo que muestra la traza
        lineas = [
            f"{t.nombre}: " + ", ".join(
                f"{NOMBRE_ASPECTO[a]} {f.n_quejas}q/{f.n_elogios}e" for a, f in t.filas.items()
            )
            for t in self.tablas
        ]
        p = self.panel
        lineas.append(
            f"{len(p.resultados)} extractores en {p.segundos:.1f} s (en serie serían {p.suma_individual:.1f} s)"
            + (f" · {len(p.fallidos)} fallidos" if p.fallidos else "")
            + (f" · desde caché: {', '.join(self.desde_cache)}" if self.desde_cache else "")
        )
        return "\n".join(lineas)


@dataclass(frozen=True)
class Problema:
    """Lo que el plan debe atacar. `id` es lo que Sonnet devuelve en `id_problema`."""

    id: str
    aspecto: Aspecto
    tipo: Literal["queja", "desventaja", "elogio"]
    detalle: str  # descripción con conteos y citas, solo para el prompt del plan


Mejor = Literal["dueno", "otro", "parejo", "sin_datos"]


@dataclass(frozen=True)
class FilaComparacion:
    aspecto: Aspecto
    balance_dueno: int | None  # elogios − quejas (verificados)
    balance_otro: int | None
    mejor: Mejor


@dataclass
class Comparacion:
    dueno: str
    otro: str
    filas: list[FilaComparacion]
    positivo_dueno: float
    positivo_otro: float

    @property
    def ventajas(self) -> list[Aspecto]:
        return [f.aspecto for f in self.filas if f.mejor == "dueno"]

    @property
    def desventajas(self) -> list[Aspecto]:
        return [f.aspecto for f in self.filas if f.mejor == "otro"]

    @property
    def diferencia(self) -> float:
        """Puntos de % positivo del dueño menos los del otro."""
        return round(self.positivo_dueno - self.positivo_otro, 1)

    @property
    def moderada(self) -> bool:
        return abs(self.diferencia) < config.UMBRAL_DIFERENCIA

    @property
    def veredicto(self) -> str:
        if self.moderada:
            return (
                f"Diferencia moderada: {abs(self.diferencia):.1f} puntos de reseñas positivas "
                "entre ambos; ninguno destaca claramente en la opinión general."
            )
        mejor = self.dueno if self.diferencia > 0 else self.otro
        return f"{mejor} tiene mejor reputación general: {abs(self.diferencia):.1f} puntos más de reseñas positivas."


@dataclass
class Priorizacion:
    foco: Foco
    quejas: list[Hallazgo]          # del dueño, de más a menos reseñas (foco primero)
    fortalezas: list[Hallazgo]
    problemas: list[Problema]       # lo que va al plan, con su id
    orden_aspectos: list[Aspecto]   # orden de la tabla (foco primero)
    comparacion: Comparacion | None = None

    @property
    def tipo_plan(self) -> Literal["queja", "desventaja", "elogio", "ninguno"]:
        return self.problemas[0].tipo if self.problemas else "ninguno"

    def __str__(self) -> str:  # lo que muestra la traza
        def lista(hallazgos: list[Hallazgo]) -> str:
            return ", ".join(f"{NOMBRE_ASPECTO[h.aspecto]} ({h.n})" for h in hallazgos) or "—"

        texto = f"quejas: {lista(self.quejas)} · fortalezas: {lista(self.fortalezas)}"
        if c := self.comparacion:
            texto += f" · mejor {c.otro} en: {', '.join(NOMBRE_ASPECTO[a] for a in c.desventajas) or '—'}"
        return texto + f" · el plan ataca ({self.tipo_plan}): {', '.join(p.id for p in self.problemas) or '—'}"


# ============================================================ ② priorizar


def _ordenar(hallazgos: list[Hallazgo], foco: Foco) -> list[Hallazgo]:
    """Más reseñas primero; el aspecto del foco, antes que todos; empates en el orden de ASPECTOS."""
    return sorted(hallazgos, key=lambda h: (h.aspecto != foco, -h.n, ASPECTOS.index(h.aspecto)))


def _citas(menciones: Any, cuantas: int = 2) -> str:
    return ", ".join(f"«{m.cita}»" for m in list(menciones)[:cuantas])


def comparar(tablas: list[TablaAspectos], foco: Foco) -> Comparacion:
    """Quién está mejor en cada aspecto. Hay ventaja si el balance difiere en MIN_MENCIONES o más."""
    dueno, otro = tablas[0], tablas[1]
    orden = _orden_aspectos(foco)
    filas = []
    for a in orden:
        fd, fo = dueno.filas[a], otro.filas[a]
        if fd.sin_datos or fo.sin_datos:
            filas.append(FilaComparacion(a, None, None, "sin_datos"))
            continue
        bd, bo = fd.n_elogios - fd.n_quejas, fo.n_elogios - fo.n_quejas
        mejor: Mejor = (
            "dueno" if bd - bo >= config.MIN_MENCIONES
            else "otro" if bo - bd >= config.MIN_MENCIONES
            else "parejo"
        )
        filas.append(FilaComparacion(a, bd, bo, mejor))
    return Comparacion(
        dueno=dueno.nombre,
        otro=otro.nombre,
        filas=filas,
        positivo_dueno=dueno.datos.porcentajes["positivo"],
        positivo_otro=otro.datos.porcentajes["positivo"],
    )


def _orden_aspectos(foco: Foco) -> list[Aspecto]:
    return [foco, *(a for a in ASPECTOS if a != foco)] if foco in ASPECTOS else list(ASPECTOS)


def _problemas(
    quejas: list[Hallazgo],
    fortalezas: list[Hallazgo],
    comparacion: Comparacion | None,
    tablas: list[TablaAspectos],
) -> list[Problema]:
    """Qué atacará el plan: desventajas frente al otro; si no hay, quejas; si no, fortalezas."""
    if comparacion and comparacion.desventajas:
        dueno, otro = tablas[0], tablas[1]
        filas = {f.aspecto: f for f in comparacion.filas}
        problemas = []
        for a in comparacion.desventajas[:TOP]:
            nombre = NOMBRE_ASPECTO[a]
            detalle = (
                f"{nombre}: {otro.nombre} tiene mejor balance de elogios menos quejas "
                f"({filas[a].balance_otro:+d}) que {dueno.nombre} ({filas[a].balance_dueno:+d})."
            )
            if otro.filas[a].elogios:
                detalle += f" Lo que elogian de {otro.nombre}: {_citas(otro.filas[a].elogios)}."
            if dueno.filas[a].quejas:
                detalle += f" Quejas de {dueno.nombre}: {_citas(dueno.filas[a].quejas)}."
            problemas.append(Problema(a, a, "desventaja", detalle))
        return problemas

    if quejas:
        return [
            Problema(
                h.aspecto, h.aspecto, "queja",
                f"{NOMBRE_ASPECTO[h.aspecto]}: {h.n} reseñas se quejan. Citas: {_citas(h.menciones, 3)}.",
            )
            for h in quejas
        ]
    return [
        Problema(
            h.aspecto, h.aspecto, "elogio",
            f"{NOMBRE_ASPECTO[h.aspecto]}: {h.n} reseñas lo elogian. Citas: {_citas(h.menciones, 3)}.",
        )
        for h in fortalezas
    ]


def priorizar(entrada: EntradaCadena, verificacion: ResultadoVerificacion) -> Priorizacion:
    """Ordena (1 restaurante) o compara (2) y aplica el foco. Solo código."""
    id_dueno = entrada.dueno.restaurante.id
    propios = [h for h in verificacion.hallazgos if h.id_restaurante == id_dueno]
    quejas = _ordenar([h for h in propios if h.tipo == "queja"], entrada.foco)[:TOP]
    fortalezas = _ordenar([h for h in propios if h.tipo == "elogio"], entrada.foco)[:TOP]
    comparacion = comparar(verificacion.tablas, entrada.foco) if entrada.es_comparacion else None
    return Priorizacion(
        foco=entrada.foco,
        quejas=quejas,
        fortalezas=fortalezas,
        problemas=_problemas(quejas, fortalezas, comparacion, verificacion.tablas),
        orden_aspectos=_orden_aspectos(entrada.foco),
        comparacion=comparacion,
    )


# ============================================================ ③ plan (Sonnet)

PROMPT_PLAN = """\
Eres consultor de restaurantes. Recibes los PROBLEMAS verificados en las reseñas de los clientes \
(cada uno con su id) y las fortalezas del restaurante. Propón hasta 3 acciones concretas para el \
dueño, como máximo una por problema, de la más a la menos importante.

- id_problema: copia EXACTAMENTE el id del problema que ataca la acción (uno de la lista).
- accion: qué hacer, concreto y realista (personal, procesos, carta, precios, capacitación, local), \
en una o dos frases.
- por_que: por qué esa acción resuelve ese problema, basándote en lo que dicen las reseñas.

No propongas acciones para problemas que no estén en la lista. No pongas en riesgo las fortalezas. \
Si hay menos de 3 problemas, propón solo una acción por problema. Escribe en español."""

OBJETIVO_PLAN = {
    "queja": "corregir las quejas de los clientes",
    "desventaja": "aprender de la competencia ({otro}) en los aspectos donde los clientes la prefieren",
    "elogio": "mantener y aprovechar las fortalezas (no hay quejas respaldadas por varias reseñas)",
}


def mensaje_plan(entrada: EntradaCadena, prior: Priorizacion) -> str:
    otro = prior.comparacion.otro if prior.comparacion else ""
    lineas = [
        f"Restaurante del dueño: {entrada.dueno.restaurante.nombre}",
        f"Objetivo del plan: {OBJETIVO_PLAN[prior.tipo_plan].format(otro=otro)}",
    ]
    if prior.foco != "general":
        lineas.append(f"Foco de la pregunta del dueño: {NOMBRE_ASPECTO.get(prior.foco, prior.foco)} (priorízalo)")
    lineas.append("Problemas:")
    lineas += [f"- id: {p.id} — {p.detalle}" for p in prior.problemas]
    if prior.fortalezas:
        lineas.append("Fortalezas: " + ", ".join(NOMBRE_ASPECTO[h.aspecto] for h in prior.fortalezas))
    return "\n".join(lineas)


async def proponer_plan(cliente: Any, entrada: EntradaCadena, prior: Priorizacion) -> PlanAccion | None:
    if not prior.problemas:
        return None
    return await cliente.aestructurado(
        PlanAccion,
        mensaje_plan(entrada, prior),
        sistema=PROMPT_PLAN,
        modelo=cliente.config.modelo,
        esfuerzo="low",
        max_tokens=8000,
    )


def verificar_plan(plan: PlanAccion | None, prior: Priorizacion) -> Veredicto:
    """Compuerta: cada acción debe atacar un problema que existe. Nunca detiene: sin plan, el
    diagnóstico sigue siendo válido. Tolera mayúsculas y tildes en el id ("Atención" = atencion)."""
    if plan is None:
        return Veredicto(continuar=True, datos=[])
    ids = {normalizar_nombre(p.id): p.id for p in prior.problemas}
    validas: list[Accion] = []
    for accion in plan.acciones:
        id_real = ids.get(normalizar_nombre(accion.id_problema))
        if id_real and id_real not in {a.id_problema for a in validas}:
            validas.append(accion.model_copy(update={"id_problema": id_real}))
    avisos = []
    quitadas = len(plan.acciones) - len(validas)
    if not validas:
        avisos.append("El plan de mejora no se incluye: ninguna acción correspondía a un problema verificado.")
    elif quitadas:
        avisos.append(
            f"Se quitó{'ron' if quitadas > 1 else ''} {quitadas} acción{'es' if quitadas > 1 else ''} "
            "del plan que no correspondía a un problema verificado."
        )
    return Veredicto(continuar=True, avisos=avisos, datos=validas)


# ========================================================= ④ resumen (Haiku)

PROMPT_RESUMEN = """\
Escribe para el dueño de un restaurante un resumen de 2 o 3 frases sobre cómo lo ven sus clientes, \
respondiendo a lo que preguntó. Tono profesional y cercano; trátalo de usted. En español.
NO escribas porcentajes, cantidades, números ni citas: esos datos se muestran aparte.
Usa solo la información que se te da; no menciones aspectos que no estén en ella. Sin saludo, \
títulos ni viñetas: empieza directamente por la respuesta."""


def etiqueta_general(datos: ResenasClasificadas) -> str:
    """Opinión general en palabras (sin números), calculada en código."""
    p = datos.porcentajes
    if p["positivo"] >= 60:
        return "mayoría positiva"
    if p["negativo"] >= 40:
        return "mayoría negativa"
    return "opiniones divididas"


def _nombres(hallazgos: list[Hallazgo]) -> str:
    return ", ".join(NOMBRE_ASPECTO[h.aspecto] for h in hallazgos) or "ninguno destacado"


def mensaje_resumen(entrada: EntradaCadena, prior: Priorizacion) -> str:
    """Todo en palabras: el resumen no recibe ningún número, así no puede equivocarse con ellos."""
    dueno = entrada.dueno
    lineas = [
        f"Pregunta del dueño: «{entrada.mensaje}»" if entrada.mensaje else "Pregunta del dueño: (general)",
        f"Restaurante: {dueno.restaurante.nombre}. Opinión general de sus clientes: {etiqueta_general(dueno)}.",
        f"Lo que más elogian: {_nombres(prior.fortalezas)}.",
        f"De lo que más se quejan: {_nombres(prior.quejas)}.",
    ]
    if prior.foco != "general":
        lineas.append(f"Le interesa especialmente: {NOMBRE_ASPECTO.get(prior.foco, prior.foco)}.")
    if c := prior.comparacion:
        otro = entrada.restaurantes[1]
        general = (
            "la diferencia en la opinión general es moderada"
            if c.moderada
            else f"{c.dueno if c.diferencia > 0 else c.otro} tiene mejor opinión general"
        )
        lineas += [
            f"Se compara con {c.otro} (opinión general: {etiqueta_general(otro)}); {general}.",
            f"{c.dueno} es mejor en: {', '.join(NOMBRE_ASPECTO[a] for a in c.ventajas) or 'ningún aspecto'}.",
            f"{c.otro} es mejor en: {', '.join(NOMBRE_ASPECTO[a] for a in c.desventajas) or 'ningún aspecto'}.",
        ]
    return "\n".join(lineas)


async def redactar_resumen(cliente: Any, entrada: EntradaCadena, prior: Priorizacion) -> str:
    respuesta = await cliente.acompletar(
        mensaje_resumen(entrada, prior),
        sistema=PROMPT_RESUMEN,
        modelo=cliente.config.modelo_rapido,
        esfuerzo="low",
        max_tokens=3000,
    )
    return texto_de(respuesta)


# ================================================================ la cadena


async def extraer(
    panel: PanelExtractores, restaurantes: list[ResenasClasificadas], cache: CacheExtraccion | None = None
) -> Extraccion:
    """Paso 1: los extractores en paralelo, salvo para los restaurantes que ya están en la caché."""
    previos: list[ResultadoExtractor] = []
    desde_cache: list[str] = []
    faltan: list[ResenasClasificadas] = []
    for datos in restaurantes:
        if cache is not None and (guardados := cache.obtener(datos)) is not None:
            previos += guardados
            desde_cache.append(datos.restaurante.nombre)
        else:
            faltan.append(datos)

    resultado = await panel.extraer(faltan) if faltan else ResultadoPanel([], 0.0, en_serie=False)
    if cache is not None:
        for datos in faltan:
            cache.guardar(datos, resultado.resultados)
    tablas = armar_tablas(restaurantes, previos + resultado.resultados)
    return Extraccion(resultado, tablas, desde_cache)


def construir_cadena(cliente: Any, traza: Traza | None = None, cache: CacheExtraccion | None = None) -> Cadena:
    """Arma la cadena del Analista. Los nombres de los pasos son las claves del contexto."""
    panel = PanelExtractores(cliente)
    rapido, cerebro = cliente.config.modelo_rapido, cliente.config.modelo

    def hallazgos(ctx: Contexto) -> Veredicto:
        v = verificar_hallazgos(ctx["extraer"].tablas, ctx["entrada"].foco)
        return Veredicto(v.continuar, v.avisos, v.motivo, datos=v)

    return Cadena(
        [
            Eslabon("extraer", lambda ctx: extraer(panel, ctx["entrada"].restaurantes, cache),
                    modelo=f"{rapido} ×6 por restaurante"),
            Compuerta("hallazgos", hallazgos),
            Eslabon("priorizar", lambda ctx: priorizar(ctx["entrada"], ctx["hallazgos"])),
            Eslabon("plan", lambda ctx: proponer_plan(cliente, ctx["entrada"], ctx["priorizar"]), modelo=cerebro),
            Compuerta("plan_valido", lambda ctx: verificar_plan(ctx["plan"], ctx["priorizar"])),
            Eslabon("resumen", lambda ctx: redactar_resumen(cliente, ctx["entrada"], ctx["priorizar"]), modelo=rapido),
            Eslabon("informe", plantilla.markdown_completo),
        ],
        traza,
    )


async def ejecutar_cadena(
    cliente: Any,
    entrada: EntradaCadena,
    traza: Traza | None = None,
    cache: CacheExtraccion | None = None,
) -> plantilla.Informe:
    """Corre la cadena y devuelve el informe: completo, o parcial si una compuerta la detuvo."""
    resultado = await construir_cadena(cliente, traza, cache).ejecutar(entrada)
    return plantilla.armar_informe(entrada, resultado)
