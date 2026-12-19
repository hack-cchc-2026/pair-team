// Cancha Lista · núcleo compartido por la vista y el simulador: datos, acciones, plantillas e íconos.

export const datos = { vista: null, huella: '', oyentes: new Set(), error: null, ultimaOk: 0 };

export function alCambiar(fn) { datos.oyentes.add(fn); return () => datos.oyentes.delete(fn); }

let sondeando = false;
export async function sondear() {
  if (sondeando) return;
  sondeando = true;
  try {
    const r = await fetch('/vista.json?h=' + encodeURIComponent(datos.huella), { cache: 'no-store' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const v = await r.json();
    datos.ultimaOk = Date.now();
    if (datos.error) { datos.error = null; avisar(); }
    if (v.sin_cambios) return;
    datos.huella = v.huella || '';
    datos.vista = v;
    avisar();
  } catch (e) {
    if (!datos.error) { datos.error = String(e.message || e); avisar(); }
  } finally { sondeando = false; }
}
function avisar() { for (const fn of datos.oyentes) { try { fn(datos.vista); } catch (e) { console.error(e); } } }

export function iniciarSondeo(ms = 1500) {
  sondear();
  setInterval(() => { if (!document.hidden) sondear(); }, ms);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) sondear(); });
}

export async function accion(nombre, cuerpo = {}) {
  const r = await fetch('/api/' + nombre, {
    method: 'POST', headers: { 'x-cancha': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo),
  });
  let j = {};
  try { j = await r.json(); } catch { /* sin cuerpo */ }
  datos.huella = '';
  sondear();
  if (!r.ok) {
    const e = new Error(j.detail || ('No se pudo (' + r.status + ')'));
    e.status = r.status;
    throw e;
  }
  return j;
}

// ---------- plantillas seguras: html`...${valor}...` escapa todo salvo crudo()/arreglos de plantillas
class Crudo { constructor(s) { this.s = s; } toString() { return this.s; } }
export const crudo = (s) => new Crudo(String(s ?? ''));
export function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function valor(v) {
  if (v === null || v === undefined || v === false) return '';
  if (v instanceof Crudo) return v.s;
  if (Array.isArray(v)) return v.map(valor).join('');
  return esc(v);
}
export function html(partes, ...valores) {
  let s = '';
  partes.forEach((p, i) => { s += p + (i < valores.length ? valor(valores[i]) : ''); });
  return new Crudo(s);
}

// ---------- acceso tolerante: nada se cae si falta una clave
export const lista = (x) => (Array.isArray(x) ? x : []);
export const obj = (x) => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
export const num = (x, d = '—') => (x === null || x === undefined || Number.isNaN(x) ? d : x);

export function capital(s) { s = String(s ?? ''); return s ? s[0].toUpperCase() + s.slice(1) : s; }
export function iniciales(rol) {
  const pal = String(rol || '').replace(/\(.*?\)/g, '').split(/\s+/).filter((p) => p && !['de', 'del', 'la', 'el', 'y'].includes(p.toLowerCase()));
  return (pal[0]?.[0] || '?').toUpperCase() + (pal[1]?.[0] || '').toUpperCase();
}
export function horaDe(momento) { return String(momento || '').slice(11, 16); }

export const ETIQUETA_ESTADO = {
  liberada: 'Liberada', en_riesgo: 'En riesgo', bloqueada: 'Bloqueada', por_confirmar: 'Por confirmar',
  abierta: 'Abierta', en_seguimiento: 'En seguimiento', escalada: 'Escalada', vencida: 'No se resolvió a tiempo',
  ok: 'Pasa', espera: 'Esperando respuesta', falla: 'No pasa', sin_dato: 'Por confirmar', na: 'No aplica',
  pendiente: 'Pendiente', verificando: 'Por confirmar', en_ejecucion: 'En ejecución', cumplida: 'Cumplida', desviada: 'Desviada',
};
export const etiquetaEstado = (e) => ETIQUETA_ESTADO[e] || capital(String(e || '').replace(/_/g, ' '));

// ---------- íconos (trazos propios, sin internet)
const P = {
  manana: '<rect x="3" y="4.5" width="18" height="16.5" rx="2.5"/><path d="M16 2.5v4M8 2.5v4M3 10h18"/><path d="m9 15 2 2 4-4"/>',
  agente: '<path d="M12 3.5l1.7 4.6 4.8 1.6-4.8 1.7L12 16l-1.7-4.6-4.8-1.7 4.8-1.6z"/><path d="M19 15.5l.7 1.8 1.8.7-1.8.7L19 20.5l-.7-1.8-1.8-.7 1.8-.7z"/>',
  persecucion: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1" fill="currentColor"/>',
  lista: '<path d="M10 6h10M10 12h10M10 18h10"/><path d="M4 5l1.5-1v4.5M3.8 8.5h2.6M3.8 14.2c.4-.6 2.4-.9 2.4.4 0 1-2.4 1.8-2.4 3.4h2.6"/>',
  reservas: '<path d="M4 7h11M4 7l3-3M4 7l3 3M20 17H9M20 17l-3-3M20 17l-3 3"/>',
  cierre: '<rect x="5" y="3.5" width="14" height="18" rx="2.5"/><path d="M9 3.5h6v3H9z"/><path d="m9 13.5 2 2 4-4"/>',
  semana: '<path d="M4 20V4M4 20h16"/><path d="M8.5 16v-4M13 16V8M17.5 16v-6"/>',
  cambios: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9.5 14.5h5M12 12v5"/>',
  datos: '<ellipse cx="12" cy="6" rx="7.5" ry="2.8"/><path d="M4.5 6v12c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8V6"/><path d="M4.5 12c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8"/>',
  telefono: '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
  sol: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6 6 6M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>',
  luna: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  reloj: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  abajo: '<path d="m6 9 6 6 6-6"/>',
  cerrar: '<path d="M18 6 6 18M6 6l12 12"/>',
  ok: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  espera: '<path d="M7 3.5h10M7 20.5h10"/><path d="M8 3.5c0 4.5 8 5 8 8.5s-8 4-8 8.5M16 3.5c0 4.5-8 5-8 8.5"/>',
  falla: '<path d="M17 7 7 17M7 7l10 10"/>',
  sin_dato: '<path d="M9.2 9a2.9 2.9 0 1 1 3.9 2.7c-.7.3-1.1.9-1.1 1.6v.7"/><path d="M12 17.5h.01"/>',
  na: '<path d="M7 12h10"/>',
  descarga: '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>',
  flecha: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
  enviar: '<path d="M4 12 20 4l-6 16-2.5-6.5z"/>',
  reiniciar: '<path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.5"/><path d="M4 4v4.5h4.5"/>',
  dividir: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M12 4v16"/>',
  rayo: '<path d="M13 2.5 5 13.5h6l-1 8 8-11h-6z"/>',
  silencio: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  ojo: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  escudo: '<path d="M12 3 5 6v5.5c0 4.3 3 7.6 7 9 4-1.4 7-4.7 7-9V6z"/>',
  persona: '<circle cx="12" cy="8" r="3.8"/><path d="M4.5 20.5c1-3.8 4-5.6 7.5-5.6s6.5 1.8 7.5 5.6"/>',
  doble: '<path d="m2.5 12.5 4 4L15 8M10.5 15.5l1 1L20 8"/>',
};
export function icono(nombre, extra = '') {
  const d = P[nombre] || P.info;
  return crudo(`<span class="ico ${extra}" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${d}</svg></span>`);
}

// El logo vive en /web/img/logo.svg (y el ícono de pestaña en favicon.svg): cambiar la identidad es reemplazar archivos.
export const LOGO = crudo('<img class="logo" src="/web/img/logo.svg" alt="" width="40" height="40">');

// ---------- avisos breves
export function toast(texto, tipo = '') {
  let caja = document.getElementById('toasts');
  if (!caja) { caja = document.createElement('div'); caja.id = 'toasts'; document.body.appendChild(caja); }
  const t = document.createElement('div');
  t.className = 'toast ' + tipo;
  t.textContent = texto;
  caja.appendChild(t);
  setTimeout(() => { t.style.opacity = '0'; t.style.transition = 'opacity .3s'; }, tipo === 'error' ? 5200 : 3200);
  setTimeout(() => t.remove(), tipo === 'error' ? 5600 : 3600);
}

// ---------- tema
export function aplicarTema() {
  const q = new URLSearchParams(location.search).get('tema');
  const t = q === 'oscuro' || q === 'claro' ? q : localStorage.getItem('cancha.tema') || 'claro';
  document.documentElement.dataset.tema = t;
}
export function alternarTema() {
  const t = (localStorage.getItem('cancha.tema') || 'claro') === 'claro' ? 'oscuro' : 'claro';
  localStorage.setItem('cancha.tema', t);
  aplicarTema();
  return t;
}

// ---------- reloj: saltos de la demo
export function saltos(v) {
  const hoy = v?.hoy || '';
  const dia = new Date(hoy + 'T12:00:00');
  const siguiente = new Date(dia); siguiente.setDate(dia.getDate() + (dia.getDay() === 6 ? 2 : 1));
  const f = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const horas = [
    ['07:00', 'Plan del día'], ['12:40', 'Mediodía'], ['17:00', 'Cierre de jornada'], ['18:00', 'Revisión de la tarde'], ['18:15', 'Lista corta'],
    ['18:30', 'Recordatorio'], ['19:00', 'Escalamiento'], ['19:30', 'Corte'],
  ].map(([h, q]) => ({ hasta: `${hoy} ${h}`, momento: `${hoy} ${h}`, etiqueta: h, que: q }));
  horas.push({ hasta: `${f(siguiente)} 07:00`, momento: `${f(siguiente)} 07:00`, etiqueta: 'Mañana 07:00', que: 'Plan del día' });
  return horas.map((s) => ({ ...s, pasado: !v?.ahora || s.momento <= v.ahora }));
}
