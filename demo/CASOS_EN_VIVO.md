# Casos en vivo: la prueba en el escenario (ESPEC §22)

## Proyección oficial en Windows

Abre [el mapa con el teléfono a la derecha](http://127.0.0.1:8770/simulador) en el PC que proyecta. Si cambiaron el puerto, usa el de la vista. El mapa recibe los eventos del servidor local. El video del teléfono llega por separado a través de scrcpy.

1. Conecta el PC y los Android a la misma red privada con internet y comunicación entre equipos. Confirma que sigue funcionando el túnel tras cambiar de red. Mantén una sola instancia del webhook y del túnel.
2. Descarga y extrae [scrcpy para Windows](https://github.com/Genymobile/scrcpy/blob/master/doc/windows.md). Copia [ABRIR_WIFI.cmd](ABRIR_WIFI.cmd) junto a `adb.exe` y `scrcpy.exe`. Abre el archivo una vez por teléfono. En Android activa la depuración inalámbrica y vincula cada teléfono al PC de proyección. El puerto que aparece junto al código de seis cifras sirve para vincular. El de la pantalla principal sirve para conectar. Mantén las ventanas abiertas sin minimizar.
3. Para ensayar usa el servidor local en bandeja. Para WhatsApp real, con los servicios apagados, `en_vivo.bat` abre la proyección oficial. Si ya están funcionando, evita iniciarlos por duplicado. Al actualizar el código vuelve a cargar los procesos de vista y webhook. Conserva el túnel activo. Verifica los roles y Gemini en la configuración privada del PC.
4. Pulsa **P** y elige **Vincular ventana** para cada rol. Comparte solo la ventana de scrcpy correspondiente. Pulsa **Esc** al terminar. Activa No molestar y deja abierto el chat de la demo. Después de recargar la página hay que seleccionar nuevamente las ventanas.
5. En **Escenario** puedes pulsar **Ensayar** para reproducir el ejemplo local. Los puntos verdes indican ventanas vinculadas. Para la demo real comprueba que el mapa diga **En vivo** y verifica el ida y vuelta por WhatsApp. En **Configuración → Equipo y WhatsApp → Escenario** compara las cuatro últimas cifras de cada teléfono. La marca `.env` indica un número de `TELEFONOS_REALES`. Un teléfono autorizado desde la ficha tiene prioridad hasta que se quite el permiso o se reinicie la obra.
6. En una sola pestaña pulsa **O → Preparar historia**. Esta acción reinicia la obra de demostración. Después elige **Iniciar historia automática**. Puede enviar mensajes reales. Cuando llegue la pregunta de cierre, manda el audio y confirma la lectura si es correcta. El reloj simulado avanza tras registrarse el cierre y se detiene a las 19:05 para la decisión del jefe.

| Tecla | Acción |
|---|---|
| 1 / 2 / 3 | Fija Capataz, Bodega o Jefe antes de grabar. Vincular una pantalla no asigna el rol en WhatsApp. |
| A | Sigue los turnos del mapa entre las ventanas vinculadas. El agente recibe el audio después de enviarlo. |
| X | Oculta o muestra la imagen. La captura sigue activa. |
| P | Vincula o desconecta pantallas. Al terminar desconecta todas, cierra scrcpy y desactiva la depuración inalámbrica. |
| M / O | Alterna mapa y chats / abre el panel del operador. |

Para proyectar el mapa sin teléfono abre `/escenario`. La vista opcional `/web/celulares.html?meet=1` permite recortar una presentación de Meet. En ese modo las teclas numéricas solo cambian la etiqueta de la única fuente.

Todos los textos de respuesta de este documento son **reales**. Salen de una corrida con `IA_APAGADA=1` en una base preparada con `preparar_caso` (sonda de MOTOR-A, 19-12 16:25, repetida a las 17:10). Cada respuesta tardó menos de 0,5 s. Con el modelo encendido la nota de voz se transcribe en unos 3 s, pero la lectura sigue siendo la misma, porque ningún paso de estos casos llama al modelo.

**Códigos.** A capataces, bodega y subcontratos el agente no les escribe códigos («el cielo del pasillo del piso 4», no «… (TR-05)»). El jefe de terreno sí los ve, para cruzarlos con la lista y el paquete de cambios.

## Cómo se prepara

| Desde | Preparar | Pasar al momento siguiente |
|---|---|---|
| Proyección oficial o `/escenario` (tecla `O`) | «Preparar historia» o el caso | «Iniciar historia automática» para la historia o «Siguiente momento» para avanzar manualmente |
| La puerta de la vista | `demo.ejecutar("preparar_caso", {"caso": "historia"})` | `demo.ejecutar("avanzar_momento")` |
| Consola, con la misma base del servidor | `python -m agente.demo caso historia` | `python -m agente.demo momento` |

- **Preparar parte siempre de cero.** Reinicia la obra demo y corre el guion hasta la hora del caso. Repetirlo da lo mismo, así que se puede preparar de nuevo si algo sale mal. Tarda entre 1 y 2 s; el caso 2 tarda unos 8 s.
- **Para la consola en vivo**, usa las variables de `en_vivo.bat`: `CANCHA_EN_VIVO=1` y `OBRA_DB=.local\envivo.db`. Así trabajas sobre la misma base que ve la pantalla y se conservan los teléfonos reales.
- **Base vieja.** Si `envivo.db` viene de antes de R8, conviene abrirla una vez con escritura, por ejemplo con `en_vivo.bat reiniciar` o preparando el caso. Así recibe la tabla `cierre_borrador` y la columna `mensajes.causa_id`. La vista de solo lectura no falla sin ellas, pero no muestra el borrador.
- **Estado y ramas:**
  - `demo.ejecutar("estado_caso")` → `{caso, titulo, momento, ahora, personas, en_vivo, hitos, siguiente, decir}`.
  - `demo.ejecutar("ramas", {"mensaje_id": "MSG-…"})` → lo que salió por ese mensaje.

**Quién contesta qué**

| Persona | Quién contesta |
|---|---|
| Capataz de tabiquería (`PER-CAP-TAB`) | el presentador, desde su teléfono (`TELEFONOS_REALES`) |
| Bodega (`PER-BOD`) | segundo teléfono, si está vinculado. El guion solo contesta si queda sin vincular |
| Jefe de terreno (`PER-JT`) | tercer teléfono, recibe la lista y decide sobre la reserva |
| Capataz de cielos (`PER-CAP-CIE`) | en la historia, el guion hasta las 19:05; después, el operador desde el panel. Por eso el «Partimos» de las 07:00 no lo inventa el simulador |
| Oficina técnica, subcontratos y las otras cuadrillas | el mismo guion del ensayo, cada respuesta a su hora |

Para conservar los tres vínculos al preparar la historia, usa una sola línea en `.env.whatsapp` junto a `en_vivo.bat`. Reemplaza cada ejemplo por el número completo con código de país, solo dígitos.

```dotenv
TELEFONOS_REALES=PER-CAP-TAB:56900000001,PER-BOD:56900000002,PER-JT:56900000003
```

El simulador **no contesta** por una persona en vivo (ajuste `en_vivo:PER-…`), ni por una que tenga teléfono real.

---

## Caso estrella: «La historia completa» (unos 3 minutos)

> Un tabique que no se terminó hoy (dormitorio 302, faltó yeso cartón) haría perder mañana a la cuadrilla de cielos (T-017). El agente lo detecta solo. Le pregunta a bodega, le arma la lista al jefe de terreno, el jefe de terreno acepta la reserva (TR-05) y a las 07:00 la cuadrilla de cielos parte igual, con otra tarea.

Se prepara en `martes 16:58`. Cada «avanzar» va al momento siguiente: **17:00 → 18:30 → 19:05 → 07:00 (miércoles)**. Entre momentos corre solo lo que pasa en la obra: la revisión de las 18:00, las respuestas de bodega y los demás, la lista de las 18:15, el escalamiento de las 19:00 y el corte de las 19:30.

### Momento 1 · 17:00 · cierre de la jornada (teléfono del capataz de tabiquería)

**Lo que llega al teléfono** (lo provoca el reloj, `hito:17:00`):
> Hola, capataz de tabiquería. ¿Qué se hizo hoy? Me falta saber del tabique del dormitorio 301, el tabique del baño 302 y el tabique del dormitorio 302. Puedes contármelo en un mensaje o ir una por una con los botones.
> 1/3 · El tabique del dormitorio 301: ¿cómo quedó? [Terminada] [Avance parcial] [No se hizo]

**Qué decir (nota de voz o texto):**
> **«Terminamos el dormitorio 301 y el baño 302, el dormitorio 302 no por falta de yeso cartón.»**

Variantes probadas que dan la misma lectura:
- «Hoy terminamos el tabique del dormitorio 301 y el del baño 302. El del dormitorio 302 quedó pendiente porque no llegó el yeso cartón.»
- «Quedaron listos el dormitorio 301 y el baño 302; el dormitorio 302 no se hizo por falta de yeso cartón.»
- «Terminamos el tabique del dormitorio 301 y el del baño 302; el del dormitorio 302 no, faltó yeso cartón.»
- «Terminamos el 301 y el baño del 302. El dormitorio 302 no lo terminamos porque faltó yeso cartón.»
- «Jefe, buenas tardes. Le cuento: el 301 quedó listo, el baño del 302 también, y la pieza del 302 no, faltó yeso cartón.»

**Qué responde** (1 mensaje, al mismo capataz):
> Entendí: el tabique del dormitorio 301, terminado; el tabique del baño 302, terminado; el tabique del dormitorio 302, no se hizo (causa: material). ¿Correcto? [Sí, correcto] [Corregir]

- **Todavía no se anota nada.** Queda como borrador (`cierre_borrador`, «Por confirmar» en la vista). No entra al registro Last Planner ni al PPC.

**Qué decir:** botón **«Sí, correcto»**, o escribir «Sí, correcto».

**Qué responde.** Con el «Sí», en `/escenario` **llega a 3 destinos: bodega (en cola, sale 18:12), registro Last Planner y tablero de tareas; al capataz le contesta en su chat.** Son 2 mensajes:
1. Al capataz, un solo mensaje:
   > Anoté que el tabique del dormitorio 302 no partió por falta de plancha de yeso cartón. Bodega tiene 0 y hay un pedido confirmado de 120 para mañana miércoles. Aviso a bodega y te cuento cuando llegue. A las 19:30 te confirmo si mañana parte lo tuyo.
2. A bodega. La pregunta espera su turno, porque bodega tiene otra pregunta abierta, y sale a las 18:12. Sigue ligada a este «Sí»:
   > El capataz de tabiquería no pudo partir el tabique del dormitorio 302 porque falta plancha de yeso cartón (stock 0). Tengo registrado el pedido PED-01, 120 planchas confirmado para mañana miércoles. ¿Se mantiene? [Sí, se mantiene] [No] [No sé]

Si todo quedó terminado y no hay ningún «no», el acuse es «Gracias, queda registrado. A las 19:30 te confirmo si mañana parte lo tuyo.».

**Qué cambia en la base con el «Sí»** (para el pulpo):
- **Registro Last Planner del martes:** el dormitorio 301 y el baño 302 quedan cumplidos; el dormitorio 302 (T-010) queda no cumplido, con causa material.
- **Tareas:** el dormitorio 301 (T-008) y el baño 302 (T-009) pasan a **cumplida** (el tablero lo dice así desde el «Sí»); T-010 queda bloqueada. Si después el capataz corrige, la tarea corregida vuelve a «en ejecución» hasta que confirme de nuevo.
- **Restricción de material:** la de la plancha de yeso cartón, en seguimiento con bodega.

**En `/escenario`, este paso dice «llega a 3 destinos».** La cuenta la hace la pantalla (`web/js/escenario.js`), no `demo.HISTORIA`:
- suma las personas distintas que reciben algo, sin contar a quien escribió: aquí solo bodega;
- y los tipos de registro que cambian: el registro Last Planner y las tareas.

La respuesta al mismo capataz no cuenta como destino. Por eso se ven **2 mensajes** (capataz y bodega) y **3 destinos** (bodega, registro y tareas). Verificado a las 17:52 en una base de la historia.

### Momento 2 · 18:30 · la revisión de la tarde (nadie habla: se muestra lo que hizo el agente)

Lo que salió entre 17:00 y 18:30, ligado a su causa:
- **18:00, la revisión** (`hito:18:00`). El cielo del dormitorio 302 (T-017) queda bloqueado porque su tarea previa no se terminó. Al capataz de cielos le llega:
  > Mañana miércoles no puede partir el cielo del dormitorio 302: su tarea previa sigue bloqueada. Para que la cuadrilla no pierda el día, de reserva tienes el cielo del pasillo del piso 4. A las 19:30 te confirmo si parte y ahí decides con un botón.
- **18:00, otras preguntas de la revisión.** Van a subcontrato, oficina técnica, cerámica, bodega (pasta muro) y al jefe de terreno (andamio del jueves).
- **18:12 y 18:13, bodega.** Bodega recibe la pregunta del yeso cartón y contesta «Sí, se mantiene» (lo contesta el guion). El agente responde:
  > Gracias, bodeguero: anotado que se mantiene el pedido PED-01 (120 planchas de plancha de yeso cartón para mañana miércoles). Cuando llegue, avísame y lo cuento.
- **18:15, la lista al jefe de terreno** (`hito:18:15`). Es la lista corta ordenada por impacto. El punto 3 es nuestro:
  > 3. Mañana miércoles: el cielo del dormitorio 302 (T-017): su tarea previa no está lista. Vence hoy 19:30 · reserva TR-05.
- **18:30.** Recordatorio a quien no ha respondido.

### Momento 3 · 19:05 · el jefe de terreno decide (segundo teléfono)

Antes, a las 19:00, el agente le escaló al jefe de terreno lo que nadie respondió: el protocolo del dormitorio 401 y la cuadrilla de tabiquería sin reserva de media jornada. Desde este momento, el capataz de cielos pasa a estar «en vivo»: lo contesta el operador.

**Qué decir:**
> **«¿Qué no parte mañana?»** (variante probada: «qué tareas no parten mañana»)

**Qué responde:**
> Mañana miércoles no parten 2 de 14: el cielo del dormitorio 302 (T-017): su tarea previa no está lista, reserva TR-05 propuesta; la primera mano del estar 302 (T-020): su tarea previa no está lista, reserva T-035 propuesta. Además, sigue abierta 1: el tabique del dormitorio 401 (T-023): en riesgo, el protocolo sigue pendiente. Lo demás parte. Para después: jueves, la primera mano del dormitorio 301: falta material y no hay pedido a tiempo (T-030); viernes, la primera mano del baño 302: falta material y no hay pedido a tiempo (T-036); jueves, el cielo del dormitorio 401 sin equipo (T-029); y 1 más en la Lista corta.

Si alguien pregunta **«¿Por qué no parte el cielo del dormitorio 302?»**, el agente responde:
> El cielo del dormitorio 302 (T-017) no parte: depende del tabique del dormitorio 302 (T-010), que está bloqueada. Responsable: capataz de cielos. Plazo para resolverlo: hoy 19:30. Lo calcula la regla de la receta, no el modelo; levantarlo lo decide una persona.

El responsable es el capataz de cielos porque a él se le avisa y se le ofrece la reserva (§15.3). El capataz de tabiquería no puede destrabar algo que frena la falta de material.

**Qué decir:**
> **«Acepta la reserva del cielo del dormitorio 302»**

Variantes probadas:
- «Acepta la reserva del cielo del 302»
- «acepta la reserva del cielo del dormitorio 302 por favor»

**Qué responde.** Con esa orden, en `/escenario` **llega a 3 destinos: capataz de cielos, cambio al programa y tablero; al jefe de terreno le contesta en su chat.** Son 2 mensajes:
1. Al capataz de cielos:
   > El jefe de terreno aceptó la reserva para el cielo del dormitorio 302: mañana miércoles la cuadrilla hace el cielo del pasillo del piso 4; a las 07:00 te mando el plan del día.
2. Al jefe de terreno:
   > Listo: anotado y avisado al capataz de cielos. Mañana miércoles la cuadrilla hace el cielo del pasillo del piso 4 (TR-05).

**Dónde queda:**
- La reserva queda `CP-0001 · TR-05 · aceptado` en «Cambios al programa» (CSV y XML de MS Project), en el plan de mañana y en el registro de la semana.
- El agente no escribe en MS Project: el paquete lo carga oficina técnica.

**Si el jurado pregunta «¿y si prefiero moverla?»** (opcional, no hace falta para la historia):
- Decir: **«Mueve el cielo del dormitorio 302 al jueves»**.
- El agente propone «Propuse mover el cielo del dormitorio 302 (T-017) al jueves 17 (ojo: …). ¿Lo apruebas? …», con los botones [Aprobar el cambio] [No, déjalo].
- Con **«Aprobar el cambio»**, queda el cambio de reprogramación aceptado y el capataz de cielos recibe el aviso.
- Antes de decirlo, el jefe de terreno no debe tener otra pregunta con botones abierta (ver «Frases que hoy no conviene usar»).

### Momento 4 · 07:00 del miércoles · el plan del día (capataz de cielos)

Primero, a las 19:30 del martes, va el corte al capataz de cielos:
> Mañana miércoles: parten el cielo del dormitorio 301 y el cielo del baño 302. No parte el cielo del dormitorio 302 (su tarea previa no está lista). En lugar del cielo del dormitorio 302 va tu reserva aceptada: el cielo del pasillo del piso 4.

A las 07:00 (`hito:07:00`):
> Hola, capataz de cielos. Plan de hoy miércoles: parten el cielo del dormitorio 301 y el cielo del baño 302. No parte el cielo del dormitorio 302 (su tarea previa no está lista). En lugar del cielo del dormitorio 302 va tu reserva aceptada: el cielo del pasillo del piso 4. ¿Parte la cuadrilla? [Partimos] [Tenemos un problema]

**Qué decir** (el operador, desde el panel): **«Partimos»**.

**Qué responde:**
> Bien. A las 17:00 te pregunto cómo quedó.

Cierre de la historia: la cuadrilla no perdió el día. Lo que se decidió está en el registro de la semana y en el paquete para el programa.

### Si el jurado pregunta «¿y si el capataz se equivocó?» (§21.2, en el momento 1 después del «Sí»)

**Qué decir:**
> **«me equivoqué, el tabique del baño 302 quedó a la mitad»**

**Qué responde** (el baño 302 vuelve a «en ejecución» y se pregunta la causa, porque debía terminar hoy):
> Dejé sin efecto lo que había anotado del tabique del baño 302. El tabique del baño 302 quedó a la mitad. ¿Por qué no se terminó hoy? Toca una causa o escríbemela (material, tarea previa, cuadrilla, equipo, subcontrato, protocolo, clima u otra). [Material] [Tarea previa] [Otra causa]

**Qué decir:** botón **«Material»** (o escribir la causa, por ejemplo «faltó yeso cartón»). Si la frase ya trae la causa («me equivoqué, el baño 302 quedó a la mitad porque faltó yeso cartón»), no se pregunta.

**Qué responde:**
> Entendí: el tabique del dormitorio 301, terminado; el tabique del baño 302, avance parcial al 50 % (causa: material); el tabique del dormitorio 302, no se hizo (causa: material). ¿Correcto?

Con «Sí, correcto» (contesta «Gracias, queda registrado. A las 19:30 te confirmo si mañana parte lo tuyo.»):
- el registro del baño 302 pasa a no cumplido con causa **material**, dada por el capataz en su cierre (nunca «sin cierre»), y el PPC del martes baja;
- el baño 302 queda «en ejecución» (no cumplida); un avance parcial no abre restricción ni avisa a bodega: la tarea sí partió;
- si la revisión ya había pasado, la tarea que había quedado liberada detrás (el cielo del baño 302, T-016) vuelve a bloquearse;
- el corte de las 19:30 ya no le dice al capataz de cielos que parte.

Solo se reabre el recinto nombrado.

---

## Caso 1 · cierre por audio (17:00), solo

- **Preparar:** `preparar_caso("1")` deja martes 17:00, con la pregunta del cierre abierta en el teléfono del capataz de tabiquería.
- **Qué decir, qué responde y ramas:** igual que el momento 1 de la historia. Usa la frase principal o cualquier variante de arriba, y después «Sí, correcto».
- **Para mostrar el borrador:** antes del «Sí», la vista «Cierre del día» muestra las 3 tareas como «Por confirmar». Después del «Sí» quedan registradas y el PPC del martes cambia.

## Caso 2 · el jefe de terreno decide (19:05)

- **Preparar:** `preparar_caso("2")` deja martes 19:05.
  - El cierre de tabiquería ya está contado y confirmado.
  - Ya corrieron la revisión, la lista de las 18:15 y el escalamiento de las 19:00.
- **Qué decir y qué responde:** igual que el momento 3 de la historia: «¿Qué no parte mañana?», después «Acepta la reserva del cielo del dormitorio 302», y si se quiere, «Mueve el cielo del dormitorio 302 al jueves» → «Aprobar el cambio».
- **Pregunta del jurado «¿por qué no parte?»:** «¿Por qué no parte el cielo del dormitorio 302?» →
  > El cielo del dormitorio 302 depende de los tabiques que el capataz de tabiquería declaró terminados a las 12:40. En la imagen de las 17:15 se ve solo estructura y el capataz de tabiquería confirmó «quedó en estructura». La regla que lo bloquea está en el código, no la decidió el modelo. Levantarlo lo decides tú.

  En el caso 2, el capataz de tabiquería no está en vivo: su reporte de las 12:40 y la imagen corren en el guion. En la historia la respuesta cambia, porque el reporte lo dio el presentador a las 17:00.

## Caso 3 · respaldo: las cinco preguntas (por voz o texto, a cualquier hora)

- **Preparar:** `preparar_caso("3")` deja martes 17:00, con el capataz de tabiquería y el jefe de terreno en vivo.
- Las respuestas son las oficiales de ESPEC §20:

| Qué decir (jefe de terreno) | Respuesta, inicio |
|---|---|
| «¿Quién es tu dueño?» | «Soy el agente del jefe de terreno: mi dueño es el jefe de terreno. Todo lo diario le llega a él, y él decide lo que cambia el compromiso…» |
| «¿Cuándo me vas a escribir?» / «¿Me vas a escribir de noche?» | «Actúo la tarde anterior, de 17:00 a 19:30, y a las 07:00. Nunca de noche. Por reloj, plazos y eventos: 17:00 cierre de jornada, 18:00 revisión… El modelo nunca decide cuándo escribir: lo decide una regla.» |
| «¿Hasta dónde llegas sola?» | «Pregunto, insisto, escalo y propongo. No cambio el programa. Sola: reviso las 6 variables de cada tarea de mañana… No sola: no reprogramo, no compro y no escribo en el ERP ni en MS Project…» |
| «¿Cómo se corrige si te equivocas?» | «Confirmo antes de anotar, y cada cambio queda con quién, cuándo y por qué. Ante una diferencia, primero pregunto (derecho a réplica)…» |
| «¿Qué necesitas para funcionar en una empresa?» | «Necesito WhatsApp y una carga semanal del programa y la bodega. Sin TI para partir…» |
| «¿Metes mano en el ERP o en MS Project?» | «No escribo en el ERP ni en MS Project: el programa oficial tiene dueño y lo firma planificación. Lo que una persona aprueba… queda en cuatro lugares…» |
| «¿Cuál es el PPC?» | «PPC de la semana hasta ahora: 5 de 6 compromisos cumplidos (83 %)…» |
| Capataz: «¿Qué hago mañana?» | «Mañana miércoles tienes: el tabique del dormitorio 401 y el tabique del estar 401. A las 18:00 reviso que estén listas y a las 19:30 te confirmo qué parte.» |

---

## Frases que hoy no conviene usar (probadas a las 16:25; avisado a sus dueños)

| Frase | Qué pasa hoy | Usar en su lugar |
|---|---|---|
| «¿Qué queda fuera mañana?» | «No entendí bien esa pregunta de la obra…» | «¿Qué no parte mañana?» |
| «¿Cada cuánto lees la base de datos?» | contesta el horario de mensajes, no la carga semanal (§19) | «¿Qué necesitas para funcionar en una empresa?» |
| «Mueve… al jueves» justo después de una repregunta con botones | la propuesta queda en espera hasta que se conteste la otra | decirla después de «Acepta la reserva…», como en la historia |
| «Sí, libera uno del piso 2» (con «libera», no «libero»), a la pregunta del andamio | lo toma como pregunta: «No encuentro una tarea bloqueada que coincida…» (probada a las 18:05; avisado a CONSULTAS) | «Sí, libero uno del piso 2» |
| «me equivoqué, el **dormitorio** 302 quedó a la mitad» (corrección que mantiene la causa material), después del «Sí, correcto» | la restricción del dormitorio 302 queda como «liberada por una respuesta»: el jefe de terreno ve «Liberadas: 1» y, a las 19:00, «no respondió» (ronda 9, residual al congelar) | «me equivoqué, el tabique del **baño** 302 quedó a la mitad», como en el guion |
| «301 al cien, baño al cien, dormitorio 302 en cero» | lee al revés: pregunta por qué no se hizo el dormitorio 301 (ronda 9, residual al congelar) | «Terminamos el dormitorio 301 y el baño 302. El dormitorio 302 no se hizo: no llegó el yeso.» |

### Ya probadas (R8c, 18:07): se pueden usar

Cada una da la misma respuesta que su versión «canónica». Pruebas: `pruebas/test_conversacion_r8.py -k r8c`.

| Frase | Caso | Qué responde |
|---|---|---|
| «por q no parte el cielo del 302» | caso 2, jefe de terreno | lo mismo que «¿Por qué no parte el cielo del 302?»: «El cielo del dormitorio 302 (T-017) no parte: depende del tabique del dormitorio 302 (T-010), que está bloqueada. Responsable: capataz de cielos. Plazo para resolverlo: hoy 19:30…» y al final «(Aparte, el cielo del estar 302 (T-004) también está bloqueado.)». Con «dormitorio 302» no sale esa frase final. |
| «Dale, acepta la reserva del cielo del dormitorio 302» (también «ya, …», «oye, …») | caso 2, con la pregunta del andamio abierta | lo mismo que «Acepta la reserva…». Al jefe de terreno: «Listo: anotado y avisado al capataz de cielos. Mañana miércoles la cuadrilla hace el cielo del pasillo del piso 4 (TR-05).» Al capataz de cielos: «El jefe de terreno aceptó la reserva para el cielo del dormitorio 302…». Después, «Sí, libero uno del piso 2» sigue contestando la pregunta del andamio. |
| «acepto la reserva para el cielo del dormitorio 302» | caso 2 | lo mismo que arriba. |
| «acepto la reserva para el jueves» | caso 2 | hay una sola reserva propuesta para el jueves y la acepta: «Listo: anotado y avisado al capataz de pintura. El jueves la cuadrilla hace la segunda mano del pasillo del piso 1 (TR-01).» Si el día tiene dos o más («acepto la reserva para mañana»), pregunta «¿Cuál?». |
| «dale, mueve el cielo del dormitorio 302 al jueves» | caso 2 | lo mismo que «Mueve el cielo del dormitorio 302 al jueves». |
| «perdón, el baño quedó a la mitad» | caso 1, después de «Sí, correcto» | lo mismo que «me equivoqué, …»: primero «¿Por qué no se terminó hoy?» con [Material] [Tarea previa] [Otra causa]; con «Material», «Entendí: el tabique del dormitorio 301, terminado; el tabique del baño 302, avance parcial al 50 % (causa: material); el tabique del dormitorio 302, no se hizo (causa: material). ¿Correcto?» |
| «perdón, el tabique del 302 quedó a la mitad» | caso 1, después de «Sí, correcto» | «el 302» calza con dos tabiques, así que reabre los dos y pregunta uno por uno: «Dejé sin efecto lo que había anotado del tabique del baño 302 y el tabique del dormitorio 302. 1/2 · El tabique del baño 302: ¿cómo quedó?». A bodega le dice «Olvida mi aviso…». Para la demo conviene «el baño» o «el tabique del baño 302». |

«perdón, no entendí» no es una corrección: responde «No te entendí…».

**Regla práctica:** nombra el recinto completo («el cielo del dormitorio 302»), que la respuesta sale más corta. Una muletilla al inicio («dale», «ya», «oye») ya no cambia una orden de aceptar o mover. Si el agente repregunta, toca el botón.

---

## La nota de voz

- WhatsApp manda el audio (`canal/whatsapp.py`, `_repartir`).
- `descargar_audio` lo baja, y solo desde dominios de Meta.
- `voz.transcribir.transcribir(audio, mime)` lo convierte en texto.
- `canal.entrantes.registrar_entrante(persona, texto)` lo procesa. Es **el mismo camino que un texto**: con la misma transcripción, la lectura y la respuesta son idénticas.
- La vista marca el mensaje como nota de voz con su duración (`ajustes['voz:MSG-…']`).
- Si algo falla al leer, el teléfono nunca queda en silencio: responde «No alcancé a leer bien tu mensaje…».
- **No hay audio de prueba en el repo.** El camino está cubierto por `pruebas/test_canal_whatsapp.py`: la descarga desde Meta y la nota de voz con transcripción simulada. Con `IA_APAGADA=1` no se transcribe: en el ensayo sin red, usar texto.

## Plan B (si WhatsApp falla)

1. **Panel del operador** (`/escenario`, tecla `o`): se escribe la misma frase como la persona en vivo. Entra por `demo.entrante` → `registrar_entrante`, el mismo camino, y las ramas se ven igual.
2. **Micrófono del computador** (lo hace INTERFAZ): se graba, `voz.transcribir.transcribir` y después `registrar_entrante`. Necesita el modelo encendido.
3. **Si el caso quedó en mal estado:** «Preparar» de nuevo, que es idempotente y tarda menos de 2 s.
4. **Nunca se muestra el número completo de un teléfono real.**

## Para la pantalla (contrato con INTERFAZ)

- **`mensajes.causa_id`:** cada mensaje saliente trae el entrante que lo provocó (`MSG-…`) o el reloj (`hito:HH:MM`).
  - Una pregunta que esperó turno en la cola conserva su causa original. Ejemplo: la de bodega de las 18:12 sigue ligada al «Sí» de las 17:00.
- **Funciones de `demo.py`:**
  - `demo.ramas(entrante_id)` → `[{id, hora, persona_id, rol, texto, botones, tarea_id, clave, canal}]`;
  - `demo.causa_de(c, mensaje_id)`;
  - `demo.HITOS_HISTORIA`;
  - `demo.estado_caso()`.
- **En `estado_caso()`:**
  - `personas`: los 3 teléfonos de la historia;
  - `en_vivo`: quiénes no contesta el simulador en ese momento (el capataz de cielos entra a las 19:05).
- **Cierre por confirmar:** `cierre.para_la_vista(con)` trae `por_confirmar` por fila; `cierre.por_confirmar(con)` → `{tarea_id: fila}`. Las dos son seguras con una conexión de solo lectura.
- **Pruebas:** `pruebas/test_r8_motor_a.py`. Cubre el borrador del cierre, «corregir» que deshace, las ramas, el caso 1 con 3 frases, el caso 2 con sus variantes, el caso 3, la historia completa y que el simulador no contesta por una persona en vivo.
