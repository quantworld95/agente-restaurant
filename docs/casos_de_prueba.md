# Casos de prueba del Analista de reputación

El enunciado pide al menos 5 casos de prueba reproducibles. Aquí hay **8** (sección 12 del
[PLAN](../PLAN.md)), más dos pruebas adicionales y una evaluación en vivo del decisor.

## Cómo se reproducen

```bash
pytest pruebas/test_casos_agente.py -v        # los 8 casos (sin red ni llave)
python evaluacion/evaluar_decisor.py --veces 3 # el decisor con el modelo real (≈ USD 0.015)
```

- **Reproducibles.** El modelo se reemplaza por un guion (`pruebas/guiones.py`) y la API de
  sentimiento por un doble con datos fijos (`pruebas/datos/restaurantes.json`). Dan siempre el
  mismo resultado.
- **Cómo entran.** Cada caso entra por `Analista.responder`, la misma puerta que usan la consola
  y la web.
- **Qué verifica cada caso:**
  - la **ruta**;
  - las **herramientas y llamadas a la API**;
  - el **resultado** que recibe el dueño;
  - la **línea de auditoría** en `ejecuciones.jsonl`.

## Matriz de casos

| # | Caso | Entrada | Resultado esperado | Prueba |
|---|---|---|---|---|
| 1 | Válido | «¿Cómo está la reputación de Mangos Restaurante?» | Ruta `analizar_reputacion`. Se llama a `/restaurantes/{id}` y `/predict/batch`. Hay 9 llamadas al modelo (decisor, 6 extractores, plan y resumen). El informe trae porcentajes, tabla por aspecto, quejas y fortalezas con citas, resumen y plan | `test_caso_1_valido` |
| 2 | Otra ruta: comparación | «Compara mi restaurante, Mangos Restaurante, con Cala Restaurante» | Dos restaurantes clasificados y **12 extractores en paralelo**. El informe comparativo muestra el balance por aspecto y un plan titulado «Qué aprender de Cala Restaurante». La auditoría registra el tiempo en paralelo y la suma en serie | `test_caso_2_comparacion_en_paralelo` |
| 3 | Incompleto | «¿Cómo está mi reputación?» | Ruta `respuesta_directa`: pide el nombre. **0 llamadas a la API** y no corre la cadena | `test_caso_3_incompleto_pide_el_nombre` |
| 4 | Ambiguo + seguimiento | «¿Cómo está la reputación de Mangos?» → «el segundo» | Primero pregunta «1) Mangos · 2) Mangos Restaurante» y devuelve el `pendiente`. Después **el código** resuelve «el segundo», sin llamar al decisor, y entrega el informe. La auditoría registra `pendiente_resuelto` | `test_caso_4_ambiguo_y_seguimiento` |
| 5 | Fuera de alcance | «Recomiéndame un restaurante para cenar» | Ruta `respuesta_directa`: explica qué sí puede hacer. 0 llamadas a la API | `test_caso_5_fuera_de_alcance` |
| 6 | Falla del servicio | Un análisis con la API de sentimiento apagada | Motivo `error_servicio` y un mensaje claro, sin inventar datos ni correr la cadena. La auditoría registra la llamada fallida y el error | `test_caso_6_api_caida` |
| 7a | Compuerta: cita inventada | Un extractor devuelve una cita que no está en la reseña | La cita se **descarta** y no cuenta. El informe muestra un aviso. La auditoría registra el descarte con motivo `cita_no_literal` | `test_caso_7a_compuerta_descarta_cita_inventada` |
| 7b | Compuerta: no queda nada | Todas las menciones son inventadas o de reseñas inexistentes | La cadena **se detiene** con motivo `sin_hallazgos`. Sale un informe parcial con los porcentajes del modelo. No se llama al plan ni al resumen | `test_caso_7b_compuerta_detiene_si_no_queda_nada` |
| 8 | Entrada inválida | `""`, más de 500 caracteres, o «¿¿?? !!» | Motivo `entrada_invalida` con una respuesta clara. **0 llamadas al modelo y a la API**. La consulta queda registrada igual | `test_caso_8_entrada_invalida` (3 variantes) |

### Pruebas adicionales

| Prueba | Qué muestra |
|---|---|
| `test_adicional_mismo_restaurante_otro_foco_mismos_datos` | Con otro foco (atención, quejas o fortalezas), los porcentajes y la tabla son los mismos. Solo cambia el énfasis: el orden de la tabla y de las secciones |
| `test_adicional_llamadas_maximas_dentro_del_tope` | El peor caso, una comparación, usa 1 + 12 + 1 + 1 = 15 llamadas, justo el tope `MAX_LLAMADAS_LLM` |

## Evidencia con el modelo y la API reales

Todos los casos se probaron también con los modelos reales y la API del primer parcial
corriendo, salvo el 6 y la parte 7b:

| Caso | Resultado en vivo |
|---|---|
| 1, 3, 4, 5, 8 | Demo de consola (`python main.py`). «el segundo» se resolvió en código. El informe de Mangos Restaurante salió en unos 20 s por USD 0.014 |
| 2 | Comparación de Mangos Restaurante y Cala Restaurante con foco en atención: 12 extractores en paralelo en 23.5 s, informe en 31 s, USD 0.022. En la demo, los 6 extractores de Cala tardaron 14.6 s en paralelo frente a 42.5 s de suma individual, unas 3 veces menos |
| 7a | Al revisar 537 menciones reales, la compuerta encontró **2 citas que Haiku había alterado**. Esto justifica la compuerta |
| 6, 7b | Solo con la prueba reproducible. Para la defensa, el caso 6 se muestra apagando la API |

Los conteos por aspecto varían un poco entre ejecuciones reales, porque el modelo no es
determinista. Los porcentajes no varían: los da el modelo del primer parcial. La caché de
extracción hace que, dentro de una misma sesión, el mismo restaurante dé siempre la misma tabla.

## Evaluación en vivo del decisor

Las pruebas guionizan la decisión del modelo: comprueban qué hace el **código** con cada
decisión. Para saber si **Haiku decide bien** ante frases reales, `evaluacion/evaluar_decisor.py`
pasa las 28 frases de la sección 12 del PLAN por el decisor real y compara su decisión con la
esperada:
- la ruta;
- si analiza: los restaurantes, el foco y el dueño (cuando la frase lo dice).

**Resultado** (2026-12-08, `claude-haiku-5-5`, cada frase 3 veces, USD 0.015):

| Medida | Resultado |
|---|---|
| Ruta correcta | **84/84** (100 %) |
| Ruta y argumentos correctos | **81/84** (96 %) |

| Grupo | Frases | Correctas |
|---|---|---|
| Análisis general | 7 | 7 |
| Análisis con foco (los 8 focos) | 8 | 8 |
| Comparación | 3 | 2 |
| Saludo, incompleto y fuera de alcance | 8 | 8 |
| Ambiguo y no encontrado (los resuelve el código) | 2 | 2 |

**La única diferencia** se repitió las 3 veces. En «¿En qué me supera Cala Restaurante? Yo soy
Mangos Restaurante», Haiku elige `foco = fortalezas` y lo esperado era `general`. No cambia el
resultado:
- En una comparación, el plan se arma sobre los aspectos donde el otro restaurante es mejor,
  sea cual sea el foco.
- El foco `fortalezas` solo reordena las secciones del informe individual, que aquí no se usa.

Se deja documentada en lugar de ajustar el prompt para este único caso.
