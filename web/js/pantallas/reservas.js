// 5. Reservas: candidatas → 8 filtros duros → orden lexicográfico. Cada celda dice por qué pasa o cae; cada posición, qué criterio la ordenó.
import { html, icono, lista, obj, capital } from '../nucleo.js';

const COLUMNAS = [ // filtro → (grupo, encabezado corto)
  ['material', 'Solidez', 'Material'], ['cuadrilla', 'Solidez', 'Cuadrilla'], ['equipo', 'Solidez', 'Equipo'],
  ['subcontrato', 'Solidez', 'Subcontr.'], ['protocolo', 'Solidez', 'Protocolo'],
  ['recinto_libre', 'Espacio', 'Recinto libre'], ['tarea_previa', 'Secuencia', 'Previas listas'], ['tamano', 'Tamaño', '≥ ½ jornada'],
];
const NOMBRE_FILTRO = { ya_asignada: 'Ya propuesta para otra tarea', solidez: 'Solidez', espacio: 'Espacio', secuencia: 'Secuencia', tamano: 'Tamaño' };
const dec = (x, d = 2) => (x === null || x === undefined ? '—' : Number(x).toFixed(d).replace('.', ','));

export default {
  id: 'reservas', titulo: 'Reservas', icono: 'reservas',
  bajada: '«Si mañana su tarea no puede partir, ¿qué hace esta cuadrilla?» Trabajo de reserva del Last Planner (Ballard, 2000), elegido con reglas, sin pesos.',
  cuenta(v) {
    const m = obj(v?.motor?.reservas);
    const n = lista(m.embudos).filter((e) => e.propuesta_id).length || lista(v?.reservas).filter((r) => r.propuesta).length;
    return n ? { n } : null;
  },
  render(v, ui) {
    const m = obj(v.motor && v.motor.reservas);
    const embudos = lista(m.embudos);
    if (!embudos.length) return respaldo(v, ui);
    const pendientes = lista(obj(v.motor.cambios).pendientes).filter((f) => f.origen === 'reserva');
    const aceptados = lista(obj(v.motor.cambios).aceptados).filter((f) => f.origen === 'reserva');
    const decidida = (id) => aceptados.some((f) => f.tarea_reemplazada === id);
    const porDefecto = embudos.find((e) => pendientes.some((f) => f.tarea_reemplazada === e.tarea.id) && !decidida(e.tarea.id))
      || embudos.find((e) => e.propuesta_id) || embudos[0];
    const sel = embudos.find((e) => e.tarea.id === ui.seleccion.reserva) ? ui.seleccion.reserva : porDefecto.tarea.id;
    const e = embudos.find((x) => x.tarea.id === sel);
    const t = obj(e.tarea);
    const pend = pendientes.find((f) => f.tarea_reemplazada === t.id);
    const acep = aceptados.find((f) => f.tarea_reemplazada === t.id);
    const vigente = acep ? acep.tarea_id : pend ? pend.tarea_id : e.propuesta_id;
    const cands = lista(e.candidatas).slice().sort((a, b) => (a.pasa === b.pasa ? (a.posicion || 99) - (b.posicion || 99) || String(a.id).localeCompare(b.id) : a.pasa ? -1 : 1));
    const pasan = cands.filter((c) => c.pasa);
    const bolsa = obj(m.bolsa);
    const capataz = t.capataz_id;
    return html`
      <div class="reservas-l">
        <div style="display:grid;gap:.8rem;align-content:start">
          <div class="selector">${embudos.map((x) => {
            const a = aceptados.find((f) => f.tarea_reemplazada === x.tarea.id);
            const p = pendientes.find((f) => f.tarea_reemplazada === x.tarea.id);
            const estado = a ? `aceptada ${a.tarea_id}` : p ? `propuesta ${p.tarea_id}` : x.propuesta_id ? `propuesta ${x.propuesta_id}` : 'sin reserva: se escala';
            return html`<button class="${x.tarea.id === sel ? 'on' : ''}" data-sel="reserva=${x.tarea.id}">
              <b><span class="mono muted">${x.tarea.id}</span> · ${capital(x.tarea.descripcion)}</b>
              <span>${x.tarea.cuadrilla} · <span class="${a ? 'txt-ok' : x.propuesta_id || p ? '' : 'txt-bad'}">${estado}</span></span></button>`;
          })}</div>
          <section class="card"><div class="card-h"><h3>Bolsa de reservas</h3><span class="sub">${obj(bolsa).fecha ? 'para el ' + diaCorto(bolsa.fecha) : ''}</span></div>
            <div class="card-b"><div class="small">Pasan <b>${lista(bolsa.pasan).length} de ${bolsa.total || lista(bolsa.reservas).length}</b> tareas de la bolsa. Las demás caen por material, tamaño o secuencia: una bolsa grande no sirve si no es ejecutable.</div>
              <div class="chips-bolsa">${lista(bolsa.reservas).map((r) => html`<span class="ficha ${r.pasa ? 'ok' : 'na'}" data-tip="${r.id} · ${r.descripcion}${r.pasa ? ' · pasa' : ' · cae por ' + lista(r.fallas).join(', ')}">${r.id}</span>`)}</div></div></section>
        </div>
        <div style="display:grid;gap:1rem;min-width:0">
          <section class="card"><div class="card-h"><h3>${capital(t.descripcion)} <span class="mono muted" style="font-weight:500">${t.id}</span></h3>
            <span class="sub">${capital(diaCorto(e.fecha))} · cuadrilla de ${String(t.cuadrilla || '').toLowerCase()} (${t.trabajadores} personas) · ${dec(t.jornadas)} jornada</span></div>
            <div class="card-b" style="display:grid;gap:1rem">
              <div class="embudo cuatro-e">
                <div class="et"><b>${cands.length}</b><span>candidatas de la misma cuadrilla: su plan de 2 semanas y la bolsa</span></div>
                <div class="et"><b>${pasan.length}</b><span>${acep ? `pasan ahora los 8 filtros duros, sin contar ${acep.tarea_id} (ya en el plan)` : 'pasan los 8 filtros duros para ese día'}</span></div>
                <div class="et ${vigente ? 'fin' : 'nada'}"><b>${vigente || '—'}</b><span>${acep ? 'aceptada por ' + (acep.decidido_por_rol || 'la persona') : vigente ? 'propuesta del agente (primera del orden)' : 'ninguna pasa: lo dice y escala al jefe de terreno'}</span></div>
                ${acep
                  ? (() => { const otras = Array.isArray(e.opciones_cambio) ? e.opciones_cambio : pasan;   // MOTOR-B 18:47: la misma lista que da WhatsApp al pedir cambiarla
                      return html`<div class="et"><b>${otras.length ? otras[0].id : '—'}</b><span>${otras.length ? `primera si se pide cambiarla${otras.length > 1 ? ` (${otras.length} pasan)` : ''}: la misma lista que recibe por WhatsApp` : 'no queda otra que pase'}</span></div>`; })()
                  : html`<div class="et"><b>${e.siguiente_id || '—'}</b><span>${e.siguiente_id ? 'guardada para «Ver otra»' : 'no hay segunda opción'}</span></div>`}
              </div>
              ${acep ? conversacion(v, e, capataz, acep) : (() => {
                // Lo que de verdad le llegó al capataz (sin códigos). Si todavía no sale nada, el texto preparado va
                // rotulado «todavía no se envía»; y si no hay reserva, la conclusión del agente no se presenta como un WhatsApp.
                const real = mensajeReal(v, e, capataz, vigente);
                if (real) {
                  return html`<div class="msg-capataz">
                    <div class="quien">${icono('telefono')} Lo que recibió ${rolCapataz(v, capataz)} por WhatsApp a las ${real.hora}</div>
                    <div class="texto">${real.texto}</div>
                    ${lista(real.botones).length ? html`<div class="bots">${lista(real.botones).map((b) => html`<span>${b}</span>`)}</div>` : ''}
                  </div>`;
                }
                if (vigente) {
                  const preparado = e.por_enviar || String(e.mensaje || e.explicacion || '').replace(CODIGOS, '');
                  return html`<div class="msg-capataz sin-enviar">
                    <div class="quien">${icono('telefono')} Lo que preparó el agente para ${rolCapataz(v, capataz)} · todavía no se envía</div>
                    <div class="texto">${preparado}</div>
                    ${lista(e.botones).length ? html`<div class="bots">${lista(e.botones).map((b) => html`<span>${b}</span>`)}</div>` : ''}
                  </div>`;
                }
                return html`<div class="msg-capataz sin-enviar">
                  <div class="quien">${icono('reservas')} Lo que concluye el agente</div>
                  <div class="texto">${e.mensaje || e.explicacion || ''}</div>
                </div>`;
              })()}
              ${vigente && !acep ? html`<div class="decide-reserva">
                <div class="fila"><span class="eyebrow" style="min-width:12rem">Responde ${rolCapataz(v, capataz).toLowerCase()}<span class="muted" style="text-transform:none;letter-spacing:0;font-weight:500"> · simula su WhatsApp</span></span>
                  <button class="btn ok" data-accion="aceptar_reserva" data-cuerpo='${JSON.stringify({ tarea_id: t.id, persona: capataz })}' data-ok="El capataz tomó la reserva: el agente se lo confirma; queda en el plan de mañana y en el paquete para el programa.">${icono('ok')} Acepto la reserva</button>
                  ${e.siguiente_id || pasan.length > 1 ? html`<button class="btn" data-accion="ver_otra_reserva" data-cuerpo='${JSON.stringify({ tarea_id: t.id, persona: capataz })}' data-ok="El capataz pidió otra: el agente le propone la siguiente del orden.">${icono('reservas')} Ver otra</button>` : ''}
                  <button class="btn suave" data-accion="rechazar_reserva" data-cuerpo='${JSON.stringify({ tarea_id: t.id, persona: capataz })}' data-ok="Anotado: el capataz prefiere esperar. El jefe de terreno recibe el aviso y lo ve en la lista corta.">Prefiero esperar</button></div>
                <div class="fila"><span class="eyebrow" style="min-width:12rem">Decide el jefe de terreno<span class="muted" style="text-transform:none;letter-spacing:0;font-weight:500"> · desde esta pantalla</span></span>
                  <button class="btn" data-accion="aceptar_reserva" data-cuerpo='${JSON.stringify({ tarea_id: t.id, persona: 'PER-JT' })}' data-ok="Reserva aceptada por el jefe de terreno: el agente le avisa al capataz; queda en el plan de mañana y en el paquete para el programa.">${icono('ok')} Aceptar la reserva</button>
                  <button class="btn suave" data-accion="rechazar_reserva" data-cuerpo='${JSON.stringify({ tarea_id: t.id, persona: 'PER-JT' })}' data-ok="Anotado: el jefe de terreno prefiere esperar. El agente le avisa al capataz que su cuadrilla no toma la reserva.">Prefiero esperar</button></div>
                <div class="small muted">Decide el capataz de esa cuadrilla; el jefe de terreno puede cambiarla. El agente nunca acepta solo.</div>
              </div>` : ''}
              ${acep ? html`<div class="aviso ok">${icono('ok')}<div><b>Aceptada ${acep.decidido_en ? 'a las ' + String(acep.decidido_en).slice(11, 16) : ''} por ${acep.decidido_por_rol || 'la persona'}.</b> Ya está en el plan de mañana de Cancha Lista, en el registro semanal (PPC) y en el paquete para el programa (pantalla «Cambios al programa»).</div></div>` : ''}
              <div class="cifras-mini">
                ${acep ? '' : e.hh_protegidas ? html`<div><b>${dec(e.hh_protegidas, 1)} HH</b><span>protegidas si se toma (trabajadores × 8 h × min(1, jornadas cubiertas))</span></div>` : ''}
                ${acep ? '' : e.llenado_del_dia ? html`<div><b>${Math.round(e.llenado_del_dia * 100)} %</b><span>del día lleno${lista(e.otras_del_dia).length ? ' con ' + lista(e.otras_del_dia).join(' y ') : ''}</span></div>` : ''}
              </div>
            </div></section>

          <section class="card"><div class="card-h"><h3>${acep ? 'Lo que queda si se pide otra' : 'Cómo se eligió: candidata por candidata'}</h3><span class="sub">${acep ? `${acep.tarea_id} ya está en el plan; el embudo se recalcula con lo que queda` : 'cada columna es un filtro duro; queda en carrera solo la que tiene todo en verde'}</span></div>
            <div class="card-b" style="overflow-x:auto">
              <table class="tabla matriz">
                <thead><tr><th rowspan="2">#</th><th rowspan="2">Candidata</th><th rowspan="2" class="num">Jorn.</th>
                  <th colspan="5" class="grupo">Solidez (la misma receta)</th><th class="grupo">Espacio</th><th class="grupo">Secuencia</th><th class="grupo">Tamaño</th>
                  <th rowspan="2">Por qué queda en ese lugar</th></tr>
                  <tr>${COLUMNAS.map((c) => html`<th class="col">${c[2]}</th>`)}</tr></thead>
                <tbody>${cands.map((c) => fila(c, vigente))}</tbody>
              </table>
              <div class="xs muted" style="margin-top:.5rem">Pasa el cursor por una celda para ver el dato exacto (stock, asistencia, recinto, rendimiento).</div>
            </div></section>
          ${explicacion(m)}
        </div>
      </div>`;
  },
};

function fila(c, vigente) {
  const ch = Object.fromEntries(lista(c.chequeos).map((x) => [x.filtro, x]));
  const desc = obj(c.descarte);
  const crit = obj(c.criterio);
  const porque = c.pasa
    ? (c.posicion === 1 ? html`<b>Primera${crit.frente_a ? ` frente a ${crit.frente_a}` : ''}.</b> ${crit.nombre || ''}${crit.detalle ? html`: <b>${crit.detalle}</b>` : ''}` : html`${crit.detalle || crit.nombre || ''}`)
    : desc.filtro === 'ya_asignada'
      ? html`<span class="txt-bad">Ocupada:</span> ${desc.valor || 'ya propuesta para otra tarea'}`
      : html`<span class="txt-bad">Cae por ${(desc.nombre || NOMBRE_FILTRO[desc.filtro] || desc.filtro || '').toLowerCase()}:</span> ${desc.valor || ''}`;
  return html`<tr class="${c.id === vigente ? 'elegida' : ''} ${c.pasa ? '' : 'cae'}">
    <td class="num">${c.pasa ? html`<span class="pos">${c.posicion}</span>` : html`<span class="pos x">✕</span>`}</td>
    <td><b class="mono">${c.id}</b> ${c.id === vigente ? html`<span class="pill ok">propuesta</span>` : ''}<div class="xs muted">${c.descripcion} · ${c.grupo === 'plan' ? 'de su plan (adelantar)' : 'de la bolsa'}${c.piso ? ' · piso ' + c.piso : ''}</div></td>
    <td class="num">${dec(c.jornadas)}</td>
    ${COLUMNAS.map(([f]) => {
      const x = ch[f];
      if (!x) return html`<td class="celda na" data-tip="${desc.filtro === 'ya_asignada' ? 'No se evaluó: ' + (desc.valor || 'ya propuesta para otra tarea') : 'No se evaluó'}">·</td>`;
      return html`<td class="celda ${x.pasa ? 'ok' : 'falla'}" data-tip="${x.nombre}: ${x.valor}">${icono(x.pasa ? 'ok' : 'falla')}</td>`;
    })}
    <td class="porque-c">${porque}</td></tr>`;
}

function explicacion(m) {
  const crit = lista(m.criterios);
  return html`<section class="card"><div class="card-h"><h3>La regla completa</h3><span class="sub">criterios de calidad de una asignación (Ballard, 2000) · mismo resultado siempre con los mismos datos</span></div>
    <div class="card-b dos mitad" style="gap:1.2rem">
      <div class="small"><b>1 · Candidatas.</b> Tareas de la misma cuadrilla: las de su propio plan de los próximos ${m.ventana_dias || 14} días y las de la bolsa de reservas.
        <div style="margin-top:.6rem"><b>2 · Filtros duros (todos deben pasar).</b></div>
        <ul style="margin:.3rem 0 0;padding-left:1.1rem;display:grid;gap:.2rem">
          <li><b>Solidez:</b> la misma receta de seis variables, para ese día. El material se cuenta sobre lo que queda después de las tareas ya liberadas.</li>
          <li><b>Espacio:</b> el recinto está libre ese día.</li><li><b>Secuencia:</b> sus tareas previas están terminadas.</li>
          <li><b>Tamaño:</b> cantidad ÷ rendimiento diario ≥ ${String(m.media_jornada || 0.5).replace('.', ',')} (al menos media jornada).</li></ul></div>
      <div class="small"><b>3 · Orden (el primer criterio que desempata manda).</b>
        <ol style="margin:.3rem 0 0;padding-left:1.2rem;display:grid;gap:.2rem">${crit.length ? crit.map((c) => html`<li>${c.nombre}.</li>`) : html`
          <li>Del propio plan antes que de la bolsa.</li><li>Más sucesoras desbloqueadas; a igualdad, menor holgura.</li><li>Más cerca: menos pisos y luego el mismo departamento.</li>
          <li>Mejor llenado de la jornada.</li><li>Código de la tarea.</li>`}</ol>
        <div style="margin-top:.6rem"><b>4 · Decide una persona.</b> El capataz de esa cuadrilla toca «Acepto la reserva» o «Ver otra»; el jefe de terreno puede cambiarla. Sin pesos que calibrar: la razón cabe en una línea («es de tu plan y tiene menos holgura»).</div></div>
    </div></section>`;
}

// Los mensajes a capataces salen sin códigos (herramientas.sin_codigos): se buscan por `tarea_id`, no por el texto.
const NO_SALIERON = ['cola', 'pendiente', 'noche'];
const CODIGOS = /\s*\((?:T|TR)-\d+(?:\s*(?:,|y)\s*(?:T|TR)-\d+)*\)/g;
const esPropuesta = (m) => !/^reserva_(aceptada|rechazada)/.test(m.clave || '') && (/reserva/.test(m.clave || '') || /reserva|propongo/i.test(m.texto || ''));

function mensajeReal(v, e, capataz, vigente) {
  if (e.whatsapp !== undefined) return e.whatsapp;   // el servidor ya lo buscó por mensajes.tarea_id
  const tid = obj(e.tarea).id;
  const salientes = lista(v.mensajes).filter((m) => m.persona_id === capataz && m.direccion === 'saliente' && !NO_SALIERON.includes(m.canal) && esPropuesta(m));
  const porTarea = salientes.filter((m) => m.tarea_id === tid);
  if (porTarea.length) return porTarea[porTarea.length - 1];
  // Último recurso (bases antiguas, con códigos en el texto).
  const porTexto = vigente ? salientes.filter((m) => String(m.texto).includes(vigente)) : [];
  return porTexto[porTexto.length - 1] || null;
}

// La conversación real: lo que se le envió al capataz por esa tarea ese día, lo que contestó y la confirmación.
function conversacion(v, e, capataz, acep) {
  let tramo = lista(e.conversacion);
  if (!tramo.length && e.conversacion === undefined) {
    const tid = obj(e.tarea).id;
    const ms = lista(v.mensajes).filter((m) => m.persona_id === capataz && !NO_SALIERON.includes(m.canal));
    const i = ms.findIndex((m) => m.direccion === 'saliente' && m.tarea_id === tid && esPropuesta(m));
    const enviados = new Set();
    tramo = i < 0 ? [] : ms.slice(i).filter((m) => {
      if (m.direccion === 'saliente' && m.tarea_id === tid) { enviados.add(m.id); return true; }
      return m.direccion === 'entrante' && enviados.has(String(m.clave || '').slice(5));
    }).slice(-6);
  }
  return html`<div class="msg-capataz">
    <div class="quien">${icono('telefono')} Conversación con ${rolCapataz(v, capataz)} por WhatsApp</div>
    ${tramo.length ? tramo.map((m) => html`<div class="texto ${m.direccion === 'entrante' ? 'yo' : ''}"><span class="xs muted">${m.hora}</span> ${m.texto}</div>`)
      : html`<div class="texto"><span class="xs muted">Motivo registrado</span> ${acep.motivo || ''}</div>`}
  </div>`;
}

function rolCapataz(v, pid) { return (lista(v.personas).find((p) => p.id === pid) || {}).rol || 'el capataz'; }
function diaCorto(f) {
  if (!f) return '';
  const d = new Date(f + 'T12:00');
  return d.toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric' });
}

// ---------- respaldo: el embudo que calcula la vista si MOTOR-B no está
function respaldo(v, ui) {
  const rs = lista(v.reservas);
  if (!rs.length) {
    return html`<div class="card"><div class="vacio">${icono('reservas')}<div>Ninguna cuadrilla necesita reserva todavía. Aparecen cuando una tarea de mañana queda en riesgo o bloqueada (revisión de las 18:00).</div></div></div>${explicacion({})}`;
  }
  const sel = rs.find((r) => r.tarea === ui.seleccion.reserva) ? ui.seleccion.reserva : rs[0].tarea;
  const r = rs.find((x) => x.tarea === sel);
  const orden = lista(r.orden);
  return html`<div class="reservas-l">
    <div class="selector">${rs.map((x) => html`<button class="${x.tarea === sel ? 'on' : ''}" data-sel="reserva=${x.tarea}"><b>${capital(x.descripcion)}</b><span>${capital(x.dia)} · ${x.cuadrilla} · ${x.propuesta ? 'propuesta ' + x.propuesta : 'sin reserva'}</span></button>`)}</div>
    <div style="display:grid;gap:1rem">
      <section class="card"><div class="card-h"><h3>${capital(r.descripcion)}</h3></div><div class="card-b">
        <div class="embudo"><div class="et"><b>${r.candidatas}</b><span>candidatas</span></div><div class="et"><b>${orden.length}</b><span>pasan los filtros</span></div>
        <div class="et fin"><b>${r.propuesta || '—'}</b><span>propuesta</span></div></div></div></section>
      <section class="card"><div class="card-h"><h3>Orden y descartes</h3></div><div class="card-b">
        ${orden.map((k, i) => html`<div class="cand ${i === 0 ? 'prop' : ''}"><span class="o">${i + 1}</span><div><b>${k.id}</b> · ${k.descripcion}<div class="m">${k.razon || ''}</div></div></div>`)}
        ${lista(r.descartadas).map((k) => html`<div class="cand fuera"><span class="o">${icono('falla')}</span><div><b>${k.id}</b> · ${k.descripcion}<div class="m">${obj(k.descarte).motivo || ''}</div></div></div>`)}
      </div></section>
      ${explicacion({})}
    </div></div>`;
}
