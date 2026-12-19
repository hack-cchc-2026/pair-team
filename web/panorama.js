// Proyección equirectangular a vista rectilínea. Al arrastrar se reduce temporalmente la resolución.
function crearVisor(canvas) {
  const contexto = canvas.getContext("2d")
  const aviso = document.getElementById("empty")
  const visor = document.getElementById("visor")
  let imagen, fuente, referencia, ancho, alto, yaw, pitch, fov, inicial
  let arrastre, pendiente, nitidez
  const rad = Math.PI/180
  const limitar = (x,min,max) => Math.max(min, Math.min(x,max))

  function dibujar(movimiento) {
    if (!fuente) return
    const escala = Math.min(movimiento ? .58 : devicePixelRatio, (movimiento ? 540 : 1440)/canvas.clientWidth)
    const w = Math.max(1, Math.round(canvas.clientWidth*escala))
    const h = Math.max(1, Math.round(canvas.clientHeight*escala))
    canvas.width = w
    canvas.height = h
    const salida = contexto.createImageData(w,h)
    const pix = new Uint32Array(salida.data.buffer)
    const cos = Math.cos(pitch*rad)
    const sen = Math.sin(pitch*rad)
    const d = w/(2*Math.tan(fov*rad/2))
    const origen = (yaw/360+.5)*ancho
    for(let fila=0; fila<h; fila++) {
      const y = h/2-fila
      const z = d*cos-y*sen
      const v = y*cos+d*sen
      for(let col=0; col<w; col++) {
        const x = col-w/2
        const u = Math.floor(origen+Math.atan2(x,z)*ancho/(2*Math.PI))
        const lat = Math.atan2(v,Math.sqrt(x*x+z*z))
        const j = limitar(Math.floor((.5-lat/Math.PI)*alto),0,alto-1)
        pix[fila*w+col] = fuente[j*ancho+((u%ancho)+ancho)%ancho]
      }
    }
    contexto.putImageData(salida,0,0)
  }

  function actualizar() {
    clearTimeout(nitidez)
    if (!pendiente) pendiente = requestAnimationFrame(() => {
      pendiente = null
      dibujar(true)
    })
    nitidez = setTimeout(() => dibujar(false),140)
  }
  function reset() {
    yaw = inicial
    pitch = inicial===360 ? -75 : -12
    fov = 103
    actualizar()
  }
  function posicion(dx,dy,zoom=0) {
    yaw += dx
    pitch = limitar(pitch+dy,-85,85)
    fov = limitar(fov+zoom,32,120)
    actualizar()
  }
  canvas.onpointerdown = e => {
    arrastre = [e.clientX,e.clientY]
    canvas.setPointerCapture(e.pointerId)
  }
  canvas.onpointermove = e => {
    if(!arrastre) return
    posicion((arrastre[0]-e.clientX)*fov/canvas.clientWidth,(e.clientY-arrastre[1])*fov/canvas.clientWidth)
    arrastre = [e.clientX,e.clientY]
  }
  canvas.onlostpointercapture = () => { arrastre = null }
  canvas.onkeydown = e => {
    const delta = {ArrowLeft:[-10,0],ArrowRight:[10,0],ArrowUp:[0,10],ArrowDown:[0,-10]}
    if(delta[e.key]) {
      e.preventDefault()
      posicion(...delta[e.key])
    }
  }
  document.getElementById("alejar").onclick = () => posicion(0,0,10)
  document.getElementById("acercar").onclick = () => posicion(0,0,-10)
  document.getElementById("centrar").onclick = reset
  document.getElementById("ampliar").onclick = () => document.fullscreenElement
    ? document.exitFullscreen() : visor.requestFullscreen()
  new ResizeObserver(actualizar).observe(canvas)

  return (archivo,angulo=0,clave="") => {
    const id = [archivo,angulo,clave].join("/")
    if(referencia===id) return
    referencia = id
    fuente = undefined
    contexto.clearRect(0,0,canvas.width,canvas.height)
    aviso.hidden = Boolean(archivo)
    aviso.textContent = "Sin captura para este recinto y día"
    if(!archivo) return
    imagen = new Image()
    imagen.onload = () => {
      if(referencia!==id) return
      const temporal = document.createElement("canvas")
      ancho = temporal.width = Math.min(imagen.width,4096)
      alto = temporal.height = ancho/2
      const ctx = temporal.getContext("2d")
      ctx.drawImage(imagen,0,0,ancho,alto)
      fuente = new Uint32Array(ctx.getImageData(0,0,ancho,alto).data.buffer)
      inicial = angulo
      reset()
    }
    imagen.onerror = () => {
      if(referencia===id) aviso.hidden = false
    }
    imagen.src = window.ensayo ? window.ensayo.imagenes[archivo] : "/evidencia/"+archivo
  }
}
