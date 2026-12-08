# Analista de reputación

Agente de IA para **dueños de restaurantes**. Analiza la reputación de uno o dos restaurantes a
partir de sus reseñas y devuelve un informe verificable con:

- porcentajes de sentimiento;
- quejas y fortalezas por aspecto, con citas;
- un resumen;
- un plan de mejora.

Usa como herramienta el modelo de sentimiento del primer parcial.

Patrones: **Tool use**, **Prompt chaining** y **Paralelización**. El diseño completo está en
[PLAN.md](PLAN.md), el informe técnico en [docs/informe.md](docs/informe.md) y los casos de
prueba en [docs/casos_de_prueba.md](docs/casos_de_prueba.md).

## Proyecto base

El agente se apoya en el proyecto del primer parcial, del que usa la API de sentimiento y el
frontend. El repositorio `pauldev-ux/analisis-sentimiento-resenas` contiene el proyecto
`sentimientoAnalisisv6` (el análisis de sentimiento del primer parcial):

| | |
|---|---|
| Repositorio | [pauldev-ux/analisis-sentimiento-resenas](https://github.com/pauldev-ux/analisis-sentimiento-resenas) |
| Versión usada | tag **`entrega-final`**, commit `ac38de8` («Merge pull request #17 ajustes-finales de documentacion») |
| Qué se usa | De la API (:8000): `GET /restaurantes` (catálogo), `GET /restaurantes/{id}` (reseñas), `POST /predict/batch` (clasificación) y `GET /health`. Del frontend React, al que se le agrega la pestaña «Agente» |

El agente **no modifica** el modelo ni la API del proyecto base: los llama por HTTP. El único
cambio en ese repositorio es la pestaña «Agente» del frontend. Viene como parche en
[frontend/pestana-agente.patch](frontend/pestana-agente.patch); ver [Ejecución](#ejecución).

## Estructura del código

```text
agente/        código propio del agente
  agente.py          orquestador: valida, resuelve el pendiente, decide, llama la herramienta, tope de llamadas
  decisor.py         Tool use: una llamada a Haiku que elige analizar_reputacion o responde
  herramientas_reputacion.py   la herramienta: busca el restaurante, maneja el ambiguo y llama la API
  servicio_sentimiento.py      cliente HTTP de la API de sentimiento (:8000)
  extractores.py     Paralelización: 6 extractores por aspecto (asyncio + semáforo) y caché
  agregador.py       cuenta quejas y elogios por aspecto en código
  compuertas.py      verifica hallazgos (cita literal, recuento, mínimo de menciones) y el plan
  cadena.py          Prompt chaining: motor de pasos con compuertas
  pasos_reputacion.py   pasos: extraer → hallazgos → priorizar → plan → resumen → informe
  plantilla.py       informe en Markdown y en datos estructurados para la web
  validacion.py, modelos_reputacion.py, auditoria.py, config.py
comun/         copiado del repositorio del curso (cliente LLM, herramientas, traza, doble de prueba)
api.py         API del agente (FastAPI, :8001)
main.py        uso por consola
pruebas/       226 pruebas con pytest, sin red ni llave
evaluacion/    evaluación en vivo del decisor
docs/          casos de prueba y diagramas
frontend/      parche y copia de referencia de la pestaña «Agente»
```

## Requisitos previos

- Python 3.10 o superior para este repositorio. El proyecto base pide 3.11.
- Node.js 18 o superior y npm, para el frontend.
- Una llave de la API de Anthropic.
- El proyecto base clonado en la versión `entrega-final`, instalado y con el modelo entrenado.
  Esto se hace con `python -m src.models.train`; sin modelo, su API usa un modelo de prueba.

## Instalación

```bash
git clone https://github.com/quantworld95/agente-restaurant.git
cd agente-restaurant
python -m venv .venv
.venv\Scripts\activate            # en Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # en Linux/Mac: cp .env.example .env
```

## Configuración

Variables del archivo `.env`. El archivo no se sube a git; solo se sube `.env.example`.

| Variable | Valor por defecto | Para qué |
|---|---|---|
| `ANTHROPIC_API_KEY` | (obligatoria) | Llave de la API de Anthropic |
| `MODELO` | `claude-sonnet-5-5` | Modelo del plan de mejora |
| `MODELO_RAPIDO` | `claude-haiku-5-5` | Decisor, extractores y resumen |
| `ESFUERZO` | `medium` | Nivel de esfuerzo del modelo |
| `URL_API_SENTIMIENTO` | `http://localhost:8000` | Dónde corre la API del proyecto base |

Los límites del agente están en [agente/config.py](agente/config.py):

| Constante | Valor | Qué limita |
|---|---|---|
| `MAX_CARACTERES` | 500 | Largo del mensaje del dueño |
| `MAX_TURNOS` | 6 | Turnos de historial que se envían al decisor |
| `MAX_RESTAURANTES` | 2 | Restaurantes por consulta (uno o una comparación) |
| `MAX_LLAMADAS_LLM` | 15 | Tope de llamadas al modelo por consulta |
| `TIMEOUT_API_S` | 10 | Espera máxima a la API de sentimiento (segundos) |
| `MAX_PARALELO` | 6 | Extractores en paralelo |
| `MIN_MENCIONES` | 2 | Menciones mínimas para aceptar un hallazgo |
| `UMBRAL_DIFERENCIA` | 10 | Puntos de diferencia para declarar ganador en una comparación |

## Ejecución

Se levantan tres aplicaciones, en este orden:

| # | App | Puerto | Dónde y cómo |
|---|---|---|---|
| 1 | API de sentimiento (proyecto base) | 8000 | En el proyecto base: `python -m uvicorn api.main:app` |
| 2 | API del agente (este repo) | 8001 | Aquí: `python -m uvicorn api:app --port 8001` |
| 3 | Frontend (proyecto base + pestaña «Agente») | 5173 | En `frontend/` del proyecto base: `npm run dev` |

### Agregar la pestaña «Agente» al proyecto base (una sola vez)

Desde la carpeta del proyecto base:

```bash
git checkout entrega-final
git apply <ruta>/agente-restaurant/frontend/pestana-agente.patch
cd frontend && npm install
```

El parche agrega dos componentes, `Agente.jsx` e `InformeAgente.jsx`. También cambia `App.jsx`,
`api.js`, `index.css` y `vite.config.js` (proxy de `/agente` a :8001), y agrega dos dependencias:
`react-markdown` y `remark-gfm`. El detalle está en [frontend/README.md](frontend/README.md).

Luego abrir `http://localhost:5173` y entrar a la pestaña **Agente**. Arriba aparece el indicador
«Agente conectado».

### API del agente

- `POST /agente`: consulta. Devuelve la respuesta, los datos del informe y el detalle de la
  ejecución.
- `GET /agente/ejecuciones?ultimas=N`: registro de las últimas ejecuciones.
- `GET /agente/salud`: estado del agente y de la API de sentimiento.

### Uso por consola

Con la API de sentimiento corriendo:

```bash
python main.py                                    # demo: conversación con los casos del PLAN
python main.py "¿Cómo está Mangos Restaurante?"   # una consulta
python main.py --chat                             # conversación libre (Enter vacío para salir)
python main.py --sin-traza                        # solo las respuestas, sin los pasos
```

Cada consulta deja una línea en `salidas/ejecuciones.jsonl`, también las que fallan. La línea
guarda la ruta, la API, los pasos, las compuertas, el costo y los errores.

### Problemas comunes en Windows

- Si `uvicorn` no se reconoce, usar `python -m uvicorn …` con el entorno virtual activado.
- Si después de aplicar el parche la pestaña se ve sin colores, detener `npm run dev` y volver a
  levantarlo.
- Si la pestaña dice «Agente desconectado», revisar que la API del agente esté en :8001.
- Si el agente responde que el servicio de sentimiento no está disponible, revisar la API en :8000.

## Pruebas

```bash
pytest
```

Las pruebas no usan red ni llave: el modelo se reemplaza por `ClienteGuion` y la API por un
doble. Los 8 casos de prueba del enunciado están en `pruebas/test_casos_agente.py` y se explican
en [docs/casos_de_prueba.md](docs/casos_de_prueba.md).

La evaluación en vivo del decisor usa la llave y cuesta unos USD 0.005 por pasada de 28 frases:

```bash
python evaluacion/evaluar_decisor.py --veces 3
```

## Historial de autoría

El historial completo está en git (`git log`). Los commits siguen
[Conventional Commits](https://www.conventionalcommits.org/es/) y llevan al final la fase del
[PLAN.md](PLAN.md):

| Fase | Contenido |
|---|---|
| F0 | Base del proyecto, `comun/` y configuración |
| F1 | Cliente de la API de sentimiento |
| F2 | Esquemas Pydantic y validación de la entrada |
| F3 | Herramienta `analizar_reputacion` y decisor (Tool use) |
| F4 | Extractores en paralelo y agregador (Paralelización) |
| F5 | Compuertas de verificación |
| F6 | Cadena de pasos, plan, resumen e informe (Prompt chaining) |
| F7 | Orquestador, tope, caché, auditoría y consola |
| F8 | Matriz de casos de prueba y evaluación del decisor |
| F9 | API del agente y pestaña «Agente» en el frontend |
| F10 | Documentación de entrega |

- **Autora:** Josefine Nataly Condori Verbo.
- **Código de terceros:** la carpeta `comun/` se copió del repositorio del curso «Patrones de
  diseño agénticos». El código propio está en `agente/`, `api.py`, `main.py`, `pruebas/`,
  `evaluacion/` y en la pestaña del frontend.
- **Uso de asistente de IA:** el desarrollo se hizo con ayuda de Claude Code. Los commits en los
  que participó lo indican con la línea `Co-Authored-By: Claude`.
