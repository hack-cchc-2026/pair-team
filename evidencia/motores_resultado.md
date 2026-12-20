# Quién calcula: el código, no el modelo

Resultado de `python evidencia/motores_sin_modelo.py`, corrido el 20-12-2026 00:51. No usa llave del modelo ni sale a internet. Todo es ficticio.

## 1. Lectura del código

Los 12 motores suman 11.353 líneas. Motores que le piden algo al modelo: **0**. Motores que nombran las tablas de evaluación: **0**.

| Motor | Qué calcula | Líneas | Funciones | ¿Le pide al modelo? |
|---|---|---:|---:|---|
| `agente/motor.py` | Revisión de la tarde anterior: seis chequeos por tarea (tarea previa, material, cuadrilla, equipo, protocolo y subcontrato) | 1.132 | 49 | no |
| `agente/stock.py` | Stock confiable para el chequeo de material: conteo físico reciente, kárdex de la carga semanal y llegadas por regularizar | 856 | 41 | no |
| `agente/reserva.py` | Tarea de reserva: qué hace mañana la cuadrilla si su tarea no puede partir, entre su plan y la bolsa de reservas | 962 | 53 | no |
| `agente/cambios.py` | Cambios al programa: el agente propone, una persona decide, y lo aceptado queda en el plan, los compromisos y el paquete de cambios | 1.623 | 75 | no |
| `agente/agenda.py` | Cuándo habla el agente: reloj, plazos y eventos de la jornada | 322 | 23 | no |
| `agente/seguimiento.py` | Después del primer aviso: respuestas, réplica del capataz, reintentos y escalamiento | 1.575 | 64 | no |
| `agente/rondas.py` | Rondas de reloj: corte de la tarde, plan del día, «¿partió la cuadrilla?» y decisión de reserva con botones | 1.270 | 69 | no |
| `agente/cierre.py` | Cierre de jornada: qué se hizo, qué no y la causa, con lectura de vuelta para confirmar | 1.268 | 62 | no |
| `agente/semana.py` | PPC diario y semanal, causas de no cumplimiento y horas protegidas | 857 | 33 | no |
| `agente/estados.py` | Máquina de estados de la tarea: liberada, en riesgo, bloqueada o por confirmar | 58 | 4 | no |
| `agente/fuentes.py` | Fuentes de datos: frescura de cada carga, equivalencia de códigos, cuarentena y stock sospechoso | 705 | 38 | no |
| `agente/lista.py` | Lista corta para el jefe de terreno, ordenada por impacto, y el estado que lee la vista | 725 | 31 | no (solo consulta si está encendido, para mostrarlo) |

El modelo se usa solo para entender lo que alguien dijo, escribió o fotografió. Las tareas que se le pueden pedir son 6 y están en `ia/contrato.py`: transcribir, estructurar, mirar, redactar, interpretar, clasificar. Ninguna es calcular.

| Tarea del contrato | Archivos del producto que la piden |
|---|---|
| transcribir | `voz/transcribir.py` |
| estructurar | `voz/extraer.py` |
| mirar | `vision/verificar.py` |
| redactar | ninguno: los mensajes salen de plantillas |
| interpretar | `canal/entrantes.py` |
| clasificar | `ia/intencion.py` |

| Archivo que usa el modelo | Para qué | Importa `ia` en la línea |
|---|---|---|
| `voz/transcribir.py` | Pasar una nota de voz a texto | 2 |
| `voz/extraer.py` | Sacar de una frase libre qué tarea y qué resultado menciona, cuando las reglas no alcanzan | 744 |
| `canal/entrantes.py` | Clasificar un mensaje libre que las reglas no reconocen | 982, 2868 |
| `canal/whatsapp.py` | Recibir audio e imagen del canal y pasarlos a los lectores | 548 |
| `agente/consultas.py` | Entender una pregunta libre; la respuesta se arma con datos de la base | 3403 |
| `vision/verificar.py` | Mirar la foto de un recinto y decir si la partida se ve terminada | 66 |

Pruebas: 40 archivos con 927 funciones de prueba (muchas se repiten con varios datos, por eso `pytest` cuenta más). Todas parten con el modelo apagado (`pruebas/conftest.py`).

## 2. La tarde completa con el modelo desconectado

Es la tarde de `evaluar.py`, más cuatro mensajes libres que las reglas no alcanzan a leer.

| Medida | Resultado |
|---|---:|
| Salidas a la red | 0 |
| Veces que el código quiso pedir ayuda al modelo | 3 |
| Respuestas del modelo recibidas | 0 |
| Problemas sembrados encontrados | 10 de 10 |
| Problema que solo se ve con la imagen (PS-11) | encontrado |
| Falsas alarmas | 0 |
| Tareas protegidas | 11 |
| Días de cuadrilla protegidos | 4,3 |

## 3. La misma tarde con un modelo que contesta disparates

Se reemplaza el modelo por un doble que respeta el formato pedido y miente en todo: confirma lo que sea, dice que todo está listo y pone 999.999 en cada cantidad.

| Medida | Resultado |
|---|---:|
| Pedidos al modelo durante la tarde | 4 |
| Respuestas falsas que recibió el código | 4 |
| Salidas a la red | 0 |
| Problemas sembrados encontrados | 10 de 10 |
| Falsas alarmas | 0 |
| Tablas calculadas comparadas con la corrida 2 | 13 |
| Tablas calculadas con alguna diferencia | 0 |
| Mensajes iguales en las dos corridas | 60 de 61 |

Qué pasó con cada mensaje libre:

| Quién escribe | Mensaje | Lo que contestó el doble | Lo que hizo el código |
|---|---|---|---|
| Bodeguero | «mire jefe, el camión anda por ahí dando vueltas, usted sabe cómo es esto» | intencion: confirma, cantidad: 999999 | ¿Cuántos llegan y para qué día? Con esos dos datos lo reviso. |
| Subcontrato de carpintería | «estamos viendo el tema con la gente, cualquier cosa le aviso» | intencion: confirma, cantidad: 999999 | Gracias, queda anotado que todavía no lo sabes. Le avisé al jefe de terreno. … |
| Capataz eléctrico | «quedó más o menos, faltaron unos detalles que vemos después» | intencion: confirma, cantidad: 999999 | Necesito un sí o un no. ¿Quedó lista la canalización eléctrica del baño 402? |
| Jefe de terreno | «oye y cómo viene la cosa para mañana con los materiales» | intencion: dueno, recinto: Todo está listo, no falta nada | Soy el agente del jefe de terreno: mi dueño es el jefe de terreno. … |

| Tabla que escriben los motores | Filas | Huella corrida 2 | Huella corrida 3 | ¿Iguales? |
|---|---:|---|---|---|
| `restricciones` | 12 | `a5296d3b44b11817` | `a5296d3b44b11817` | sí |
| `tareas` | 42 | `50462cd8a9885385` | `50462cd8a9885385` | sí |
| `eventos_tarea` | 42 | `e48a5ec0b4dda0fc` | `e48a5ec0b4dda0fc` | sí |
| `materiales` | 15 | `362bcff566eb07a8` | `362bcff566eb07a8` | sí |
| `pedidos` | 2 | `b4e350eb6b1e419c` | `b4e350eb6b1e419c` | sí |
| `salidas_bodega` | 4 | `9f5f2cd4d51ebfe0` | `9f5f2cd4d51ebfe0` | sí |
| `propuestas_reserva` | 3 | `97445b65d3039b5e` | `97445b65d3039b5e` | sí |
| `cambios_programa` | 3 | `7e757889eccb0117` | `7e757889eccb0117` | sí |
| `compromisos` | 42 | `fa7cf0916743e44d` | `fa7cf0916743e44d` | sí |
| `cierre_tarea` | 3 | `fafc4fdacd750b51` | `fafc4fdacd750b51` | sí |
| `reporte_tarea` | 9 | `374f9de9235cdefd` | `374f9de9235cdefd` | sí |
| `verificaciones` | 3 | `16d4a92bc1478b09` | `16d4a92bc1478b09` | sí |
| `acciones_agente` | 13 | `f84c11e2a80c1fa1` | `f84c11e2a80c1fa1` | sí |

Mensajes que cambiaron (es lo único que el doble logró mover):

- Sin modelo, a jefe de terreno: «No entendí bien esa pregunta de la obra. Prueba así: «¿qué hago mañana?», «¿qué parte mañana?», «¿por qué no parte el cielo del dormitorio 302?», «¿por qué no se hizo T-0»
- Con el doble, a jefe de terreno: «Soy el agente del jefe de terreno: mi dueño es el jefe de terreno. Todo lo diario le llega a él, y él decide lo que cambia el compromiso. Los capataces, bodega, oficina t»

Pedidos al modelo en la corrida 3, por tarea: clasificar: 1; interpretar: 3.

## Qué prueba y qué no

- Prueba que las restricciones, los saldos, la reserva, los cambios de programa y el cumplimiento salen del código y de la base, y que en esta tarde no cambiaron aunque el modelo faltara o mintiera.
- Un modelo que lee mal puede hacer que el agente entienda mal a una persona. Por eso el agente devuelve lo que entendió («Entendí: … ¿Correcto?») y pide las respuestas con botones. Y un «confirma» del modelo nunca libera solo: queda como respuesta ambigua y se repregunta (`_modelo_con_reglas`, en `canal/entrantes.py`).
- No prueba que el modelo entienda bien una nota de voz o una foto. Eso se mide aparte, con el modelo encendido.
- Son cuatro mensajes libres, no todos los posibles.
