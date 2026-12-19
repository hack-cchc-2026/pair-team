// 1. Mañana: tablero liberada / en riesgo / bloqueada / por confirmar con los seis chequeos de cada tarea.
import { html, icono, lista, obj, etiquetaEstado, capital, horaDe } from '../nucleo.js';

const COLUMNAS = [
  ['liberada', 'Liberada', 'Los seis chequeos pasan.'],
  ['en_riesgo', 'En riesgo', 'Algo espera respuesta y su plazo no vence, o arrastre.'],
  ['bloqueada', 'Bloqueada', 'Un chequeo falló de forma definitiva o venció su plazo.'],
  ['por_confirmar', 'Por confirmar', 'Falta un dato: se le pregunta a quien lo tiene.'],
];
const CORTO = { tarea_previa: 'Previa', material: 'Material', cuadrilla: 'Cuadrilla', equipo: 'Equipo', subcontrato: 'Subcontrato', protocolo: 'Protocolo' };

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

export function fichas(chequeos) {
  return html`<div class="fichas">${lista(chequeos).map((ch) => html`<span class="ficha ${ch.estado}" title="${ch.etiqueta}: ${etiquetaEstado(ch.estado)}">${icono(ch.estado)}${CORTO[ch.variable] || ch.etiqueta}</span>`)}</div>`;
}

function tarjeta(t, ui) {
  const nueva = !ui.vistos.has(t.id + t.estado_vista);
  ui.vistos.add(t.id + t.estado_vista);
  const ult = obj(t.ultimo_evento);
  return html`<button class="tarjeta" data-cajon="tarea:${t.id}">
    <div class="arriba"><span class="id">${t.id}</span>${t.reserva ? html`<span class="tag agente" title="Tarea de reserva propuesta">Reserva ${t.reserva}</span>` : ''}
      ${t.arrastre ? html`<span class="tag" title="Su tarea previa tiene una restricción">Arrastre</span>` : ''}<span class="dia">${t.es_manana ? '' : t.dia}</span></div>
    <h4>${t.descripcion}</h4>
    <div class="meta">${t.cuadrilla} · ${t.capataz} · <span class="num">${coma(t.hh)} HH</span></div>
    ${fichas(t.chequeos)}
    ${ult.hora ? html`<div class="ultimo"><span class="num">${horaDe(ult.hora)}</span> · ${ult.motivo}${ult.actor && ult.actor !== 'agente' ? html` · ${ult.actor}` : ''}</div>` : ''}
  </button>`;
}

export default {
  id: 'manana', titulo: 'Mañana', icono: 'manana',
  bajada: (v) => `Las tareas de ${v.manana_larga || 'mañana'}: seis chequeos por tarea, con su valor, su fuente y su hora.`,
  cuenta(v) {
    const n = lista(v?.tablero).filter((t) => t.es_manana && t.estado_vista === 'bloqueada').length;
    return n ? { n, tono: 'bad' } : null;
  },
  render(v, ui) {
    const modo = ui.seleccion.horizonte || 'manana';
    const todas = lista(v.tablero);
    const tareas = modo === 'manana' ? todas.filter((t) => t.es_manana) : todas;
    const por = Object.fromEntries(COLUMNAS.map(([k]) => [k, []]));
    for (const t of tareas) (por[t.estado_vista] || por.por_confirmar).push(t);
    const cf = obj(v.cifras);
    const deManana = todas.filter((t) => t.es_manana);
    const cuenta = (e) => deManana.filter((t) => t.estado_vista === e).length;
    const sinRevision = !v.revision;
    const bloq = deManana.filter((t) => t.estado_vista === 'bloqueada');
    const bloqRes = bloq.filter((t) => t.reserva).length;
    const bloqTxt = !bloq.length ? 'ninguna' : sinRevision ? 'vista previa: la revisión es a las 18:00'
      : bloqRes === bloq.length ? (bloq.length === 1 ? 'tiene reserva para su cuadrilla' : 'todas con reserva para su cuadrilla')
        : `${bloqRes} con reserva · ${bloq.length - bloqRes} sin reserva (se escala)`;
    return html`
      <div class="cifras">
        <div class="cifra agente"><span class="marca-color"></span><div class="k">${icono('manana')} Tareas de mañana</div><div class="v">${deManana.length}</div><div class="d">${capital(v.manana_larga || '')}</div></div>
        <div class="cifra ok"><span class="marca-color"></span><div class="k">${icono('ok')} Liberadas</div><div class="v">${cuenta('liberada')}</div><div class="d">parten a las 08:00</div></div>
        <div class="cifra warn"><span class="marca-color"></span><div class="k">${icono('espera')} En riesgo</div><div class="v">${cuenta('en_riesgo')}</div><div class="d">esperando respuesta</div></div>
        <div class="cifra bad"><span class="marca-color"></span><div class="k">${icono('falla')} Bloqueadas</div><div class="v">${cuenta('bloqueada')}</div><div class="d">${bloqTxt}</div></div>
        <div class="cifra gris"><span class="marca-color"></span><div class="k">${icono('sin_dato')} Por confirmar</div><div class="v">${cuenta('por_confirmar')}</div><div class="d">falta un dato</div></div>
        <div class="cifra"><span class="marca-color"></span><div class="k">${icono('persona')} Horas-hombre en riesgo</div><div class="v">${coma(cf.hh_en_riesgo ?? '—')}<small>HH</small></div><div class="d">${hhReserva(cf)}trabajadores × 8 h × min(1, jornadas), como mucho una jornada por cuadrilla</div></div>
      </div>
      ${sinRevision ? html`<div class="aviso">${icono('reloj')}<div><b>La revisión de la tarde corre a las 18:00.</b> Antes de esa hora falta saber qué se hizo hoy (cierre de las 17:00). Lo que ves es una vista previa con los datos de este momento.${planDeHoySalio(v) ? html` El plan de hoy (${v.dia || 'hoy'}) ya salió a las 07:00 a cada capataz: está en sus teléfonos y en «Agente en vivo».` : ''}</div></div>` : ''}
      <div class="fila">
        <div class="seg"><button class="${modo === 'manana' ? 'on' : ''}" data-sel="horizonte=manana">Mañana<span class="cnt">${deManana.length}</span></button>
          <button class="${modo === 'semana' ? 'on' : ''}" data-sel="horizonte=semana">Mañana + 5 días<span class="cnt">${todas.length}</span></button></div>
        <span class="muted small">La revisión mira mañana y, según el tiempo de reacción de cada variable, los días siguientes (lookahead).</span>
        <div class="der"><span class="small muted">Leyenda:</span>${['ok', 'espera', 'falla', 'sin_dato', 'na'].map((e) => html`<span class="ficha ${e}">${icono(e)}${etiquetaEstado(e)}</span>`)}</div>
      </div>
      <div class="tablero">
        ${COLUMNAS.map(([k, nombre, ayuda]) => html`<section class="columna ${k}">
          <div class="columna-h"><span class="bola"></span>${nombre}<span class="n">${por[k].length}</span></div>
          <div class="lista">${por[k].length ? por[k].map((t) => tarjeta(t, ui)) : html`<div class="vacio">${ayuda}</div>`}</div>
        </section>`)}
      </div>`;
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
