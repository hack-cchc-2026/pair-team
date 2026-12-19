// Cancha Lista · vista del agente: navegación lateral, barra superior con el reloj de la obra y nueve pantallas.
import { datos, alCambiar, iniciarSondeo, accion, html, crudo, icono, LOGO, toast, aplicarTema, alternarTema, lista, obj, capital } from './nucleo.js';
import manana from './pantallas/manana.js';
import agente from './pantallas/agente.js';
import persecucion from './pantallas/persecucion.js';
import listaCorta from './pantallas/lista.js';
import reservas from './pantallas/reservas.js';
import cierre from './pantallas/cierre.js';
import semana from './pantallas/semana.js';
import cambios from './pantallas/cambios.js';
import datosReceta from './pantallas/datos.js';

const PANTALLAS = [manana, agente, persecucion, listaCorta, reservas, cierre, semana, cambios, datosReceta];
const GRUPOS = [
  ['Operación de la tarde', ['manana', 'agente', 'persecucion', 'lista', 'reservas']],
  ['Lo que se hizo y se aprende', ['cierre', 'semana']],
  ['Programa y datos', ['cambios', 'datos']],
];
const porId = Object.fromEntries(PANTALLAS.map((p) => [p.id, p]));
const params = new URLSearchParams(location.search);
const EMBED = params.get('embed') === '1';
// Modo obra (?modo=obra): el panel como lo usaría una obra real. Sin «Obra simulada», sin reloj simulado, sin «Reiniciar
// demo» ni enlace al simulador; muestra el nombre de la obra y su hora. La hora es la del reloj del agente (la misma con
// que decide y con que se arma «Mañana»); en una obra real ese reloj es el del computador. Mostrar la hora del computador
// con una base de demo dejaría «sábado 17:41» sobre «las tareas del miércoles», y eso no calza.
const MODO_OBRA = params.get('modo') === 'obra';
try { if (MODO_OBRA) sessionStorage.setItem('cancha.modo', 'obra'); else sessionStorage.removeItem('cancha.modo'); } catch { /* nada */ }

// Estado de la interfaz que sobrevive a cada refresco (lo abierto, lo elegido).
export const ui = {
  abiertos: new Set(JSON.parse(sessionStorage.getItem('cancha.abiertos') || '[]')),
  vistos: new Set(),
  cajon: null,
  filtro: {},
  seleccion: {},
  guardar() { sessionStorage.setItem('cancha.abiertos', JSON.stringify([...this.abiertos].slice(-200))); },
};

aplicarTema();
if (EMBED) document.body.classList.add('embed');
if (params.get('grande') === '1') document.documentElement.dataset.grande = '1';

const raiz = document.getElementById('app');
raiz.innerHTML = String(html`
  <div class="shell">
    <aside class="lateral">
      <div class="marca">${LOGO}<div><div class="nombre">Cancha Lista</div><div class="lema">La obra de mañana, lista hoy.</div></div></div>
      <div class="obra" id="obra"><b>${MODO_OBRA ? 'Obra' : 'Obra simulada'}</b><span class="muted">cargando…</span></div>
      <nav class="nav" id="nav"></nav>
      <div class="pie">
        <div class="regla"><b>Modelo</b><span>entiende lo que la gente escribe, dicta o fotografía</span><b>Código</b><span>decide, calcula y redacta con plantillas</span><b>Personas</b><span>aprueban lo que cambia el compromiso</span></div>
        <div class="xs muted" id="modelo" style="margin:-.2rem 0 .5rem"></div>
        <a class="btn peq" href="/obra" id="ir-obra" style="width:100%;justify-content:flex-start;margin-bottom:.45rem" title="Equipo, teléfonos, cuadrillas, carga semanal, receta y confirmaciones">${icono('persona')} Configuración de la obra</a>
        <div class="fila">${MODO_OBRA ? '' : html`<a class="btn peq" href="/simulador" target="_blank" rel="noopener">${icono('telefono')} Simulador</a>`}
          <a class="btn peq" href="/escenario" target="_blank" rel="noopener" title="Pantalla para el escenario: WhatsApp en vivo y cómo viaja cada dato">${icono('dividir')} Escenario</a>
          <button class="btn peq suave" id="tema" title="Cambiar tema">${icono('luna')}</button></div>
      </div>
    </aside>
    <div class="principal">
      <header class="barra">
        <div class="titulo"><h1 id="titulo">—</h1><div class="bajada" id="bajada"></div></div>
        <div class="proximo" id="proximo"></div>
        <div class="estado-agente" id="agente-estado"><span class="pulso"></span><span>Agente activo</span></div>
        <div class="reloj" title="${MODO_OBRA ? 'Hora de la obra' : 'Reloj simulado de la obra'}">${icono('reloj')}<div class="hora" id="hora">--:--</div><div class="fecha" id="fecha"><b>—</b>Reloj de la obra</div></div>
      </header>
      <main id="pantalla" tabindex="-1"></main>
    </div>
  </div>
  <div class="cajon-fondo" id="cajon-fondo"></div>
  <aside class="cajon" id="cajon" aria-hidden="true"></aside>
  <div class="tip" id="tip"></div>
`);

const $ = (id) => document.getElementById(id);
let actual = null;

function ruta() {
  const h = (location.hash || '').replace('#', '').split('/')[0];
  return porId[h] ? h : 'manana';
}

function pintarNav(v) {
  const cuentas = {};
  for (const p of PANTALLAS) { try { cuentas[p.id] = p.cuenta ? p.cuenta(v) : null; } catch { cuentas[p.id] = null; } }
  const id = ruta();
  $('nav').innerHTML = String(html`${GRUPOS.map(([g, ids]) => html`<div class="grupo">${g}</div>${ids.map((pid, i) => {
    const p = porId[pid];
    const c = cuentas[pid];
    const n = PANTALLAS.indexOf(p) + 1;
    return html`<a href="#${pid}" class="${pid === id ? 'on' : ''}" title="${n}. ${p.titulo}">${icono(p.icono)}<span>${p.titulo}</span>${
      pid === 'agente' && !c ? html`<span class="estrella">EN VIVO</span>` : ''}${c && c.n !== null && c.n !== undefined ? html`<span class="n ${c.tono || ''}">${c.n}</span>` : ''}</a>`;
  })}`)}`);
}

function pintarBarra(v) {
  const p = porId[ruta()];
  $('titulo').innerHTML = String(html`${icono(p.icono)} ${p.titulo}`);
  $('bajada').textContent = typeof p.bajada === 'function' ? p.bajada(v || {}) : p.bajada;
  if (!v || !v.ok) return;
  $('hora').textContent = v.hora || '--:--';
  $('fecha').innerHTML = String(html`<b>${capital(v.fecha_larga || '')}</b>${MODO_OBRA ? 'Hora de la obra' : 'Reloj simulado de la obra'}`);
  const ag = obj(v.agente);
  const silencio = ag.estado === 'silencio';
  $('agente-estado').className = 'estado-agente' + (silencio ? ' silencio' : '');
  $('agente-estado').innerHTML = String(html`<span class="pulso"></span><span>${ag.texto || 'Agente activo'}</span>`);
  const pr = obj(ag.proximo);
  $('proximo').innerHTML = pr.hora ? String(html`Próximo: <b>${pr.manana ? 'mañana ' : ''}${pr.hora}</b><br>${pr.que || ''}`) : '';
  // Etiqueta del modelo que publica el motor (encendido o solo reglas). Nunca trae la clave.
  const mo = obj(obj(v.contrato).modelo);
  const estadoModelo = mo.texto ? (mo.encendido ? 'Modelo encendido: si las reglas no entienden un texto, lo lee el modelo (4 s como máximo); si no, pregunta con botones.' : 'Modelo apagado: el texto libre lo leen las reglas; si no entienden, preguntan con botones.') : '';
  $('modelo').textContent = estadoModelo;
  const regla = document.querySelector('.pie .regla');
  if (regla) regla.title = estadoModelo;
  const o = obj(v.obra);
  $('obra').innerHTML = MODO_OBRA
    ? String(html`<b>${o.nombre || 'Obra'}</b><span class="muted">${capital(o.etapa || '')}${o.pisos ? ` · ${o.pisos} pisos` : ''}</span>`)
    : String(html`<b>${o.nombre || 'Obra simulada'}</b><span class="muted">${capital(o.etapa || '')} · ${o.pisos || '—'} pisos · todo ficticio</span>`);
}

function pintar(forzar = false) {
  const v = datos.vista;
  const id = ruta();
  const p = porId[id];
  pintarNav(v);
  pintarBarra(v);
  const main = $('pantalla');
  if (!v) { main.innerHTML = '<div class="vacio">Conectando con el agente…</div>'; return; }
  if (!v.ok) {
    main.innerHTML = String(html`<div class="vacio">${icono('reiniciar')}<div>La obra se está preparando. ${v.error || ''}</div>
      ${MODO_OBRA ? '' : html`<div style="margin-top:.8rem"><button class="btn primario" data-accion="reiniciar">Reiniciar demo</button></div>`}</div>`);
    return;
  }
  const arriba = main.scrollTop;
  let contenido;
  try { contenido = String(p.render(v, ui)); } catch (e) {
    console.error(e);
    contenido = String(html`<div class="vacio">${icono('info')}<div>Esta pantalla no pudo dibujarse con los datos actuales.</div><div class="xs faint">${e.message}</div></div>`);
  }
  const marcado = `<div class="pantalla" data-p="${id}">${contenido}</div>`;
  if (forzar || actual !== id) { main.innerHTML = marcado; main.scrollTop = 0; } else { main.innerHTML = marcado; main.scrollTop = arriba; }
  actual = id;
  if (p.alMontar) { try { p.alMontar(main, v, ui); } catch (e) { console.error(e); } }
  if (ui.cajon) abrirCajon(ui.cajon, false);
}

// ---------- cajón de detalle (lo abre cada pantalla con data-cajon="tipo:id")
function abrirCajon(clave, animar = true) {
  const [tipo, id] = clave.split(':');
  const p = PANTALLAS.find((x) => x.cajon && x.cajon[tipo]);
  const caja = $('cajon');
  if (!p || !datos.vista) return;
  let cuerpo;
  try { cuerpo = p.cajon[tipo](datos.vista, id, ui); } catch (e) { console.error(e); cuerpo = null; }
  if (!cuerpo) { cerrarCajon(); return; }
  const scroll = caja.querySelector('.cajon-b')?.scrollTop || 0;
  caja.innerHTML = String(cuerpo);
  caja.querySelector('.cajon-b') && (caja.querySelector('.cajon-b').scrollTop = animar ? 0 : scroll);
  ui.cajon = clave;
  caja.classList.add('on'); caja.setAttribute('aria-hidden', 'false');
  $('cajon-fondo').classList.add('on');
}
function cerrarCajon() {
  ui.cajon = null;
  $('cajon').classList.remove('on'); $('cajon').setAttribute('aria-hidden', 'true');
  $('cajon-fondo').classList.remove('on');
}

// ---------- eventos delegados
document.addEventListener('click', async (ev) => {
  const c = ev.target.closest('[data-cajon]');
  if (c) { ev.preventDefault(); abrirCajon(c.dataset.cajon); return; }
  if (ev.target.closest('[data-cerrar]') || ev.target.id === 'cajon-fondo') { cerrarCajon(); return; }
  const s = ev.target.closest('[data-sel]');
  if (s) { const [k, val] = s.dataset.sel.split('='); ui.seleccion[k] = val; pintar(); return; }
  const f = ev.target.closest('[data-filtro]');
  if (f) { const [k, val] = f.dataset.filtro.split('='); ui.filtro[k] = val; pintar(); return; }
  const a = ev.target.closest('[data-accion]');
  if (a) {
    ev.preventDefault();
    const nombre = a.dataset.accion;
    let cuerpo = {};
    try { cuerpo = a.dataset.cuerpo ? JSON.parse(a.dataset.cuerpo) : {}; } catch { /* nada */ }
    if (nombre === 'reiniciar') cuerpo = { modo: 'demo' };
    // Campos de un formulario de la pantalla («tarea_id=rp_tarea,fecha=rp_fecha»): el valor vive en ui.seleccion.
    if (a.dataset.campos) {
      for (const par of a.dataset.campos.split(',')) {
        const [k, campo] = par.split('=');
        const val = ui.seleccion[campo];
        if (val) cuerpo[k] = val;
        if (!cuerpo[k]) { toast(a.dataset.falta || 'Falta completar el formulario.', 'error'); return; }
      }
    }
    a.disabled = true;
    try {
      const r = await accion(nombre, cuerpo);
      const res = r && r.resultado;
      toast((res && typeof res === 'object' && res.mensaje) || a.dataset.ok || 'Hecho.');
    } catch (e) {
      toast(e.status === 501 ? 'Esta decisión la ejecuta el motor; todavía no está publicada en esta versión.' : e.message, e.status === 501 ? '' : 'error');
    } finally { a.disabled = false; }
  }
});
// Campos de formulario: el valor queda en ui.seleccion, así sobrevive al repintado de cada sondeo.
document.addEventListener('change', (ev) => {
  const el = ev.target.closest('[data-campo]');
  if (!el) return;
  ui.seleccion[el.dataset.campo] = el.value;
  if (el.dataset.limpia) for (const k of el.dataset.limpia.split(',')) delete ui.seleccion[k];
  pintar();
});
document.addEventListener('toggle', (ev) => {
  const d = ev.target;
  if (d.tagName !== 'DETAILS' || !d.dataset.id) return;
  if (d.open) ui.abiertos.add(d.dataset.id); else ui.abiertos.delete(d.dataset.id);
  ui.guardar();
}, true);
document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape') cerrarCajon();
  if (ev.target.matches('input, textarea, select')) return;
  const n = Number(ev.key);
  if (n >= 1 && n <= 9 && !ev.ctrlKey && !ev.altKey && !ev.metaKey) location.hash = '#' + PANTALLAS[n - 1].id;
});
$('tema').addEventListener('click', () => { alternarTema(); });

// información emergente para gráficos (data-tip)
const tip = $('tip');
document.addEventListener('mousemove', (ev) => {
  const t = ev.target.closest('[data-tip]');
  if (!t) { tip.classList.remove('on'); return; }
  tip.textContent = t.dataset.tip;
  tip.style.left = Math.min(ev.clientX + 14, innerWidth - 300) + 'px';
  tip.style.top = (ev.clientY + 14) + 'px';
  tip.classList.add('on');
});

window.addEventListener('hashchange', () => { cerrarCajon(); pintar(true); });
alCambiar(() => pintar());
pintar(true);
iniciarSondeo(1500);
