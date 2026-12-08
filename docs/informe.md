# Informe técnico · Analista de reputación

**Autora:** Josefine Nataly Condori Verbo · **Proyecto final** de Tópicos Avanzados ·
**Repositorio:** [quantworld95/agente-restaurant](https://github.com/quantworld95/agente-restaurant)

## 1. Caso de uso

| | |
|---|---|
| **Usuario** | Dueño de un restaurante |
| **Tarea** | Saber cómo está la reputación de su restaurante, o compararlo con otro, y qué mejorar |
| **Entrada** | Una pregunta en lenguaje natural, por ejemplo «¿Cómo está Mangos Restaurante?» o «Compara mi restaurante, Mangos Restaurante, con Cala Restaurante» |
| **Resultado verificable** | Un informe con porcentajes de sentimiento, quejas y fortalezas por aspecto con **citas literales** de reseñas, un resumen y un plan de mejora. Cada número y cada cita se pueden rastrear hasta las reseñas y el registro de la ejecución |

## 2. Proyecto base y herramienta

- **Proyecto base:** [pauldev-ux/analisis-sentimiento-resenas](https://github.com/pauldev-ux/analisis-sentimiento-resenas),
  que contiene el proyecto `sentimientoAnalisisv6` del primer parcial. Versión: tag
  `entrega-final`, commit `ac38de8`.
- **El servicio de predicción es la herramienta del flujo principal.** `analizar_reputacion`
  busca el restaurante (`GET /restaurantes`), trae sus reseñas (`GET /restaurantes/{id}`) y las
  clasifica en vivo con el modelo entrenado (`POST /predict/batch`). Los porcentajes del informe
  salen de ese modelo, no del LLM.
- **Acceso desde la aplicación web:** una pestaña «Agente» en el frontend del proyecto base, que
  consulta la API del agente (`POST /agente`, puerto 8001).

## 3. Diagramas del flujo

### Diagrama 1 · Cómo se combinan los patrones

```mermaid
flowchart LR
    D([Dueño]) --> V[Validar entrada<br/>código]
    V --> DEC

    subgraph TU [TOOL USE]
        DEC{Decisor<br/>Haiku}
        DEC -->|tool_use| H[analizar_reputacion<br/>API de sentimiento]
    end

    DEC -->|texto: saludo, falta dato,<br/>fuera de alcance| R([Respuesta al dueño])
    H -->|nombre ambiguo| R
    H --> E1

    subgraph PC [PROMPT CHAINING]
        subgraph PAR [PARALELIZACIÓN]
            E1[6 extractores por aspecto<br/>Haiku, a la vez]
        end
        E1 --> G1{{Compuerta<br/>hallazgos}}
        G1 --> P[Priorizar<br/>código]
        P --> PL[Plan<br/>Sonnet]
        PL --> G2{{Compuerta<br/>plan}}
        G2 --> RS[Resumen<br/>Haiku]
        RS --> I[Informe<br/>plantilla]
    end

    I --> R
```

### Diagrama 2 · Secuencia de una consulta

```mermaid
sequenceDiagram
    autonumber
    actor U as Dueño
    participant W as Web · pestaña Agente<br/>(React :5173)
    participant A as Agente · nuestro código<br/>(API :8001)
    participant C as Claude<br/>(Haiku / Sonnet)
    participant S as API de sentimiento<br/>(proyecto base :8000)

    rect rgb(241, 245, 249)
    Note over U,S: PREGUNTA
    U->>W: «¿Cómo está Mangos Restaurante?»
    W->>A: POST /agente {mensaje, historial ≤6, pendiente}
    A->>A: validar entrada (≤500 caracteres) · tope 15 llamadas
    end

    rect rgb(236, 253, 245)
    Note over U,S: TOOL USE · el modelo decide, nuestro código ejecuta
    A->>C: mensaje + historial + catálogo [analizar_reputacion] (Haiku)
    alt el modelo responde con texto (saludo, fuera de tema, falta un dato)
        C-->>A: texto
        A-->>W: respuesta sin análisis
    else el modelo pide la herramienta
        C-->>A: tool_use: analizar_reputacion(restaurantes=["Mangos Restaurante"])
    end
    A->>S: GET /restaurantes (buscar por nombre)
    S-->>A: catálogo
    alt nombre ambiguo
        A-->>W: «Encontré varios… ¿A cuál se refiere?» + pendiente
        W-->>U: botones con las opciones (nombre y distrito)
        Note over U,A: «el segundo» se resuelve en código, sin volver a llamar al modelo
    end
    A->>S: GET /restaurantes/{id} (reseñas)
    A->>S: POST /predict/batch (reseñas en CSV)
    S-->>A: sentimiento de cada reseña
    end

    rect rgb(255, 251, 235)
    Note over A,C: PROMPT CHAINING · paso 1 con PARALELIZACIÓN
    par 6 extractores por aspecto (semáforo 6, caché)
        A->>C: comida (Haiku)
    and
        A->>C: atención (Haiku)
    and
        A->>C: precio · demora · ambiente · limpieza (Haiku)
    end
    C-->>A: menciones con cita por aspecto
    A->>A: compuerta hallazgos: cita literal, recuento, ≥2 menciones
    A->>A: priorizar (o comparar) en código
    A->>C: plan de mejora (Sonnet)
    C-->>A: plan con acciones
    A->>A: compuerta plan_valido
    A->>C: resumen sin números (Haiku)
    C-->>A: resumen
    A->>A: informe con plantilla (markdown + datos)
    end

    rect rgb(241, 245, 249)
    Note over U,S: RESPUESTA
    A->>A: auditoría → salidas/ejecuciones.jsonl (también si falla)
    A-->>W: {markdown, datos, ejecución}
    W-->>U: informe con colores: quejas, fortalezas, plan
    end
```

A diferencia del ejemplo clásico de tool use, el resultado de la herramienta **no vuelve al
modelo para que redacte la respuesta**: entra a la cadena, donde las compuertas en código
verifican citas y recuentos. Así los números y las citas del informe no dependen de lo que
escriba el modelo.

## 4. Justificación de los patrones

| Patrón | Dónde actúa | Por qué se eligió | Qué pasaría sin él |
|---|---|---|---|
| **Tool use** | Decisor: una llamada a Haiku con la herramienta `analizar_reputacion` | El LLM decide si **pregunta** (falta el restaurante), **ejecuta** (llama la herramienta con 1 o 2 restaurantes y un foco) o **responde** (saludo, fuera de alcance). El código ejecuta la herramienta | Habría que interpretar las frases con reglas fijas, que fallan ante formas variadas de preguntar |
| **Paralelización** (seccionamiento) | Paso 1 de la cadena: 6 extractores, uno por aspecto (12 en una comparación) | Los aspectos son independientes y cada extractor tiene un prompt corto y enfocado | En serie, 6 extractores tardaron 42.5 s; en paralelo, 14.6 s (unas 3 veces menos) |
| **Prompt chaining** | Extraer → compuerta → priorizar → plan → compuerta → resumen → informe | La tarea tiene pasos fijos y conviene **verificar en código entre ellos** | Una sola llamada mezclaría extracción, conteo y redacción, sin forma de detectar citas inventadas. En vivo, la compuerta descartó 2 citas alteradas de 537 menciones |

Los tres se combinan: la paralelización es un paso de la cadena, y la cadena arranca solo cuando
el tool use decide analizar. Se usó cada patrón donde hacía falta y no más.

**Patrones descartados:**
- **Router y especialistas:** hay una sola especialidad real (analizar reputación), así que el
  Router duplicaría la decisión del tool use.
- **Bucle en el tool use:** buscar y clasificar son pasos fijos, y los casos raros (ambiguo, no
  existe, API caída) se resuelven con reglas de código.
- **Planning y ReAct:** el camino ya se conoce y no hay exploración abierta.
- **Human in the loop:** el agente solo lee; no hay acciones de riesgo que aprobar.

## 5. Controles

| Requisito | Cómo se cumple |
|---|---|
| Validar entradas | Mensaje de 1 a 500 caracteres con al menos una letra o número; historial de hasta 6 turnos, cada uno recortado; argumentos del modelo validados con Pydantic (1 o 2 restaurantes, foco de una lista cerrada) |
| Limitar llamadas | Tope de **15 llamadas** al modelo por consulta (el peor caso, una comparación, usa justo 15). Espera máxima de 10 s a la API de sentimiento |
| Registrar ruta, herramientas, resultados y errores | Cada consulta deja una línea en `salidas/ejecuciones.jsonl`, **también si falla**: ruta, argumentos, llamadas a la API, pasos, compuertas, costo, tiempos y error. Se consulta en `GET /agente/ejecuciones` y en la pestaña |
| El LLM no inventa datos | Los porcentajes vienen del modelo del primer parcial; los recuentos se hacen en código; las citas se comparan literalmente con las reseñas; el resumen no lleva números |

## 6. Matriz de pruebas

Son 8 casos reproducibles, sin red ni llave: el modelo se reemplaza por un guion y la API por un
doble con datos fijos. Se corren con `pytest pruebas/test_casos_agente.py -v`. El detalle está en
[casos_de_prueba.md](casos_de_prueba.md).

| # | Caso | Entrada | Resultado esperado | Obtenido |
|---|---|---|---|---|
| 1 | Válido | «¿Cómo está la reputación de Mangos Restaurante?» | Ruta `analizar_reputacion`, 9 llamadas al modelo, informe completo con citas | ✅ |
| 2 | Comparación | «Compara mi restaurante, Mangos Restaurante, con Cala Restaurante» | 12 extractores en paralelo e informe comparativo con plan «Qué aprender de Cala Restaurante» | ✅ |
| 3 | Incompleto | «¿Cómo está mi reputación?» | Pide el nombre; 0 llamadas a la API | ✅ |
| 4 | Ambiguo + seguimiento | «… de Mangos?» → «el segundo» | Pregunta con opciones; el código resuelve «el segundo» sin llamar al decisor | ✅ |
| 5 | Fuera de alcance | «Recomiéndame un restaurante para cenar» | Explica qué sí puede hacer; 0 llamadas a la API | ✅ |
| 6 | Falla del servicio | API de sentimiento apagada | Mensaje claro, sin inventar datos; error registrado | ✅ |
| 7a | Compuerta: cita inventada | Un extractor devuelve una cita que no está en la reseña | Se descarta, con aviso en el informe y en la auditoría | ✅ |
| 7b | Compuerta: no queda nada | Todas las citas son inventadas | La cadena se detiene; informe parcial solo con porcentajes | ✅ |
| 8 | Entrada inválida | `""`, más de 500 caracteres, «¿¿?? !!» | Rechazo claro; 0 llamadas al modelo y a la API; queda registrada | ✅ |

**Evaluación en vivo del decisor** (`claude-haiku-5-5`, 28 frases × 3 veces, USD 0.015): ruta
correcta en **84/84** y ruta con argumentos correctos en **81/84**. La única diferencia es el foco
de una comparación y no cambia el informe.

En total el proyecto tiene 226 pruebas automáticas. Con los modelos reales, un informe individual
tarda unos 20 s y cuesta unos USD 0.014; una comparación, unos 31 s y USD 0.022.

## 7. Limitaciones

- Los porcentajes dependen de la calidad del modelo de sentimiento del primer parcial.
- Las citas y quejas solo salen de las reseñas del catálogo; si hay pocas, el informe tiene pocos
  hallazgos (se exigen al menos 2 menciones por hallazgo).
- Los recuentos por aspecto pueden variar un poco entre ejecuciones, porque el LLM no es
  determinista; dentro de una sesión, la caché hace que el mismo restaurante dé la misma tabla.
- Atiende una consulta a la vez y la conversación vive en el navegador.

## 8. Uso de asistentes de inteligencia artificial

Durante el desarrollo se usó **Claude Code** (Anthropic) como asistente de programación. Ayudó a:
- discutir el diseño y la elección de patrones, que se documentaron en el [PLAN](../PLAN.md);
- escribir y revisar código, pruebas y documentación;
- diagnosticar errores.

Las decisiones de diseño, la revisión y la validación de los resultados fueron de la autora. Los
commits en los que participó el asistente lo indican con la línea `Co-Authored-By: Claude`. La
carpeta `comun/` se copió del repositorio del curso «Patrones de diseño agénticos».
