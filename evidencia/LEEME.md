# Evidencia

Tres comprobaciones que cualquiera puede repetir. Ninguna pide llave del modelo, ninguna sale a internet y ninguna toca la base de la demo: cada una trabaja en una base propia dentro de `.local/evidencia/`.

| Qué se comprueba | Comando | Tarda | Resultado guardado |
|---|---|---:|---|
| Los cálculos los hace el código, con doce motores de reglas. El modelo no calcula. | `python evidencia/motores_sin_modelo.py` | 10 s | [`motores_resultado.md`](motores_resultado.md) |
| La base con la que decide el agente calza con la carpeta documental simulada de 1,6 GB. | `python evidencia/validar_obra_simulada.py` | 18 s | [`obra_simulada_resultado.md`](obra_simulada_resultado.md) |
| Una semana de uso deja datos con etiqueta: restricciones, respuestas, lecturas confirmadas y decisiones. | `python evidencia/datos_que_quedan.py` | 20 s | [`datos_resultado.md`](datos_resultado.md) |

Cada resultado tiene también su `.json`, con el detalle completo.

Todo es ficticio: la obra, las empresas, las personas y las cifras.

## 1. Quién calcula

`motores_sin_modelo.py` hace tres cosas:

1. **Lee el código.** Recorre los doce motores (11.353 líneas) y anota si importan el paquete `ia`, que es la única puerta al modelo. Resultado: ninguno le pide nada al modelo. Uno solo (`agente/lista.py`) consulta si el modelo está encendido, para mostrarlo en la pantalla.
2. **Corre la tarde completa con el modelo desconectado.** Es la tarde de `evaluar.py`, más cuatro mensajes libres que las reglas no alcanzan a leer. Resultado: 0 salidas a la red, 0 respuestas del modelo, 10 de 10 problemas sembrados encontrados, 0 falsas alarmas.
3. **Corre la misma tarde con un modelo que miente.** Un doble responde con el formato correcto y todo falso: confirma lo que sea y pone 999.999 en cada cantidad. El código le preguntó 4 veces. Resultado: las 13 tablas que escriben los motores quedaron iguales, fila por fila, a las de la corrida sin modelo. De 61 mensajes cambió uno: la respuesta a una pregunta libre del jefe de terreno, porque el doble eligió mal el tema.

Lo que no prueba: que el modelo entienda bien una nota de voz o una foto. Eso se mide con el modelo encendido, y cada lectura la confirma la persona antes de anotarse.

## 2. La carpeta documental simulada

Alrededor de la base del agente se generó la documentación de la misma obra ficticia, con 26 generadores: contrato, planos, programa, costos, subcontratos, bodega, calidad, prevención, libro de obra, partes diarios, imágenes, notas de voz y las exportaciones de ocho sistemas. Son **6.417 archivos y 1,6 GB**, en 20 formatos; 2.621 están en versión escaneada.

`validar_obra_simulada.py` contrasta esa carpeta con la base. Hizo 49 chequeos y 91.775 comparaciones:

| Grupo | Revisados | Calzan | No calzan |
|---|---:|---:|---:|
| Integridad: cada archivo del índice existe y pesa lo que dice, y no sobra ninguno | 19.251 | 19.251 | 0 |
| Cruces de contenido: stock, órdenes de compra, programa en XML de MS Project, plan semanal, protocolos, cuadrillas, equipos, reportes | 495 | 466 | 29 |
| Lectores del producto sin modelo: equivalencia de códigos y detección de voz en 224 notas | 450 | 450 | 0 |
| Referencias del índice a códigos de la base | 71.579 | 42.021 | 29.558 |

Lo que no calza, dicho tal cual:

- **Referencias (29.558).** La carpeta cubre la obra completa, desde la obra gruesa, con proveedores, mandante y cada trabajador. La base del agente guarda solo la semana de terminaciones: 42 tareas, 35 recintos, 11 partidas, 15 materiales y 17 roles. Recintos, partidas y protocolos calzan al 100 %; tareas, personas, empresas y materiales calzan solo en lo que es de esa semana.
- **Equivalencias de tipo «tarea» (12).** Los códigos de EDT que guarda la base para ese tipo no son los del programa R8. Las de artículo de bodega a material calzan 15 de 15.
- **Mapa de equivalencias (14).** Seis materiales y ocho cuadrillas de obra gruesa y fachada que la base no tiene.
- **Un compromiso (1).** La tarea T-028 va el 17 y el 18; el plan exportado anota el 17 y la base el 18.
- **Causas del PPC (2).** La base llama «cuadrilla» a la causa que el catálogo de la carpeta llama «mano de obra». El número es el mismo.

No se ajustó la base ni los documentos para que calzaran.

La carpeta pesa 1,6 GB y no está en este repositorio. El script la busca en `../obra_simulada` o donde diga `--carpeta`. Si no la encuentra, lo dice y muestra el resultado guardado, sin recalcular.

Las fotos y las notas de voz de esa carpeta se generaron con IA y cada archivo lo declara.

## 3. Los datos que deja el uso

`datos_que_quedan.py` corre la semana del ensayo (martes a viernes, respuestas simuladas) y cuenta lo que quedó guardado. En esa semana: 108 mensajes del agente, 33 respuestas, 14 restricciones clasificadas por variable y por responsable, 29 lecturas de cierre confirmadas con «Sí, correcto», 47 compromisos con su estado y su causa, 6 cambios al programa con quién decidió, y 42 acciones del agente con su porqué.

Son respuestas simuladas: muestran la forma de los datos, no el comportamiento de una obra. Qué se puede hacer con ellos está en el [README](../README.md#los-datos-que-deja-el-uso).
