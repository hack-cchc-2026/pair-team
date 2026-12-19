"""Informe de avance diario en HTML autónomo, listo para imprimir o guardar como PDF."""
import os
from datetime import date, datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from .plan import ESTADOS, nombre
from .supervision import CAUSA_TEXTO

ZONA = ZoneInfo("America/Santiago")
DIAS = {1: "Lunes", 2: "Martes", 3: "Miércoles", 4: "Jueves", 5: "Viernes"}

ESTILO = """
:root{--tinta:#1c2733;--tenue:#5b6877;--linea:#c9d1da;--fondo:#f4f6f8;--marca:#12304f}
*{box-sizing:border-box}
body{margin:0;background:var(--fondo);color:var(--tinta);font:13px/1.45 "Segoe UI",Arial,Helvetica,sans-serif}
.hoja{max-width:1040px;margin:22px auto;background:#fff;border:1px solid var(--linea);padding:34px 40px 28px}
.barra{display:flex;justify-content:space-between;align-items:center;max-width:1040px;margin:18px auto 0}
.barra button{background:var(--marca);color:#fff;border:0;border-radius:4px;padding:8px 16px;font:600 13px inherit;cursor:pointer}
.barra span{color:var(--tenue);font-size:12px}
header.cab{display:grid;grid-template-columns:1fr auto;gap:18px;border-bottom:3px solid var(--marca);padding-bottom:14px}
header.cab h1{margin:0;font-size:22px;letter-spacing:.2px;color:var(--marca)}
header.cab p{margin:3px 0 0;color:var(--tenue);font-size:12.5px}
.codigo{text-align:right;font-size:12px;color:var(--tenue)}
.codigo b{display:block;font-size:17px;color:var(--marca)}
table{width:100%;border-collapse:collapse;margin:8px 0 4px}
th,td{border:1px solid var(--linea);padding:6px 8px;text-align:left;vertical-align:top}
th{background:#eaeef3;color:var(--marca);font-weight:650;font-size:11.5px;text-transform:uppercase;letter-spacing:.3px}
td small{display:block;color:var(--tenue);font-size:11.5px}
.ident th{width:19%;text-transform:none;font-size:12px}
h2{margin:24px 0 6px;font-size:14px;color:var(--marca);text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid var(--linea);padding-bottom:4px}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:0;border:1px solid var(--linea);margin:8px 0}
.kpis div{padding:9px 10px;border-right:1px solid var(--linea)}.kpis div:last-child{border:0}
.kpis b{display:block;font-size:21px;color:var(--marca);font-variant-numeric:tabular-nums}
.kpis span{font-size:11.5px;color:var(--tenue)}
.concl{margin:8px 0;padding:10px 13px;background:#f1f5fa;border-left:4px solid var(--marca)}
.v{display:inline-block;padding:2px 8px;border-radius:3px;font-size:11.5px;font-weight:650;border:1px solid;white-space:nowrap}
.v-conforme{color:#0b6b4f;background:#e6f5ef;border-color:#8fcdb6}
.v-discrepancia{color:#9b2217;background:#fbebe9;border-color:#e3a39c}
.v-avance_inferior,.v-sin_reporte{color:#8a5200;background:#fff3df;border-color:#e6c288}
.v-sin_verificacion,.v-evidencia_pendiente{color:#4a5666;background:#eef1f5;border-color:#b9c3cf}
.fotos{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;margin-top:8px}
figure{margin:0;border:1px solid var(--linea);break-inside:avoid}
figure img{display:block;width:100%;height:auto;background:#e7ebf0}
figcaption{padding:6px 8px;font-size:11.5px;color:var(--tenue)}
figcaption b{color:var(--tinta)}
ul{margin:6px 0 0 18px;padding:0}li{margin:3px 0}
.firmas{display:grid;grid-template-columns:repeat(3,1fr);gap:26px;margin-top:38px}
.firmas div{border-top:1px solid var(--tinta);padding-top:5px;font-size:12px;text-align:center}
.firmas small{display:block;color:var(--tenue)}
footer{margin-top:20px;padding-top:8px;border-top:1px solid var(--linea);font-size:11px;color:var(--tenue)}
.vacio{color:var(--tenue);font-style:italic;padding:6px 0}
@media print{
 body{background:#fff;font-size:11.5px}.hoja{margin:0;border:0;max-width:none;padding:0}.barra{display:none}
 @page{size:A4;margin:16mm 14mm}tr,figure{break-inside:avoid}h2{break-after:avoid}
}
"""


def e(valor):
    return escape("" if valor is None else str(valor), quote=True)


def fecha_hora(texto):
    try:
        return datetime.fromisoformat(texto).astimezone(ZONA).strftime("%d-%m-%Y %H:%M")
    except (TypeError, ValueError):
        return "—"


def plural(n, uno, varios):
    return f"{n} {uno if n == 1 else varios}"


def jornada(dia):
    """Fecha calendario de la jornada si la obra tiene lunes de inicio. Si no, solo el día del plan."""
    lunes = os.getenv("LUNES_OBRA")
    if not lunes:
        return f"Día {dia} del plan semanal"
    try:
        f = date.fromisoformat(lunes)+timedelta(days=dia-1)
    except ValueError:
        return f"Día {dia} del plan semanal"
    return f"{DIAS[dia]} {f.strftime('%d-%m-%Y')} (día {dia} del plan semanal)"


def veredicto(c):
    return f'<span class="v v-{e(c["codigo"])}">{e(c["etiqueta"])}</span>'


def conclusion(ind):
    if not ind["programadas"]:
        return "No hay tareas programadas para esta jornada."
    ppc = lambda v: "s/d" if v is None else f"{v}%"
    texto = (f"De {plural(ind['programadas'], 'tarea programada', 'tareas programadas')}, "
             f"{'1 cuenta' if ind['reportadas'] == 1 else str(ind['reportadas'])+' cuentan'} con declaración del capataz. El PPC declarado es {ppc(ind['ppc_declarado'])} "
             f"y el PPC verificado con el registro 360° alcanza {ppc(ind['ppc_verificado'])}.")
    if ind["discrepancias"]:
        texto += (f" Se identifican {plural(ind['discrepancias'], 'discrepancia', 'discrepancias')} entre lo declarado "
                  "y lo observado, que deben contrastarse en terreno antes de validar el avance.")
    if ind["avance_inferior"]:
        texto += f" {plural(ind['avance_inferior'], 'tarea presenta', 'tareas presentan')} un avance inferior a la meta programada."
    n = ind["sin_verificacion"]
    if n:
        texto += (" 1 tarea declarada como cumplida no puede acreditarse por imagen y requiere inspección en terreno."
                  if n == 1 else f" {n} tareas declaradas como cumplidas no pueden acreditarse por imagen "
                                 "y requieren inspección en terreno.")
    if ind["evidencia_pendiente"]:
        texto += f" {plural(ind['evidencia_pendiente'], 'tarea espera', 'tareas esperan')} el registro 360° para su contraste."
    if ind["restricciones"]:
        n = ind["restricciones"]
        texto += (" Hay 1 restricción abierta pendiente de levantamiento." if n == 1
                  else f" Hay {n} restricciones abiertas pendientes de levantamiento.")
    if ind["sin_reporte"]:
        texto += f" {plural(ind['sin_reporte'], 'tarea no cuenta', 'tareas no cuentan')} con reporte."
    if not (ind["discrepancias"] or ind["avance_inferior"] or ind["sin_verificacion"] or ind["evidencia_pendiente"]
            or ind["restricciones"] or ind["sin_reporte"]):
        texto += " No se detectan desviaciones entre las tareas reportadas."
    return texto


def identificacion(datos, emitido):
    pisos = ", ".join(f"Piso {p}" for p in sorted(datos["pisos"])) or "Sin recorrido registrado"
    origenes = sorted({v["origen"] for v in datos["pisos"].values()})
    filas = [("Obra", datos["obra"]),
             ("Informe", f"Avance diario N° {datos['dia']:02d}"),
             ("Jornada", jornada(datos["dia"])),
             ("Frentes con registro 360°", pisos),
             ("Fuente del registro 360°", ", ".join(origenes) or "—"),
             ("Emitido", emitido),
             ("Elaborado por", "Testigo de Obra, agente de contraste de avance")]
    return "<table class=\"ident\">"+"".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in filas)+"</table>"


def resumen_ejecutivo(datos):
    ind = datos["indicadores"]
    ppc = lambda v: "s/d" if v is None else f"{v}%"
    celdas = [(ppc(ind["ppc_declarado"]), "PPC declarado"), (ppc(ind["ppc_verificado"]), "PPC verificado"),
              (f"{ind['reportadas']}/{ind['programadas']}", "Tareas reportadas"),
              (ind["conformes"], "Conformes"), (ind["discrepancias"], "Discrepancias"),
              (ind["restricciones"], "Restricciones abiertas")]
    return ('<div class="kpis">'+"".join(f"<div><b>{e(v)}</b><span>{e(k)}</span></div>" for v, k in celdas)+"</div>"
            f'<p class="concl">{e(conclusion(ind))}</p>')


def matriz(datos):
    if not datos["tareas"]:
        return '<p class="vacio">Sin tareas programadas.</p>'
    filas = []
    for n, t in enumerate(datos["tareas"], 1):
        c = t["cruce"]
        reporte = next((r for r in datos["reportes"] if r["tarea"] == t["id"]), None)
        ref = f"<small>Captura {e(reporte['evidencia'])}</small>" if reporte and reporte["evidencia"] else ""
        filas.append(f"<tr><td>{n}</td><td><b>{e(t['lugar'])}</b><small>{e(t['nombre'])}</small></td>"
                     f"<td>{e(t['subcontrato'])}<small>{e(t['autor'])}</small></td><td>{e(c['programa'])}</td>"
                     f"<td>{e(c['declarado'] or '—')}</td><td>{e(c['observado'] or '—')}{ref}</td>"
                     f"<td>{veredicto(c)}</td></tr>")
    return ("<table><thead><tr><th>N°</th><th>Recinto y partida</th><th>Subcontrato y capataz</th><th>Programa (meta)</th>"
            "<th>Declarado (capataz)</th><th>Observado (registro 360°)</th><th>Veredicto</th></tr></thead><tbody>"
            +"".join(filas)+"</tbody></table>")


def desviaciones(datos):
    if not datos["resumen"]:
        return '<p class="vacio">Sin desviaciones detectadas entre las tareas reportadas.</p>'
    filas = []
    for n, a in enumerate(datos["resumen"], 1):
        v = a.get("cruce")
        hallazgo = (f"{veredicto(v)} " if v else "")+f"{e(a['tipo'])}<small>{e(a['motivo'])}</small>"+(
                    f"<small>{e(v['lectura'])}</small>" if v else "")
        filas.append(f"<tr><td>{n}</td><td><b>{e(nombre(a['recinto']))}</b><small>{e(partida(datos, a['tarea']))}</small></td>"
                     f"<td>{hallazgo}</td><td>{e(a['impacto'])}</td><td>{e(a['medida'])}</td></tr>")
    return ("<table><thead><tr><th>N°</th><th>Recinto y partida</th><th>Hallazgo</th><th>Impacto en el programa</th>"
            "<th>Acción recomendada</th></tr></thead><tbody>"+"".join(filas)+"</tbody></table>")


def partida(datos, tarea):
    t = next((t for t in datos["tareas"] if t["id"] == tarea), None)
    return t["nombre"] if t else tarea


def restricciones(datos):
    if not datos["bloqueos"]:
        return '<p class="vacio">No se registran restricciones a la fecha.</p>'
    filas = []
    for b in datos["bloqueos"]:
        responsable = "Bodega" if b["causa"] == "materiales" else "Jefatura de obra"
        estado = f"Levantada {fecha_hora(b['hasta'])}" if b["hasta"] else "Abierta"
        filas.append(f"<tr><td>#{e(b['id'])}</td><td><b>{e(b['lugar'])}</b><small>Día {e(b['dia'])}</small></td>"
                     f"<td>{e(b['recurso'])}<small>«{e(b['texto'])}»</small></td>"
                     f"<td>{e(CAUSA_TEXTO.get(b['causa'], b['causa']))}</td><td>{e(responsable)}</td>"
                     f"<td>{e(fecha_hora(b['desde']))}</td><td>{e(estado)}<small>{e(b['recordatorios'])} seguimientos</small></td></tr>")
    return ("<table><thead><tr><th>N°</th><th>Recinto</th><th>Restricción</th><th>Causa de no cumplimiento</th>"
            "<th>Responsable</th><th>Registrada</th><th>Estado</th></tr></thead><tbody>"+"".join(filas)+"</tbody></table>")


def evidencia(datos):
    figuras = []
    for r in datos["reportes"]:
        if not r["evidencia"]:
            continue
        visita = datos["pisos"].get(int(r["recinto"][1]))
        captura = next((c for c in (visita or {}).get("capturas", []) if c["id"] == r["evidencia"]), None)
        if not captura:
            continue
        figuras.append(f'<figure><img alt="Captura {e(r["evidencia"])} de {e(r["lugar"])}" loading="lazy" '
                       f'src="/api/vista/{e(captura["archivo"])}?yaw={int(r["yaw"] or 0)}">'
                       f'<figcaption><b>{e(r["lugar"])} · {e(r["nombre"])}</b><br>Captura {e(r["evidencia"])} · '
                       f'{e(ESTADOS[r["estado"]])}. {e(r["motivo"])}</figcaption></figure>')
    if not figuras:
        return '<p class="vacio">Sin evidencia fotográfica asociada a los reportes de la jornada.</p>'
    return '<div class="fotos">'+"".join(figuras)+"</div>"


def revisiones(datos):
    filas = []
    for r in datos["reportes"]:
        for rev in r["revisiones"]:
            rol = "Oficina técnica" if rev["rol"] == "oficina" else "Jefatura de obra"
            filas.append(f"<tr><td>{e(r['lugar'])}<small>{e(r['nombre'])}</small></td><td>{e(rol)}</td>"
                         f"<td>{e(ESTADOS.get(rev['estado'], rev['estado']))}</td><td>{e(rev['motivo'])}</td>"
                         f"<td>{e(fecha_hora(rev['fecha']))}</td></tr>")
    if not filas:
        return '<p class="vacio">Sin correcciones ni confirmaciones humanas registradas.</p>'
    return ("<table><thead><tr><th>Recinto y partida</th><th>Revisor</th><th>Estado fijado</th><th>Fundamento</th>"
            "<th>Fecha</th></tr></thead><tbody>"+"".join(filas)+"</tbody></table>")


ALCANCE = (
    "La declaración del capataz es la fuente primaria del avance. El registro 360° actúa como evidencia de contraste y "
    "solo acredita lo que es visible en la captura del recinto.",
    "La imagen no acredita el número de manos de pintura, la calidad de terminación ni las pruebas de instalaciones. "
    "Estas partidas quedan como no verificables por imagen y requieren inspección en terreno.",
    "Las instalaciones ocultas dentro de tabiques solo pueden respaldarse con el recorrido previo a su cierre.",
    "PPC (Porcentaje de Plan Cumplido): tareas cuya meta del día se declara cumplida, sobre las tareas programadas. "
    "El PPC verificado cuenta solo las tareas cuya meta, además, está respaldada por el registro 360°.",
    "Las discrepancias y los cumplimientos sin verificación visual deben resolverse por la ITO o la oficina técnica antes "
    "de considerarse en un estado de pago.",
    "Este documento apoya la decisión. No modifica el programa, no aprueba estados de pago ni reemplaza la inspección técnica.",
)


def informe_html(datos, emitido=None):
    emitido = emitido or datetime.now(ZONA).strftime("%d-%m-%Y %H:%M")
    modelos = sorted({r["motor"] for r in datos["reportes"] if r["motor"]})
    metodo = ("Lectura visual: "+", ".join(modelos)+".") if modelos else ""
    lista = "".join(f"<li>{e(x)}</li>" for x in ALCANCE)
    firmas = "".join(f"<div>{e(rol)}<small>Nombre, firma y fecha</small></div>"
                     for rol in ("Elaborado: agente Testigo de Obra", "Revisado: ITO u oficina técnica", "V°B°: Jefe de obra"))
    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(datos['obra'])} · Informe de avance diario N° {datos['dia']:02d}</title><style>{ESTILO}</style></head>
<body>
<div class="barra"><span>Vista previa del documento. Usa Imprimir y elige Guardar como PDF.</span>
<button type="button" onclick="window.print()">Imprimir o guardar PDF</button></div>
<main class="hoja">
<header class="cab"><div><h1>Informe de Avance Diario de Obra</h1>
<p>{e(datos['obra'])} · Contraste del programa semanal, la declaración del capataz y el registro 360°</p></div>
<div class="codigo">Informe N°<b>D{datos['dia']:02d}</b>{e(jornada(datos['dia']))}</div></header>
<h2>1. Identificación</h2>{identificacion(datos, emitido)}
<h2>2. Resumen ejecutivo</h2>{resumen_ejecutivo(datos)}
<h2>3. Contraste programa, declaración y registro 360°</h2>{matriz(datos)}
<h2>4. Desviaciones y acciones recomendadas</h2>{desviaciones(datos)}
<h2>5. Restricciones</h2>{restricciones(datos)}
<h2>6. Evidencia fotográfica</h2>{evidencia(datos)}
<h2>7. Correcciones y confirmaciones humanas</h2>{revisiones(datos)}
<h2>8. Alcance y criterios</h2><ul>{lista}</ul>
<div class="firmas">{firmas}</div>
<footer>Documento generado automáticamente el {e(emitido)}. {e(metodo)}</footer>
</main></body></html>"""
