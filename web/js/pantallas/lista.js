// 4. Lista corta: el orden de impacto del motor (el mismo del mensaje de las 18:15), con el criterio que separa cada
// línea de la siguiente y sus valores. La vista no reordena ni recalcula.
import { html, icono, lista, obj, etiquetaEstado, capital } from '../nucleo.js';

const CRITERIOS = [
  ['plazo', 'Vence antes', 'Si el plazo pasa, la opción desaparece. Plazo = inicio − tiempo de reacción de la variable.'],
  ['reserva', 'Sin reserva primero', 'Con reserva la cuadrilla no se para.'],
  ['holgura', 'Menor holgura', 'Holgura 0 es ruta crítica.'],
  ['sucesoras', 'Más sucesoras', 'El efecto cascada (arrastre).'],
  ['hh', 'Más horas-hombre', 'trabajadores × 8 h × min(1, jornadas), la misma fórmula en todo el producto; una línea, como mucho una jornada de la cuadrilla.'],
  ['tarea', 'Código', 'Para que sea reproducible.'],
];

function chip(k, etiqueta, valor, decisivo) {
  return html`<span class="val-chip ${decisivo === k ? 'decisivo' : ''}"><span class="k">${etiqueta}</span> ${valor}</span>`;
}

function escala(i) {
  if (!i.escala_texto || i.escala_texto === 'venció') return '';
  if (i.escala_texto === 'ya escalada') return ' · ya escalada';
  return ` · escala ${i.escala_texto}`;
}

function marcaMensaje(i) {
  const m = i.en_mensaje;
  if (!m) return '';
  if (m.posicion && m.igual) return html`<span class="tag" title="Mismo lugar que en el WhatsApp de las ${m.hora}">${icono('doble')} ${m.posicion}.º también en el WhatsApp</span>`;
  if (m.posicion) return html`<span class="tag plazo" title="El orden se recalcula con cada respuesta">En el WhatsApp de las ${m.hora} iba ${m.posicion}.º</span>`;
  if (m.fuera_del_tope) return html`<span class="tag">En la lista completa (el WhatsApp trae las primeras)</span>`;
  return html`<span class="tag plazo" title="Llegó después del envío de las ${m.hora}">Nueva: apareció después del envío de las ${m.hora}</span>`;
}

// «No hay un día … en que pase la receta: sábado: …; lunes: … Conviene esperar …»: en la línea, la primera y la última
// frase; el detalle día por día queda al pasar el mouse.
function sinFechaCorto(t) {
  const s = String(t || '');
  const i = s.indexOf(':');
  const fin = s.lastIndexOf('Conviene');
  if (i < 0 || fin < 0 || fin < i) return s;
  return `${s.slice(0, i)}. ${s.slice(fin)}`;
}

// Lo que el WhatsApp de las 18:15 agrega después de las líneas (lista.lista_priorizada del motor). Así la pantalla y el
// mensaje dicen lo mismo: lo que ya se puede reprogramar, lo que está en riesgo por arrastre y lo que falta confirmar.
function extras(v) {
  const x = obj(v.lista_extras);
  const rep = lista(x.reprogramables), arr = lista(x.arrastre), conf = lista(x.por_confirmar);
  if (!rep.length && !arr.length && !conf.length) return '';
  const minus = (s) => (s ? s[0].toLowerCase() + s.slice(1) : s);
  const t = (r, k = 0) => html`${k ? minus(r.descripcion) : capital(r.descripcion)} <span class="mono xs muted">${r.tarea}</span>${r.dia ? html`<span class="xs muted"> · ${r.dia}</span>` : ''}`;
  const unir = (rs, f) => rs.map((r, k) => html`${k ? (k === rs.length - 1 ? ' y ' : ', ') : ''}${f(r, k)}`);
  return html`<div class="extras-lista">
    <div class="xs muted extras-t">También en el mensaje, después de las líneas</div>
    ${rep.length ? html`<div>${icono('manana')} <b>Ya se puede reprogramar:</b> ${unir(rep, (r, k) => html`${t(r, k)}, llegó ${r.material}${r.origen ? ` (${r.origen})` : ''}`)}. La nueva fecha la decide el jefe de terreno.</div>` : ''}
    ${arr.length ? html`<div>${icono('flecha')} <b>En riesgo por arrastre</b> (su tarea previa tiene una restricción): ${unir(arr, t)}.</div>` : ''}
    ${conf.length ? html`<div>${icono('info')} <b>Por confirmar con el capataz</b> (falta el cierre de su tarea previa): ${unir(conf, t)}.</div>` : ''}
  </div>`;
}

export default {
  id: 'lista', titulo: 'Lista corta', icono: 'lista',
  bajada: 'Qué atiende primero el jefe de terreno: orden lexicográfico por impacto, calculado por código y explicable en una línea.',
  cuenta(v) { const n = lista(v?.lista_corta).length; return n ? { n } : null; },
  render(v) {
    const items = lista(v.lista_corta);
    const delMotor = items.some((i) => i.fuente === 'motor');
    const hora = v.lista_enviada ? String(v.lista_enviada).slice(11, 16) : null;
    // Diferencias con el WhatsApp ya enviado: líneas nuevas, líneas que salieron (se resolvieron) y líneas que se movieron.
    const env = obj(v.lista_enviada_detalle);
    const ahoraIds = new Set(items.map((i) => lista(i.tareas).slice().sort().join(',')));
    const nuevas = items.filter((i) => i.en_mensaje && !i.en_mensaje.posicion && !i.en_mensaje.fuera_del_tope);
    const salieron = lista(env.lineas).filter((x) => !ahoraIds.has(lista(x.tareas).slice().sort().join(',')));
    const movidas = items.filter((i) => i.en_mensaje && i.en_mensaje.posicion && !i.en_mensaje.igual);
    const partes = [];
    if (nuevas.length) partes.push(`entr${nuevas.length === 1 ? 'ó una línea nueva' : `aron ${nuevas.length} líneas nuevas`} (${nuevas.map((i) => lista(i.tareas).join(', ')).join('; ')})`);
    if (salieron.length) partes.push(`sali${salieron.length === 1 ? 'ó una línea' : `eron ${salieron.length} líneas`} porque se resolvi${salieron.length === 1 ? 'ó' : 'eron'} (${salieron.map((x) => lista(x.tareas).join(', ')).join('; ')})`);
    if (movidas.length && !nuevas.length && !salieron.length) partes.push(`cambió el orden de ${movidas.length} línea${movidas.length === 1 ? '' : 's'}`);
    else if (movidas.length) partes.push('las demás se corren de lugar');
    return html`
      <div class="criterios">${CRITERIOS.map(([k, t, d], i) => html`<div class="criterio"><span class="n">${i + 1}</span><b>${t}</b><span>${d}</span></div>`)}</div>
      <div class="aviso">${icono('info')}<div><b>Orden lexicográfico:</b> se compara por el criterio 1; solo si empatan se mira el 2, y así. En cada línea está marcado el criterio que la separa de la siguiente.
        El plazo depende de la variable: un material que tarda días en llegar vence antes que un subcontrato que se confirma en horas, aunque su tarea parta después.
        La reserva protege <b>el día de una cuadrilla</b>; este orden protege <b>el tiempo del jefe de terreno</b> antes de que venza el plazo.</div></div>
      <section class="card">
        <div class="card-h"><h3>Para el jefe de terreno</h3><span class="sub">${hora ? `enviada por WhatsApp a las ${hora}` : 'sale a las 18:15'}${delMotor ? ' · el mismo cálculo que arma el mensaje' : ''}</span>
          <div class="der"><span class="small muted">Una línea por cuadrilla y día</span></div></div>
        ${hora && partes.length ? html`<div class="aviso" style="margin:0 1rem .6rem">${icono('reloj')}<div>El orden se recalcula con cada respuesta. Desde el envío de las ${hora} ${partes.join('; ')}. El WhatsApp muestra el orden de esa hora; esta pantalla, el orden de ahora, con el mismo cálculo.</div></div>` : ''}
        <div>${items.length ? items.map((i) => {
          const cr = obj(i.criterio);
          return html`<div class="linea">
            <div class="pos">${i.posicion}</div>
            <div>
              <div class="fila" style="gap:.45rem;flex-wrap:wrap"><span class="pill ${i.estado_vista || 'gris'}"><span class="dot"></span>${etiquetaEstado(i.estado_vista)}</span><span class="small muted">${capital(i.dia)}${i.cuadrilla ? ' · ' + i.cuadrilla : ''}${i.capataz ? ' · ' + i.capataz : ''}</span>${marcaMensaje(i)}</div>
              <h4 style="margin-top:.3rem">${capital(i.descripcion)}${i.motivo ? html`<span class="muted" style="font-weight:500">: ${i.motivo}</span>` : ''}</h4>
              <div class="small muted" style="margin-top:.15rem">${lista(i.variables).join(' · ')} — ${lista(i.detalles).slice(0, 2).join(' ')}</div>
              <div class="vals">
                ${chip('plazo', i.plazo_texto === 'venció' ? 'Plazo' : 'Vence', `${i.plazo_texto === 'venció' ? `venció (${String(i.plazo || '').slice(11, 16)})` : i.plazo_texto}${escala(i)}`, cr.clave)}
                ${chip('reserva', 'Reserva', i.reserva ? i.reserva : 'no tiene', cr.clave)}
                ${chip('holgura', 'Holgura', `${i.holgura} d`, cr.clave)}
                ${chip('sucesoras', 'Sucesoras', i.sucesoras, cr.clave)}
                ${chip('hh', 'En riesgo', `${String(i.hh ?? '—').replace('.', ',')} HH`, cr.clave)}
                ${chip('tarea', 'Código', lista(i.tareas).join(', ') || i.tarea, cr.clave)}
              </div>
              ${cr.frase ? html`<div class="por-que-pos">${icono('flecha')}<span><b>${cr.indice ? `Criterio ${cr.indice} · ` : ''}${cr.nombre}.</b> ${cr.frase}</span></div>` : ''}
              <div class="xs muted" style="margin-top:.35rem">${lista(i.responsables).length ? `Le toca responder a: ${lista(i.responsables).join(', ')}` : ''}${lista(i.estados).length ? ` · estado: ${lista(i.estados).map(etiquetaEstado).join(', ')}` : ''}</div>
            </div>
            <div class="acciones">
              ${i.reserva && i.aceptada ? html`<span class="pill ok"><span class="dot"></span>Reserva ${i.reserva} aceptada</span>` : ''}
              ${i.reserva && !i.aceptada && lista(i.tareas).length === 1 ? html`<button class="btn peq ok" data-accion="aceptar_reserva" data-cuerpo='${JSON.stringify({ tarea_id: i.tarea, persona: 'PER-JT' })}' data-ok="Reserva aceptada por el jefe de terreno: el agente le avisa al capataz; queda en el plan de mañana y en el paquete para el programa.">${icono('ok')} Aceptar reserva ${i.reserva}</button>` : ''}
              ${i.sugerencia && !i.sugerencia.fecha && i.sugerencia.sin_fecha ? html`<span class="xs muted" style="max-width:22rem" title="${i.sugerencia.sin_fecha}">${sinFechaCorto(i.sugerencia.sin_fecha)}</span>` : ''}
              ${i.sugerencia && i.sugerencia.fecha ? html`<button class="btn peq" data-accion="reprogramar" data-cuerpo='${JSON.stringify({ tarea_id: i.tarea, fecha: i.sugerencia.fecha, persona: 'PER-JT' })}' data-ok="Reprogramación propuesta: queda pendiente en «Cambios al programa» hasta que el jefe de terreno la apruebe." title="${lista(i.sugerencia.descartes).join(' · ')}">${icono('manana')} Proponer mover al ${i.sugerencia.dia} ${i.sugerencia.fecha.slice(8, 10)}</button>` : ''}
              <button class="btn peq suave" data-cajon="tarea:${i.tarea}">${icono('ojo')} Ver chequeos</button>
            </div>
          </div>`;
        }) : html`<div class="vacio">${icono('lista')}<div>Nada que ordenar todavía. La lista sale a las 18:15, después de la revisión de la tarde.</div></div>`}</div>
        ${extras(v)}
      </section>`;
  },
};
