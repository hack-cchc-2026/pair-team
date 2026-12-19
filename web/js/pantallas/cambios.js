// 8. Cambios al programa: propuestas y aceptados, con descarga del CSV y del XML para MS Project.
import { html, icono, lista, obj, capital } from '../nucleo.js';

const CAMPO = { fecha_inicio: 'Fecha de inicio', alta: 'Alta en el plan', fecha_fin: 'Fecha de término' };
const dia = (s) => new Date(s + 'T12:00').toLocaleDateString('es-CL', { weekday: 'short', day: 'numeric', month: 'short' }).replace(/\./g, '');
// Día y hora: «mar 15 dic · 19:32» (sin el día no se distingue un cambio del martes de uno del miércoles).
const cuando = (x) => (x ? `${dia(String(x).slice(0, 10))} · ${String(x).slice(11, 16)}` : '');
// El motivo, dicho para quien lee el paquete (el mensaje al capataz lo dice en segunda persona) y sin fechas crudas.
function motivoTxt(s) {
  return String(s || '')
    .replace(/\bTe propongo\b/g, 'Se propone')
    .replace(/\bde tu plan \(adelantas /g, 'de su plan (se adelanta ')
    .replace(/\btu plan\b/g, 'su plan')
    .replace(/\b(\d{4}-\d{2}-\d{2})\b/g, (m) => dia(m));
}
// Una propuesta para un día que ya pasó no se puede aprobar: queda en el registro, sin botones.
const objetivo = (f) => f.fecha_objetivo || (String(f.valor_nuevo || '').match(/^\d{4}-\d{2}-\d{2}/) || [])[0] || null;
// «2026-12-21 (bolsa de reservas; fecha del programa)» → fecha legible y, aparte, la nota que trae el motor.
function valor(x) {
  const s = String(x ?? '');
  const m = s.match(/^(\d{4}-\d{2}-\d{2})(?:\s*\((.*)\))?$/);
  if (m) return m[2] ? html`${dia(m[1])}<div class="xs muted" style="white-space:normal">${m[2]}</div>` : dia(m[1]);
  return s;
}
// El campo tal como lo lee oficina técnica en el CSV y el XML (agente.cambios): «fecha_inicio (entra al plan …)».
function campo(f) {
  const s = String(f.campo_programa || f.campo || '');
  const m = s.match(/^([a-z_]+)\s*(?:\((.*)\))?$/);
  return m ? { nombre: CAMPO[m[1]] || capital(m[1].replace('_', ' ')), nota: m[2] || '' } : { nombre: s, nota: '' };
}
// Reprogramar desde la pantalla (erp R4 #5): el jefe de terreno elige tarea y día; el motor lo deja «propuesto» con
// cambios.reprogramar (la misma validación: ni días pasados ni domingos) y la aprobación es el botón «Aprobar» de abajo.
const ESTADO_CORTO = { bloqueada: 'bloqueada', en_riesgo: 'en riesgo', por_confirmar: 'por confirmar', liberada: 'liberada' };
// «No hay un día … : jueves: protocolo…; viernes: … Conviene esperar …» → la primera frase y el consejo (el detalle, en title).
function sinFechaCorto(t) {
  const s = String(t || '');
  const i = s.indexOf(':');
  const fin = s.lastIndexOf('Conviene');
  return i < 0 || fin < 0 || fin < i ? s : `${s.slice(0, i)}. ${s.slice(fin)}`;
}
function sumarDias(f, n) { const d = new Date(f + 'T12:00'); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); }
function reprogramar(v, ui) {
  const sel = ui.seleccion || {};
  const orden = { bloqueada: 0, en_riesgo: 1, por_confirmar: 2, liberada: 3 };
  const tareas = lista(v.tablero).slice().sort((a, b) => (orden[a.estado_vista] ?? 9) - (orden[b.estado_vista] ?? 9) || String(a.fecha).localeCompare(b.fecha) || a.id.localeCompare(b.id));
  // Por defecto, la primera tarea frenada de mañana (la que el jefe de terreno querría mover); se cambia en el selector.
  const porDefecto = tareas.find((x) => x.es_manana && ['bloqueada', 'en_riesgo'].includes(x.estado_vista));
  const elegida = sel.rp_tarea || (porDefecto && porDefecto.id) || '';
  const t = tareas.find((x) => x.id === elegida);
  const sug = obj(t && t.sugerencia);
  const fecha = sel.rp_fecha || '';
  const domingo = fecha && new Date(fecha + 'T12:00').getDay() === 0;
  const min = v.manana || (v.hoy ? sumarDias(v.hoy, 1) : '');
  return html`<section class="card reprogramar"><div class="card-h"><h3>${icono('cambios')} Reprogramar una tarea</h3><span class="sub">el jefe de terreno elige tarea y día · queda propuesta y se aprueba abajo con un botón</span></div>
    <div class="card-b"><div class="rp-fila">
      <label class="rp-campo"><span class="xs muted">Tarea</span><select data-campo="rp_tarea" data-limpia="rp_fecha">
        <option value="">Elige una tarea…</option>
        ${tareas.map((x) => html`<option value="${x.id}" ${x.id === elegida ? 'selected' : ''}>${x.id} · ${x.descripcion} · ${x.dia} ${String(x.fecha).slice(8, 10)} · ${ESTADO_CORTO[x.estado_vista] || x.estado_vista}</option>`)}
      </select></label>
      <label class="rp-campo corto"><span class="xs muted">Nuevo día de inicio</span><input type="date" data-campo="rp_fecha" min="${min}" value="${fecha}"></label>
      <button class="btn primario" data-accion="reprogramar" data-campos="tarea_id=rp_tarea,fecha=rp_fecha" data-cuerpo='${JSON.stringify({ persona: 'PER-JT', ...(elegida ? { tarea_id: elegida } : {}) })}'
        data-falta="Elige la tarea y el nuevo día." data-ok="Propuesto: ahora está en «Propuestas pendientes». Al aprobarlo entra al plan y al paquete para el programa." ${domingo ? 'disabled' : ''}>${icono('ok')} Proponer el cambio</button>
    </div>
    ${t ? html`<div class="rp-nota small">${sug.fecha
      ? html`El agente sugiere el <b>${sug.dia} ${String(sug.fecha).slice(8, 10)}</b>: el primer día en que pasa la receta completa${lista(sug.descartes).length ? html` <span class="muted">(descarta: ${lista(sug.descartes).join('; ')})</span>` : ''}. ${sug.fecha !== fecha ? html`<button class="btn peq suave" data-sel="rp_fecha=${sug.fecha}">Usar ese día</button>` : ''}`
      : sug.sin_fecha ? html`<span title="${sug.sin_fecha}">${sinFechaCorto(sug.sin_fecha)}</span> <span class="muted">Igual puedes proponer un día: decides tú.</span>`
        : html`<span class="muted">Sin sugerencia del agente para esta tarea (no está frenada): elige el día.</span>`}</div>` : ''}
    ${domingo ? html`<div class="rp-nota small" style="color:var(--bad)">Ese día es domingo: en la obra no se trabaja.</div>` : ''}
    <div class="xs muted" style="margin-top:.5rem">Por WhatsApp el jefe de terreno puede pedir lo mismo («mueve el cielo del 302 al viernes»): el agente lo deja propuesto con los mismos botones. Ni días pasados ni domingos.</div></div></section>`;
}
const enPrograma = (f) => (f.uid_programa ? `UID ${f.uid_programa}${f.wbs_programa ? ` · EDT ${f.wbs_programa}` : ''}` : '');

export default {
  id: 'cambios', titulo: 'Cambios al programa', icono: 'cambios',
  bajada: 'Sí somos un agente, y no escribimos en el ERP ni en MS Project: lo que cambia el compromiso lo aprueba una persona con un botón.',
  cuenta(v) { const m = obj(v?.motor?.cambios); const n = lista(m.pendientes).length; return n ? { n } : null; },
  render(v, ui) {
    const m = obj(v.motor && v.motor.cambios);
    const pend = lista(m.pendientes);
    const acep = lista(m.aceptados);
    // «Sin efecto» (MOTOR-B): reservas que el agente cerró porque la tarea quedó liberada o pasó su día. No son un «no» de
    // una persona: se cuentan aparte, igual que cifras.json (reservas.rechazadas / reservas.sin_efecto).
    const venc = lista(m.vencidos);
    const idsVenc = new Set(venc.map((f) => f.id));
    const rech = lista(m.rechazados).filter((f) => !idsVenc.has(f.id));
    // Un ejemplo real del paquete (lo que dice el CSV y el XML): la primera reserva con UID en el programa.
    const conUid = [...acep, ...pend].filter((f) => f.origen === 'reserva' && f.uid_programa && !f.nueva_en_programa);
    const ejemplo = conUid.find((f) => campo(f).nota) || conUid[0] || null;
    return html`
      <div class="frase"><small>En una frase</small>«Cancha Lista hace el trabajo, no solo lo anota: pregunta, persigue, escala y propone. Lo que cambia el compromiso lo aprueba una persona con un botón, y ese cambio llega al programa con nombre, hora y motivo.»</div>
      <div class="tres">
        <div class="limite solo"><h3>${icono('agente')} Lo hace solo</h3><ul><li>Escribe primero; pregunta, insiste una vez y escala.</li><li>Registra respuestas y cierres de jornada.</li>
          <li>Cambia el estado en su propio tablero: liberada, en riesgo o bloqueada.</li><li>Avisa al capataz cuando su tarea queda liberada.</li><li>Contrasta con la imagen del recinto cuando importa.</li><li>Calcula el PPC. Si el capataz no da la causa en su cierre, la deduce de la restricción y dice que es deducida.</li></ul></div>
        <div class="limite propone"><h3>${icono('persona')} Propone, decide una persona</h3><ul><li><b>Tarea de reserva:</b> el capataz; el jefe de terreno puede cambiarla.</li>
          <li><b>Reprogramar</b> (mover fecha u orden): el jefe de terreno.</li>
          <li><b>Equivalencia de un código nuevo:</b> la confirma oficina técnica, una sola vez.</li></ul></div>
        <div class="limite nunca"><h3>${icono('escudo')} Nunca</h3><ul><li>Escribir en el ERP (compras, stock, pagos) ni en el programa oficial.</li><li>Comprar ni emitir órdenes de compra.</li><li>Reasignar cuadrillas por su cuenta.</li><li>Acusar a alguien.</li><li>Escribir de noche.</li></ul></div>
      </div>
      <section class="card"><div class="card-h"><h3>Cuando una propuesta se acepta, se refleja en cuatro lugares al instante</h3></div>
        <div class="card-b"><div class="cuatro">
          <div class="lugar"><span class="n">1</span><b>El plan de mañana</b>Lo operativo: el capataz recibe la confirmación al aceptar, y la tarea va en su plan de las 07:00.</div>
          <div class="lugar"><span class="n">2</span><b>El registro Last Planner</b>La tarea que no partió queda «no cumplida», con la causa de su restricción. La reserva de la bolsa no suma al PPC: se informa aparte, como trabajo de reserva y horas protegidas.</div>
          <div class="lugar"><span class="n">3</span><b>El paquete del programa</b>Tabla de cambios: tarea con su UID del programa, campo, antes, después, motivo, quién aprobó y hora. Se exporta en CSV y en XML de MS Project.</div>
          <div class="lugar"><span class="n">4</span><b>La bitácora</b>Cada cambio de estado con su motivo y su actor, con trazabilidad completa.</div>
        </div></div></section>
      ${reprogramar(v, ui || { seleccion: {} })}
      <section class="card"><div class="card-h"><h3>Propuestas pendientes</h3><span class="sub">${pend.length} esperan una decisión · el agente nunca acepta solo</span></div>
        ${pend.length ? html`<div style="overflow:auto"><table class="tabla pendientes"><colgroup><col style="width:9%"><col style="width:22%"><col style="width:15%"><col><col style="width:13.5rem"></colgroup>
          <thead><tr><th>Cambio</th><th>Qué cambia</th><th>Antes → después</th><th>Por qué</th><th>Decide</th></tr></thead><tbody>
          ${pend.map((f) => html`<tr><td><span class="mono">${f.id}</span><div class="xs muted">${cuando(f.propuesto_en)} · ${f.propuesto_por_rol || ''}</div></td>
            <td><span class="mono muted">${f.tarea_id}</span> ${capital(f.descripcion || '')}<div class="xs muted">${f.origen === 'reserva' ? 'Reserva para ' + f.tarea_reemplazada : capital(String(f.origen || '').replace('_', ' '))}${enPrograma(f) ? ` · ${enPrograma(f)}` : ''}</div></td>
            <td class="small"><div class="xs muted">${campo(f).nombre}</div>${valor(f.valor_anterior)} → <b>${valor(f.valor_nuevo)}</b>${campo(f).nota ? html`<div class="xs muted">${capital(campo(f).nota)}</div>` : ''}</td>
            <td class="small">${motivoTxt(f.motivo)}</td>
            <td>${objetivo(f) && objetivo(f) < v.hoy ? html`<div class="xs muted">Ya pasó el día de la propuesta (${dia(objetivo(f))}): no se puede aprobar. Queda en el registro.</div>` : html`<div class="decide">${f.origen === 'reserva' && f.tarea_reemplazada
              ? html`<button class="btn peq ok" data-accion="aceptar_reserva" data-cuerpo='${JSON.stringify({ tarea_id: f.tarea_reemplazada, reserva_id: f.tarea_id, persona: 'PER-JT' })}' data-ok="Reserva aceptada por el jefe de terreno: el agente le avisa al capataz y queda en el plan de mañana y en el paquete para el programa.">${icono('ok')} Aceptar reserva</button>
              <button class="btn peq suave" data-accion="rechazar_reserva" data-cuerpo='${JSON.stringify({ tarea_id: f.tarea_reemplazada, persona: 'PER-JT' })}' data-ok="Anotado: la reserva no se toma.">Prefiero esperar</button>`
              : html`<button class="btn peq ok" data-accion="aceptar_cambio" data-cuerpo='${JSON.stringify({ cambio_id: f.id, persona: 'PER-JT' })}' data-ok="Aprobado: ya está en el plan de mañana y en el paquete para el programa.">${icono('ok')} Aprobar</button>
              <button class="btn peq suave" data-accion="rechazar_cambio" data-cuerpo='${JSON.stringify({ cambio_id: f.id, persona: 'PER-JT' })}' data-ok="Rechazado y anotado.">Rechazar</button>`}</div>
              <div class="xs muted" style="margin-top:.35rem">${f.origen === 'reserva' ? 'Capataz de la cuadrilla (o jefe de terreno)' : 'Jefe de terreno'}</div>`}</td></tr>`)}
          </tbody></table></div><div class="card-b xs muted">Los botones actúan como el jefe de terreno. Una reserva se decide con la misma función que el botón de WhatsApp «Acepto la reserva» o «Prefiero esperar»: mismos permisos, mismos avisos al capataz y el mismo registro. Una reprogramación la aprueba solo el jefe de terreno.</div>`
        : html`<div class="vacio">Sin propuestas pendientes. Aparecen en la revisión de las 18:00 cuando una tarea de mañana no puede partir.</div>`}</section>
      <section class="card" style="overflow:hidden"><div class="card-h"><h3>Paquete de actualización del programa</h3><span class="sub">${acep.length} cambio${acep.length === 1 ? '' : 's'} aprobado${acep.length === 1 ? '' : 's'}${rech.length ? ` · ${rech.length} rechazado${rech.length === 1 ? '' : 's'}` : ''}${venc.length ? ` · ${venc.length} sin efecto (la tarea quedó liberada o pasó su día)` : ''}</span>
        <div class="der"><a class="btn peq" href="/descargas/cambios_programa.csv">${icono('descarga')} CSV (Excel)</a><a class="btn peq primario" href="/descargas/cambios_programa.xml">${icono('descarga')} XML de MS Project</a></div></div>
        ${acep.length ? html`<div style="overflow:auto"><table class="tabla"><thead><tr><th>Aprobado</th><th>Tarea</th><th>Campo</th><th>Antes</th><th>Después</th><th>Motivo</th><th>Aprobó</th></tr></thead><tbody>
          ${acep.map((f) => html`<tr><td class="nowrap small">${cuando(f.decidido_en)}</td><td><span class="mono muted">${f.tarea_id}</span> ${capital(f.descripcion || '')}${enPrograma(f) ? html`<div class="xs muted mono">${enPrograma(f)}</div>` : ''}</td><td class="small">${campo(f).nombre}${campo(f).nota ? html`<div class="xs muted">${capital(campo(f).nota)}</div>` : ''}</td>
            <td class="small">${valor(f.valor_anterior)}</td><td class="small nowrap"><b>${valor(f.valor_nuevo)}</b></td><td class="small" style="max-width:28rem">${motivoTxt(f.nota_decision || f.motivo)}</td><td class="small">${f.decidido_por_rol || ''}</td></tr>`)}
          </tbody></table></div>`
        : html`<div class="vacio">${icono('cambios')}<div>Todavía no hay cambios aprobados. Se llena cuando una persona acepta una reserva o una reprogramación.</div></div>`}
        <div class="card-b xs muted" style="border-top:1px solid var(--line-2)">Oficina técnica lo carga en el programa oficial en su ciclo normal (la actualización semanal del programa). XML en formato MSPDI, solo con las tareas cambiadas, cada una con su UID${m.programa_archivo ? html` del programa vigente (<span class="mono">${m.programa_archivo}</span>)` : ' del programa'}${ejemplo ? html`; por ejemplo, <span class="mono">${ejemplo.tarea_id}</span> es el UID ${ejemplo.uid_programa}: ${campo(ejemplo).nota || campo(ejemplo).nombre.toLowerCase()}` : ''}. En la etapa de integración, el mismo paquete se escribe por API <b>con aprobación previa de planificación</b>.</div>
      </section>
      <section class="card"><div class="card-h"><h3>Por qué no escribimos directo en el programa ni en el ERP</h3></div>
        <div class="card-b cuatro">
          <div class="lugar"><b>Es contractual</b>Respalda plazos con el mandante y los estados de pago. Lo firma planificación.</div>
          <div class="lugar"><b>Es un piloto</b>TI no le da permiso de escritura a un tercero.</div>
          <div class="lugar"><b>El error cuesta más</b>Un error escrito en el ERP cuesta más que una propuesta rechazada.</div>
          <div class="lugar"><b>El valor está antes</b>No está en editar el Gantt: está en conseguir lo que falta antes de las 07:30.</div>
        </div></section>`;
  },
};
