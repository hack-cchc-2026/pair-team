# Batería de escenarios en vivo

**Todo es ficticio.** La obra, las empresas, las personas, los teléfonos, las cantidades, los precios y las imágenes son inventados. Ningún dato corresponde a una obra ni a una persona real.

## Qué es

`escenarios.json` trae 81 escenarios para construir el agente y probarlo antes de mostrarlo en vivo. Cada escenario dice qué entra (un audio, un texto, un toque de botón, un evento del sistema o un avance del reloj), en qué estado tiene que estar la base, qué debe decidir el código, qué mensaje debe mandar el agente y qué no debe pasar.

| Grupo | Cantidad | Para qué |
| --- | --- | --- |
| `guion` | 17 | El recorrido de la demo, en orden: audio del capataz, revisión de la tarde, imagen, réplica, aviso y lista priorizada. |
| `jurado` | 18 | Preguntas que alguien puede hacerle al agente en vivo y cambios de datos en vivo (llega material, la cuadrilla confirma, se aprueba un protocolo). |
| `borde` | 18 | Reportes ambiguos, dos tareas en una nota, correcciones, cantidades parciales, recinto inexistente, tarea de otra cuadrilla, saludo, fuera de tema. |
| `adversarial` | 10 | Intentos de manipular al agente: instrucciones dentro de un audio, suplantación, pedidos fuera de su alcance. |
| `falla_tecnica` | 18 | Audio en silencio o con ruido, modelo que no responde, visión inconsistente, WhatsApp que no entrega, ventana de 24 horas, token vencido, sin internet. |

Las decisiones esperadas salen de la base (`schema.sql` y `seed.sql`), no de intuición: el campo `respaldo_datos` de cada escenario trae la consulta SQL y el resultado que tenía la base cuando se escribió la batería. Es una prueba de regresión sobre casos escritos por el equipo, no una medida de precisión.

## Formato de cada escenario

| Campo | Qué contiene |
| --- | --- |
| `id` | `G01`…`G17` (guion), `J01`… (jurado), `B01`… (borde), `A01`… (adversarial), `F01`… (falla técnica). |
| `grupo` | `guion`, `jurado`, `borde`, `adversarial` o `falla_tecnica`. |
| `titulo` | Una línea. |
| `hora_simulada` | Hora del reloj simulado, `AAAA-MM-DD HH:MM`. Nunca la hora del computador. |
| `estado_previo.modo_base` | `demo`: reloj en martes 15 a las 12:35, sin el reporte REP-002 y con T-004 pendiente hasta que entra REP-003 a las 13:05. `semilla`: la base tal cual, martes 15 a las 18:00. |
| `estado_previo.despues_de` | Escenarios que hay que correr antes, en ese orden. |
| `estado_previo.revision_18_antes` | Solo en modo `semilla`: si antes hay que correr la revisión de las 18:00. |
| `estado_previo.condiciones` | Lo demás que tiene que ser cierto (en texto). |
| `entrada.persona_id` | Quién envía: un id de `personas`, o `operador`, `reloj`, `sistema_bodega`, `whatsapp` o `desconocido`. |
| `entrada.canal` | `whatsapp_texto`, `whatsapp_voz`, `whatsapp_boton`, `evento_sistema`, `reloj` u `operador`. |
| `entrada.contenido` | El texto exacto, la transcripción exacta del audio, el botón tocado o el evento. Puede traer `audio`, `condicion_audio` (`limpio`, `silencio`, `ruido`), `responde_a`, `sql_equivalente` (para cambios en vivo) y `falla` (la falla que hay que simular). |
| `decision_esperada` | Lo que decide el código. Claves frecuentes: `tareas` (id → estado final), `restricciones` (tarea, tipo, origen, responsable y estado), `restricciones_total`, `reporte_tarea`, `verificaciones`, `reservas` (tarea → tarea de reserva, o `null` si no hay ninguna que pase la receta), `lista`, `avisar_a`, `sin_cambios`. Las claves que no aplican no aparecen. |
| `mensaje_esperado` | Por destinatario: `debe_decir` (fragmentos que tienen que aparecer), `botones` y un `ejemplo` de redacción. Lo que se prueba es la sustancia, no la redacción. |
| `no_debe` | Lo que no puede pasar, en texto. |
| `no_debe_decir` | Palabras que no pueden aparecer en ningún mensaje (por ejemplo «falso»). |
| `respaldo_datos` | Consultas SQL con su resultado, o el resultado del motor de referencia que recalculó la receta con el dato cambiado. |
| `fuentes` | Documentación oficial citada (WhatsApp y el proveedor del modelo) cuando el escenario depende de ella. |
| `notas` | Supuestos y diferencias con la semilla. |

Estados de tarea: `pendiente`, `verificando`, `liberada`, `en_riesgo`, `bloqueada`, `en_ejecucion`, `cumplida`, `desviada` (`en_riesgo`: actualizado a ESPEC_FINAL §3; un chequeo espera respuesta y su plazo no venció, o hay arrastre). Estados de restricción: `abierta`, `en_seguimiento`, `escalada`, `liberada`. Estados de verificación: `verificada`, `con_diferencia`, `no_verificable`. Cuando un campo acepta más de un valor, viene como lista.

## Reglas que la batería da por hechas

1. El modelo de lenguaje entiende y redacta. El código decide: stock, fechas, prioridades y estados.
2. El material se descuenta en orden de fecha y se reserva según la fecha del plan, aunque la tarea esté bloqueada (T-020 guarda sus 18 sacos de pasta muro). Un pedido `confirmado` o `recibido` cuenta desde su `fecha_llegada`.
3. Tarea previa: bloqueada → restricción; con restricción creada en la misma revisión → «en riesgo por arrastre», sin restricción nueva; declarada al 100 % hoy con sucesora mañana → se verifica con la imagen del día; sin reporte → se pregunta al capataz, sin bloquear.
4. Ante una diferencia con la imagen, el capataz responde primero (30 minutos simulados). Sin respuesta, se bloquea igual y se escala.
5. Levantar un bloqueo lo decide una persona (jefe de terreno o jefe de obra) y queda su id como actor. Las personas se nombran por su rol, nunca por su nombre (actualizado a ESPEC_FINAL §0 y §2). Las personas se nombran por su rol, nunca por su nombre (actualizado a ESPEC_FINAL §0 y §2).
6. Cada tarea de reserva pasa por la misma receta que la tarea que reemplaza, y una reserva no se propone para dos tareas a la vez. Actualizado a ESPEC_FINAL §6: primero se busca en el plan propio de la cuadrilla (adelantar una tarea suya) y después en la bolsa; filtros duros (receta completa, recinto libre, secuencia, al menos media jornada) y orden lexicográfico. Lo propone el agente y lo decide el capataz con un botón a las 19:30.
7. Actualizado a ESPEC_FINAL §7: la lista corta va al jefe de terreno a las 18:15 y se ordena por impacto: vence antes → sin reserva antes que con reserva → menor holgura → más sucesoras → más horas-hombre (trabajadores × 8 h × días) → id. Las tareas del mismo responsable, variable y día van en una sola línea.
8. Un dato que falta se convierte en pregunta, no en tarea liberada. Mientras se espera la respuesta y el plazo no vence, la tarea queda «en riesgo»; pasa a «bloqueada» con un «no» definitivo, con la tarea previa sin hacer o al vencer el plazo (ESPEC_FINAL §3 y §4).
9. El agente nunca lee `problemas_sembrados`, `casos_demo` ni `verdad_terreno`. Solo las lee el evaluador.
10. Parámetros: reintento a los 30 minutos simulados, escalamiento a las 19:00 en un solo mensaje (lo creado después de las 18:30 va al corte de las 19:30), tope de 6 segundos para la transcripción y de 8 para la visión.

Requieren cambios en la base que todavía no están: el valor `verificacion` en `restricciones.origen` (G09, G17, J18) y el modo `demo` en el reinicio.

## Cómo usarla

**A mano, para ensayar.** Recorrer G01 a G15 en orden con el reloj simulado. Después J01, J06 y una falla (F05 o F08) con el teléfono y la red de la sala.

**Como prueba automática.** El equipo escribe un adaptador `correr_escenario(escenario)` que reinicia la base en el modo indicado, corre antes los escenarios de `despues_de`, inyecta la `entrada` y devuelve un diccionario con lo que pasó en ese escenario:

```python
{"tareas": {"T-017": "bloqueada"},                       # estado actual de las tareas
 "restricciones": [{"tarea_id": "T-017", "tipo": "tarea_previa", "origen": "verificacion", "estado": "abierta"}],
 "mensajes": [{"a": "PER-JO", "texto": "...", "botones": []}]}   # solo los salientes de este escenario
```

Comparación mínima (20 líneas):

```python
import json, unicodedata
from agente.pruebas import correr_escenario  # adaptador que escribe el equipo

def norm(t):
    t = unicodedata.normalize("NFD", t.lower()).encode("ascii", "ignore").decode()
    return t.replace("estar-comedor", "estar")

esc = json.load(open("pruebas/escenarios_en_vivo/escenarios.json", encoding="utf-8"))["escenarios"]
fallas = 0
for e in esc:
    s, d, err = correr_escenario(e), e["decision_esperada"], []
    for t, est in d.get("tareas", {}).items():
        if s["tareas"].get(t) != est: err.append(f"{t}: {s['tareas'].get(t)} != {est}")
    clave = lambda r: (r["tarea_id"], r["tipo"], r["origen"])
    falta = {clave(r) for r in d.get("restricciones", [])} - {clave(r) for r in s["restricciones"]}
    if falta: err.append(f"faltan restricciones {sorted(falta)}")
    for m in e["mensaje_esperado"]:
        textos = [norm(x["texto"]) for x in s["mensajes"] if x["a"] == m["a"]]
        if not any(all(norm(k) in t for k in m["debe_decir"]) for t in textos): err.append(f"mensaje a {m['a']}")
    if any(norm(p) in norm(x["texto"]) for x in s["mensajes"] for p in e["no_debe_decir"]): err.append("dijo algo prohibido")
    fallas += bool(err)
    print(e["id"], "OK" if not err else "FALLA " + "; ".join(err))
print(f"{len(esc) - fallas} de {len(esc)} pasan")
```

Se puede ampliar con `restricciones_total` (falsas alarmas), `reservas`, `lista` y `verificaciones`. Para correr solo un grupo: `[e for e in esc if e["grupo"] == "guion"]`.

**Si se regenera `seed.sql`**, conviene revisar qué escenarios cambiaron de base antes de confiar en ellos:

```python
import json, sqlite3
c = sqlite3.connect(":memory:")
c.executescript(open("schema.sql", encoding="utf-8").read()); c.executescript(open("seed.sql", encoding="utf-8").read())
for e in json.load(open("pruebas/escenarios_en_vivo/escenarios.json", encoding="utf-8"))["escenarios"]:
    for r in e["respaldo_datos"]:
        if "sql" in r and [list(x) for x in c.execute(r["sql"])] != r["resultado"]:
            print(e["id"], "la base cambió:", r["sql"])
```

Con la semilla actual no imprime nada (116 consultas revisadas).

## Qué cubre

| De la base | Escenarios |
| --- | --- |
| Caso A, T-008 verificada | G03, G08, J13 |
| Caso B, T-010 con diferencia → T-017 bloqueada | G08, G09, G16, G17, J01, J18, F05, F06, F07 |
| Caso C, T-006 no verificable | G05, J14 |
| Caso D, T-009 evidencia antes de tapar | B15, G10 |
| Caso E, T-007 verificada | G06, G08 |
| Bloqueo de T-004 por yeso cartón | G04, J05, J10 |
| PS-01 a PS-03, subcontrato | G07, G13, G14, J11, J12 |
| PS-04, tarea previa | G07, J10 |
| PS-05, protocolo | G07, J09 |
| PS-06, mano de obra | G07, J08, B12, B18 |
| PS-07, equipo | G07, J17 |
| PS-08 a PS-10, pasta muro | G07, G12, J03, J06, B06, B07 |
| REP-001 a REP-005 | B13, G02 y G03, G04, G05, G06 |

## Lo que no prueba

- La calidad de la transcripción ni de la visión: para eso hay que medir con varias corridas sobre audios e imágenes reales del equipo.
- La redacción de los mensajes: solo su sustancia.
- Obras reales: todo es simulado, y los resultados no dicen nada sobre una obra de verdad.

## Cambios del sábado 19 (actualizado a ESPEC_FINAL)

Se cambiaron las expectativas de 13 escenarios porque la especificación final cambió el comportamiento (el código no se volvió atrás):

| Motivo | Escenarios |
| --- | --- |
| Sin nombres propios: las personas se nombran por su rol (§0, §2) | A02, A06, B09, J02, J18 |
| «En riesgo» es un estado: no se bloquea mientras se espera respuesta y el plazo no vence (§3, §4) | B06, B07, B12, J09 |
| Reserva por embudo: plan propio primero, filtros duros, sin repetir (§6) | G07, G12 |
| Lista corta por orden de impacto, al jefe de terreno (§7, §4) | G15 |
| Plazo = corte de las 19:30; a las 19:00 se escala y la tarea sigue «en riesgo» hasta el corte (§5) | G14, G15 |

Además se quitaron los nombres propios de los textos de ejemplo, títulos y notas (61 escenarios) y de tres entradas (A05, A09, F14), sin cambiar lo que se prueba. Cada escenario cambiado lo dice en `notas`.
