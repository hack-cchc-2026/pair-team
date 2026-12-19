# Ensayo final por texto · Cancha Lista

Generado el 2026-12-19 20:18 con `python -m agente.ensayo` sobre una base propia (nunca la de la demo en vivo). Todo es ficticio y se simula por texto: no hay voz ni WhatsApp real. Las respuestas de bodega y de los capataces sin teléfono salen de `datos/respuestas_simuladas.csv`.

Cómo leerlo: cada bloque es un momento del día, con la hora, por qué el agente habla a esa hora y los mensajes exactos (de quién, a quién, texto y botones). Las personas se nombran por su rol.

## Cifras clave

| Indicador | Valor |
|---|---|
| Tareas revisadas el martes (mañana a 5 días hábiles) | 32 |
| Liberadas · en riesgo · bloqueadas · por confirmar (martes 19:30) | 25 · 1 · 6 · 0 |
| Restricciones (abiertas / total, martes 19:30) | 6 / 12 |
| El martes, en una frase | De 12 restricciones detectadas el martes (10 en la revisión de las 18:00, 1 por la imagen del recinto y 1 por un reporte del capataz), 5 se liberaron por WhatsApp antes de las 19:30 (3 después del recordatorio de las 18:30), 3 quedaron con reserva para su cuadrilla (1 de ellas también escalada) y 3 llegaron al jefe de terreno (1 en el único mensaje de las 19:00 y 2 al tiro, cuando bodega dijo que no había pedido). 1 era de una tarea del mismo martes que ya no partió (T-004). |
| Restricciones del martes (al corte de las 19:30) | 12 en juego (12 detectadas hoy): 5 liberadas por respuesta, 3 escaladas, 3 con reserva (1 también escalada), 1 vencida · 9 tareas liberadas por una respuesta (59,3 HH destrabadas) |
| Restricciones del miércoles (al corte de las 19:30) | 8 en juego (2 detectadas hoy, 6 de días anteriores): 0 liberadas por respuesta, 1 por dato, 2 escaladas, 1 con reserva, 3 vencidas, 1 en seguimiento · 0 tareas liberadas por una respuesta (0,0 HH destrabadas) |
| Restricciones del jueves (al corte de las 19:30) | 4 en juego (0 detectadas hoy, 4 de días anteriores): 0 liberadas por respuesta, 1 escalada, 1 con reserva (1 también escalada), 1 vencida, 1 en seguimiento · 0 tareas liberadas por una respuesta (0,0 HH destrabadas) |
| HH de cuadrilla destrabadas por respuestas (semana) | 52,9 (8 tareas) |
| Mensajes del agente el martes (hasta las 19:32, ya vistos por la persona) | 51 |
| Escalamientos en la semana | 2 |
| Reservas propuestas · aceptadas | 6 · 5 (1 sin efecto: la tarea que cubría quedó liberada o su día pasó) |
| HH de cuadrilla protegidas por reservas | 33,2 |
| Cuadrillas sin carga al día siguiente (§17.7) | Cielos el viernes 18: TR-06 (la tomó su capataz) |
| PPC de la semana (compromisos del plan semanal) | 82 % (31 de 38) |
| PPC en la pantalla Semana, martes 19:30 | martes 71 % (5 de 7) · semana 80 % (8 de 10) |
| PPC de las 3 semanas anteriores (misma regla) | 58 % · 60 % · 62 %. Esta semana: 82 % |
| Trabajo de reserva, aparte del PPC | 3 tareas de la bolsa ejecutadas · 2 tareas del plan adelantadas (cuentan en el PPC) |
| Causas de no cumplimiento | Tarea previa 3, Material 2, Protocolo 1, Otra 1 |
| Causa raíz (sigue la cadena de tareas previas) | Material 3, Protocolo 2, Otra 2 |
| De dónde sale cada causa | deducida de la restricción registrada: 5, la escribió el capataz en su reporte: 1, imagen del recinto y respuesta del capataz: 1 |

Mensajes del martes por persona: Capataz de tabiquería 9, Jefe de terreno 9, Capataz de pintura 6, Capataz de cielos 5, Bodeguero 4, Capataz eléctrico 4, Capataz sanitario 3, Subcontrato de carpintería (puertas y ventanas) 3, Oficina técnica 3, Capataz de cerámica 3, Capataz de carpintería 2.

## Martes 15 de diciembre

### 12:35 · Inicio de la demo

_(sin mensajes)_

### 12:40 · Tabiquería cuenta lo que hizo

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 12:40 | Capataz de tabiquería | Cancha Lista | Terminamos los tabiques del 301 y del 302. |  |
| 12:40 | Cancha Lista | Capataz de tabiquería | Hola, capataz de tabiquería. Entendí: tabiques terminados en el 301 y en el 302. En el 302 tu cuadrilla tiene hoy el dormitorio y el baño. ¿Cuál terminaron? | Dormitorio · Baño · Los dos |

### 12:45 · Respuesta a la repregunta (simulada)

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 12:45 | Capataz de tabiquería | Cancha Lista | Dormitorio |  |
| 12:45 | Cancha Lista | Capataz de tabiquería | Entendí: placa terminada en el dormitorio 301 y el dormitorio 302. ¿Correcto? | Sí, correcto · Corregir |
| 12:45 | Capataz de tabiquería | Cancha Lista | Sí, correcto |  |
| 12:45 | Cancha Lista | Capataz de tabiquería | Gracias, capataz de tabiquería: queda registrado. |  |

Línea de tiempo del agente: 12:45 Reporte confirmado por el capataz.

### 13:05 · Cielos cuenta que no partió (llega por WhatsApp)

**Por qué a esta hora:** Otro capataz cuenta lo suyo por WhatsApp (el reloj de la demo trae su mensaje). Pasa por el mismo camino que cualquier texto: el agente lee y devuelve «Entendí: … ¿Correcto?»; la persona simulada contesta «Sí, correcto» y recién ahí queda registrado, entra al PPC y se avisa a quien corresponde (ESPEC §23.7).

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 13:05 | Capataz de cielos | Cancha Lista | No partimos el cielo falso del 302: faltó yeso cartón. |  |
| 13:05 | Cancha Lista | Capataz de cielos | Hola, capataz de cielos. Entendí: el cielo del estar 302 no partió (causa: material). ¿Correcto? | Sí, correcto · Corregir |
| 13:05 | Capataz de cielos | Cancha Lista | Sí, correcto |  |
| 13:05 | Cancha Lista | Capataz de cielos | Anoté que el cielo del estar 302 no partió por falta de plancha de yeso cartón. Bodega tiene 0 y hay un pedido confirmado de 120 para mañana miércoles. Aviso a bodega y te cuento cuando llegue. |  |
| 13:05 | Cancha Lista | Bodeguero | Hola, bodeguero. El capataz de cielos no pudo partir el cielo del estar 302 porque falta plancha de yeso cartón (stock 0). Tengo registrado el pedido PED-01, 120 planchas confirmado para mañana miércoles. ¿Se mantiene? | Sí, se mantiene · No · No sé |

Línea de tiempo del agente: 13:05 Reporte confirmado por el capataz.

### 16:30 · Pintura cuenta lo que hizo

**Por qué a esta hora:** Otro capataz cuenta lo suyo por WhatsApp (el reloj de la demo trae su mensaje). Pasa por el mismo camino que cualquier texto: el agente lee y devuelve «Entendí: … ¿Correcto?»; la persona simulada contesta «Sí, correcto» y recién ahí queda registrado, entra al PPC y se avisa a quien corresponde (ESPEC §23.7).

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 16:30 | Capataz de pintura | Cancha Lista | Segunda mano lista en el estar del 301. |  |
| 16:30 | Cancha Lista | Capataz de pintura | Hola, capataz de pintura. Entendí: segunda mano lista en el estar 301. ¿Correcto? | Sí, correcto · Corregir |
| 16:30 | Capataz de pintura | Cancha Lista | Sí, correcto |  |
| 16:30 | Cancha Lista | Capataz de pintura | Gracias, capataz de pintura: queda registrado. |  |

Línea de tiempo del agente: 16:30 Reporte confirmado por el capataz.

### 16:45 · Sanitario cuenta lo que hizo

**Por qué a esta hora:** Otro capataz cuenta lo suyo por WhatsApp (el reloj de la demo trae su mensaje). Pasa por el mismo camino que cualquier texto: el agente lee y devuelve «Entendí: … ¿Correcto?»; la persona simulada contesta «Sí, correcto» y recién ahí queda registrado, entra al PPC y se avisa a quien corresponde (ESPEC §23.7).

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 16:45 | Capataz sanitario | Cancha Lista | Artefactos instalados en el baño del 301. |  |
| 16:45 | Cancha Lista | Capataz sanitario | Hola, capataz sanitario. Entendí: artefactos instalados en el baño 301. ¿Correcto? | Sí, correcto · Corregir |
| 16:45 | Capataz sanitario | Cancha Lista | Sí, correcto |  |
| 16:45 | Cancha Lista | Capataz sanitario | Gracias, capataz sanitario: queda registrado. |  |

Línea de tiempo del agente: 16:45 Reporte confirmado por el capataz.

### 17:00 · Cierre de jornada: «¿Qué se hizo hoy?»

**Por qué a esta hora:** Cierre de jornada (Tfin − 60): una hora antes del término, el capataz todavía está en la obra y recuerda lo que se hizo. Sin este dato no se sabe si mañana puede partir lo que depende de hoy.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 17:00 | Cancha Lista | Capataz eléctrico | Hola, capataz eléctrico. ¿Qué se hizo hoy? Me falta saber de la canalización eléctrica del baño 402. Puedes contármelo en un mensaje o ir una por una con los botones.<br>La canalización eléctrica del baño 402: ¿cómo quedó? | Terminada · Avance parcial · No se hizo |
| 17:00 | Cancha Lista | Capataz de tabiquería | ¿Qué se hizo hoy? Me falta saber del tabique del baño 302. Puedes contármelo en un mensaje o ir una por una con los botones.<br>El tabique del baño 302: ¿cómo quedó? | Terminada · Avance parcial · No se hizo |

Línea de tiempo del agente: 17:00 Cierre de jornada: pregunté a 2 capataces «¿Qué se hizo hoy?».

### 17:30 · Foto del día: base semanal + lo que llegó hoy por WhatsApp

**Por qué a esta hora:** 17:30 (Tfin − 30): foto del día: base semanal + lo que llegó hoy por WhatsApp. Programa, stock, órdenes de compra y protocolos se cargan una vez por semana (ESPEC §19); solo si una base tiene más de 8 días se pide a su responsable, dentro de su mensaje de las 18:00.

_(sin mensajes)_

Línea de tiempo del agente: 17:30 Foto del día: base semanal + lo que llegó hoy por WhatsApp · bases al día.

### 17:45 · Recordatorio del cierre

**Por qué a esta hora:** 17:45: un solo recordatorio del cierre a quien no contestó.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 17:45 | Cancha Lista | Capataz eléctrico | ¿Me cuentas cómo quedó lo de hoy? Con eso dejo lista la revisión de las 18:00 y sabes si mañana parte lo tuyo. |  |
| 17:45 | Cancha Lista | Capataz de tabiquería | ¿Me cuentas cómo quedó lo de hoy? Con eso dejo lista la revisión de las 18:00 y sabes si mañana parte lo tuyo. |  |

Línea de tiempo del agente: 17:45 Recordé el cierre a 2 capataces.

### 17:50 · Escenario rápido: a bodega le falta un vale de salida

**Por qué a esta hora:** Escenario rápido (simulación, se presenta como tal): a las salidas de bodega del martes les falta un vale (las salidas llegan con la carga semanal del kárdex, ESPEC §19; aquí se simula la del martes). El agente compara con el avance confirmado del cierre; si la diferencia pasa el 15 % y es de al menos una unidad, pide revisar a bodega y a oficina técnica dentro del mensaje de las 18:00. El lunes, con los vales reales, todo calzó y no hubo alerta.

_Qué pasó:_ El martes 15, según el avance se debieron usar 3 artefactos sanitarios y bodega registra 1 salida: revisar.

_(sin mensajes)_

### 18:00 · Revisión de la tarde

**Por qué a esta hora:** 18:00 (Tfin): revisión de la receta de las tareas de mañana a cinco días hábiles; un mensaje por persona, con todo lo suyo junto.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:00 | Cancha Lista | Subcontrato de carpintería (puertas y ventanas) | Hola, subcontrato de carpintería. Para mañana miércoles el plan tiene puertas en los dormitorios 201 y 202 y ventanas en el estar 202. No tengo su confirmación. ¿Vienen? | Sí, vienen · No vienen · No sé |
| 18:00 | Cancha Lista | Oficina técnica | Hola, oficina técnica. El protocolo de instalaciones del dormitorio 401 sigue pendiente y mañana se cierra ese tabique. ¿Alcanza a aprobarse?<br>Revisión de stock: el martes 15, según el avance se debieron usar 3 artefactos sanitarios y bodega registra 1 salida: revisar. Puede ser una salida sin vale o material que se perdió. Le pedí a bodega que lo cuente; te aviso lo que encuentre.<br>Y en la carga semanal de existencias del ERP apareció un código nuevo: 40-118 «PASTA MURO INT. SACO 25 KG (PROV. NUEVO)», en kg. Por el nombre y la unidad, creo que es «Pasta muro (saco de 25 kg)» del presupuesto (1 saco = 25 kg). ¿Es el mismo? Mientras no me confirmes, no lo cuento en el stock. Te lo pregunto una sola vez. | Sí, es el mismo · No |
| 18:00 | Cancha Lista | Capataz de cerámica | Hola, capataz de cerámica. La cerámica del estar 201 va jueves y viernes. El jueves tengo 1 de 3 confirmados y del viernes no tengo dato. ¿Cuántos van cada día? |  |
| 18:00 | Cancha Lista | Jefe de terreno | Hola, jefe de terreno. El jueves no hay andamio de interior (los dos andamios están ocupados en la fachada) y el cielo del dormitorio 401 lo necesita. ¿Se puede liberar uno? |  |
| 18:00 | Cancha Lista | Bodeguero | Con el plan como está, esta semana se necesitan 60 sacos de pasta muro y hay 26. Faltan 34 de jueves a sábado y no veo pedido. ¿Sale algo para la obra? Si sale, dime cuántos y qué día llegan.<br>La primera mano del dormitorio 301 (jueves): 0 sacos libres. De los 26 en bodega, 8 son para la primera mano del baño 202 (mié) y 18 para la primera mano del estar 302 (mié, hoy bloqueada). Si la primera mano del estar 302 no parte mañana miércoles, esos 18 quedan para la primera mano del dormitorio 301.<br>Y una pregunta de conteo para mañana: ¿hay 26 sacos de pasta muro en bodega? Esa contéstamela por escrito: «Sí, están» o «No, hay __».<br>Revisión de stock: el martes 15, según el avance se debieron usar 3 artefactos sanitarios y bodega registra 1 salida: revisar. Puede ser una salida sin vale o material que se perdió. ¿Lo puedes contar y me dices cuántos hay? | Sí, sale · No hay · No sé |
| 18:00 | Cancha Lista | Capataz de pintura | Mañana miércoles no puede partir la primera mano del estar 302: su tarea previa sigue bloqueada. Para que la cuadrilla no pierda el día, de reserva puedes adelantar la segunda mano del pasillo del piso 2. A las 19:30 te confirmo si parte y ahí decides con un botón. |  |
| 18:00 | Cancha Lista | Capataz eléctrico | No tengo reporte de la canalización eléctrica del baño 402 de hoy. Mañana miércoles entra la red sanitaria. ¿Quedó lista? |  |
| 18:00 | Cancha Lista | Capataz de tabiquería | En la imagen de las 17:15 veo solo estructura en el dormitorio 302. ¿Quedó así, o ya lo cerraron?<br>Cuando me contestes, te hago una pregunta más. | Quedó en estructura · Ya está cerrado |

Línea de tiempo del agente: 18:00 Revisé 32 tareas · 14 liberadas · 12 en riesgo · 1 bloqueada · 5 por confirmar.

### 18:03 · Llegan respuestas

**Por qué a esta hora:** Llegan las respuestas: el agente recalcula solo lo afectado.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:03 | Capataz de tabiquería | Cancha Lista | Quedó en estructura |  |
| 18:03 | Cancha Lista | Jefe de terreno | El dormitorio 302 quedó en estructura (lo confirmó el capataz de tabiquería a las 18:03; imagen de las 17:15). Bloqueo el cielo del dormitorio 302 de mañana miércoles (T-017) y le propongo a su cuadrilla la reserva: el cielo del pasillo del piso 4 (TR-05). La primera mano del dormitorio 302 del sábado queda en riesgo. |  |
| 18:03 | Cancha Lista | Capataz de cielos | Mañana miércoles no puede partir el cielo del dormitorio 302: el tabique del dormitorio 302 sigue en estructura. Para que la cuadrilla no pierda el día, de reserva tienes el cielo del pasillo del piso 4, que usa andamio y ese día hay disponible. A las 19:30 te confirmo si parte y ahí decides con un botón. |  |
| 18:03 | Cancha Lista | Capataz de tabiquería | No tengo reporte del tabique del baño 302 de hoy. Mañana miércoles entra el cielo. ¿Quedó listo? | Cerrado · No todavía |

### 18:06 · Llegan respuestas

**Por qué a esta hora:** Llegan las respuestas: el agente recalcula solo lo afectado.

_(sin mensajes)_

### 18:08 · La cuadrilla de cerámica confirma cuántos van

**Por qué a esta hora:** Cada restricción se le pregunta a quien la puede resolver. Si contesta que sí, la regla libera la tarea y le avisa al capataz. Aquí contestan restricciones fuera del relato central: la cuadrilla, el conteo de bodega y el andamio (este último lo libera el propio jefe de terreno contestando su WhatsApp).

_Qué pasó:_ Capataz de cerámica: «El jueves y el viernes vamos los 3».

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:08 | Capataz de cerámica | Cancha Lista | El jueves y el viernes vamos los 3 |  |
| 18:08 | Cancha Lista | Capataz de cerámica | Gracias, capataz de cerámica: anotado, el jueves y el viernes van los tres. Quedó liberada: el jueves parte la cerámica del estar 201 (la cuadrilla quedó completa). |  |

Línea de tiempo del agente: 18:08 Cambió un dato (Capataz de cerámica): liberé 1 restricción.

### 18:09 · Llegan respuestas

**Por qué a esta hora:** Llegan las respuestas: el agente recalcula solo lo afectado.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:09 | Capataz de tabiquería | Cancha Lista | Cerrado |  |
| 18:09 | Cancha Lista | Capataz de tabiquería | Anotado como declarado: placa terminada en el baño 302. Si me equivoqué, toca Corregir. | Corregir |

### 18:10 · Llegan respuestas

**Por qué a esta hora:** Llegan las respuestas: el agente recalcula solo lo afectado.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:10 | Capataz eléctrico | Cancha Lista | Sí, quedó lista la canalización del baño 402. |  |
| 18:10 | Cancha Lista | Capataz eléctrico | Anotado como declarado: canalización lista en el baño 402. Si me equivoqué, toca Corregir. | Corregir |

### 18:12 · Llegan respuestas

**Por qué a esta hora:** Llegan las respuestas: el agente recalcula solo lo afectado.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:12 | Bodeguero | Cancha Lista | No hay nada pedido. |  |
| 18:12 | Cancha Lista | Jefe de terreno | Faltan 34 sacos de pasta muro de jueves a sábado (bodega confirma que no hay pedido). T-030 (jueves): 0 sacos libres. De los 26 en bodega, 8 son para T-018 (mié) y 18 para T-020 (mié, hoy bloqueada). Si T-020 no parte mañana miércoles, esos 18 quedan para T-030. Yo no compro: queda en tus manos. |  |
| 18:12 | Cancha Lista | Capataz de pintura | El jueves no hay pasta muro para la primera mano del dormitorio 301: de reserva tienes la segunda mano del pasillo del piso 1. A las 19:30 te confirmo qué parte y ahí decides con un botón. |  |
| 18:12 | Cancha Lista | Bodeguero | Gracias, queda anotado que no. Le avisé al jefe de terreno, que decide qué hacer. |  |

Línea de tiempo del agente: 18:12 Escalé al tiro: bodeguero respondió que no.

### 18:13 · Oficina técnica confirma el código nuevo del ERP

**Por qué a esta hora:** El código nuevo del ERP (40-118) se le pregunta una sola vez a oficina técnica, en su mensaje de las 18:00, con botones. Mientras no lo confirme, no se cuenta en el stock (ESPEC §15.11).

_Qué pasó:_ HOM-028 (40-118): confirmada

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:13 | Oficina técnica | Cancha Lista | Sí, es el mismo |  |
| 18:13 | Cancha Lista | Oficina técnica | Anotado: 40-118 es «Pasta muro (saco de 25 kg)» (1 saco = 25 kg). Desde ahora lo cruzo solo en el stock; no te lo vuelvo a preguntar. |  |

Línea de tiempo del agente: 18:13 Oficina técnica confirmó la equivalencia HOM-028.

### 18:14 · Bodega contesta el conteo

**Por qué a esta hora:** Cada restricción se le pregunta a quien la puede resolver. Si contesta que sí, la regla libera la tarea y le avisa al capataz. Aquí contestan restricciones fuera del relato central: la cuadrilla, el conteo de bodega y el andamio (este último lo libera el propio jefe de terreno contestando su WhatsApp).

_Qué pasó:_ Bodeguero: «Sí, están».

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:14 | Bodeguero | Cancha Lista | Sí, están |  |
| 18:14 | Cancha Lista | Bodeguero | Gracias. Anoté el conteo: 26 sacos de pasta muro a las 18:14. Manda sobre el ERP por 24 horas. |  |

Línea de tiempo del agente: 18:14 Conteo físico: 26 sacos de pasta muro.

### 18:15 · Lista corta al jefe de terreno

**Por qué a esta hora:** 18:15: el jefe de terreno recibe la lista corta en orden de impacto (lo que se pierde primero).

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:15 | Cancha Lista | Jefe de terreno | Esto es lo que hay que mirar, ordenado por impacto: primero lo que vence antes; a igual plazo, lo que no tiene reserva; después menor holgura, más tareas detrás y más horas-hombre. El plazo es el corte de las 19:30; lo que nadie responda te lo escalo a las 19:00.<br>1. Mañana miércoles: puertas en los dormitorios 201 y 202 y ventanas en el estar 202 (T-011, T-012, T-013): el subcontrato no confirma. Vence hoy 19:30 (escala hoy 19:00) · sin reserva.<br>2. Mañana miércoles: el tabique del dormitorio 401 (T-023): el protocolo sigue pendiente. Vence hoy 19:30 (escala hoy 19:00) · sin reserva.<br>3. Mañana miércoles: el cielo del dormitorio 302 (T-017): su tarea previa no está lista. Vence hoy 19:30 · reserva TR-05.<br>4. El jueves: la primera mano del dormitorio 301 (T-030): falta material y no hay pedido a tiempo. Vence hoy 19:30 (ya escalada) · reserva TR-01.<br>5. Mañana miércoles: la primera mano del estar 302 (T-020): su tarea previa no está lista. Vence hoy 19:30 · reserva T-035.<br>6. El viernes: la primera mano del baño 302 (T-036): falta material y no hay pedido a tiempo. Vence mañana 19:30 (ya escalada) · sin reserva.<br>7. El jueves: el cielo del dormitorio 401 (T-029): no hay equipo. Vence mañana 19:30 (escala mañana 19:00) · sin reserva.<br>8. El sábado: la primera mano del dormitorio 302 (T-042): falta material y no hay pedido a tiempo. Vence el jueves 19:30 (ya escalada) · sin reserva.<br>En riesgo por arrastre (su tarea previa tiene una restricción): las ventanas del dormitorio 201 (T-026) y las ventanas del dormitorio 202 (T-027). |  |

Línea de tiempo del agente: 18:15 Lista corta al jefe de terreno: 8 problemas en orden de impacto.

### 18:20 · El jefe de terreno libera un andamio

**Por qué a esta hora:** Cada restricción se le pregunta a quien la puede resolver. Si contesta que sí, la regla libera la tarea y le avisa al capataz. Aquí contestan restricciones fuera del relato central: la cuadrilla, el conteo de bodega y el andamio (este último lo libera el propio jefe de terreno contestando su WhatsApp).

_Qué pasó:_ Jefe de terreno: «Sí, libero uno del piso 2».

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:20 | Jefe de terreno | Cancha Lista | Sí, libero uno del piso 2 |  |
| 18:20 | Cancha Lista | Jefe de terreno | Anotado el andamio el jueves. El cielo del dormitorio 401 igual espera que se cierre el tabique del dormitorio 401, que tiene el protocolo pendiente. |  |

Línea de tiempo del agente: 18:20 Cambió un dato (Jefe de terreno): liberé 1 restricción.

### 18:30 · Recordatorio

**Por qué a esta hora:** 18:30: un recordatorio, como máximo, a quien no respondió.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:30 | Cancha Lista | Subcontrato de carpintería (puertas y ventanas) | Sigo sin su confirmación: para mañana miércoles el plan tiene puertas en los dormitorios 201 y 202 y ventanas en el estar 202. ¿Vienen? |  |
| 18:30 | Cancha Lista | Oficina técnica | El protocolo de instalaciones del dormitorio 401 sigue pendiente y mañana se cierra ese tabique. ¿Alcanza a aprobarse? |  |

Línea de tiempo del agente: 18:30 Recordatorio a 2 personas que no respondieron.

### 18:40 · El subcontrato de puertas y ventanas contesta después del recordatorio

**Por qué a esta hora:** Esto es «hinchar»: a las 18:00 el subcontrato no contestó; a las 18:30 recibió un solo recordatorio y a las 18:40 confirma con su botón. La regla libera sus tareas y le avisa al capataz. Sin el recordatorio, habría llegado al jefe de terreno en el mensaje de las 19:00.

_Qué pasó:_ Subcontrato de carpintería (puertas y ventanas): [Sí, vienen].

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:40 | Subcontrato de carpintería (puertas y ventanas) | Cancha Lista | Sí, vienen |  |
| 18:40 | Cancha Lista | Capataz de carpintería | Hola, capataz de carpintería. Quedaron liberadas: mañana miércoles parten puertas en los dormitorios 201 y 202 y ventanas en el estar 202 (el subcontrato confirmó). |  |
| 18:40 | Cancha Lista | Subcontrato de carpintería (puertas y ventanas) | Gracias, subcontrato de carpintería. Anotado: mañana miércoles puertas en los dormitorios 201 y 202 y ventanas en el estar 202. |  |

Línea de tiempo del agente: 18:40 Cambió un dato (Subcontrato de carpintería (puertas y ventanas)): liberé 3 restricciones.

### 19:00 · Escalamiento

**Por qué a esta hora:** 19:00: se acabó el plazo; lo no respondido va al jefe de terreno en un solo mensaje.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 19:00 | Cancha Lista | Jefe de terreno | La oficina técnica no respondió sobre el tabique del dormitorio 401: el protocolo de instalaciones en tabique no está aprobado, no se puede cerrar. Para la cuadrilla de tabiquería no hay reserva de media jornada el miércoles: 4 tareas pasan la receta (T-032 de 0,35 jornada, T-033 de 0,48, TR-09 de 0,23 y TR-12 de 0,23), pero cada una es de menos de media jornada; juntas suman 1,29 jornada. Con lo que ya parte (el tabique del estar 401) le queda 0,52 jornada libre. Tú decides si las juntas o si reasignas la cuadrilla. |  |

Línea de tiempo del agente: 19:00 Escalé 1 problema al jefe de terreno, en un solo mensaje.

### 19:30 · Corte de la tarde

**Por qué a esta hora:** 19:30: corte. Cada capataz sabe si mañana parte y cuál es su reserva. Después, silencio hasta las 07:00.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 19:30 | Cancha Lista | Capataz de carpintería | Mañana miércoles: parten las puertas del dormitorio 201, las puertas del dormitorio 202 y las ventanas del estar 202. |  |
| 19:30 | Cancha Lista | Capataz de cerámica | Mañana miércoles: parte la cerámica del baño 201. |  |
| 19:30 | Cancha Lista | Capataz de cielos | Mañana miércoles: parten el cielo del dormitorio 301 y el cielo del baño 302. No parte el cielo del dormitorio 302 (su tarea previa no está lista). Para que la cuadrilla no pierda el día, en lugar del cielo del dormitorio 302 te propongo el cielo del pasillo del piso 4 porque es de la bolsa de reservas, está a 1 piso, tiene material y ese día tiene todo listo (recinto libre, tarea previa terminada, cuadrilla y equipo). Tú decides. | Acepto la reserva · Ver otra · Prefiero esperar |
| 19:30 | Cancha Lista | Capataz de pintura | Mañana miércoles: parten la primera mano del baño 202 y la segunda mano del baño 301. No parte la primera mano del estar 302 (su tarea previa no está lista). Para que la cuadrilla no pierda el día, en lugar de la primera mano del estar 302 te propongo la segunda mano del pasillo del piso 2 porque es de tu plan (adelantas la del viernes) y es la que tiene menos holgura (1 día). Tú decides. | Acepto la reserva · Ver otra · Prefiero esperar |
| 19:30 | Cancha Lista | Capataz sanitario | Mañana miércoles: parten la red sanitaria del baño 401 y la red sanitaria del baño 402. |  |
| 19:30 | Cancha Lista | Capataz de tabiquería | Mañana miércoles: parte el tabique del estar 401. No parte el tabique del dormitorio 401 (el protocolo sigue pendiente). Tengo 4 trabajos cortos que pueden partir si hace falta: el tabique del dormitorio 402 (unas tres horas), el tabique del estar 402 (casi media jornada), la estructura del tabique del baño 501 (un par de horas) y la estructura del tabique del baño 502 (un par de horas). Ninguno llega a media jornada: si conviene juntarlos lo decide el jefe de terreno. |  |
| 19:30 | Cancha Lista | Jefe de terreno | Corte de las 19:30. Para mañana miércoles sigue abierto:<br>• el cielo del dormitorio 302 (T-017): no parte, su tarea previa no está lista; reserva TR-05 propuesta<br>• la primera mano del estar 302 (T-020): no parte, su tarea previa no está lista; reserva T-035 propuesta<br>• el tabique del dormitorio 401 (T-023): no parte, el protocolo sigue pendiente; sin reserva<br>Lo demás parte. Vuelvo a revisar a las 07:00. |  |

Línea de tiempo del agente: 19:30 Corte: 3 tareas de mañana siguen abiertas.

### 19:30 · Restricciones del día al corte

**Por qué a esta hora:** Al corte de las 19:30: cada restricción en juego (detectada hoy o que venía sin resolver) queda en una sola situación (liberada por respuesta, escalada, con reserva, vencida o en seguimiento), y se suman las horas de cuadrilla que destrabaron las respuestas.

_Qué pasó:_ 12 en juego (12 detectadas hoy): 5 liberadas por respuesta, 3 escaladas, 3 con reserva (1 también escalada), 1 vencida · 9 tareas liberadas por una respuesta (59,3 HH destrabadas).

_(sin mensajes)_

### 19:30 · Embudos de reserva (foto antes de decidir)

_Qué pasó:_ 3 embudos guardados.

Cómo se elige la reserva (la misma regla para todas las tareas, sin modelo de lenguaje): candidatas de la misma cuadrilla, primero de su propio plan (adelantables en 14 días) y después de la bolsa de reservas. **Filtros duros**, en orden: Solidez · material; Solidez · cuadrilla; Solidez · equipo; Solidez · subcontrato; Solidez · protocolo; Espacio · recinto libre; Secuencia · predecesoras terminadas; Tamaño · al menos media jornada. **Orden entre las que pasan**: 1) Del propio plan antes que de la bolsa; 2) Más sucesoras desbloqueadas; a igualdad, menor holgura; 3) Más cerca: menos pisos y luego el mismo departamento; 4) Mejor llenado de la jornada: menor |1 − cantidad/rendimiento|; 5) Código de la tarea, para que sea reproducible.

```
Reserva para T-017 (el cielo del dormitorio 302), cuadrilla de cielos, miércoles 2026-12-16:
  Candidatas: 5 · pasan los filtros: 2
  1.º TR-05 [bolsa] el cielo del pasillo del piso 4 · Más cerca: menos pisos y luego el mismo departamento: 1 piso contra 2 pisos
  2.º TR-06 [bolsa] el cielo del pasillo del piso 5 · Queda última: detrás de TR-05
  ✗ T-029 [plan] el cielo del dormitorio 401 · Secuencia · predecesoras terminadas: T-023 (el tabique del dormitorio 401) no está terminada; programada para el miércoles (además: bajo media jornada)
  ✗ T-034 [plan] el cielo del estar 401 · Espacio · recinto libre: ocupado el miércoles por T-024 (además: con la tarea previa sin terminar)
  ✗ T-041 [plan] el cielo del dormitorio 402 · Secuencia · predecesoras terminadas: T-032 (el tabique del dormitorio 402) no está terminada; programada para el jueves (además: bajo media jornada)
  → Te propongo el cielo del pasillo del piso 4 (TR-05) porque es de la bolsa de reservas, está a 1 piso, tiene material y ese día tiene todo listo (recinto libre, tarea previa terminada, cuadrilla y equipo).
```

```
Reserva para T-020 (la primera mano del estar 302), cuadrilla de pintura, miércoles 2026-12-16:
  Candidatas: 9 · pasan los filtros: 3
  1.º T-035 [plan] la segunda mano del pasillo del piso 2 · Más sucesoras desbloqueadas; a igualdad, menor holgura: holgura 1 contra 2 (empatan en sucesoras)
  2.º T-031 [plan] la segunda mano del pasillo del piso 3 · Del propio plan antes que de la bolsa: T-031 es del plan y TR-01 de la bolsa
  3.º TR-01 [bolsa] la segunda mano del pasillo del piso 1 · Queda última: detrás de T-031
  ✗ T-030 [plan] la primera mano del dormitorio 301 · Solidez · material: pasta muro: pide 13 sacos y quedan 0 después de asignar el plan (no alcanza); látex: pide 1 tineta y quedan 13 después de asignar el plan (además: con el recinto ocupado, con la tarea previa sin terminar, bajo media jornada)
  ✗ T-036 [plan] la primera mano del baño 302 · Solidez · material: pasta muro: pide 8 sacos y quedan 0 después de asignar el plan (no alcanza); látex: pide 1 tineta y quedan 13 después de asignar el plan (además: con el recinto ocupado, con la tarea previa sin terminar, bajo media jornada)
  ✗ T-042 [plan] la primera mano del dormitorio 302 · Solidez · material: pasta muro: pide 13 sacos y quedan 0 después de asignar el plan (no alcanza); látex: pide 1 tineta y quedan 13 después de asignar el plan (además: con la tarea previa sin terminar, bajo media jornada)
  ✗ TR-02 [bolsa] la segunda mano del estar 102 · Tamaño · al menos media jornada: 43,2 m2 ÷ 110 por día = 0,39 jornada
  ✗ TR-03 [bolsa] la segunda mano del dormitorio 102 · Tamaño · al menos media jornada: 31,2 m2 ÷ 110 por día = 0,28 jornada
  ✗ TR-04 [bolsa] la segunda mano del baño 102 · Tamaño · al menos media jornada: 18,2 m2 ÷ 110 por día = 0,17 jornada
  → Te propongo la segunda mano del pasillo del piso 2 (T-035) porque es de tu plan (adelantas la del viernes) y es la que tiene menos holgura (1 día).
```

```
Reserva para T-023 (el tabique del dormitorio 401), cuadrilla de tabiquería, miércoles 2026-12-16:
  Candidatas: 10 · pasan los filtros: 0
  ✗ T-032 [plan] el tabique del dormitorio 402 · Tamaño · al menos media jornada: 15,6 m2 ÷ 45 por día = 0,35 jornada
  ✗ T-033 [plan] el tabique del estar 402 · Tamaño · al menos media jornada: 21,6 m2 ÷ 45 por día = 0,48 jornada
  ✗ T-037 [plan] el tabique del baño 401 · Espacio · recinto libre: ocupado el miércoles por T-021 (además: con la tarea previa sin terminar, bajo media jornada)
  ✗ T-038 [plan] el tabique del baño 402 · Espacio · recinto libre: ocupado el miércoles por T-022 (además: con la tarea previa sin terminar, bajo media jornada)
  ✗ TR-07 [bolsa] la estructura del tabique del estar 501 · Solidez · material: montante y canal metálico: pide 20 tiras y quedan 10 después de asignar el plan (no alcanza); tornillos para yeso cartón: pide 1 caja y quedan 13 después de asignar el plan
  ✗ TR-08 [bolsa] la estructura del tabique del dormitorio 501 · Solidez · material: montante y canal metálico: pide 15 tiras y quedan 10 después de asignar el plan (no alcanza); tornillos para yeso cartón: pide 1 caja y quedan 13 después de asignar el plan (además: bajo media jornada)
  ✗ TR-09 [bolsa] la estructura del tabique del baño 501 · Tamaño · al menos media jornada: 9,1 m2 ÷ 40 por día = 0,23 jornada
  ✗ TR-10 [bolsa] la estructura del tabique del estar 502 · Solidez · material: montante y canal metálico: pide 20 tiras y quedan 10 después de asignar el plan (no alcanza); tornillos para yeso cartón: pide 1 caja y quedan 13 después de asignar el plan
  ✗ TR-11 [bolsa] la estructura del tabique del dormitorio 502 · Solidez · material: montante y canal metálico: pide 15 tiras y quedan 10 después de asignar el plan (no alcanza); tornillos para yeso cartón: pide 1 caja y quedan 13 después de asignar el plan (además: bajo media jornada)
  ✗ TR-12 [bolsa] la estructura del tabique del baño 502 · Tamaño · al menos media jornada: 9,1 m2 ÷ 40 por día = 0,23 jornada
  → Para la cuadrilla de tabiquería no hay reserva para el miércoles: ninguna de sus 10 candidatas pasa los filtros (4 bajo media jornada, 4 sin material, 2 con el recinto ocupado); T-032 de 0,35 jornada, T-033 de 0,48, TR-09 de 0,23 y TR-12 de 0,23 pasan toda la receta, pero cada una es de menos de media jornada (juntas suman 1,29 jornada). Lo escalo al jefe de terreno, que decide si reasigna, avisa que no vengan o deja el día.
```

Bolsa de reservas para el 2026-12-16: pasan 3 de 12 (TR-01, TR-05, TR-06).

### 19:31 · Cuadrillas sin carga mañana: trabajo de la bolsa

**Por qué a esta hora:** Ninguna cuadrilla sin carga (ESPEC §17.7): en el corte de las 19:30, si una cuadrilla tiene menos de media jornada mañana (por ejemplo, porque una tarea adelantada dejó un hueco), se le propone trabajo de la bolsa con la misma regla de la reserva. Decide su capataz.

_Qué pasó:_ Capataz de cerámica (0,19 jornada) tiene menos de media jornada, pero ninguna tarea de la bolsa pasa la receta: no se le propone nada.

_(sin mensajes)_

### 19:32 · Los capataces deciden su reserva

_Qué pasó:_ Capataz de cielos: «Acepto la reserva»; Capataz de pintura: «Acepto la reserva»

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 19:32 | Capataz de cielos | Cancha Lista | Acepto la reserva |  |
| 19:32 | Cancha Lista | Capataz de cielos | Listo: mañana miércoles la cuadrilla hace el cielo del pasillo del piso 4. Queda en el plan y en el registro de la semana; a las 07:00 te mando el plan del día. |  |
| 19:32 | Cancha Lista | Jefe de terreno | El capataz de cielos aceptó la reserva para el cielo del dormitorio 302 (T-017): la cuadrilla hace el cielo del pasillo del piso 4 (TR-05). Si prefieres otra, escríbeme «cambia la reserva del cielo del dormitorio 302». |  |
| 19:32 | Capataz de pintura | Cancha Lista | Acepto la reserva |  |
| 19:32 | Cancha Lista | Capataz de pintura | Listo: mañana miércoles la cuadrilla hace la segunda mano del pasillo del piso 2. Queda en el plan y en el registro de la semana; a las 07:00 te mando el plan del día. |  |
| 19:32 | Cancha Lista | Jefe de terreno | El capataz de pintura aceptó la reserva para la primera mano del estar 302 (T-020): la cuadrilla hace la segunda mano del pasillo del piso 2 (T-035). Si prefieres otra, escríbeme «cambia la reserva de la primera mano del estar 302». |  |

Línea de tiempo del agente: 19:32 Reserva aceptada: TR-05 cubre T-017; 19:32 Reserva aceptada: T-035 cubre T-020.

## Miércoles 16 de diciembre

### 07:00 · Plan del día

**Por qué a esta hora:** 07:00 (Tini − 60): cada capataz recibe su plan del día, con la reserva si hace falta.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 07:00 | Cancha Lista | Capataz de carpintería | Hola, capataz de carpintería. Plan de hoy miércoles: parten las puertas del dormitorio 201, las puertas del dormitorio 202 y las ventanas del estar 202. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de cerámica | Hola, capataz de cerámica. Plan de hoy miércoles: parte la cerámica del baño 201. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de cielos | Hola, capataz de cielos. Plan de hoy miércoles: parten el cielo del dormitorio 301 y el cielo del baño 302. No parte el cielo del dormitorio 302 (su tarea previa no está lista). En lugar del cielo del dormitorio 302 va tu reserva aceptada: el cielo del pasillo del piso 4. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de pintura | Hola, capataz de pintura. Plan de hoy miércoles: parten la primera mano del baño 202 y la segunda mano del baño 301. No parte la primera mano del estar 302 (su tarea previa no está lista). En lugar de la primera mano del estar 302 va tu reserva aceptada: la segunda mano del pasillo del piso 2. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz sanitario | Hola, capataz sanitario. Plan de hoy miércoles: parten la red sanitaria del baño 401 y la red sanitaria del baño 402. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de tabiquería | Hola, capataz de tabiquería. Plan de hoy miércoles: parte el tabique del estar 401. No parte el tabique del dormitorio 401 (el protocolo sigue pendiente). Tengo 4 trabajos cortos que pueden partir si hace falta: el tabique del dormitorio 402 (unas tres horas), el tabique del estar 402 (casi media jornada), la estructura del tabique del baño 501 (un par de horas) y la estructura del tabique del baño 502 (un par de horas). Ninguno llega a media jornada: si conviene juntarlos lo decide el jefe de terreno. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |

Línea de tiempo del agente: 07:00 1 restricción quedó vencida: pasó el día de la tarea sin resolverse; 07:00 Plan del día a 6 capataces.

### 07:05 · Los capataces contestan el plan

_Qué pasó:_ Contestan «Partimos»: Capataz de cerámica, Capataz de cielos, Capataz de pintura, Capataz sanitario, Capataz de tabiquería.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 07:05 | Capataz de cerámica | Cancha Lista | Partimos |  |
| 07:05 | Cancha Lista | Capataz de cerámica | Bien. A las 17:00 te pregunto cómo quedó. |  |
| 07:05 | Capataz de cielos | Cancha Lista | Partimos |  |
| 07:05 | Cancha Lista | Capataz de cielos | Bien. A las 17:00 te pregunto cómo quedó. |  |
| 07:05 | Capataz de pintura | Cancha Lista | Partimos |  |
| 07:05 | Cancha Lista | Capataz de pintura | Bien. A las 17:00 te pregunto cómo quedó. |  |
| 07:05 | Capataz sanitario | Cancha Lista | Partimos |  |
| 07:05 | Cancha Lista | Capataz sanitario | Bien. A las 17:00 te pregunto cómo quedó. |  |
| 07:05 | Capataz de tabiquería | Cancha Lista | Partimos |  |
| 07:05 | Cancha Lista | Capataz de tabiquería | Bien. A las 17:00 te pregunto cómo quedó. |  |

### 08:30 · ¿Partió la cuadrilla?

**Por qué a esta hora:** 08:30 (Tini + 30): solo a quien no contestó el plan del día.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 08:30 | Cancha Lista | Capataz de carpintería | ¿Partió la cuadrilla? Respóndeme «Partimos» o cuéntame el problema en una frase. |  |
| 08:30 | Cancha Lista | Capataz de cielos | Te cuento que llegaron 120 planchas de yeso cartón (pedido PED-01). El cielo del estar 302 ya tiene material y se puede reprogramar (el primer día en que pasa la receta es mañana jueves); la nueva fecha la decide el jefe de terreno. |  |

Línea de tiempo del agente: 08:30 Pregunté «¿Partió la cuadrilla?» a 1 capataz sin respuesta.

### 17:00 · Cierre de jornada

**Por qué a esta hora:** Cierre de jornada (Tfin − 60): una hora antes del término, el capataz todavía está en la obra y recuerda lo que se hizo. Sin este dato no se sabe si mañana puede partir lo que depende de hoy.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 17:00 | Cancha Lista | Capataz de carpintería | ¿Qué se hizo hoy? Me falta saber de las puertas del dormitorio 201, las puertas del dormitorio 202 y las ventanas del estar 202. Puedes contármelo en un mensaje o ir una por una con los botones.<br>1/3 · Las puertas del dormitorio 201: ¿cómo quedaron? | Terminada · Avance parcial · No se hizo |
| 17:00 | Cancha Lista | Capataz de cerámica | ¿Qué se hizo hoy? Me falta saber de la cerámica del baño 201. Puedes contármelo en un mensaje o ir una por una con los botones.<br>La cerámica del baño 201: ¿cómo quedó? | Terminada · Avance parcial · No se hizo |
| 17:00 | Cancha Lista | Capataz de cielos | ¿Qué se hizo hoy? Me falta saber del cielo del dormitorio 301, el cielo del baño 302 y el cielo del pasillo del piso 4. Puedes contármelo en un mensaje o ir una por una con los botones. Del cielo del dormitorio 302 no te pregunto: no partió y ya está anotado por qué.<br>1/3 · El cielo del dormitorio 301: ¿cómo quedó? | Terminada · Avance parcial · No se hizo |
| 17:00 | Cancha Lista | Capataz de pintura | ¿Qué se hizo hoy? Me falta saber de la primera mano del baño 202, la segunda mano del baño 301 y la segunda mano del pasillo del piso 2. Puedes contármelo en un mensaje o ir una por una con los botones. De la primera mano del estar 302 no te pregunto: no partió y ya está anotado por qué.<br>1/3 · La primera mano del baño 202: ¿cómo quedó? | Terminada · Avance parcial · No se hizo |
| 17:00 | Cancha Lista | Capataz sanitario | ¿Qué se hizo hoy? Me falta saber de la red sanitaria del baño 401 y la red sanitaria del baño 402. Puedes contármelo en un mensaje o ir una por una con los botones.<br>1/2 · La red sanitaria del baño 401: ¿cómo quedó? | Terminada · Avance parcial · No se hizo |
| 17:00 | Cancha Lista | Capataz de tabiquería | ¿Qué se hizo hoy? Me falta saber del tabique del estar 401. Puedes contármelo en un mensaje o ir una por una con los botones. Del tabique del dormitorio 401 no te pregunto: no partió y ya está anotado por qué.<br>El tabique del estar 401: ¿cómo quedó? | Terminada · Avance parcial · No se hizo |

Línea de tiempo del agente: 17:00 Cierre de jornada: pregunté a 6 capataces «¿Qué se hizo hoy?».

### 17:02 · El capataz de cielos cierra el día con botones

_Qué pasó:_ Terminada → Terminada → Terminada → Sí, correcto

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 17:02 | Capataz de cielos | Cancha Lista | Terminada |  |
| 17:02 | Cancha Lista | Capataz de cielos | 2/3 · El cielo del baño 302: ¿cómo quedó? | Terminada · Avance parcial · No se hizo |
| 17:02 | Capataz de cielos | Cancha Lista | Terminada |  |
| 17:02 | Cancha Lista | Capataz de cielos | 3/3 · El cielo del pasillo del piso 4: ¿cómo quedó? | Terminada · Avance parcial · No se hizo |
| 17:02 | Capataz de cielos | Cancha Lista | Terminada |  |
| 17:02 | Cancha Lista | Capataz de cielos | Entendí: el cielo del dormitorio 301, terminado; el cielo del baño 302, terminado; el cielo del pasillo del piso 4, terminado. ¿Correcto? | Sí, correcto · Corregir |
| 17:02 | Capataz de cielos | Cancha Lista | Sí, correcto |  |
| 17:02 | Cancha Lista | Capataz de cielos | Gracias, queda registrado. A las 19:30 te confirmo si mañana parte lo tuyo. |  |

### 17:10 · Cierre del resto de las cuadrillas (simulado)

_Qué pasó:_ 10 terminadas, 0 no se hicieron

_(sin mensajes)_

### 17:30 · Foto del día: base semanal + lo que llegó hoy por WhatsApp

**Por qué a esta hora:** 17:30 (Tfin − 30): foto del día: base semanal + lo que llegó hoy por WhatsApp. Programa, stock, órdenes de compra y protocolos se cargan una vez por semana (ESPEC §19); solo si una base tiene más de 8 días se pide a su responsable, dentro de su mensaje de las 18:00.

_(sin mensajes)_

Línea de tiempo del agente: 17:30 Foto del día: base semanal + lo que llegó hoy por WhatsApp · bases al día.

### 18:00 · Revisión de la tarde

**Por qué a esta hora:** 18:00 (Tfin): revisión de la receta de las tareas de mañana a cinco días hábiles; un mensaje por persona, con todo lo suyo junto.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:00 | Cancha Lista | Capataz de cielos | Mañana jueves no puede partir el cielo del dormitorio 401: su tarea previa sigue bloqueada. Para que la cuadrilla no pierda el día, de reserva puedes adelantar el cielo del estar 401. A las 19:30 te confirmo si parte y ahí decides con un botón. |  |
| 18:00 | Cancha Lista | Capataz de pintura | Quedó liberada: mañana jueves parte la primera mano del dormitorio 301 (hay pasta muro: la de la primera mano del estar 302 queda libre hasta que se reprograme). |  |
| 18:00 | Cancha Lista | Jefe de terreno | Hola, jefe de terreno. Actualización de algo que te escalé: cambió un dato y la primera mano del dormitorio 301 (T-030) ya puede partir. |  |

Línea de tiempo del agente: 18:00 Revisé 17 tareas · 13 liberadas · 0 en riesgo · 4 bloqueadas · 0 por confirmar; 18:00 Cambió un dato: liberé 1 restricción sin preguntar a nadie.

### 18:15 · Lista corta

**Por qué a esta hora:** 18:15: el jefe de terreno recibe la lista corta en orden de impacto (lo que se pierde primero).

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:15 | Cancha Lista | Jefe de terreno | Esto es lo que hay que mirar, ordenado por impacto: primero lo que vence antes; a igual plazo, lo que no tiene reserva; después menor holgura, más tareas det… |  |

Línea de tiempo del agente: 18:15 Lista corta al jefe de terreno: 3 problemas en orden de impacto.

### 18:30 · Recordatorio

**Por qué a esta hora:** 18:30: un recordatorio, como máximo, a quien no respondió.

_(sin mensajes)_

### 19:00 · Escalamiento

**Por qué a esta hora:** 19:00: se acabó el plazo; lo no respondido va al jefe de terreno en un solo mensaje.

_(sin mensajes)_

### 19:30 · Corte de la tarde

**Por qué a esta hora:** 19:30: corte. Cada capataz sabe si mañana parte y cuál es su reserva. Después, silencio hasta las 07:00.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 19:30 | Cancha Lista | Capataz de carpintería | Mañana jueves: parten las puertas del baño 201, las ventanas del dormitorio 201 y las ventanas del dormitorio 202. |  |
| 19:30 | Cancha Lista | Capataz de cerámica | Mañana jueves: parte la cerámica del estar 201. |  |
| 19:30 | Cancha Lista | Capataz de cielos | Mañana jueves: no parte el cielo del dormitorio 401 (su tarea previa no está lista). Para que la cuadrilla no pierda el día, en lugar del cielo del dormitori… | Acepto la reserva · Ver otra · Prefiero esperar |
| 19:30 | Cancha Lista | Capataz de pintura | Mañana jueves: parten la primera mano del dormitorio 301 y la segunda mano del pasillo del piso 3. |  |
| 19:30 | Cancha Lista | Capataz de tabiquería | Mañana jueves: parten el tabique del dormitorio 402 y el tabique del estar 402. |  |
| 19:30 | Cancha Lista | Jefe de terreno | Corte de las 19:30. Para mañana jueves sigue abierto:<br>• el cielo del dormitorio 401 (T-029): no parte, su tarea previa no está lista; reserva T-034 propuesta… |  |

Línea de tiempo del agente: 19:30 Corte: 1 tarea de mañana sigue abierta.

### 19:30 · Restricciones del día al corte

**Por qué a esta hora:** Al corte de las 19:30: cada restricción en juego (detectada hoy o que venía sin resolver) queda en una sola situación (liberada por respuesta, escalada, con reserva, vencida o en seguimiento), y se suman las horas de cuadrilla que destrabaron las respuestas.

_Qué pasó:_ 8 en juego (2 detectadas hoy, 6 de días anteriores): 0 liberadas por respuesta, 1 por dato, 2 escaladas, 1 con reserva, 3 vencidas, 1 en seguimiento · 0 tareas liberadas por una respuesta (0,0 HH destrabadas).

_(sin mensajes)_

### 19:32 · Reservas del jueves

_Qué pasó:_ Capataz de cielos: «Acepto la reserva»

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 19:32 | Capataz de cielos | Cancha Lista | Acepto la reserva |  |
| 19:32 | Cancha Lista | Capataz de cielos | Listo: mañana jueves la cuadrilla hace el cielo del estar 401. Queda en el plan y en el registro de la semana; a las 07:00 te mando el plan del día. |  |
| 19:32 | Cancha Lista | Jefe de terreno | El capataz de cielos aceptó la reserva para el cielo del dormitorio 401 (T-029): la cuadrilla hace el cielo del estar 401 (T-034). Si prefieres otra, escríbeme «cambia la reserva del cielo del dormitorio 401». |  |

Línea de tiempo del agente: 19:32 Reserva aceptada: T-034 cubre T-029.

## Jueves 17 de diciembre (salto: resumido)

### 07:00 · Plan del día

**Por qué a esta hora:** 07:00 (Tini − 60): cada capataz recibe su plan del día, con la reserva si hace falta.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 07:00 | Cancha Lista | Capataz de carpintería | Hola, capataz de carpintería. Plan de hoy jueves: parten las puertas del baño 201, las ventanas del dormitorio 201 y las ventanas del dormitorio 202. ¿Parte… | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de cerámica | Hola, capataz de cerámica. Plan de hoy jueves: parte la cerámica del estar 201. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de cielos | Hola, capataz de cielos. Plan de hoy jueves: no parte el cielo del dormitorio 401 (su tarea previa no está lista). En lugar del cielo del dormitorio 401 va t… | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de pintura | Hola, capataz de pintura. Plan de hoy jueves: parten la primera mano del dormitorio 301 y la segunda mano del pasillo del piso 3. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de tabiquería | Hola, capataz de tabiquería. Plan de hoy jueves: parten el tabique del dormitorio 402 y el tabique del estar 402. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |

Línea de tiempo del agente: 07:00 3 restricciones quedaron vencidas: pasó el día de la tarea sin resolverse; 07:00 Plan del día a 5 capataces.

### 16:50 · Cierre de las cuadrillas (simulado)

_Qué pasó:_ 8 terminadas, 0 no se hicieron

_(sin mensajes)_

### 17:00 · Cierre de jornada

**Por qué a esta hora:** Cierre de jornada (Tfin − 60): una hora antes del término, el capataz todavía está en la obra y recuerda lo que se hizo. Sin este dato no se sabe si mañana puede partir lo que depende de hoy.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 17:00 | Cancha Lista | Capataz de cerámica | ¿Qué se hizo hoy? Me falta saber de la cerámica del estar 201. Puedes contármelo en un mensaje o ir una por una con los botones.<br>La cerámica del estar 201: ¿… | Terminada · Avance parcial · No se hizo |

Línea de tiempo del agente: 17:00 Cierre de jornada: pregunté a 1 capataz «¿Qué se hizo hoy?».

### 18:00 · Revisión de la tarde

**Por qué a esta hora:** 18:00 (Tfin): revisión de la receta de las tareas de mañana a cinco días hábiles; un mensaje por persona, con todo lo suyo junto.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:00 | Cancha Lista | Bodeguero | Hola, bodeguero. Una pregunta de conteo para mañana: ¿hay 5 sacos de pasta muro en bodega? Esa contéstamela por escrito: «Sí, están» o «No, hay __». |  |

Línea de tiempo del agente: 18:00 Foto del día: base semanal + lo que llegó hoy por WhatsApp · bases al día; 18:00 Revisé 7 tareas · 5 liberadas · 0 en riesgo · 2 bloqueadas · 0 por confirmar.

### 18:10 · Bodega contesta el conteo

**Por qué a esta hora:** Cada restricción se le pregunta a quien la puede resolver. Si contesta que sí, la regla libera la tarea y le avisa al capataz. Aquí contestan restricciones fuera del relato central: la cuadrilla, el conteo de bodega y el andamio (este último lo libera el propio jefe de terreno contestando su WhatsApp).

_Qué pasó:_ Bodeguero: «Sí, están».

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:10 | Bodeguero | Cancha Lista | Sí, están |  |
| 18:10 | Cancha Lista | Bodeguero | Gracias. Anoté el conteo: 5 sacos de pasta muro a las 18:10. Manda sobre el ERP por 24 horas. |  |

Línea de tiempo del agente: 18:10 Conteo físico: 5 sacos de pasta muro.

### 18:15 · Lista corta

**Por qué a esta hora:** 18:15: el jefe de terreno recibe la lista corta en orden de impacto (lo que se pierde primero).

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 18:15 | Cancha Lista | Jefe de terreno | Hola, jefe de terreno. Esto es lo que hay que mirar, ordenado por impacto: primero lo que vence antes; a igual plazo, lo que no tiene reserva; después menor… |  |

Línea de tiempo del agente: 18:15 Lista corta al jefe de terreno: 2 problemas en orden de impacto.

### 19:00 · Escalamiento

**Por qué a esta hora:** 19:00: se acabó el plazo; lo no respondido va al jefe de terreno en un solo mensaje.

_(sin mensajes)_

### 19:30 · Corte de la tarde

**Por qué a esta hora:** 19:30: corte. Cada capataz sabe si mañana parte y cuál es su reserva. Después, silencio hasta las 07:00.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 19:30 | Cancha Lista | Capataz de pintura | Mañana viernes: no parte la primera mano del baño 302 (falta material). Para que la cuadrilla no pierda el día, en lugar de la primera mano del baño 302 te p… | Acepto la reserva · Ver otra · Prefiero esperar |
| 19:30 | Cancha Lista | Capataz de tabiquería | Mañana viernes: parten el tabique del baño 401 y el tabique del baño 402. |  |
| 19:30 | Cancha Lista | Capataz de cielos | Mañana viernes tu cuadrilla tiene el día libre: no alcanza a media jornada. Te propongo el cielo del pasillo del piso 5 porque es de la bolsa de reservas, es… | Sí, la tomo · No, gracias |
| 19:30 | Cancha Lista | Jefe de terreno | Corte de las 19:30. Para mañana viernes sigue abierto:<br>• la primera mano del baño 302 (T-036): no parte, falta material; reserva TR-01 propuesta<br>Lo demás par… |  |

Línea de tiempo del agente: 19:30 Corte: 1 tarea de mañana sigue abierta.

### 19:30 · Restricciones del día al corte

**Por qué a esta hora:** Al corte de las 19:30: cada restricción en juego (detectada hoy o que venía sin resolver) queda en una sola situación (liberada por respuesta, escalada, con reserva, vencida o en seguimiento), y se suman las horas de cuadrilla que destrabaron las respuestas.

_Qué pasó:_ 4 en juego (0 detectadas hoy, 4 de días anteriores): 0 liberadas por respuesta, 1 escalada, 1 con reserva (1 también escalada), 1 vencida, 1 en seguimiento · 0 tareas liberadas por una respuesta (0,0 HH destrabadas).

_(sin mensajes)_

### 19:31 · Cuadrillas sin carga mañana: trabajo de la bolsa

**Por qué a esta hora:** Ninguna cuadrilla sin carga (ESPEC §17.7): en el corte de las 19:30, si una cuadrilla tiene menos de media jornada mañana (por ejemplo, porque una tarea adelantada dejó un hueco), se le propone trabajo de la bolsa con la misma regla de la reserva. Decide su capataz.

_Qué pasó:_ Se propone TR-06 de la bolsa a Capataz de cielos (CP-0006). Capataz de tabiquería (0,4 jornada) tiene menos de media jornada, pero ninguna tarea de la bolsa pasa la receta: no se le propone nada.

_(sin mensajes)_

### 19:32 · Reservas del viernes

_Qué pasó:_ Capataz de cielos: «Sí, la tomo»; Capataz de pintura: «Acepto la reserva»

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 19:32 | Capataz de cielos | Cancha Lista | Sí, la tomo |  |
| 19:32 | Cancha Lista | Capataz de cielos | Anotado: mañana viernes tu cuadrilla hace el cielo del pasillo del piso 5. |  |
| 19:32 | Capataz de pintura | Cancha Lista | Acepto la reserva |  |
| 19:32 | Cancha Lista | Capataz de pintura | Listo: mañana viernes la cuadrilla hace la segunda mano del pasillo del piso 1. Queda en el plan y en el registro de la semana; a las 07:00 te mando el plan… |  |
| 19:32 | Cancha Lista | Jefe de terreno | El capataz de pintura aceptó la reserva para la primera mano del baño 302 (T-036): la cuadrilla hace la segunda mano del pasillo del piso 1 (TR-01). Si prefi… |  |

Línea de tiempo del agente: 19:32 Reserva aceptada: TR-01 cubre T-036.

## Viernes 18 de diciembre

### 07:00 · Plan del día

**Por qué a esta hora:** 07:00 (Tini − 60): cada capataz recibe su plan del día, con la reserva si hace falta.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 07:00 | Cancha Lista | Capataz de cerámica | Hola, capataz de cerámica. Plan de hoy viernes: parte la cerámica del estar 201. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de cielos | Hola, capataz de cielos. Plan de hoy viernes: parte el cielo del pasillo del piso 5. Va tu reserva aceptada: el cielo del pasillo del piso 5. ¿Parte la cuadr… | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de pintura | Hola, capataz de pintura. Plan de hoy viernes: no parte la primera mano del baño 302 (falta material). En lugar de la primera mano del baño 302 va tu reserva… | Partimos · Tenemos un problema |
| 07:00 | Cancha Lista | Capataz de tabiquería | Hola, capataz de tabiquería. Plan de hoy viernes: parten el tabique del baño 401 y el tabique del baño 402. ¿Parte la cuadrilla? | Partimos · Tenemos un problema |

Línea de tiempo del agente: 07:00 1 restricción quedó vencida: pasó el día de la tarea sin resolverse; 07:00 Plan del día a 4 capataces.

### 16:50 · Cierre de las cuadrillas (simulado)

_Qué pasó:_ 5 terminadas, 0 no se hicieron

_(sin mensajes)_

### 17:00 · PPC de la semana

**Por qué a esta hora:** Viernes 17:00: PPC de la semana (Last Planner) al jefe de obra y al jefe de terreno, con las causas.

_Qué pasó:_ PPC enviado al jefe de obra y al jefe de terreno.

| Hora | De | A | Mensaje | Botones |
|---|---|---|---|---|
| 17:00 | Cancha Lista | Jefe de obra | Hola, jefe de obra.<br>Semana del 14 al 18 de diciembre. Cuenta los compromisos del plan semanal cerrados hasta hoy a las 17:00.<br>PPC de la semana: 82 % (31 de 38). Semana anterior: 62 %.<br>Faltan 4 compromisos del sábado 19: se cierran ese día a las 17:00 y no entran en esta cifra.<br>Por día: lun 14 100 %, mar 15 71 %, mié 16 80 %, jue 17 89 %, vie 18 75 %.<br>Causas de no cumplimiento: tarea previa 3, material 2, protocolo 1, otra 1. La que más pesa es «tarea previa» (43 %).<br>Siguiendo cada tarea previa hasta su causa: material 3, protocolo 2, otra 2.<br>De dónde sale cada causa: 5 las deduje de la restricción registrada, 1 la escribió el capataz en su reporte y 1 sale de la imagen del recinto y de la respuesta del capataz.<br>Trabajo de reserva: 3 tareas de la bolsa de reservas (TR-05, TR-01, TR-06), que no entran al PPC, y 2 tareas del plan adelantadas (T-035, T-034), que sí cuentan porque estaban comprometidas esta semana. 5 reservas aceptadas; las 4 que cubrieron una tarea bloqueada protegieron 33,2 horas de cuadrilla que se habrían perdido; TR-06 llenó un día sin carga.<br>Además, 8 tareas quedaron liberadas por una respuesta antes de partir (52,9 horas de cuadrilla destrabadas).<br>El detalle por tarea y el Pareto están en la pantalla «Semana». |  |
| 17:00 | Cancha Lista | Jefe de terreno | Hola, jefe de terreno.<br>Semana del 14 al 18 de diciembre. Cuenta los compromisos del plan semanal cerrados hasta hoy a las 17:00.<br>PPC de la semana: 82 % (31 de 38). Semana anterior: 62 %.<br>Faltan 4 compromisos del sábado 19: se cierran ese día a las 17:00 y no entran en esta cifra.<br>Por día: lun 14 100 %, mar 15 71 %, mié 16 80 %, jue 17 89 %, vie 18 75 %.<br>Causas de no cumplimiento: tarea previa 3, material 2, protocolo 1, otra 1. La que más pesa es «tarea previa» (43 %).<br>Siguiendo cada tarea previa hasta su causa: material 3, protocolo 2, otra 2.<br>De dónde sale cada causa: 5 las deduje de la restricción registrada, 1 la escribió el capataz en su reporte y 1 sale de la imagen del recinto y de la respuesta del capataz.<br>Trabajo de reserva: 3 tareas de la bolsa de reservas (TR-05, TR-01, TR-06), que no entran al PPC, y 2 tareas del plan adelantadas (T-035, T-034), que sí cuentan porque estaban comprometidas esta semana. 5 reservas aceptadas; las 4 que cubrieron una tarea bloqueada protegieron 33,2 horas de cuadrilla que se habrían perdido; TR-06 llenó un día sin carga.<br>Además, 8 tareas quedaron liberadas por una respuesta antes de partir (52,9 horas de cuadrilla destrabadas).<br>Para preparar la revisión del lunes necesito el programa de la semana siguiente (MS Project, Primavera o Excel). Si cambió algo, oficina técnica puede subir la versión nueva. |  |

Línea de tiempo del agente: 17:00 Viernes 17:00 · PPC de la semana 82 %.

### 17:05 · Paquete de cambios para el programa

**Por qué a esta hora:** Paquete para el programa: solo lo aceptado por una persona. Cancha Lista no escribe en el ERP ni en el programa oficial: la oficina técnica lo importa.

_Qué pasó:_ CSV y XML (MS Project) escritos.

_(sin mensajes)_

## Restricciones: qué pasó con cada una al corte de las 19:30

El software de planificación anota o detecta la restricción; Cancha Lista sale a buscar a quien la resuelve. Cada día cuentan las restricciones en juego: las detectadas ese día y las que venían sin resolver con la tarea todavía por delante. Cada una queda en una sola situación al corte, así que las situaciones suman las en juego.

| Día | En juego (hoy + anteriores) | Liberadas por respuesta | Escaladas | Con reserva | Vencidas | En seguimiento | Tareas liberadas por una respuesta | HH destrabadas |
|---|---|---|---|---|---|---|---|---|
| Martes | 12 (12 + 0) | 5 | 3 | 3 | 1 | 0 | 9 | 59,3 |
| Miércoles | 8 (2 + 6) | 0 (+1 por dato) | 2 | 1 | 3 | 1 | 0 | 0,0 |
| Jueves | 4 (0 + 4) | 0 | 1 | 1 | 1 | 1 | 0 | 0,0 |

**Martes 15 de diciembre.**
- 18:40 · RES-0002 (subcontrato, T-011): la liberó la respuesta de subcontrato de carpintería (puertas y ventanas).
- 18:40 · RES-0003 (subcontrato, T-012): la liberó la respuesta de subcontrato de carpintería (puertas y ventanas).
- 18:40 · RES-0004 (subcontrato, T-013): la liberó la respuesta de subcontrato de carpintería (puertas y ventanas).
- 18:08 · RES-0007 (mano_obra, T-028): la liberó la respuesta de capataz de cerámica.
- 18:20 · RES-0008 (equipo, T-029): la liberó la respuesta de jefe de terreno.
- 18:08 · T-028 queda liberada (restricción resuelta (mano_obra, RES-0007); contestó capataz de cerámica): 24,0 HH.
- 18:08 · T-039 queda liberada (se destrabó su tarea previa; contestó capataz de cerámica): 6,4 HH.
- 18:09 · T-016 queda liberada (tarea previa confirmada por su capataz; contestó capataz de tabiquería): 2,8 HH.
- 18:10 · T-022 queda liberada (tarea previa confirmada por su capataz; contestó capataz eléctrico): 8,0 HH.
- 18:40 · T-011 queda liberada (restricción resuelta (subcontrato, RES-0002); contestó subcontrato de carpintería (puertas y ventanas)): 2,7 HH.
- 18:40 · T-012 queda liberada (restricción resuelta (subcontrato, RES-0003); contestó subcontrato de carpintería (puertas y ventanas)): 2,7 HH.
- 18:40 · T-013 queda liberada (restricción resuelta (subcontrato, RES-0004); contestó subcontrato de carpintería (puertas y ventanas)): 6,4 HH.
- 18:40 · T-026 queda liberada (se destrabó su tarea previa; contestó subcontrato de carpintería (puertas y ventanas)): 3,2 HH.
- 18:40 · T-027 queda liberada (se destrabó su tarea previa; contestó subcontrato de carpintería (puertas y ventanas)): 3,2 HH.
- Con reserva: T-020 (tarea_previa), T-030 (material, también escalada), T-017 (tarea_previa).
- Escaladas al jefe de terreno: T-023 (protocolo), T-036 (material), T-042 (material).
- Vencidas (llegó el día de la tarea sin resolverse): T-004 (material).

**Miércoles 16 de diciembre.**
- Con reserva: T-029 (tarea_previa).
- Escaladas al jefe de terreno: T-036 (material), T-042 (material).
- Vencidas (llegó el día de la tarea sin resolverse): T-020 (tarea_previa), T-023 (protocolo), T-017 (tarea_previa).
- En seguimiento: T-042 (tarea_previa).
- Liberadas por un dato: T-030 (material).

**Jueves 17 de diciembre.**
- Con reserva: T-036 (material, también escalada).
- Escaladas al jefe de terreno: T-042 (material).
- Vencidas (llegó el día de la tarea sin resolverse): T-029 (tarea_previa).
- En seguimiento: T-042 (tarea_previa).

HH destrabadas: trabajadores × 8 h × jornadas del primer día (máximo 1) de cada tarea que una respuesta liberó antes de partir y que no volvió a bloquearse. En la semana (pantalla Semana): 52,9 HH en 8 tareas. Cada tarea se muestra redondeada a un decimal; el total se suma con las cifras sin redondear, así que la suma de la lista puede diferir del total en 0,1.

## Last Planner: PPC de la semana

**Regla (ESPEC §15.7):** Compromisos del plan semanal cumplidos / compromisos del plan semanal. Una tarea del plan adelantada como reserva cuenta en el día en que se hizo; las reservas de la bolsa no entran al PPC y se informan aparte (trabajo de reserva y horas protegidas). Una tarea con diferencia en la imagen sin resolver no cuenta como cumplida.

| Día | Compromisos del plan | Cumplidos | No cumplidos | Por cerrar | PPC | Adelantadas (en el PPC) | Reservas de la bolsa hechas (fuera del PPC) |
|---|---|---|---|---|---|---|---|
| lun 14 | 3 | 3 | 0 | 0 | 100 | 0 | 0 |
| mar 15 | 7 | 5 | 2 | 0 | 71 | 0 | 0 |
| mié 16 | 15 | 12 | 3 | 0 | 80 | 1 | 1 |
| jue 17 | 9 | 8 | 1 | 0 | 89 | 1 | 0 |
| vie 18 | 4 | 3 | 1 | 0 | 75 | 0 | 2 |
| sáb 19 | 4 | 0 | 0 | 4 | — | 0 | 0 |

Pareto de causas: Tarea previa 3 (43 %), Material 2 (29 %), Protocolo 1 (14 %), Otra 1 (14 %).

Pareto por causa raíz: Material 3 (43 %), Protocolo 2 (29 %), Otra 2 (29 %). Cuando la causa inmediata es «tarea previa», se sigue la cadena de dependencias hasta la previa que tuvo un problema propio (su compromiso no cumplido o su restricción sin liberar) y se cuenta esa causa.

| Tarea no cumplida | Día | Causa | Causa raíz | De dónde sale la causa | Detalle |
|---|---|---|---|---|---|
| T-004 | 15-12 | material | material | La escribió el capataz en su reporte | Reporte del capataz: «No partimos el cielo falso del 302: faltó yeso cartón.» |
| T-010 | 15-12 | otra | otra | Imagen del recinto y respuesta del capataz | Quedó en estructura (respuesta del capataz a las 18:03 a la pregunta por la imagen). |
| T-017 | 16-12 | tarea_previa | otra (vía T-010) | Deducida de la restricción registrada | T-010 no está terminada: la imagen de las 17:15 muestra estructura. |
| T-020 | 16-12 | tarea_previa | material (vía T-004) | Deducida de la restricción registrada | Depende del cielo del estar 302 (T-004), que está bloqueada. |
| T-023 | 16-12 | protocolo | protocolo | Deducida de la restricción registrada | El protocolo de instalaciones en tabique no está aprobado: no se puede cerrar. |
| T-029 | 17-12 | tarea_previa | protocolo (vía T-023) | Deducida de la restricción registrada | Depende del tabique del dormitorio 401 (T-023), que está bloqueada. |
| T-036 | 18-12 | material | material | Deducida de la restricción registrada | Pasta muro (saco de 25 kg): se necesitan 8 y quedan 5 libres para el viernes (unidad: saco). 5 en bodega = 5 para el viernes. |

En este ensayo, «la dio el capataz en su cierre de jornada» incluye cierres simulados. El miércoles, el capataz de cielos contesta con botones; los cierres del resto de las cuadrillas ese día, y los del jueves y el viernes, se simulan con una regla fija (la causa es la restricción abierta, la tarea previa o el chequeo de la receta que falla ese día), como si el capataz hubiera respondido.

**Qué cifra es cuál:**

- Semana simulada para mostrar los mecanismos; no es un resultado ni una promesa. De las 31 tareas cumplidas, 10 tienen nombre y código de por qué partieron (8 por una respuesta, 2 por una reserva). El piloto lo mide contra la línea base de la obra (semana 1 solo con cierre).
- 82 % = 31 de 38 compromisos del plan semanal cumplidos (lunes a viernes). Es el PPC.
- 71 % el martes (5 de 7) y 80 % la semana hasta ese momento (8 de 10): lo que muestra la pantalla Semana a las 19:30 del martes en la demo.
- 58 % · 60 % · 62 %: misma regla (plan semanal; esas semanas no tenían reservas de la bolsa).
- 3 tareas de la bolsa ejecutadas como reserva (TR-05, TR-01, TR-06): fuera del PPC. 2 tareas del plan adelantadas (T-035, T-034): sí cuentan en el PPC.
- 33,2 horas de cuadrilla protegidas por las 4 reservas aceptadas que cubrieron una tarea bloqueada (trabajadores × 8 h × min(1, jornadas cubiertas), la misma fórmula de horas-hombre de todo el producto, ESPEC §17.6). Reservas aceptadas en total: 5 (TR-06 llenó un día sin carga y no suma horas protegidas).
- Una tarea del plan adelantada como reserva reordena la semana, no suma trabajo: sus horas protegidas cuentan el día que la cuadrilla habría perdido, y el hueco que deja en su día original se llena con la bolsa de reservas en el corte de las 19:30 (ESPEC §17.7, ver bolsa_sin_carga). En el PPC cuenta una sola vez, el día en que se hizo.
- De las 31 tareas cumplidas del plan, 10 partieron por una respuesta (8) o una reserva (2); cada una con su código en ppc.trazabilidad.
- sáb 19: 4 compromisos del plan por cerrar. El ensayo termina el viernes 18 a las 17:00, antes de ese día: por eso no están en los 38 y entran al PPC cuando se cierre esa jornada.

### ¿De dónde salen esos puntos?

Tareas del plan cumplidas que partieron gracias a una respuesta o a una reserva:

| Día | Tarea | Partió por | Código | Cómo |
|---|---|---|---|---|
| 16-12 | T-011 | respuesta | RES-0002 | restricción resuelta (subcontrato, RES-0002): contestó subcontrato de carpintería (puertas y ventanas) el martes a las 18:40 |
| 16-12 | T-012 | respuesta | RES-0003 | restricción resuelta (subcontrato, RES-0003): contestó subcontrato de carpintería (puertas y ventanas) el martes a las 18:40 |
| 16-12 | T-013 | respuesta | RES-0004 | restricción resuelta (subcontrato, RES-0004): contestó subcontrato de carpintería (puertas y ventanas) el martes a las 18:40 |
| 16-12 | T-016 | respuesta | tarea previa T-009 | tarea previa confirmada por su capataz: contestó capataz de tabiquería el martes a las 18:09 |
| 16-12 | T-022 | respuesta | tarea previa T-005 | tarea previa confirmada por su capataz: contestó capataz eléctrico el martes a las 18:10 |
| 16-12 | T-035 | reserva | CP-0001 | tarea del plan adelantada para cubrir T-020, que no podía partir (cambio CP-0001 aceptado por capataz de pintura) |
| 17-12 | T-026 | respuesta | tarea previa T-011 | se destrabó su tarea previa: contestó subcontrato de carpintería (puertas y ventanas) el martes a las 18:40 |
| 17-12 | T-027 | respuesta | tarea previa T-012 | se destrabó su tarea previa: contestó subcontrato de carpintería (puertas y ventanas) el martes a las 18:40 |
| 17-12 | T-034 | reserva | CP-0004 | tarea del plan adelantada para cubrir T-029, que no podía partir (cambio CP-0004 aceptado por capataz de cielos) |
| 18-12 | T-028 | respuesta | RES-0007 | restricción resuelta (mano_obra, RES-0007): contestó capataz de cerámica el martes a las 18:08 |

## Cambios al programa (propuestos por el agente, decididos por una persona)

| Cambio | Cubre a | Reserva | Para el | Estado | Decidió |
|---|---|---|---|---|---|
| CP-0001 | T-020 | T-035 | 2026-12-16 | aceptado | Capataz de pintura |
| CP-0002 | T-030 | TR-01 | 2026-12-17 | sin efecto (ya no hace falta: la primera mano del dormitorio 301 (T-030) quedó liberada.) | Cancha Lista (agente) |
| CP-0003 | T-017 | TR-05 | 2026-12-16 | aceptado | Capataz de cielos |
| CP-0004 | T-029 | T-034 | 2026-12-17 | aceptado | Capataz de cielos |
| CP-0005 | T-036 | TR-01 | 2026-12-18 | aceptado | Capataz de pintura |
| CP-0006 | — (cuadrilla sin carga) | TR-06 | 2026-12-18 | aceptado | Capataz de cielos |

Archivos para la oficina técnica: `cambios_programa.csv`, `cambios_programa.xml` (CSV para Excel y XML para MS Project). Cancha Lista no escribe en el ERP ni en el programa oficial.

## Fuentes al cierre del ensayo

Programa, stock, órdenes de compra y protocolos se cargan una vez por semana, con los archivos que la obra ya tiene, y están al día si la última carga tiene 8 días o menos (ESPEC §19). Lo que cambia en la semana llega por WhatsApp.

| Fuente | Frecuencia | Estado | Última carga |
|---|---|---|---|
| programa | semanal | al_dia | 2026-12-12 13:05 |
| receta | al partir | al_dia | 2026-11-30 09:00 |
| stock | semanal | al_dia | 2026-12-15 17:30 |
| ordenes_compra | semanal | al_dia | 2026-12-15 17:30 |
| protocolos | semanal | al_dia | 2026-12-14 17:30 |
| avance | diaria, por WhatsApp | al_dia | 2026-12-18 16:50 |
| cuadrillas | diaria, por WhatsApp | al_dia | 2026-12-15 18:08 |
| subcontratos | diaria, por WhatsApp | al_dia | 2026-12-15 18:40 |

Stock sospechoso (escenario del martes 17:50): El martes 15, según el avance se debieron usar 3 artefactos sanitarios y bodega registra 1 salida: revisar.

## Lo que no se pudo ejecutar

- Nada: todas las acciones existieron.
