# Frontend del agente (copia de referencia)

La pestaña **«Agente»** vive en el frontend del proyecto base (`sentimientoAnalisisv6/frontend`),
junto a las pestañas del primer parcial: así hay una sola aplicación web. Este archivo es una
**copia de referencia** de ese componente para revisar el código desde este repositorio; aquí no
se ejecuta.

| Archivo en el proyecto base | Qué se agregó |
|---|---|
| `src/components/Agente.jsx` | La pestaña: chat, botones para el nombre ambiguo, progreso, detalle de cada ejecución y registro (copia: [Agente.jsx](Agente.jsx)) |
| `src/components/InformeAgente.jsx` | El informe dibujado con colores a partir de `respuesta.datos`: barra de sentimiento, quejas y elogios por aspecto, quejas en rojo, fortalezas en verde, plan en azul, comparación con medallas (copia: [InformeAgente.jsx](InformeAgente.jsx)) |
| `src/App.jsx` | La pestaña en la lista `PESTANAS` y el indicador «Agente conectado» |
| `src/api.js` | `consultarAgente`, `obtenerEjecuciones`, `obtenerEstadoAgente` |
| `vite.config.js` | Proxy `/agente` → `http://127.0.0.1:8001` |
| `src/index.css` | Estilos del chat |
| `package.json` | `react-markdown` y `remark-gfm` (para los textos que no son informe) |

La memoria de la conversación vive en el componente: el historial (últimos 6 turnos) y el
`pendiente` se envían con cada consulta; la API del agente no guarda la conversación.
