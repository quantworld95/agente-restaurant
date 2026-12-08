// Pestaña «Agente»: chat con el Analista de reputación (proyecto final, API en :8001).
// La memoria de la conversación vive aquí: el historial (últimos 6 turnos) y el `pendiente`
// (opciones de un nombre ambiguo) viajan con cada consulta; el backend no guarda nada.
import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { consultarAgente, obtenerEjecuciones } from '../api'
import InformeAgente from './InformeAgente'

const MAX_CARACTERES = 500
const MAX_TURNOS = 6

const EJEMPLOS = [
  '¿Cómo está la reputación de Mangos Restaurante?',
  '¿De qué se quejan en Cala Restaurante?',
  'Compara Mangos Restaurante con Cala Restaurante en atención',
]

// Lo que hace el agente mientras se espera (la API responde todo al final)
const PASOS = [
  'Entendiendo la pregunta…',
  'Clasificando las reseñas con el modelo de sentimiento…',
  'Extractores por aspecto trabajando en paralelo…',
  'Verificando que cada cita esté en su reseña…',
  'Preparando el plan de mejora…',
  'Redactando el resumen…',
]

export default function Agente() {
  const [mensajes, setMensajes] = useState([]) // {rol: 'dueno'|'agente', texto, respuesta?, falla?}
  const [entrada, setEntrada] = useState('')
  const [pendiente, setPendiente] = useState(null)
  const [cargando, setCargando] = useState(false)
  const [verRegistro, setVerRegistro] = useState(false)
  const final = useRef(null)

  // Con llaves: el efecto no debe devolver nada (scrollIntoView devuelve una Promise en Chrome reciente)
  useEffect(() => {
    final.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [mensajes, cargando])

  async function enviar(texto) {
    if (cargando) return
    // Memoria corta: solo turnos reales (no las fallas de conexión), con tope
    const historial = mensajes
      .filter((m) => !m.falla)
      .slice(-MAX_TURNOS)
      .map(({ rol, texto }) => ({ rol, texto }))
    setMensajes((m) => [...m, { rol: 'dueno', texto }])
    setEntrada('')
    setCargando(true)
    try {
      const respuesta = await consultarAgente({ mensaje: texto, historial, pendiente })
      setPendiente(respuesta.pendiente)
      setMensajes((m) => [...m, { rol: 'agente', texto: respuesta.markdown, respuesta }])
    } catch {
      setMensajes((m) => [...m, {
        rol: 'agente',
        falla: true,
        texto: 'No pude conectar con el agente. Verifique que su API esté corriendo en el puerto 8001.',
      }])
    } finally {
      setCargando(false)
    }
  }

  function nuevaConversacion() {
    setMensajes([])
    setPendiente(null)
    setEntrada('')
  }

  const largo = entrada.length > MAX_CARACTERES

  return (
    <section className="agente">
      <div className="tarjeta">
        <h2>Analista de reputación</h2>
        <p className="ayuda">
          Pregunte cómo ven los clientes a su restaurante o compárelo con otro. El agente clasifica las
          reseñas con el modelo de sentimiento, extrae quejas y fortalezas por aspecto con citas verificadas
          y propone un plan de mejora.
        </p>
        {mensajes.length === 0 && (
          <div className="ejemplos">
            Ejemplos:
            {EJEMPLOS.map((e) => (
              <button key={e} className="chip" onClick={() => enviar(e)}>{e}</button>
            ))}
          </div>
        )}
      </div>

      <div className="chat">
        {mensajes.map((m, i) => (
          <Mensaje key={i} mensaje={m} onElegir={enviar} activo={i === mensajes.length - 1 && !cargando} />
        ))}
        {cargando && <Progreso />}
        <div ref={final} />
      </div>

      <div className="caja-mensaje">
        <textarea
          value={entrada}
          onChange={(e) => setEntrada(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && entrada.trim() && !largo) {
              e.preventDefault()
              enviar(entrada.trim())
            }
          }}
          placeholder={pendiente ? 'Indique el número o el nombre del restaurante…' : 'Escriba su pregunta…'}
          rows={2}
          disabled={cargando}
        />
        <div className="acciones">
          <button className="primario" onClick={() => enviar(entrada.trim())} disabled={cargando || !entrada.trim() || largo}>
            {cargando ? 'Analizando…' : 'Enviar'}
          </button>
          <span className={`contador ${largo ? 'excedido' : ''}`}>{entrada.length} / {MAX_CARACTERES}</span>
          <span className="separador" />
          <button className="chip" onClick={nuevaConversacion} disabled={cargando}>Nueva conversación</button>
          <button className="chip" onClick={() => setVerRegistro((v) => !v)}>
            {verRegistro ? 'Ocultar registro' : 'Ver registro'}
          </button>
        </div>
      </div>

      {verRegistro && <Registro actualizarCon={mensajes.length} />}
    </section>
  )
}

// Una burbuja del chat. Si la respuesta trae `datos`, el informe se dibuja con colores;
// si no (saludo, pregunta, error), se muestra el texto.
function Mensaje({ mensaje, onElegir, activo }) {
  if (mensaje.rol === 'dueno') {
    return <div className="burbuja dueno">{mensaje.texto}</div>
  }
  const r = mensaje.respuesta
  const clase = mensaje.falla || r?.tipo === 'error' ? 'error' : r?.tipo === 'informe_parcial' ? 'parcial' : ''
  return (
    <div className={`burbuja agente ${clase} ${r?.datos ? 'con-informe' : ''}`}>
      {r?.datos ? <InformeAgente datos={r.datos} /> : r?.pendiente ? (
        <Opciones pendiente={r.pendiente} activo={activo} onElegir={onElegir} />
      ) : (
        <div className="markdown">
          {clase === 'error' && <span className="icono-error">⚠</span>}
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{mensaje.texto}</ReactMarkdown>
        </div>
      )}
      {r && <Detalle ejecucion={r.ejecucion} />}
    </div>
  )
}

// Nombre ambiguo: cada opción es un botón grande con su distrito
function Opciones({ pendiente, activo, onElegir }) {
  return (
    <div className="opciones-ambiguo">
      <p>🔎 Encontré varios restaurantes con «<b>{pendiente.nombre_ambiguo}</b>». ¿A cuál se refiere?</p>
      <div className="opciones">
        {pendiente.opciones.map((o, i) => (
          <button key={o.id} className="opcion" onClick={() => onElegir(o.nombre)} disabled={!activo}>
            <span className="opcion-numero">{i + 1}</span>
            <span><b>{o.nombre}</b>{o.distrito && <small>📍 {o.distrito}</small>}</span>
          </button>
        ))}
      </div>
      {activo && <p className="vacio">También puede escribir el número o el nombre.</p>}
    </div>
  )
}

// Progreso mientras el agente trabaja: los pasos de la cadena, con ✓ en los ya pasados
function Progreso() {
  const [paso, setPaso] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setPaso((p) => Math.min(p + 1, PASOS.length - 1)), 4000)
    return () => clearInterval(t)
  }, [])
  return (
    <div className="burbuja agente progreso">
      {PASOS.map((texto, i) => (
        <div key={texto} className={i < paso ? 'hecho' : i === paso ? 'actual' : 'pendiente'}>
          {i < paso ? '✓' : i === paso ? <span className="girando">◐</span> : '○'} {texto}
        </div>
      ))}
    </div>
  )
}

const ms = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)} s` : `${n} ms`)

function paralelo(p) {
  const partes = [
    p.extractores
      ? `${p.extractores} extractores en ${ms(p.ms_paralelo)} (en serie: ${ms(p.ms_suma_individual)})`
      : 'sin extraer',
  ]
  if (p.extractores_fallidos?.length) partes.push(`${p.extractores_fallidos.length} fallidos`)
  if (p.desde_cache?.length) partes.push(`desde caché: ${p.desde_cache.join(', ')}`)
  return partes.join(' · ')
}

// Detalle de una ejecución (lo mismo que la línea de auditoría): ruta, API, cadena, compuertas, costo
function Detalle({ ejecucion: e }) {
  if (!e) return null
  const d = e.decision ?? {}
  const c = e.compuertas ?? {}
  const p = e.paralelo ?? {}
  const filas = [
    ['🧭 Ruta', d.ruta ? `${d.ruta} (${d.origen})${d.foco && d.foco !== 'general' ? ` · foco ${d.foco}` : ''}` : `entrada ${e.entrada?.validacion}`],
    e.salida?.motivo && ['🏷 Motivo', e.salida.motivo],
    e.api?.length > 0 && ['🔧 API', e.api.map((a) => `${a.endpoint} ${a.ok ? '✓' : '✗'} ${ms(a.ms)} (${a.resumen})`).join(' · ')],
    e.cadena?.length > 0 && ['⛓ Cadena', e.cadena.map((s) => `${s.paso}${s.ms >= 100 ? ` ${ms(s.ms)}` : ''}`).join(' → ')],
    p.extractores !== undefined && ['⚡ Paralelo', paralelo(p)],
    c.hallazgos !== undefined && ['🛡 Compuertas', `${c.hallazgos} hallazgos · ${c.descartes?.length ?? 0} citas descartadas · ${c.acciones_plan} acciones válidas${c.corte ? ` · corte: ${c.corte}` : ''}`],
    ['💰 Costo', `${e.costo?.llamadas_modelo ?? 0} llamadas al modelo · USD ${(e.costo?.costo_usd ?? 0).toFixed(4)} · ${e.segundos} s`],
    e.errores?.length > 0 && ['❌ Errores', e.errores.join(' · ')],
  ].filter(Boolean)
  return (
    <details className="detalle">
      <summary>Detalle de la ejecución <code>{e.id_ejecucion}</code></summary>
      <dl>
        {filas.map(([k, v]) => (
          <div key={k}><dt>{k}</dt><dd>{v}</dd></div>
        ))}
      </dl>
    </details>
  )
}

// Registro de ejecuciones (auditoría del agente): se actualiza tras cada mensaje
function Registro({ actualizarCon }) {
  const [datos, setDatos] = useState(null)
  const [error, setError] = useState('')
  const cargar = () => obtenerEjecuciones(20).then((d) => { setDatos(d); setError('') }).catch((e) => setError(e.message))
  useEffect(() => { cargar() }, [actualizarCon])

  return (
    <div className="tarjeta">
      <h3>Registro de ejecuciones (últimas 20) <button className="chip" onClick={cargar}>Actualizar</button></h3>
      {error && <p className="mensaje-error">⚠ {error}</p>}
      {datos && datos.total === 0 && <p className="vacio">Todavía no hay ejecuciones.</p>}
      {datos && datos.total > 0 && (
        <table>
          <thead>
            <tr><th>Hora</th><th>Mensaje</th><th>Resultado</th><th>Llamadas</th><th>USD</th><th>Errores</th></tr>
          </thead>
          <tbody>
            {datos.ejecuciones.map((e) => (
              <tr key={e.id_ejecucion}>
                <td>{e.fecha.slice(11)}</td>
                <td>{e.entrada.mensaje.slice(0, 50) || <em>(vacío)</em>}</td>
                <td>{e.salida.tipo}{e.salida.motivo ? ` · ${e.salida.motivo}` : ''}</td>
                <td>{e.costo.llamadas_modelo}</td>
                <td>{e.costo.costo_usd.toFixed(4)}</td>
                <td>{e.errores.length || ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
