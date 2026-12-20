# Base del agente contra la carpeta documental simulada

Corrida del 2026-12-19 22:44 · duró 17,8 s · sin red y sin modelos de lenguaje.

La base con la que decide el agente (`schema.sql`, `schema_extra.sql`, `seed.sql`, `seed_extra.sql`, armada en memoria como lo hace `agente/db.py`) se contrastó contra la carpeta documental simulada de la misma obra ficticia (`../obra_simulada`): **6.417 archivos, 1,6 GB**, 2.621 en versión escaneada, 26 generadores.

Regla de este informe: lo que no calza se anota como «no calza», con su detalle. No se ajustó la base, la semilla ni los documentos para que calzaran.

**Resumen: 49 chequeos, 91.775 comparaciones, 62.188 calzan y 29.587 no calzan.**

| Grupo | Chequeos | Revisados | Calzan | No calzan |
| --- | ---: | ---: | ---: | ---: |
| 1. Integridad | 3 | 19.251 | 19.251 | 0 |
| 2. Referencias | 10 | 71.579 | 42.021 | 29.558 |
| 3. Cruces | 27 | 495 | 466 | 29 |
| 4. Lectores sin modelo | 9 | 450 | 450 | 0 |

Cómo leer las referencias (grupo 2): la carpeta cubre la obra completa, desde la obra gruesa, con proveedores, mandante, inspección y cada trabajador. La base del agente guarda solo lo que usa para decidir la semana de terminaciones: 42 tareas del plan y 12 de reserva, 35 recintos, 11 partidas, 15 materiales, 17 personas por rol y 7 empresas. Las referencias que «no calzan» en ese grupo son códigos que existen en la carpeta y que la base no tiene; la nota de cada fila dice de qué familia son.


## 1. Integridad

| Chequeo | Revisados | Calzan | No calzan | Nota |
| --- | ---: | ---: | ---: | --- |
| Archivos del índice que existen en la carpeta | 6.417 | 6.417 | 0 | 1,6 GB en disco, 20 formatos |
| Archivos que pesan lo que dice el índice (bytes exactos) | 6.417 | 6.417 | 0 | El índice suma 1.596.287.511 bytes; en disco hay 1.596.287.511 |
| Archivos en disco que están en el índice | 6.417 | 6.417 | 0 | Sin contar INDICE.csv, README.md ni las carpetas que empiezan con «_» |

## 2. Referencias

| Chequeo | Revisados | Calzan | No calzan | Nota |
| --- | ---: | ---: | ---: | --- |
| Tareas (columna «tareas») que existen en la base | 8.187 | 1.321 | 6.866 | 263 códigos distintos, 42 están en la base. No están: H-… (119 códigos, 6152 referencias), AP-… (102 códigos, 714 referencias). Códigos de la base que ningún documento nombra en esta columna: 12 |
| Recintos (columna «recintos») que existen en la base | 8.576 | 8.576 | 0 | 35 códigos distintos, 35 están en la base |
| Partidas (columna «partidas») que existen en la base | 3.404 | 3.404 | 0 | 11 códigos distintos, 11 están en la base |
| Materiales (columna «materiales») que existen en la base | 2.412 | 2.227 | 185 | 20 códigos distintos, 15 están en la base. No están: OG-… (4 códigos, 156 referencias), OG-HOR-… (1 códigos, 29 referencias) |
| Personas relacionadas (columna «personas») que existen en la base | 20.726 | 6.997 | 13.729 | 101 códigos distintos, 17 están en la base. No están: PER-… (21 códigos, 7082 referencias), TRA-OG-… (33 códigos, 4543 referencias), PER-CAP-… (1 códigos, 783 referencias), TRA-FAC-… (4 códigos, 320 referencias), TRA-ELE-… (2 códigos, 246 referencias), TRA-SAN-… (2 códigos, 227 referencias), TRA-TAB-… (4 códigos, 180 referencias), TRA-CIE-… (3 códigos, 84 referencias), TRA-PIN-… (3 códigos, 83 referencias), TRA-CER-… (3 códigos, 70 referencias), PER-V-… (6 códigos, 69 referencias), TRA-CAR-… (2 códigos, 42 referencias) |
| Autor del documento (columna «autor_id») que existen en la base | 5.728 | 2.208 | 3.520 | 45 códigos distintos, 17 están en la base. No están: PER-… (21 códigos, 3260 referencias), PER-CAP-… (1 códigos, 183 referencias), PER-V-… (6 códigos, 77 referencias) |
| Empresas relacionadas (columna «empresas») que existen en la base | 8.072 | 4.566 | 3.506 | 30 códigos distintos, 7 están en la base. No están: EMP-… (13 códigos, 2248 referencias), EMP-PRV-… (10 códigos, 1258 referencias) |
| Emisor del documento (columna «emisor_id») que existen en la base | 6.276 | 5.093 | 1.183 | 37 códigos distintos, 7 están en la base. No están: EMP-… (13 códigos, 777 referencias), EMP-PRV-… (10 códigos, 380 referencias), EXT-… (7 códigos, 26 referencias) |
| Protocolos PRO-nn nombrados en la columna «documentos» que existen en la base | 48 | 48 | 0 | 24 protocolos distintos; la base tiene 24 |
| Otros documentos nombrados en «documentos» que tienen fila propia en el índice | 8.150 | 7.581 | 569 | Consistencia interna de la carpeta (no usa la base). Sin fila propia: PRT-n (242), OC-n-n (114), REC-n (114), SC-n (99) |

## 3. Cruces

| Chequeo | Revisados | Calzan | No calzan | Nota |
| --- | ---: | ---: | ---: | --- |
| Stock: saldo del kárdex contra el stock de cada material | 15 | 15 | 0 | Kárdex del martes 15, traducido con las equivalencias confirmadas de la base. 1 artículo del kárdex queda fuera: su equivalencia no está confirmada (cuarentena) |
| Stock: «en tránsito» del kárdex contra los pedidos abiertos de la base | 15 | 15 | 0 | Suma de pedidos no recibidos por material |
| Órdenes de compra pendientes contra los pedidos de la base | 12 | 12 | 0 | 2 órdenes; por cada una: material, cantidad, fecha de llegada y atraso. La hora de llegada (PED-01) no está en el archivo: no se cruza |
| Programa R8 (XML de MS Project): UID, nombre, EDT y comienzo de cada tarea | 54 | 54 | 0 | El XML tiene 527 tareas; la base guarda el UID de las del plan semanal y de la bolsa de reservas |
| Programa R8: totales del archivo que guarda la base | 4 | 4 | 0 | Nombre del archivo, UID máximo, tareas y tareas del plan de la semana. El mismo campo del XML trae además 119 tareas H-nnn de semanas anteriores, que la base no guarda |
| Programa R8 contra las tareas de la base: recinto, partida, cantidad, fechas, holgura y cuadrilla | 42 | 42 | 0 | Una tarea calza solo si calzan sus 7 campos. Se cruzan las tareas T-nnn de la semana en curso; las 119 H-nnn de semanas anteriores no están en la base |
| Programa R8: dependencias entre tareas del plan semanal | 22 | 22 | 0 | Vínculos del XML entre dos tareas T-nnn de la semana, contra la tabla de dependencias |
| Equivalencias de tipo «tarea» de la base contra la EDT del programa R8 | 12 | 0 | 12 | Se busca cada código «EDT n.n.n» de la base en el XML, con el mismo nombre. En el R8 las partidas de terminaciones cuelgan de la EDT 9 y llevan el recinto en el nombre |
| Plan semanal S33 contra las tareas: recinto, partida, cuadrilla, cantidad, fecha y estado | 42 | 42 | 0 | La exportación tiene 286 compromisos de 8 semanas; se cruzan los 42 de la semana en curso. Estados: CUMPLIDO=cumplida, BLOQUEADO=bloqueada, EN CURSO=en_ejecucion, PENDIENTE=pendiente |
| Plan semanal S33 contra el registro de compromisos de la base: fecha, cuadrilla y cumplido | 42 | 41 | 1 | Un compromiso por tarea |
| Bolsa de reservas contra las tareas de reserva de la base | 12 | 12 | 0 | Recinto, partida, cuadrilla y cantidad |
| Confirmaciones de cuadrillas y subcontratos (días 16 a 19) contra la base | 18 | 18 | 0 | Requeridos, confirmados y respuesta de la empresa, por cuadrilla y día |
| Disponibilidad de equipos de la semana contra la base | 6 | 6 | 0 | Total, disponibles y nota, por equipo y día |
| Reportes de terreno de la semana contra los reportes de la base | 6 | 6 | 0 | Fecha y hora, transcripción, tarea, avance declarado y causa. El nombre del rol no se cruza (cada sistema lo escribe distinto) |
| PPC: semanas anteriores (comprometidas, cumplidas y causas) y semana en curso | 27 | 25 | 2 | Las causas de la exportación se traducen con su propio catálogo (columna «tipo_base») |
| Protocolos de calidad contra los protocolos de la base: recinto, estado y fecha | 24 | 24 | 0 | La exportación tiene 196 protocolos de toda la obra; la base usa los 24 «PRO-nn» (instalaciones en tabique antes del cierre). Se lee el CSV equivalente a la planilla .xlsx |
| Asistencia: dotación de cada grupo contra los trabajadores de cada cuadrilla de la base | 7 | 7 | 0 | La exportación trae 15 cuadrillas; 8 no están en la base y no se cruzan (CUA-OG-EXC, CUA-OG-MOL, CUA-OG-HOR, CUA-OG-ENF, CUA-OG-JOR, CUA-OG-TEC, CUA-OG-IMP, CUA-FAC) |
| Programación: capacidad de cada recurso contra los trabajadores de cada cuadrilla de la base | 7 | 7 | 0 | La exportación trae 15 cuadrillas; 8 no están en la base y no se cruzan (CUA-OG-EXC, CUA-OG-MOL, CUA-OG-HOR, CUA-OG-ENF, CUA-OG-JOR, CUA-OG-TEC, CUA-OG-IMP, CUA-FAC) |
| Mapa de equivalencias: recintos (código) | 35 | 35 | 0 | El nombre del recinto no se cruza: el mapa le agrega el piso |
| Mapa de equivalencias: partidas (código y nombre) | 11 | 11 | 0 |  |
| Mapa de equivalencias: materiales (código y nombre) | 21 | 15 | 6 |  |
| Mapa de equivalencias: cuadrillas (código y nombre) | 15 | 7 | 8 |  |
| Equivalencias confirmadas artículo de bodega → material contra el mapa de la carpeta | 15 | 15 | 0 | Artículos del mapa que la base no tiene: 6 (70-0011, 70-0012, 70-0021, 80-0011, 80-0012, 90-0001). Las 15 equivalencias «INS-…» de la base vienen de una planilla .xlsx y no se cruzan aquí |
| Imágenes del recinto: capturas de la exportación contra las capturas de la base | 14 | 14 | 0 | Recinto, día, fecha y hora, posición y archivo. La exportación trae segundos; la base guarda hasta el minuto |
| Salidas de bodega de la base contra los movimientos de salida del sistema de bodega | 4 | 4 | 0 | Suma por material y día, para los días que la base registra (2026-12-14) |
| Registro de cargas: los archivos que la base dice haber cargado existen en la carpeta | 7 | 7 | 0 | Cargas por archivo (las que llegan por WhatsApp no tienen archivo) |
| Registro de cargas: filas y filas en cuarentena que declara la base contra el archivo | 6 | 6 | 0 | Sin contar: CAR-0002 «EMI-COS-APU-0001_Analisis_de_precios_unitarios.xlsx» (planilla .xlsx, no se abre con la biblioteca estándar) |

## 4. Lectores sin modelo

| Chequeo | Revisados | Calzan | No calzan | Nota |
| --- | ---: | ---: | ---: | --- |
| Regla de equivalencias a ciegas: artículo del kárdex → material correcto | 16 | 16 | 0 | agente.fuentes.proponer_equivalencia sobre una copia en memoria sin equivalencias previas. Es una propuesta: en el producto la confirma la oficina técnica una vez |
| Regla de equivalencias a ciegas: mismo material y mismo factor que guarda la base | 16 | 16 | 0 | El factor depende de la unidad: el kárdex la abrevia (KG, TIR, PLA) y se le pasa en minúsculas |
| Detección de voz en A_semana_simulada/ogg (OGG): notas que dan «voz» | 5 | 5 | 0 | ffmpeg + numpy; 0,3 min de audio, 0,2 min con voz |
| Detección de voz en A_semana_simulada/wav (WAV): notas que dan «voz» | 5 | 5 | 0 | numpy sobre el PCM; 0,3 min de audio, 0,1 min con voz |
| Detección de voz en B_evaluacion/ogg (OGG): notas que dan «voz» | 92 | 92 | 0 | ffmpeg + numpy; 21,4 min de audio, 9,7 min con voz |
| Detección de voz en B_evaluacion/wav (WAV): notas que dan «voz» | 92 | 92 | 0 | numpy sobre el PCM; 21,4 min de audio, 8,1 min con voz |
| Detección de voz en B_evaluacion/wav_sin_ruido (WAV): notas que dan «voz» | 30 | 30 | 0 | numpy sobre el PCM; 7,0 min de audio, 3,2 min con voz |
| Notas Ogg sin ffmpeg: ninguna nota con voz se descarta como «sin_voz» | 97 | 97 | 0 | Sin ffmpeg el lector no puede afirmar «voz»: solo descarta silencio. Si el códec marca actividad responde «desconocido» y la nota sigue a transcripción. Resultado: 97 «desconocido» |
| Duración de cada nota WAV medida por el lector contra la planilla de la carpeta | 97 | 97 | 0 | Tolerancia declarada: 0,01 s (las dos cifras vienen redondeadas a centésimas) |

## Formatos de la carpeta

| Formato | Archivos | MB |
| --- | ---: | ---: |
| PDF | 4.602 | 1005,0 |
| LAS | 3 | 222,0 |
| IFC | 37 | 94,3 |
| JPG | 85 | 86,2 |
| WAV | 127 | 82,6 |
| DXF | 260 | 62,4 |
| XML | 18 | 10,0 |
| DOCX | 181 | 8,2 |
| XLSX | 405 | 6,5 |
| XER | 9 | 4,1 |
| CSV | 484 | 4,0 |
| OGG | 97 | 3,9 |
| JSON | 26 | 2,5 |
| PNG | 5 | 2,1 |
| SQLITE | 8 | 1,0 |
| PPTX | 8 | 0,6 |
| BCFZIP | 7 | 0,6 |
| MD | 15 | 0,1 |
| TXT | 39 | 0,0 |
| PY | 1 | 0,0 |

## Lo que no calza, con detalle

**Tareas (columna «tareas») que existen en la base** · 6.866 de 8.187
- H-099: 71 referencias
- H-054: 69 referencias
- H-069: 68 referencias
- H-083: 68 referencias
- H-084: 68 referencias
- H-022: 67 referencias
- H-036: 67 referencias
- H-100: 67 referencias
- H-046: 66 referencias
- H-058: 66 referencias
- H-020: 65 referencias
- H-072: 65 referencias
- … y 209 líneas más (las primeras 40 están en el JSON)

**Materiales (columna «materiales») que existen en la base** · 185 de 2.412
- OG-ACE: 124 referencias
- OG-HOR-G25: 29 referencias
- OG-FER: 18 referencias
- OG-AND: 7 referencias
- OG-MOL: 7 referencias

**Personas relacionadas (columna «personas») que existen en la base** · 13.729 de 20.726
- PER-PRV: 1237 referencias
- PER-CAL: 1001 referencias
- PER-ITO: 857 referencias
- PER-CAP-OG: 783 referencias
- PER-ITO2: 661 referencias
- PER-MAN: 440 referencias
- PER-ENF: 389 referencias
- PER-ARQ: 388 referencias
- PER-ADMIN: 386 referencias
- PER-CALC: 278 referencias
- TRA-OG-JOR-01: 270 referencias
- TRA-OG-JOR-02: 267 referencias
- … y 72 líneas más (las primeras 40 están en el JSON)

**Autor del documento (columna «autor_id») que existen en la base** · 3.520 de 5.728
- PER-ADMIN: 712 referencias
- PER-CAL: 625 referencias
- PER-PRV: 533 referencias
- PER-OT2: 410 referencias
- PER-ARQ: 208 referencias
- PER-CAP-OG: 183 referencias
- PER-CALC: 150 referencias
- PER-ADQ: 132 referencias
- PER-TOP: 89 referencias
- PER-PSA: 74 referencias
- PER-PEL: 69 referencias
- PER-LAB: 57 referencias
- … y 16 líneas más (las primeras 40 están en el JSON)

**Empresas relacionadas (columna «empresas») que existen en la base** · 3.506 de 8.072
- EMP-ENF: 675 referencias
- EMP-PRV-HOR: 289 referencias
- EMP-EXC: 233 referencias
- EMP-MAN: 211 referencias
- EMP-TEC: 191 referencias
- EMP-ARQ: 180 referencias
- EMP-PRV-AND: 175 referencias
- EMP-PRV-YES: 166 referencias
- EMP-PRV-FER: 162 referencias
- EMP-CAL: 161 referencias
- EMP-IMP: 147 referencias
- EMP-ITO: 146 referencias
- … y 11 líneas más (las primeras 40 están en el JSON)

**Emisor del documento (columna «emisor_id») que existen en la base** · 1.183 de 6.276
- EMP-ARQ: 205 referencias
- EMP-CAL: 172 referencias
- EMP-PRV-HOR: 95 referencias
- EMP-PSA: 84 referencias
- EMP-PEL: 78 referencias
- EMP-LAB: 57 referencias
- EMP-PRV-YES: 56 referencias
- EMP-PRV-FER: 53 referencias
- EMP-MAN: 47 referencias
- EMP-ITO: 37 referencias
- EMP-PCL: 37 referencias
- EMP-PRV-AND: 37 referencias
- … y 18 líneas más (las primeras 40 están en el JSON)

**Otros documentos nombrados en «documentos» que tienen fila propia en el índice** · 569 de 8.150
- SC-10: 22 referencias
- SC-04: 15 referencias
- SC-07: 9 referencias
- SC-09: 9 referencias
- SC-02: 8 referencias
- SC-03: 8 referencias
- SC-05: 8 referencias
- SC-08: 8 referencias
- SC-01: 6 referencias
- SC-06: 6 referencias
- OC-2026-0002: 3 referencias
- OC-2026-0006: 3 referencias
- … y 195 líneas más (las primeras 40 están en el JSON)

**Equivalencias de tipo «tarea» de la base contra la EDT del programa R8** · 12 de 12
- HOM-016: «EDT 3.1.1» «Tabiquería: estructura metálica»: en el programa R8 la EDT 3.1.1 no existe
- HOM-017: «EDT 3.2.1» «Instalación eléctrica: canalización en tabiques»: en el programa R8 la EDT 3.2.1 no existe
- HOM-018: «EDT 3.2.2» «Instalación sanitaria: red en tabiques»: en el programa R8 la EDT 3.2.2 no existe
- HOM-019: «EDT 3.1.2» «Tabiquería: forro de yeso cartón»: en el programa R8 la EDT 3.1.2 no existe
- HOM-020: «EDT 3.3.1» «Cielos falsos de yeso cartón»: en el programa R8 la EDT 3.3.1 no existe
- HOM-021: «EDT 3.4.1» «Pintura: empaste y primera mano»: en el programa R8 la EDT 3.4.1 no existe
- HOM-022: «EDT 3.5.1» «Revestimiento de piso cerámico»: en el programa R8 la EDT 3.5.1 no existe
- HOM-023: «EDT 3.6.1» «Carpintería: puertas»: en el programa R8 la EDT 3.6.1 no existe
- HOM-024: «EDT 3.6.2» «Carpintería: ventanas de aluminio»: en el programa R8 la EDT 3.6.2 no existe
- HOM-025: «EDT 3.7.1» «Artefactos sanitarios»: en el programa R8 la EDT 3.7.1 no existe
- HOM-026: «EDT 3.4.2» «Pintura: segunda mano»: en el programa R8 la EDT 3.4.2 no existe
- HOM-027: «EDT 3.4.3» «Retape y empaste de cielos»: en el programa R8 la EDT 3.4.3 no existe

**Plan semanal S33 contra el registro de compromisos de la base: fecha, cuadrilla y cumplido** · 1 de 42
- T-028: fecha del compromiso: base='2026-12-18', carpeta='2026-12-17'

**PPC: semanas anteriores (comprometidas, cumplidas y causas) y semana en curso** · 2 de 27
- 2026-S30 (lunes 2026-11-23): causa «cuadrilla»: base=2, carpeta=None
- 2026-S30 (lunes 2026-11-23): causa «mano_obra»: base=None, carpeta=2

**Mapa de equivalencias: materiales (código y nombre)** · 6 de 21
- OG-ACE «Acero de refuerzo en barras, cortado y doblado»: el mapa lo da como código de la base y la base no lo tiene
- OG-AND «Arriendo de andamios de fachada»: el mapa lo da como código de la base y la base no lo tiene
- OG-FER «Ferretería menor y elementos de protección personal»: el mapa lo da como código de la base y la base no lo tiene
- OG-HOR-G25 «Hormigón premezclado G25»: el mapa lo da como código de la base y la base no lo tiene
- OG-HOR-G30 «Hormigón premezclado G30»: el mapa lo da como código de la base y la base no lo tiene
- OG-MOL «Arriendo de moldaje metálico y alzaprimas»: el mapa lo da como código de la base y la base no lo tiene

**Mapa de equivalencias: cuadrillas (código y nombre)** · 8 de 15
- CUA-FAC «Fachada»: el mapa lo da como código de la base y la base no lo tiene
- CUA-OG-ENF «Enfierradura»: el mapa lo da como código de la base y la base no lo tiene
- CUA-OG-EXC «Excavación y movimiento de tierras»: el mapa lo da como código de la base y la base no lo tiene
- CUA-OG-HOR «Hormigón»: el mapa lo da como código de la base y la base no lo tiene
- CUA-OG-IMP «Impermeabilización»: el mapa lo da como código de la base y la base no lo tiene
- CUA-OG-JOR «Jornales y aseo»: el mapa lo da como código de la base y la base no lo tiene
- CUA-OG-MOL «Moldaje»: el mapa lo da como código de la base y la base no lo tiene
- CUA-OG-TEC «Techumbre»: el mapa lo da como código de la base y la base no lo tiene

## Lo que no se cruzó y por qué

- **Conteos físicos de bodega (viernes 11, 17:00) contra el kárdex**: no son comparables: el conteo es lo que se contó a mano y el kárdex es el saldo del sistema; que difieran es justamente lo que el agente revisa.
- **Asistencia diaria (marcas del reloj control) contra la asistencia de cuadrillas de la base**: la exportación de asistencia llega hasta el martes 15 y la base guarda las confirmaciones de los días 16 a 19. No hay un día en común. Sí se cruzó la dotación de cada cuadrilla y las confirmaciones del plan semanal.
- **Planillas .xlsx (registro de protocolos, análisis de precios unitarios, kárdex por artículo, mapa de equivalencias)**: el script usa solo la biblioteca estándar y lo que ya está en requirements.txt, que no abre .xlsx. Se usó el CSV equivalente cuando existe; las recetas del análisis de precios y las equivalencias «INS-…» quedan sin cruzar.
- **PDF, DOCX, planos DXF, modelos IFC, nubes de puntos y fotografías (la mayor parte de los GB)**: se verificó que existen, que pesan lo que dice el índice y que sus referencias apuntan a la base; su contenido no se lee aquí (para eso haría falta un modelo o un lector de cada formato).
- **Itemizado, recetas de materiales y precios de la base**: su fuente en la carpeta son planillas .xlsx y PDF del contrato; no hay exportación CSV o JSON equivalente.
- **Nombres de personas**: la base nombra a las personas por rol y la carpeta usa nombres ficticios; se cruzan solo los códigos.

## Cómo repetirlo

```
python evidencia/validar_obra_simulada.py
```

La carpeta documental no va en el repositorio por su tamaño: se recrea con los generadores y se ubica junto al repositorio (`../obra_simulada`) o se indica con `--carpeta`. Si no está, el script lo dice y muestra este resultado guardado, sin recalcular nada. El detalle completo está en `obra_simulada_resultado.json`.
