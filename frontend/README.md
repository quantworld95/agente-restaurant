# Frontend del agente

La pestaña **«Agente»** vive en el frontend del proyecto base (`sentimientoAnalisisv6/frontend`),
junto a las pestañas del primer parcial, así que hay una sola aplicación web. Esta carpeta tiene:

- [pestana-agente.patch](pestana-agente.patch): **el parche que agrega la pestaña** al proyecto
  base en la versión `entrega-final` (commit `ac38de8`). Se generó con
  `git diff entrega-final feature/pestana-agente -- frontend` y se probó con `git apply --check`.
- [Agente.jsx](Agente.jsx) y [InformeAgente.jsx](InformeAgente.jsx): **copias de referencia** de
  los dos componentes, para leer el código desde este repositorio. Aquí no se ejecutan.

## Cómo aplicar el parche

Desde la carpeta del proyecto base:

```bash
git checkout entrega-final
git apply <ruta>/agente-restaurant/frontend/pestana-agente.patch
cd frontend && npm install && npm run dev
```

## Qué cambia el parche

| Archivo en el proyecto base | Qué se agregó |
|---|---|
| `src/components/Agente.jsx` | La pestaña: chat, botones para el nombre ambiguo, progreso, detalle de cada ejecución y registro |
| `src/components/InformeAgente.jsx` | El informe dibujado con colores a partir de `respuesta.datos`. Tiene barra de sentimiento, quejas y elogios por aspecto, quejas en rojo, fortalezas en verde, plan en azul y comparación con medallas |
| `src/App.jsx` | La pestaña en la lista `PESTANAS` y el indicador «Agente conectado» |
| `src/api.js` | `consultarAgente`, `obtenerEjecuciones`, `obtenerEstadoAgente` |
| `vite.config.js` | Proxy `/agente` → `http://127.0.0.1:8001` |
| `src/index.css` | Estilos del chat y del informe (`inf-*`) |
| `package.json`, `package-lock.json` | `react-markdown` y `remark-gfm`, para los textos que no son informe |

La memoria de la conversación vive en el componente. Con cada consulta se envían el historial
(últimos 6 turnos) y el `pendiente`; la API del agente no guarda la conversación.
