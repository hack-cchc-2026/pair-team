// 2. Agente en vivo: lo que hizo el agente, paso a paso, con un «por qué» desplegable. Pantalla estrella.
import { html, icono, lista, obj, capital, etiquetaEstado } from '../nucleo.js';

// De las tareas liberadas por una respuesta, cuántas ya partieron (las mismas que Semana cuenta en «HH destrabadas»).
function tramoPartieron(v, cf) {
  const hhd = (v.motor && v.motor.semana && v.motor.semana.hh_destrabadas) || {};
  const partio = new Set(lista(hhd.detalle).map((d) => d.tarea_id));
  const ids = lista(cf.tareas_liberadas_por_respuesta_ids);
  if (!hhd.detalle || !ids.length) return '';
  const ya = ids.filter((id) => partio.has(id)).length;
  const despues = ids.length - ya;
  if (!ya) return '';
  if (!despues) return ` (${ya === 1 ? 'ya partió' : 'todas ya partieron'})`;
  return `: ${ya} ya ${ya === 1 ? 'partió' : 'partieron'}, ${despues} ${despues === 1 ? 'parte' : 'parten'} después`;
}
// Las demás restricciones resueltas: por una orden de quien decide o con un dato nuevo (stock, programa), sin mezclarlas.
function porOrdenYDato(cf) {
  const orden = cf.liberadas_por_orden || 0;
  const dato = (cf.restricciones_resueltas || 0) - (cf.liberadas_por_respuesta || 0) - orden;
  return `${orden > 0 ? ` · ${orden} más por una orden` : ''}${dato > 0 ? ` · ${dato} más con un dato nuevo` : ''}`;
}
const REGLA = { reloj: 'Regla de reloj', plazo: 'Regla de plazo', evento: 'Evento', entrada: 'Entrada', silencio: 'Silencio' };

function paso(p, ui, v) {
  const abierto = ui.abiertos.has(p.id);
  const nuevo = !ui.vistos.has('tl:' + p.id);
  ui.vistos.add('tl:' + p.id);
  const regla = p.categoria === 'entrada' ? 'entrada' : p.regla;
  const dia = p.fecha !== v.hoy ? capital(new Date(p.fecha + 'T12:00').toLocaleDateString('es-CL', { weekday: 'short' })) : '';
  const msgs = lista(p.mensajes);
  return html`<div class="paso ${regla} ${nuevo && ui.vistos.size > 40 ? 'nuevo' : ''}">
    <div class="h">${p.hora}${dia ? html`<small>${dia}</small>` : ''}</div>
    <div class="eje"><span class="p"></span></div>
    <div class="c">
      <div class="t"><b>${p.categoria === 'entrada' ? 'Recibió respuesta' : p.titulo}</b><span class="tag ${regla === 'entrada' ? 'evento' : regla}">${REGLA[regla] || regla}${regla === 'reloj' ? ' · ' + p.hora : ''}</span>
        ${msgs.length ? html`<span class="tag">${msgs.length} mensaje${msgs.length === 1 ? '' : 's'}</span>` : ''}</div>
      ${p.resumen && p.resumen !== p.titulo ? html`<div class="r">${p.resumen}</div>` : ''}
      <details data-id="${p.id}" ${abierto ? 'open' : ''}><summary>¿Por qué? ${icono('abajo')}</summary>
        <div class="porque">
          ${p.porque ? html`<div class="regla-txt ${regla}">${p.porque}</div>` : ''}
          ${lista(p.entradas).length ? html`<div class="mini-msgs">${lista(p.entradas).map((e) => html`<div class="mini-msg"><span class="a">${e.de} escribió</span><span>«${e.texto}»${e.boton ? html` <span class="bot">botón: ${e.boton}</span>` : ''}</span></div>`)}</div>` : ''}
          ${lista(p.restricciones).length ? html`<div><div class="eyebrow" style="margin-bottom:.3rem">Restricciones encontradas</div><div class="mini-msgs">${lista(p.restricciones).map((r) => html`<div class="mini-msg"><span class="a">${r.tarea} · ${r.variable}</span><span>${r.detalle} <span class="muted">→ ${r.responsable}</span></span></div>`)}</div></div>` : ''}
          ${msgs.length ? html`<div><div class="eyebrow" style="margin-bottom:.3rem">Mensajes que escribió</div><div class="mini-msgs">${msgs.map((m) => html`<div class="mini-msg"><span class="a">→ ${m.a}</span><span>${m.texto}${lista(m.botones).length ? html`<br>${lista(m.botones).map((b) => html`<span class="bot">${b}</span>`)}` : ''}</span></div>`)}</div></div>` : ''}
          ${lista(p.cambios).length ? html`<div><div class="eyebrow" style="margin-bottom:.3rem">Cambios de estado en su tablero</div><div class="mini-msgs">${lista(p.cambios).map((c) => html`<div class="mini-msg"><span class="a">${c.tarea}: ${etiquetaEstado(c.de)} → ${etiquetaEstado(c.a)}</span><span>${c.motivo} <span class="muted">(${c.actor})</span></span></div>`)}</div></div>` : ''}
        </div>
      </details>
    </div>
  </div>`;
}

export default {
  id: 'agente', titulo: 'Agente en vivo', icono: 'agente',
  bajada: 'Cada paso del agente: qué hizo, a quién le escribió y por qué. El modelo no decide cuándo escribir: lo decide una regla.',
  cuenta: () => null,
  render(v, ui) {
    const filtro = ui.filtro.tl || 'todo';
    let pasos = lista(v.timeline).slice().reverse();
    if (filtro === 'agente') pasos = pasos.filter((p) => p.categoria !== 'entrada');
    if (filtro === 'reglas') pasos = pasos.filter((p) => p.regla === 'reloj' || p.regla === 'plazo');
    const cf = obj(v.cifras);
    const hora = v.hora || '';
    const agenda = lista(v.agenda);
    // Se marca el próximo hito (el que viene), no el último que ya pasó; los anteriores quedan atenuados.
    const proxIdx = agenda.findIndex((a) => a.hora > hora && a.regla !== 'silencio');
    return html`
      <div class="cifras">
        <div class="cifra agente"><span class="marca-color"></span><div class="k">${icono('enviar')} Mensajes que escribió</div><div class="v">${cf.mensajes_enviados ?? 0}</div><div class="d">${cf.personas_contactadas ? `a ${cf.personas_contactadas} persona${cf.personas_contactadas === 1 ? '' : 's'} · ` : ''}solo lo suyo, una pregunta a la vez</div></div>
        <div class="cifra"><span class="marca-color"></span><div class="k">${icono('doble')} Respuestas recibidas</div><div class="v">${cf.mensajes_recibidos ?? 0}</div><div class="d">por WhatsApp (simulado)</div></div>
        <div class="cifra warn"><span class="marca-color"></span><div class="k">${icono('persecucion')} Restricciones abiertas</div><div class="v">${cf.restricciones_abiertas ?? 0}</div><div class="d">en persecución${cf.restricciones_vencidas ? ` · ${cf.restricciones_vencidas} no se ${cf.restricciones_vencidas === 1 ? 'resolvió' : 'resolvieron'} a tiempo${cf.restricciones_vencidas_con_reserva ? ` (${cf.restricciones_vencidas_con_reserva} con reserva para su cuadrilla)` : ''}` : ''}</div></div>
        ${cf.liberadas_por_respuesta ? html`<div class="cifra ok"><span class="marca-color"></span><div class="k">${icono('ok')} Liberadas por WhatsApp</div><div class="v">${cf.liberadas_por_respuesta}</div><div class="d">${cf.liberadas_por_respuesta === 1 ? 'restricción resuelta' : 'restricciones resueltas'} con una respuesta${cf.tareas_liberadas_por_respuesta ? ` · ${cf.tareas_liberadas_por_respuesta} tarea${cf.tareas_liberadas_por_respuesta === 1 ? '' : 's'} que una respuesta liberó antes de partir${tramoPartieron(v, cf)}` : ''}${porOrdenYDato(cf)}</div></div>` : ''}
      </div>
      <div class="dos">
        <section class="card">
          <div class="card-h"><h3>Lo que hizo el agente</h3><span class="sub">más reciente arriba</span>
            <div class="der"><div class="seg">
              <button class="${filtro === 'todo' ? 'on' : ''}" data-filtro="tl=todo">Todo</button>
              <button class="${filtro === 'agente' ? 'on' : ''}" data-filtro="tl=agente">Solo el agente</button>
              <button class="${filtro === 'reglas' ? 'on' : ''}" data-filtro="tl=reglas">Reloj y plazos</button></div></div></div>
          <div class="card-b">${pasos.length ? html`<div class="tiempo">${pasos.map((p) => paso(p, ui, v))}</div>`
            : html`<div class="vacio">${icono('agente')}<div>Todavía no hay actividad. A las 12:40 el capataz de tabiquería reporta; a las 18:00 corre la revisión de la tarde.</div></div>`}</div>
        </section>
        <div style="display:grid;gap:1.1rem">
          <section class="card"><div class="card-h"><h3>Cuándo habla el agente</h3><span class="sub">hoy</span></div>
            <div class="card-b"><div class="agenda">${agenda.map((a, i) => html`<div class="it ${a.hora <= hora ? 'pasada' : ''} ${i === proxIdx ? 'ahora' : ''}">
              <span class="hh">${a.hora}</span><span>${a.que}${i === proxIdx ? html` <span class="tag">próximo</span>` : ''}<span class="q">${a.regla === 'reloj' ? 'Reloj' : a.regla === 'plazo' ? 'Plazo' : 'Silencio'} · ${a.a}</span></span></div>`)}</div>
              <div class="small muted" style="margin-top:.6rem">Modelo híbrido: <b>reloj</b> (puntos fijos anclados al término de la jornada), <b>plazos</b> (cada restricción vence) y <b>eventos</b> (cada respuesta o dato nuevo). De 20:00 a 07:00 no escribe a nadie.</div></div></section>
          <section class="card"><div class="card-h"><h3>Quién decide qué</h3></div>
            <div class="card-b decide">
              <div><b>Lo hace solo</b>Escribe primero, pregunta, insiste una vez, escala, registra cierres y respuestas, cambia el estado en su tablero, avisa al capataz.</div>
              <div><b>Lo propone, decide una persona</b>Reserva (capataz; el jefe de terreno puede cambiarla), reprogramar (jefe de terreno), equivalencia de un código nuevo (oficina técnica).</div>
              <div><b>Nunca</b>Escribe en el ERP o en el programa oficial, compra, reasigna cuadrillas, acusa a alguien, escribe de noche.</div>
            </div></section>
        </div>
      </div>`;
  },
};
