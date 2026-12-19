// 7. Semana (Last Planner): PPC diario y semanal, tendencia, Pareto de causas con las seis variables y compromisos.
import { html, icono, lista, obj, capital, etiquetaEstado } from '../nucleo.js';

const NIVELES = [
  ['Plan maestro y de fases', 'Debería', 'Lo lee: es el programa. No lo modifica.'],
  ['Plan intermedio y análisis de restricciones', 'Puede', 'Lo ejecuta a diario: revisa la receta de mañana a 5 días hábiles según el tiempo de reacción de cada variable y sale a liberar restricciones.'],
  ['Plan semanal (compromisos)', 'Se hará', 'Mantiene trabajo de reserva ejecutable, arma el plan del día y lo confirma a las 07:00.'],
  ['Control y aprendizaje', 'Se hizo', 'Recoge el cierre de jornada, calcula el PPC diario y semanal y registra cada causa con las mismas seis variables y con su origen: la dio el capataz o se dedujo de la restricción.'],
];
const NOMBRE_CAUSA = { tarea_previa: 'Tarea previa', material: 'Material', cuadrilla: 'Cuadrilla', mano_obra: 'Cuadrilla', equipo: 'Equipo', subcontrato: 'Subcontrato', protocolo: 'Protocolo', clima: 'Clima', otra: 'Otra' };
const ESTADO_COMP = { cumplida: ['ok', 'Cumplida'], no_cumplida: ['falla', 'No cumplida'], comprometida: ['espera', 'Por cerrar'], reprogramada: ['na', 'Reprogramada'], agregada: ['ok', 'Agregada'] };
const fechaCorta = (f) => { const d = new Date(String(f).slice(0, 10) + 'T12:00'); return d.toLocaleDateString('es-CL', { day: 'numeric', month: 'short' }).replace('.', ''); };

function normalizar(v) {
  const m = obj(v.motor && v.motor.semana);
  const p = obj(m.ppc);
  const propio = obj(v.semana);
  const porTarea = Object.fromEntries(lista(propio.compromisos).map((t) => [t.tarea, t]));
  if (p.semana) {
    // Origen de cada causa tal como lo entrega el motor (ESPEC §15.7): nunca se afirma una confirmación que no existe.
    const origen = Object.fromEntries(lista(p.no_cumplidas).map((x) => [`${x.fecha}|${x.tarea_id}`, x.origen_causa_texto || '']));
    return {
      ppc: p.semana.ppc, cumplidas: p.semana.cumplidas, comprometidas: p.semana.comprometidas, por_cerrar: p.semana.por_cerrar,
      completa: p.semana.completa, origenes: lista(p.causas_por_origen), trabajo: obj(p.trabajo_de_reserva), origen,
      // Un día que todavía no llega no tiene PPC, aunque ya se sepa que un compromiso no se cumplirá (se cambió por una reserva).
      dias: lista(p.por_dia).map((d) => ({ ...d, cerrado: d.ppc !== null && d.ppc !== undefined && d.fecha <= v.hoy, sabidas: d.anticipadas ?? (d.fecha > v.hoy ? (d.no_cumplidas || 0) : 0) })),
      pareto: lista(p.pareto).map((x) => ({ causa: x.causa, nombre: x.nombre || NOMBRE_CAUSA[x.causa] || x.causa, n: x.n, pct: x.pct, acumulado: x.acumulado_pct })),
      // Causa raíz (MOTOR-B): «tarea previa» se sigue por la cadena de dependencias hasta la previa con problema propio.
      raiz: lista(p.pareto_raiz).filter((x) => x.n), raizNota: p.pareto_raiz_nota || '',
      cadenas: lista(p.no_cumplidas).filter((x) => x.causa === 'tarea_previa' && lista(x.cadena_raiz).length).map((x) => `${x.tarea_id} ← ${lista(x.cadena_raiz).join(' ← ')}`),
      no_cumplidas: lista(p.no_cumplidas), sin_confirmar: p.causas_sin_confirmar || 0,
      anteriores: lista(m.anteriores), hh: obj(m.hh_protegidas), hhd: obj(m.hh_destrabadas),
      compromisos: lista(m.compromisos).map((c) => ({ ...c, descripcion: (porTarea[c.tarea_id] || {}).descripcion || c.detalle || '', cuadrilla: (porTarea[c.tarea_id] || {}).cuadrilla || String(c.cuadrilla_id || '').replace('CUA-', '') })),
      anticipadas: obj(propio.anticipadas), ant: obj(propio.anticipadas_detalle), motor: true,
    };
  }
  return {
    ppc: propio.ppc_semana, cumplidas: propio.cumplidas, comprometidas: propio.planificadas, por_cerrar: 0,
    dias: lista(propio.dias).map((d) => ({ ...d, comprometidas: d.planificadas, dia: String(d.dia || '').slice(0, 3) + ' ' + String(d.fecha).slice(8, 10) })),
    pareto: lista(propio.pareto).filter((x) => x.clave !== 'otra' || x.n).map((x) => ({ causa: x.clave, nombre: x.etiqueta, n: x.n, pct: x.pct, acumulado: x.acumulado })),
    no_cumplidas: [], sin_confirmar: 0, anteriores: [], hh: {}, hhd: {}, origenes: [], trabajo: {}, origen: {},
    compromisos: lista(propio.compromisos).map((t) => ({ fecha: t.fecha, tarea_id: t.tarea, descripcion: t.descripcion, cuadrilla: t.cuadrilla, estado: t.cumplida === true ? 'cumplida' : t.cumplida === false ? 'no_cumplida' : 'comprometida', causa: t.causa })),
    anticipadas: obj(propio.anticipadas), ant: obj(propio.anticipadas_detalle), motor: false,
  };
}

function paretoAcumulado(s, modo) {
  if (modo !== 'mes' || !s.anteriores.length) return s.pareto;
  const n = {};
  for (const a of s.anteriores) for (const [k, x] of Object.entries(obj(a.causas))) n[k === 'mano_obra' ? 'cuadrilla' : k] = (n[k === 'mano_obra' ? 'cuadrilla' : k] || 0) + x;
  for (const x of s.pareto) n[x.causa] = (n[x.causa] || 0) + x.n;
  const total = Object.values(n).reduce((a, b) => a + b, 0) || 1;
  let acum = 0;
  return Object.entries(n).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([k, x]) => {
    acum += x;
    return { causa: k, nombre: NOMBRE_CAUSA[k] || k, n: x, pct: Math.round((100 * x) / total), acumulado: Math.round((100 * acum) / total) };
  });
}

// Aceptadas = todas las reservas que una persona aceptó en la semana (semana.hh_protegidas.reservas_aceptadas, lo mismo
// que cifras.json); protegen horas solo las que cubrieron una tarea frenada (cubrieron_bloqueada). Una reserva para una
// cuadrilla sin carga (sin_carga) llena el día, pero no protege horas que se habrían perdido.
function reservasTxt(v, hh) {
  const acep = (((v || {}).motor || {}).cambios || {}).aceptados || [];
  const n = hh.reservas_aceptadas ?? acep.filter((f) => f.origen === 'reserva').length;
  const protegen = hh.cubrieron_bloqueada ?? (hh.detalle || []).length ?? n;
  const sinCarga = Array.isArray(hh.sin_carga) ? hh.sin_carga : [];
  if (!n || n === protegen) return `${n} ${n === 1 ? 'reserva aceptada' : 'reservas aceptadas'}`;
  const resto = n - protegen;
  return `${n} reservas aceptadas: ${protegen} cubrieron una tarea bloqueada y protegen las horas; ${sinCarga.length === resto
    ? `${sinCarga.join(', ')} ${resto === 1 ? 'llenó un día sin carga' : 'llenaron días sin carga'}` : `${resto} no protegen horas`}`;
}

export default {
  id: 'semana', titulo: 'Semana Last Planner', icono: 'semana',
  bajada: 'Porcentaje del plan cumplido (PPC) y causas de no cumplimiento, medidas con las mismas seis variables de la receta.',
  cuenta(v) { const s = normalizar(v); return s.ppc !== null && s.ppc !== undefined ? { n: s.ppc + '\u00a0%' } : null; },
  render(v, ui) {
    const s = normalizar(v);
    const corregidas = Object.fromEntries(lista(obj(v.cierre).verificaciones).filter((x) => x.estado === 'con_diferencia' && !/ya está/i.test(x.replica || '')).map((x) => [x.tarea, x.replica || 'la imagen muestra otra cosa']));
    // Por omisión, esta semana: lo mismo que dice el mensaje del viernes y cifras.json → causas. Las 4 semanas, con el botón.
    const modo = ui.filtro.pareto || 'semana';
    const par = paretoAcumulado(s, modo);
    const maxPar = Math.max(1, ...par.map((p) => p.n));
    const totalPar = par.reduce((a, b) => a + b.n, 0);
    const ant = s.anticipadas;
    const totalAnt = Object.values(ant).reduce((a, b) => a + b, 0);
    const det = s.ant || {};
    const tareasAnt = det.tareas_protegidas ?? det.tareas ?? null;
    // De qué periodo es el número: «semana hasta hoy» (días ya cerrados) o «semana cerrada» (todos los días cerraron).
    const cerrados = s.dias.filter((d) => d.cerrado);
    const faltan = s.dias.filter((d) => !d.cerrado);
    const cerrada = typeof s.completa === 'boolean' ? s.completa : s.dias.length > 0 && !faltan.length && !s.por_cerrar;
    const bolsa = obj(s.trabajo.bolsa);
    const adel = obj(s.trabajo.adelantadas);
    const totalNo = s.origenes.reduce((a, b) => a + (b.n || 0), 0) || s.no_cumplidas.length;
    const plural = (n, a, b) => (n === 1 ? a : b);
    const libWa = obj(v.cifras).tareas_liberadas_por_respuesta || 0;
    const resWa = obj(v.cifras).liberadas_por_respuesta || 0;
    // Restricciones de la semana: misma regla que cifras.json → restricciones_semana (situación única por restricción).
    const rs = obj(obj(v.semana).restricciones_semana);
    const po = obj(rs.por_origen);
    const partesOrigen = [po.revision ? `${po.revision} en la revisión de las 18:00` : '', po.imagen ? `${po.imagen} con la imagen del recinto` : '',
      po.reporte ? `${po.reporte} por un reporte del capataz` : '', po.otro ? `${po.otro} por otra vía` : ''].filter(Boolean);
    const origenTxt = partesOrigen.length > 1 ? partesOrigen.slice(0, -1).join(', ') + ' y ' + partesOrigen[partesOrigen.length - 1] : (partesOrigen[0] || '');
    const SIT = [['liberada_por_respuesta', 'liberada por WhatsApp', 'liberadas por WhatsApp'], ['liberada_por_dato', 'liberada por un dato nuevo', 'liberadas por un dato nuevo'],
      ['liberada_por_orden', 'liberada por orden del jefe de terreno', 'liberadas por orden del jefe de terreno'], ['con_reserva', 'con reserva para su cuadrilla', 'con reserva para su cuadrilla'],
      ['escalada', 'escalada al jefe de terreno', 'escaladas al jefe de terreno'], ['vencida_con_reserva', 'vencida, pero su cuadrilla trabajó en la reserva', 'vencidas, pero su cuadrilla trabajó en la reserva'],
      ['vencida', 'vencida: la tarea no partió', 'vencidas: la tarea no partió'], ['en_seguimiento', 'en seguimiento', 'en seguimiento']];
    const sitTxt = SIT.filter(([k]) => obj(rs.situacion)[k]).map(([k, a, b]) => `${obj(rs.situacion)[k]} ${plural(obj(rs.situacion)[k], a, b)}`).join(' · ');
    const ahoraTxt = `Al ${fechaCorta(v.hoy)} a las ${v.hora}`;
    // Trazabilidad del PPC (ESPEC §16.6): qué compromisos cumplidos partieron gracias a una respuesta o a una reserva.
    const idsResp = new Set(lista(obj(v.cifras).tareas_liberadas_por_respuesta_ids));
    const cumplidos = s.compromisos.filter((k) => k.estado === 'cumplida' && k.cuenta_en_ppc !== false && k.origen !== 'bolsa');
    const porResp = [...new Set(cumplidos.filter((k) => idsResp.has(k.tarea_id)).map((k) => k.tarea_id))];
    const porRes = lista(adel.tareas).filter((k) => k.estado === 'cumplida').map((k) => k.tarea_id);
    const yLista = (xs) => (xs.length === 1 ? xs[0] : xs.slice(0, -1).join(', ') + ' y ' + xs[xs.length - 1]);
    const periodo = !cerrados.length ? '' : cerrados.length === 1 ? cerrados[0].dia : `${cerrados[0].dia} a ${cerrados[cerrados.length - 1].dia}`;
    const tendencia = [...s.anteriores.map((a) => ({ et: 'Sem. ' + fechaCorta(a.semana_inicio), ppc: a.ppc, n: `${a.cumplidas} de ${a.comprometidas}` })),
      ...(s.ppc !== null && s.ppc !== undefined ? [{ et: cerrada ? 'Esta (simulada)' : 'Esta, simulada, hasta hoy', ppc: s.ppc, n: `${s.cumplidas} de ${s.comprometidas}${cerrada ? '' : `, ${periodo}`}`, actual: true }] : [])];
    return html`
      <div class="cifras">
        <div class="cifra agente"><span class="marca-color"></span><div class="k">${icono('semana')} ${cerrada ? 'PPC de la semana cerrada' : 'PPC de la semana hasta hoy'}</div><div class="v">${s.ppc ?? '—'}<small>%</small></div><div class="d">${periodo ? `${capital(periodo)}: ` : ''}${s.cumplidas ?? 0} cumplidas de ${s.comprometidas ?? 0} compromisos ya cerrados${s.por_cerrar ? ` · ${s.por_cerrar} de hoy por cerrar` : ''}${!cerrada && faltan.length ? ` · faltan ${faltan[0].dia === faltan[faltan.length - 1].dia ? faltan[0].dia : `${faltan[0].dia} a ${faltan[faltan.length - 1].dia}`}` : ''}${s.motor ? ' · registro Last Planner del motor' : ''}</div></div>
        <div class="cifra"><div class="k">${icono('reservas')} Trabajo de reserva, aparte del PPC</div><div class="v">${String(s.hh.hh ?? 0).replace(".", ",")}<small> HH protegidas</small></div><div class="d">${reservasTxt(v, s.hh)} · trabajadores × 8 h × min(1, jornadas cubiertas)${bolsa.comprometidas !== undefined ? ` · ${bolsa.ejecutadas ?? 0} de la bolsa ${plural(bolsa.ejecutadas, 'hecha', 'hechas')}` : ''}${adel.n ? ` · ${adel.n} del plan ${plural(adel.n, 'adelantada', 'adelantadas')} (cuenta${adel.n === 1 ? '' : 'n'} en su día)` : ''}. ${s.trabajo.nota || 'Las tareas de la bolsa no son compromisos del plan semanal: no entran al PPC.'}</div></div>
        ${s.hhd.hh ? html`<div class="cifra"><div class="k">${icono('persecucion')} HH destrabadas</div><div class="v">${String(s.hhd.hh).replace(".", ",")}<small> HH</small></div><div class="d">${s.hhd.tareas ?? 0} tarea${s.hhd.tareas === 1 ? '' : 's'} que una respuesta liberó antes de que la cuadrilla llegara${resWa ? ` · ${resWa} ${plural(resWa, 'restricción resuelta', 'restricciones resueltas')} por WhatsApp` : ''} · trabajadores × 8 h × min(1, jornadas)</div></div>`
          : libWa ? html`<div class="cifra"><div class="k">${icono('persecucion')} Liberadas por WhatsApp</div><div class="v">${libWa}<small> tarea${libWa === 1 ? '' : 's'}</small></div><div class="d">parten porque quien podía resolverlo respondió antes de que la cuadrilla llegara</div></div>` : ''}
        <div class="cifra"><div class="k">${icono('espera')} De dónde sale cada causa</div><div class="v">${totalNo}<small> no ${plural(totalNo, 'cumplida', 'cumplidas')}</small></div><div class="d">${s.origenes.length ? s.origenes.map((o) => `${o.texto || o.origen}: ${o.n}`).join(' · ') : `${s.sin_confirmar} sin cierre del capataz`}</div></div>
      </div>
      <div class="dos">
        <section class="card"><div class="card-h"><h3>PPC por día</h3><span class="sub">compromisos del plan cumplidos ÷ compromisos del plan ese día</span></div>
          <div class="card-b">
            <div class="barras">
              <div class="ref" style="bottom:80%"><span>80 %</span></div>
              ${s.dias.map((d) => html`<div class="col" data-tip="${capital(d.dia)}: ${d.cerrado ? `${d.cumplidas} de ${d.comprometidas - (d.por_cerrar || 0)} cumplidas (${d.ppc} %)` : `${d.comprometidas} comprometidas, todavía no cierra${d.sabidas ? ` (${d.sabidas} ya se sabe que no se cumplirá: se cambió por una reserva)` : ''}`}${d.reservas_bolsa ? ` · ${d.reservas_bolsa} de la bolsa como reserva, aparte del PPC` : ''}${d.adelantadas ? ` · ${d.adelantadas} adelantada${d.adelantadas === 1 ? '' : 's'}` : ''}">
                <span class="lbl">${d.cerrado ? d.ppc + '\u00a0%' : ''}</span>
                <div class="b ${d.cerrado ? '' : 'vacia'}" style="height:${d.cerrado ? Math.max(d.ppc, 1) : d.comprometidas ? 100 : 0}%"></div></div>`)}
            </div>
            <div class="ejes">${s.dias.map((d) => html`<div>${capital(d.dia)}<div class="xs faint">${d.comprometidas} tarea${d.comprometidas === 1 ? '' : 's'}${d.sabidas ? ` · ${d.sabidas} cambiada${d.sabidas === 1 ? '' : 's'} por reserva` : d.por_cerrar ? ` · ${d.por_cerrar} por cerrar` : ''}</div></div>`)}</div>
            ${tendencia.length > 1 ? html`<div class="tendencia"><div class="xs muted" style="margin-bottom:.4rem">PPC de las últimas semanas</div>
              ${tendencia.map((x) => html`<div class="tf ${x.actual ? 'actual' : ''}" data-tip="${x.et}: ${x.ppc} % (${x.n})"><span>${x.et}</span><div class="barra-h"><span style="width:${x.ppc}%"></span></div><b>${x.ppc}&nbsp;%</b></div>`)}
              <div class="xs muted" style="margin-top:.3rem">${s.anteriores.length} semanas anteriores (registro de obra) y la actual con los días ya cerrados.</div>
              <div class="xs" style="margin-top:.45rem;line-height:1.45"><b>Semana simulada para mostrar los mecanismos: no es un resultado ni una promesa.</b>${s.motor && (porResp.length || porRes.length) ? ` De los ${s.cumplidas} compromisos cumplidos, ${porResp.length ? `${porResp.length} partieron gracias a una respuesta (${yLista(porResp)})` : ''}${porResp.length && porRes.length ? ' y ' : ''}${porRes.length ? `${porRes.length} ${porRes.length === 1 ? 'es una tarea del plan adelantada' : 'son tareas del plan adelantadas'} como reserva (${yLista(porRes)})` : ''}.` : ''} En el piloto se mide con la misma regla de Last Planner, contra la línea base de la obra.</div></div>` : ''}
          </div></section>
        <section class="card"><div class="card-h"><h3>Causas de no cumplimiento</h3>
          ${s.anteriores.length ? html`<div class="seg der-h"><button class="${modo === 'semana' ? 'on' : ''}" data-filtro="pareto=semana">Esta semana</button><button class="${modo === 'mes' ? 'on' : ''}" data-filtro="pareto=mes">Últimas ${s.anteriores.length + 1} semanas</button></div>` : html`<span class="sub">Pareto</span>`}</div>
          <div class="card-b">${par.length ? html`<div class="pareto">${par.map((p) => html`<div class="f" data-tip="${p.nombre}: ${p.n} tarea${p.n === 1 ? '' : 's'} (${p.pct} % · acumulado ${p.acumulado} %)">
            <span>${p.nombre}</span><div class="barra-h"><span style="width:${(100 * p.n) / maxPar}%"></span></div><span class="n">${p.n}<small> · ${p.pct}&nbsp;%</small></span></div>`)}</div>
            <div class="xs muted" style="margin-top:.5rem">${totalPar} tareas no cumplidas con causa. Las que todavía no cierran no entran.</div>`
            : html`<div class="vacio">Sin tareas no cumplidas en los días cerrados.</div>`}
            ${modo === 'semana' && lista(s.raiz).length && s.pareto.some((x) => x.causa === 'tarea_previa' && x.n) ? html`<div class="small" style="margin-top:.7rem" title="${s.raizNota}"><b>Siguiendo cada tarea previa hasta su causa:</b> ${s.raiz.map((x) => `${x.nombre.toLowerCase()} ${x.n}`).join(' · ')}${lista(s.cadenas).length ? html`<span class="xs muted"> (${s.cadenas.join(', ')})</span>` : ''}. Lo mismo dice el mensaje del viernes.</div>` : ''}
            <div class="small" style="margin-top:.8rem;padding-top:.7rem;border-top:1px solid var(--line-2)">Las causas usan <b>las mismas variables que la receta</b> (más clima y otra). Por eso la semana dice qué variable falla más y dónde mirar antes: ${par[0] ? html`hoy, <b>${par[0].nombre.toLowerCase()}</b>.` : ''}</div></div></section>
      </div>
      <div class="dos">
        <section class="card" style="overflow:hidden"><div class="card-h"><h3>Compromisos de la semana</h3><span class="sub">${s.compromisos.length} registros · el PPC usa los del plan semanal; las reservas de la bolsa van aparte</span></div>
          <div style="max-height:27rem;overflow:auto"><table class="tabla"><thead><tr><th>Día</th><th>Tarea</th><th>Cuadrilla</th><th>Resultado</th><th>Causa y de dónde sale</th><th>Registro</th></tr></thead><tbody>
          ${s.compromisos.map((t) => {
            const [cl, et] = t.origen === 'reserva' && t.estado === 'cumplida' ? ['ok', 'Hecha'] : ESTADO_COMP[t.estado] || ['na', etiquetaEstado(t.estado)];
            const deDonde = s.origen[`${t.fecha}|${t.tarea_id}`];
            return html`<tr><td class="nowrap">${fechaCorta(t.fecha)}</td><td><span class="mono muted">${t.tarea_id}</span> ${t.descripcion}</td><td class="small">${capital(String(t.cuadrilla || '').toLowerCase())}</td>
              <td><span class="ficha ${cl}">${icono(cl === 'espera' ? 'espera' : cl === 'falla' ? 'falla' : cl === 'ok' ? 'ok' : 'na')}${et}</span>${t.estado === 'cumplida' && t.fecha === v.hoy && corregidas[t.tarea_id] ? html`<div class="xs" style="color:var(--warn)">El capataz corrigió: «${corregidas[t.tarea_id]}»</div>` : ''}</td>
              <td class="small">${t.causa && t.estado === 'no_cumplida' ? html`${NOMBRE_CAUSA[t.causa] || t.causa}${deDonde ? html`<div class="xs muted">${deDonde}</div>` : ''}` : ''}</td>
              <td class="xs muted">${{ plan_semanal: 'Plan semanal', reserva: 'Reserva de la bolsa · fuera del PPC', adelantada: 'Adelantada · cuenta en el PPC' }[t.origen] || t.origen || ''}</td></tr>`;
          })}</tbody></table></div></section>
        <div style="display:grid;gap:1.1rem">
          ${rs.total ? html`<section class="card"><div class="card-h"><h3>Restricciones de la semana</h3><span class="sub">dónde se encontraron y cómo terminaron</span></div>
            <div class="card-b"><div class="ppc-grande" style="margin-bottom:.4rem"><b style="font-size:2.4rem">${rs.total}</b><span class="muted">${plural(rs.total, 'restricción encontrada', 'restricciones encontradas')}: ${origenTxt}</span></div>
              ${rs.liberadas_por_respuesta ? html`<div class="small" style="margin-bottom:.35rem"><b>${rs.liberadas_por_respuesta}</b> ${plural(rs.liberadas_por_respuesta, 'se resolvió', 'se resolvieron')} por WhatsApp antes de que la cuadrilla llegara.</div>` : ''}
              <div class="xs muted" style="margin-bottom:.6rem">${ahoraTxt}: ${sitTxt}. Cada restricción cuenta una vez, en una sola situación.</div>
              <div class="xs muted" style="margin-bottom:.3rem">Por variable</div>
              <div class="pareto">${Object.entries(obj(rs.por_variable)).sort((a, b) => b[1] - a[1]).map(([k, n]) => html`<div class="f"><span>${NOMBRE_CAUSA[k] || capital(k.replace('_', ' '))}</span><div class="barra-h"><span style="width:${(100 * n) / Math.max(1, rs.total)}%"></span></div><span class="n">${n}</span></div>`)}</div></div></section>` : ''}
          <section class="card"><div class="card-h"><h3>Cómo se vincula a Last Planner</h3></div>
            <div class="card-b" style="display:grid;gap:.55rem">${NIVELES.map(([n, q, h]) => html`<div class="small"><b>${n}</b> <span class="tag">${q}</span><div class="muted">${h}</div></div>`)}
              <div class="xs muted">No reemplaza la reunión semanal ni al planificador: llega a esa reunión con los datos ya reunidos. El viernes a las 17:00 le entrega el PPC y las causas al jefe de obra y al jefe de terreno.</div></div></section>
        </div>
      </div>`;
  },
};
