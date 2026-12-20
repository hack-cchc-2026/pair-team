// Los vídeos se quedan en la pestaña. La entrada de WhatsApp sigue su recorrido normal.
const el = id => document.getElementById(id);
const video = document.querySelector('#vidrio video');
const roles = [
  {nombre:'Capataz', nodo:'cap'},
  {nombre:'Bodega', nodo:'bod'},
  {nombre:'Jefe de terreno', nodo:'jt'},
];
let elegido = 0, auto = false, oculto = false, ultimoTurno = 0;
function pintar() {
  const r = roles[elegido];
  const stream = oculto ? null : r.stream;
  el('rol').textContent = r.nombre;
  el('estado').textContent = oculto ? 'Pantalla oculta' : stream ? '● En directo' : 'Sin conectar';
  el('estado').classList.toggle('directo', !!stream);
  el('vidrio').classList.toggle('con-video', !!stream);
  video.hidden = !stream;
  if (video.srcObject !== (stream || null)) video.srcObject = stream || null;
  el('pantalla-rol').textContent = oculto ? 'Pantalla oculta' : r.nombre;
  el('vincular').textContent = oculto ? 'Mostrar pantalla' : 'Vincular ventana';
  el('configurar').title = 'Configurar celulares (P) · ' + el('estado').textContent;
  el('fin').disabled = !roles.some(rol => rol.stream);
  roles.forEach((rol,i) => {
    rol.boton.setAttribute('aria-pressed',i===elegido);
    rol.boton.classList.toggle('vinculado',!!rol.stream);
    rol.boton.title = rol.nombre + (rol.stream ? ' · En directo' : ' · Sin conectar');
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
  if (auto && roles[ultimoTurno].stream) elegido = ultimoTurno;
  pintar();
}
function apagar(i) {
  const rol = roles[i];
  const fuente = rol.stream;
  rol.stream = null;
  fuente?.getTracks().forEach(t => t.stop());
  if (i === elegido && fuente) { oculto = false; auto = false; }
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
  const tecla = document.createElement('kbd');
  tecla.textContent = i+1;
  r.boton.append(tecla, r.nombre);
  r.boton.onclick = () => fijar(i);
  el('cambiar').append(r.boton);
  const fila = document.createElement('div');
  fila.textContent = (i+1) + ' · ' + r.nombre;
  r.enlace = document.createElement('button');
  r.enlace.onclick = () => r.stream ? apagar(i) : conectar(i);
  fila.append(r.enlace);
  el('fuentes').append(fila);
});
function abrir() { el('aviso').textContent = ''; el('config').showModal(); }
el('configurar').onclick = abrir;
el('vincular').onclick = () => oculto ? el('negro').click() : abrir();
el('listo').onclick = () => el('config').close();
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
  const nodo = roles.findIndex(r => r.nodo === el('selector-cel').dataset.turno);
  if (nodo >= 0) {
    ultimoTurno = nodo;
    if (auto && roles[nodo].stream) elegido = nodo;
  }
  pintar();
}
el('selector-cel').addEventListener('turno', turno);
window.addEventListener('pagehide',() => roles.forEach((r,i) => { if (r.stream) apagar(i); }));
turno();
