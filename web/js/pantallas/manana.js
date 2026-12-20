// 1. Mañana: tablero liberada / en riesgo / bloqueada / por confirmar con los seis chequeos de cada tarea.
import { html, icono, lista, obj, etiquetaEstado, capital, horaDe } from '../nucleo.js';

const ESTADOS = ['bloqueada', 'en_riesgo', 'por_confirmar', 'liberada'];

const coma = (x) => String(x ?? '—').replace('.', ',');
// R9: «ya salió a las 07:00… está en sus teléfonos» solo si de verdad salieron los planes de hoy (clave plan:<hoy>:…).
const planDeHoySalio = (v) => lista(v.mensajes).some((m) => m.direccion === 'saliente' && m.fecha === v.hoy
  && /^plan(_sin_tarea)?:/.test(m.clave || '') && !['cola', 'pendiente', 'noche'].includes(m.canal));
// Lo que ya cubre una reserva, con la misma cuenta de Reservas y Semana (jornadas de la tarea frenada y de la reserva).
function hhReserva(cf) {
  const a = cf.hh_protegidas_aceptadas || 0;
  const p = cf.hh_protegidas_propuestas || 0;
  const partes = [];
  if (a) partes.push(`${coma(a)} HH cubiertas con reserva aceptada`);
  if (p) partes.push(`${coma(p)} HH ${a ? 'más ' : ''}se cubren si cada capataz toma su reserva propuesta`);
  return partes.length ? partes.join(' · ') + ' · ' : 'ninguna con reserva todavía · ';
}

// El mensaje pudo ir a otra persona que el responsable del dato (p. ej., el aviso de arrastre va al capataz de la tarea).
function avisado(per, rid) {
  const p = per.find((x) => x.id === rid);
  return p && p.pregunta_a ? ` · se avisó a ${p.pregunta_a.toLowerCase()}` : '';
}

export default {
  id: 'manana', titulo: 'Plan de trabajo', icono: 'manana',
  bajada: (v) => `Las tareas de ${v.manana_larga || 'mañana'}: seis chequeos por tarea, con su valor, su fuente y su hora.`,
  cuenta(v) {
    const n = lista(v?.tablero).filter((t) => t.es_manana && t.estado_vista === 'bloqueada').length;
    return n ? { n, tono: 'bad' } : null;
  },
  render(v, ui) {
    const modo = ui.seleccion.horizonte || 'manana';
    const todas = lista(v.tablero);
    const tareas = modo === 'manana' ? todas.filter((t) => t.es_manana) : todas;
    const filtro = ui.filtro.estadoPlan || 'todas';
    const visibles = tareas.filter(t => filtro === 'todas' || t.estado_vista === filtro);
    const cf = obj(v.cifras);
    return html`
      <div class="fila">
        <div class="seg">
          <button class="${modo === 'manana' ? 'on' : ''}" data-sel="horizonte=manana">Mañana</button>
          <button class="${modo === 'semana' ? 'on' : ''}" data-sel="horizonte=semana">Mañana + 5 días</button>
        </div>
        <span class="muted small">${!v.revision ? 'Vista previa · Revisión a las 18:00' : capital(v.manana_larga || '')}
          ${planDeHoySalio(v) ? ' · Plan de hoy enviado' : ''}</span>
        <span class="der" title="${hhReserva(cf)}hasta una jornada por cuadrilla">${coma(cf.hh_en_riesgo ?? '—')} HH en riesgo mañana</span>
      </div>
      <div class="plan-filtros">${['todas', ...ESTADOS].map(k => html`
        <button aria-pressed="${k === filtro ? 'true' : 'false'}" data-filtro="estadoPlan=${k}">
          ${({todas:'Todas', bloqueada:'Bloqueadas', liberada:'Liberadas'})[k] || etiquetaEstado(k)}
          <b>${k === 'todas' ? tareas.length : tareas.filter(t => t.estado_vista === k).length}</b>
        </button>`)}</div>
      <section class="plan-tareas">${visibles.length ? visibles.map(t => html`
        <button class="plan-tarea" data-cajon="tarea:${t.id}">
          <b>${t.descripcion}</b><span class="muted">${t.cuadrilla}${modo === 'semana' ? ' · ' + t.dia : ''}</span>
          <span class="pill ${t.estado_vista}"><span class="dot"></span>${etiquetaEstado(t.estado_vista)}</span>
          ${icono('flecha')}
        </button>`) : html`<div class="vacio">Sin tareas en esta selección.</div>`}</section>`;
  },
  cajon: {
    tarea(v, id) {
      const t = lista(v.tablero).find((x) => x.id === id);
      if (!t) return null;
      const per = lista(v.persecucion).filter((p) => p.tarea === id);
      return html`
        <div class="cajon-h"><div style="flex:1"><div class="fila" style="gap:.4rem"><span class="mono muted">${t.id}</span><span class="pill ${t.estado_vista}"><span class="dot"></span>${etiquetaEstado(t.estado_vista)}</span>
          ${t.reserva ? html`<span class="tag agente">Reserva ${t.reserva}</span>` : ''}</div>
          <h2 style="margin-top:.35rem">${t.descripcion}</h2><div class="sub">${capital(t.dia)} ${t.fecha.slice(8, 10)} · ${t.cuadrilla} · ${t.capataz} · ${t.empresa}</div></div>
          <button class="btn suave" data-cerrar title="Cerrar">${icono('cerrar')}</button></div>
        <div class="cajon-b">
          ${t.ultimo_evento?.motivo ? html`<div class="small muted">${horaDe(t.ultimo_evento.hora)} · ${t.ultimo_evento.motivo}</div>` : ''}
          <div class="datos-t">
            <div><span>Cantidad</span><b>${String(t.cantidad).replace('.', ',')} ${t.unidad}</b></div>
            <div><span>Jornadas</span><b>${String(t.jornadas).replace('.', ',')}</b></div>
            <div><span>Holgura</span><b>${t.holgura} d</b></div>
            <div><span>Sucesoras</span><b>${t.sucesoras}</b></div>
            <div><span>Horas-hombre del día</span><b>${coma(t.hh)} HH</b></div>
          </div>
          <div><div class="eyebrow" style="margin-bottom:.5rem">La receta: seis chequeos</div>
          <div class="variables">${lista(t.chequeos).map((ch) => html`<div class="variable ${ch.estado}">
            <div class="nom"><b>${ch.etiqueta}</b><span class="ficha ${ch.estado}">${icono(ch.estado)}${etiquetaEstado(ch.estado)}</span></div>
            <div><div class="val">${ch.valor || '—'}</div>
              <div class="src"><span>${icono('datos')} ${ch.fuente || '—'}</span>${ch.hora ? html`<span>${icono('reloj')} ${horaDe(ch.hora)} del ${ch.hora.slice(8, 10)}</span>` : ''}</div>
              ${ch.restriccion ? html`<div class="resp"><b>Restricción ${ch.restriccion.id}</b> · ${etiquetaEstado(ch.restriccion.estado)} · responsable: ${ch.restriccion.responsable}${avisado(per, ch.restriccion.id)}
                ${ch.respuesta ? html`<br>Respuesta de ${ch.respuesta.de} a las ${horaDe(ch.respuesta.hora)}: «${ch.respuesta.texto}»` : ''}</div>` : ''}
            </div></div>`)}</div></div>
          ${per.length ? html`<div><div class="eyebrow" style="margin-bottom:.5rem">Qué está haciendo el agente</div>
            ${per.map((p) => html`<div class="variable"><div class="nom"><b>${p.variable}</b><span class="pill ${p.estado}"><span class="dot"></span>${etiquetaEstado(p.estado)}</span></div>
              <div class="val">${p.pregunta ? html`${p.pregunta_a ? 'Avisó a' : 'Preguntó a'} <b>${p.pregunta_a || p.responsable}</b> a las ${horaDe(p.pregunta_hora)}: «${p.pregunta}»${p.pregunta_a ? html` <span class="muted">(el dato lo tiene ${p.responsable.toLowerCase()})</span>` : ''}` : html`Responsable: ${p.responsable}`}
              <div class="src"><span>Plazo: ${p.plazo_texto}</span><span>Próximo toque: ${p.proximo_texto} · ${p.proximo_que}</span></div></div></div>`)}</div>` : ''}
          ${t.previas.length ? html`<div class="small muted">Depende de: ${t.previas.join(', ')}.</div>` : ''}
        </div>`;
    },
  },
};
