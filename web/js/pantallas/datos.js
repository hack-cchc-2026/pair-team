// 9. Datos y receta: cada fuente con su última carga y un semáforo de frescura, y la receta de cada partida.
import { html, icono, lista, obj, capital, horaDe } from '../nucleo.js';

const SEM = { verde: 'Al día', ambar: 'Atrasada', rojo: 'Vencida', gris: 'Sin datos' };
const NIVEL0 = 'Sin acceso a sistemas: funciona con lo que la gente responde por WhatsApp';
// ESPEC §19.3: basta una carga por semana; lo más frecuente se aprovecha si la obra ya lo tiene, pero no es requisito.
const ESCALERA = [['0', 'Solo WhatsApp', NIVEL0],
  ['1', 'Archivos semanales que la obra ya produce (programa, kárdex, órdenes, protocolos)', 'Todo el piloto'],
  ['2', 'Exportaciones automáticas a correo o carpeta (si el ERP ya las tiene)', 'Opcional'],
  ['3', 'API de solo lectura', 'Escala']];
// ESPEC §19.5: una sola versión de la frase.
const FRASE_SEMANAL = 'Basta con actualizar una vez a la semana el programa y la bodega, con los archivos que la obra ya tiene. Lo que cambia en la semana lo trae Cancha Lista por WhatsApp, de quien lo sabe: el capataz en el cierre, el bodeguero cuando llega material o cuando se le pide un conteo, la oficina técnica cuando libera un protocolo. Si la obra tiene exportaciones diarias o API, se aprovechan, pero no son requisito.';

function cuando(m, v) {
  if (!m) return '—';
  const f = String(m).slice(0, 10);
  const h = horaDe(m);
  if (f === v.hoy) return `hoy ${h}`;
  return `${capital(new Date(f + 'T12:00').toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric' }))} ${h}`;
}

const num = (x) => String(x ?? '').replace('.', ',');

// Ejemplo vivo de homologación, tomado de la tabla del motor: el material de la receta con más códigos confirmados
// y una conversión de unidades no entera (si no hay, cualquiera con conversión). Nada fijo en la vista.
function unMaterialTresCodigos(filas, recetas) {
  const grupos = {};
  for (const h of filas) if (h.tipo === 'material' && h.estado === 'confirmada') (grupos[h.codigo_apu] = grupos[h.codigo_apu] || []).push(h);
  const candidatos = Object.entries(grupos).filter(([, g]) => g.length >= 2);
  const puntaje = ([, g]) => (g.some((h) => h.factor && !Number.isInteger(h.factor)) ? 2 : g.some((h) => h.factor && h.factor !== 1) ? 1 : 0);
  const elegido = candidatos.filter((x) => puntaje(x) > 0).sort((a, b) => puntaje(b) - puntaje(a))[0];
  if (!elegido) return null;
  const [apu, g] = elegido;
  const mat = recetas.flatMap((r) => lista(r.materiales)).find((x) => x.material === apu) || {};
  return { apu, nombre: mat.nombre || '', unidad: mat.unidad || g[0].unidad_destino, filas: g };
}

const SEM_MOTOR = { al_dia: 'verde', atrasada: 'ambar', falta: 'rojo' };
function fuentesDe(v) {
  const fr = lista(obj(v.motor && v.motor.fuentes).frescura);
  if (!fr.length) return lista(obj(v.fuentes).filas);
  return fr.map((f) => ({ fuente: f.nombre || f.fuente, origen: f.origen, cuando: f.cuando_se_lee, ultima: f.ultima, edad: f.edad, semaforo: SEM_MOTOR[f.estado] || 'gris',
    regla: f.regla, si_no_llega: f.si_no_llega, nivel: f.nivel, registros: f.filas, cuarentena: f.en_cuarentena ? f.motivo_cuarentena : '' }));
}

export default {
  id: 'datos', titulo: 'Datos y receta', icono: 'datos',
  bajada: 'De dónde sale cada dato, cuándo se lee y qué tan fresco está. La receta de cada partida y sus seis variables.',
  cuenta(v) {
    const n = fuentesDe(v).filter((f) => f.semaforo === 'ambar' || f.semaforo === 'rojo').length;
    return n ? { n, tono: 'warn' } : null;
  },
  render(v) {
    const fuentes = fuentesDe(v);
    const m = obj(v.motor && v.motor.fuentes);
    const preguntas = lista(m.preguntas_1730);
    const hom = obj(m.homologacion);
    const filasHom = lista(hom.filas);
    const pendientes = filasHom.filter((h) => h.estado === 'propuesta');
    const tres = unMaterialTresCodigos(filasHom, lista(v.recetas));
    const sos = obj(m.stock_sospechoso);
    const alertas = lista(sos.materiales).filter((x) => x.alerta);
    const escalera = ESCALERA;   // §19.3 (la tabla de la ESPEC manda sobre la de §5)
    const rol = (pid) => (lista(v.personas).find((p) => p.id === pid) || {}).rol || pid;
    const vars = lista(v.variables);
    const recetas = lista(v.recetas);
    return html`
      <section class="card" style="overflow:hidden"><div class="card-h"><h3>Fuentes de datos</h3><span class="sub">cada dato guarda su fuente y su hora</span>
        <div class="der small muted">Bases: una carga por semana · 17:30 foto del día · 18:00 revisión · recálculo con cada respuesta</div></div>
        <div class="aviso" style="margin:0 1rem .7rem">${icono('info')}<div><b>Carga semanal.</b> ${FRASE_SEMANAL}</div></div>
        <table class="tabla"><thead><tr><th>Fuente</th><th>Cuándo se lee</th><th>Última carga</th><th>Frescura</th><th>Si no llega</th><th>Nivel</th><th class="r">Registros</th></tr></thead>
        <tbody>${fuentes.map((f) => html`<tr><td><b>${f.fuente}</b>${f.origen ? html`<div class="xs muted mono">${f.origen}</div>` : ''}${f.nota ? html`<div class="xs" style="color:var(--warn)">${f.nota}</div>` : ''}</td><td class="small">${f.cuando}</td>
          <td class="num small nowrap">${cuando(f.ultima, v)}${f.edad ? html`<div class="xs muted">${f.edad}</div>` : ''}</td><td class="nowrap"><span class="semaforo ${f.semaforo}"></span><span class="small">${SEM[f.semaforo] || f.semaforo}</span>${f.regla ? html`<div class="xs muted" style="max-width:15rem;white-space:normal">${f.regla}</div>` : ''}</td>
          <td class="small muted">${f.si_no_llega}</td><td class="small nowrap">${f.nivel ?? ''}</td><td class="r num small">${f.registros ?? ''} <span class="muted xs">${f.unidad || ''}</span></td></tr>`)}</tbody></table></section>
      ${preguntas.length || alertas.length || hom.filas ? html`<div class="tres-c">
        <section class="card"><div class="card-h"><h3>Si una carga semanal se atrasa</h3></div><div class="card-b small" style="display:grid;gap:.5rem">
          ${preguntas.length ? preguntas.map((q) => html`<div class="cita"><b>${rol(q.persona_id)}</b> · se suma a su mensaje de las 18:00<div>«${q.texto}»</div></div>`) : html`<div class="muted">Las cargas semanales están vigentes (8 días o menos). Si una se atrasa, el agente se la pide a quien la carga dentro de su mensaje de las 18:00, no en un mensaje aparte.</div>`}</div></section>
        <section class="card"><div class="card-h"><h3>Homologación de códigos</h3><span class="sub">ERP y presupuesto → receta</span></div><div class="card-b small" style="display:grid;gap:.45rem">
          <div><b class="num">${hom.confirmadas ?? 0}</b> ${(hom.confirmadas ?? 0) === 1 ? 'confirmada' : 'confirmadas'} por oficina técnica · <b class="num">${hom.propuestas ?? 0}</b> ${(hom.propuestas ?? 0) === 1 ? 'propuesta, sin confirmar' : 'propuestas, sin confirmar'} · <b class="num">${hom.rechazadas ?? 0}</b> ${(hom.rechazadas ?? 0) === 1 ? 'rechazada' : 'rechazadas'}</div>
          ${tres ? html`<div class="xs"><b>Un material, ${tres.filas.length + 1} códigos</b>
            <div class="mono" style="margin-top:.2rem">${tres.apu} <span class="muted">· receta${tres.nombre ? `, ${tres.nombre}` : ''} (${tres.unidad})</span></div>
            ${tres.filas.map((h) => html`<div><span class="mono">${h.codigo_erp}</span> <span class="muted">«${h.nombre_bodega}» · 1 ${h.unidad_destino} = ${num(h.factor)} ${h.unidad_origen}</span></div>`)}</div>` : ''}
          ${pendientes.map((h) => html`<div class="aviso ambar" style="padding:.55rem .7rem">${icono('espera')}<div class="xs"><b class="mono">${h.codigo_erp}</b> «${h.nombre_bodega}» → <span class="mono">${h.codigo_apu}</span>${h.factor && h.factor !== 1 ? ` (1 ${h.unidad_destino} = ${num(h.factor)} ${h.unidad_origen})` : ''}.
            Lo propuso el agente por similitud de nombre y unidad${h.similitud ? ` (índice ${num(h.similitud)} de 1)` : ''}.
            ${h.preguntado_en ? `Preguntado a oficina técnica ${cuando(h.preguntado_en, v)}; mientras no confirme, no se usa.` : 'Todavía no se le pregunta a oficina técnica; mientras no confirme, no se usa.'}</div></div>`)}
          ${fuentes.filter((f) => f.cuarentena && !pendientes.some((h) => String(f.cuarentena).includes(h.codigo_erp))).map((f) => html`<div class="aviso ambar" style="padding:.55rem .7rem">${icono('espera')}<div class="xs">${f.cuarentena}</div></div>`)}
          <div class="xs muted">El agente propone la equivalencia con una regla fija: compara nombres (60 % palabras en común, 40 % parecido del texto), elige el material más parecido de la receta y saca la conversión de unidades del nombre («25KG» → 1 saco = 25 kg). Oficina técnica la confirma una sola vez. Un código sin confirmar no entra al cálculo.</div></div></section>
        <section class="card"><div class="card-h"><h3>Stock sospechoso</h3><span class="sub">salidas de bodega contra avance</span></div><div class="card-b small" style="display:grid;gap:.45rem">
          ${alertas.length ? alertas.map((a) => html`<div class="aviso ambar" style="padding:.55rem .7rem">${icono('espera')}<div class="xs">${a.texto || `${a.nombre}: ${a.diferencia_pct} %`}</div></div>`) : html`<div class="muted">Las salidas calzan con el avance.</div>`}
          <div class="xs muted">Diferencia mayor a ${sos.umbral_pct ?? 15} % entre lo que el avance consume según la receta y lo que salió de bodega: se avisa al bodeguero y a oficina técnica. No acusa: pide revisar.</div></div></section>
      </div>` : ''}
      <div class="dos">
        <section class="card" style="overflow:hidden"><div class="card-h"><h3>Las seis variables de la receta</h3><span class="sub">fórmula, fuente, responsable y tiempo de reacción</span></div>
          <table class="tabla"><thead><tr><th style="width:13%">Variable</th><th>Pasa si…</th><th style="width:20%">Fuente</th><th style="width:14%">Le pregunta a</th><th style="width:14%">Reacción</th></tr></thead>
          <tbody>${vars.map((x, i) => html`<tr><td><b>${i + 1}. ${x.etiqueta}</b><div class="xs muted">Koskela: ${x.koskela}</div></td><td><div class="formula">${x.formula}</div></td>
            <td class="small">${x.fuente}</td><td class="small">${x.responsable}</td><td class="small">${x.reaccion}</td></tr>`)}</tbody></table>
          <div class="card-b xs muted" style="border-top:1px solid var(--line-2)">Liberada: los seis pasan. En riesgo: algo espera respuesta y su plazo no vence, o arrastre. Bloqueada: un «no hay», un «no llega» o un plazo vencido sin solución. El clima no es una variable de la receta: si un capataz avisa lluvia o viento, el agente se lo pasa al jefe de terreno, y en el cierre queda como causa de no cumplimiento. Plazo de una restricción = inicio de la tarea − tiempo de reacción.</div></section>
        <section class="card"><div class="card-h"><h3>Escalera de integración</h3></div>
          <div class="card-b" style="display:grid;gap:.5rem">${escalera.map(([n, q, e]) => html`<div class="cand"><span class="o">${n}</span><div><b>${q}</b><div class="m">${e}</div></div></div>`)}
            <div class="small muted">Lectura, nunca escritura: el ERP y el programa se leen; lo que cambia el compromiso sale como paquete aprobado por una persona.</div></div></section>
      </div>
      <section><div class="fila" style="margin-bottom:.6rem"><h3 style="font-size:1.05rem">Receta por partida</h3><span class="sub">APU: consumo por unidad, equipo, protocolo, dotación y subcontrato</span></div>
        <div class="recetas">${recetas.map((r) => html`<div class="card receta">
          <h4>${r.nombre} <span class="mono xs muted">${r.id}</span></h4>
          <div class="xs muted" style="margin:.1rem 0 .45rem">Rinde ${String(r.rendimiento_dia).replace('.', ',')} ${r.unidad}/día · ${r.cuadrilla || '—'}${r.dotacion ? ` · dotación ${r.dotacion}` : ''}</div>
          <div class="ln"><span>Material</span><span>${lista(r.materiales).length ? lista(r.materiales).map((m, i) => html`${i ? html`<br>` : ''}${m.nombre}: <b class="num">${String(m.consumo).replace('.', ',')}</b> ${m.unidad}/${r.unidad}`) : html`<span class="muted">no consume de bodega</span>`}</span></div>
          <div class="ln"><span>Equipo</span><span>${lista(r.equipos).join(', ') || html`<span class="muted">no exige</span>`}</span></div>
          <div class="ln"><span>Protocolo</span><span>${lista(r.protocolos).join(', ') || html`<span class="muted">no exige</span>`}</span></div>
          <div class="ln"><span>Subcontrato</span><span>${r.subcontrato || html`<span class="muted">gente propia</span>`}</span></div>
          <div class="ln"><span>Tarea previa</span><span class="muted">según dependencias del programa</span></div>
        </div>`)}</div></section>`;
  },
};
