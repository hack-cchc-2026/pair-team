// Una presentación de Meet por vez. El navegador muestra un recorte local, sin grabar ni enviar imágenes.
const el = id => document.getElementById(id);
const dialogo = el('config');
const vidrio = el('vidrio');
const abrir = el('vincular');
const estilo = document.createElement('style');
estilo.textContent = `
#config {width:min(92vw,780px);max-height:95vh}
#config h2 {margin:0 0 .4em}
#config p {margin:.5em 0 .7em}
#config a {color:var(--esc-placa)}
#config [hidden] {display:none!important}
#config button.primario {background:var(--esc-placa);color:var(--esc-panel);font-weight:600}
#config button:disabled {opacity:.4;cursor:default}
#encuadre {position:relative;width:fit-content;max-width:100%;margin:.8em auto;overflow:hidden;cursor:crosshair;touch-action:none}
#encuadre video {display:block;max-width:100%;max-height:52vh;pointer-events:none}
#marco {position:absolute;box-shadow:0 0 0 200vw #000a;outline:2px solid var(--esc-placa);outline-offset:-2px;pointer-events:none}
#acciones-meet {display:flex;align-items:center;flex-wrap:wrap;gap:.6em}
#acciones-meet select {background:var(--esc-fondo-2);padding:.55em;border-radius:6px}
#vidrio canvas {position:absolute;display:block;width:100%;height:100%;object-fit:contain}
#cel #vincular {max-width:90%;font-size:.94em}
#cel .con-video {background:black}
`;
document.head.append(estilo);
dialogo.innerHTML = `
  <form method="dialog"><button aria-label="Cerrar">×</button></form>
  <h2>Compartir desde Meet</h2>
  <p id="ayuda-meet">Abre <a href="https://meet.google.com/" target="_blank" rel="noopener noreferrer">Google Meet</a> en otra ventana. En el Android entra con el código de la reunión y elige «Compartir pantalla». Cuando veas el celular en el PC, selecciona solo la ventana o pestaña de Meet.</p>
  <div id="encuadre" hidden><video autoplay playsinline muted disablepictureinpicture></video><div id="marco"></div></div>
  <p id="aviso" role="status"></p>
  <div id="acciones-meet">
   <select id="persona-meet" aria-label="Rol del celular"><option>Capataz</option><option>Bodega</option><option>Jefe de terreno</option></select>
   <button class="primario" id="elegir-meet">Elegir ventana de Meet</button>
   <button class="primario" id="aplicar" hidden>Mostrar recorte</button>
   <button id="fin" hidden>Desconectar del mapa</button>
  </div>
  <p><small>1, 2 o 3 cambian la etiqueta del rol. X oculta la pantalla. P ajusta el recorte. Para finalizar la presentación usa también «Dejar de compartir» en Android.</small></p>`;
const fuente = el('encuadre').querySelector('video');
const lienzo = document.createElement('canvas');
lienzo.hidden = true;
vidrio.prepend(lienzo);
const ctx = lienzo.getContext('2d',{alpha:false});
let toma, zona, inicio, aplicada, visible=false, frame;
const selector=el('persona-meet');
const ajustando = () => !!toma && dialogo.open;
function pintar(){
  const directo = visible && !!aplicada && !!toma;
  lienzo.hidden = !directo;
  abrir.hidden = directo;
  abrir.textContent = aplicada ? 'Mostrar celular' : toma ? 'Ajustar recorte' : '+ Vincular Meet';
  vidrio.classList.toggle('con-video',directo);
  el('rol').textContent = selector.value;
  el('estado').textContent = directo ? '● Meet en directo' : aplicada ? 'Oculto' : 'Meet · Sin proyectar';
  el('estado').classList.toggle('directo',directo);
  el('elegir-meet').hidden = !!toma;
  el('fin').hidden = !toma;
  el('aplicar').hidden = !toma;
  el('aplicar').disabled = !zona;
  el('encuadre').hidden = !toma;
  el('ayuda-meet').hidden = !!toma;
}
function parar(){
  const anterior=toma;
  toma=zona=aplicada=inicio=null;
  visible=false;
  cancelAnimationFrame(frame);
  fuente.srcObject=null;
  lienzo.width=1;
  anterior?.getTracks().forEach(t=>t.stop());
  el('aviso').textContent='';
  pintar();
}
function proyectar(){
  if (!toma) return;
  if (visible && aplicada && fuente.readyState>=2) {
    const w=fuente.videoWidth,h=fuente.videoHeight;
    const {x,y,ancho,alto,aspecto}=aplicada;
    if (Math.abs(w/h-aspecto)>.02) {
      visible=false; aplicada=null; zona=null; pintar();
    } else {
      ctx.drawImage(fuente,x*w,y*h,ancho*w,alto*h,0,0,lienzo.width,lienzo.height);
    }
  }
  frame=requestAnimationFrame(proyectar);
}
function marcar(){
  const m=el('marco');
  m.hidden=!zona;
  if (zona) Object.assign(m.style,{left:zona.x*100+'%',top:zona.y*100+'%',width:zona.ancho*100+'%',height:zona.alto*100+'%'});
  el('aplicar').disabled = !zona || zona.ancho<.035 || zona.alto<.10;
}
function ajustar(){
  if (!toma || !fuente.videoHeight) return;
  const aspecto=fuente.videoWidth/fuente.videoHeight;
  const ancho=Math.min(.88,.88*9/20/aspecto);
  zona=aplicada && Math.abs(aspecto-aplicada.aspecto)<.02 ? {...aplicada} : {x:(1-ancho)/2,y:.06,ancho,alto:.88};
  el('aviso').textContent='Arrastra de una esquina a la opuesta para enmarcar solo el teléfono. Mantén fija la ventana de Meet.';
  marcar();
}
const panel=el('encuadre');
function punto(ev){
  const r=panel.getBoundingClientRect();
  const limitar=n=>Math.max(0,Math.min(1,n));
  return {x:limitar((ev.clientX-r.left)/r.width),y:limitar((ev.clientY-r.top)/r.height)};
}
panel.onpointerdown=ev=>{
  if (ev.button!==0) return;
  panel.setPointerCapture(ev.pointerId);
  inicio=punto(ev);
};
panel.onpointermove=ev=>{
  if (!inicio) return;
  const p=punto(ev);
  zona={x:Math.min(p.x,inicio.x),y:Math.min(p.y,inicio.y),ancho:Math.abs(p.x-inicio.x),alto:Math.abs(p.y-inicio.y)};
  marcar();
};
panel.onlostpointercapture=()=>{inicio=null;};
fuente.onresize=()=>{ if (ajustando()) ajustar(); };
el('elegir-meet').onclick=async()=>{
  const b=el('elegir-meet');
  b.disabled=true;
  try {
    const f=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
    const pista=f.getVideoTracks()[0];
    const tipo=pista.getSettings().displaySurface;
    if (!dialogo.open || (tipo && !['window','browser'].includes(tipo))) {
      f.getTracks().forEach(t=>t.stop());
      el('aviso').textContent='Elige solo Meet. Se descartó el escritorio completo.';
      return;
    }
    toma=f;
    pista.onended=()=>{ if (toma===f) parar(); };
    pista.onmute=()=>{ if (toma===f){ visible=false; pintar(); } };
    fuente.srcObject=f;
    pintar();
    await fuente.play();
    if(toma===f){ ajustar(); proyectar(); }
  } catch {
    parar();
    el('aviso').textContent='No se recibió imagen. Verifica que la ventana de Meet esté abierta e inténtalo de nuevo.';
  } finally { b.disabled=false; }
};
el('aplicar').onclick=()=>{
  if (!zona || !fuente.videoHeight) return;
  aplicada={...zona,aspecto:fuente.videoWidth/fuente.videoHeight};
  lienzo.width=Math.round(zona.ancho*fuente.videoWidth);
  lienzo.height=Math.round(zona.alto*fuente.videoHeight);
  vidrio.style.setProperty('--aspecto',lienzo.width+'/'+lienzo.height);
  visible=true;
  pintar();
  dialogo.close();
};
dialogo.onclose=()=>{ if (!aplicada) parar(); };
el('fin').onclick=()=>{parar();dialogo.close();};
function editar(){dialogo.showModal();ajustar();}
el('configurar').onclick=editar;
abrir.onclick=()=>{if (aplicada){visible=true;pintar();}else editar();};
selector.onchange=pintar;
document.addEventListener('keydown',ev=>{
  if (dialogo.open) {ev.stopImmediatePropagation();return;}
  if (!el('mapa') || ev.repeat || ev.ctrlKey || ev.metaKey || ev.altKey || ev.target.closest('input,textarea,select') || !el('op').hidden) return;
  const tecla=ev.key.toLowerCase();
  if (tecla==='p') editar();
  else if (tecla==='x' && aplicada){visible=!visible;pintar();}
  else if (['1','2','3'].includes(tecla)){selector.selectedIndex=Number(tecla)-1;pintar();}
  else return;
  ev.preventDefault();
},true);
window.addEventListener('pagehide',parar);
pintar();
