// Cancha Lista · Configuración de la obra (ESPEC §24): la usan el jefe de terreno y oficina técnica.
// Lee y escribe la misma base que usa el agente. Personas por cargo, nunca por nombre; teléfono completo solo al editar.
import { html, icono, LOGO, toast, aplicarTema, alternarTema, lista, obj, capital } from './nucleo.js';

const SECCIONES = [
  { id: 'equipo', titulo: 'Equipo de la obra', icono: 'persona', edita: 'equipo',
    bajada: 'Cada persona aparece por su cargo. El agente le escribe solo si está activa y, en modo en vivo, si su WhatsApp está autorizado.' },
  { id: 'cuadrillas', titulo: 'Cuadrillas y partidas', icono: 'lista', edita: 'cuadrillas',
    bajada: 'Quién manda cada cuadrilla, cuántos trabajadores tiene y qué partidas ejecuta.' },
  { id: 'cargas', titulo: 'Carga semanal', icono: 'descarga', edita: 'cargas',
    bajada: 'Programa, bodega, órdenes de compra y protocolos, una vez por semana, con los archivos que la obra ya tiene. Lo que cambia en la semana llega por WhatsApp.' },
  { id: 'receta', titulo: 'Receta', icono: 'datos', edita: 'receta',
    bajada: 'Por partida: los materiales por unidad y los requisitos. El agente la usa desde el próximo cálculo.' },
  { id: 'confirmaciones', titulo: 'Confirmaciones', icono: 'ok', edita: 'confirmaciones',
    bajada: 'Las mismas preguntas que hoy le llegan por WhatsApp a oficina técnica: códigos que no calzan y protocolos por aprobar.' },
  { id: 'reloj', titulo: 'Reloj y umbrales', icono: 'reloj', edita: 'reloj',
    bajada: 'A qué hora actúa el agente y con qué márgenes. Mientras dure la demo, el ensayo usa las horas por defecto.' },
  { id: 'bitacora', titulo: 'Bitácora de cambios', icono: 'cambios', edita: 'bitacora',
    bajada: 'Cada cambio de configuración, con quién lo hizo, cuándo, qué había antes y qué quedó.' },
];
const porId = Object.fromEntries(SECCIONES.map((s) => [s.id, s]));
const ROLES = { 'PER-JT': 'Jefe de terreno', 'PER-OT': 'Oficina técnica' };
const GRUPO_ROL = [
  ['Dirección de la obra', ['jefe_obra', 'jefe_terreno', 'oficina_tecnica']],
  ['Capataces', ['capataz']],
  ['Bodega', ['bodega']],
  ['Subcontratos', ['contacto_subcontrato']],
];
const ROL_TXT = { jefe_obra: 'Jefe de obra', jefe_terreno: 'Jefe de terreno', oficina_tecnica: 'Oficina técnica', capataz: 'Capataz',
  bodega: 'Bodega', contacto_subcontrato: 'Subcontrato' };
const SEMANALES = ['programa', 'stock', 'ordenes_compra', 'protocolos'];
const POR_WHATSAPP = ['avance', 'cuadrillas', 'subcontratos'];
const DIAS = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'];

aplicarTema();
const est = {
  d: null, firma: '', previa: {}, archivo: {},
  quien: localStorage.getItem('cancha.obra.quien') in ROLES ? localStorage.getItem('cancha.obra.quien') : 'PER-JT',
};
const $ = (id) => document.getElementById(id);
const ruta = () => { const h = (location.hash || '').slice(1); return porId[h] ? h : 'equipo'; };

// ---------- estructura
$('app').innerHTML = String(html`
  <div class="shell">
    <aside class="lateral">
      <div class="marca">${LOGO}<div><div class="nombre">Cancha Lista</div><div class="lema">Configuración de la obra</div></div></div>
      <div class="obra" id="obra"><b>—</b><span class="muted">cargando…</span></div>
      <nav class="nav" id="nav"></nav>
      <div class="pie">
        <p class="xs obra-sinlogin">Prototipo sin login: solo desde este computador.</p>
        <div class="fila"><a class="btn peq" href="/" id="volver">${icono('flecha')} Volver al panel</a>
          <button class="btn peq suave" id="tema" title="Cambiar tema">${icono('luna')}</button></div>
      </div>
    </aside>
    <div class="principal">
      <header class="barra">
        <div class="titulo"><h1 id="titulo">—</h1><div class="bajada" id="bajada"></div></div>
        <div class="obra-quien" role="group" aria-label="Entro como">
          <span class="k">Entro como</span>
          ${Object.entries(ROLES).map(([id, t]) => html`<button type="button" class="obra-rol" data-quien="${id}" aria-pressed="false">${t}</button>`)}
        </div>
      </header>
      <main id="pantalla" tabindex="-1"></main>
    </div>
  </div>
  <div class="obra-modal-fondo" id="modal-fondo"></div>
  <div class="obra-modal" id="modal" role="dialog" aria-modal="true" aria-hidden="true"></div>`);

// ---------- datos
async function cargar() {
  try {
    const r = await fetch('/obra.json', { cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const d = await r.json();
    const firma = JSON.stringify(d);
    if (firma === est.firma) return;
    est.firma = firma;
    est.d = d;
    pintar();
  } catch (e) {
    if (!est.d) $('pantalla').innerHTML = String(html`<div class="vacio">${icono('info')}<div>No pude leer la configuración: ${e.message}</div></div>`);
  }
}
async function api(accion, cuerpo = {}) {
  const r = await fetch('/api/obra/' + accion, {
    method: 'POST', headers: { 'x-cancha': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify({ quien: est.quien, ...cuerpo }),
  });
  let j = {};
  try { j = await r.json(); } catch { /* sin cuerpo */ }
  if (!r.ok) {
    const e = new Error(r.status === 501 ? 'Esta acción se conecta cuando el backend de configuración esté publicado.' : (j.detail || 'No se pudo (' + r.status + ')'));
    e.status = r.status;
    throw e;
  }
  return j.resultado;
}
async function hacer(boton, accion, cuerpo, ok) {
  if (boton) boton.disabled = true;
  try {
    const res = await api(accion, cuerpo);
    toast((res && typeof res === 'object' && (res.mensaje || res.texto)) || ok || 'Guardado. Queda en la bitácora.');
    est.firma = '';
    await cargar();
    return res ?? true;
  } catch (e) {
    toast(e.message, e.status === 501 ? '' : 'error');
    return null;
  } finally { if (boton) boton.disabled = false; }
}

// ---------- utilidades de presentación
const puedeEditar = (sec) => { const ed = obj(est.d?.edita)[sec]; return !ed || ed === est.quien; };
const editor = (sec) => ROLES[obj(est.d?.edita)[sec]] || '';
const dis = (sec) => (puedeEditar(sec) ? '' : `disabled title="Lo edita ${editor(sec)}"`);
const punto = (tono, texto) => html`<span class="obra-estado ${tono || 'gris'}"><i></i>${texto}</span>`;
function fechaCorta(t) {
  const s = String(t || '');
  if (!/^\d{4}-\d{2}-\d{2}/.test(s)) return s || '—';
  const f = new Date(s.slice(0, 10) + 'T12:00:00');
  const dia = `${DIAS[f.getDay()]} ${Number(s.slice(8, 10))}`;
  return s.length >= 16 ? `${dia}, ${s.slice(11, 16)}` : dia;
}
const tel = (p) => p.telefono_sufijo || (p.tiene_telefono ? '···' : '—');

function permiso(sec) {
  if (sec === 'bitacora') return html`<p class="obra-permiso">Solo lectura para todos: la bitácora no se edita.</p>`;
  return puedeEditar(sec)
    ? html`<p class="obra-permiso edita">Editas esta sección como ${ROLES[est.quien]}.</p>`
    : html`<p class="obra-permiso">Solo lectura: esta sección la edita ${editor(sec)}. Cambia arriba «Entro como» para editarla.</p>`;
}

// ---------- 1. Equipo
function vistaEquipo(d) {
  const eq = lista(d.equipo);
  const activos = eq.filter((p) => p.activo).length;
  const aut = eq.filter((p) => p.whatsapp_autorizado && p.activo).length;
  const grupos = GRUPO_ROL.map(([g, roles]) => [g, eq.filter((p) => roles.includes(p.rol))]).filter(([, ps]) => ps.length);
  const otros = eq.filter((p) => !GRUPO_ROL.some(([, r]) => r.includes(p.rol)));
  if (otros.length) grupos.push(['Otros', otros]);
  return html`
    <div class="obra-resumen">
      <div><b>${eq.length}</b><span>personas</span></div><div><b>${activos}</b><span>activas</span></div>
      <div><b>${aut}</b><span>con WhatsApp autorizado</span></div>
      <div class="obra-nota">${d.en_vivo ? 'Modo en vivo: el agente escribe por WhatsApp a los autorizados.' : 'Modo demo: todo va a la bandeja. La autorización vale solo en modo en vivo.'}</div>
      <button class="btn primario" data-hacer="agregar" ${dis('equipo')}>${icono('persona')} Agregar persona</button>
    </div>
    <div class="card"><table class="tabla obra-tabla">
      <thead><tr><th>Cargo</th><th>Empresa</th><th>Cuadrilla</th><th>Teléfono</th><th>WhatsApp</th><th>Estado</th><th class="r">Acciones</th></tr></thead>
      ${grupos.map(([g, ps]) => html`<tbody><tr class="obra-grupo"><td colspan="7">${g}</td></tr>
        ${ps.map((p) => html`<tr class="${p.activo ? '' : 'inactiva'}" data-persona="${p.id}">
          <td><b>${p.cargo}</b></td>
          <td>${p.empresa || '—'}</td>
          <td>${lista(p.cuadrillas).map((q) => q.nombre).join(', ') || '—'}</td>
          <td class="mono">${tel(p)}</td>
          <td>${punto(obj(p.whatsapp).tono, obj(p.whatsapp).texto || '—')}</td>
          <td>${p.activo ? 'Activa' : 'Inactiva'}</td>
          <td class="r obra-acciones">
            <button class="btn peq" data-hacer="editar" data-id="${p.id}" ${dis('equipo')}>Editar</button>
            ${p.activo && p.tiene_telefono && !p.whatsapp_autorizado ? html`<button class="btn peq" data-hacer="autorizar" data-id="${p.id}" ${dis('equipo')}>Autorizar WhatsApp</button>` : ''}
            ${p.whatsapp_autorizado ? html`<button class="btn peq suave" data-hacer="desautorizar" data-id="${p.id}" ${dis('equipo')}>Quitar WhatsApp</button>` : ''}
            <button class="btn peq suave" data-hacer="reemplazar" data-id="${p.id}" ${dis('equipo')}>Reemplazar</button>
            <button class="btn peq suave" data-hacer="${p.activo ? 'desactivar' : 'activar'}" data-id="${p.id}" ${dis('equipo')}>${p.activo ? 'Desactivar' : 'Activar'}</button>
          </td></tr>`)}</tbody>`)}
    </table></div>
    <p class="xs muted">Nunca se borra a nadie: al desactivar o reemplazar, el historial de mensajes y reportes queda. El número completo solo se ve al editar.</p>`;
}

// ---------- 2. Cuadrillas
function vistaCuadrillas(d) {
  const capataces = lista(obj(d.opciones).capataces).length ? lista(obj(d.opciones).capataces)
    : lista(d.equipo).filter((p) => p.rol === 'capataz' && p.activo);
  return html`<div class="card"><table class="tabla obra-tabla">
    <thead><tr><th>Cuadrilla</th><th>Empresa</th><th>Capataz</th><th class="r">Trabajadores</th><th>Partidas que ejecuta</th><th></th></tr></thead>
    <tbody>${lista(d.cuadrillas).map((q) => html`<tr data-cuadrilla="${q.id}">
      <td><b>${q.nombre}</b><div class="xs muted">${q.especialidad || ''}</div></td>
      <td>${q.empresa || '—'}${q.empresa_tipo === 'subcontrato' ? html`<div class="xs muted">subcontrato</div>` : ''}</td>
      <td><select class="obra-campo" data-campo="capataz_id" ${dis('cuadrillas')}>
        ${capataces.map((p) => html`<option value="${p.id}" ${p.id === q.capataz_id ? 'selected' : ''}>${p.cargo}</option>`)}
        ${q.capataz_id && !capataces.some((p) => p.id === q.capataz_id) ? html`<option value="${q.capataz_id}" selected>${q.capataz || q.capataz_id}</option>` : ''}
      </select></td>
      <td class="r"><input class="obra-campo num" type="number" min="1" max="50" step="1" value="${q.trabajadores ?? ''}" data-campo="trabajadores" ${dis('cuadrillas')}></td>
      <td>${lista(q.partidas).map((p) => p.nombre).join(' · ') || '—'}${q.tareas_abiertas ? html`<div class="xs muted">${q.tareas_abiertas} ${q.tareas_abiertas === 1 ? 'tarea abierta' : 'tareas abiertas'}</div>` : ''}</td>
      <td class="r"><button class="btn peq" data-hacer="guardar_cuadrilla" data-id="${q.id}" ${dis('cuadrillas')}>Guardar</button></td>
    </tr>`)}</tbody></table></div>
    <p class="xs muted">El número de trabajadores entra en la fórmula de la reserva (horas-hombre = trabajadores × 8 h × días). Cambiar el capataz cambia a quién le escribe el agente desde el próximo mensaje.</p>`;
}

// ---------- 3. Carga semanal
function estadoFuente(f) {
  if (!f.ultima || f.estado === 'falta') return ['bad', 'Sin carga'];
  if (f.estado === 'al_dia') return ['ok', 'Al día'];
  if (f.estado === 'vencida' || f.estado === 'atrasada') return ['warn', 'Vencida: se pide a su responsable a las 18:00'];
  return ['gris', capital(String(f.estado || '').replace(/_/g, ' '))];
}
function vistaCargas(d) {
  const fs = lista(d.fuentes);
  const sem = fs.filter((f) => f.fuente_base || SEMANALES.includes(f.fuente));
  const otras = fs.filter((f) => POR_WHATSAPP.includes(f.fuente));
  return html`<div class="obra-cargas">${sem.map((f) => {
    const [tono, txt] = estadoFuente(f);
    const pv = est.previa[f.fuente];
    return html`<section class="card obra-fuente" data-fuente="${f.fuente}">
      <div class="card-h"><h3>${f.nombre || f.fuente}</h3><div class="der">${punto(tono, txt)}</div></div>
      <div class="card-b">
        <dl class="obra-dl">
          <dt>Última carga</dt><dd>${f.ultima ? html`${fechaCorta(f.ultima)} · ${f.edad || ''}${f.filas ? ` · ${f.filas} filas` : ''}` : '—'}</dd>
          <dt>Archivo</dt><dd>${f.origen || '—'}</dd>
          <dt>Regla</dt><dd>${f.regla || `al día si tiene 8 días o menos${f.vence ? ` (vence el ${fechaCorta(f.vence).split(',')[0]})` : ''}`}</dd>
          ${lista(f.columnas).length ? html`<dt>Columnas</dt><dd class="mono xs">${lista(f.columnas).join(' ; ')}</dd>` : ''}
          ${f.en_cuarentena ? html`<dt>Cuarentena</dt><dd>${f.en_cuarentena} ${f.en_cuarentena === 1 ? 'código' : 'códigos'} por confirmar${f.motivo_cuarentena ? `: ${f.motivo_cuarentena}` : ''}</dd>` : ''}
        </dl>
        <div class="fila obra-botones">
          <a class="btn peq" href="/obra/plantilla/${f.fuente}.csv" download>${icono('descarga')} Bajar plantilla</a>
          <label class="btn peq ${puedeEditar('cargas') ? '' : 'off'}">${icono('enviar')} Subir CSV
            <input type="file" accept=".csv,text/csv" data-subir="${f.fuente}" hidden ${puedeEditar('cargas') ? '' : 'disabled'}></label>
        </div>
        ${pv ? vistaPrevia(f.fuente, pv) : ''}
      </div></section>`;
  })}</div>
  <p class="xs muted">${otras.length ? `${otras.map((f) => f.nombre || f.fuente).join(', ')} no son bases: llegan todos los días por WhatsApp (cierre de las 17:00, plan de las 07:00 y revisión de las 18:00). ` : ''}Subir un archivo nunca borra lo que el archivo no trae. Si bajas la plantilla y la subes sin cambios, la vista previa dice «sin cambios».</p>`;
}
function vistaPrevia(fuente, pv) {
  const cambios = lista(pv.cambios), errores = lista(pv.errores);
  const sinCambios = pv.sin_cambios || (!cambios.length && !errores.length);
  return html`<div class="obra-previa">
    <div class="obra-previa-h"><b>Vista previa</b> · ${est.archivo[fuente] || 'archivo'} · ${num(Array.isArray(pv.filas) ? pv.filas.length : pv.filas)} filas leídas · ${cambios.length} ${cambios.length === 1 ? 'cambio' : 'cambios'} · ${errores.length} ${errores.length === 1 ? 'error' : 'errores'}${lista(pv.cuarentena).length ? ` · ${lista(pv.cuarentena).length} en cuarentena` : ''}</div>
    ${pv.resumen ? html`<p class="xs muted" style="margin:0">${fmt(pv.resumen)}</p>` : ''}
    ${sinCambios ? html`<p class="obra-ok">Sin cambios respecto de lo vigente.</p>` : ''}
    ${cambios.length ? html`<table class="tabla obra-tabla compacta"><thead><tr><th>Fila</th><th>Qué</th><th>Antes</th><th>Queda</th></tr></thead><tbody>
      ${cambios.slice(0, 12).map((c) => html`<tr><td class="mono">${c.fila ?? '—'}</td><td>${c.texto || c.que || [c.accion === 'agregar' ? 'Agrega' : 'Modifica', c.id].filter(Boolean).join(' ')}</td><td class="muted">${fmt(c.antes)}</td><td><b>${fmt(c.despues ?? c.queda)}</b></td></tr>`)}
      ${cambios.length > 12 ? html`<tr><td colspan="4" class="muted">y ${cambios.length - 12} más</td></tr>` : ''}</tbody></table>` : ''}
    ${errores.length ? html`<table class="tabla obra-tabla compacta errores"><thead><tr><th>Fila</th><th>Error</th></tr></thead><tbody>
      ${errores.slice(0, 12).map((e) => html`<tr><td class="mono">${e.fila ?? '—'}</td><td>${e.texto || e.error || e.mensaje || e}</td></tr>`)}</tbody></table>
      <p class="xs obra-mal">Corrige esas filas y vuelve a subir el archivo: con errores no se aplica nada.</p>` : ''}
    ${lista(pv.cuarentena).length ? html`<table class="tabla obra-tabla compacta"><thead><tr><th>Fila</th><th>En cuarentena hasta que oficina técnica confirme</th></tr></thead><tbody>
      ${lista(pv.cuarentena).slice(0, 8).map((q) => html`<tr><td class="mono">${q.fila ?? '—'}</td><td><span class="mono">${q.codigo || ''}</span> ${q.texto || ''}</td></tr>`)}</tbody></table>` : ''}
    <div class="fila obra-botones">
      <button class="btn primario peq" data-hacer="aplicar_carga" data-fuente="${fuente}" ${errores.length || sinCambios || !puedeEditar('cargas') ? 'disabled' : ''}>Aplicar</button>
      <button class="btn peq suave" data-hacer="descartar" data-fuente="${fuente}">Descartar</button>
    </div></div>`;
}
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
const num = (x) => (x === null || x === undefined ? '—' : x);
const fmt = (x) => {
  if (x === null || x === undefined || x === '') return '—';
  if (typeof x === 'object') { const e = Object.entries(x); return e.length ? e.map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v ?? '—'}`).join(' · ') : '—'; }
  return String(x);
};

// ---------- 4. Receta
function vistaReceta(d) {
  const ed = puedeEditar('receta');
  return html`<div class="obra-recetas">${lista(d.receta).map((r) => html`<details class="card obra-receta" data-id="rec-${r.partida_id}" data-partida="${r.partida_id}">
    <summary><b>${r.nombre}</b><span class="muted">${r.unidad ? `por ${r.unidad}` : ''}${r.rendimiento_dia ? ` · rinde ${r.rendimiento_dia} ${r.unidad || ''}/día` : ''} · ${plural(lista(r.materiales).length, 'material', 'materiales')}${lista(r.requisitos).length ? ` · ${plural(lista(r.requisitos).length, 'requisito', 'requisitos')}` : ''}</span>${r.editado_por ? html`<span class="xs muted">editada por ${r.editado_por}, ${fechaCorta(r.editado_en)}</span>` : ''}</summary>
    <div class="card-b">
      ${lista(r.materiales).length ? html`<table class="tabla obra-tabla compacta"><thead><tr><th>Material</th><th>Unidad</th><th class="r">Cantidad por ${r.unidad || 'unidad'}</th></tr></thead><tbody>
        ${lista(r.materiales).map((m) => html`<tr><td>${m.nombre || m.material_id}<div class="xs muted mono">${m.material_id}</div></td><td>${m.unidad || '—'}</td>
          <td class="r"><input class="obra-campo num" type="number" step="0.001" min="0" value="${m.cantidad_por_unidad}" data-material="${m.material_id}" ${ed ? '' : 'disabled'}></td></tr>`)}
      </tbody></table>` : html`<p class="muted">Sin materiales en la receta.</p>`}
      <div class="obra-req"><b>Requisitos</b> ${lista(r.requisitos).length ? lista(r.requisitos).map((q) => html`<span class="obra-req-i">${capital(q.tipo)}: ${q.nombre || String(q.referencia || '').replace(/_/g, ' ')}</span>`) : html`<span class="muted">Ni equipo ni protocolo.</span>`}
        ${r.tarea_previa ? html`<span class="obra-req-i">Tarea previa: ${r.tarea_previa.nombre} <span class="muted">(sale del programa)</span></span>` : ''}</div>
      <div class="fila obra-botones"><button class="btn peq" data-hacer="guardar_receta" data-id="${r.partida_id}" ${dis('receta')}>Guardar receta</button></div>
    </div></details>`)}</div>`;
}

// ---------- 5. Confirmaciones
const ABIERTAS = ['propuesta', 'pendiente', 'preguntada', 'por_confirmar', 'en_cuarentena'];
function confirmaciones(d) {
  // contrato (pendientes_ot): homologaciones y protocolos ya son solo lo pendiente, y trae el historial; respaldo: todo junto
  const c = obj(d.confirmaciones);
  const homs = lista(c.homologaciones), protos = lista(c.protocolos);
  if (Array.isArray(c.historial)) {
    return { pend: homs, ppend: protos, hechas: c.historial.map((h) => ({ que: h.que, detalle: h.detalle, quien: h.quien, cuando: h.fecha_hora })) };
  }
  return {
    pend: homs.filter((h) => ABIERTAS.includes(h.estado)),
    ppend: protos.filter((p) => p.estado !== 'aprobado'),
    hechas: [...homs.filter((h) => !ABIERTAS.includes(h.estado)).map((h) => ({ que: `${h.codigo_erp} · ${h.nombre_bodega || ''}`, detalle: capital(h.estado), quien: h.confirmado_por, cuando: h.confirmado_en })),
      ...protos.filter((p) => p.estado === 'aprobado').map((p) => ({ que: `Protocolo de ${String(p.tipo).replace(/_/g, ' ')} · ${p.recinto_id}`, detalle: 'Aprobado', quien: p.aprobado_por, cuando: p.fecha }))]
      .sort((a, b) => String(b.cuando || '').localeCompare(String(a.cuando || ''))),
  };
}
function vistaConfirmaciones(d) {
  const { pend, ppend, hechas } = confirmaciones(d);
  return html`
    <section class="card"><div class="card-h"><h3>Códigos que no calzan</h3><div class="der muted xs">${pend.length} por confirmar</div></div><div class="card-b">
      ${pend.length ? html`<table class="tabla obra-tabla"><thead><tr><th>Código de bodega o ERP</th><th>Propuesta del agente</th><th>Conversión</th><th class="r"></th></tr></thead><tbody>
        ${pend.map((h) => html`<tr><td><b class="mono">${h.codigo_erp}</b><div class="xs muted">${h.nombre_bodega || ''}</div></td>
          <td>${h.nombre_apu || h.codigo_apu || '—'}${h.codigo_apu ? html`<div class="xs muted mono">${h.codigo_apu}</div>` : ''}${h.similitud ? html`<div class="xs muted">parecido ${Math.round(h.similitud * 100)}&nbsp;%</div>` : ''}</td>
          <td>${h.unidad_origen || '—'} → ${h.unidad_apu || h.unidad_destino || '—'}${h.factor && h.factor !== 1 ? html`<div class="xs muted">1 ${h.unidad_origen || ''} = ${h.factor} ${h.unidad_apu || h.unidad_destino || ''}</div>` : ''}</td>
          <td class="r obra-acciones"><button class="btn peq primario" data-hacer="hom_aceptar" data-id="${h.id}" ${dis('confirmaciones')}>Aceptar</button>
            <button class="btn peq" data-hacer="hom_corregir" data-id="${h.id}" ${dis('confirmaciones')}>Corregir</button></td></tr>`)}</tbody></table>
        <p class="xs muted">Es la misma pregunta que le llega por WhatsApp a oficina técnica a las 18:00. Se confirma una sola vez: después el código se traduce solo.</p>`
      : html`<p class="obra-ok">No hay códigos por confirmar. Cuando llega un código nuevo en la carga de bodega, el agente propone la equivalencia y queda aquí (y por WhatsApp a las 18:00).</p>`}
    </div></section>
    <section class="card"><div class="card-h"><h3>Protocolos por aprobar</h3><div class="der muted xs">${ppend.length} ${ppend.length === 1 ? 'pendiente' : 'pendientes'}</div></div><div class="card-b">
      ${ppend.length ? html`<table class="tabla obra-tabla"><thead><tr><th>Recinto</th><th>Protocolo</th><th>Estado</th><th>Tareas que lo requieren</th><th class="r"></th></tr></thead><tbody>
        ${ppend.map((p) => html`<tr><td>${p.lugar || p.recinto_id}<div class="xs muted mono">${p.recinto_id}</div></td><td>${capital(String(p.tipo).replace(/_/g, ' '))}</td>
          <td>${punto(p.estado === 'rechazado' ? 'bad' : 'warn', capital(p.estado || 'pendiente'))}</td>
          <td>${lista(p.tareas).length ? html`${lista(p.tareas).length} ${lista(p.tareas).length === 1 ? 'tarea' : 'tareas'} <span class="xs muted mono">${lista(p.tareas).slice(0, 3).join(' · ')}</span>` : '—'}</td>
          <td class="r"><button class="btn peq primario" data-hacer="aprobar_protocolo" data-id="${p.id}" ${dis('confirmaciones')}>Aprobar</button></td></tr>`)}</tbody></table>
        <p class="xs muted">Aprobar aquí sigue el mismo camino que la respuesta por WhatsApp: libera la restricción y el agente recalcula lo de mañana.</p>`
      : html`<p class="obra-ok">No hay protocolos pendientes.</p>`}
    </div></section>
    <section class="card"><div class="card-h"><h3>Ya confirmado</h3><div class="der muted xs">${hechas.length ? `los últimos ${Math.min(10, hechas.length)}` : ''}</div></div><div class="card-b">
      ${hechas.length ? html`<table class="tabla obra-tabla compacta"><thead><tr><th>Qué</th><th>Detalle</th><th>Quién</th><th>Cuándo</th></tr></thead><tbody>
        ${hechas.slice(0, 10).map((h) => html`<tr><td>${h.que}</td><td>${fmt(h.detalle)}</td><td>${quien(h.quien)}</td><td class="nowrap">${fechaCorta(h.cuando)}</td></tr>`)}</tbody></table>`
      : html`<p class="muted">Todavía nada.</p>`}
    </div></section>`;
}
const quien = (q) => ROLES[q] || lista(est.d?.equipo).find((p) => p.id === q)?.cargo || q || '—';

// ---------- 6. Reloj y umbrales
function vistaReloj(d) {
  const r = obj(d.reloj);
  const ed = puedeEditar('reloj');
  return html`${r.nota ? html`<p class="obra-permiso">${r.nota}</p>` : ''}
  <section class="card"><div class="card-h"><h3>Horas del agente</h3><div class="der xs muted">entre 20:00 y 07:00 no escribe</div></div><div class="card-b">
    <table class="tabla obra-tabla compacta"><thead><tr><th>Hora</th><th>Qué hace</th><th>Por defecto</th></tr></thead><tbody>
      ${lista(r.horas).map((h) => html`<tr><td><input class="obra-campo" type="time" value="${h.hora}" data-hora="${h.clave}" ${ed ? '' : 'disabled'}></td>
        <td>${h.que}${h.a_quien ? html`<div class="xs muted">${h.a_quien}</div>` : ''}</td><td class="mono muted">${h.defecto || '—'}${h.cambiado ? html` <span class="obra-cambiado">cambiada</span>` : ''}</td></tr>`)}</tbody></table>
  </div></section>
  <section class="card"><div class="card-h"><h3>Umbrales</h3></div><div class="card-b">
    ${lista(r.umbrales).length ? html`<table class="tabla obra-tabla compacta"><thead><tr><th>Umbral</th><th class="r">Valor</th><th>Por defecto</th></tr></thead><tbody>
      ${lista(r.umbrales).map((u) => html`<tr><td>${u.que || u.clave}</td><td class="r nowrap"><input class="obra-campo num" type="number" step="any" value="${u.valor}" data-umbral="${u.clave}" ${ed ? '' : 'disabled'}> ${u.unidad || ''}</td><td class="mono muted">${u.defecto === null || u.defecto === undefined ? '—' : String(u.defecto).replace('.', ',')}${u.cambiado ? html` <span class="obra-cambiado">cambiado</span>` : ''}</td></tr>`)}</tbody></table>`
      : html`<p class="muted">Media jornada mínima para mover una cuadrilla, días de mirada y diferencia de stock: se publican con el backend de configuración.</p>`}
  </div></section>
  <div class="fila"><button class="btn primario" data-hacer="guardar_reloj" ${dis('reloj')}>Guardar horas y umbrales</button>
    <span class="xs muted">Cada cambio queda en la bitácora con quién y cuándo.</span></div>`;
}

// ---------- 7. Bitácora
function vistaBitacora(d) {
  const b = lista(d.bitacora);
  if (!b.length) return html`<div class="vacio">${icono('cambios')}<div>Todavía no hay cambios de configuración. Cada cambio queda aquí con quién, cuándo, qué había antes y qué quedó.</div></div>`;
  return html`<div class="card"><table class="tabla obra-tabla">
    <thead><tr><th>Cuándo</th><th>Quién</th><th>Sección</th><th>Qué</th><th>Antes</th><th>Queda</th></tr></thead>
    <tbody>${b.map((x) => html`<tr><td class="nowrap">${fechaCorta(x.fecha_hora || x.cuando)}</td><td>${quien(x.quien)}</td><td>${capital(String(x.seccion || '').replace(/_/g, ' '))}</td>
      <td>${x.que || ''}</td><td class="muted">${fmt(x.antes)}</td><td><b>${fmt(x.despues ?? x.queda)}</b></td></tr>`)}</tbody></table></div>`;
}

const VISTAS = { equipo: vistaEquipo, cuadrillas: vistaCuadrillas, cargas: vistaCargas, receta: vistaReceta,
  confirmaciones: vistaConfirmaciones, reloj: vistaReloj, bitacora: vistaBitacora };

// ---------- pintado
function pintar() {
  const d = est.d;
  const id = ruta();
  const s = porId[id];
  $('nav').innerHTML = String(html`<div class="grupo">Secciones</div>${SECCIONES.map((x, i) => html`<a href="#${x.id}" class="${x.id === id ? 'on' : ''}" title="${i + 1}. ${x.titulo}">${icono(x.icono)}<span>${x.titulo}</span>${
    x.id === 'confirmaciones' && d ? cuentaConf(d) : ''}</a>`)}`);
  $('titulo').innerHTML = String(html`${icono(s.icono)} ${s.titulo}`);
  $('bajada').textContent = s.bajada;
  for (const b of document.querySelectorAll('[data-quien]')) { const on = b.dataset.quien === est.quien; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); }
  if (!d) { $('pantalla').innerHTML = '<div class="vacio">Cargando la configuración…</div>'; return; }
  const o = obj(d.obra);
  $('obra').innerHTML = String(html`<b>${o.nombre || 'Obra'}</b><span class="muted">${capital(o.etapa || '')}${o.pisos ? ` · ${o.pisos} pisos` : ''}</span>`);
  const abiertos = new Set([...document.querySelectorAll('details[open][data-id]')].map((x) => x.dataset.id));
  const arriba = $('pantalla').scrollTop;
  let cuerpo;
  try { cuerpo = VISTAS[id](d); } catch (e) { console.error(e); cuerpo = html`<div class="vacio">${icono('info')}<div>Esta sección no pudo dibujarse: ${e.message}</div></div>`; }
  $('pantalla').innerHTML = String(html`<div class="pantalla obra-sec" data-p="${id}">
    ${permiso(s.edita)}
    ${d.respaldo && id !== 'bitacora' ? html`<p class="obra-permiso xs">Vista de lectura: las acciones se conectan cuando se publique el backend de configuración.</p>` : ''}
    ${cuerpo}</div>`);
  for (const k of abiertos) { const x = document.querySelector(`details[data-id="${k}"]`); if (x) x.open = true; }
  $('pantalla').scrollTop = arriba;
}
function cuentaConf(d) {
  const { pend, ppend } = confirmaciones(d);
  const n = pend.length + ppend.length;
  return n ? html`<span class="n">${n}</span>` : '';
}

// ---------- modal (formularios y confirmaciones)
let alConfirmar = null;
function abrirModal(titulo, cuerpo, { boton = 'Guardar', peligro = false, fn } = {}) {
  alConfirmar = fn;
  $('modal').innerHTML = String(html`<form class="obra-form" id="modal-form" novalidate>
    <h2>${titulo}</h2>${cuerpo}
    <div class="fila obra-botones"><button type="button" class="btn suave" data-cerrar>Cancelar</button>
      <button type="submit" class="btn ${peligro ? 'peligro' : 'primario'}" id="modal-ok">${boton}</button></div></form>`);
  $('modal').classList.add('on'); $('modal').setAttribute('aria-hidden', 'false'); $('modal-fondo').classList.add('on');
  setTimeout(() => ($('modal').querySelector('input:not([readonly]), select') || $('modal-ok')).focus(), 30);
}
function cerrarModal() {
  alConfirmar = null;
  $('modal').classList.remove('on'); $('modal').setAttribute('aria-hidden', 'true'); $('modal-fondo').classList.remove('on');
}
const persona = (pid) => lista(est.d?.equipo).find((p) => p.id === pid) || {};
function empresas() {
  const m = new Map();
  for (const p of lista(est.d?.equipo)) if (p.empresa_id) m.set(p.empresa_id, p.empresa || p.empresa_id);
  for (const e of lista(est.d?.empresas)) m.set(e.id, e.nombre);
  return [...m];
}
const opciones = () => obj(est.d?.opciones);
function camposAgregar() {
  const o = opciones();
  const roles = lista(o.roles).length ? lista(o.roles).map((r) => [r.rol, r.nombre]) : Object.entries(ROL_TXT);
  const esp = lista(o.especialidades), emp = lista(o.empresas).length ? lista(o.empresas).map((e) => [e.id, e.nombre]) : empresas();
  return html`
    <label>Rol<select name="rol">${roles.map(([k, t]) => html`<option value="${k}" ${k === 'capataz' ? 'selected' : ''}>${t}</option>`)}</select></label>
    <label>Especialidad o empresa<select name="especialidad_o_empresa">
      ${esp.length ? html`<optgroup label="Especialidad">${esp.map((e) => html`<option value="${e.codigo}">${e.nombre}</option>`)}</optgroup>` : ''}
      <optgroup label="Empresa">${emp.map(([k, t]) => html`<option value="${k}">${t}</option>`)}</optgroup></select>
      <small>El cargo se arma solo: «Capataz de tabiquería», «Subcontrato sanitario». Nunca se guarda el nombre de la persona.</small></label>
    <label>Teléfono, con código de país<input name="telefono" inputmode="tel" placeholder="+56 9 1234 5678" autocomplete="off" required></label>
    <p class="xs muted" style="margin:0">Parte sin autorización de WhatsApp: se autoriza después, con confirmación.</p>`;
}
function camposPersona(p, telefono) {
  const emp = lista(opciones().empresas).length ? lista(opciones().empresas).map((e) => [e.id, e.nombre]) : empresas();
  return html`
    <label>Cargo<input value="${p.cargo || ''}" readonly><small>El cargo no se edita aquí: para cambiar quién lo ocupa, usa «Reemplazar».</small></label>
    <label>Empresa<select name="empresa_id">${emp.map(([k, t]) => html`<option value="${k}" ${k === p.empresa_id ? 'selected' : ''}>${t}</option>`)}</select></label>
    <label>Teléfono<input name="telefono" value="${telefono || ''}" data-antes="${telefono || ''}" inputmode="tel" placeholder="+56 9 1234 5678" autocomplete="off">
      <small>Completo solo aquí; en la lista se ve como ···NNNN.${p.whatsapp_autorizado ? ' Si lo cambias, se le quita la autorización de WhatsApp hasta confirmar el número nuevo.' : ''}</small></label>`;
}
const leer = () => Object.fromEntries(new FormData($('modal-form')).entries());

async function telefonoDe(pid) {
  try { return obj(await api('telefono', { persona_id: pid })).telefono || ''; } catch { return ''; }
}

// ---------- eventos
document.addEventListener('click', async (ev) => {
  const q = ev.target.closest('[data-quien]');
  if (q) { est.quien = q.dataset.quien; localStorage.setItem('cancha.obra.quien', est.quien); pintar(); return; }
  if (ev.target.closest('[data-cerrar]') || ev.target.id === 'modal-fondo') { cerrarModal(); return; }
  const b = ev.target.closest('[data-hacer]');
  if (!b || b.disabled) return;
  const que = b.dataset.hacer, id = b.dataset.id;
  const p = persona(id);
  if (que === 'agregar') {
    abrirModal('Agregar persona', camposAgregar(), { boton: 'Agregar', fn: (f) => hacer(null, 'agregar_persona', f, 'Persona agregada. Queda en la bitácora.') });
  } else if (que === 'editar') {
    const t = await telefonoDe(id);
    abrirModal(`Editar · ${p.cargo}`, camposPersona(p, t), { fn: (f) => {
      const cuerpo = { persona_id: id };
      if (f.empresa_id && f.empresa_id !== p.empresa_id) cuerpo.empresa_id = f.empresa_id;
      if ((f.telefono || '') !== (t || '')) cuerpo.telefono = f.telefono;
      if (Object.keys(cuerpo).length === 1) { toast('No cambiaste nada.'); return true; }
      return hacer(null, 'guardar_persona', cuerpo);
    } });
  } else if (que === 'autorizar') {
    abrirModal('Autorizar WhatsApp', html`<p class="obra-pregunta">El agente podrá escribirle por WhatsApp a <b class="mono">${p.telefono_sufijo}</b> (solo en modo en vivo). ¿Autorizar?</p>
      <p class="xs muted">${p.cargo}. En la demo normal todo sigue yendo a la bandeja.</p>`,
    { boton: 'Autorizar', fn: () => hacer(null, 'autorizar_whatsapp', { persona_id: id, autorizar: true }, 'WhatsApp autorizado. Queda en la bitácora.') });
  } else if (que === 'desautorizar') {
    abrirModal('Quitar WhatsApp', html`<p class="obra-pregunta">El agente deja de escribirle por WhatsApp a <b class="mono">${p.telefono_sufijo}</b>. ¿Quitar la autorización?</p>`,
      { boton: 'Quitar', peligro: true, fn: () => hacer(null, 'autorizar_whatsapp', { persona_id: id, autorizar: false }, 'Autorización quitada. Queda en la bitácora.') });
  } else if (que === 'desactivar' || que === 'activar') {
    const on = que === 'activar';
    abrirModal(on ? 'Activar' : 'Desactivar', html`<p class="obra-pregunta">${on ? `El agente vuelve a escribirle a ${p.cargo}.` : `El agente deja de escribirle a ${p.cargo}. Su historial queda.`} ¿${on ? 'Activar' : 'Desactivar'}?</p>`,
      { boton: on ? 'Activar' : 'Desactivar', peligro: !on, fn: () => hacer(null, 'activar_persona', { persona_id: id, activo: on }) });
  } else if (que === 'reemplazar') {
    abrirModal(`Reemplazar · ${p.cargo}`, html`<p class="obra-pregunta">La persona nueva ocupa el cargo «${p.cargo}»: sus cuadrillas, tareas abiertas y restricciones pendientes pasan a ella sin moverse. La anterior queda inactiva, con su historial.</p>
      <label>Teléfono de la persona nueva, con código de país<input name="telefono" inputmode="tel" placeholder="+56 9 1234 5678" autocomplete="off" required></label>`,
    { boton: 'Reemplazar', fn: (f) => hacer(null, 'reemplazar_persona', { persona_id: id, telefono: f.telefono }, 'Cargo traspasado. Queda en la bitácora.') });
  } else if (que === 'guardar_cuadrilla') {
    const fila = b.closest('tr');
    await hacer(b, 'guardar_cuadrilla', { cuadrilla_id: id, capataz_id: fila.querySelector('[data-campo="capataz_id"]').value,
      trabajadores: Number(fila.querySelector('[data-campo="trabajadores"]').value) });
  } else if (que === 'aplicar_carga') {
    const f = b.dataset.fuente;
    const r = await hacer(b, 'aplicar_carga', { fuente: f, texto: est.previa[f]?._texto, archivo: est.archivo[f] }, 'Carga aplicada. Queda registrada con quién y cuándo.');
    if (r) { delete est.previa[f]; pintar(); }
  } else if (que === 'descartar') {
    delete est.previa[b.dataset.fuente]; pintar();
  } else if (que === 'guardar_receta') {
    const caja = b.closest('[data-partida]');
    const materiales = [...caja.querySelectorAll('[data-material]')].map((x) => ({ material_id: x.dataset.material, cantidad_por_unidad: Number(x.value) }));
    await hacer(b, 'guardar_receta', { partida_id: id, materiales }, 'Receta guardada. El agente la usa desde el próximo cálculo.');
  } else if (que === 'hom_aceptar') {
    await hacer(b, 'confirmar_homologacion', { homologacion_id: id, aceptar: true }, 'Equivalencia confirmada. No se vuelve a preguntar.');
  } else if (que === 'hom_corregir') {
    const h = lista(est.d?.confirmaciones?.homologaciones).find((x) => x.id === id) || {};
    const mats = new Map();
    for (const m of lista(opciones().materiales)) mats.set(m.id, `${m.nombre}${m.unidad ? ` · ${m.unidad}` : ''}`);
    if (!mats.size) for (const r of lista(est.d?.receta)) for (const m of lista(r.materiales)) mats.set(m.material_id, m.nombre || m.material_id);
    abrirModal(`Corregir · ${h.codigo_erp}`, html`<p class="obra-pregunta">${h.nombre_bodega || ''}</p>
      <label>Es el material del presupuesto<select name="codigo_apu">${[...mats].map(([k, t]) => html`<option value="${k}" ${k === h.codigo_apu ? 'selected' : ''}>${t} (${k})</option>`)}</select></label>
      <label>Factor de conversión<input name="factor" type="number" step="any" min="0" value="${h.factor ?? 1}"><small>Cuántas unidades del presupuesto trae una unidad de bodega.</small></label>`,
    { boton: 'Confirmar', fn: (f) => hacer(null, 'confirmar_homologacion', { homologacion_id: id, aceptar: false, codigo_apu: f.codigo_apu, factor: Number(f.factor) }, 'Equivalencia corregida. Queda en la bitácora.') });
  } else if (que === 'aprobar_protocolo') {
    await hacer(b, 'aprobar_protocolo', { protocolo_id: id }, 'Protocolo aprobado. Las tareas que dependían de él se recalculan.');
  } else if (que === 'guardar_reloj') {
    const horas = Object.fromEntries([...document.querySelectorAll('[data-hora]')].map((x) => [x.dataset.hora, x.value]));
    const umbrales = Object.fromEntries([...document.querySelectorAll('[data-umbral]')].map((x) => [x.dataset.umbral, Number(x.value)]));
    await hacer(b, 'guardar_reloj', { horas, umbrales }, 'Horas y umbrales guardados. Quedan en la bitácora.');
  }
});
document.addEventListener('submit', async (ev) => {
  if (ev.target.id !== 'modal-form') return;
  ev.preventDefault();
  const fn = alConfirmar;
  const f = leer();
  $('modal-ok').disabled = true;
  try { const r = fn ? await fn(f) : null; if (r !== null) cerrarModal(); } finally { if ($('modal-ok')) $('modal-ok').disabled = false; }
});
document.addEventListener('change', async (ev) => {
  const inp = ev.target.closest('[data-subir]');
  if (!inp || !inp.files?.length) return;
  const fuente = inp.dataset.subir, archivo = inp.files[0];
  if (archivo.size > 2_000_000) { toast('El archivo pesa más de 2 MB.', 'error'); return; }
  const texto = await archivo.text();
  est.archivo[fuente] = archivo.name;
  try {
    const r = obj(await api('previa_carga', { fuente, texto, archivo: archivo.name }));
    est.previa[fuente] = { ...r, _texto: texto };
  } catch (e) { toast(e.message, e.status === 501 ? '' : 'error'); }
  inp.value = '';
  pintar();
});
document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape') cerrarModal();
  if (ev.target.matches('input, textarea, select')) return;
  const n = Number(ev.key);
  if (n >= 1 && n <= SECCIONES.length && !ev.ctrlKey && !ev.altKey && !ev.metaKey) location.hash = '#' + SECCIONES[n - 1].id;
});
$('tema').addEventListener('click', () => alternarTema());
try { if (sessionStorage.getItem('cancha.modo') === 'obra') $('volver').href = '/?modo=obra'; } catch { /* nada */ }
window.addEventListener('hashchange', () => { pintar(); $('pantalla').scrollTop = 0; });

pintar();
cargar();
// refresco suave (el estado de WhatsApp cambia cuando alguien escribe); no repinta mientras se edita o hay un formulario abierto
setInterval(() => {
  if (document.hidden || $('modal').classList.contains('on') || document.activeElement?.matches('#pantalla input, #pantalla select')) return;
  cargar();
}, 4000);
