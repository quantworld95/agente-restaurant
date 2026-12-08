// Informe del Analista de reputación dibujado con colores, a partir de `respuesta.datos`.
// Rojo = quejas / negativo · verde = fortalezas / positivo · gris = neutro · azul = plan · amarillo = avisos
import { COLORES } from './Probabilidades'

const ETIQUETAS = { negativo: 'negativo', neutro: 'neutro', positivo: 'positivo' }
const pct = (v) => `${Math.round(v)}%`

export default function InformeAgente({ datos }) {
  if (datos.tipo === 'parcial') return <Parcial datos={datos} />
  if (datos.tipo === 'comparacion') return <Comparacion datos={datos} />
  return <Individual datos={datos} />
}

// ------------------------------------------------------------------ piezas

function Encabezado({ icono, titulo, sub }) {
  return (
    <div className="inf-encabezado">
      <h2>{icono} {titulo}</h2>
      {sub && <span className="inf-sub">{sub}</span>}
    </div>
  )
}

function subRestaurante(r) {
  return `${r.distrito ? `${r.distrito} · ` : ''}${r.resenas} reseñas · modelo ${r.modelo || 'del primer parcial'}`
}

// Barra apilada negativo | neutro | positivo, con la cifra dentro si cabe
export function BarraSentimiento({ porcentajes, etiqueta }) {
  return (
    <div className="inf-sentimiento">
      {etiqueta && <span className="inf-sent-etiqueta">{etiqueta}</span>}
      <div className="inf-barra">
        {Object.keys(ETIQUETAS).map((clase) => (
          porcentajes[clase] > 0 && (
            <div key={clase} style={{ width: `${porcentajes[clase]}%`, background: COLORES[clase] }}
              title={`${ETIQUETAS[clase]}: ${porcentajes[clase].toFixed(1)} %`}>
              {porcentajes[clase] >= 9 && pct(porcentajes[clase])}
            </div>
          )
        ))}
      </div>
    </div>
  )
}

function Leyenda() {
  return (
    <div className="leyenda">
      {Object.keys(ETIQUETAS).map((c) => <span key={c}><i style={{ background: COLORES[c] }} />{ETIQUETAS[c]}</span>)}
    </div>
  )
}

function Resumen({ texto }) {
  return texto ? <div className="inf-resumen"><strong>💬 En pocas palabras</strong><p>{texto}</p></div> : null
}

function Avisos({ avisos }) {
  if (!avisos?.length) return null
  return <div className="inf-avisos">{avisos.map((a) => <div key={a}>⚠ {a}</div>)}</div>
}

// Barras divergentes: quejas hacia la izquierda (rojo), elogios hacia la derecha (verde)
function Aspectos({ aspectos }) {
  const maximo = Math.max(1, ...aspectos.flatMap((a) => [a.quejas, a.elogios]))
  return (
    <div className="inf-seccion">
      <div className="inf-aspectos-cabecera">
        <h3>Por aspecto</h3>
        <span><b className="rojo">◄ quejas</b> · <b className="verde">elogios ►</b></span>
      </div>
      {aspectos.map((a) => (
        <div key={a.aspecto} className={`inf-aspecto ${a.foco ? 'foco' : ''}`}>
          <span className="inf-aspecto-nombre">{a.nombre}{a.foco && <span className="inf-insignia">★ su pregunta</span>}</span>
          {a.sin_datos ? <span className="inf-sin-datos">sin datos (falló el extractor)</span> : (
            <>
              <div className="inf-lado izquierda">
                {a.quejas > 0 && <span className="num rojo">{a.quejas}</span>}
                <div className="inf-tira queja" style={{ width: `${(a.quejas / maximo) * 100}%` }} />
              </div>
              <div className="inf-lado derecha">
                <div className="inf-tira elogio" style={{ width: `${(a.elogios / maximo) * 100}%` }} />
                {a.elogios > 0 && <span className="num verde">{a.elogios}</span>}
              </div>
            </>
          )}
        </div>
      ))}
    </div>
  )
}

function Hallazgos({ titulo, items, tono, vacio }) {
  return (
    <div className="inf-columna">
      <h3 className={tono === 'queja' ? 'rojo' : 'verde'}>{titulo}</h3>
      {items.length === 0 && <p className="vacio">{vacio}</p>}
      {items.map((h) => (
        <div key={h.aspecto} className={`inf-hallazgo ${tono}`}>
          <div className="inf-hallazgo-cabecera">
            <b>{h.nombre}</b>
            {h.n !== undefined && <span className="inf-contador">{h.n} reseñas</span>}
          </div>
          {h.citas.map((c) => <q key={c}>{c}</q>)}
        </div>
      ))}
    </div>
  )
}

function Plan({ plan }) {
  if (!plan?.acciones?.length) return null
  return (
    <div className="inf-seccion">
      <h3 className="azul">🔵 {plan.titulo}</h3>
      {plan.acciones.map((a, i) => (
        <div key={a.aspecto} className="inf-accion">
          <span className="inf-numero">{i + 1}</span>
          <div>
            <div className="inf-accion-aspecto">{a.nombre}</div>
            <p>{a.accion}</p>
            <details><summary>¿Por qué?</summary><p>{a.por_que}</p></details>
          </div>
        </div>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- informes

function Individual({ datos }) {
  const [r] = datos.restaurantes
  const quejas = <Hallazgos key="q" titulo="🔴 Lo que más molesta" items={datos.quejas} tono="queja"
    vacio="No hay quejas respaldadas por al menos dos reseñas." />
  const fortalezas = <Hallazgos key="f" titulo="🟢 Lo que más valoran" items={datos.fortalezas} tono="elogio"
    vacio="No hay fortalezas respaldadas por al menos dos reseñas." />
  return (
    <div className="informe">
      <Encabezado icono="🍽" titulo={r.nombre} sub={subRestaurante(r)} />
      <Resumen texto={datos.resumen} />
      <BarraSentimiento porcentajes={r.porcentajes} />
      <Leyenda />
      <Avisos avisos={datos.avisos} />
      <Aspectos aspectos={datos.aspectos} />
      <div className="inf-columnas">{datos.foco === 'fortalezas' ? [fortalezas, quejas] : [quejas, fortalezas]}</div>
      <Plan plan={datos.plan} />
    </div>
  )
}

const MEJOR = {
  dueno: (c) => <span className="inf-medalla verde">🟢 {c.dueno}</span>,
  otro: (c) => <span className="inf-medalla rojo">🔴 {c.otro}</span>, // malo para el dueño
  parejo: () => <span className="inf-medalla gris">parejo</span>,
  sin_datos: () => <span className="inf-medalla gris">sin datos</span>,
}

function Balance({ lado }) {
  if (lado.balance === null) return <span className="inf-sin-datos">sin datos</span>
  const clase = lado.balance > 0 ? 'verde' : lado.balance < 0 ? 'rojo' : 'gris'
  return (
    <span>
      <b className={clase}>{lado.balance > 0 ? '+' : ''}{lado.balance}</b>
      <small> ({lado.elogios} 👍 / {lado.quejas} 👎)</small>
    </span>
  )
}

function Comparacion({ datos }) {
  const c = datos.comparacion
  const [d, o] = datos.restaurantes
  return (
    <div className="informe">
      <Encabezado icono="⚖" titulo={`${c.dueno} vs ${c.otro}`} sub="balance = elogios − quejas por aspecto" />
      <div className={`inf-veredicto ${c.ganador ? (c.ganador === c.dueno ? 'gana' : 'pierde') : 'parejo'}`}>
        {c.ganador ? '🏆 ' : '⚖ '}{c.veredicto}
      </div>
      <Resumen texto={datos.resumen} />
      <BarraSentimiento porcentajes={d.porcentajes} etiqueta={d.nombre} />
      <BarraSentimiento porcentajes={o.porcentajes} etiqueta={o.nombre} />
      <Leyenda />
      <Avisos avisos={datos.avisos} />

      <div className="inf-seccion">
        <h3>Por aspecto</h3>
        <table className="inf-tabla">
          <thead><tr><th>Aspecto</th><th>{c.dueno}</th><th>{c.otro}</th><th>Mejor</th></tr></thead>
          <tbody>
            {c.filas.map((f) => (
              <tr key={f.aspecto} className={f.foco ? 'foco' : ''}>
                <td>{f.nombre}{f.foco && <span className="inf-insignia">★</span>}</td>
                <td><Balance lado={f.dueno} /></td>
                <td><Balance lado={f.otro} /></td>
                <td>{MEJOR[f.mejor](c)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="inf-columnas">
        <Hallazgos titulo={`🟢 Donde usted gana`} items={c.ventajas} tono="elogio" vacio="Ningún aspecto con ventaja clara." />
        <Hallazgos titulo={`🔴 Donde ${c.otro} es mejor`} tono="queja" vacio="Ningún aspecto con desventaja clara."
          items={c.desventajas.map((x) => ({
            ...x, nombre: `${x.nombre} · ${x.evidencia === 'elogios_otro' ? `lo que elogian de ${c.otro}` : 'sus quejas'}`,
          }))} />
      </div>
      <div className="inf-columnas uno">
        <Hallazgos titulo={`🔴 Principales quejas de ${c.dueno}`} items={datos.quejas} tono="queja"
          vacio="No hay quejas respaldadas por al menos dos reseñas." />
      </div>
      <Plan plan={datos.plan} />
    </div>
  )
}

function Parcial({ datos }) {
  return (
    <div className="informe">
      <Encabezado icono="🍽" titulo={datos.restaurantes.map((r) => r.nombre).join(' vs ')} sub="informe parcial" />
      {datos.restaurantes.map((r) => (
        <BarraSentimiento key={r.id} porcentajes={r.porcentajes}
          etiqueta={datos.restaurantes.length > 1 ? r.nombre : undefined} />
      ))}
      <Leyenda />
      <Avisos avisos={datos.avisos} />
      <div className="inf-parcial">ℹ {datos.mensaje}</div>
    </div>
  )
}
