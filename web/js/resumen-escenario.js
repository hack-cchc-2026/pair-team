// El ensayo es una reproducción local. En seguimiento solo se proyectan hechos del motor.
import { html, icono, lista } from './nucleo.js';

const $ = id => document.getElementById(id);
const nodos = [
  ['cap', 'Capataz', 'M3 15a9 9 0 0 1 6-8m6 0a9 9 0 0 1 6 8M9 11V5h6v6M2 15h20v3H2zM6 18l2 3h8l2-3'],
  ['bod', 'Bodega', 'M2 21V8l10-5 10 5v13H2zm4 0V10h12v11M6 14h12M6 18h12'],
  ['ot', 'Oficina técnica', 'M5 3h14v18H5zM9 7h6M9 11h2v5h4v-3'],
  ['sub', 'Subcontratos', 'M3 5h12v13H7m-4 0H2v-5m13-4h4l3 5v4h-1m-6 0h2M1 9h7M1 12h5M7 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0m14 0a2 2 0 1 1-4 0 2 2 0 1 1 4 0'],
  ['plan', 'Plan semanal', 'M3 5h18v16H3zM7 3v4m10-4v4M3 10h18M8 15l3 3 5-5'],
  ['stock', 'Inventario', 'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10M8 5l9 5v4'],
  ['jt', 'Jefe de terreno', 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21v-2a6 6 0 0 1 6-6l2 3 2-3a6 6 0 0 1 6 6v2z'],
  ['cie', 'Cuadrillas', 'M13 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 20a7 6 0 0 1 14 0zM16 5a3 3 0 0 1 0 6m1 3q5 0 5 6h-3'],
];
const nombres = Object.fromEntries(nodos);
const condiciones = ['Tarea previa', 'Material', 'Cuadrilla', 'Equipo', 'Subcontrato', 'Protocolo'];
const fallaPrevia = ['falla', 'ok', 'ok', 'ok', 'ok', 'na'];
// Resumen del caso historia de agente.demo. No avanza el reloj ni manda mensajes.
const ensayo = [
  ['17:00','cap','entra','Audio del capataz','«El dormitorio 302 quedó pendiente. Faltó yeso cartón».','Escucha'],
  ['17:00','plan','entra','Cruza el audio con el plan','Tres tabiques programados para hoy.','Compara'],
  ['17:00','cap','sale','Pide confirmación','«Dos terminados y uno pendiente. ¿Correcto?»','Consulta'],
  ['17:00','cap','entra','El capataz confirma','«Sí, correcto».','Recibe'],
  ['17:00','plan','sale','Registra el avance','Dos de tres tabiques terminados.','Registra'],
  ['17:00','stock','entra','Detecta el faltante','Yeso cartón · 0 planchas en bodega.','Verifica'],
  ['17:00','bod','cola','Deja una consulta en cola','Bodega debe confirmar el pedido de 120 planchas.','Programa'],
  ['18:00','plan','entra','El cielo del 302 no puede partir','Primero hay que terminar el tabique.','Verifica', fallaPrevia],
  ['18:00','sub','sale','Consulta al subcontrato','¿Hay carpinteros disponibles mañana?','Coordina'],
  ['18:00','ot','sale','Pide el protocolo','Oficina técnica debe confirmar la revisión.','Coordina'],
  ['18:00','cie','sale','Busca otra tarea para cielos','Propone trabajar en el pasillo del piso 4.','Propone'],
  ['18:12','bod','sale','Consulta a bodega','¿Sigue en pie el pedido de yeso cartón?','Coordina'],
  ['18:13','bod','entra','Bodega confirma el pedido','Las 120 planchas siguen en camino.','Recibe'],
  ['18:15','jt','sale','Avisa al jefe de terreno','El dormitorio 302 está bloqueado. Hay una alternativa.','Informa'],
  ['19:05','jt','entra','El jefe aprueba la reserva','«Acepta la reserva del cielo del dormitorio 302».','Recibe'],
  ['19:05','plan','sale','Actualiza el plan','La cuadrilla pasa al pasillo del piso 4.','Registra'],
  ['07:00','cie','sale','Envía la tarea del día','Cielos · Pasillo del piso 4.','Coordina'],
  ['07:00','cie','entra','La cuadrilla parte','«Partimos».','Confirmado'],
].map(([hora,nodo,via,titulo,detalle,accion,checks]) => ({hora,nodo,via,titulo,detalle,accion,checks}));

function area(id = '') {
  if (id === 'PER-JO') return '';  // Su resumen semanal no activa el teléfono del jefe de terreno.
  if (id.startsWith('PER-SUB')) return 'sub';
  return ({'PER-CAP-TAB':'cap','PER-BOD':'bod','PER-OT':'ot','PER-JT':'jt'})[id] || 'cie';
}
function corto(texto) {
  const t = String(texto || '').replace(/(?:\+?\d[\s().-]*){8,}/g,'•••• ').replace(/\s+/g,' ').trim();
  return t.length <= 92 ? t : t.slice(0,89).replace(/\s+\S*$/,'') + '…';
}
const fases = {
  audio: ['Audio recibido','Descargando la nota de voz','Recibe'],
  transcribiendo: ['Transcribe el audio','De voz a texto','Transcribe'],
  interpretando: ['Interpreta el reporte','Identifica la tarea y el avance','Analiza'],
  sin_voz: ['Falta repetir el audio','No se obtuvo una transcripción','Sin voz'],
  error: ['Error de audio','No se completó el proceso','Revisar'],
};

function cambios(d, anterior) {
  const eventos = [];
  const personas = new Map(d.personas.map(p => [p.id, p]));
  const rol = id => personas.get(id)?.rol.split(' (')[0] || nombres[area(id)];
  const previas = new Set(lista(anterior.actividad).map(a => a.id));
  for (const a of lista(d.actividad)) {
    if (previas.has(a.id) || !fases[a.fase]) continue;
    const [titulo, detalle, accion] = fases[a.fase];
    eventos.push({nodo:area(a.persona), via:'entra', titulo, detalle:rol(a.persona) + ' · ' + detalle, accion, fuente:'WhatsApp', audio:true});
  }
  const publicado = m => !['pendiente','cola','noche'].includes(m.canal);
  const vistos = new Set(anterior.mensajes.filter(publicado).map(m => m.id));
  const mensajes = d.mensajes.filter(m => publicado(m) && !vistos.has(m.id));
  const tareas = d.verificaciones || {};
  const pasos = new Map(d.pasos.map(p => [p.id,p]));
  const colas = new Set(anterior.pasos.flatMap(p => p.salidas.filter(s => s.en_cola).map(s => s.mensaje_id)));
  const chequeados = new Set();
  function verificar(t, hora) {
    if (!t?.chequeos.length || chequeados.has(t)) return;
    chequeados.add(t);
    const falla = t.chequeos.find(c => c.estado === 'falla');
    const titulo = falla?.nombre === 'Tarea previa' ? 'Falta terminar la tarea previa'
      : falla ? 'Requisito pendiente · ' + falla.nombre : 'Revisa las condiciones';
    eventos.push({hora, nodo:'plan', via:'entra', titulo, detalle:t.nombre, accion:'Verifica',
      checks:t.chequeos.map(c => c.estado), fuente:'Tablero'});
  }
  const consultas = {material:'Consulta el stock', protocolo:'Pide el protocolo', subcontrato:'Consulta al subcontrato',
    mano_obra:'Confirma la cuadrilla', equipo:'Verifica los equipos'};
  for (const m of mensajes) {
    const id = m.persona_id, nodo = area(id), hora = m.hora;
    const entra = m.direccion === 'entrante';
    const fuente = entra ? (m.voz && d.en_vivo ? 'Nota de voz' : personas.get(id)?.real ? 'Entrada' : 'Simulación')
      : m.canal === 'whatsapp' ? 'WhatsApp' : 'Bandeja';
    const lectura = !entra && m.clave?.endsWith(':lectura');
    const revision = m.clave?.startsWith('revision:') && consultas[m.clave.split(':')[2]];
    const titulo = lectura ? 'Pide confirmación' : revision || (entra ? rol(id) : 'Para ' + rol(id).toLowerCase());
    let detalle = m.texto || '';
    if (!entra) {
      detalle = detalle.replace(/^Hola, [^.]+\.\s*/i, '');
      if (lectura) detalle = detalle.replace(/^Entendí: /,'').replace(/el tabique del /gi,'').replace(/, /g,' ');
      if (revision) detalle = detalle.match(/¿[^?]+\?/)?.[0] || detalle;
    }
    eventos.push({hora, nodo, via:entra?'entra':'sale', titulo, fuente,
      detalle:corto(detalle), accion:entra ? (m.voz ? 'Transcripción' : 'Recibe') : lectura || revision ? 'Consulta' : 'Responde'});
    const paso = pasos.get(m.id);
    if (!paso) continue;
    const cierres = paso.registros.filter(r => r.tipo === 'registro');
    if (cierres.length) {
      const hechas = cierres.filter(r => r.estado === 'cumplida').length;
      eventos.push({hora,nodo:'plan',via:'sale',titulo:'Registra el avance',
        detalle:`${hechas} de ${cierres.length} tareas terminadas`,accion:'Registra'});
      for (const r of cierres.filter(r => r.estado !== 'cumplida')) {
        verificar(Object.values(tareas).find(t => t.previas.includes(r.tarea_id)), hora);
      }
    }
    // Solo proyectar existencias cuando el propio motor las informó en esta respuesta.
    const stock = paso.salidas.map(s => s.texto.match(/Bodega tiene [^.]+/i)?.[0]).find(Boolean);
    if (stock) eventos.push({hora,nodo:'stock',via:'entra',titulo:'Revisa el inventario',
      detalle:corto(stock),accion:'Verifica',fuente:'Inventario'});
    for (const s of paso.salidas.filter(s => s.en_cola && !colas.has(s.mensaje_id))) {
      eventos.push({hora, nodo:area(s.persona_id), via:'cola', titulo:'En cola · ' + rol(s.persona_id),
        detalle:corto(s.texto), accion:'Programa'});
    }
  }
  for (const [id,t] of Object.entries(tareas)) {
    if (chequeados.size) break;
    const viejo = anterior.verificaciones?.[id];
    if (viejo && JSON.stringify(t.chequeos) !== JSON.stringify(viejo.chequeos)) verificar(t,d.hora);
  }
  for (const c of d.cambios) {
    if (anterior.cambios.some(r => r.id === c.id && r.estado === c.estado)) continue;
    const titulo = {aceptado:'Cambio aprobado',rechazado:'Cambio rechazado',propuesto:'Propone un cambio'}[c.estado];
    eventos.push({nodo:'plan',via:'sale',titulo:titulo || 'Cambio de plan',detalle:corto(c.tarea),accion:'Plan',fuente:c.decidido_por || 'Agente'});
  }
  if (d.caso === 'historia' && d.hora === '19:05' && anterior.hora !== d.hora) {
    eventos.push({turno:'jt',titulo:'Turno del jefe de terreno', detalle:'Puede consultar el plan y decidir sobre la reserva.',
      accion:'En espera', fuente:'Decisión humana'});
  }
  return eventos;
}

let datos, timer, indice, pausado, cola, siguiendo;
const contenedor = () => $('mapa');
// Se conserva el selector (y sus eventos) al reconstruir el mapa.
const selector = $('selector-cel');
function montar(d) {
  $('cab').innerHTML = String(html`<div class="esc-marca"><img src="/web/img/logo.svg" alt=""><b>Cancha Lista</b></div>
    <div class="map-modo" id="map-modo"></div><div class="map-mandos">
      <button id="map-play" hidden></button>${selector ? '' : html`<button data-vista>Chats</button>`}
      <button data-operador title="Operador (O)" aria-label="Operador">···</button></div>`);
  if (selector) $('map-play').before(selector);
  $('cuerpo-in').innerHTML = String(html`<div id="mapa">
    <svg class="map-cables" viewBox="0 0 1000 500" preserveAspectRatio="none" aria-hidden="true">
    ${nodos.map(([id],i) => {
      const x = i < 4 ? 230 : 770, y = 62.5 + (i % 4)*125;
      const ruta = `M ${x} ${y} C ${500+(x-500)*.43} ${y} ${500+(x-500)*.63} 250 500 250`;
      return html`<g id="via-${id}"><path d="${ruta}"/><path class="map-corriente" d="${ruta}"/>
        <circle cx="${x}" cy="${y}" r="4"/></g>`;
    })}</svg>
    ${nodos.map(([id,nombre,trazo],i) => html`<div id="area-${id}" class="map-area ${i<4?'izq':'der'}" style="top:${12.5+(i%4)*25}%">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="${trazo}"/></svg>${nombre}</div>`)}
    <div class="map-centro">
      <div class="map-rotor"></div>
      <div class="map-core"><img src="/web/img/avatar.svg" alt=""><b>Agente</b>
      <span id="map-accion"></span></div>
    </div>
    <div class="map-checks" id="map-checks"></div>
    </div>`);
  $('pie').innerHTML = String(html`<div class="map-barra" id="map-barra"></div>
    <div class="map-tiempo" title="Hora de obra"><span id="map-hora"></span></div>
    <div class="map-texto" aria-live="polite" id="map-texto"></div><div id="map-fuente"></div>`);
  $('map-play').onclick = () => {
    if (siguiendo) { iniciarEnsayo(); return; }
    pausado = !pausado;
    clearTimeout(timer);
    $('map-play').textContent = pausado ? 'Continuar' : 'Pausa';
    contenedor().classList.toggle('pausa',pausado);
    if (!pausado) timer = setTimeout(reproducir, 800);
  };
  if (!d.en_vivo && selector) {
    siguiendo = true;
    $('map-play').hidden = false;
    $('map-play').textContent = 'Ensayar';
    mostrar({accion:'En espera',titulo:'Esperando actividad',detalle:'WhatsApp desactivado en este equipo.',fuente:'Local'});
  } else if (!d.en_vivo) iniciarEnsayo();
  else {
    siguiendo = true;
    const cap = d.personas.find(p => p.id === 'PER-CAP-TAB');
    mostrar({accion:'En espera',titulo:'Esperando audio del capataz', detalle:!cap?.real ? 'Falta vincular el teléfono de tabiquería'
      : !d.ia ? 'Transcripción desactivada' : 'WhatsApp · Tabiquería', fuente:'En espera'});
  }
}

function mostrar(e) {
  const mapa = contenedor();
  const activo = e.nodo;
  mapa.classList.remove('reposo');
  mapa.dataset.via = e.via || 'espera';
  for (const [id] of nodos) {
    $('area-'+id).classList.toggle('on',activo === id);
    $('via-'+id).classList.toggle('on',activo === id);
  }
  $('map-modo').textContent = datos.en_vivo ? 'En vivo' : siguiendo ? 'Modo local' : 'Ensayo automático';
  $('map-accion').textContent = e.accion;
  $('map-hora').textContent = e.hora || datos.hora;
  $('map-texto').innerHTML = String(html`<b>${e.titulo}</b><span>${e.detalle}</span>`);
  $('map-fuente').textContent = e.fuente || (e.via === 'cola' ? 'En cola' : e.via === 'entra' ? nombres[activo] + ' → Agente' : 'Agente → ' + nombres[activo]);
  $('map-checks').innerHTML = String(html`${(e.checks || []).map((estado,i) => html`<span class="${estado}" style="animation-delay:${i*105}ms">${icono(estado)} ${condiciones[i]}</span>`)}`);
  $('map-barra').style.width = siguiendo ? '0' : ((indice+1)*100/ensayo.length)+'%';
  const turno = e.turno || (['entra','sale'].includes(e.via) ? activo : '');
  if (selector) {
    selector.dataset.turno = turno;
    selector.dispatchEvent(new Event('turno'));
  }
}

function iniciarEnsayo() {
  clearTimeout(timer);
  cola = []; indice = 0; siguiendo = pausado = false;
  $('map-play').hidden = false;
  $('map-play').textContent = 'Pausa';
  contenedor().classList.remove('pausa');
  reproducir();
}
function reproducir() {
  mostrar(ensayo[indice]);
  indice = (indice+1) % ensayo.length;
  timer = setTimeout(reproducir, 3600);
}
function siguiente() {
  timer = null;
  if (!cola.length) {
    contenedor().classList.add('reposo');
    return;
  }
  const e = cola.shift();
  mostrar(e);
  timer = setTimeout(siguiente, e.audio ? 850 : cola.length > 4 ? 1550 : 2550);
}
export function cerrarMapa() {
  clearTimeout(timer);
  timer = datos = null;
  cola = [];
}
export function pintarResumen(d) {
  if (!contenedor() || datos?.en_vivo !== d.en_vivo || d.ahora < datos?.ahora ||
      (d.mensajes.length < datos?.mensajes.length && !d.mensajes.some(m => m.id === datos.mensajes.at(-1)?.id))) {
    cerrarMapa();
    datos = d;
    montar(d);
    return;
  }
  const nuevos = cambios(d,datos);
  datos = d;
  if (!nuevos.length) return;
  if (!siguiendo || nuevos.some(e => e.accion === 'Recibe' && e.audio)) {
    clearTimeout(timer);
    timer = null; cola = []; siguiendo = true;
    contenedor().classList.remove('pausa');
    $('map-play').textContent = 'Repetir ensayo';
  }
  // Al saltar el reloj llegan decenas de mensajes. Mostrar una acción por área
  // y sentido, conservando decisiones y dando prioridad al intercambio humano.
  if (nuevos.some(e => e.fuente === 'Entrada' || e.fuente === 'Nota de voz')) {
    cola = cola.filter(e => e.audio || e.fuente === 'WhatsApp');
  }
  const claves = new Set();
  for (const e of nuevos) {
    const k = [e.nodo,e.via,e.accion].join('/');
    if (nuevos.length > 10 && claves.has(k) && !['WhatsApp','Entrada','Nota de voz'].includes(e.fuente)) continue;
    claves.add(k);
    cola.push(e);
  }
  if (!timer) siguiente();
}
