# Analista de reputación

Agente de IA para **dueños de restaurantes**: analiza la reputación de uno o dos restaurantes a
partir de sus reseñas, usando el modelo de sentimiento del primer parcial como herramienta, y
devuelve un informe verificable (porcentajes, quejas y fortalezas por aspecto con citas, resumen y
plan de mejora).

Patrones: **Tool use**, **Prompt chaining** y **Paralelización**. Diseño completo en
[PLAN.md](PLAN.md).

> Estado: en construcción (fase F0 · base).

## Puesta en marcha

Requiere Python 3.10 o superior, una llave de Anthropic y la API de sentimiento del primer parcial
corriendo en `http://localhost:8000`.

```bash
python -m venv .venv
.venv\Scripts\activate            # en Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # y pega tu llave en ANTHROPIC_API_KEY
```

## Las tres aplicaciones (web)

| App | Puerto | Cómo se levanta |
|---|---|---|
| API de sentimiento (primer parcial) | 8000 | En `sentimientoAnalisisv6`: `python -m uvicorn api.main:app` |
| API del agente (este repo) | 8001 | Aquí: `python -m uvicorn api:app --port 8001` |
| Frontend (proyecto base + pestaña «Agente») | 5173 | En `sentimientoAnalisisv6/frontend`: `npm install` y `npm run dev` |

Abrir `http://localhost:5173` → pestaña **Agente**. El proxy de Vite manda `/agente` a :8001.
La API del agente expone:

- `POST /agente` (consulta → respuesta + detalle de la ejecución)
- `GET /agente/ejecuciones` (registro)
- `GET /agente/salud`

El componente de la pestaña está copiado como referencia en [frontend/](frontend/).

## Uso por consola

Con la API de sentimiento del primer parcial corriendo (`python -m uvicorn api.main:app` en ese
proyecto):

```bash
python main.py                                    # demo: conversación con los casos del PLAN
python main.py "¿Cómo está Mangos Restaurante?"   # una consulta
python main.py --chat                             # conversación libre (Enter vacío para salir)
python main.py --sin-traza                        # solo las respuestas, sin los pasos
```

Cada consulta deja una línea en `salidas/ejecuciones.jsonl` (ruta, API, pasos, compuertas, costo
y errores), también las que fallan.

## Pruebas

```bash
pytest
```

No usan red ni llave: el modelo se reemplaza por `ClienteGuion` y la API por un doble.
Los 8 casos de prueba del enunciado están en `pruebas/test_casos_agente.py` y se explican en
[docs/casos_de_prueba.md](docs/casos_de_prueba.md).

Evaluación en vivo del decisor (usa la llave; ≈ USD 0.005 por pasada de 28 frases):

```bash
python evaluacion/evaluar_decisor.py --veces 3
```

## Atribución

La carpeta `comun/` (cliente del modelo, herramientas, traza y doble de prueba) se copió del
repositorio del curso «Patrones de diseño agénticos». El código propio está en `agente/`.
