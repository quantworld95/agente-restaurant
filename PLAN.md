# Analista de reputación — plan y diseño

> Documento de planificación del proyecto final: un agente de IA sobre la app de análisis de
> sentimiento del primer parcial. **Aún no hay código.** Aquí está lo acordado para implementarlo.
>
> Criterio de diseño: usar los patrones **solo donde se justifican**, sin forzarlos ni crear
> redundancia. Lo que se puede contar, ordenar o comparar lo hace el **código**. El LLM hace solo
> lo que el código no puede: decidir qué hacer con la consulta, entender el texto de las reseñas,
> proponer acciones y redactar.

---

## 1. Caso de uso

**Nombre del agente:** Analista de reputación.

**Usuario:** el **dueño** de un restaurante, no el cliente.

**Tarea:** saber cómo lo ven sus clientes y qué mejorar, y opcionalmente compararse con un
competidor:
- "¿Cómo está la reputación de Mangos Restaurante?" → análisis de **1** restaurante.
- "Compara Mangos Restaurante con Cala Restaurante" → comparación de **2** restaurantes.

**Entrada:** una pregunta en lenguaje natural que nombra uno o dos restaurantes del catálogo. Puede
traer un **foco** opcional: quejas, fortalezas o un aspecto (comida, atención, precio, demora,
ambiente, limpieza).

**Resultado verificable con 1 restaurante:**

| Parte | Contenido | Quién lo produce | Cómo se verifica |
|---|---|---|---|
| Sentimiento general | % negativo, neutro y positivo de las reseñas | Modelo del 1er parcial (`/predict/batch`) + código | Lo escribe la plantilla de código; el LLM no lo transcribe |
| Tabla por aspecto | Quejas y elogios por aspecto | Extractores (Haiku) + conteo en código | Compuerta: reseña válida, cita literal, el conteo lo hace el código |
| Principales quejas | Top 3 con conteo y cita textual | Código (ordena la tabla) | Mínimo 2 menciones; cita verificada |
| Puntos fuertes | Aspectos más elogiados, con conteo y cita | Código (ordena la tabla) | Igual que las quejas |
| Resumen | 2–3 frases para el dueño, sin números | Haiku | No contiene datos que verificar |
| Plan de mejora | 3 acciones, cada una ligada a una queja | Sonnet (salida estructurada) | Cada acción referencia un problema que existe |

**Resultado verificable con 2 restaurantes (comparación):**
- Porcentajes lado a lado.
- Tabla por aspecto A vs. B, con quién está mejor (balance elogios − quejas, calculado en código).
- Ventajas y desventajas del restaurante del dueño, con citas.
- Resumen y 2–3 acciones de "qué aprender de la competencia".

Si los porcentajes positivos difieren en menos de 10 puntos, el código indica **"diferencia
moderada"** en lugar de declarar un ganador.

Los **hechos** (porcentajes, conteos, citas) no dependen de cómo se formule la pregunta. El **foco**
solo cambia qué se destaca. Las preguntas equivalentes producen los mismos datos; solo varía la
redacción del resumen.

---

## 2. Requisitos del enunciado y cómo se cubren

| Requisito | Cómo se cubre |
|---|---|
| Caso de uso con tarea, entrada y resultado verificable | Sección 1 |
| Acceso desde la app web | Pestaña "Agente" en el frontend React de `sentimientoAnalisisv6` |
| Servicio de predicción como herramienta, usado en el flujo principal | La herramienta `analizar_reputacion` clasifica en vivo con `POST /predict/batch`. Sus resultados alimentan los porcentajes y los extractores |
| El LLM decide si pide información, ejecuta o responde | Fase 1 (Tool use): el modelo pide `analizar_reputacion` (ejecutar) o responde con texto (pedir el restaurante, saludar o explicar que algo está fuera de alcance) |
| Validar entradas y limitar llamadas | `validacion.py` (código) + topes en `config.py` (1 llamada de decisión, máximo de llamadas al LLM, timeout, longitud) |
| Registrar ruta, herramientas, resultados y errores | Auditoría en `salidas/ejecuciones.jsonl`. La "ruta" es `analizar_reputacion` o `respuesta_directa`, más el motivo cuando lo decide el código |
| Al menos 2 patrones agénticos | Tool use, Prompt chaining y Paralelización (sección 3) |
| Al menos 5 casos de prueba reproducibles | Sección 12 (pytest sin red + corridas reales) |
| Repo, informe corto y defensa | Secciones 13–15 |

Defensa: **hasta 4 minutos**. El PDF dice 2, pero el docente indicó 4.

---

## 3. Patrones

### Usados

| Patrón | Dónde actúa | Por qué se justifica |
|---|---|---|
| **Tool use** | Fase 1 | El modelo interpreta la consulta y **decide si usa la herramienta** `analizar_reputacion` (1 o 2 restaurantes, con foco) o responde directamente con texto. Igual que el ejemplo 01 del curso: pedir herramienta (`tool_use`) o responder (`end_turn`). El código ejecuta la herramienta. |
| **Prompt chaining** | Fase 2 | La tarea tiene pasos fijos (extraer → verificar → plan → resumen) y conviene verificar en código entre ellos. |
| **Paralelización** (seccionamiento) | Paso 1 de la cadena | Un extractor por aspecto (6), independientes entre sí. Con 2 restaurantes son 12 a la vez. Se mide paralelo vs. serie. |

Un patrón puede vivir **dentro** de otro: la paralelización es un paso de la cadena, y la cadena
arranca cuando la fase 1 elige analizar. Son piezas que se combinan, no alternativas excluyentes
(diagrama `10-sistema-combinado` del curso).

### Por qué la fase 1 no tiene bucle

En el ejemplo 01 del curso, el bucle existe porque el modelo necesita **ver resultados** de una
herramienta para decidir la siguiente. Aquí no ocurre eso:
- Buscar el restaurante y clasificar sus reseñas son pasos **fijos**: siempre van y siempre en ese
  orden.
- Los casos raros (ambiguo, no existe, API caída) se resuelven con reglas de código, no con
  criterio del modelo.

Por eso basta **una sola llamada** a Haiku que decide. Un bucle solo añadiría llamadas, costo y
posibilidades de error.

### Por qué una sola herramienta

Se evaluó una segunda herramienta, `responder_sin_analisis(motivo, mensaje)`, para cerrar los casos
sin análisis. Se descartó porque **no ejecuta nada**: solo devolvería el texto que ya escribió el
modelo. Responder con texto es el camino natural del patrón (`stop_reason = end_turn`). Así cada
herramienta del agente ejecuta una operación real.

### Descartados (y por qué)

| Patrón o pieza | Motivo |
|---|---|
| **Router y especialistas** | Hay una sola especialidad real (analizar reputación). Con un Analista y un General por defecto, el Router solo sería un filtro de alcance que **duplica** la decisión de la fase 1. |
| Especialista "General" | Sus tareas (saludo, falta el restaurante, fuera de alcance) las cubre la respuesta en texto de la fase 1. |
| Especialista "Comparador" | Usaba las mismas herramientas, extractores y compuertas que el Analista. Es el mismo Analista con 2 restaurantes. |
| Especialista "Lector de reseña" | Clasificar una sola reseña pegada aporta poco al dueño. |
| Bucle en la fase 1 | Ver la sección anterior. |
| Herramienta `responder_sin_analisis` | No ejecuta nada; el texto del modelo ya cumple esa función. |
| Planning, Plan-and-Execute | El camino ya se conoce; no hay plan que generar ni validar. |
| ReAct | No hay exploración abierta. |
| CodeAct | Los cálculos son simples; ejecutar código generado añade riesgo sin beneficio. |
| Human in the loop | El agente solo lee: no hay acciones de riesgo que aprobar. |
| Paralelización por votación | No hay una decisión binaria delicada que votar. |

---

## 4. Arquitectura de despliegue

```
[Frontend React :5173] ──► [Agente FastAPI :8001] ──HTTP──► [API sentimiento :8000]
   pestaña "Agente"          POST /agente                     restaurantes + /predict/batch
                             GET  /agente/ejecuciones
                                  │
                                  └─► salidas/ejecuciones.jsonl
```

- El agente es un servicio **separado** de la API del 1er parcial. Si la API se apaga, el agente
  sigue vivo y reporta la falla (es uno de los casos de prueba).
- La API del 1er parcial **no se modifica**. En `sentimientoAnalisisv6` solo se agrega la pestaña
  "Agente" al frontend.
- Estilo del curso (repo `patrones-agenticos`): Python + SDK de Anthropic, **sin frameworks**.
  Modelos: **Sonnet 5.5** (cerebro) y **Haiku 5.5** (rápido).

**Detalles de la API del 1er parcial que afectan al diseño:**
- `GET /restaurantes/{id}` ya trae el sentimiento precalculado de cada reseña. El agente **lo
  ignora** y clasifica en vivo con `/predict/batch`, porque el enunciado exige el servicio de
  predicción como herramienta.
- `/predict/batch` recibe un **archivo** `.txt`/`.csv` (no JSON), recorta cada texto a
  `MAX_CARACTERES` y descarta las líneas vacías. El código arma el archivo en memoria, y las citas
  se verifican contra los **textos originales**.
- Los endpoints exactos de búsqueda y listado se confirman en **F1**, leyendo `api/restaurantes.py`.

---

## 5. Diagrama del agente completo

**Leyenda:**
- gris = persona o entrada
- verde = modelo (LLM)
- rosado = nuestro código
- naranja = herramienta o API
- celeste = salida

```mermaid
flowchart LR
    subgraph L1["01 / Entrada y salida"]
        M["👤 Mensaje del dueño<br/><small>+ historial + pendiente</small>"]
        INF["✓ Informe o comparación"]
        DIR["✓ Respuesta directa<br/><small>texto del modelo: saludo · pide el nombre · fuera de alcance</small><br/><small>código: ambiguo · no encontrado · error de servicio</small>"]
    end

    subgraph L2["02 / Fase 1 · Tool use (1 llamada, Haiku)"]
        D["Modelo decide<br/><small>Haiku</small>"]
        T1["analizar_reputacion<br/><small>restaurantes (1–2) · del dueño · foco</small>"]
    end

    subgraph L3["03 / Fase 2 · Cadena fija"]
        subgraph PAR["1 · Extraer por aspecto (Haiku ×6 por restaurante, en paralelo)"]
            A1["Comida"]
            A2["Atención"]
            A3["Precio"]
            A4["Demora"]
            A5["Ambiente"]
            A6["Limpieza"]
        end
        PLAN["2 · Plan de acción<br/><small>Sonnet · 3 acciones</small>"]
        RES["3 · Redactar resumen<br/><small>Haiku · sin números</small>"]
    end

    subgraph L4["04 / Código"]
        V{"Validar<br/>entrada"}
        BC["Buscar + clasificar<br/><small>API :8000 · /predict/batch</small>"]
        AG["Agregador<br/><small>tabla por aspecto</small>"]
        CB{"¿Hallazgos<br/>verificados?"}
        ORD["Ordenar o comparar<br/>+ foco"]
        TPL["Plantilla<br/><small>% · tabla · citas · resumen · acciones</small>"]
        STOP["Detener la cadena"]
        AUD["Auditoría<br/><small>ejecuciones.jsonl</small>"]
    end

    M --> V
    V -- "ok" --> D
    V -. "inválida" .-> DIR
    D -- "tool_use" --> T1
    D -. "texto (end_turn)" .-> DIR
    T1 --> BC
    BC -. "ambiguo · no existe · error" .-> DIR
    BC -- "reseñas + sentimiento" --> A1 & A2 & A3 & A4 & A5 & A6
    A1 & A2 & A3 & A4 & A5 & A6 --> AG
    AG --> CB
    CB -- "sí, con avisos" --> ORD
    CB -. "nada válido" .-> STOP
    STOP -.-> DIR
    ORD --> PLAN
    PLAN --> RES
    RES --> TPL
    TPL --> INF
    INF -.-> AUD
    DIR -.-> AUD

    classDef persona fill:#eceef2,stroke:#6b7280,color:#111
    classDef modelo fill:#d7f3e6,stroke:#16a34a,color:#111
    classDef codigo fill:#fde2e7,stroke:#e11d48,color:#111
    classDef herramienta fill:#ffecdc,stroke:#ea580c,color:#111
    classDef salida fill:#dcf3fb,stroke:#0891b2,color:#111

    class M persona
    class D,A1,A2,A3,A4,A5,A6,PLAN,RES modelo
    class V,AG,CB,ORD,TPL,STOP codigo
    class T1,BC herramienta
    class INF,DIR,AUD salida
```

Con 2 restaurantes, el paso 1 lanza los 6 extractores de cada uno a la vez (12), y el paso de
código **compara** en lugar de solo ordenar.

---

## 6. Fase 1 · Tool use: decidir

**Modelo:** Haiku. **Una sola llamada**, sin bucle. El modelo pide la herramienta o responde con
texto. No se fuerza la herramienta (`tool_choice`): el cliente del curso usa pensamiento
adaptativo, que no lo permite, y además responder con texto es un camino válido.

### Herramienta

| Herramienta | Descripción (la ve el modelo) | Parámetros |
|---|---|---|
| `analizar_reputacion` | Analiza las reseñas de uno o dos restaurantes del catálogo con el modelo de sentimiento entrenado. | `restaurantes` (1–2 nombres), `restaurante_dueno` (opcional), `foco` (lista cerrada) |

- `foco` ∈ `general · quejas · fortalezas · comida · atencion · precio · demora · ambiente · limpieza`
- El esquema de parámetros se genera desde `ArgsAnalizar` (F2): lo que ve el modelo y lo que valida
  el código salen de la misma definición.

### Qué decide el modelo

| Respuesta del modelo | Ruta | Qué hace el código |
|---|---|---|
| Pide `analizar_reputacion` con argumentos válidos | `analizar_reputacion` | Ejecuta la herramienta (abajo) |
| Pide la herramienta 2 veces (una por restaurante) | `analizar_reputacion` | Une los nombres si suman 2 o menos |
| Pide la herramienta con argumentos inválidos | `respuesta_directa` | Pide reformular y registra el error |
| Responde con texto (saludo, pide el nombre, fuera de alcance) | `respuesta_directa` | Entrega el texto al dueño |
| Responde vacío | `respuesta_directa` | Mensaje de ayuda por defecto |

`motivo` que pone el **código** ∈ `ambiguo · no_encontrado · error_servicio · entrada_invalida ·
sin_hallazgos`.

### Qué hace el código al ejecutar `analizar_reputacion`

1. **Buscar** cada nombre en el catálogo.
   - 0 coincidencias → `no_encontrado`.
   - Más de 1 → `ambiguo`. Se guarda un `pendiente` con las opciones (ej.: "Mangos" coincide con
     Mangos y Mangos Restaurante).
   - Exactamente 1 → sigue.
2. **Traer** las reseñas (`GET /restaurantes/{id}`).
3. **Clasificar** con `POST /predict/batch`, enviando un archivo armado en memoria.
4. **Calcular** los porcentajes en código.
5. Si la API falla o pasa el timeout → `error_servicio`, sin inventar datos.

Los textos de las reseñas **no pasan por el LLM de la fase 1**: solo llegan a los extractores.

### Prompt de sistema (borrador)

> Eres el Analista de reputación, un asistente para **dueños de restaurantes**. Puedes analizar
> la reputación de **un** restaurante del catálogo o **comparar dos** (el del dueño frente a otro).
>
> - Si el mensaje nombra uno o dos restaurantes y pide saber cómo los ven sus clientes, usa
>   `analizar_reputacion`. Pide todos los restaurantes **en una sola llamada**, indica cuál es del
>   dueño si lo dice, y el foco (`general` si no hay uno).
> - Si falta el nombre del restaurante, no uses la herramienta: pide el nombre con un ejemplo.
> - Si es un saludo, preséntate en una frase y da un ejemplo de pregunta.
> - Si pide otra cosa (recomendar dónde comer, recetas, responder o borrar reseñas, más de dos
>   restaurantes), explica en una frase qué sí puedes hacer.
>
> Responde en español, en 1 a 3 frases. Nunca inventes datos de restaurantes.

---

## 7. Fase 2 · La cadena

Los pasos van en orden fijo. La compuerta de código **corta o avisa, sin reintentos**. Cada paso
ve solo lo que necesita.

| # | Paso | Tipo | Modelo | Qué hace |
|---|---|---|---|---|
| 1 | Extraer por aspecto | Paso | Haiku ×6 (×12 con 2 restaurantes), en paralelo | Cada extractor se ocupa de un aspecto: qué reseñas lo mencionan, si es queja o elogio, y una cita. |
| — | Agregador | Código | — | Junta las menciones en una tabla por aspecto. |
| ✔ | **¿Hallazgos verificados?** | Compuerta | Código | El número de reseña existe; la cita es **literal** dentro de esa reseña; **el código cuenta**; descarta aspectos con menos de 2 menciones. Detiene la cadena si no queda nada. |
| — | Ordenar o comparar + foco | Código | — | Con 1 restaurante: top de quejas y fortalezas. Con 2: quién está mejor por aspecto, ventajas y desventajas del dueño, regla de "diferencia moderada". Aplica el foco. |
| 2 | Plan de acción | Paso | Sonnet | 3 acciones (2–3 en comparación), cada una con el id del problema que ataca. Salida estructurada. |
| 3 | Redactar resumen | Paso | Haiku | 2–3 frases según el foco, **sin números ni citas**. |
| — | Plantilla | Código | — | Arma el informe con porcentajes, tabla, quejas y fortalezas con citas, resumen y acciones. |

**Opcional:** una compuerta "¿plan válido?" después del paso 2, que descarta acciones cuyo
`id_problema` no exista.

**Compuerta** = control de código (sin LLM) después de un paso. Resultados posibles: seguir,
seguir con avisos (el código quita lo inválido) o detener la cadena con un motivo.

**Por qué una sola compuerta obligatoria:**
- El error más probable del LLM es inventar o retocar citas, o inflar conteos. Es lo único que
  genera el LLM y llega al dueño como dato, y esta compuerta lo vigila.
- Los porcentajes no necesitan compuerta porque **el LLM nunca los escribe**: los pone la
  plantilla.
- Tampoco hace falta comprobar que se usó el modelo del 1er parcial: el **código** siempre
  clasifica antes de la cadena.

### Prompts de los pasos

**Paso 1 · Extractor de un aspecto** (Haiku; el mismo prompt para los 6, cambia el aspecto):
> Lee estas reseñas de un restaurante. Cada una trae entre paréntesis el sentimiento general que
> predijo un modelo de clasificación.
>
> Tu único aspecto es **{aspecto}**: {definición}.
>
> Para cada reseña que hable de ese aspecto, indica: el número de la reseña; si sobre ese aspecto
> es **queja** o **elogio**; y una frase copiada **exactamente** de esa reseña (máximo 15
> palabras, mismas palabras y tildes, sin comillas ni "…").
>
> Ignora las reseñas que no hablen de ese aspecto. No inventes nada. Si ninguna lo menciona,
> devuelve la lista vacía.

Definiciones de cada aspecto:
- **comida:** sabor, calidad, temperatura, presentación.
- **atención:** trato y amabilidad del personal.
- **precio:** costo, relación calidad-precio, porciones respecto al precio.
- **demora:** espera, lentitud del servicio o de la cuenta.
- **ambiente:** decoración, vista, música, ruido, comodidad.
- **limpieza:** higiene del local, vajilla, baños.

El código arma el mensaje con líneas como `[3] (negativo) Esperamos casi una hora por los
platos…`, donde el número es la posición original de la reseña. Salida estructurada:
`menciones: [ { resena, tipo: queja|elogio, cita } ]`.

Las reseñas mixtas ("rico pero caro") quedan bien: el extractor de comida la marca como elogio y
el de precio como queja.

**Paso 2 · Plan de acción** (Sonnet):
> Eres consultor de restaurantes. Con estos **problemas verificados** y estas **fortalezas**,
> propón **3 acciones concretas** para el dueño. Cada acción debe atacar **uno** de los problemas
> de la lista, indicando su id. Que sean realistas (personal, procesos, carta, precios,
> capacitación) y que no pongan en riesgo las fortalezas. Prioriza el **foco**. No propongas
> acciones para problemas que no estén en la lista.

En una comparación, el plan es "qué aprender de la competencia" para cada desventaja. Salida
estructurada: `[ { id_problema, accion, por_que } ]`.

**Paso 3 · Redactar resumen** (Haiku):
> Escribe para el dueño, en tono profesional y cercano, un resumen de 2 o 3 frases sobre cómo lo
> ven sus clientes, respondiendo a lo que preguntó (**foco**). **No escribas porcentajes,
> cantidades ni citas**: esos datos se muestran aparte. Usa solo esta información.

### Paralelización

- Semáforo de concurrencia y `asyncio.gather` con `return_exceptions=True`, como en el ejemplo 08.
- Un extractor que falla no tumba el panel: la cadena sigue con un aviso y el aspecto queda "sin
  datos".
- Hay un modo en serie para medir la ganancia: ~6 llamadas en el tiempo de 1 (12 en comparación).

---

## 8. Memoria

| Tipo | Qué es | ¿Se usa? |
|---|---|---|
| Memoria de trabajo | Contexto de una ejecución (reseñas, sentimiento, tabla, resultados de los pasos) | Sí |
| Memoria corta | Últimos turnos de la conversación | Sí, para las aclaraciones |
| Memoria larga | Recordar entre sesiones | No (el caso no la pide) |
| Registro / auditoría | Lo que pasó en cada ejecución | Sí, pero **no vuelve al modelo** |

- El **frontend envía** el historial (tope `MAX_TURNOS`) y el `pendiente` en cada petición. El
  backend no guarda estado, y las pruebas son reproducibles.
- El `pendiente` es **estructurado**: `{opciones: [{id, nombre}, …], foco, otros_restaurantes}`.
  Si el dueño responde "el segundo" o "Mangos Restaurante", **el código** resuelve el id sin
  volver a llamar al modelo de decisión.
- La memoria guarda **referencias** (ids), no datos: los datos siempre se vuelven a pedir a la API.
- **Sin Redis ni Postgres:** el agente solo lee, corre en un proceso y la memoria viaja con la
  conversación. Como trabajo futuro: Redis para sesiones con varios servidores, y Postgres para el
  historial de análisis y tendencias.

---

## 9. Auditoría

Se escribe una línea por consulta en `salidas/ejecuciones.jsonl`, **aunque la consulta falle**:

| Sección | Campos |
|---|---|
| Identificación | `id_ejecucion`, `fecha` |
| Entrada | `mensaje`, `validacion` (ok o motivo), `pendiente_resuelto` |
| Decisión (la "ruta") | `ruta` (`analizar_reputacion` o `respuesta_directa`), `motivo` (si lo puso el código), `foco`, `restaurantes`, `restaurante_dueno`, `razonamiento` resumido |
| Llamadas a la API | por llamada: `endpoint`, `ok/error`, `ms`, `resumen` |
| Cadena | por paso: `paso`, `modelo`, `ms`, `avisos`, `corte` |
| Paralelo | `ms_paralelo`, `ms_suma_individual`, `extractores_fallidos` |
| Salida | `tipo_respuesta`, `respuesta` |
| Costo | `llamadas_modelo`, `tokens`, `costo_usd` |
| Errores | lista |

- Se guardan **resúmenes**, no las reseñas completas.
- La misma estructura se devuelve en la respuesta de `POST /agente` y en `GET /agente/ejecuciones`.

---

## 10. Parámetros (`agente/config.py`)

| Parámetro | Valor | Para qué |
|---|---|---|
| `MAX_CARACTERES` | 500 | Validación de la entrada |
| `MAX_TURNOS` | 6 | Tope de la memoria corta |
| `MAX_RESTAURANTES` | 2 | Tope de la comparación |
| `MAX_LLAMADAS_LLM` | 15 | Tope por consulta: 1 decisión + 12 extractores + plan + resumen |
| `TIMEOUT_API_S` | 10 | Tiempo máximo por llamada a la API |
| `MIN_MENCIONES` | 2 | Compuerta: un aspecto necesita al menos 2 reseñas |
| `MAX_PARALELO` | 6 | Semáforo de los extractores |
| `UMBRAL_DIFERENCIA` | 10 | Puntos de % positivo bajo los que no hay "ganador" en una comparación |

---

## 11. Organización de archivos

```
agenteRestaurant/                     ← repo individual de entrega
├── README.md                         cómo instalar, correr y probar
├── PLAN.md                           este documento
├── requirements.txt                  anthropic, pydantic, fastapi, uvicorn, httpx, rich, pytest
├── pytest.ini
├── .env.example                      ANTHROPIC_API_KEY, URL_API_SENTIMIENTO
├── .gitignore                        .env, salidas/
│
├── comun/                            ← copiado del repo del curso, con atribución
│   ├── cliente.py                    ClienteLLM: completar / estructurado / aestructurado + costo
│   ├── herramientas.py               Herramienta, RegistroHerramientas
│   ├── traza.py                      Traza en consola
│   ├── pruebas.py                    ClienteGuion (doble de prueba sin red)
│   └── config.py                     modelos Sonnet / Haiku
│
├── agente/
│   ├── config.py                     parámetros de la sección 10 + URL de la API
│   ├── modelos_reputacion.py         Pydantic: argumentos de las 2 tools, Mencion, ExtraccionAspecto,
│   │                                 FilaAspecto, Accion, PlanAccion, Informe, Pendiente, Ejecucion
│   ├── validacion.py                 vacío, longitud, historial recortado
│   │
│   ├── servicio_sentimiento.py       cliente HTTP a la API :8000 (buscar, reseñas, /predict/batch)
│   ├── herramientas_reputacion.py    ── Tool use ── definición y ejecución de las 2 herramientas
│   ├── decisor.py                    fase 1: una llamada a Haiku que elige la herramienta
│   │
│   ├── extractores.py                ── Paralelización ── 6 extractores por aspecto, Semaphore + gather
│   ├── agregador.py                  tabla por aspecto (código)
│   ├── compuertas.py                 ¿hallazgos verificados? (+ plan válido, opcional)
│   ├── pasos_reputacion.py           ordenar/comparar + foco, plan (Sonnet), resumen (Haiku)
│   ├── cadena.py                     ── Prompt chaining ── Cadena / Paso / Compuerta / Veredicto
│   ├── plantilla.py                  arma el informe final (los números los pone el código)
│   │
│   ├── auditoria.py                  una línea JSON por ejecución en salidas/ejecuciones.jsonl
│   ├── agente.py                     orquestador: validar → decidir → ejecutar → cadena → registrar
│   ├── api.py                        FastAPI :8001  POST /agente · GET /agente/ejecuciones
│   └── main.py                       demo por consola, como los main.py del curso (--en-serie)
│
├── pruebas/
│   ├── conftest.py                   ClienteGuion y API de sentimiento falsa
│   ├── datos/                        reseñas de ejemplo fijas (JSON)
│   ├── test_validacion.py
│   ├── test_decisor.py
│   ├── test_extractores_agregador.py
│   ├── test_compuertas.py
│   ├── test_cadena.py
│   └── test_casos_agente.py          ← matriz de casos del enunciado
│
├── frontend/                         ← COPIA DE REFERENCIA (aquí no se ejecuta)
│   ├── Agente.jsx                    la pestaña "Agente", idéntica a la montada en el proyecto base
│   └── README.md                     cómo montarla: copiar a src/components/ + 2 líneas en App.jsx
│
├── salidas/                          ejecuciones.jsonl (no se sube; se incluye un ejemplo en docs)
└── docs/
    ├── informe.md                    diagrama, justificación, matriz, declaración de uso de IA
    └── diagramas/                    mermaid / png
```

**Frontend:** hay **una sola** aplicación web, la del proyecto base (`sentimientoAnalisisv6/frontend`,
`:5173`). Ahí se agrega la pestaña **Agente** (`components/Agente.jsx` + 2 líneas en `App.jsx`): chat,
informe y panel de auditoría, que llaman a `:8001`. Las demás pestañas no se tocan.

En este repo, `frontend/Agente.jsx` es solo una **copia de referencia**: no se ejecuta aquí. Está para
que el repositorio individual contenga todo el código del agente, como pide el enunciado.

| Pieza | Responsabilidad | Patrón |
|---|---|---|
| `validacion` | Rechaza entradas vacías o de más de 500 caracteres; recorta el historial. Sin modelo. | — |
| `decisor` + `herramientas_reputacion` | Una llamada que elige la herramienta; el código la ejecuta. | Tool use |
| `servicio_sentimiento` | Buscar, traer reseñas y clasificar con `/predict/batch`. | (herramienta) |
| `extractores` + `agregador` | 6 (o 12) extractores con gather y semáforo, modo serie; conteo en código. | Paralelización |
| `cadena` + `compuertas` + `pasos_reputacion` | Pasos en orden fijo con control de código. | Prompt chaining |
| `plantilla` | Informe final con datos verificados. | — |
| `agente` | Orquesta todo y devuelve la respuesta + la auditoría. | — |
| `auditoria` | Traza en consola + línea JSONL por ejecución. | Registro |

---

## 12. Casos de prueba y frases

### Matriz de casos (adaptar al formato que indique el docente)

| # | Caso | Entrada | Se verifica |
|---|---|---|---|
| 1 | Válido | "¿Cómo está la reputación de Mangos Restaurante?" | herramienta = `analizar_reputacion`; % de `/predict/batch`; tabla, quejas con citas, 3 acciones |
| 2 | Otra ruta o patrón | "Compara Mangos Restaurante con Cala Restaurante" | 2 restaurantes, 12 extractores en paralelo, comparación; paralelo vs. serie |
| 3 | Incompleto | "¿Cómo está mi reputación?" | ruta = `respuesta_directa` (pide el nombre); 0 llamadas a la API |
| 4 | Ambiguo + seguimiento | "Mangos" → "Mangos Restaurante" | se guarda el `pendiente` y luego se entrega el informe |
| 5 | Fuera de alcance | "Recomiéndame dónde cenar" | ruta = `respuesta_directa` (explica qué sí puede hacer); 0 llamadas a la API |
| 6 | Falla del servicio | Cualquier análisis con la API caída (simulada) | motivo = `error_servicio`; el log registra el error |
| 7 | Compuerta | El extractor devuelve una cita inventada | la cita se descarta con aviso; si no queda nada, se detiene |
| 8 | Entrada inválida | "" o más de 500 caracteres | no se llama al LLM |

Pruebas adicionales: el **mismo restaurante con focos distintos** da los mismos porcentajes y la
misma tabla, con distinto énfasis. Las **frases equivalentes** dan la misma decisión y los mismos
datos.

### Frases por decisión

**Análisis general:**
- "¿Cómo está la reputación de Mangos Restaurante?"
- "¿Qué opinan los clientes de Mangos Restaurante?"
- "Analiza las reseñas de Mangos Restaurante"
- "¿Cómo me ven mis clientes? Soy de Mangos Restaurante"
- "Dame un diagnóstico de Mangos Restaurante"
- "¿Qué tal le va a Mangos Restaurante según sus reseñas?"
- "Quiero saber qué piensan de mi local, Mangos Restaurante"

**Análisis con foco:**
- "¿De qué se quejan más en Mangos Restaurante?" (quejas)
- "¿Qué es lo que más valoran de Cala Restaurante?" (fortalezas)
- "¿Qué dicen de la comida de Mangos Restaurante?" (comida)
- "¿Cómo califican la atención de mis mozos? Soy de Cala Restaurante" (atención)
- "¿Los clientes sienten que Mangos Restaurante es caro?" (precio)
- "¿Se quejan de la espera en Cala Restaurante?" (demora)
- "¿Qué opinan del ambiente de Mangos Restaurante?" (ambiente)
- "¿Hay comentarios sobre la limpieza de Cala Restaurante?" (limpieza)

**Comparación:**
- "Compara mi restaurante, Mangos Restaurante, con Cala Restaurante"
- "¿En qué me supera Cala Restaurante? Yo soy Mangos Restaurante"
- "¿Quién tiene mejor atención, Mangos Restaurante o Cala Restaurante?" (atención)

**Sin análisis:**
- Saludo (texto): "Hola" · "¿Qué puedes hacer?"
- Falta el restaurante (texto, pide el nombre): "¿Cómo está mi reputación?" · "¿Qué opinan de mi local?"
- Fuera de alcance (texto): "Recomiéndame un restaurante para cenar" · "Escribe una respuesta a esta
  reseña negativa" · "¿Cuál es la receta del lomo saltado?" · "Compara 5 restaurantes"
- `ambiguo` (código): "¿Cómo está la reputación de Mangos?"
- `no_encontrado` (código): "Analiza La Casa de Pepe"
- `error_servicio` (código): cualquier análisis con la API apagada

> Mangos/Mangos Restaurante y Cala/Cala Restaurante están en el catálogo (son el caso de
> ambigüedad). Cualquier otro nombre se confirma en el catálogo antes de usarlo en pruebas.

---

## 13. Plan de implementación

Cada fase termina con algo que se puede **probar**. Si no pasa, no se avanza.

| Fase | Qué se hace | Archivos | Listo cuando… |
|---|---|---|---|
| **F0 · Base** | Repo, entorno, `requirements`, `.env`; copiar `comun/` con atribución; `pytest.ini` | raíz, `comun/` | `pytest` corre (0 pruebas) e importa `comun` |
| **F1 · Servicio** | Confirmar los endpoints reales de `:8000` (`api/restaurantes.py`). Cliente HTTP: buscar (1 / varias / 0 coincidencias), traer reseñas, armar el `.txt` en memoria para `/predict/batch` | `servicio_sentimiento.py`, `config.py` | Con la API encendida, clasifica las reseñas de un restaurante; con la API apagada lanza un error controlado |
| **F2 · Modelos y validación** | Esquemas Pydantic y validación de entrada | `modelos_reputacion.py`, `validacion.py` | `test_validacion` pasa (vacío, más de 500, historial de más de 6) |
| **F3 · Tool use** | Definir `analizar_reputacion`; llamada única a Haiku (herramienta o texto); el código ejecuta: buscar → ambiguo / no existe / error → clasificar | `herramientas_reputacion.py`, `decisor.py` | `test_decisor` y `test_herramientas_reputacion` pasan con ClienteGuion (saludo, falta nombre, fuera de alcance, 1 y 2 restaurantes, argumentos inválidos) |
| **F4 · Paralelización** | Prompt plantilla × 6 aspectos, concurrencia limitada; agregador en código; modo serie | `extractores.py`, `agregador.py` | Con datos fijos la tabla cuadra; si un extractor falla, los demás siguen |
| **F5 · Compuerta** | Número de reseña válido, cita literal, mínimo 2 menciones; detener si no queda nada | `compuertas.py` | Se descartan la cita inventada y el aspecto con 1 mención; si no queda nada, se detiene |
| **F6 · Cadena completa** | Ordenar/comparar + foco (código) → plan (Sonnet) → resumen (Haiku) → plantilla | `pasos_reputacion.py`, `cadena.py`, `plantilla.py` | `test_cadena` produce el informe esperado para 1 y 2 restaurantes |
| **F7 · Orquestador y auditoría** | Unir todo en `agente.py`; manejar el `pendiente`; log JSONL con ruta, API, pasos, errores y costo | `agente.py`, `auditoria.py`, `main.py` | `main.py` corre las frases de ejemplo y cada ejecución deja su línea, también las fallidas |
| **F8 · Matriz de casos** | Los 8 casos de la sección 12, reproducibles y sin red; evaluación en vivo del decisor con las frases de la sección 12 | `test_casos_agente.py`, `evaluacion/evaluar_decisor.py`, `docs/casos_de_prueba.md` | Todos pasan con `pytest`; la evaluación reporta rutas y argumentos correctos |
| **F9 · API y frontend** | FastAPI `:8001` con CORS; pestaña "Agente" en el frontend base (historial ≤ 6 + `pendiente`); copia de referencia en `frontend/` | `api.py`, `Agente.jsx` (base + copia) | Desde la web se puede preguntar, ver el informe y resolver un ambiguo |
| **F10 · Entrega** | Corridas reales con los modelos, informe, diagramas, README, guion de defensa | `docs/`, `README.md` | Las 3 apps corriendo y demo ensayada en ≤ 4 min |

**Orden:** F0 → F1 → F2 → F3 → F4 → F5 → F6 → F7 → F8 → F9 → F10.

Hasta F8 todo se prueba **sin red y sin gastar tokens**, con ClienteGuion y una API falsa. Los
modelos reales se usan solo en la verificación manual de F7 y en F10.

Hitos:
- Tras **F7** hay un agente completo, defendible por consola.
- **F8–F9** lo prueban formalmente y lo llevan a la web.
- **F10** es la entrega.

Un commit (o rama + PR) por fase.

---

## 14. Riesgos

| Riesgo | Mitigación |
|---|---|
| Haiku inventa o retoca citas, o infla conteos | Compuerta de hallazgos: comparación literal y conteo en código |
| El LLM altera porcentajes al redactar | No los escribe: los pone la plantilla |
| La fase 1 decide mal (p. ej. analiza un saludo) | Argumentos validados con Pydantic (foco cerrado, 1–2 restaurantes) + pruebas con frases variadas |
| Nombre ambiguo | Lo resuelve el código (`pendiente`), no el modelo |
| Costo y latencia | Haiku para lo simple; extractores en paralelo; la cadena no corre sin datos |
| La API se cae en la demo | Es el caso 6: ensayado y registrado |
| La demo pasa de 4 min | Guion fijo + respaldo con una ejecución grabada y su JSONL |

---

## 15. Defensa (4 minutos)

1. Caso de uso y resultado verificable (30 s).
2. Diagrama: los 3 patrones, y por qué se descartaron el Router y el bucle (40 s).
3. Demo de análisis: "Mangos" → pregunta cuál → "Mangos Restaurante" → informe (1 min 20 s).
4. Demo de comparación: Mangos Restaurante vs. Cala Restaurante, con paralelo vs. serie (40 s).
5. Casos límite: fuera de alcance y API apagada (30 s).
6. Auditoría: la línea JSONL de una ejecución (20 s).

Frases clave:
- "El LLM decide qué hacer con la consulta; el código ejecuta, cuenta y verifica."
- "El paso produce y la compuerta verifica."
- "Donde el LLM genera algo, lo verifico; los números no lo dejo escribirlos."
- "Evalué el Router y el bucle, pero aquí solo habrían duplicado decisiones y añadido llamadas."

---

## 16. Pendientes

- [ ] Recibir el formato de casos de prueba que indique el docente y adaptar la sección 12.
- [x] Endpoints confirmados en F1: `GET /restaurantes` (catálogo; la búsqueda por nombre se hace en
  el agente), `GET /restaurantes/{id}` (reseñas) y `POST /predict/batch` (CSV entrecomillado).
- [ ] Confirmar qué otros nombres de restaurantes existen en el catálogo para las pruebas.
- [x] Nombre del agente: **Analista de reputación**.
- [x] `comun/` se copia del repo del curso, con atribución.
- [ ] Confirmar que `agenteRestaurant/` es el repo individual de entrega.
