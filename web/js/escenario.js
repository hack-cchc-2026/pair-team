// Cancha Lista · /escenario: el WhatsApp de los teléfonos, espejado desde el servidor (no desde el teléfono), y «el
// pulpo»: de dónde entra cada dato y a quién le llega. Modo «Historia» (tres celulares y el reloj) y «Un caso» (un chat
// grande y sus ramas). Tecla «o»: panel del operador. Nunca se muestra un número de teléfono completo.
import { html, lista } from './nucleo.js';
import { pintarResumen, cerrarMapa } from './resumen-escenario.js';

const q = new URLSearchParams(location.search);
const est = {
  resumen: q.get('vista') !== 'detalle',
  d: null, huella: '', error: null,
  modo: q.get('modo') || localStorage.getItem('cancha.esc.modo') || 'historia',
  persona: q.get('persona') || localStorage.getItem('cancha.esc.persona') || 'PER-CAP-TAB',
  ver: null,                 // paso fijado con ← →; null = en vivo (el último)
  panel: q.get('panel') === '1',
  pasoDibujado: null, vistos: new Set(), cambiosVistos: new Set(), cifras: {}, primera: true,
  grab: null, ocupado: false, quien: null,
};
if (!['historia', 'caso'].includes(est.modo)) est.modo = 'historia';

const $ = (id) => document.getElementById(id);
const raiz = $('escenario');
raiz.innerHTML = `<header class="esc-cab" id="cab"></header>
  <main class="esc-cuerpo" id="cuerpo"><svg class="esc-lineas" id="lineas" aria-hidden="true"></svg><div id="cuerpo-in" style="height:100%"></div></main>
  <footer class="esc-pie" id="pie"></footer>
  <aside class="esc-op" id="op" hidden></aside>
  <div class="esc-avisos" id="avisos" role="status" aria-live="polite"></div>
  <div class="esc-ayuda"><button class="esc-btn" data-vista>Ver mapa</button> &nbsp; o · operador &nbsp; h · historia &nbsp; u · un caso &nbsp; ← → · pasos &nbsp; Fin · en vivo</div>`;

// ---------- datos
let leyendo = false;
async function sondear() {
  if (leyendo) return;
  leyendo = true;
  try {
    const r = await fetch('/escenario.json?h=' + encodeURIComponent(est.huella), { cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const j = await r.json();
    if (est.error) { est.error = null; est.primera = !j.sin_cambios; caida(); }
    if (j.sin_cambios) {
      if (est.d && j.actividad && JSON.stringify(j.actividad) !== JSON.stringify(est.d.actividad)) {
        est.d = { ...est.d, actividad: j.actividad };
        if (est.resumen) pintarResumen(est.d);
      }
      return;
    }
    if (est.d && (j.ahora < est.d.ahora || lista(j.mensajes).length < lista(est.d.mensajes).length)) {
      est.vistos.clear(); est.cambiosVistos.clear(); est.cifras = {};
      est.ver = null; est.alFinal = false; est.primera = true;
      armarReloj();          // base nueva: la historia vuelve a correr sola
    }
    est.huella = j.huella || '';
    est.d = j;
    pintar();
    seguirReloj(j);
  } catch (e) {
    if (!est.error) { est.error = String(e.message || e); caida(); }
  } finally { leyendo = false; }
}
function caida() {
  let b = document.querySelector('.esc-caida');
  if (est.error && !b) { b = document.createElement('div'); b.className = 'esc-caida'; b.textContent = 'Sin conexión con el agente: reintentando…'; document.body.appendChild(b); }
  if (!est.error && b) b.remove();
}
async function api(nombre, cuerpo = {}) {
  const r = await fetch('/api/' + nombre, {
    method: 'POST', headers: { 'x-cancha': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo),
  });
  let j = {};
  try { j = await r.json(); } catch { /* sin cuerpo */ }
  est.huella = '';
  sondear();
  if (!r.ok) throw new Error(j.detail || ('No se pudo (' + r.status + ')'));
  return j;
}
function aviso(texto, tipo = '') {
  const t = document.createElement('div');
  t.className = 'esc-aviso ' + tipo;
  t.textContent = texto;
  $('avisos').appendChild(t);
  setTimeout(() => t.remove(), tipo === 'error' ? 6500 : 4200);
}
async function hacer(fn) {
  if (est.ocupado) return undefined;
  est.ocupado = true;
  document.body.style.cursor = 'progress';
  try { return await fn(); } catch (e) { aviso(e.message || String(e), 'error'); return undefined; } finally { est.ocupado = false; document.body.style.cursor = ''; }
}

// ---------- ayudas
const DIAS = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'];
const DIAS3 = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];
const cap = (s) => { s = String(s ?? ''); return s ? s[0].toUpperCase() + s.slice(1) : s; };
const minus = (s) => { s = String(s ?? ''); return s ? s[0].toLowerCase() + s.slice(1) : s; };
const per = (id) => lista(est.d?.personas).find((p) => p.id === id) || { id, rol: id, etiqueta: id, real: false };
const diaDe = (f) => { const d = new Date(f + 'T12:00:00'); return Number.isNaN(d.getTime()) ? f : `${DIAS[d.getDay()]} ${d.getDate()}`; };
function fechaCorta(v) {
  const m = /^(\d{4}-\d{2}-\d{2})/.exec(String(v || ''));
  if (!m) return String(v || '—');
  const d = new Date(m[1] + 'T12:00:00');
  return `${DIAS3[d.getDay()]} ${d.getDate()}`;
}
function onda(id, n = 30) {
  let h = 0;
  for (const ch of String(id)) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const barras = [];
  for (let i = 0; i < n; i++) { h = (h * 1103515245 + 12345) >>> 0; barras.push(25 + (h % 75)); }
  return barras;
}
const enLugarDe = (x) => { const t = minus(x); return t.startsWith('el ') ? 'en lugar del ' + t.slice(3) : 'en lugar de ' + t; };
const mmss = (s) => `${Math.floor((s || 0) / 60)}:${String(Math.round(s || 0) % 60).padStart(2, '0')}`;
const ESTADO = { liberada: 'ok', aceptado: 'ok', cumplida: 'ok', en_riesgo: 'riesgo', por_confirmar: 'riesgo', propuesto: 'riesgo', parcial: 'riesgo',
  bloqueada: 'bloq', rechazado: 'bloq', no_se_hizo: 'bloq' };
const etiquetaEstado = (r) => (r.estado ? cap(r.estado_texto || String(r.estado).replace(/_/g, ' ')) : '');
// un grupo con títulos distintos («Estado de la tarea» y «Tarea de mañana») va con un título común
const tituloGrupo = (rs) => (new Set(rs.map((r) => r.titulo)).size === 1 ? rs[0].titulo : 'Tablero de tareas');

// ---------- pasos: cada mensaje que entra (o cada regla del reloj) con lo que provocó
function pasosDe() {
  const d = est.d;
  const P = lista(d.pasos);
  if (est.modo === 'historia') {
    const H = new Set(d.historia);
    return P.filter((p) => (p.tipo === 'entrante' && H.has(p.persona_id)) || p.tipo === 'hito' || lista(p.salidas).some((s) => H.has(s.persona_id)));
  }
  return P.filter((p) => (p.tipo === 'entrante' && p.persona_id === est.persona) || lista(p.salidas).some((s) => s.persona_id === est.persona));
}
function pasoActual(ps) {
  if (est.ver) { const f = ps.find((p) => p.id === est.ver); if (f) return f; est.ver = null; }
  if (est.modo !== 'historia' || est.alFinal) return ps[ps.length - 1] || null;
  // Historia (R9): al llegar a un momento, la pantalla se para donde empieza ese momento (la revisión de las 18:00, no
  // el recordatorio de las 18:30). Si alguien de la historia escribe después, manda lo último. Antes del primer momento
  // no hay paso activo: lo de las 13:05 es pasado, no la historia.
  const d = est.d;
  const H = new Set(lista(d.historia));
  const vivo = (desde) => ps.some((p) => p.tipo === 'entrante' && H.has(p.persona_id) && p.minuto >= desde);
  const act = lista(d.hitos).find((h) => h.estado === 'actual');
  if (!act) return vivo(String(d.ahora || '').slice(0, 16)) ? ps[ps.length - 1] : null;
  if (!act.ancla || vivo(act.ancla)) return ps[ps.length - 1] || null;
  return ps.find((p) => p.minuto >= act.ancla) || ps[ps.length - 1] || null;
}
// La nota de origen de un paso: una sola, la misma para el texto, el resaltado y la línea punteada. La más reciente
// entre las que están en un celular de la historia (la nota de las 17:00, no un mensaje de las 13:05 de otra tarea).
function raizDe(paso) {
  const d = est.d;
  const H = new Set(lista(d.historia));
  const rs = lista(paso?.raices).map((id) => ({ id, ...(d.raices?.[id] || {}) })).filter((r) => r.persona_id);
  if (!rs.length) return null;
  rs.sort((a, b) => `${b.fecha || ''} ${b.hora || ''}`.localeCompare(`${a.fecha || ''} ${a.hora || ''}`));
  return (est.modo === 'historia' ? rs.find((r) => H.has(r.persona_id)) : null) || rs[0];
}
function idsDelPaso(p) {
  const ids = new Set();
  if (!p) return ids;
  if (p.tipo === 'entrante') ids.add(p.id);
  for (const s of lista(p.salidas)) ids.add(s.mensaje_id);
  return ids;
}

// ---------- celular con señas de WhatsApp
function chat(pid, paso, grande) {
  const d = est.d;
  const msgs = lista(d.mensajes).filter((m) => m.persona_id === pid && m.canal !== 'cola').slice(-40);
  const elegidos = {};
  for (const m of lista(d.mensajes)) if (m.direccion === 'entrante' && /^resp:/.test(m.clave || '')) elegidos[m.clave.slice(5)] = m.boton || m.texto;
  const enPaso = idsDelPaso(paso);
  const rz = raizDe(paso);
  const raices = new Set(rz ? [rz.id] : []);
  const clic = !d.en_vivo || !per(pid).real;          // en vivo, el botón del teléfono real lo toca la persona
  const partes = [];
  let fecha = '';
  for (const m of msgs) {
    if (m.fecha !== fecha) { fecha = m.fecha; partes.push(html`<div class="esc-fecha">${cap(diaDe(m.fecha))}</div>`); }
    const cls = `${enPaso.has(m.id) ? 'paso' : raices.has(m.id) ? 'raiz' : ''} ${est.vistos.has(m.id) || est.primera ? '' : 'nuevo'}`;
    if (m.direccion === 'entrante') {
      if (m.voz) {
        const seg = m.voz.seg || Math.max(3, Math.round(String(m.texto || '').split(/\s+/).length / 2.3));
        partes.push(html`<div class="esc-b yo ${cls}" data-id="${m.id}"><div class="esc-voz"><span class="play"></span><span class="onda">${onda(m.id).map((h, i) => html`<i class="${i < 4 ? 'on' : ''}" style="height:${h}%"></i>`)}</span><span class="dur">${mmss(seg)}</span></div><span class="esc-transc"><small>Transcripción</small>${m.texto || '(sin texto)'}</span><span class="m">${m.hora}<span class="tick">✓✓</span></span></div>`);
      } else {
        partes.push(html`<div class="esc-b yo ${cls}" data-id="${m.id}">${m.boton || m.texto}<span class="m">${m.hora}<span class="tick">✓✓</span></span></div>`);
      }
    } else {
      partes.push(html`<div class="esc-b ag ${cls}" data-id="${m.id}">${m.texto}<span class="m">${m.hora}</span></div>`);
      if (lista(m.botones).length) {
        const usado = m.respondida || m.cerrada;     // cerrada: el motor ya no espera ese botón (vencida, decidida o contestada por otro camino)
        partes.push(html`<div class="esc-botones ${usado ? 'usados' : ''}">${m.botones.map((b) => html`<button type="button" class="${clic && !usado ? 'clic' : ''} ${elegidos[m.id] === b ? 'elegido' : ''}" ${usado || !clic ? 'disabled' : ''} data-boton="${b}" data-mensaje="${m.id}" data-persona="${pid}">${b}</button>`)}</div>`);
      }
    }
  }
  if (!msgs.length) partes.push(html`<div class="esc-vacio-chat">Sin mensajes todavía.</div>`);
  return html`<div class="esc-marco tel-marco ${grande ? 'grande' : ''}">
      <div class="esc-tel-cab"><img src="/web/img/avatar.svg" alt=""><div><b>Cancha Lista</b><span>agente de la obra · en línea</span></div></div>
      <div class="esc-chat" data-chat="${pid}">${partes}</div>
      <div class="esc-tel-pie"><div class="campo">Mensaje</div><div class="mic"></div></div>
    </div>`;
}
function rotulo(pid) {
  const p = per(pid);
  const tipo = p.real ? 'WhatsApp · teléfono real' : est.d.en_vivo ? 'simulado · responde el operador' : 'ensayo · bandeja';
  return html`<div class="esc-tel-rotulo"><b>${p.etiqueta || p.rol}</b><span>${tipo}</span></div>`;
}

// ---------- cabecera
function pintarCab() {
  const d = est.d;
  let centro;
  if (est.modo === 'historia') {
    centro = html`<div class="esc-hitos">${lista(d.hitos).map((h) => html`<div class="esc-hito ${h.estado}" data-hito="${h.hora}"><span class="h">${h.hora}</span><span class="t">${h.titulo}</span></div>`)}</div>`;
  } else {
    const H = lista(d.historia).slice(0, 2);
    const reales = lista(d.personas).filter((p) => p.real).map((p) => p.id);
    const ids = [...new Set([...(reales.length ? reales : H), est.persona])];
    centro = html`<div class="esc-modo-caso">${ids.map((id) => html`<button type="button" class="esc-hito ${id === est.persona ? 'actual' : ''}" data-espejo="${id}" style="cursor:pointer;text-align:left;background-clip:padding-box"><span class="h" style="font-size:1.2rem">Espejo</span><span class="t">${per(id).etiqueta || per(id).rol}</span></button>`)}</div>`;
  }
  $('cab').innerHTML = String(html`<div class="esc-marca"><img src="/web/img/logo.svg" alt=""><div><b>Cancha Lista</b><span>${est.modo === 'historia' ? 'Un dato, de punta a punta, por WhatsApp' : 'Lo que entra por WhatsApp y a dónde llega'}</span></div></div>
    ${centro}
    <div class="esc-reloj"><div class="h">${d.hora}</div><div class="f">${cap(d.fecha_larga || '')} · reloj de la obra</div><div class="esc-canal ${d.en_vivo ? 'vivo' : ''}">${d.en_vivo ? 'WhatsApp en vivo' : 'Ensayo: bandeja, sin WhatsApp'}</div></div>`);
}

// ---------- qué pasó en este paso (bajo el nodo)
function textoPaso(paso, ps) {
  const d = est.d;
  if (!paso) return html`<div class="esc-que">Esperando el primer mensaje…<span class="por">Lo que entre por WhatsApp aparece aquí con sus ramas.</span></div>`;
  const i = ps.indexOf(paso);
  const repaso = est.ver ? html`<span class="repaso">Repaso ${i + 1}/${ps.length}</span>` : '';
  const destinos = new Set(lista(paso.salidas).map((s) => s.persona_id));
  if (paso.tipo === 'entrante') destinos.delete(paso.persona_id);
  const nDest = destinos.size + new Set(lista(paso.registros).map((r) => r.tipo)).size;
  const raiz = raizDe(paso);
  const origen = raiz ? html`<span class="por origen">Viene de ${raiz.voz ? `la nota de voz del ${minus(raiz.rol)}` : `lo que escribió el ${minus(raiz.rol)}`} a las ${raiz.hora}: «${raiz.texto}»</span>` : '';
  if (paso.tipo === 'entrante') {
    const p = per(paso.persona_id);
    return html`<div class="esc-que">${repaso}<b>${paso.hora}</b> · Entra ${paso.voz ? 'una nota de voz' : 'un mensaje'} · ${p.rol}
      <span class="por">«${paso.texto}»${nDest ? ` → llega a ${nDest} ${nDest === 1 ? 'destino' : 'destinos'}` : ''}</span>${origen}</div>`;
  }
  const n = destinos.size;
  return html`<div class="esc-que">${repaso}<b>${paso.hora}</b> · Regla del reloj: ${minus(paso.titulo)}
    <span class="por">Sale por WhatsApp a ${n} ${n === 1 ? 'persona' : 'personas'}</span>${origen}</div>`;
}

// ---------- destinos chicos: personas sin celular en pantalla y lo que quedó escrito en el plan
// una persona recibe una sola pregunta con botones a la vez: la siguiente espera en cola hasta que conteste
const COLA = 'en cola: le llega cuando conteste lo anterior';
function destinosDe(paso, fuera) {
  const chips = [];
  if (!paso) return chips;
  const vistos = new Set();
  for (const s of lista(paso.salidas)) {
    // un celular en pantalla recibe su línea; lo que le quedó en cola (aún no le llega) va como destino chico
    if ((fuera.has(s.persona_id) && !s.en_cola) || vistos.has(s.persona_id)) continue;
    vistos.add(s.persona_id);
    const n = lista(paso.salidas).filter((x) => x.persona_id === s.persona_id).length;
    chips.push({ clave: 'p:' + s.persona_id, clase: s.en_cola ? 'persona cola' : 'persona', r: s.rol,
      sub: s.en_cola ? COLA : n > 1 ? `${n} mensajes por WhatsApp` : 'por WhatsApp', x: s.texto });
  }
  const grupos = {};
  for (const r of lista(paso.registros)) (grupos[r.tipo] ||= []).push(r);
  for (const [tipo, rs] of Object.entries(grupos)) {
    const sub = tipo === 'registro' ? 'en el registro del agente' : tipo === 'programa' ? 'para MS Project (CSV/XML)' : 'liberada · en riesgo · bloqueada';
    chips.push({ clave: 'r:' + tipo, clase: tipo, r: tituloGrupo(rs), sub, x: rs.slice(0, 2).map((r) => r.texto).join(' · ') + (rs.length > 2 ? ` · y ${rs.length - 2} más` : ''), e: ESTADO[rs[0].estado] || '', et: etiquetaEstado(rs[0]) });
  }
  return chips;
}
const chipHtml = (c, extra = '') => html`<div class="esc-destino ${c.clase} ${extra}" data-destino="${c.clave}"><div class="r">${c.r}<small>${c.sub}</small></div><div class="x">${c.x}</div>${c.et ? html`<div class="e ${c.e}">${c.et}</div>` : ''}</div>`;

// ---------- modo Historia
function pintarHistoria(paso, ps) {
  const d = est.d;
  const H = lista(d.historia);
  const fuera = new Set(H);
  const chips = destinosDe(paso, fuera);
  const personas = chips.filter((c) => c.clave.startsWith('p:'));
  const registros = chips.filter((c) => !c.clave.startsWith('p:'));
  const izq = personas.slice(0, 2), der = registros.slice(0, 2);
  const activos = new Set();
  if (paso?.tipo === 'entrante' && H.includes(paso.persona_id)) activos.add(paso.persona_id);
  for (const s of lista(paso?.salidas)) if (H.includes(s.persona_id) && !s.en_cola) activos.add(s.persona_id);
  const rzP = raizDe(paso);
  const deRaiz = new Set(rzP && !activos.has(rzP.persona_id) ? [rzP.persona_id] : []);
  $('cuerpo-in').innerHTML = String(html`<div class="esc-historia">
    <div class="esc-nodo-fila">
      <div class="esc-destinos izq">${izq.map((c) => chipHtml(c))}${personas.length > 2 ? html`<div class="esc-destino vacio mas"><div class="r">y ${personas.length - 2} más</div><div class="x">${personas.slice(2).map((c) => c.r).join(' · ')}</div></div>` : ''}</div>
      <div class="esc-centro"><div class="esc-nodo" id="nodo"><img src="/web/img/logo.svg" alt="Agente Cancha Lista"></div>
        <div class="esc-nodo-rotulo">AGENTE</div>${textoPaso(paso, ps)}</div>
      <div class="esc-destinos der">${der.map((c) => chipHtml(c))}${registros.length > 2 ? html`<div class="esc-destino vacio mas"><div class="r">y ${registros.length - 2} más</div></div>` : ''}</div>
    </div>
    <div class="esc-tels">${H.map((pid) => html`<div class="esc-tel ${activos.has(pid) ? 'activo' : deRaiz.has(pid) ? 'de-raiz' : activos.size ? 'atenuado' : ''}" data-pid="${pid}">${rotulo(pid)}${chat(pid, paso, activos.has(pid))}</div>`)}</div>
  </div>`);
  return () => {
    const L = [];
    const nodoEl = $('nodo');
    if (!paso || !nodoEl) return L;
    const nodo = centro(nodoEl);
    const r = nodoEl.getBoundingClientRect();
    const lado = (x, dy = 0) => {            // punto del nodo hacia ese lado: izquierda, derecha o abajo
      if (x < nodo.x - 120) return { ...rel({ x: r.left, y: r.top + r.height / 2 + dy }), lado: -1 };
      if (x > nodo.x + 120) return { ...rel({ x: r.right, y: r.top + r.height / 2 + dy }), lado: 1 };
      return { ...rel({ x: r.left + r.width / 2 + dy, y: r.bottom }), lado: 0 };
    };
    const entra = paso.tipo === 'entrante' && H.includes(paso.persona_id) ? paso.persona_id : null;
    const sep = (pid, k) => (pid === entra && lista(paso.salidas).some((s) => s.persona_id === pid) ? k : 0);
    if (entra) { const a = arriba(tel(entra), sep(entra, -46)); L.push({ c: 'entra', a, b: lado(a.x, -10), v: 'lado', inv: true }); }
    if (paso.tipo === 'hito') { const h = document.querySelector('.esc-hito.actual'); if (h) L.push({ c: 'reloj', a: abajo(h), b: rel({ x: r.left + r.width / 2, y: r.top }), v: true }); }
    const o = raizDe(paso);
    if (o && H.includes(o.persona_id) && o.id !== paso.id) { const a = arriba(tel(o.persona_id)); L.push({ c: 'raiz', a, b: lado(a.x, 14), v: 'lado', inv: true }); }
    for (const pid of activos) {
      if (!lista(paso.salidas).some((s) => s.persona_id === pid && !s.en_cola)) continue;
      const b = arriba(tel(pid), sep(pid, 46));
      L.push({ c: 'sale', a: lado(b.x, 4), b, v: 'lado', tarde: true });
    }
    for (const el of document.querySelectorAll('.esc-nodo-fila .esc-destino[data-destino]')) {
      const reg = !el.dataset.destino.startsWith('p:');
      const c = el.getBoundingClientRect();
      const izq = c.right < r.left;
      const b = rel({ x: izq ? c.right : c.left, y: c.top + Math.min(c.height / 2, 40) });
      L.push({ c: reg ? 'registro' : el.classList.contains('cola') ? 'cola' : 'sale', a: rel({ x: izq ? r.left : r.right, y: r.top + r.height * 0.35 }), b, v: false, tarde: true });
    }
    return L;
  };
}

// ---------- modo «Un caso»: un chat grande y el pulpo
const RAMAS = [
  { k: 'registro', t: 'Registro Last Planner', s: 'avance y causa, con hora', a: -116 },
  { k: 'tarea', t: 'Tablero de tareas', s: 'liberada · en riesgo · bloqueada', a: -64 },
  { k: 'jefe', t: 'Jefe de terreno', s: 'por WhatsApp', a: -18 },
  { k: 'capataz', t: 'Capataz siguiente', s: 'por WhatsApp', a: 26 },
  { k: 'programa', t: 'Cambio al programa', s: 'para MS Project (CSV/XML)', a: 70 },
  { k: 'ot', t: 'Oficina técnica', s: 'por WhatsApp', a: 114 },
  { k: 'bodega', t: 'Bodega', s: 'por WhatsApp', a: 156 },
  { k: 'sub', t: 'Subcontrato', s: 'por WhatsApp', a: -156 },
];
const RAMA_DE_TIPO = { bodega: 'bodega', jefe_terreno: 'jefe', jefe_obra: 'jefe', oficina_tecnica: 'ot', capataz: 'capataz', contacto_subcontrato: 'sub' };
function pintarCaso(paso, ps) {
  const llenas = {};
  if (paso) {
    for (const s of lista(paso.salidas)) {
      if (s.persona_id === est.persona) continue;
      const k = RAMA_DE_TIPO[per(s.persona_id).tipo] || 'capataz';
      (llenas[k] ||= []).push({ x: s.texto, quien: s.rol, cola: s.en_cola });
    }
    for (const r of lista(paso.registros)) (llenas[r.tipo] ||= []).push({ x: r.texto, e: ESTADO[r.estado] || '', et: etiquetaEstado(r) });
  }
  const ramas = RAMAS.map((r) => {
    const it = llenas[r.k];
    if (!it) return html`<div class="esc-destino vacio" data-rama="${r.k}" data-angulo="${r.a}"><div class="r">${r.t}<small>${r.s}</small></div><div class="x">—</div></div>`;
    const quien = it[0].quien && !['jefe', 'bodega', 'ot'].includes(r.k) ? it[0].quien + ' · ' : '';
    const cola = it.every((x) => x.cola);
    return html`<div class="esc-destino ${['registro', 'tarea', 'programa'].includes(r.k) ? r.k : 'persona'} ${cola ? 'cola' : ''} on" data-rama="${r.k}" data-angulo="${r.a}"><div class="r">${r.t}<small>${quien}${cola ? COLA : r.s}</small></div><div class="x">${it[0].x}${it.length > 1 ? ` · y ${it.length - 1} más` : ''}</div>${it[0].et ? html`<div class="e ${it[0].e}">${it[0].et}</div>` : ''}</div>`;
  });
  const responde = paso && lista(paso.salidas).some((s) => s.persona_id === est.persona && !s.en_cola);
  $('cuerpo-in').innerHTML = String(html`<div class="esc-caso">
    <div class="esc-caso-tel" id="caso-tel">${rotulo(est.persona)}${chat(est.persona, paso, true)}</div>
    <div class="esc-pulpo" id="pulpo">${ramas}
      <div class="esc-centro"><div class="esc-nodo" id="nodo"><img src="/web/img/logo.svg" alt="Agente Cancha Lista"></div><div class="esc-nodo-rotulo">AGENTE</div>${textoPaso(paso, ps)}</div>
    </div></div>`);
  return () => {
    // ramas en elipse alrededor del nodo; la izquierda queda libre para la línea que viene del celular
    const pr = $('pulpo').getBoundingClientRect();
    const n = $('nodo').getBoundingClientRect();
    const cx = n.left + n.width / 2 - pr.left, cy = n.top + n.height / 2 - pr.top;
    const fs = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
    const rx = Math.max(160, Math.min(cx, pr.width - cx) - 9.2 * fs), ry = Math.max(120, Math.min(cy, pr.height - cy) - 4 * fs);
    for (const el of document.querySelectorAll('#pulpo .esc-destino')) {
      const a = (Number(el.dataset.angulo) * Math.PI) / 180;
      el.style.left = `${cx + rx * Math.cos(a)}px`;
      el.style.top = `${cy + ry * Math.sin(a)}px`;
    }
    const L = [];
    const nodo = centro($('nodo'));
    if (!paso) return L;
    const telR = $('caso-tel').querySelector('.esc-marco').getBoundingClientRect();
    const burbuja = $('caso-tel').querySelector('.esc-b.paso');
    // la línea sale del borde del celular a la altura del nodo (±45 px hacia la burbuja): así pasa entre las ramas de la
    // izquierda (subcontrato y bodega) y no las tacha
    const ny = n.top + n.height / 2;
    let anc = { x: telR.right, y: ny };
    if (burbuja) { const b = burbuja.getBoundingClientRect(); anc = { x: telR.right, y: Math.min(Math.max(b.top + b.height / 2, ny - 45), ny + 45) }; }
    const ancla = rel(anc);
    if (paso.tipo === 'entrante' && paso.persona_id === est.persona) L.push({ c: 'entra', a: ancla, b: nodo, v: false });
    if (paso.tipo === 'hito') { const h = document.querySelector('.esc-reloj'); if (h) L.push({ c: 'reloj', a: abajo(h), b: nodo, v: true }); }
    if (responde) L.push({ c: 'sale', a: nodo, b: ancla, v: false, tarde: true, desvio: 34 });
    for (const el of document.querySelectorAll('#pulpo .esc-destino.on')) {
      const reg = ['registro', 'tarea', 'programa'].includes(el.dataset.rama);
      L.push({ c: reg ? 'registro' : el.classList.contains('cola') ? 'cola' : 'sale', a: nodo, b: centro(el), v: false, tarde: true });
    }
    return L;
  };
}

// ---------- líneas (SVG sobre el cuerpo)
function rel(p) { const c = $('cuerpo').getBoundingClientRect(); return { x: p.x - c.left, y: p.y - c.top }; }
function centro(el) { const r = el.getBoundingClientRect(); return rel({ x: r.left + r.width / 2, y: r.top + r.height / 2 }); }
function arriba(el, dx = 0) { const r = el.getBoundingClientRect(); return rel({ x: r.left + r.width / 2 + dx, y: r.top - 2 }); }
function abajo(el) { const r = el.getBoundingClientRect(); return rel({ x: r.left + r.width / 2, y: r.bottom }); }
const tel = (pid) => document.querySelector(`.esc-tel[data-pid="${pid}"]`);
function curva(l) {
  const { a, b } = l;
  if (l.v === 'lado') {
    // del costado del nodo sale en horizontal y baja al celular (o al revés si la línea entra al nodo)
    const n = l.inv ? b : a, t = l.inv ? a : b;
    const c1 = n.lado ? { x: n.x + n.lado * Math.max(60, Math.abs(t.x - n.x) * 0.7), y: n.y } : { x: n.x, y: n.y + Math.abs(t.y - n.y) * 0.5 };
    const c2 = { x: t.x, y: t.y - Math.max(40, Math.abs(t.y - n.y) * 0.55) };
    return l.inv ? `M${t.x},${t.y} C${c2.x},${c2.y} ${c1.x},${c1.y} ${n.x},${n.y}` : `M${n.x},${n.y} C${c1.x},${c1.y} ${c2.x},${c2.y} ${t.x},${t.y}`;
  }
  if (l.v) { const my = (a.y + b.y) / 2; return `M${a.x},${a.y} C${a.x},${my} ${b.x},${my} ${b.x},${b.y}`; }
  const mx = (a.x + b.x) / 2, d = l.desvio || 0;
  return `M${a.x},${a.y + d} C${mx},${a.y + d} ${mx},${b.y + d} ${b.x},${b.y + d}`;
}
let calcular = () => [];
function dibujarLineas(animar) {
  const svg = $('lineas');
  let L = [];
  try { L = calcular() || []; } catch (e) { console.error(e); }
  const actuales = [...svg.querySelectorAll('path')];
  const mismo = !animar && actuales.length === L.length && actuales.every((p, i) => p.dataset.c === L[i].c);
  if (mismo) { actuales.forEach((p, i) => p.setAttribute('d', curva(L[i]))); return; }
  svg.innerHTML = L.map((l) => {
    const punteada = l.c === 'raiz' || l.c === 'registro' || l.c === 'cola';
    const anim = animar ? (punteada ? 'aparece' : 'dibuja') : '';
    return `<path data-c="${l.c}" class="${l.c} ${anim} ${l.tarde && animar ? 'tarde' : ''}" ${punteada || !animar ? '' : 'pathLength="1"'} d="${curva(l)}"></path>`;
  }).join('');
}

// ---------- pie: mañana y cambios al programa
function pintarPie() {
  const d = est.d;
  const m = d.manana || {};
  const cifra = (k, clase, n, l) => {
    const cambio = est.cifras[k] !== undefined && est.cifras[k] !== n;
    est.cifras[k] = n;
    return html`<div class="esc-cifra ${clase} ${cambio ? 'cambio' : ''}"><span class="n">${n ?? '—'}</span><span class="l">${l}</span></div>`;
  };
  const cambios = lista(d.cambios).filter((c) => c.estado === 'aceptado' || c.estado === 'propuesto')
    .sort((a, b) => (a.estado === b.estado ? String(b.decidido_en || b.propuesto_en).localeCompare(String(a.decidido_en || a.propuesto_en)) : a.estado === 'aceptado' ? -1 : 1))
    .slice(0, 2);
  $('pie').innerHTML = String(html`<div class="esc-manana"><div class="t">Mañana · <b>${cap(m.texto || '')}</b></div>
      <div class="esc-cifras">${cifra('lib', 'ok', m.liberadas, 'liberadas')}${cifra('rie', 'riesgo', m.en_riesgo, 'en riesgo')}${cifra('blo', 'bloq', m.bloqueadas, 'bloqueadas')}${m.por_confirmar ? cifra('pc', '', m.por_confirmar, 'por confirmar') : ''}</div></div>
    <div class="esc-cambios"><div class="t"><b>Cambios al programa</b><span>los aprueba una persona; se importan en MS Project</span><span class="esc-descargas"><a href="/descargas/cambios_programa.csv">CSV</a><a href="/descargas/cambios_programa.xml">XML</a></span></div>
      ${cambios.length ? cambios.map((c) => {
        const nuevo = !est.cambiosVistos.has(c.id + c.estado) && !est.primera;
        est.cambiosVistos.add(c.id + c.estado);
        return html`<div class="esc-cambio ${nuevo ? 'nuevo' : ''}"><span class="id">${c.id}</span><span>${c.tarea}${c.reemplaza ? html` <span style="color:var(--esc-tenue)">${enLugarDe(c.reemplaza)}</span>` : ''} → ${fechaCorta(c.a)}</span><span class="est ${c.estado}">${c.estado === 'aceptado' ? `Aprobado${c.decidido_por ? ' por ' + minus(c.decidido_por) : ''}${c.decidido_en ? ' ' + c.decidido_en : ''}` : 'Propuesto: espera aprobación'}</span></div>`;
      }) : html`<div class="esc-sin">Todavía ninguno: el agente propone y una persona aprueba.</div>`}</div>`);
}

// ---------- todo
function pintar() {
  const d = est.d;
  if (!d) return;
  if (d.ok === false) { $('cuerpo-in').innerHTML = String(html`<div class="esc-que" style="margin-top:20vh">Cargando la obra… ${d.error || ''}</div>`); return; }
  raiz.classList.toggle('resumen', est.resumen);
  if (est.resumen) {
    calcular = () => [];
    $('lineas').replaceChildren();
    pintarResumen(d);
    pintarPanel();
    return;
  }
  // El selector permanece disponible para gestionar las capturas con la vista de detalle abierta.
  if ($('selector-cel')) $('cel').prepend($('selector-cel'));
  cerrarMapa();
  const ps = pasosDe();
  const paso = pasoActual(ps);
  pintarCab();
  calcular = est.modo === 'historia' ? pintarHistoria(paso, ps) : pintarCaso(paso, ps);
  pintarPie();
  const nuevoPaso = (paso?.id || null) !== est.pasoDibujado;
  est.pasoDibujado = paso?.id || null;
  // los chats quedan abajo; en un repaso (o parado al comienzo de un momento), en el mensaje del paso
  const anclado = !!paso && paso !== ps[ps.length - 1];
  for (const c of document.querySelectorAll('.esc-chat')) {
    const marcado = c.querySelector('.esc-b.paso') || c.querySelector('.esc-b.raiz');
    const deRaiz = c.closest('.esc-tel.de-raiz');           // el celular de la nota de origen muestra esa nota
    const burbujas = c.querySelectorAll('.esc-b');
    const ultima = burbujas[burbujas.length - 1];
    if ((est.ver || anclado || deRaiz) && marcado) c.scrollTop = Math.max(0, marcado.offsetTop - c.offsetTop - c.clientHeight * 0.3);
    // un mensaje largo (la lista corta de las 18:15) se lee desde su comienzo, como en WhatsApp, no desde el final
    else if (ultima && ultima.offsetHeight > c.clientHeight * 0.8) c.scrollTop = Math.max(0, ultima.offsetTop - c.offsetTop - 8);
    else c.scrollTop = c.scrollHeight;
  }
  const animar = nuevoPaso && !est.primera && !est.ver && [...idsDelPaso(paso)].some(id => !est.vistos.has(id));
  if (animar) $('nodo')?.classList.add('late');
  requestAnimationFrame(() => dibujarLineas(animar));
  setTimeout(() => dibujarLineas(false), 420);          // el celular activo crece: las líneas siguen su borde
  for (const m of lista(d.mensajes)) est.vistos.add(m.id);
  est.primera = false;
  pintarPanel();
}
window.addEventListener('resize', () => dibujarLineas(false));

// Solo la pestaña que el operador activa mueve el reloj de la historia.
// Cada salto requiere que la obra siga en el instante esperado.
// Historia automática (ajuste local del 20-12): corre sola desde que la historia queda preparada; nadie toca botones.
// Cada salto espera lo que hace una persona de verdad: el «Sí, correcto» del capataz, la respuesta de bodega (o 20 s)
// y la reserva aceptada por el jefe de terreno. Con ?auto=0 vuelve a ser manual. La tecla N, «Siguiente momento» o
// «Detener reloj automático» la detienen hasta la próxima preparación.
const AUTO = q.get('auto') !== '0';
let automatico = AUTO, salto, saltoClave = '', reintento;
function soltarSalto() { clearTimeout(salto); clearTimeout(reintento); salto = null; reintento = null; saltoClave = ''; }
function armarReloj() { soltarSalto(); automatico = AUTO; }
function detenerReloj() {
  soltarSalto();
  automatico = false;
  pintarPanel();
}
function reintentarReloj(ms) { clearTimeout(reintento); reintento = setTimeout(() => { reintento = null; if (est.d) seguirReloj(est.d); }, ms); }
function esperaDelReloj(d) {
  // [clave, milisegundos] del salto que corresponde ahora; null si todavía falta algo que hace una persona
  const P = lista(d.pasos);
  if (d.hora === '16:58') return ['inicio', 100];
  if (d.hora === '17:00') {
    const i = P.findIndex((p) => p.persona_id === 'PER-CAP-TAB' && p.hora === '17:00' && lista(p.registros).some((r) => r.tipo === 'registro'));
    if (i < 0) return null;
    return P.slice(i + 1).some((p) => p.tipo === 'entrante' && p.persona_id === 'PER-BOD') ? ['bodega', 5000] : ['cierre', 20000];
  }
  if (d.hora === '18:30') return ['revision', 22500];
  if (d.hora === '19:05') {
    return P.some((p) => p.tipo === 'entrante' && p.persona_id === 'PER-JT' && p.hora === '19:05' && lista(p.registros).some((r) => r.tipo === 'programa')) ? ['decision', 9000] : null;
  }
  return null;
}
function seguirReloj(d) {
  if (!automatico) return;
  if (d.caso !== 'historia') { if (!AUTO) detenerReloj(); return; }
  const e = esperaDelReloj(d);
  if (!e) { if (!AUTO && !['17:00', '19:05'].includes(d.hora)) detenerReloj(); return; }
  const clave = d.ahora + '|' + e[0];
  // ya hay un salto en espera: solo se cambia el largo del cierre por el corto cuando bodega contesta
  if (salto && (saltoClave === clave || !(saltoClave === d.ahora + '|cierre' && e[0] === 'bodega'))) return;
  clearTimeout(salto);
  saltoClave = clave;
  if (e[0] === 'inicio' && AUTO) {
    if (est.panel) { est.panel = false; pintarPanel(); }
    if (est.modo !== 'historia' || !est.resumen) cambiarModo('historia', true);
  }
  salto = setTimeout(async () => {
    if (est.error || est.d.ahora !== d.ahora || est.ocupado) {
      if (!AUTO) return detenerReloj();
      salto = null; saltoClave = '';
      return reintentarReloj(1500);
    }
    try {
      await api('avanzar_momento', { desde: d.ahora });
    } catch (err) {
      if (AUTO) reintentarReloj(2000);
      else { detenerReloj(); aviso(err.message, 'error'); }
    } finally {
      salto = null; saltoClave = '';
      if (est.d.ahora !== d.ahora) seguirReloj(est.d);
    }
  }, e[1]);
}

// ---------- panel del operador
function personaPlanB() {
  if (est.quien && lista(est.d?.personas).some((p) => p.id === est.quien)) return est.quien;
  return est.modo === 'caso' ? est.persona : lista(est.d?.historia)[0] || 'PER-CAP-TAB';
}
function pintarPanel() {
  const op = $('op');
  op.hidden = !est.panel;
  if (!est.panel || !est.d) return;
  const d = est.d;
  if (!op.dataset.listo) {
    op.dataset.listo = '1';
    op.innerHTML = String(html`<h3>Operador <button class="esc-btn" data-operador aria-label="Cerrar operador">×</button></h3>
      <div class="sec" style="border:0;margin-top:0;padding-top:0"><div class="lbl">Modo</div><div class="fila">
        <button class="esc-btn" data-vista>Mapa / Chats</button><button class="esc-btn" data-modo="historia">Historia</button><button class="esc-btn" data-modo="caso">Un caso</button></div>
        <div class="fila" style="margin-top:.45rem" id="op-espejo"><span class="lbl" style="margin:0">Espejo</span><select id="op-persona" aria-label="Persona espejada"></select></div></div>
      <div class="sec"><div class="lbl">Preparar</div><div class="fila" id="op-casos"></div><div class="nota" id="op-prep-nota"></div></div>
      <div class="sec"><div class="lbl">Reloj simulado</div><div class="fila"><button class="esc-btn primario" id="op-sig">Siguiente momento</button>
        <input id="op-hora" placeholder="HH:MM" size="6" maxlength="16" aria-label="Hora de destino"><button class="esc-btn" id="op-ir">Ir</button></div><div class="nota" id="op-reloj-nota"></div>
        <button class="esc-btn" id="op-auto" hidden></button><div class="nota" id="op-auto-nota"></div></div>
      <div class="sec"><div class="lbl">Guion de este momento</div><div id="op-guion"></div></div>
      <div class="sec"><div class="lbl">Responder por el simulado</div><div id="op-resp" class="fila"></div></div>
      <div class="sec"><div class="lbl">Plan B · si WhatsApp falla, escribir o grabar como</div>
        <div class="fila"><select id="op-quien" aria-label="Persona"></select></div>
        <textarea id="op-texto" maxlength="1000" placeholder="Lo que diría por WhatsApp" style="margin-top:.45rem"></textarea>
        <div class="fila" style="margin-top:.45rem"><button class="esc-btn primario" id="op-enviar" disabled title="Escribe primero lo que diría la persona">Enviar</button>
          <label class="chk" id="op-comovoz-l"><input type="checkbox" id="op-comovoz"> como nota de voz (ensayo)</label>
          <button class="esc-btn" id="op-grabar">● Grabar voz</button></div>
        <div class="nota" id="op-voz-nota"></div></div>
      <div class="sec"><div class="lbl">Pasos</div><div class="fila"><button class="esc-btn" id="op-ant">← Anterior</button><button class="esc-btn" id="op-sigp">Siguiente →</button><button class="esc-btn" id="op-vivo">En vivo</button></div></div>`);
  }
  for (const b of op.querySelectorAll('[data-modo]')) b.classList.toggle('on', b.dataset.modo === est.modo);
  $('op-espejo').style.display = est.modo === 'caso' ? '' : 'none';
  const opciones = (sel, actual) => {
    const firma = lista(d.personas).map((p) => p.id + p.real).join('|') + '#' + actual;
    if (sel.dataset.firma === firma) return;
    sel.dataset.firma = firma;
    sel.innerHTML = String(html`${lista(d.personas).map((p) => html`<option value="${p.id}" ${p.id === actual ? 'selected' : ''}>${p.etiqueta || p.rol}</option>`)}`);
  };
  opciones($('op-persona'), est.persona);
  opciones($('op-quien'), personaPlanB());
  const firmaCasos = JSON.stringify(d.casos) + d.preparar_disponible;
  if ($('op-casos').dataset.firma !== firmaCasos) {
    $('op-casos').dataset.firma = firmaCasos;
    $('op-casos').innerHTML = String(html`${lista(d.casos).map((c) => html`<button class="esc-btn ${c.id === 'historia' ? 'primario' : ''}" data-caso="${c.id}" title="${c.titulo || ''}" ${d.preparar_disponible ? '' : 'disabled'}>${c.id === 'historia' ? 'Preparar historia' : `Caso ${c.id}${c.titulo ? ' · ' + c.titulo : ''}`}</button>`)}`);
  }
  $('op-prep-nota').textContent = d.preparar_disponible ? 'Reinicia la obra y la deja en el punto de partida del caso.' : 'El motor todavía no publica «preparar caso»: usa el reloj.';
  const sig = lista(d.hitos).find((h) => h.estado === 'futuro');
  $('op-reloj-nota').textContent = d.avanzar_disponible ? `Ahora ${d.hora}. «Siguiente momento» sigue el guion del caso.` : sig ? `Ahora ${d.hora}. Siguiente momento: ${sig.hora} (${minus(sig.titulo)}).` : `Ahora ${d.hora}.`;
  $('op-auto').hidden = !automatico && (d.caso !== 'historia' || !['16:58','17:00'].includes(d.hora));
  $('op-auto').textContent = automatico ? 'Detener reloj automático' : 'Iniciar historia automática';
  $('op-auto-nota').textContent = $('op-auto').hidden ? '' :
    'Abre el cierre. Tras la confirmación avanza hasta las 19:05 y espera al jefe. Puede enviar WhatsApp reales.';
  $('op-comovoz-l').style.display = d.en_vivo ? 'none' : '';
  const g = $('op-grabar');
  g.disabled = !d.ia || !window.MediaRecorder;
  g.classList.toggle('grabando', !!est.grab);
  g.textContent = est.grab ? '■ Detener y enviar' : '● Grabar voz';
  $('op-voz-nota').textContent = !d.ia ? 'Modelo apagado: sin transcripción, el plan B es solo texto.'
    : 'El audio del micrófono entra por el mismo camino que una nota de voz de WhatsApp (transcripción y lectura de vuelta). Máximo 60 s.';
  // guion: lo que dice la persona en este hito (demo.HITOS_HISTORIA); un clic lo manda como esa persona
  const hito = [...lista(d.hitos)].reverse().find((h) => h.estado === 'actual');
  const firmaGuion = JSON.stringify([hito?.hora, hito?.decir, d.caso]);
  if ($('op-guion').dataset.firma !== firmaGuion) {
    $('op-guion').dataset.firma = firmaGuion;
    $('op-guion').innerHTML = hito && lista(hito.decir).length
      ? String(html`<div class="nota" style="margin:0 0 .35rem">${hito.hora} · ${hito.persona ? per(hito.persona).rol : 'nadie en vivo'}${d.caso ? ` · caso ${d.caso}` : ''}</div>
        <div class="fila">${hito.decir.map((t) => html`<button class="esc-btn" data-decir="${t}" data-persona="${hito.persona}" title="Mandarlo como ${hito.persona ? per(hito.persona).rol : ''}">«${t}»</button>`)}</div>`)
      : String(html`<span class="nota" style="margin:0">${hito ? `${hito.hora}: aquí contestan solos (bodega y los demás).` : 'Prepara la historia y avanza al primer momento.'}</span>`);
  }
  // responder por el simulado: la última pregunta con botones sin contestar de una persona sin teléfono real
  const simulados = (est.modo === 'historia' ? lista(d.historia) : [est.persona]).filter((id) => !per(id).real || !d.en_vivo);
  const pend = lista(d.mensajes).filter((m) => m.direccion === 'saliente' && lista(m.botones).length && !m.respondida && !m.cerrada && simulados.includes(m.persona_id)).slice(-2);
  $('op-resp').innerHTML = pend.length ? String(html`${pend.map((m) => html`<div style="width:100%"><div class="nota" style="margin:0 0 .3rem">${per(m.persona_id).rol} · ${m.hora}</div><div class="fila">${m.botones.map((b) => html`<button class="esc-btn" data-boton="${b}" data-mensaje="${m.id}" data-persona="${m.persona_id}">${b}</button>`)}</div></div>`)}`)
    : '<span class="nota" style="margin:0">Nada pendiente con botones.</span>';
}

// ---------- plan B: voz desde el micrófono del computador
async function grabar() {
  if (est.grab) { est.grab.rec.stop(); return; }
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) { aviso('Este navegador no deja usar el micrófono.', 'error'); return; }
  const quien = $('op-quien').value || personaPlanB();
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { aviso('No hay permiso para el micrófono.', 'error'); return; }
  const rec = new MediaRecorder(stream);
  const partes = [];
  const t0 = Date.now();
  rec.ondataavailable = (e) => { if (e.data && e.data.size) partes.push(e.data); };
  rec.onstop = () => hacer(async () => {
    stream.getTracks().forEach((t) => t.stop());
    est.grab = null;
    pintarPanel();
    const seg = Math.max(1, Math.round((Date.now() - t0) / 1000));
    const wav = await aWav(new Blob(partes, { type: rec.mimeType || 'audio/webm' }));
    aviso('Transcribiendo la nota de voz…');
    const r = await api('voz', { persona: quien, audio: await aBase64(wav), mime: 'audio/wav', seg });
    const t = r?.resultado?.transcripcion;
    aviso(t ? `Transcripción: «${t}»` : 'No se entendió el audio: el agente le pide que lo repita.');
  });
  rec.start();
  est.grab = { rec };
  pintarPanel();
  setTimeout(() => { if (est.grab?.rec === rec) rec.stop(); }, 60000);
}
async function aWav(blob) {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  const ctx = new Ctx();
  const audio = await ctx.decodeAudioData(await blob.arrayBuffer());
  ctx.close();
  const sr = 16000;
  const off = new OfflineAudioContext(1, Math.max(1, Math.ceil(audio.duration * sr)), sr);
  const src = off.createBufferSource();
  src.buffer = audio; src.connect(off.destination); src.start();
  const x = (await off.startRendering()).getChannelData(0);
  const dv = new DataView(new ArrayBuffer(44 + x.length * 2));
  const w = (o, s) => { for (let i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
  w(0, 'RIFF'); dv.setUint32(4, 36 + x.length * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
  dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, sr, true);
  dv.setUint32(28, sr * 2, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); w(36, 'data'); dv.setUint32(40, x.length * 2, true);
  for (let i = 0; i < x.length; i++) { const s = Math.max(-1, Math.min(1, x[i])); dv.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true); }
  return new Blob([dv], { type: 'audio/wav' });
}
function aBase64(blob) {
  return new Promise((ok, mal) => { const fr = new FileReader(); fr.onload = () => ok(String(fr.result).split(',')[1] || ''); fr.onerror = mal; fr.readAsDataURL(blob); });
}

// ---------- acciones
function siguienteMomento() {
  const d = est.d;
  return hacer(async () => {
    est.alFinal = false;
    if (d.avanzar_disponible) { await api('avanzar_momento'); est.ver = null; return; }
    const h = lista(d.hitos).find((x) => x.estado === 'futuro');
    if (!h) { aviso('La historia ya llegó al último momento.'); return; }
    const hasta = h.desde < '12:00' ? 'manana_' + h.desde : h.desde;
    await api('avanzar', { hasta });
    est.ver = null;
  });
}
function cambiarModo(m, resumen = false) {
  est.resumen = resumen;
  est.modo = m; est.ver = null; est.pasoDibujado = null;
  localStorage.setItem('cancha.esc.modo', m);
  pintar();
}
function alternarVista() {
  est.resumen = !est.resumen;
  pintar();
}
function moverPaso(delta) {
  const ps = pasosDe();
  if (!ps.length) return;
  const actual = pasoActual(ps);
  const i = actual ? ps.indexOf(actual) : ps.length - 1;
  const j = Math.max(0, Math.min(ps.length - 1, i + delta));
  est.ver = j === ps.length - 1 ? null : ps[j].id;
  est.alFinal = j === ps.length - 1;    // llegó al último a mano: sigue lo que vaya entrando
  pintar();
}
document.addEventListener('click', (ev) => {
  const b = ev.target.closest('button');
  if (!b || b.disabled) return;
  if (b.id === 'op-auto') {
    if (automatico) return detenerReloj();
    automatico = true;
    est.panel = false;
    cambiarModo('historia', true);
    seguirReloj(est.d);
    return;
  }
  if (b.dataset.caso || ['op-sig','op-ir'].includes(b.id)) detenerReloj();
  if (b.hasAttribute('data-vista')) alternarVista();
  else if (b.hasAttribute('data-operador')) { est.panel = !est.panel; pintarPanel(); }
  else if (b.dataset.decir) {
    // si la frase calza con un botón pendiente de esa persona, se toca el botón; si no, va como texto (o nota de voz en ensayo)
    const persona = b.dataset.persona, frase = b.dataset.decir;
    const plano = (x) => String(x || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[«»¿?¡!.]/g, '').trim();
    const pend = lista(est.d.mensajes).filter((m) => m.persona_id === persona && m.direccion === 'saliente' && lista(m.botones).length && !m.respondida && !m.cerrada).pop();
    const boton = pend && pend.botones.find((x) => plano(x) === plano(frase));
    const largo = frase.split(/\s+/).length > 6;
    const cuerpo = boton ? { persona, boton, mensaje: pend.id } : { persona, texto: frase };
    if (!boton && largo && !est.d.en_vivo) cuerpo.voz_seg = Math.max(3, Math.round(frase.split(/\s+/).length / 2.3));
    hacer(async () => { await api('entrante', cuerpo); est.ver = null; });
  } else if (b.dataset.boton) {
    const { boton, mensaje, persona } = b.dataset;
    hacer(async () => { await api('entrante', { persona, boton, mensaje }); est.ver = null; });
  } else if (b.dataset.modo) cambiarModo(b.dataset.modo);
  else if (b.dataset.espejo) { est.persona = b.dataset.espejo; localStorage.setItem('cancha.esc.persona', est.persona); est.ver = null; pintar(); }
  else if (b.dataset.caso) {
    const caso = b.dataset.caso;
    hacer(async () => {
      await api('preparar_caso', { caso });
      armarReloj();
      est.ver = null; est.alFinal = false; est.vistos = new Set();   // base nueva: los MSG-… vuelven a partir en 0001
      aviso(caso === 'historia' ? 'Historia lista.' : `Caso ${caso} listo.`);
      const def = lista(est.d?.casos).find((x) => x.id === caso);
      if (caso === 'historia' && est.modo !== 'historia') cambiarModo('historia', est.resumen);
      if (caso !== 'historia') {
        // caso 2 y 3: las preguntas las hace el jefe de terreno (CASOS_EN_VIVO); caso 1: el capataz que cierra el día
        const quien = lista(def?.personas)[caso === '1' ? 0 : lista(def?.personas).length - 1];
        if (quien) { est.persona = quien; localStorage.setItem('cancha.esc.persona', quien); }
        cambiarModo('caso', est.resumen);
      }
    });
  } else if (b.id === 'op-sig') siguienteMomento();
  else if (b.id === 'op-ir') {
    const hasta = $('op-hora').value.trim();
    if (hasta) hacer(async () => { await api('avanzar', { hasta }); est.ver = null; });
  } else if (b.id === 'op-enviar') {
    const texto = $('op-texto').value.trim();
    if (!texto) { aviso('Escribe lo que diría la persona.'); return; }
    const persona = $('op-quien').value || personaPlanB();
    const cuerpo = { persona, texto };
    if ($('op-comovoz').checked && !est.d.en_vivo) cuerpo.voz_seg = Math.max(3, Math.round(texto.split(/\s+/).length / 2.3));
    hacer(async () => { await api('entrante', cuerpo); $('op-texto').value = ''; $('op-enviar').disabled = true; est.ver = null; });
  } else if (b.id === 'op-grabar') grabar();
  else if (b.id === 'op-ant') moverPaso(-1);
  else if (b.id === 'op-sigp') moverPaso(1);
  else if (b.id === 'op-vivo') { est.ver = null; pintar(); }
});
document.addEventListener('change', (ev) => {
  if (ev.target.id === 'op-persona') { est.persona = ev.target.value; localStorage.setItem('cancha.esc.persona', est.persona); est.ver = null; pintar(); }
  if (ev.target.id === 'op-quien') est.quien = ev.target.value;
});
// «Enviar» solo con texto: un "" llega al motor como nota de voz sin voz (CONVERSACION R9b)
document.addEventListener('input', (ev) => { if (ev.target.id === 'op-texto' && $('op-enviar')) $('op-enviar').disabled = !ev.target.value.trim(); });
document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape' && est.panel) { est.panel = false; pintarPanel(); return; }
  if (ev.target.closest('input, textarea, select') || ev.ctrlKey || ev.metaKey || ev.altKey) return;
  const k = ev.key;
  if (k === 'o' || k === 'O') { est.panel = !est.panel; pintarPanel(); }
  else if (k === 'm' || k === 'M') alternarVista();
  else if (k === 'h') cambiarModo('historia');
  else if (k === 'u') cambiarModo('caso');
  else if (k === 'ArrowLeft') moverPaso(-1);
  else if (k === 'ArrowRight') moverPaso(1);
  else if (k === 'End' || k === 'Escape') { est.ver = null; est.alFinal = true; pintar(); }
  else if (k === 'n' || k === 'PageDown') { detenerReloj(); siguienteMomento(); }
  else return;
  ev.preventDefault();
});

sondear();
setInterval(() => { if (!document.hidden) sondear(); }, 1000);
