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
