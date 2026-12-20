// Los vídeos se quedan en la pestaña. La entrada de WhatsApp sigue su recorrido normal.
const el = id => document.getElementById(id);
const video = document.querySelector('#vidrio video');
const roles = [
  {nombre:'Capataz', nodo:'cap', pregunta:'¿Cómo quedaron los tabiques del 301 y del 302?', lectura:'Entendí que terminaron dos. El dormitorio 302 quedó pendiente por falta de yeso cartón. ¿Correcto?', respuesta:'Sí, correcto'},
  {nombre:'Bodega', nodo:'bod', pregunta:'¿Sigue en pie el pedido de 120 planchas de yeso cartón?', respuesta:'Sí, se mantiene.'},
  {nombre:'Jefe de terreno', nodo:'jt', pregunta:'El cielo del 302 está bloqueado. ¿Usamos la reserva del pasillo del piso 4?', respuesta:'Acepta la reserva del cielo del dormitorio 302.'}
];
let elegido = 0, auto = true, oculto = false, ultimoTurno = 0, eraEnsayo = false;
const soloPantallas = new URLSearchParams(location.search).get('wifi') === '1';
if (soloPantallas) auto = false;
const ensayo = () => el('map-modo')?.textContent === 'Ensayo automático';
const conVentanas = () => roles.some(r => r.stream);
for (let i=0; i<34; i++) {
  const barra = document.createElement('i');
  barra.style.height = (18 + (i*87%81))+'%';
  barra.style.animationDelay = -(i*0.13)+'s';
  el('onda').querySelector('div').append(barra);
}
function pintar() {
  const r = roles[elegido];
  const ejemplo = !oculto && !soloPantallas && ensayo() && !conVentanas();
  const stream = oculto ? null : r.stream;
  el('rol').textContent = r.nombre;
  el('estado').textContent = oculto ? 'Pantalla oculta' : stream ? '● En directo' : ejemplo ? 'Ejemplo' : 'Sin conectar';
  el('estado').classList.toggle('directo', !!stream);
  el('vidrio').classList.toggle('con-video', !!stream);
  video.hidden = !stream;
  if (video.srcObject !== (stream || null)) video.srcObject = stream || null;
  el('vincular').hidden = !!stream || ejemplo;
  el('vincular').textContent = oculto ? 'Mostrar pantalla' : '+ Vincular ventana';
  el('ejemplo').hidden = !ejemplo;
  if (ejemplo) {
    el('pregunta').textContent = r.pregunta;
    el('onda').hidden = elegido !== 0;
    const titulo = el('map-texto')?.querySelector('b')?.textContent;
    const alInicio = elegido === 0 && ['Audio del capataz','Cruza el audio con el plan'].includes(titulo);
    el('lectura').hidden = !r.lectura || alInicio;
    el('lectura').textContent = r.lectura || '';
    el('respuesta').hidden = alInicio || ['Pide confirmación','Consulta a bodega','Avisa al jefe de terreno','Deja una consulta en cola'].includes(titulo);
    el('respuesta').textContent = r.respuesta;
  }
  roles.forEach((rol,i) => {
    rol.boton.setAttribute('aria-pressed',i===elegido);
    rol.boton.classList.toggle('vinculado',!!rol.stream);
    rol.enlace.textContent = rol.stream ? 'Desconectar' : 'Vincular ventana';
  });
  el('auto').setAttribute('aria-pressed',auto);
  el('negro').textContent = oculto ? 'Mostrar' : 'Ocultar';
}
function fijar(i) {
  auto = false;
  elegido = i;
  pintar();
}
function seguir() {
  auto = !auto;
  if (auto && (roles[ultimoTurno].stream || !conVentanas())) elegido = ultimoTurno;
  pintar();
}
function apagar(i) {
  const rol = roles[i];
  const fuente = rol.stream;
  rol.stream = null;
  fuente?.getTracks().forEach(t => t.stop());
  if (i === elegido && fuente) { oculto = true; auto = false; }
  pintar();
}
async function conectar(i) {
  el('aviso').textContent = '';
  if (!navigator.mediaDevices?.getDisplayMedia) {
    el('aviso').textContent = 'Abre el escenario en un navegador con captura de ventanas desde 127.0.0.1.';
    return;
  }
  const rol = roles[i];
  rol.enlace.disabled = true;
  try {
    const fuente = await navigator.mediaDevices.getDisplayMedia({video:{displaySurface:'window'},audio:false});
    const pista = fuente.getVideoTracks()[0];
    const tipo = pista.getSettings().displaySurface;
    if (!el('config').open) {
      fuente.getTracks().forEach(t => t.stop());
      return;
    }
    if (tipo && tipo !== 'window') {
      fuente.getTracks().forEach(t => t.stop());
      el('aviso').textContent = 'Selecciona una ventana de scrcpy. Se descartó la pantalla o pestaña completa.';
      return;
    }
    rol.stream = fuente;
    pista.addEventListener('ended',() => { if (rol.stream === fuente) apagar(i); });
    pista.addEventListener('mute',() => { if (rol.stream === fuente && elegido === i) { oculto = true; pintar(); } });
    el('aviso').textContent = 'Ventana vinculada a ' + rol.nombre + '. Comprueba la pantalla antes de proyectar.';
    auto = false;
    if (!roles[elegido].stream) elegido = i;
    if (elegido === i) oculto = false;
    pintar();
  } catch {
    el('aviso').textContent = 'No se vinculó la ventana. Puedes volver a elegirla.';
  } finally { rol.enlace.disabled = false; }
}
roles.forEach((r,i) => {
  r.boton = document.createElement('button');
  r.boton.textContent = (i+1)+' '+(i===2?'Jefe':r.nombre);
  r.boton.onclick = () => fijar(i);
  el('cambiar').append(r.boton);
  const fila = document.createElement('div');
  fila.textContent = r.nombre;
  r.enlace = document.createElement('button');
  r.enlace.onclick = () => r.stream ? apagar(i) : conectar(i);
  fila.append(r.enlace);
  el('fuentes').append(fila);
});
function abrir() { el('aviso').textContent = ''; el('config').showModal(); }
el('configurar').onclick = abrir;
el('vincular').onclick = () => oculto ? el('negro').click() : abrir();
el('auto').onclick = seguir;
el('negro').onclick = () => { oculto = !oculto; pintar(); };
el('fin').onclick = () => { roles.forEach((r,i) => apagar(i)); el('config').close(); };
video.onresize = () => {
  if (video.videoHeight) el('vidrio').style.setProperty('--aspecto',video.videoWidth+'/'+video.videoHeight);
};
document.addEventListener('keydown',e => {
  if (e.repeat || e.altKey || e.ctrlKey || e.metaKey || e.target.closest('input,textarea,select') || !el('mapa')) return;
  if (el('config').open) { e.stopImmediatePropagation(); return; }
  if (el('op') && !el('op').hidden) return;
  const k = e.key.toLowerCase();
  if (['1','2','3'].includes(k)) fijar(+k-1);
  else if (k === 'a') seguir();
  else if (k === 'x') el('negro').click();
  else if (k === 'p') abrir();
  else return;
  e.preventDefault();
}, true);
function turno() {
  const mapa = el('mapa');
  if (!mapa) return;
  const esEnsayo = ensayo();
  if (eraEnsayo && !esEnsayo && !conVentanas()) auto = false;
  eraEnsayo = esEnsayo;
  // Solo cambiar por una comunicación con ese rol, nunca por un aviso en cola.
  const turnoJefe = el('map-texto')?.querySelector('b')?.textContent === 'Turno del jefe de terreno';
  const nodo = turnoJefe ? 2 : roles.findIndex(r => el('area-'+r.nodo)?.classList.contains('on'));
  if (nodo >= 0 && (turnoJefe || ['entra','sale'].includes(mapa.dataset.via))) {
    ultimoTurno = nodo;
    if (auto && (roles[nodo].stream || !conVentanas())) elegido = nodo;
  }
  pintar();
}
new MutationObserver(turno).observe(el('escenario'),{childList:true,subtree:true});
window.addEventListener('pagehide',() => roles.forEach((r,i) => { if (r.stream) apagar(i); }));
turno();
