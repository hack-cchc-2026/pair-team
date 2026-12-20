<img src="web/img/logo.svg" width="56" alt="Isotipo de Cancha Lista: la esquina de la cancha en una placa amarilla">

# Cancha Lista

**La obra de mañana, lista hoy.**

**PAIR Team** | Hack CChC 2026 | Track 2, Agentes para la obra

> **El software de planificación anota o detecta la restricción; Cancha Lista sale a buscarla.**

Cancha Lista es un agente que vive en el WhatsApp de la obra y trabaja para el jefe de terreno. Hace dos trabajos que hoy hace una persona a punta de teléfono, y los dos pesan lo mismo:

1. **Al cierre de la jornada, recoge lo que se hizo hoy.** Cada capataz cuenta en un mensaje, escrito o hablado, qué terminó, qué avanzó y por qué no se hizo lo que faltó. El agente se lo lee de vuelta para que lo confirme. Lo que se hizo hoy es el dato de entrada de lo que puede partir mañana.
2. **La tarde anterior, deja lista la obra de mañana.** Cruza la receta de cada tarea con los datos, le escribe primero a quien puede resolver lo que falta, insiste una vez, escala si nadie responde y propone una tarea de reserva para que ninguna cuadrilla pierda el día.

Con eso **aprende cada semana**: porcentaje del plan cumplido (PPC) y causas de no cumplimiento, con las mismas seis variables de la receta.

El agente actúa solo en lo suyo: pregunta, insiste, escala, registra y marca cada tarea como *liberada*, *en riesgo*, *bloqueada* o *por confirmar*. Los cambios al programa los propone y los decide una persona con un botón. **No escribe en el ERP ni en MS Project.**

## Las cinco preguntas

| Pregunta | Respuesta |
|---|---|
| **¿Quién es su dueño?** | **El jefe de terreno.** Todo lo diario le llega a él, y él decide lo que cambia el compromiso. Los capataces, bodega, oficina técnica y los subcontratos le contestan al agente por WhatsApp. El jefe de obra recibe el resumen del viernes. |
| **¿Cuándo actúa?** | **La tarde anterior y a primera hora. Nunca de noche.** En este orden: cierre de jornada; revisión de la receta de mañana; lista corta; un recordatorio; un solo escalamiento; corte y reserva. A primera hora: el plan del día y «¿Partió?». Los viernes, el PPC. También cuando alguien escribe o llega un dato. El modelo nunca decide cuándo escribir: lo decide una regla del código. |
| **¿Hasta dónde llega sola?** | **Pregunta, insiste, escala y propone; no cambia el programa.** Sola: revisa las seis variables de cada tarea de mañana, pregunta a quien resuelve, recuerda, escala, libera la restricción cuando la respuesta o el dato lo confirman, ordena por impacto, propone la reserva y lleva el registro de Last Planner. No sola: no reprograma, no compra y no escribe en el ERP ni en MS Project. La reserva la acepta el capataz y la reprogramación la decide el jefe de terreno con un botón. Deja el paquete de cambios (CSV y XML de MS Project) para el planificador. |
| **¿Cómo se corrige?** | **Confirma antes de anotar, y cada cambio queda con quién, cuándo y por qué.** Cada lectura de un audio o texto se confirma («Entendí: … ¿Correcto?», con «Sí, correcto / Corregir»): nada se registra, entra al PPC ni se avisa a otros antes del «Sí, correcto»; sin respuesta, en la revisión de la tarde queda como declarado sin confirmar. Después de confirmar se corrige escribiendo («me equivoqué, el 302 no lo terminamos»): se reabre, se deshace lo que eso liberó y se avisa a quien ya se le había dicho. Ante una diferencia, primero pregunta. Cada restricción liberada guarda quién, cuándo y cómo (respuesta, dato u orden). El jefe de terreno puede cambiar una reserva o reprogramar. Oficina técnica confirma una sola vez los códigos que no calzan. Las causas de cada semana muestran qué revisar primero. |
| **¿Qué necesita para funcionar en una empresa real?** | **WhatsApp y una carga semanal del programa y la bodega. Para partir no hace falta TI.** El número de WhatsApp de la empresa y los teléfonos de los roles. Una carga semanal del programa, el kárdex, las órdenes de compra y los protocolos: archivos que la obra ya tiene. Lo que cambia en la semana llega por WhatsApp. La receta (APU), una vez. Exportaciones automáticas o API de solo lectura son opcionales. Costo variable estimado: menos de US$ 50 por obra al mes. |

## La evidencia, en una mirada

Cuatro afirmaciones y cómo comprobar cada una. Ningún comando pide llave del modelo ni internet.

| Afirmación | Lo que se midió | Comando |
|---|---|---|
| **El código calcula. El modelo solo entiende.** | Doce motores de reglas, 11.353 líneas: ninguno le pide nada al modelo. Con el modelo desconectado, la tarde completa encuentra 10 de 10 problemas sembrados con 0 falsas alarmas. Con un modelo que miente en todo, las 13 tablas calculadas quedan iguales, fila por fila. | `python evidencia/motores_sin_modelo.py` |
| **Se validó contra 1,6 GB de documentos simulados.** | 6.417 archivos de la misma obra ficticia, en 20 formatos. Índice y disco calzan al byte: 19.251 de 19.251. Los cruces de contenido con la base del agente calzan en 466 de 495; los 29 que no calzan están explicados uno por uno. | `python evidencia/validar_obra_simulada.py` |
| **Cada regla tiene su prueba.** | 2.122 pruebas pasan con el modelo apagado. De la batería de conversación, 83 escenarios se ejecutan aquí y pasan. | `pytest -q` |
| **El uso deja datos con etiqueta.** | En la semana del ensayo quedan 14 restricciones clasificadas por variable y por responsable, 29 lecturas confirmadas por quien habló, 47 compromisos con su causa y 6 cambios al programa con quién decidió. | `python evidencia/datos_que_quedan.py` |

El detalle, con lo que calza y lo que no, está en [`evidencia/`](evidencia/LEEME.md). La carpeta documental pesa 1,6 GB y no está en este repositorio: sin ella, el segundo comando muestra el resultado guardado.

## El problema

Una cuadrilla llega en la mañana y no puede partir porque falta la tarea previa, el material, la cuadrilla completa, el equipo, la confirmación del subcontrato o el protocolo. Se descubre cuando el día ya se perdió.

En los edificios en altura de Chile, la desviación promedio de plazo es de 15,9 % (Índice de Productividad en la Construcción, IPLC 2025, CChC y CDT, sobre 74 edificios).

El jefe de terreno se entera tarde y tiene muchos problemas a la vez, sin un orden. Pasa la tarde persiguiendo confirmaciones por teléfono. El capataz sabe cuánto avanzó, pero reportar no le devuelve nada, así que reporta poco y tarde.

En la mentoría del evento, un gerente de una constructora grande insistió en dos ideas que guían el diseño:

- detectar la desviación antes de que termine el día;
- que cada persona que usa el agente reciba algo a cambio.

## Los usuarios y qué gana cada uno

| Usuario (por rol) | Qué hace con Cancha Lista | Qué gana |
|---|---|---|
| **Jefe de terreno** (dueño del agente) | Recibe todo lo diario: la lista corta ordenada por impacto, las diferencias entre lo declarado y la imagen del recinto, lo que nadie respondió en un solo mensaje y el corte de la tarde. Decide las reprogramaciones y puede cambiar una reserva. | Deja de perseguir confirmaciones por teléfono. Llega en la mañana sabiendo qué parte y qué no. Atiende primero lo que más cuesta. |
| **Capataz** | Reporta en un minuto lo que hizo hoy, al cierre de la jornada. Recibe esa misma tarde si mañana parte y a primera hora su plan del día, con la reserva si hace falta. | Su cuadrilla no se queda parada. No tiene que ir a bodega a preguntar. Nunca lo acusan: ante una diferencia, primero le preguntan. |
| **Bodeguero** | Recibe en la revisión de la tarde un solo mensaje con lo que piden las tareas que vienen, con botones «Sí, sale», «No hay» y «No sé», y a veces una pregunta de conteo. | Preguntas concretas en vez de urgencias a primera hora. Prepara el despacho la tarde anterior. |
| **Contacto del subcontrato** | Confirma la tarde anterior con un botón («Sí, vienen», «No vienen», «No sé») si mañana viene su gente. | Sabe con anticipación qué frente le toca y que está libre. |
| **Oficina técnica** | Recibe los protocolos pendientes, las preguntas por datos que faltan (por ejemplo, una receta), la equivalencia de un código nuevo del ERP (una sola vez, con los botones «Sí, es el mismo» / «No») y el archivo de cambios aceptados para cargar en el programa. | Protocolos a tiempo y un programa actualizado con cambios trazables. |
| **Jefe de obra** | Recibe solo el resumen del viernes: PPC de la semana, causas y horas de cuadrilla protegidas. El agente nunca le escribe «por encima» del jefe de terreno. | Ve si la obra cumple lo que promete y por qué no, con datos. |

## La receta: seis variables por tarea

Una tarea de mañana queda **liberada** solo si pasan las seis:

| Variable | Qué se revisa | Fuente | Si falta, a quién le escribe |
|---|---|---|---|
| Tarea previa | Que la tarea de la que depende esté terminada (cierre de jornada y, si importa, una imagen del recinto) | Programa y cierre de jornada | Capataz de la tarea previa |
| Material | Stock esperado (el dato más confiable − lo que gastaron las tareas ya cerradas desde ese dato) + llegadas confirmadas antes de las 07:30 − lo comprometido antes en el plan, en orden de fecha, contra la receta de la partida. Una tarea bloqueada retiene su material hasta que pasa su día sin ejecutarse o el jefe de terreno la reprograma | Kárdex semanal del ERP (en la obra simulada, la carga del martes 17:30), conteos y recepciones avisadas por WhatsApp | Bodeguero |
| Cuadrilla | Trabajadores confirmados contra requeridos, por día | Lo que confirma el capataz: un número por cuadrilla, no asistencia por persona | Capataz |
| Equipo | Equipo disponible ese día (andamio, por ejemplo) | Asignación de equipos | Jefe de terreno |
| Subcontrato | Confirmación de que viene | Confirmación del subcontrato | Contacto del subcontrato |
| Protocolo | Protocolo aprobado antes de cerrar | Planilla de protocolos | Oficina técnica |

Un dato que no existe no libera nada: la tarea queda *por confirmar* y se pregunta. Una partida sin receta de materiales, por ejemplo, va como pregunta a oficina técnica, nunca como «no consume material».

## Cuándo habla el agente

El agente usa tres disparadores: **reloj** (momentos fijos de la jornada), **plazo** (cada restricción tiene uno) y **evento** (alguien escribe o cambia un dato). Los momentos de reloj se cuentan desde el inicio y el término de la jornada de la obra y están en `agente/agenda.py`.

| Momento, en orden | Qué hace |
|---|---|
| Plan del día, a primera hora | A cada capataz, con la reserva si hace falta. Si la reserva de la tarde anterior quedó sin decidir, entra aquí: «tu reserva sigue disponible: ¿la tomas?». Si no parte nada de su cuadrilla, no se le pregunta «¿Parte la cuadrilla?». |
| Al partir la jornada | Un recordatorio de lo que vence en días y quedó sin respuesta ayer. |
| Poco después | «¿Partió la cuadrilla?», solo a quien no contestó. |
| Durante el día | Responde a quien escribe y vuelve a revisar solo lo afectado. |
| **Cierre de jornada** | «¿Qué se hizo hoy?» a los capataces sin reporte. |
| **Foto del día** | La base semanal (programa, kárdex de bodega, órdenes de compra, protocolos) más lo que llegó hoy por WhatsApp (cierres, llegadas, conteos). Si una carga semanal tiene más de 8 días, la pide dentro del mensaje de la revisión de su responsable. |
| Recordatorio del cierre | Uno, al capataz sin cierre. |
| **Revisión de la tarde anterior** | Las seis variables de las tareas que vienen, un solo mensaje por persona. |
| **Lista corta** | Al jefe de terreno, ordenada por impacto. |
| Recordatorio | Uno, como máximo, a quien no respondió. |
| **Escalamiento** | Al jefe de terreno, lo no respondido, en un solo mensaje numerado. Un «no» o un «no sé» escala al tiro. Si el que dice «no» es el propio jefe de terreno, no se escala a nadie: queda en su lista. |
| **Corte** | Cada capataz sabe si mañana parte y decide su reserva con un botón. Lo que venció sin solución queda bloqueado. |
| De noche | Silencio. Lo pendiente sale con el plan del día. |
| Viernes, al cierre | PPC de la semana y causas al jefe de obra y al jefe de terreno. |

**Plazo de una restricción:** el corte del día hábil que deja tiempo de reaccionar (material: días de entrega del proveedor + 1; lo demás, la tarde anterior). Si vence hoy: pregunta en la revisión, recuerda una vez y escala. Si vence en días: pregunta hoy, recuerda al partir la jornada del día hábil siguiente y escala la tarde del plazo.

## Orden de impacto y tarea de reserva

**Lista corta.** Una línea por problema, en este orden, calculado por código: primero lo que **vence antes**; a igual plazo, lo que **no tiene reserva**; después **menor holgura**, **más tareas detrás** y **más horas-hombre en riesgo** (trabajadores × 8 h × jornadas de la tarea, como mucho una jornada por cuadrilla); si todo empata, el código de la tarea. Cada línea dice su plazo, a quién ya se le preguntó y si hay reserva. El modelo de lenguaje no ordena nada.

**Tarea de reserva.** Sale del buffer de trabajo ejecutable del Last Planner: una tarea de la misma cuadrilla que pase la misma receta ese día (solidez), sin saltarse su propia secuencia, en un recinto que nadie ocupa ese día (espacio) y de al menos media jornada. Si hay tareas que pasan todo menos el tamaño, el agente lo dice tal cual («tengo 2 tareas de tu plan que pasan la receta, pero cada una es de menos de media jornada: lo ve el jefe de terreno»). La propone el agente; el capataz la acepta con un botón y el jefe de terreno puede cambiarla. **Reprogramar** una tarea lo decide el jefe de terreno.

**Frente libre (el «espacio», una de las siete precondiciones de una tarea según Koskela, 1999).** En el plan lo garantiza la secuencia: la tarea previa terminada deja libre el frente. Para una reserva, además, se revisa que el recinto esté libre ese día.

## ¿Escribe en el ERP o en MS Project?

No. Es un agente: escribe primero, insiste, escala, registra y cambia el estado de la tarea en su propio tablero. Pero el programa oficial tiene dueño, y un cambio al programa es una decisión de una persona. Cuando alguien acepta una propuesta (una reserva o una reprogramación), se refleja al instante en cuatro lugares:

1. el plan de mañana del agente (el capataz lo recibe en el corte de la tarde y en el plan del día);
2. el registro del Last Planner (la tarea original queda «no cumplida» con su causa; una reserva de la bolsa se informa aparte y no entra al PPC);
3. el paquete de cambios al programa, que se descarga en CSV o en XML de MS Project y oficina técnica carga en su ciclo normal;
4. la bitácora, con quién aprobó, cuándo y por qué.

## ¿Cada cuánto necesita los datos de la obra?

Basta con actualizar una vez a la semana el programa y la bodega, con los archivos que la obra ya tiene. Lo que cambia en la semana lo trae Cancha Lista por WhatsApp, de quien lo sabe: el capataz en el cierre, el bodeguero cuando llega material o cuando se le pide un conteo, la oficina técnica cuando libera un protocolo. Si la obra tiene exportaciones diarias o API, se aprovechan, pero no son requisito.

Entre una carga y la siguiente, el stock esperado es la carga semanal (o el último conteo) más las llegadas avisadas, menos lo que gastaron las tareas ya cerradas y lo comprometido antes en el plan. Los mensajes nombran el dato por su carga («carga semanal del martes…»), nunca como «exportación de hoy».

## Cómo se vincula con Last Planner

| Nivel | Qué hace Cancha Lista |
|---|---|
| Plan maestro y de fases | Lo lee: es el programa. |
| Plan intermedio y análisis de restricciones | Lo ejecuta a diario: revisa la receta de los próximos días según el tiempo de reacción y sale a liberar restricciones. |
| Plan semanal | Mantiene las reservas, arma el plan del día y lo confirma a primera hora. |
| Control y aprendizaje | Recoge el cierre de jornada, calcula el PPC diario y semanal y tipifica las causas con las seis variables. |

En el lenguaje de Last Planner (Ballard, 2000), Cancha Lista mueve cada tarea por sus cuatro niveles: lo que **debería** hacerse (el programa), lo que **puede** hacerse (pasa la receta de seis variables), lo que **se hará** (el compromiso del plan del día, confirmado a primera hora) y lo que **se hizo** (el cierre de jornada del capataz, que alimenta el PPC). La pantalla Semana usa esos mismos cuatro nombres.

No reemplaza la reunión semanal ni al planificador: llega a esa reunión con los datos ya reunidos.

## Principios

- **El modelo entiende lo que la gente escribe, dicta o fotografía; el código decide, calcula y redacta con plantillas; las personas aprueban lo que cambia el compromiso.** Primero las reglas, que no fallan ni tardan. Solo si las reglas no entienden una respuesta escrita, el modelo la interpreta con un tope de 4 segundos; si falla o no responde, el agente repregunta con botones. La demo funciona igual con o sin internet.
- **Nunca se le atribuye a una persona algo que no dijo.** Un «no», «faltó» o «a medias» es la opción negativa; un sí claro, la positiva; cualquier otra cosa se repregunta con botones. Una promesa («se aprueba mañana») no es un «sí», y una confirmación parcial (1 de 2 maestros) no libera.
- **La homologación de códigos la propone el agente** (similitud de nombre y unidad) y la confirma oficina técnica una sola vez.
- **Las personas deciden.** El agente propone. Lo que el modelo entiende no cambia el plan sin pasar por una regla o una confirmación humana: el cierre y cada reporte por texto o audio se leen de vuelta al capataz («Sí, correcto / Corregir») y una reprogramación la aprueba el jefe de terreno.
- **Un solo mensaje por persona y por ronda.** Si a alguien le toca una segunda pregunta, sale cuando contesta la primera. Los mensajes de reloj (plan del día, cierre de jornada, revisión de la tarde) nunca esperan: vencen la pregunta anterior del mismo tema.
- **Cada evento se procesa una sola vez.** Los avisos llevan una clave única, así que un reintento no duplica un bloqueo ni un mensaje.
- **Todo pasa por WhatsApp.** Responder, liberar, aceptar una reserva y cerrar la jornada se hace en el chat. La vista web sirve para ver el estado, mover la demo y aprobar en bloque los cambios al programa. La configuración de la obra (equipo y teléfonos, cuadrillas, carga semanal, receta y confirmaciones) se hace en `/obra`, sin editar archivos.

## Quién calcula: doce motores de reglas

Cada cifra y cada estado que entrega el agente sale de un motor de reglas que lee la base. El modelo de lenguaje no suma, no compara fechas, no decide un estado y no elige a quién escribirle.

| Motor | Qué calcula | Líneas |
|---|---|---:|
| `agente/motor.py` | Revisión de la tarde anterior: seis chequeos por tarea (tarea previa, material, cuadrilla, equipo, protocolo y subcontrato) | 1.132 |
| `agente/stock.py` | Stock confiable para el chequeo de material: conteo físico reciente, kárdex de la carga semanal y llegadas por regularizar | 856 |
| `agente/reserva.py` | Tarea de reserva: qué hace mañana la cuadrilla si su tarea no puede partir, entre su plan y la bolsa de reservas | 962 |
| `agente/cambios.py` | Cambios al programa: el agente propone, una persona decide, y lo aceptado queda en el plan, los compromisos y el paquete de cambios | 1.623 |
| `agente/agenda.py` | Cuándo habla el agente: reloj, plazos y eventos de la jornada | 322 |
| `agente/seguimiento.py` | Después del primer aviso: respuestas, réplica del capataz, reintentos y escalamiento | 1.575 |
| `agente/rondas.py` | Rondas de reloj: corte de la tarde, plan del día, «¿partió la cuadrilla?» y decisión de reserva con botones | 1.270 |
| `agente/cierre.py` | Cierre de jornada: qué se hizo, qué no y la causa, con lectura de vuelta para confirmar | 1.268 |
| `agente/semana.py` | PPC diario y semanal, causas de no cumplimiento y horas protegidas | 857 |
| `agente/estados.py` | Máquina de estados de la tarea: liberada, en riesgo, bloqueada o por confirmar | 58 |
| `agente/fuentes.py` | Fuentes de datos: frescura de cada carga, equivalencia de códigos, cuarentena y stock sospechoso | 705 |
| `agente/lista.py` | Lista corta para el jefe de terreno, ordenada por impacto, y el estado que lee la vista | 725 |

El modelo entra solo para entender lo que alguien dijo, escribió o fotografió. `ia/contrato.py` declara seis tareas y el producto pide cinco: transcribir una nota de voz, estructurar lo que dice, mirar una foto, interpretar una respuesta libre y clasificar una pregunta. La sexta, redactar, no la pide ningún módulo: los mensajes salen de plantillas.

Tres comprobaciones lo respaldan, con `python evidencia/motores_sin_modelo.py`:

1. **Lectura del código.** Ningún motor importa la puerta al modelo.
2. **Modelo desconectado.** La tarde completa de la demo, más cuatro mensajes libres: 0 salidas a la red, 10 de 10 problemas sembrados encontrados y 0 falsas alarmas.
3. **Modelo que miente.** Un doble contesta con el formato correcto y todo falso: confirma lo que sea y pone 999.999 en cada cantidad. El código le preguntó 4 veces. Las 13 tablas que escriben los motores quedaron iguales a las de la corrida sin modelo. De 61 mensajes cambió uno: la respuesta a una pregunta libre.

Un modelo que lee mal puede hacer que el agente entienda mal a una persona. Por eso el agente devuelve lo que entendió y pide las respuestas con botones. Y un «confirma» del modelo nunca libera solo: queda como respuesta ambigua y se repregunta (`_modelo_con_reglas`, en `canal/entrantes.py`).

## Los datos que deja el uso

Cada día en el WhatsApp de la obra deja datos ordenados y con etiqueta. Hoy esos datos se pierden en llamadas y en chats sueltos.

| Dato que queda guardado | Tabla | Quién pone la etiqueta |
|---|---|---|
| Cada restricción: variable de la receta, tarea, responsable, hora en que se detectó, y cómo y cuándo se liberó o venció | `restricciones` | El código, en el momento |
| Cada lectura de voz o texto: lo que el agente entendió y si la persona lo confirmó con «Sí, correcto» | `reportes`, `reporte_tarea`, `cierre_tarea` | Quien habló |
| Cada cambio al programa y cada tarea de reserva: quién lo propuso, quién lo aceptó o rechazó, cuándo y por qué | `cambios_programa`, `propuestas_reserva` | Quien decide |
| Cada compromiso del plan: cumplido o no, y su causa | `compromisos`, `ppc_semanas_anteriores` | Capataz y jefe de terreno |
| Cada acción del agente, con su porqué | `acciones_agente` | El código |

`python evidencia/datos_que_quedan.py` corre la semana del ensayo y cuenta lo que quedó: 14 restricciones por variable y por responsable, con los minutos entre la detección y la respuesta que la liberó; 29 lecturas confirmadas; 47 compromisos con su causa; 6 cambios al programa con su autor. Son respuestas simuladas: muestran la forma de los datos, no el comportamiento de una obra.

**Qué se hace hoy con esos datos.** El PPC de la semana y sus causas, con las mismas seis variables de la receta, y la pantalla Semana.

**Qué permiten más adelante.** Nada de esto está construido:

- **Restricciones más frecuentes.** Con algunas semanas de una obra se sabe qué variable falla más, en qué partida y con qué subcontrato. El agente puede preguntar antes por lo que más falla.
- **Cómo responde y cómo decide cada rol.** Cuánto tarda bodega en contestar, qué reservas acepta el jefe de terreno y cuáles rechaza. Con eso se ajustan los plazos, el orden de las preguntas y la reserva que se propone primero.
- **Entrenar y mejorar el modelo.** Cada lectura que una persona confirmó es un ejemplo con su respuesta correcta, en el español de la obra. Sirven para medir el modelo y, más adelante, para entrenar uno afinado con el lenguaje de cada empresa.

Hoy no se entrena ningún modelo y los datos son de la empresa. Usarlos para eso requiere su autorización. El audio no se guarda: queda la transcripción que la persona confirmó.

## Estado de lo construido

| Parte | Estado |
|---|---|
| Revisión de la tarde anterior: seis variables, restricciones, reservas, lista corta por impacto, recordatorio, escalamiento y corte | Construida y probada con reloj simulado. `python evaluar.py --correr` encuentra los 10 problemas sembrados y el de la verificación (PS-11), con 0 falsas alarmas. Es la evaluación con 10 problemas sembrados + PS-11: 11 tareas cuyo problema se supo la tarde anterior y 4,3 días de cuadrilla en juego. No confundir con las horas-hombre protegidas por reservas de `demo/cifras.json`, que es otra métrica. |
| Cierre de jornada y plan del día | Construidos y probados con reloj simulado. |
| Respuestas escritas sin modelo: sí, no, no sé, cantidades, horas («llega mañana a las 10»), días («van 3 el jueves y 3 el viernes») | Construidas. `pruebas/test_texto_libre.py` prueba 87 casos. |
| PPC de la semana, causas y paquete de cambios al programa (CSV y XML de MS Project) | Construidos y probados. |
| Pruebas automáticas | 2.122 pasan (`pytest -q`, con el modelo apagado); 14 se omiten porque necesitan servicios reales. |
| Batería de 97 escenarios | 83 se ejecutan aquí y pasan (`python -m agente.pruebas pruebas/escenarios_en_vivo/escenarios.json`). Los otros 14 necesitan WhatsApp real, una falla inyectada o una orden del operador: no se ejecutan aquí y no se cuentan como aprobados. |
| Voz por WhatsApp | El modo en vivo (`en_vivo.bat`) admite los tres teléfonos del escenario (capataz de tabiquería, bodega y jefe de terreno). Los demás roles van por el simulador, que entra por el mismo camino (`registrar_entrante`). El canal está probado con mensajes simulados y con Gemini real en llamadas sueltas; `en_vivo.bat verificar` comprueba las credenciales y el número. Para probar el flujo completo hay que enviar una nota de voz desde un teléfono autorizado y comprobar la respuesta. Para ingresar texto manualmente, abre el panel del operador con O. |
| Verificación con imagen: verificada, con diferencia o no verificable | Los resultados de la demo son guardados sobre imágenes ficticias y se rotulan así en la vista. La llamada al modelo con recortes está probada con un modelo simulado. |
| Plantillas de WhatsApp para iniciar conversaciones | Solo `hello_world`, para abrir la ventana de 24 horas. |

## La obra simulada

Todo es ficticio: la obra, las empresas y las personas. El Edificio Mirador es un edificio habitacional de 5 pisos y 10 departamentos, en terminaciones. Tiene 42 tareas en el plan y 10 problemas sembrados con su respuesta correcta conocida. Su esquema y su semilla son [`schema.sql`](schema.sql) y [`seed.sql`](seed.sql); la batería de 97 escenarios (83 ejecutables aquí) está en [`pruebas/escenarios_en_vivo`](pruebas/escenarios_en_vivo/LEEME.md).

Las personas simuladas (bodega si no tiene teléfono vinculado, subcontratos y capataces sin teléfono) contestan desde [`datos/respuestas_simuladas.csv`](datos/respuestas_simuladas.csv). Esas respuestas son inventadas para la demo. Reciben WhatsApp los números de `TELEFONOS_REALES` o los autorizados en la obra en vivo y a los demás el agente les escribe en la bandeja.

Alrededor de esa base se generó documentación simulada de la obra ficticia: contrato, planos, programa y Last Planner, costos, subcontratos, bodega, calidad, prevención, libro de obra, partes diarios, imágenes y notas de voz. Son 6.417 archivos y 1,6 GB, en 20 formatos, hechos con 26 generadores. La base del agente se contrastó contra esa carpeta: 49 chequeos y 91.775 comparaciones, con el resultado en [`evidencia/obra_simulada_resultado.md`](evidencia/obra_simulada_resultado.md). Índice y disco calzan al byte; el stock, las órdenes de compra, el programa en XML de MS Project, el plan semanal y los protocolos calzan con la base. La carpeta cubre la obra completa y la base solo la semana de terminaciones, así que hay referencias que la base no tiene: están contadas y explicadas ahí mismo.

La carpeta pesa 1,6 GB y no está en este repositorio. Lo que el agente necesita para correr está aquí: el esquema, la semilla y la batería de escenarios.

## Probar en local

Requiere Python 3.11 o superior y `venv`. No necesita claves, internet ni teléfonos.

En Windows, doble clic en `iniciar_demo.bat`: reinicia la obra (martes 15 de diciembre, 12:35 simulado), levanta el servidor y abre la configuración de obra. Si la carpeta de arriba tiene un `.env` con la clave del modelo, lo usa sin copiarlo (`CANCHA_ENV_FILE`); `iniciar_demo.bat sin_modelo` corre solo con reglas.

En Linux, Mac o Git Bash:

```bash
bash cancha.sh demo        # crea la obra: martes 15 de diciembre, 12:35 simulado
bash cancha.sh vista       # vista y mando de la demo en http://127.0.0.1:8770 (Escenario en /simulador)
```

En la vista se avanza el reloj y se escribe como cualquier persona de la obra. Lo mismo, por línea de comandos:

```bash
python -m agente.demo avanzar 12:40
python -m agente.demo entrante PER-CAP-TAB "Terminamos los tabiques del 301 y del 302."
python -m agente.demo saltar 18:00      # pasa por cada momento del reloj hasta la revisión de la tarde
python -m agente.demo bandeja           # todos los mensajes
python -m agente.demo stock MAT-PASTA 60   # cambio en vivo: bodega repone y el agente vuelve a revisar
```

Las pantallas de la vista (http://127.0.0.1:8770):

| Dirección | Para qué |
|---|---|
| `/` o `/obra` | Configuración de obra. Empieza por el plan semanal LPS, inventario, órdenes y protocolos. Oficina técnica carga los CSV y edita recetas. Jefe de terreno configura personas, teléfonos, cuadrillas y horarios. Los horarios y los umbrales se guardan y se muestran; el motor todavía corre con sus valores fijos. La selección de rol es local, sin autenticación. |
| `/panel` | Plan de trabajo, actividad del agente y semana LPS. Abre una tarea para revisar sus seis chequeos. En «Más informes» están las demás vistas. |
| `/simulador` | **Proyección oficial.** Mapa a la izquierda y un Android a la derecha. Pulsa P para vincular las tres ventanas de scrcpy y 1, 2 o 3 para elegir el rol. [Preparación y controles](demo/CASOS_EN_VIVO.md). |
| `/escenario` | Mapa sin celular. M alterna entre mapa y chats, y O abre el panel del operador. |

Para medir al agente y correr las pruebas:

```bash
python evaluar.py --correr             # marcador contra los problemas sembrados
bash cancha.sh escenarios              # la batería de 97 escenarios (83 ejecutables aquí)
bash cancha.sh pruebas                 # pruebas automáticas (con el modelo apagado)
```

## Conectar WhatsApp

Las claves viven solo en `.env.whatsapp` (o en `.env`), fuera de Git. En Windows, `en_vivo.bat` hace todo: comprueba el token con Meta, prepara una obra propia para la demostración en vivo (`.local/envivo.db`) y abre el webhook, el túnel y la vista.

1. En `.env.whatsapp`: las variables `WHATSAPP_*` de la app de Meta (token permanente de un usuario del sistema, no el temporal), `TELEFONOS_REALES=PER-CAP-TAB:569...,PER-BOD:569...,PER-JT:569...` con los teléfonos de prueba (máximo 5) y `CANAL=whatsapp`.
2. **Aislamiento.** `CANAL`, `TELEFONOS_REALES` y `DESTINO_LISTA` de `.env.whatsapp` solo valen con `CANCHA_EN_VIVO=1`, que fija `en_vivo.bat`: la demo normal, las pruebas y los ensayos nunca escriben a un teléfono real. La lista corta se dirige al jefe de terreno (`PER-JT`). El canal solo escribe a números configurados o autorizados en la obra y no contesta a números ajenos (el número de prueba de Meta puede estar compartido con otra app).
3. `en_vivo.bat verificar` comprueba el token y el número sin enviar mensajes; `en_vivo.bat apertura` envía la plantilla `hello_world` a cada teléfono registrado. `en_vivo.bat` levanta el webhook (puerto 8766), el túnel de Cloudflare solo hacia el webhook y la vista; en la ventana del túnel aparece la URL. En Meta, configura el webhook con esa URL y `WHATSAPP_VERIFY_TOKEN`, y suscribe el campo `messages`. Con `CLOUDFLARE_TUNEL_TOKEN` el túnel usa un dominio fijo y la URL no cambia. Con bash: `export CANCHA_EN_VIVO=1` y luego `bash cancha.sh whatsapp verificar`, `bash cancha.sh whatsapp` y `bash cancha.sh tunel`.
4. Cada teléfono escribe «hola» al número de prueba: WhatsApp solo permite escribir libremente dentro de las 24 horas siguientes al último mensaje de la persona. Lo que no se pueda entregar queda en la bandeja.
5. Para proyectar, abre `/simulador`. Pulsa `P` para vincular las ventanas y `O` para preparar la historia y elegir el avance automático o manual. También se puede hacer por consola: `python -m agente.demo caso historia` y `python -m agente.demo momento`. La guía [`demo/CASOS_EN_VIVO.md`](demo/CASOS_EN_VIVO.md) dice, para cada momento, qué decir, qué responde el agente (texto real), qué otros mensajes salen y cuál es el plan B.

Límites de WhatsApp que el canal respeta: un mensaje cada 6 segundos por usuario, hasta 3 botones de 20 caracteres, el enlace del audio vence a los 5 minutos y el webhook valida la firma y descarta mensajes repetidos. Fuera de la ventana de 24 horas los envíos fallan con el error 131047: el agente abre la ventana con la plantilla `hello_world` y deja el mensaje en la bandeja.

## Privacidad

- La obra, las empresas y las personas de este repositorio son ficticias. No hay datos personales reales.
- Las claves y los teléfonos reales viven solo en `.env` y `.env.whatsapp`, fuera de Git. Las pantallas muestran los números enmascarados («···1234»).
- Al modelo (Gemini por API) va solo lo necesario para entender un mensaje:
  - el audio, para transcribirlo;
  - el texto del mensaje y, si responde a una pregunta del agente, esa pregunta;
  - el recorte de una imagen con su pregunta;
  - para leer un cierre, las tareas del día de quien escribe.

  Nunca una base completa: ni el programa, ni el kárdex, ni los precios, ni la bitácora.

  El audio no se guarda. `demo/registro_ia.csv` anota tiempo y tokens de cada llamada, no su contenido.
- Para una obra real:
  - usar el nivel de pago de la API, porque en el gratuito el proveedor puede usar el contenido para mejorar sus productos;
  - avisar a los trabajadores qué se registra y para qué;
  - poner login en `/obra`;
  - borrar la base y los teléfonos al terminar.

  En Chile rige hoy la Ley 19.628. La Ley 21.719 entra en vigencia el 15 de octubre de 2027.

## Imágenes del recinto (banco de prueba en Blender)

El producto no usa un modelo 3D: trabaja con imágenes del recinto. Para probar la verificación con imagen, el equipo modeló en Blender el piso 3 del edificio ficticio y lo fotografió en dos días de obra. Cada imagen se recorta en perspectiva sobre la cara que importa (`vision/recortes.py`, `vision/recortes.csv`) y al modelo se le hace una pregunta de sí, no o no sé por partida. El modelo no conoce lo que declaró el capataz: una función compara ambas cosas, y el texto que lee la persona sale de una plantilla del código.

```bash
python -m vision.medir                 # pares del piso 3, tres corridas cada uno, más el caso B
python -m pruebas.probar_ia            # las tareas del modelo, con tiempos
python -m pruebas.medir_conversacion   # aciertos por intención y «confirma» mal leídos
```

`vision/medir.py` y `evaluar.py` son los únicos archivos que leen la verdad del terreno y los problemas sembrados; el agente nunca los lee, y una prueba lo comprueba. Sin las imágenes o sin clave, estos scripts lo dicen y terminan: no inventan resultados.

## Arquitectura

| Pieza | Archivo |
|---|---|
| Base de datos de la obra (SQLite, transacciones) y reloj simulado | `agente/db.py`, `schema.sql`, `seed.sql` |
| Seis chequeos, restricciones y revisión de la tarde anterior | `agente/motor.py` |
| Agenda: horas fijas, plazos y próximo toque | `agente/agenda.py` |
| Cierre de jornada, plan del día, corte y reservas aceptadas | `agente/cierre.py`, `agente/rondas.py` |
| Stock confiable: conteos, recepciones por regularizar | `agente/stock.py` |
| Tarea de reserva, cambios al programa, semana (PPC) y fuentes de datos | `agente/reserva.py`, `agente/cambios.py`, `agente/semana.py`, `agente/fuentes.py` |
| Estados de las tareas y quién puede cambiarlos | `agente/estados.py` |
| Seguimiento, escalamiento, réplica y reloj | `agente/seguimiento.py` |
| Herramientas del agente (avisar, preguntar, escalar, registrar) | `agente/herramientas.py` |
| Mensajes: plantillas en español de obra | `agente/avisos.py`, `agente/textos.py` |
| Lista corta por impacto y estado para la vista | `agente/lista.py` |
| Consultas y órdenes de las personas | `agente/consultas.py` |
| Mando de la demo, reportes del guion, ensayo y batería de escenarios | `agente/demo.py`, `agente/guion.py`, `agente/ensayo.py`, `agente/pruebas.py` |
| Configuración de la obra (`/obra`) y línea de tiempo del agente | `agente/configuracion.py`, `agente/bitacora.py` |
| Canales: bandeja, WhatsApp, Telegram (plan B), túnel y personas simuladas | `canal/` |
| Voz: transcripción y extracción de reportes | `voz/` |
| Imagen: recortes, verificación y medición | `vision/` |
| Una sola puerta al modelo, con límite de tiempo y registro de gasto | `ia/` |
| Evidencia que se puede repetir: quién calcula, validación contra la carpeta documental y datos que deja el uso | `evidencia/` |
| Configuración, panel, escenario Wi-Fi y mando de la demo | `agente/servidor.py`, `web/` |

## Herramientas

- **Lenguaje y servidor:** Python 3.11 o superior, FastAPI, Uvicorn, Pydantic, httpx, NumPy y Pillow.
- **Datos:** SQLite en modo WAL y archivos locales.
- **Modelos del agente:** Gemini por API, configurables en `.env`. Cada llamada se registra en `demo/registro_ia.csv` con tiempo y tokens.
- **Mensajería:** WhatsApp Cloud API de Meta, con un túnel de Cloudflare para el webhook.
- **Audio:** antes de transcribir, `ia/audio.py` revisa que la nota traiga voz. Un audio en silencio o con solo ruido no llega al modelo, y el agente pide repetirlo. Las notas de WhatsApp (Ogg/Opus) se revisan con ffmpeg si está instalado; es opcional.
- **Simulación:** Blender con Cycles.
- **Interfaz:** HTML, CSS y JavaScript nativos.

## Uso de IA y trabajo previo

Herramientas de IA usadas en el desarrollo: Claude Code y Gemini.

El código se escribió durante la Hack y no reutiliza desarrollos anteriores de PAIR.cl. Las texturas y los modelos de terceros que se agreguen se declararán aquí, con su origen y su licencia.
