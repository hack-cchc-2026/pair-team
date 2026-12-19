const $ = id => document.getElementById(id)
const ensayo = window.ensayo
let paso = 0
const iconos = {
  grid:"M3 3h7v7H3ZM14 3h7v7h-7ZM3 14h7v7H3ZM14 14h7v7h-7Z",
  gantt:"M3 3v18h18M6 6h8v2H6ZM11 12h9v2h-9ZM6 17h4",
  file:"M5 2h9l5 5v15H5ZM14 2v6h5M9 12h6m-6 4h4",
  box:"m3 7 9-5 9 5v10l-9 5-9-5ZM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5",
  wallet:"M20 8V5H4a2 2 0 0 0-2 2v12h19V8H4a2 2 0 0 1-2-2M21 12h-6v4h6",
  list:"M9 4h6v3H9ZM9 5H5v16h14V5h-4M8 12l2 2 5-5M8 17h7",
  camera:"M2 7h5l2-3h6l2 3h5v13H2ZM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  send:"m3 4 18 8-18 8 3-8ZM6 12h15",
  pulse:"M2 12h5l3-9 4 18 3-9h5",
  tasks:"M3 5l2 2 3-4m3 3h10M3 12l2 2 3-4m3 3h10M3 19l2 2 3-4m3 3h10",
  bell:"M18 8a6 6 0 1 0-12 0c0 8-3 8-3 10h18c0-2-3-2-3-10M10 21q2 2 4 0",
  building:"M4 21V3h11v18M15 9h5v12M2 21h20M7 7h1m3 0h1M7 11h1m3 0h1M7 15h1m3 0h1M9 21v-3h2v3",
  calendar:"M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M3 10h18M7 3v4m10-4v4",
  mic:"M9 5a3 3 0 1 1 6 0v6a3 3 0 0 1-6 0ZM5 10v1a7 7 0 0 0 14 0v-1M12 18v4m-3 0h6",
  down:"m6 9 6 6 6-6",right:"m9 6 6 6-6 6",plus:"M5 12h14M12 5v14",minus:"M5 12h14",
  target:"M20 12a8 8 0 1 1-16 0 8 8 0 1 1 16 0M12 2v4m0 12v4m-10-10h4m12 0h4M10 12h4m-2-2v4",
  expand:"M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5",close:"M6 6l12 12M6 18 18 6",
  rotate:"M5 16C-3 13 2 6 12 6s15 7 7 10q-4 2-9 1m3-3-4 3 4 3",
  filter:"M3 5h18M6 12h12M9 19h6",
  ok:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0m-13 0 3 3 5-6",
  alert:"M10.4 4.3a1.8 1.8 0 0 1 3.2 0l8 14a1.8 1.8 0 0 1-1.6 2.7H4a1.8 1.8 0 0 1-1.6-2.7ZM12 9v4m0 4v.1",
  eye:"M3 3l18 18M5 6Q3 8 1 12q7 10 16 6M9 5q8-2 14 7l-3 4m-9-7a3 3 0 0 0 4 4",
  clock:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6l4 2",
  download:"M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  edit:"m15 5 4 4M4 20l5-1L21 7l-4-4L5 15Z"
}
function icono(nombre) {
  return '<svg class="glyph" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="'+iconos[nombre]+'"/></svg>'
}
document.querySelectorAll("[data-icon]").forEach(el => el.innerHTML=icono(el.dataset.icon))
const mostrarPanorama = crearVisor($("panorama"))
const titulos = {avance:"Avance de obra",plan:"Plan semanal",resumen:"Informe del supervisor",bodega:"Seguimiento de bloqueos",pago:"Estado de pago"}
const colores = {verificada:"#0c9a76",con_diferencia:"#e88a21",no_verificable_por_imagen:"#7a879d",pendiente:"#8190a5"}
const signos = {verificada:"ok",con_diferencia:"alert",no_verificable_por_imagen:"eye",pendiente:"clock"}
const escapeHTML = v => String(v??"").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))
const h = escapeHTML
let datos, dia, hashDatos, seleccion="P3-302-DOR", tab="avance", temporizador, turno=0
let capturaElegida, grabando, dictando, piso=3
const nombre = id => {
  if(!id) return ""
  if(id.endsWith("-PAS")) return "Pasillo común"
  const [,depto,zona] = id.split("-")
  return ({EST:"Estar",DOR:"Dormitorio",BAN:"Baño"}[zona]||zona)+" "+depto
}
const rol = codigo => datos.capataces[codigo] || ({jefe:"Supervisor",inspector:"Inspector 360°",bodega:"Bodega",oficina:"Oficina técnica"}[codigo] || codigo)
const fecha = s => new Date(s).toLocaleString("es-CL",{dateStyle:"short",timeStyle:"short",timeZone:"America/Santiago"})
const badge = estado => '<span class="badge '+estado+'">'+icono(signos[estado])+h(datos.estados[estado])+'</span>'
const opcion = (valor,texto) => '<option value="'+h(valor)+'">'+h(texto)+'</option>'
const vacio = texto => '<div class="empty">'+h(texto)+'</div>'
function aviso(texto){
  clearTimeout(temporizador)
  $("toast").textContent=texto
  $("toast").hidden=false
  temporizador=setTimeout(()=>$("toast").hidden=true,4500)
}
async function api(ruta, body, audio=false){
  const opts = body===undefined ? {} : {method:"POST",headers:{"Content-Type":audio?body.type:"application/json"},
                                         body:audio?body:JSON.stringify(body)}
  const res = await fetch("/api/"+ruta,opts)
  if(!res.ok){
    const data = await res.json().catch(()=>({}))
    throw Error(typeof data.detail==="string"?data.detail:"Revisa los datos ingresados.")
  }
  return res.json()
}
async function actualizar(forzar=false) {
  const id=++turno
  try {
    const nuevos=ensayo ? ensayo.pasos[paso].dias[dia||2] : await api("estado"+(dia?"?dia="+dia:""))
    if(id!==turno) return
    const huella=JSON.stringify(nuevos)
    if(!forzar && huella===hashDatos) return
    datos=nuevos
    // Una pestaña puede servir archivos nuevos mientras sigue corriendo el servidor anterior.
    if(!datos.pisos){
      datos.anterior=true
      datos.pisos=datos.visita?{3:datos.visita}:{}
      datos.semana=[]
      for(const t of datos.tareas){
        const r=datos.reportes.find(r=>r.tarea===t.id)
        Object.assign(t,{lugar:nombre(t.recinto),autor:rol(t.capataz),objetivo:t.estados[t.meta],plan:r?"Reportada":"Sin reporte"})
        if(r && !r.version) r.vista_texto=t.estados[r.observado]
      }
    }
    hashDatos=huella
    dia=datos.dia
    $("dia").value=dia
    $("edificio").textContent=datos.obra
    $("modo").textContent=ensayo?"Ensayo guiado":datos.modo==="demo"?"Ensayo local":datos.whatsapp?"WhatsApp activo":datos.telegram?"Telegram activo":"Oficina técnica"
    const problemas=[...(datos.errores_entrada||[])]
    if(datos.anterior) problemas.push("Hay una actualización disponible. Reinicia el servidor con Ctrl+C y bash iniciar.sh para activar los informes automáticos.")
    if(datos.error_vision) problemas.push(datos.error_vision+" El agente volverá a intentarlo.")
    if(datos.analizando) problemas.push("Analizando las vistas del recorrido…")
    $("warning").hidden=!problemas.length
    $("warning").textContent=problemas.join(" ")
    $("actividad").textContent=ensayo?"Simulación":datos.anterior?"Reiniciar servidor":datos.analizando?"Analizando":problemas.length?"Revisar conexión":"Agente activo"
    $("actividad").classList.toggle("fallo",Boolean(problemas.length && !datos.analizando))
    $("nalert").textContent=datos.resumen.length || ""
    $("mensajes").classList.toggle("conCorreo",Boolean(datos.supervisor))
    if(!capturaElegida && (!seleccion || !datos.planta.recintos[seleccion] && !datos.tareas.some(t=>t.recinto===seleccion) && !datos.pisos[piso]?.planta.recintos[seleccion])){
      const t=datos.tareas.find(t=>t.recinto.startsWith("P"+piso+"-"))
      if(t) seleccion=t.recinto
    }
    if(!$("filtro").options.length){
      $("filtro").innerHTML=opcion("","Todos los estados")+Object.entries(datos.estados).map(([k,v])=>opcion(k,v)).join("")+opcion("sin_reporte","Sin reporte")
    }
    render()
  } catch(error) {
    console.error(error)
    hashDatos=null
    $("actividad").textContent="Sin conexión"
    $("actividad").classList.add("fallo")
    $("warning").textContent="Conexión local interrumpida. Reintentando…"
    $("warning").hidden=false
  }
}
function render() {
  if(!datos) return
  tab=location.hash.slice(1)
  if(!Object.hasOwn(titulos,tab)) tab="avance"
  $("title").textContent=titulos[tab]
  if(!ensayo) $("nuevo").innerHTML=icono("mic")+(datos.gemini||datos.whisper?"Reportar por voz":"Reportar avance")
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("active",a.hash==="#"+tab))
  $("nblock").textContent=datos.bloqueos.filter(b=>!b.hasta).length || ""
  $("avance").hidden=tab!=="avance"
  $("otra").hidden=tab==="avance"
  if(tab==="avance") {
    indicadores()
    ppc()
    mapa()
    tabla()
    detalle()
  } else if(tab==="plan") gantt()
  else if(tab==="resumen") resumen()
  else if(tab==="bodega") bloqueos()
  else pago()
  if(ensayo){
    document.body.classList.add("simulacion")
    $("inspector").hidden=true
    $("nuevo").innerHTML=icono("right")+h(ensayo.pasos[paso].siguiente)
    $("warning").hidden=false
    $("warning").textContent=ensayo.pasos[paso].mensaje
    document.querySelectorAll("[data-revisar],[data-nota],[data-accion],[data-liberar],[data-recordar],a[href^='/api'],a[href^='/informe']").forEach(el=>el.hidden=true)
  }
}
function elegir(id,captura) {
  seleccion=id
  if(id) piso=Number(id[1])
  capturaElegida=captura
  render()
}
function mapa(){
  $("piso").value=piso
  const vis=datos.pisos[piso]
  const planta=vis?.planta||(piso===3?datos.planta:null)
  $("cobertura").innerHTML=icono("camera")+h(vis?vis.capturas.length+" capturas":"Sin recorrido")+"<span>"+Object.keys(datos.pisos).length+"/5 pisos con datos</span>"+icono("right")
  $("ruta").disabled=!vis
  if(!planta){
    $("mapa").innerHTML=vacio("A la espera de la planta del piso "+piso)
    $("pieplano").textContent="Sin evidencia para este piso"
    return
  }
  const factor=36
  const W=planta.ancho*factor,H=planta.alto*factor
  const sfm=vis?.sfm
  const puntos=vis?.capturas||[]
  const fondo=planta.imagen?'<image width="'+W+'" height="'+H+'" href="/evidencia/'+planta.imagen+'"/>':""
  const marker=col=>'<span><i class="dot" style="color:'+col+'"></i>'
  let zonas="",textos="",ruta="",nodos=""
  for (const [id,[x,y,w,a]] of Object.entries(planta.recintos)){
    const xx=x*factor,yy=H-(y+a)*factor,an=w*factor,al=a*factor
    const cx=xx+an/2,cy=yy+al/2
    const [tipo,numero]=nombre(id).split(" ")
    const sel=id===seleccion?" sel":""
    const linea=(x1,y1,x2,y2)=>'<path d="M'+x1+' '+y1+'L'+x2+' '+y2+'" stroke="#556980" stroke-width="1.4"/>'
    const status=datos.reportes.find(r=>r.recinto===id)?.estado
    const esPasillo=id.endsWith("-PAS")
    const texto=esPasillo?'<text transform="translate('+(cx-10)+' '+(cy-64)+') rotate(-90)" text-anchor="middle" font-size="13">Pasillo</text>':
      '<text x="'+cx+'" y="'+(cy-26)+'" font-size="14" text-anchor="middle">'+h(tipo)+'</text>'+
      '<text x="'+cx+'" y="'+(cy-10)+'" font-size="13" text-anchor="middle">'+h(numero)+'</text>'
    zonas+='<g class="room'+sel+'" tabindex="0" role="button" aria-label="'+h(nombre(id))+'" data-room="'+h(id)+'"><rect class="zone" x="'+xx+'" y="'+yy+'" width="'+an+'" height="'+al+'" '+(fondo?'style="fill-opacity:0.15"':'')+'/>'
    if(!esPasillo && !fondo) {
      const puerta=xx+an*.28
      const base=id.endsWith("EST")?yy:yy+al
      const dir=id.endsWith("EST")?1:-1
      zonas+='<path stroke="#fff" stroke-width="4" d="M'+puerta+' '+base+'h28"/><path stroke="#8194a8" fill="none" stroke-width="1.4" d="M'+puerta+' '+base+'v'+(dir*28)+'a28 28 0 0 '+(dir<0?1:0)+' 28 '+(-dir*28)+'"/>'
      if(tipo!=="Baño"){
        const lateral=id.includes("301")?xx:xx+an
        zonas+='<path stroke="#fff" stroke-width="5" d="M'+lateral+' '+(cy-31)+'v62"/>'+linea(lateral-2,cy-31,lateral-2,cy+31)+linea(lateral+2,cy-31,lateral+2,cy+31)
      }
    }
    zonas+="</g>"
    textos+='<g class="room'+sel+'" pointer-events="none">'+texto+'</g>'
    if(status) textos+='<circle cx="'+(xx+an-14)+'" cy="'+(yy+14)+'" r="6.3" fill="'+colores[status]+'" stroke="white" stroke-width="2"/>'
  }
  if($("ruta").checked && vis){
    let path="",conectar=false
    for(const p of puntos) {
      const coord=sfm?sfm.trayectoria[p.id]:[p.x,p.y]
      if(!coord){conectar=false;continue}
      const x=coord[0]*factor,y=H-coord[1]*factor
      if(!vis.muestra) path+=(conectar?"L":"M")+x+","+y
      conectar=true
      const activo=capturaElegida?p.id===capturaElegida:p.recinto===seleccion
      if(activo) nodos+='<circle cx="'+x+'" cy="'+y+'" r="17" fill="#2366f1" opacity=".2"/>'
      nodos+='<circle data-nodo="'+p.id+'" cx="'+x+'" cy="'+y+'" r="'+(activo?9:p.recinto?6:3)+'" fill="'+(activo?"#1461ec":"#fff")+'" stroke="'+(activo?"white":"#2462de")+'" stroke-width="2.5" style="cursor:pointer"><title>Captura '+p.id+'</title></circle>'
    }
    if(vis.muestra) path="M243 334V224H64V81M64 224H175V54M243 224H422V81M422 224H311V54M243 224V156"
    ruta='<path d="'+path+'" stroke="#3071eb" stroke-width="2.8" stroke-dasharray="6 6" fill="none" stroke-linecap="round" pointer-events="none"/>'
  }
  $("mapa").innerHTML='<svg viewBox="-8 -8 '+(W+16)+' '+(H+16)+'" aria-label="Planta del piso 3 con recintos seleccionables"><rect width="'+W+'" height="'+H+'" fill="white" stroke="#314660" stroke-width="6"/>'+fondo+zonas+ruta+textos+nodos+'</svg>'
  $("pieplano").innerHTML=marker(colores.verificada)+"Verificada</span>"+marker(colores.con_diferencia)+"Con diferencia</span>"+marker(colores.no_verificable_por_imagen)+"No verificable</span>"
}
function entrega(m) {
  if(!m) return datos.anterior?"Versión anterior":"Esperando reportes"
  const canal=datos.whatsapp?"WhatsApp":"Telegram"
  return ({local:"Bandeja local",pendiente:"En cola para "+canal,enviando:"Enviando por "+canal,
    enviado:"Enviado por "+canal,incierto:"Entrega sin confirmar",rechazado:"Envío rechazado",
    aceptado:"Aceptado por Meta",entregado:"Entregado por WhatsApp",leído:"Leído en WhatsApp",fallido:"Falló la entrega",
    "sin contacto":"Falta asignar teléfono","esperando contacto":"Esperando un mensaje del destinatario",
    "renovar token":"Renueva el token de Meta",
    "sin chat":"Falta configurar el chat"})[m.estado] || m.estado
}
function indicadores(){
  const rs=datos.reportes, ts=datos.tareas
  const n=s=>rs.filter(r=>r.estado===s).length
  const indicadores=[
    ["list","Reportadas",rs.length," / "+ts.length,"azul",""],
    ["ok","Verificadas",n("verificada"),"","verde","verificada"],
    ["alert","Con diferencia",n("con_diferencia"),"","ambar","con_diferencia"],
    ["eye","No verificables",n("no_verificable_por_imagen"),"","gris","no_verificable_por_imagen"]
  ]
  $("indicadores").innerHTML=indicadores.map(([icon,label,num,extra,clase,filtro])=>
    '<button data-filtrar="'+filtro+'" class="kpi '+clase+'"><i>'+icono(icon)+'</i><div><span>'+label+'</span><strong>'+num+'<small>'+extra+'</small></strong></div></button>').join("")
  const a=datos.resumen[0]
  const frase=a?nombre(a.recinto)+" · "+a.tipo:(datos.reportes.length?"Sin diferencias registradas":"A la espera de reportes")
  const impacto=a && a.prioridad<99?"En riesgo · "+a.impacto:""
  $("prioridad").innerHTML='<a href="#resumen"><i>'+icono("pulse")+'</i><div><strong>'+h(frase)+'</strong> <span>'+h(impacto)+'</span></div><small>'+h(entrega(datos.supervisor))+'</small><b>Ver informe '+icono("right")+'</b></a>'
}
function ppc(){
  const i=datos.indicadores
  const medidor=(titulo,v,clase)=>'<div class="medidor"><span>'+titulo+'</span><strong>'+(v==null?"s/d":v+"%")+'</strong><i><b class="'+clase+'" style="width:'+(v||0)+'%"></b></i></div>'
  $("ppc").hidden=!i
  if(!i) return
  $("ppc").innerHTML='<div class="line"><h2>Plan semanal · Día '+dia+'</h2><small>PPC: tareas cumplidas sobre las programadas</small></div><div class="medidores">'+
    medidor("PPC declarado",i.ppc_declarado,"declarado")+medidor("PPC verificado (cámara 360°)",i.ppc_verificado,"verificado")+'</div>'
}
function detalle(){
  const vis=datos.pisos[piso]
  const punto=vis?.capturas.find(p=>capturaElegida?p.id===capturaElegida:p.recinto===seleccion)
  const r=datos.reportes.find(r=>r.recinto===seleccion)
  const t=datos.tareas.find(t=>t.recinto===seleccion)
  const titulo=seleccion?nombre(seleccion):"Piso "+piso
  $("sitio").innerHTML=h(titulo)+'<small>Día '+dia+(punto?" · Captura "+h(punto.id):"")+'</small>'
  $("origen").textContent=vis?.origen || ""
  if(vis?.sfm) $("origen").textContent+=" · Mediana "+vis.sfm.mediana_cm+" cm"
  mostrarPanorama(punto?.archivo,vis?.muestra?-19:r?.yaw||0,dia+":"+seleccion)
  const accion=r?'<button class="link" data-revisar="'+r.id+'">Revisar '+icono("right")+'</button>':t?'<button class="link" data-nota="'+h(t.id)+'">Reportar '+icono("mic")+'</button>':""
  const celda=(etiqueta,valor)=>'<div><small>'+h(etiqueta)+'</small><b>'+h(valor)+'</b></div>'
  const cruce=t?'<div class="cruce">'+celda("Meta del día",t.objetivo)+celda(r?.origen==="Ejemplo"?"Capataz (ejemplo)":"Capataz",r?.avance||"Sin reporte")+celda("Cámara 360°",r?.vista_texto||"Sin confirmar")+'</div>':""
  const cv=r?.cruce||t?.cruce
  const veredicto=cv?'<div class="veredicto v-'+h(cv.codigo)+'"><b>Veredicto · '+h(cv.etiqueta)+'</b><span>'+h(cv.lectura)+'</span></div>':""
  const texto=r?.motivo || (t?t.especificacion:"Recorre las capturas desde la planta.")
  $("detalle").innerHTML='<div class="line"><h2>'+h(t?.nombre||"Recorrido del inspector")+'</h2>'+(r?badge(r.estado):"")+accion+'</div>'+cruce+veredicto+
    '<p>'+(r?.version?'<strong>Revisión humana</strong> · ':r?.motor?'<strong>'+h(r.motor)+'</strong> · ':"")+h(texto)+'</p>'
}
function tabla(){
  const f=$("filtro").value
  const estado=t=>datos.reportes.find(r=>r.tarea===t.id)
  const filas=datos.tareas.filter(t=>!f||(estado(t)?.estado||"sin_reporte")===f)
  $("total").textContent=filas.length
  $("reportes").innerHTML=filas.length?'<table><thead><tr><th>Recinto y partida</th><th>Capataz</th><th>Meta del día</th><th>Declarado</th><th>Verificación</th><th>Veredicto</th><th></th></tr></thead><tbody>'+
    filas.map(t=>{
      const r=estado(t)
      return '<tr data-reporte="'+h(t.recinto)+'" class="'+(seleccion===t.recinto?"seleccionada":"")+'"><td><strong>'+h(t.lugar)+'</strong><small>'+h(t.nombre)+'</small></td><td><span class="person"><span class="initials">'+h(t.autor.split(" ").map(n=>n[0]).join(""))+'</span>'+h(t.autor)+'</span></td><td>'+h(t.objetivo)+'</td><td>'+h(r?.avance||"—")+(t.plan==="Meta pendiente"||t.bloqueada?'<small class="atraso">'+(t.bloqueada?"Bloqueo activo":h(t.plan))+'</small>':"")+'</td><td>'+(r?badge(r.estado):'<button class="link" data-nota="'+h(t.id)+'">'+icono("mic")+'Sin reporte</button><span class="soloEnsayo">Sin reporte</span>')+'</td><td>'+(t.cruce?'<span class="vtag v-'+h(t.cruce.codigo)+'">'+h(t.cruce.etiqueta)+'</span>':"")+'</td><td><button class="icon" aria-label="Abrir '+h(t.lugar)+'">'+icono("right")+'</button></td></tr>'
    }).join("")+'</tbody></table>':vacio("Sin tareas para este filtro.")
}
function resumen(){
  const m=datos.supervisor
  const prioridades=datos.resumen.map((a,i)=>
    '<article class="prior"><div class="line"><span class="numero">'+String(i+1).padStart(2,"0")+'</span><h3>'+h(nombre(a.recinto))+'</h3><span class="badge '+(a.orden<3?"con_diferencia":"pendiente")+'">'+h(a.tipo)+'</span></div>'+(a.cruce?'<p class="lectura"><span class="vtag v-'+h(a.cruce.codigo)+'">'+h(a.cruce.etiqueta)+'</span> '+h(a.cruce.lectura)+'</p>':"")+'<p>'+h(a.motivo)+'</p><div class="medida">'+h(a.medida||"Revisar la partida en terreno.")+'</div><div class="line"><small>'+h(a.impacto)+'</small><button class="link" data-ver="'+h(a.recinto)+'" data-dia="'+a.dia+'">Ver recinto '+icono("right")+'</button></div></article>').join("")
  $("otra").innerHTML='<div class="split"><article class="card"><div class="panelhead"><h2>Medidas por prioridad</h2><div class="actions"><a class="btn" target="_blank" rel="noopener" href="/informe?dia='+dia+'">'+icono("file")+'Informe oficial</a><span class="badge">'+datos.resumen.length+'</span></div></div>'+
    (prioridades||vacio(datos.reportes.length?"Sin desviaciones detectadas.":"Aún no hay reportes."))+'</article>'+
    '<article class="card"><div class="panelhead"><h2>Mensaje al supervisor</h2>'+icono("send")+'</div><section class="mensaje"><div class="line"><strong>'+h(entrega(m))+'</strong><small>'+(m?h(fecha(m.fecha)):"")+'</small></div>'+
    '<p>'+(m?h(m.texto):"El informe se genera automáticamente al recibir una declaración o un bloqueo.")+'</p></section>'+
    '<div class="sub">'+(datos.whatsapp?"WhatsApp confirma la entrega. Cada destinatario abre su ventana de 24 horas al escribir.":datos.telegram?"El estado refleja el último intento de entrega.":"Solo en este equipo. Los envíos externos están desactivados.")+'</div></article></div>'
}
function gantt(){
  if(datos.anterior){$("otra").innerHTML=vacio("Plan disponible tras reiniciar el servidor.");return}
  const dias=[1,2,3,4,5]
  const cab=dias.map(d=>'<th class="'+(dia===d?"hoy":"")+'">Día '+d+'</th>').join("")
  $("otra").innerHTML='<article class="card"><div class="panelhead"><h2>Programación de cuadrillas</h2><span class="muted">'+datos.semana.length+' tareas · 5 días</span></div><div class="tablewrap"><table class="gantt"><thead><tr><th>Recinto y partida</th><th>Capataz</th>'+cab+'<th>Meta</th></tr></thead><tbody>'+
    datos.semana.map(t=>{
      const dep=datos.semana.find(s=>s.id===t.depende)
      const r=datos.pago.find(r=>r.tarea===t.id)
      return '<tr><td><strong>'+h(t.lugar)+'</strong><small>'+h(t.nombre)+'</small>'+(dep?'<small>Depende de '+h(dep.nombre.toLowerCase())+' del día '+dep.dia+'</small>':"")+'</td><td>'+h(t.autor)+'</td>'+
        dias.map(d=>'<td class="'+(dia===d?"hoy":"")+'">'+(d===t.dia?'<button class="barra '+(r?r.estado:"")+'" data-ver="'+h(t.recinto)+'" data-dia="'+d+'" aria-label="Abrir '+h(t.lugar)+' día '+d+'" title="'+h(r?datos.estados[r.estado]:"Programada")+'">'+icono(r?signos[r.estado]:"calendar")+'</button>':"")+'</td>').join("")+
        '<td>'+h(t.objetivo)+'</td></tr>'
    }).join("")+'</tbody></table></div></article>'
}
function inspector(){
  const pisos=Object.entries(datos.pisos)
  dialogo("Recorrido del inspector",'<div class="stack"><p>El agente revisa los recorridos del día '+dia+' por piso y contrasta cada partida con la toma de su recinto.</p>'+
    (pisos.map(([p,v])=>'<div class="note"><strong>Piso '+h(p)+' · '+h(v.origen)+'</strong><small>'+v.capturas.length+' capturas · '+v.capturas.filter(c=>c.recinto).length+' de '+Object.keys(v.planta.recintos).length+' recintos con evidencia</small></div>').join("")||vacio("Todavía no hay capturas."))+
    (ensayo||datos.anterior?"":'<div class="notice"><strong>Recepción automática</strong><p>Guarda una carpeta por día y piso dentro de la siguiente ruta. Copia las imágenes primero y publica visita.json al final.</p><code>'+h(datos.entrada)+'</code></div><p class="muted">'+(datos.gemini?"Gemini analizará las vistas de las partidas planificadas.":"Configura Gemini para analizar las nuevas capturas.")+'</p>')+'</div>')
}
$("piso").innerHTML=[1,2,3,4,5].map(p=>opcion(p,"Piso "+p)).join("")
$("piso").onchange=()=>{
  piso=Number($("piso").value)
  const t=datos.tareas.find(t=>t.recinto.startsWith("P"+piso+"-"))
  elegir(t?.recinto||datos.pisos[piso]?.capturas.find(c=>c.recinto)?.recinto||"")
}
$("cobertura").onclick=$("inspector").onclick=()=>{if(datos) inspector()}
$("indicadores").onclick=e=>{
  const el=e.target.closest("[data-filtrar]")
  if(!el) return
  $("filtro").value=el.dataset.filtrar
  tabla()
  $("checklist").scrollIntoView({behavior:"smooth",block:"start"})
}
function bloqueos(){
  $("otra").innerHTML='<article class="card"><div class="panelhead"><h2>Bodega y jefatura</h2></div>'+
  (datos.bloqueos.map(b=>'<div class="row"><div><h3>'+h(b.recurso)+' · '+h(b.lugar)+'</h3><p>'+h(b.texto)+'</p><p>'+h(b.causa==="materiales"?"Bodega":"Jefe de obra")+' · Día '+b.dia+' · '+b.recordatorios+' recordatorios</p></div>'+
   (b.hasta?'<span class="badge verificada">Liberado · '+h(fecha(b.hasta))+'</span>':'<div class="actions"><button data-recordar="'+b.id+'">Recordar</button><button class="primary" data-liberar="'+b.id+'">'+(b.causa==="materiales"?"Confirmar recepción":"Confirmar solución")+'</button></div>')+'</div>').join("")||vacio("No hay bloqueos reportados hasta el día "+dia+"."))+'</article>'
}
function pago(){
  $("otra").innerHTML='<article class="card"><div class="panelhead"><div><h2>Avance por subcontrato</h2><p>Acumulado hasta el día '+dia+' · Para revisión de oficina técnica</p></div><div class="actions"><a class="btn" href="/api/estado-pago.csv?dia='+dia+'">'+icono("download")+'CSV</a><button data-accion="cierre">Preparar cierre</button></div></div>'+
  (datos.pago.length?'<div class="tablewrap"><table><thead><tr><th>Subcontrato</th><th>Partida</th><th>Declarado</th><th>Verificado</th><th>Diferencia o motivo</th><th>Evidencia</th></tr></thead><tbody>'+
  datos.pago.map(r=>'<tr><td>'+h(r.subcontrato)+'</td><td><strong>'+h(r.lugar)+'</strong><p>'+h(r.nombre)+'</p></td><td>'+h(r.avance)+'</td><td>'+h(r.verificado||"Por revisar")+'</td><td>'+badge(r.estado)+'<p>'+h(r.motivo)+'</p></td><td><button class="link" data-ver="'+h(r.recinto)+'" data-dia="'+r.dia+'">Día '+r.dia+' · '+h(r.evidencia||"Pendiente")+'</button></td></tr>').join("")+'</tbody></table></div>':vacio("Sin declaraciones registradas."))+'</article>'
}

function dialogo(titulo,cuerpo) {
  $("modalTitle").textContent=titulo
  $("contenido").innerHTML=cuerpo
  $("dialogo").showModal()
}
function mensajes(){
  dialogo("Mensajes de obra",'<div class="stack"><p class="muted">'+(datos.whatsapp?"Cola y entregas de WhatsApp":datos.telegram?"Cola y entregas de Telegram":"Bandeja local de ensayo · Envíos externos desactivados")+'</p>'+
    (datos.mensajes.map(m=>'<div class="note"><strong>'+h(rol(m.para))+'</strong><small>'+fecha(m.fecha)+' · '+h(entrega(m))+'</small><p>'+h(m.texto)+'</p></div>').join("") || vacio("Aún no hay mensajes."))+'</div>')
}
function revisar(id){
  const r=datos.reportes.find(f=>f.id===Number(id))
  const t=datos.tareas.find(t=>t.id===r.tarea)
  const historial=datos.historial.filter(x=>x.tarea===r.tarea)
  dialogo("Revisión · "+r.lugar,'<form id="revision"><div class="notice"><strong>'+h(r.autor)+'</strong><p>«'+h(r.texto)+'»</p><p>'+h(r.origen)+' · Día '+dia+'</p></div>'+
    '<div>'+badge(r.estado)+'<p style="margin-top:6px">'+h(r.motivo)+'</p><small>'+h(r.motor || "Pendiente de análisis")+' · '+h(r.evidencia||"Sin evidencia")+'</small></div>'+
    '<label>Responsable<select id="rol"><option value="oficina">Oficina técnica</option><option value="jefe">Jefe de obra</option></select></label>'+
    '<label>Resultado de la revisión<select id="decision">'+Object.entries(datos.estados).filter(([k])=>k!=="pendiente").map(([k,v])=>opcion(k,v)).join("")+'</select></label>'+
    '<label>Observación en terreno (opcional)<select id="observado">'+opcion("","Sin dato adicional")+Object.entries(t.estados).map(([k,v])=>opcion(k,v)).join("")+'</select></label>'+
    '<label>Motivo<textarea id="motivo" placeholder="Explica qué revisaste y dónde" required minlength="3" maxlength="500"></textarea></label>'+
    '<details><summary>Historial de la tarea</summary>'+historial.map(x=>'<div class="note">'+h(x.texto)+'<small>'+fecha(x.fecha)+' · '+h(x.origen)+'</small></div>').join("")+
    r.revisiones.map(x=>'<div class="note">'+h(datos.estados[x.estado])+' · '+h(x.motivo)+'<small>'+h(rol(x.rol))+' · '+fecha(x.fecha)+'</small></div>').join("")+'</details>'+
    '<p class="formError"></p><div class="actions"><button class="primary">Guardar revisión</button></div></form>')
  $("decision").value=r.estado==="pendiente"?"no_verificable_por_imagen":r.estado
  $("revision").onsubmit=e=>enviar(e,async()=>{
    await api("reportes/"+id+"/revision",{rol:$("rol").value,estado:$("decision").value,
      motivo:$("motivo").value,observado:$("observado").value||null,version:r.version})
    return "Revisión registrada"
  })
}

async function ofrecerDictado() {
  const Motor = window.SpeechRecognition || window.webkitSpeechRecognition
  if (!Motor?.available || !("processLocally" in Motor.prototype)) return
  const boton = $("dictar")
  for (const idioma of ["es-CL","es-ES","es-MX","es-US"]) {
    let disponible
    try {
      disponible = await Motor.available({langs:[idioma],processLocally:true})
    } catch {
      continue
    }
    if (!boton.isConnected) return
    if (disponible!=="available") continue
    boton.hidden = false
    boton.onclick = () => {
      if(dictando) return dictando.stop()
      const motor = new Motor()
      motor.processLocally = true
      motor.lang = idioma
      motor.onresult = e => {
        if(boton.isConnected) $("texto").value=e.results[0][0].transcript
      }
      motor.onerror = () => {
        if(boton.isConnected) $("nota").querySelector(".formError").textContent="No se pudo reconocer la nota. Intenta dictarla otra vez."
      }
      motor.onend = () => {
        if(dictando===motor) dictando=null
        boton.textContent="Dictar en el equipo"
      }
      dictando=motor
      boton.textContent="Detener dictado"
      motor.start()
    }
    return
  }
}

async function audioCompatible(blob) {
  if(!blob.type.includes("webm") && !blob.type.includes("mp4")) return blob
  const ctx = new AudioContext()
  try {
    const buffer=await ctx.decodeAudioData(await blob.arrayBuffer())
    const offline=new OfflineAudioContext(1,Math.ceil(buffer.duration*16000),16000)
    const source=offline.createBufferSource()
    source.buffer=buffer
    source.connect(offline.destination)
    source.start()
    const pcm=(await offline.startRendering()).getChannelData(0)
    const bytes=new DataView(new ArrayBuffer(44+pcm.length*2))
    function nombre(pos,texto) {
      for(let i=0;i<texto.length;i++) bytes.setUint8(pos+i,texto.charCodeAt(i))
    }
    nombre(0,"RIFF")
    bytes.setUint32(4,36+pcm.length*2,true)
    nombre(8,"WAVEfmt ")
    bytes.setUint32(16,16,true)
    bytes.setUint16(20,1,true)
    bytes.setUint16(22,1,true)
    bytes.setUint32(24,16000,true)
    bytes.setUint32(28,32000,true)
    bytes.setUint16(32,2,true)
    bytes.setUint16(34,16,true)
    nombre(36,"data")
    bytes.setUint32(40,pcm.length*2,true)
    pcm.forEach((s,i)=>bytes.setInt16(44+i*2,32767*Math.max(-1,Math.min(s,1)),true))
    return new Blob([bytes.buffer],{type:"audio/wav"})
  } finally {
    await ctx.close()
  }
}
async function enviar(evento,accion) {
  evento.preventDefault()
  const formulario=evento.target
  const boton=evento.submitter
  if(boton) boton.disabled=true
  try {
    const msj=await accion()
    if(formulario.isConnected) $("dialogo").close()
    await actualizar(true)
    aviso(msj)
  } catch(error) {
    formulario.querySelector(".formError").textContent=error.message
  } finally {
    if(boton) boton.disabled=false
    if(boton?.id==="enviar") boton.innerHTML=icono("send")+"Enviar reporte"
  }
}
function nuevaNota(tareaId) {
  const ejemplos=dia===2 && datos.modo==="demo"
  const admiteAudio=datos.gemini||datos.whisper
  const tarea=datos.tareas.find(t=>t.id===tareaId)||datos.tareas.find(t=>t.recinto===seleccion)||datos.tareas[0]
  if(!tarea) return aviso("No hay tareas programadas para este día.")
  const cuadrillas=[...new Set(datos.tareas.map(t=>t.capataz))]
  dialogo("Reporte de cuadrilla · Día "+dia,'<form id="nota"><label>Capataz<select id="capataz">'+cuadrillas.map(id=>opcion(id,rol(id))).join("")+'</select></label>'+
    '<div id="asignadas"></div>'+
    (admiteAudio?'<div class="voz"><button type="button" id="grabar">'+icono("mic")+'Grabar nota de voz</button><p class="muted">Indica el recinto, qué hiciste y qué faltó.</p><label class="adjuntar">Adjuntar un audio<input id="archivo" type="file" accept="audio/*"></label><audio id="player" controls hidden></audio><button id="borrarAudio" class="link" type="button" hidden>Quitar audio</button></div>':'<p class="muted">Activa Gemini o Whisper para grabar un audio.</p>')+
    '<details id="manual" '+(admiteAudio?"":"open")+'><summary>Escribir el reporte de una tarea</summary><div class="stack"><label>Tarea<select id="tarea"></select></label>'+
    '<button type="button" hidden id="dictar">Dictar en el equipo</button><label>Nota del capataz<textarea id="texto" maxlength="2500" placeholder="Cuenta qué terminaste o qué te faltó"></textarea></label>'+
    (ejemplos?'<div class="actions"><button type="button" id="ejemplo">Ejemplo de avance</button><button type="button" id="faltante">Faltó yeso cartón</button></div>':"")+'</div></details>'+
    '<p class="formError" role="alert"></p><div class="actions"><button class="primary" id="enviar">'+icono("send")+'Enviar reporte</button></div></form>')
  ofrecerDictado()
  $("capataz").value=tarea.capataz
  const actual=()=>datos.tareas.find(t=>t.id===$("tarea").value)
  function listar(){
    const asignadas=datos.tareas.filter(t=>t.capataz===$("capataz").value)
    $("tarea").innerHTML=asignadas.map(t=>opcion(t.id,t.lugar+" · "+t.nombre)).join("")
    $("asignadas").innerHTML='<h3>Checklist de hoy</h3>'+asignadas.map(t=>
      '<div class="asignada">'+icono(t.plan==="Sin reporte"?"clock":"ok")+'<div><strong>'+h(t.lugar)+' · '+h(t.nombre)+'</strong><small>'+h(t.especificacion)+'</small><small>'+h(t.plan)+'</small></div></div>').join("")+
      (datos.gemini&&!datos.whisper && asignadas.length>1?'<p class="muted">Puedes cubrir varias tareas en la misma nota.</p>':"")
  }
  $("capataz").onchange=()=>{listar();$("texto").value=""}
  listar()
  $("tarea").value=tarea.id
  if(ejemplos){
    $("ejemplo").onclick=()=>{$("texto").value=({
      "T-302-01":"Terminamos los tabiques del 302.",
      "T-301-01":"Terminamos los tabiques del 301.",
      "T-301-P2":"Segunda mano lista en el 301.",
      "T-301-A":"Artefactos instalados en el 301."
    })[actual().id]}
    $("faltante").onclick=()=>{
      $("capataz").value="CAP-02"
      listar()
      $("texto").value="Nos faltó yeso cartón para los tabiques del 302."
    }
  }
  let audio
  if(admiteAudio){
    const reproducir=blob=>{
      audio=blob
      URL.revokeObjectURL($("player").src)
      $("player").hidden=!blob
      $("borrarAudio").hidden=!blob
      $("capataz").disabled=!!blob
      $("manual").hidden=!!blob
      if(blob) $("texto").value=""
      if(blob) $("player").src=URL.createObjectURL(blob)
    }
    $("borrarAudio").onclick=()=>{
      $("archivo").value=""
      reproducir(null)
    }
    $("archivo").onchange=e=>reproducir(e.target.files[0])
    $("grabar").onclick=async()=>{
      if(grabando){
        grabando.stop()
        return
      }
      let stream
      try {
        stream=await navigator.mediaDevices.getUserMedia({audio:true})
        if(!$("dialogo").open||!$("grabar")){
          stream.getTracks().forEach(t=>t.stop())
          return
        }
        const recorder=new MediaRecorder(stream)
        const trozos=[]
        grabando=recorder
        recorder.ondataavailable=e=>trozos.push(e.data)
        recorder.onstop=()=>{
          stream.getTracks().forEach(t=>t.stop())
          if(grabando!==recorder) return
          grabando=null
          $("grabar").classList.remove("grabando")
          $("archivo").disabled=false
          $("grabar").textContent="Volver a grabar"
          $("enviar").disabled=false
          $("archivo").value=""
          reproducir(new Blob(trozos,{type:recorder.mimeType}))
        }
        recorder.start()
        $("grabar").classList.add("grabando")
        $("capataz").disabled=true
        $("archivo").disabled=true
        $("borrarAudio").hidden=true
        $("grabar").textContent="Detener grabación"
        $("enviar").disabled=true
        setTimeout(()=>{if(recorder.state==="recording")recorder.stop()},90000)
      } catch {
        stream?.getTracks().forEach(t=>t.stop())
        $("nota").querySelector(".formError").textContent="No se pudo abrir el micrófono. Prueba adjuntando un audio."
      }
    }
  }
  const evento=crypto.randomUUID()
  $("nota").onsubmit=e=>enviar(e,async()=>{
    if(grabando) throw Error("Detén la grabación antes de enviar.")
    const t=actual()
    const texto=$("texto").value.trim()
    if(!texto&&!audio) throw Error("Escribe o graba una nota.")
    if(texto&&audio) throw Error("Elige solo una entrada, audio o texto.")
    if(audio?.size>12*1024*1024) throw Error("La nota supera los 12MB.")
    if(audio) $("enviar").textContent="Procesando nota…"
    const res=audio? await api("voz?dia="+dia+"&capataz="+t.capataz+"&evento="+evento,await audioCompatible(audio),true):
      await api("reportes",{dia,capataz:t.capataz,tarea_id:t.id,evento,texto})
    const bloqueo=res.items?.find(i=>i.bloqueo) || (res.bloqueo?res:null)
    seleccion=(bloqueo||res).recinto
    piso=Number(seleccion[1])
    capturaElegida=null
    location.hash=bloqueo?"bodega":"avance"
    $("filtro").value=""
    if(res.items?.length>1) return res.items.length+" tareas registradas. Informe actualizado."
    return res.bloqueo?"Bloqueo registrado · "+res.bloqueo.recurso:"Reporte registrado · "+datos.estados[res.reporte.estado]
  })
}
$("dialogo").onclose=()=>{
  if(dictando) dictando.abort()
  if(grabando){
    if(grabando.state==="recording") grabando.stop()
    grabando=null
  }
  if($("player")) URL.revokeObjectURL($("player").src)
  $("contenido").replaceChildren()
}
$("cerrar").onclick=()=>$("dialogo").close()
$("mensajes").onclick=()=>{if(datos) mensajes()}
async function siguientePaso(){
  paso=(paso+1)%ensayo.pasos.length
  dia=2
  seleccion="P3-302-DOR"
  piso=3
  capturaElegida=null
  $("filtro").value=""
  const destino=ensayo.pasos[paso].tab
  history.replaceState(null,"","#"+destino)
  await actualizar(true)
  window.scrollTo(0,0)
}
$("nuevo").onclick=()=>{if(datos) ensayo?siguientePaso():nuevaNota()}
$("ruta").onchange=mapa
$("filtro").onchange=tabla
$("dia").innerHTML=[1,2,3,4,5].map(d=>opcion(d,"Día "+d)).join("")
$("dia").onchange=async()=>{
  dia=Number($("dia").value)
  capturaElegida=null
  $("filtro").value=""
  await actualizar(true)
  if(datos && !datos.tareas.some(t=>t.recinto===seleccion) && datos.tareas.length) elegir((datos.tareas.find(t=>t.recinto.startsWith("P"+piso+"-"))||datos.tareas[0]).recinto)
}
$("mapa").onkeydown=e=>{
  if((e.key==="Enter"||e.key===" ") && e.target.dataset.room) {
    e.preventDefault()
    elegir(e.target.dataset.room)
  }
}
document.addEventListener("click",async e=>{
  const el=e.target.closest("button,[data-reporte],[data-room],[data-nodo]")
  if(!el||!datos) return
  const a=el.dataset
  if(ensayo&&(a.nota||a.revisar||a.recordar||a.liberar||a.accion)) return
  if(a.nota) return nuevaNota(a.nota)
  const fila=el.closest("[data-reporte]")
  if(fila){
    elegir(fila.dataset.reporte)
    if(innerWidth<721) $("visor").scrollIntoView({behavior:"smooth"})
    return
  }
  if(a.room) return elegir(a.room)
  if(a.nodo){
    const p=datos.pisos[piso].capturas.find(c=>c.id===a.nodo)
    return elegir(p.recinto || "",p.id)
  }
  if(a.revisar) return revisar(a.revisar)
  if(a.ver){
    dia=Number(a.dia)
    seleccion=a.ver
    piso=Number(seleccion[1])
    capturaElegida=null
    location.hash="avance"
    await actualizar(true)
    return
  }
  if(!(a.recordar||a.liberar||a.accion)) return
  el.disabled=true
  try{
    if(a.recordar) {
      await api("bloqueos/"+a.recordar+"/recordar",{})
      aviso("Recordatorio preparado")
    } else if(a.liberar) {
      const b=datos.bloqueos.find(b=>b.id==a.liberar)
      await api("bloqueos/"+b.id+"/liberar?rol="+(b.causa==="materiales"?"bodega":"jefe"),{})
      aviso("Bloqueo liberado. El avance se verifica por separado.")
    } else {
      await api("jornada/"+a.accion+"?dia="+dia,{})
      await actualizar(true)
      mensajes()
    }
    await actualizar(true)
  } catch(error) {aviso(error.message)}
  finally {el.disabled=false}
})
window.addEventListener("hashchange",()=>{render();window.scrollTo(0,0)})
actualizar()
if(!ensayo) setInterval(()=>{if(!document.hidden && !$("dialogo").open)actualizar()},3000)
