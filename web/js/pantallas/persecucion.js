// 3. Persecución: cada restricción con su responsable (rol), la pregunta, el plazo, el estado y el próximo toque.
import { html, icono, lista, etiquetaEstado, horaDe, capital } from '../nucleo.js';

const ESTADOS = ['escalada', 'abierta', 'en_seguimiento', 'liberada', 'vencida'];
const VIVAS = ['abierta', 'en_seguimiento', 'escalada'];   // «vencida» (pasó el día) y «liberada» no se persiguen
const ESCALERA = [
  ['18:00', 'Pregunta', 'a cada uno, solo lo suyo'], ['18:30', 'Recordatorio', 'uno, como máximo'], ['19:00', 'Escala', 'al jefe de terreno, en un solo mensaje'],
  ['19:30', 'Corte', 'cada capataz sabe si parte'], ['20:00', 'Silencio', 'hasta las 07:00'], ['07:00', 'Plan del día', 'con la reserva'],
];

export default {
  id: 'persecucion', titulo: 'Persecución', icono: 'persecucion',
  bajada: 'El software de planificación anota o detecta la restricción; Cancha Lista sale a buscarla: pregunta, insiste una vez y escala.',
  cuenta(v) {
    const n = lista(v?.persecucion).filter((p) => VIVAS.includes(p.estado)).length;
    return n ? { n, tono: 'warn' } : null;
  },
  render(v, ui) {
    const todas = lista(v.persecucion);
    const filtro = ui.filtro.per || 'activas';
    const vis = filtro === 'activas' ? todas.filter((p) => VIVAS.includes(p.estado)) : filtro === 'todas' ? todas : todas.filter((p) => p.estado === filtro);
    const n = (e) => todas.filter((p) => p.estado === e).length;
    const hora = v.hora || '';
    let idx = -1;
    ESCALERA.forEach(([h], i) => { if (i < 5 && h <= hora) idx = i; });
    if (hora < '07:00' || hora >= '20:00') idx = 4;
    return html`
      <div class="escalera">${ESCALERA.map(([h, q, d], i) => html`<div class="e ${i < idx ? 'pasada' : ''} ${i === idx ? 'ahora' : ''}"><b>${h}</b>${q}<br><span>${d}</span></div>`)}</div>
      <div class="fila">
        <div class="seg">
          <button class="${filtro === 'activas' ? 'on' : ''}" data-filtro="per=activas">Activas<span class="cnt">${todas.filter((p) => VIVAS.includes(p.estado)).length}</span></button>
          ${ESTADOS.filter((e) => e !== 'vencida' || n(e)).map((e) => html`<button class="${filtro === e ? 'on' : ''}" data-filtro="per=${e}">${etiquetaEstado(e)}<span class="cnt">${n(e)}</span></button>`)}
          <button class="${filtro === 'todas' ? 'on' : ''}" data-filtro="per=todas">Todas<span class="cnt">${todas.length}</span></button>
        </div>
        <div class="der small muted">Un «no» o un «no sé» se escala al jefe de terreno al tiro (si lo dice el propio jefe de terreno, se anota). Lo que nadie contesta se escala a las 19:00, en un solo mensaje. Si se resuelve, se avisa al capataz y no se vuelve a preguntar.</div>
      </div>
      <section class="card" style="overflow:hidden">
        ${vis.length ? html`<table class="tabla">
          <thead><tr><th style="width:23%">Restricción</th><th style="width:14%">Responsable</th><th>Pregunta y respuesta</th><th style="width:9%">Plazo</th><th style="width:10%">Estado</th><th style="width:15%">Próximo toque</th></tr></thead>
          <tbody>${vis.map((p) => html`<tr>
            <td><div class="rest-var">${p.variable}</div><div class="small"><span class="mono muted">${p.tarea}</span> · ${p.descripcion}</div>
              <div class="xs muted">${capital(p.dia)} · ${p.origen === 'revision_plan' ? 'la encontró la revisión' : p.origen === 'reporte' ? 'la avisó un capataz' : 'diferencia con la imagen del recinto'}${p.reserva ? html` · reserva ${p.reserva}` : ''}</div></td>
            <td><b class="small">${p.responsable}</b>${p.recordatorios ? html`<div class="xs muted">${p.recordatorios} recordatorio</div>` : ''}</td>
            <td>${p.pregunta ? html`<div class="pregunta"><span class="muted num">${horaDe(p.pregunta_hora)} →</span> ${p.pregunta_a ? html`<span class="muted">(aviso al ${p.pregunta_a.toLowerCase()})</span> ` : ''}${p.pregunta}</div>` : html`<span class="muted small">Sin pregunta: dato registrado por un aviso.</span>`}
              ${p.respuesta ? html`<div class="pregunta" style="margin-top:.35rem;color:var(--ok)"><span class="num">${horaDe(p.respuesta_hora)} ←</span> «${p.respuesta}»</div>` : ''}
              ${p.estado === 'liberada' && p.liberada_como ? html`<div class="xs" style="margin-top:.3rem;color:var(--ok)">Liberada ${p.liberada_como === 'respuesta' ? 'por WhatsApp' : p.liberada_como === 'orden' ? 'por orden del jefe de terreno' : 'por un dato nuevo'}${p.liberada_por && p.liberada_como !== 'dato' ? ` · ${p.liberada_por.toLowerCase()}` : ''}${p.liberada_en ? ` · ${horaDe(p.liberada_en)}` : ''}</div>` : ''}</td>
            <td class="cuando">${p.plazo_texto}${p.vencido ? html`<div class="xs" style="color:var(--bad)">vencido</div>` : ''}</td>
            <td><span class="pill ${p.estado}"><span class="dot"></span>${etiquetaEstado(p.estado)}</span></td>
            <td><div class="cuando">${p.proximo_texto}</div><div class="xs muted">${p.proximo_que}</div></td>
          </tr>`)}</tbody></table>`
          : html`<div class="vacio">${icono('persecucion')}<div>${todas.length ? 'Nada en este filtro.' : 'Sin restricciones todavía: aparecen con la revisión de las 18:00 o cuando un capataz avisa que algo no partió.'}</div></div>`}
      </section>`;
  },
};
