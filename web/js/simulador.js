// Cancha Lista · simulador de la obra. Cada teléfono escribe por demo.entrante: el mismo camino que un WhatsApp real.
import { datos, alCambiar, iniciarSondeo, accion, html, crudo, icono, LOGO, toast, aplicarTema, alternarTema, lista, obj, saltos, capital, esc } from './nucleo.js';

aplicarTema();
const PREDETERMINADOS = ['PER-CAP-TAB', 'PER-BOD', 'PER-SUB-CAR', 'PER-JT', 'PER-CAP-PIN', 'PER-CAP-CIE'];
const est = {
  telefonos: JSON.parse(localStorage.getItem('cancha.sim.telefonos') || 'null') || PREDETERMINADOS.slice(),
  cuantos: Number(localStorage.getItem('cancha.sim.cuantos') || (innerWidth < 1500 ? 4 : 5)),
  dividida: localStorage.getItem('cancha.sim.dividida') === '1',
  pantallaVista: localStorage.getItem('cancha.sim.pantalla') || 'agente',
  auto: localStorage.getItem('cancha.sim.auto') !== '0',
  huellas: {},
  escenarios: null,
  grupo: 'rapidos',
  ocupado: false,
};
const params = new URLSearchParams(location.search);
if (params.has('dividida')) est.dividida = params.get('dividida') !== '0';
if (params.has('telefonos')) est.cuantos = Math.min(6, Math.max(2, Number(params.get('telefonos')) || est.cuantos));
const guardar = () => {
  localStorage.setItem('cancha.sim.telefonos', JSON.stringify(est.telefonos));
  localStorage.setItem('cancha.sim.cuantos', String(est.cuantos));
  localStorage.setItem('cancha.sim.dividida', est.dividida ? '1' : '0');
  localStorage.setItem('cancha.sim.pantalla', est.pantallaVista);
  localStorage.setItem('cancha.sim.auto', est.auto ? '1' : '0');
};

const AVATAR = crudo('<img src="/web/img/avatar.svg" alt="" width="40" height="40">');

const raiz = document.getElementById('sim');
raiz.innerHTML = String(html`
  <header class="sim-barra">
    <div class="sim-marca">${LOGO}<div><b>Simulador de la obra</b><span>Todo entra por el mismo camino que WhatsApp</span></div></div>
    <div class="sim-reloj" title="Reloj simulado de la obra">${icono('reloj')}<div class="hora" id="s-hora">--:--</div><div class="fecha" id="s-fecha"><b>—</b>—</div></div>
    <span class="estado-agente" id="s-agente"></span>
    <div class="saltos" id="s-saltos"></div>
    <div class="sim-der">
      <div class="seg" title="Cuántos teléfonos">${[4, 5, 6].map((n) => html`<button data-cuantos="${n}">${n}</button>`)}</div>
      <button class="btn peq" id="s-dividir" title="Vista del agente y teléfonos lado a lado">${icono('dividir')} Pantalla dividida</button>
      <button class="btn peq" id="s-escenarios">${icono('rayo')} Escenarios</button>
      <button class="btn peq" id="s-reiniciar">${icono('reiniciar')} Reiniciar demo</button>
      <a class="btn peq suave" href="/" target="_blank" rel="noopener" title="Abrir la vista del agente">${icono('agente')} Vista</a>
      <button class="btn peq suave" id="s-tema" title="Tema">${icono('luna')}</button>
    </div>
  </header>
  <div class="sim-cuerpo" id="s-cuerpo">
    <div class="sim-vista"><div class="seg" id="s-pvista" style="position:absolute;margin:.5rem;z-index:2;display:none"></div><iframe id="s-iframe" title="Vista del agente"></iframe></div>
    <div class="telefonos" id="s-telefonos"></div>
  </div>
  <aside class="panel" id="s-panel"></aside>
  <div class="cargando-sim" id="s-cargando"></div>
`);
const $ = (id) => document.getElementById(id);

// ---------- barra: reloj, estado del agente y saltos
function pintarBarra(v) {
  if (!v || !v.ok) return;
  $('s-hora').textContent = v.hora;
  $('s-fecha').innerHTML = String(html`<b>${capital(v.fecha_larga)}</b>${obj(obj(v.agente).proximo).hora ? `Próximo: ${obj(v.agente).proximo.manana ? 'mañana ' : ''}${obj(v.agente).proximo.hora} · ${obj(v.agente).proximo.que}` : ''}`);
  const ag = obj(v.agente);
  const sil = ag.estado === 'silencio';
  const e = $('s-agente');
  e.className = 'estado-agente' + (sil ? ' silencio' : '');
  e.innerHTML = String(html`<span class="pulso"></span>${ag.texto || ''}`);
  const ss = saltos(v);
  const sig = ss.findIndex((s) => !s.pasado);
  $('s-saltos').innerHTML = String(html`<span class="rot">Mover el reloj</span>${ss.map((s, i) => html`<button class="salto ${i === sig ? 'siguiente' : ''}" ${s.pasado ? 'disabled' : ''} data-hasta="${s.hasta}" title="${s.que}"><b>${s.etiqueta}</b><span>${s.que}</span></button>`)}`);
  document.querySelectorAll('[data-cuantos]').forEach((b) => b.classList.toggle('on', Number(b.dataset.cuantos) === est.cuantos));
}

// ---------- teléfonos
function opcionesPersonas(v, sel) {
  const ps = lista(v?.personas);
  const grupos = [['Obra', ['jefe_obra', 'jefe_terreno', 'oficina_tecnica', 'bodega']], ['Capataces', ['capataz']], ['Subcontratos', ['contacto_subcontrato']]];
  return grupos.map(([g, tipos]) => html`<optgroup label="${g}">${ps.filter((p) => tipos.includes(p.tipo)).map((p) => html`<option value="${p.id}" ${p.id === sel ? 'selected' : ''}>${p.rol}</option>`)}</optgroup>`);
}

function estructura(v) {
  const cont = $('s-telefonos');
  const ids = est.telefonos.slice(0, est.cuantos);
  const clave = ids.join(',') + '|' + lista(v?.personas).length;
  if (cont.dataset.clave === clave) return;
  cont.dataset.clave = clave;
  est.huellas = {};
  cont.innerHTML = String(html`${ids.map((pid, i) => html`<section class="tel" data-i="${i}" data-persona="${pid}">
    <div class="tel-rotulo">${icono('telefono')}<select data-cambiar="${i}" title="Cambiar el rol de este teléfono">${opcionesPersonas(v, pid)}</select><span class="pend" hidden></span></div>
    <div class="tel-marco">
      <div class="tel-sup"><span class="t-hora">--:--</span><span>●●●● 4G ▮</span></div>
      <div class="tel-cab"><span class="av">${AVATAR}</span><div><b>Cancha Lista</b><span>agente de la obra · en línea</span></div></div>
      <div class="tel-chat" data-chat="${pid}"></div>
      <form class="tel-escribir" data-form="${pid}" autocomplete="off"><input name="t" placeholder="Mensaje" title="Escribe como ${rolDe(v, pid).toLowerCase()}" maxlength="600"><button title="Enviar" disabled>${icono('enviar')}</button></form>
    </div></section>`)}`);
}
function rolDe(v, pid) { return (lista(v?.personas).find((p) => p.id === pid) || {}).rol || pid; }

function pintarChats(v) {
  const msgs = lista(v?.mensajes);
  document.querySelectorAll('.tel').forEach((tel) => {
    const pid = tel.dataset.persona;
    tel.querySelector('.t-hora').textContent = v.hora;
    const propios = msgs.filter((m) => m.persona_id === pid);
    const visibles = propios.filter((m) => m.direccion === 'entrante' || !['cola', 'pendiente', 'noche'].includes(m.canal));
    const enCola = propios.filter((m) => m.direccion === 'saliente' && m.canal === 'cola').length || (obj(v.mensajes_en_cola)[pid] || 0);
    // Pendiente = una pregunta con botones sin contestar, que no sea solo «Corregir» de una lectura de vuelta y que la
    // persona no haya contestado después por texto (verificación R4, menor 5).
    const ultimaEntrante = visibles.filter((m) => m.direccion === 'entrante').map((m) => String(m.id)).sort().pop() || '';
    const sinResp = visibles.filter((m) => m.direccion === 'saliente' && m.botones.length && !m.respondida && !m.cerrada
      && !m.botones.every((b) => /^corregir/i.test(String(b)))
      && !(ultimaEntrante && String(m.id) < ultimaEntrante)).length;
    const pend = tel.querySelector('.pend');
    pend.hidden = !sinResp; pend.textContent = sinResp;
    const real = lista(v.personas).find((p) => p.id === pid)?.telefono_real;
    const huella = JSON.stringify([visibles.map((m) => [m.id, m.respondida, m.cerrada]), enCola, v.hoy]);
    if (est.huellas[pid] === huella) return;
    const nuevo = est.huellas[pid] !== undefined;
    est.huellas[pid] = huella;
    const chat = tel.querySelector('.tel-chat');
    const abajo = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 120;
    let fecha = '';
    const partes = [];
    if (real) partes.push(html`<div class="sistema-wa">Este rol tiene un teléfono real registrado: el agente le escribe por WhatsApp de verdad.</div>`);
    if (!visibles.length) partes.push(html`<div class="sistema-wa">Sin mensajes todavía. El agente escribe primero cuando le toca, según la regla de reloj, plazo o evento.</div>`);
    for (const m of visibles) {
      if (m.fecha !== fecha) {
        fecha = m.fecha;
        const d = new Date(m.fecha + 'T12:00');
        partes.push(html`<div class="fecha-wa">${m.fecha === v.hoy ? 'Hoy' : capital(d.toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric', month: 'long' }))}</div>`);
      }
      if (m.direccion === 'saliente') {
        partes.push(html`<div class="burbuja agente">${m.texto}<div class="pie-b">${m.hora}</div></div>`);
        if (m.botones.length) {
          partes.push(html`<div class="botones-wa">${m.botones.map((b) => html`<button ${m.respondida || m.cerrada ? 'disabled' : ''} data-boton="${b}" data-mensaje="${m.id}" data-persona="${pid}">${b}</button>`)}</div>`);
        }
      } else {
        partes.push(html`<div class="burbuja yo">${m.boton ? html`<span class="boton-usado">↩︎ botón</span>` : ''}${m.texto}<div class="pie-b">${m.hora}${icono('doble')}</div></div>`);
      }
    }
    if (enCola) partes.push(html`<div class="sistema-wa">${enCola} pregunta${enCola === 1 ? '' : 's'} en espera: el agente manda una sola pregunta con botones a la vez y la siguiente sale cuando contestes.</div>`);
    chat.innerHTML = String(html`${partes}`);
    if (abajo || nuevo || !chat.dataset.listo) {
      const suave = !!chat.dataset.listo;
      chat.dataset.listo = '1';
      const bajar = () => chat.scrollTo({ top: chat.scrollHeight, behavior: suave ? 'smooth' : 'auto' });
      bajar(); requestAnimationFrame(bajar);
    }
  });
}

function pintar() {
  const v = datos.vista;
  if (!v) return;
  if (!v.ok) { $('s-telefonos').innerHTML = String(html`<div class="vacio">La obra se está preparando… ${v.error || ''}</div>`); $('s-telefonos').dataset.clave = ''; return; }
  pintarBarra(v);
  estructura(v);
  pintarChats(v);
  if (est.panel) pintarPanel();
}

// ---------- pantalla dividida
function aplicarDivision() {
  $('s-cuerpo').classList.toggle('dividida', est.dividida);
  $('s-dividir').classList.toggle('primario', est.dividida);
  const f = $('s-iframe');
  if (est.dividida) {
    const src = '/?embed=1#' + est.pantallaVista;
    if (!f.src.endsWith(src)) f.src = src;
  }
}

// ---------- escenarios
async function cargarEscenarios() {
  try { est.escenarios = await (await fetch('/escenarios.json', { cache: 'no-store' })).json(); } catch { est.escenarios = { rapidos: [], escenarios: [] }; }
}
const ICONO_RAPIDO = { bodega_no: 'falla', oc_atrasada: 'reloj', falta_cuadrilla: 'persona', subcontrato_si: 'ok', protocolo_ok: 'escudo', stock_repone: 'datos' };
function pintarPanel() {
  const e = est.escenarios || { rapidos: [], escenarios: [] };
  const grupos = ['rapidos', 'guion', 'jurado', 'borde', 'adversarial', 'falla_tecnica'];
  const nombres = { rapidos: 'Rápidos', guion: 'Guion', jurado: 'Preguntas difíciles', borde: 'Bordes', adversarial: 'Adversariales', falla_tecnica: 'Fallas técnicas' };
  const filtrados = lista(e.escenarios).filter((x) => x.grupo === est.grupo);
  const v = datos.vista || {};
  $('s-panel').innerHTML = String(html`
    <div class="panel-h">${icono('rayo')}<h2>Inyector de escenarios</h2><button class="btn suave peq" style="margin-left:auto" data-cerrar-panel>${icono('cerrar')}</button></div>
    <div class="panel-b">
      <div class="small muted">Cada escenario entra como un mensaje de esa persona (por el mismo camino que un WhatsApp real) o como un cambio en una fuente de datos. Reloj actual: <b>${v.hora || '—'}</b>.</div>
      <div class="grupos-esc">${grupos.map((g) => html`<button class="${est.grupo === g ? 'on' : ''}" data-grupo="${g}">${nombres[g]}</button>`)}</div>
      ${est.grupo === 'rapidos' ? html`<div class="rapidos">${lista(e.rapidos).map((r) => html`<button class="rapido" data-rapido="${r.id}">${icono(ICONO_RAPIDO[r.id] || 'rayo')}<span>${r.titulo}${r.detalle ? html`<div class="xs muted" style="font-weight:500">${r.detalle}</div>` : ''}</span></button>`)}</div>
        <div class="xs muted">«Bodega dice que no» funciona después de las 18:00 (cuando bodega tiene una pregunta abierta). «El proveedor atrasa la OC» y «Falta la cuadrilla» cambian una fuente de datos y el agente reevalúa al tiro.</div>`
        : html`<div style="display:grid;gap:.45rem">${filtrados.map((x) => html`<div class="esc ${x.ejecutable ? '' : 'no'}">
          <div><b><span class="mono muted">${x.id}</span> · ${x.titulo}</b><div class="m">${x.hora ? `Hora sugerida ${x.hora}` : ''}${x.rol && x.rol !== x.persona ? ` · ${x.rol}` : ''}</div>
            ${x.contenido ? html`<div class="q">${x.accion && x.accion.tipo === 'entrante' ? '«' + x.contenido + '»' : x.contenido}</div>` : ''}</div>
          ${x.ejecutable ? html`<button class="btn peq agente" data-escenario="${x.id}">Ejecutar</button>` : html`<span class="xs muted" title="Necesita WhatsApp real, una falla inyectada o una orden del operador">operador</span>`}</div>`)}</div>`}
      <hr style="border:0;border-top:1px solid var(--line);width:100%">
      <div><b class="small">Reinicio</b><label class="reinicio" style="margin-top:.35rem"><input type="checkbox" id="s-auto" ${est.auto ? 'checked' : ''}> Las personas simuladas contestan solas (con las respuestas preparadas de la demo) al mover el reloj</label>
        <div class="xs muted" style="margin-top:.25rem">Apágalo para contestar todo a mano desde los teléfonos. Se aplica al reiniciar.</div></div>
    </div>`);
}

// ---------- eventos
let confirmarReinicio = 0;
document.addEventListener('click', async (ev) => {
  const t = ev.target;
  const salto = t.closest('[data-hasta]');
  if (salto && !salto.disabled) { await ejecutar(() => accion('avanzar', { hasta: salto.dataset.hasta }), `Reloj en ${salto.dataset.hasta.slice(-5)}.`); return; }
  const b = t.closest('[data-boton]');
  if (b && !b.disabled) { b.disabled = true; await ejecutar(() => accion('entrante', { persona: b.dataset.persona, boton: b.dataset.boton, mensaje: b.dataset.mensaje })); return; }
  const c = t.closest('[data-cuantos]');
  if (c) { est.cuantos = Number(c.dataset.cuantos); guardar(); $('s-telefonos').dataset.clave = ''; pintar(); return; }
  if (t.closest('#s-dividir')) { est.dividida = !est.dividida; guardar(); aplicarDivision(); $('s-telefonos').dataset.clave = ''; pintar(); return; }
  if (t.closest('#s-tema')) { alternarTema(); try { $('s-iframe').contentWindow.location.reload(); } catch { /* nada */ } return; }
  if (t.closest('#s-escenarios')) { est.panel = !est.panel; if (est.panel) { await cargarEscenarios(); pintarPanel(); } $('s-panel').classList.toggle('on', !!est.panel); return; }
  if (t.closest('[data-cerrar-panel]')) { est.panel = false; $('s-panel').classList.remove('on'); return; }
  const g = t.closest('[data-grupo]');
  if (g) { est.grupo = g.dataset.grupo; pintarPanel(); return; }
  const r = t.closest('[data-rapido]');
  if (r) { await ejecutar(() => accion('rapido', { tipo: r.dataset.rapido, id: r.dataset.rapido }), 'Escenario inyectado.'); return; }
  const s = t.closest('[data-escenario]');
  if (s) { await ejecutar(() => accion('escenario', { id: s.dataset.escenario }), `Escenario ${s.dataset.escenario} inyectado.`); return; }
  const rei = t.closest('#s-reiniciar');
  if (rei) {
    if (Date.now() - confirmarReinicio > 3500) {
      confirmarReinicio = Date.now();
      rei.innerHTML = String(html`${icono('reiniciar')} ¿Seguro? Toca de nuevo`);
      rei.classList.add('peligro');
      setTimeout(() => { rei.innerHTML = String(html`${icono('reiniciar')} Reiniciar demo`); rei.classList.remove('peligro'); }, 3500);
      return;
    }
    confirmarReinicio = 0;
    rei.innerHTML = String(html`${icono('reiniciar')} Reiniciar demo`); rei.classList.remove('peligro');
    est.huellas = {};
    document.querySelectorAll('.tel-chat').forEach((ch) => { delete ch.dataset.listo; });
    await ejecutar(() => accion('reiniciar', { modo: 'demo', auto: est.auto }), 'Demo reiniciada: martes 15, 12:35.');
    try { $('s-iframe').contentWindow.location.reload(); } catch { /* nada */ }
  }
});
document.addEventListener('change', (ev) => {
  const s = ev.target.closest('[data-cambiar]');
  if (s) { est.telefonos[Number(s.dataset.cambiar)] = s.value; guardar(); $('s-telefonos').dataset.clave = ''; pintar(); }
  if (ev.target.id === 's-auto') { est.auto = ev.target.checked; guardar(); }
});
// «Enviar» solo con texto: un "" llega al motor como nota de voz sin voz (CONVERSACION R9b)
document.addEventListener('input', (ev) => {
  const f = ev.target.closest('[data-form]');
  if (f && ev.target.matches('input')) f.querySelector('button').disabled = !ev.target.value.trim();
});
document.addEventListener('submit', async (ev) => {
  const f = ev.target.closest('[data-form]');
  if (!f) return;
  ev.preventDefault();
  const input = f.querySelector('input');
  const texto = input.value.trim();
  if (!texto) {
    toast('Aquí se escribe. La nota de voz de prueba se graba en /escenario (tecla «o», plan B), por el mismo camino que un audio de WhatsApp.');
    input.focus();
    return;
  }
  input.value = '';
  f.querySelector('button').disabled = true;
  await ejecutar(() => accion('entrante', { persona: f.dataset.form, texto }));
  input.focus();
});
document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && est.panel) { est.panel = false; $('s-panel').classList.remove('on'); } });

async function ejecutar(fn, ok) {
  if (est.ocupado) return;
  est.ocupado = true;
  $('s-cargando').classList.add('on');
  document.querySelectorAll('.salto').forEach((b) => b.classList.add('ocupado'));
  try { await fn(); if (ok) toast(ok); } catch (e) {
    toast(e.status === 501 ? 'Ese escenario todavía no lo publica el motor.' : e.message, e.status === 501 ? '' : 'error');
  } finally {
    est.ocupado = false;
    $('s-cargando').classList.remove('on');
    document.querySelectorAll('.salto').forEach((b) => b.classList.remove('ocupado'));
  }
}

aplicarDivision();
alCambiar(pintar);
iniciarSondeo(1200);
