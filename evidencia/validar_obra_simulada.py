"""Contrasta la base con la que decide el agente contra la carpeta documental simulada de la obra (1,6 GB).

Qué hace, en orden:
  1. Integridad: cada archivo de INDICE.csv existe y pesa lo que dice el índice.
  2. Referencias: cada identificador que el índice relaciona con la base (tareas, recintos, partidas, personas,
     materiales, empresas) existe en la base del agente.
  3. Cruces de contenido: exportaciones legibles por máquina (CSV, JSON, XML de MS Project) contra las tablas.
  4. Lectores del producto sobre la carpeta, sin modelo: detección de voz y la regla de equivalencias.
  5. Escribe evidencia/obra_simulada_resultado.json y evidencia/obra_simulada_resultado.md.

Reglas del script:
  - No usa red ni modelos. No lee .env. No toca la base de la demo: arma una base en memoria desde schema.sql,
    schema_extra.sql, seed.sql y seed_extra.sql, en el mismo orden que agente/db.py (modo «semilla»: martes 15, 18:00).
  - No modifica la carpeta ni la base. Si algo no calza, se anota como «no calza» con el detalle. No hay tolerancias,
    salvo las que se declaran en la nota del chequeo.
  - Si la carpeta no está, lo dice, no inventa nada y muestra el resultado guardado.
  - Termina con código 0 aunque haya diferencias: las diferencias van en el informe.

Uso (desde la raíz del repositorio):
    python evidencia/validar_obra_simulada.py                  # busca ../obra_simulada
    python evidencia/validar_obra_simulada.py --carpeta RUTA   # otra ubicación
    python evidencia/validar_obra_simulada.py --sin-audio      # salta las notas de voz (lo más lento)
"""
import argparse
import csv
import importlib.util
import json
import os
import re
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
SALIDA_JSON = AQUI / "obra_simulada_resultado.json"
SALIDA_MD = AQUI / "obra_simulada_resultado.md"
EXP = "16_Exportaciones_de_sistemas"
R8 = ("04_Planificacion_y_control/01_Programa_maestro/08_Actualizacion_08_2026-12/"
      "EMI-PLA-PRG-0001-R8_Programa_maestro_actualizacion_08_diciembre.xml")
NS = {"p": "http://schemas.microsoft.com/project"}
MAX_DETALLE = 40          # líneas de detalle que se guardan por chequeo (el conteo siempre es completo)

sys.path.insert(0, str(RAIZ))


# ---------------------------------------------------------------- utilidades
def leer_csv(ruta):
    """CSV de las exportaciones: UTF-8 con BOM, separador «;» y una primera línea de aviso que empieza con «#»."""
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        lineas = f.read().splitlines()
    if lineas and lineas[0].startswith("#"):
        lineas = lineas[1:]
    return list(csv.DictReader(lineas, delimiter=";"))


def num(texto):
    """«15,6» o «15.6» → 15.6. Vacío → None."""
    t = (texto or "").strip()
    if not t:
        return None
    return float(t.replace(",", "."))


def igual_num(a, b):
    """Igualdad de números con redondeo a 6 decimales (no es una tolerancia de negocio: solo evita ruido de coma flotante)."""
    if a is None or b is None:
        return a is None and b is None
    return round(float(a), 6) == round(float(b), 6)


def fecha_iso(texto):
    """«15-12-2026», «15/12/2026» o «2026-12-15T08:00:00» → «2026-12-15»."""
    t = (texto or "").strip()
    m = re.match(r"(\d{2})[-/](\d{2})[-/](\d{4})", t)
    if m:
        return f"{m[3]}-{m[2]}-{m[1]}"
    return t[:10] if t else None


def fila(grupo, chequeo, revisados, calzan, nota="", detalle=None, **extra):
    detalle = list(detalle or [])
    r = {"grupo": grupo, "chequeo": chequeo, "revisados": int(revisados), "calzan": int(calzan),
         "no_calzan": int(revisados) - int(calzan), "nota": nota, "detalle": detalle[:MAX_DETALLE],
         "detalle_omitido": max(0, len(detalle) - MAX_DETALLE)}
    r.update(extra)
    return r


def comparar_campos(clave, pares):
    """pares: [(campo, valor_base, valor_carpeta, iguales?)] → lista de textos con lo que no calza."""
    return [f"{clave}: {campo}: base={vb!r}, carpeta={vc!r}" for campo, vb, vc, ok in pares if not ok]


# ---------------------------------------------------------------- la base del agente, en memoria
def armar_base():
    """La misma secuencia que agente.db.reiniciar('semilla'), pero en memoria y sin tocar ningún archivo."""
    from agente import db
    con = sqlite3.connect(":memory:", isolation_level=None)
    con.row_factory = sqlite3.Row
    esquema = (RAIZ / "schema.sql").read_text(encoding="utf-8").replace(db.ORIGEN_VIEJO, db.ORIGEN_NUEVO)
    con.executescript(esquema)
    for extra in db.EXTRAS_ESQUEMA:
        if (RAIZ / extra).exists():
            con.executescript((RAIZ / extra).read_text(encoding="utf-8"))
    con.executescript((RAIZ / "seed.sql").read_text(encoding="utf-8"))
    for extra in db.EXTRAS_SEMILLA:
        if (RAIZ / extra).exists():
            con.executescript((RAIZ / extra).read_text(encoding="utf-8"))
    db._aditivos(con)
    return con


def ids(con, tabla, columna="id"):
    return {f[0] for f in con.execute(f"SELECT {columna} FROM {tabla}")}


# ---------------------------------------------------------------- 1. integridad
def integridad(carpeta, indice):
    faltan, distinto, por_formato = [], [], defaultdict(lambda: [0, 0])
    bytes_indice = bytes_disco = existen = pesan = 0
    for f in indice:
        ruta = carpeta / f["ruta"]
        declarado = int(f["bytes"] or 0)
        bytes_indice += declarado
        por_formato[f["formato"]][0] += 1
        try:
            real = ruta.stat().st_size
        except OSError:
            faltan.append(f["ruta"])
            continue
        existen += 1
        bytes_disco += real
        por_formato[f["formato"]][1] += real
        if real == declarado:
            pesan += 1
        else:
            distinto.append(f"{f['ruta']}: índice={declarado}, disco={real}")
    # archivos que están en disco y el índice no nombra (sin contar el propio índice, el README, manifiestos y muestra)
    en_indice = {f["ruta"] for f in indice}
    fuera = []
    for base, carpetas, archivos in os.walk(carpeta):
        rel = Path(base).relative_to(carpeta).as_posix()
        if rel == ".":
            carpetas[:] = [c for c in carpetas if not c.startswith("_")]
            archivos = [a for a in archivos if a not in ("INDICE.csv", "README.md")]
        for a in archivos:
            r = a if rel == "." else f"{rel}/{a}"
            if r not in en_indice:
                fuera.append(r)
    # GB y MB decimales (1 GB = 1.000.000.000 bytes), como los informa el README de la carpeta
    resumen = {"archivos_en_indice": len(indice), "archivos_que_existen": existen,
               "bytes_segun_indice": bytes_indice, "bytes_en_disco": bytes_disco,
               "gb_segun_indice": round(bytes_indice / 1e9, 2), "gb_en_disco": round(bytes_disco / 1e9, 2),
               "mb_en_disco": round(bytes_disco / 1e6, 1),
               "escaneados": sum(1 for f in indice if f["escaneado"] == "si"),
               "generadores": len({f["generador"] for f in indice}),
               "por_formato": [{"formato": k.upper(), "archivos": v[0], "mb": round(v[1] / 1e6, 1)}
                               for k, v in sorted(por_formato.items(), key=lambda kv: -kv[1][1])]}
    filas = [
        fila("1. Integridad", "Archivos del índice que existen en la carpeta", len(indice), existen,
             f"{coma(resumen['gb_en_disco'])} GB en disco, {len(por_formato)} formatos", faltan),
        fila("1. Integridad", "Archivos que pesan lo que dice el índice (bytes exactos)", len(indice), pesan,
             f"El índice suma {miles(bytes_indice)} bytes; en disco hay {miles(bytes_disco)}", distinto),
        fila("1. Integridad", "Archivos en disco que están en el índice", existen + len(fuera), existen,
             "Sin contar INDICE.csv, README.md ni las carpetas que empiezan con «_»", fuera),
    ]
    return filas, resumen


# ---------------------------------------------------------------- 2. referencias del índice a la base
def referencias(con, indice):
    universos = {
        "tareas": ids(con, "tareas") | ids(con, "tareas_reserva"),
        "recintos": ids(con, "recintos"), "partidas": ids(con, "partidas"), "personas": ids(con, "personas"),
        "materiales": ids(con, "materiales"), "empresas": ids(con, "empresas"),
    }
    columnas = [("tareas", "tareas", "Tareas"), ("recintos", "recintos", "Recintos"), ("partidas", "partidas", "Partidas"),
                ("materiales", "materiales", "Materiales"), ("personas", "personas", "Personas relacionadas"),
                ("autor_id", "personas", "Autor del documento"), ("empresas", "empresas", "Empresas relacionadas"),
                ("emisor_id", "empresas", "Emisor del documento")]
    filas = []
    for columna, universo, titulo in columnas:
        conteo = Counter()
        for f in indice:
            for v in (f[columna] or "").split("|"):
                if v.strip():
                    conteo[v.strip()] += 1
        total = sum(conteo.values())
        ok = sum(n for k, n in conteo.items() if k in universos[universo])
        faltan = {k: n for k, n in conteo.items() if k not in universos[universo]}
        familias = Counter()
        ids_familia = defaultdict(set)
        for k, n in faltan.items():
            fam = re.match(r"[A-Za-z]+(?:-[A-Za-z]+(?=-))?", k)
            fam = (fam[0] if fam else k) + "-…"
            familias[fam] += n
            ids_familia[fam].add(k)
        sin_mencion = sorted(universos[universo] - set(conteo))
        distintos_ok = sum(1 for k in conteo if k in universos[universo])
        nota = f"{len(conteo)} códigos distintos, {distintos_ok} están en la base"
        if faltan:
            nota += ". No están: " + ", ".join(f"{fam} ({len(ids_familia[fam])} códigos, {n} referencias)"
                                               for fam, n in familias.most_common())
        if sin_mencion:
            nota += f". Códigos de la base que ningún documento nombra en esta columna: {len(sin_mencion)}"
        detalle = [f"{k}: {n} referencias" for k, n in sorted(faltan.items(), key=lambda kv: (-kv[1], kv[0]))]
        filas.append(fila("2. Referencias", f"{titulo} (columna «{columna}») que existen en la base", total, ok, nota,
                          detalle, codigos_distintos=len(conteo), codigos_distintos_en_base=distintos_ok,
                          familias_que_no_estan={fam: {"codigos": len(ids_familia[fam]), "referencias": n}
                                                 for fam, n in familias.most_common()},
                          base_sin_mencion=sin_mencion))
    # la columna «documentos» nombra protocolos de la base (PRO-nn) y documentos de la propia carpeta
    protocolos = ids(con, "protocolos")
    codigos_indice = {f["codigo"] for f in indice if f["codigo"]}
    pro = Counter()
    otros = Counter()
    for f in indice:
        for v in (f["documentos"] or "").split("|"):
            v = v.strip()
            if not v:
                continue
            (pro if re.fullmatch(r"PRO-\d+", v) else otros)[v] += 1
    filas.append(fila("2. Referencias", "Protocolos PRO-nn nombrados en la columna «documentos» que existen en la base",
                      sum(pro.values()), sum(n for k, n in pro.items() if k in protocolos),
                      f"{len(pro)} protocolos distintos; la base tiene {len(protocolos)}",
                      [f"{k}: {n} referencias" for k, n in pro.items() if k not in protocolos]))
    huerfanos = {k: n for k, n in otros.items() if k not in codigos_indice}
    fam_h = Counter()
    for k, n in huerfanos.items():
        fam_h[re.sub(r"\d+", "n", k)] += n
    filas.append(fila("2. Referencias", "Otros documentos nombrados en «documentos» que tienen fila propia en el índice",
                      sum(otros.values()), sum(n for k, n in otros.items() if k in codigos_indice),
                      "Consistencia interna de la carpeta (no usa la base)" + (
                          ". Sin fila propia: " + ", ".join(f"{k} ({n})" for k, n in fam_h.most_common(8))
                          if huerfanos else ""),
                      [f"{k}: {n} referencias" for k, n in sorted(huerfanos.items(), key=lambda kv: (-kv[1], kv[0]))]))
    return filas


# ---------------------------------------------------------------- 3. cruces de contenido
def mapa_equivalencias(carpeta):
    """equivalencias.csv → {(entidad, sistema, tabla_campo): {codigo_en_sistema: codigo_base}} y filas crudas."""
    filas = leer_csv(carpeta / EXP / "equivalencias.csv")
    mapa = defaultdict(dict)
    for f in filas:
        mapa[(f["entidad"], f["sistema"], f["tabla_campo"])][f["codigo_en_sistema"]] = f["codigo_base"]
    return filas, mapa


def del_sistema(mapa, entidad, palabra, campo):
    for (ent, sistema, tabla_campo), d in mapa.items():
        if ent == entidad and palabra in sistema and tabla_campo == campo:
            return d
    return {}


def homologados(con):
    """código del ERP → (material de la base, factor), solo equivalencias confirmadas por la oficina técnica."""
    return {h["codigo_erp"]: (h["codigo_apu"], h["factor"]) for h in con.execute(
        "SELECT * FROM homologacion WHERE tipo='material' AND estado='confirmada'")}


def cruce_stock(con, carpeta):
    ruta = carpeta / EXP / "03_Compras_y_bodega/Existencias_diarias/EXIST_EMI_2026-12-15.csv"
    kardex = leer_csv(ruta)
    hom = homologados(con)
    stock = {m["id"]: m for m in con.execute("SELECT * FROM materiales")}
    abiertos = defaultdict(float)
    for p in con.execute("SELECT material_id, cantidad FROM pedidos WHERE estado != 'recibido'"):
        abiertos[p["material_id"]] += p["cantidad"]
    det_saldo, det_transito, sin_homologar, vistos = [], [], [], set()
    ok_saldo = ok_transito = comparables = 0
    for k in kardex:
        cod = k["COD_ARTICULO"]
        if cod not in hom:
            estado = con.execute("SELECT estado FROM homologacion WHERE tipo='material' AND codigo_erp=?", (cod,)).fetchone()
            sin_homologar.append(f"{cod} «{k['DESCRIPCION']}»: saldo {k['SALDO']} {k['UNIDAD']}, equivalencia "
                                 f"{estado[0] if estado else 'inexistente'} en la base")
            continue
        material, factor = hom[cod]
        comparables += 1
        vistos.add(material)
        saldo = num(k["SALDO"]) / factor
        if material in stock and igual_num(saldo, stock[material]["stock"]):
            ok_saldo += 1
        else:
            det_saldo.append(f"{cod} → {material}: kárdex={saldo}, base={stock[material]['stock'] if material in stock else 'no existe'}")
        transito = num(k["EN_TRANSITO"]) / factor
        if igual_num(transito, abiertos.get(material, 0.0)):
            ok_transito += 1
        else:
            det_transito.append(f"{cod} → {material}: en tránsito={transito}, pedidos abiertos en la base={abiertos.get(material, 0.0)}")
    sin_kardex = sorted(set(stock) - vistos)
    nota = "Kárdex del martes 15, traducido con las equivalencias confirmadas de la base"
    if sin_homologar:
        nota += f". {len(sin_homologar)} artículo del kárdex queda fuera: su equivalencia no está confirmada (cuarentena)"
    if sin_kardex:
        nota += f". Materiales de la base sin fila en el kárdex: {', '.join(sin_kardex)}"
    return [
        fila("3. Cruces", "Stock: saldo del kárdex contra el stock de cada material", comparables, ok_saldo, nota,
             det_saldo, filas_del_archivo=len(kardex), fuera_por_cuarentena=sin_homologar, base_sin_kardex=sin_kardex),
        fila("3. Cruces", "Stock: «en tránsito» del kárdex contra los pedidos abiertos de la base", comparables,
             ok_transito, "Suma de pedidos no recibidos por material", det_transito),
    ]


def cruce_ordenes(con, carpeta):
    datos = json.loads((carpeta / EXP / "03_Compras_y_bodega/api/ordenes_pendientes_de_entrega.json")
                       .read_text(encoding="utf-8"))
    hom = homologados(con)
    pedidos = {p["id"]: p for p in con.execute("SELECT * FROM pedidos")}
    detalle, total, ok, vistos = [], 0, 0, set()
    for oc in datos["resultados"]:
        pid = oc.get("REF_PEDIDO_OBRA")
        p = pedidos.get(pid)
        if p is None:
            total += 1
            detalle.append(f"{oc['NRO_OC']}: el pedido {pid!r} no existe en la base")
            continue
        vistos.add(pid)
        linea = oc["LINEAS"][0]
        material, factor = hom.get(linea["COD_ARTICULO"], (None, 1))
        atraso_erp = oc["FECHA_LLEGADA_INFORMADA"] > oc["FECHA_ENTREGA_COMPROMETIDA"]
        pares = [
            ("líneas de la orden", 1, len(oc["LINEAS"]), len(oc["LINEAS"]) == 1),
            ("material", p["material_id"], material, p["material_id"] == material),
            ("cantidad", p["cantidad"], linea["CANTIDAD"] / factor, igual_num(p["cantidad"], linea["CANTIDAD"] / factor)),
            ("fecha de llegada", p["fecha_llegada"], oc["FECHA_LLEGADA_INFORMADA"],
             p["fecha_llegada"] == oc["FECHA_LLEGADA_INFORMADA"]),
            ("atrasado (fecha informada posterior a la comprometida)", p["estado"] == "atrasado", atraso_erp,
             (p["estado"] == "atrasado") == atraso_erp),
        ]
        total += len(pares)
        ok += sum(1 for x in pares if x[3])
        detalle += comparar_campos(f"{oc['NRO_OC']} / {pid}", pares)
    abiertos_base = {i for i, p in pedidos.items() if p["estado"] != "recibido"}
    solo_base = sorted(abiertos_base - vistos)
    total += len(abiertos_base)
    ok += len(abiertos_base & vistos)
    detalle += [f"{i}: pedido abierto en la base que no está en el archivo de órdenes pendientes" for i in solo_base]
    con_hora = [i for i, p in pedidos.items() if p["hora_llegada"]]
    return [fila("3. Cruces", "Órdenes de compra pendientes contra los pedidos de la base", total, ok,
                 f"{len(datos['resultados'])} órdenes; por cada una: material, cantidad, fecha de llegada y atraso. "
                 f"La hora de llegada ({', '.join(con_hora) or 'ninguna'}) no está en el archivo: no se cruza",
                 detalle)]


def leer_r8(carpeta):
    raiz = ET.parse(carpeta / R8).getroot()
    alias = {e.findtext("p:FieldID", namespaces=NS): e.findtext("p:Alias", namespaces=NS)
             for e in raiz.findall("p:ExtendedAttributes/p:ExtendedAttribute", NS)}
    tareas = {}
    for t in raiz.findall("p:Tasks/p:Task", NS):
        uid = int(t.findtext("p:UID", namespaces=NS))
        extra = {alias.get(e.findtext("p:FieldID", namespaces=NS)): e.findtext("p:Value", namespaces=NS)
                 for e in t.findall("p:ExtendedAttribute", NS)}
        tareas[uid] = {"uid": uid, "nombre": t.findtext("p:Name", namespaces=NS), "wbs": t.findtext("p:WBS", namespaces=NS),
                       "inicio": (t.findtext("p:Start", namespaces=NS) or "")[:10],
                       "fin": (t.findtext("p:Finish", namespaces=NS) or "")[:10], "extra": extra,
                       "predecesoras": [int(x.findtext("p:PredecessorUID", namespaces=NS))
                                        for x in t.findall("p:PredecessorLink", NS)]}
    recursos = {r.findtext("p:UID", namespaces=NS): r.findtext("p:Name", namespaces=NS) or ""
                for r in raiz.findall("p:Resources/p:Resource", NS)}
    cuadrilla = defaultdict(set)
    for a in raiz.findall("p:Assignments/p:Assignment", NS):
        nombre = recursos.get(a.findtext("p:ResourceUID", namespaces=NS), "")
        m = re.search(r"\((CUA-[A-Z-]+)\)", nombre)
        if m:
            cuadrilla[int(a.findtext("p:TaskUID", namespaces=NS))].add(m[1])
    return tareas, cuadrilla


def cruce_programa(con, carpeta):
    r8, cuadrilla = leer_r8(carpeta)
    con_codigo = {t["extra"].get("Código del plan semanal"): t for t in r8.values() if t["extra"].get("Código del plan semanal")}
    # ese campo del XML trae la semana en curso (T-nnn) y también las semanas anteriores (H-nnn), que la base no guarda
    plan = {c: t for c, t in con_codigo.items() if re.fullmatch(r"T-\d+", c)}
    anteriores = len(con_codigo) - len(plan)
    filas = []
    # a) programa_uid: el identificador de cada tarea en el programa de la obra
    detalle, ok, total = [], 0, 0
    for u in con.execute("SELECT * FROM programa_uid ORDER BY tarea_id"):
        total += 1
        t = r8.get(u["uid"])
        if t is None:
            detalle.append(f"{u['tarea_id']}: el UID {u['uid']} no existe en el programa")
            continue
        base_t = (con.execute("SELECT recinto_id, partida_id FROM tareas WHERE id=?", (u["tarea_id"],)).fetchone()
                  or con.execute("SELECT recinto_id, partida_id FROM tareas_reserva WHERE id=?", (u["tarea_id"],)).fetchone())
        codigos = [t["extra"].get("Código del plan semanal"), t["extra"].get("Código de actividad")]
        esperado = f"TI-{base_t[0]}-{base_t[1]}" if base_t else None
        pares = [("nombre", u["nombre"], t["nombre"], u["nombre"] == t["nombre"]),
                 ("EDT", u["wbs"], t["wbs"], u["wbs"] == t["wbs"]),
                 ("comienzo", u["comienzo"], t["inicio"], u["comienzo"] == t["inicio"]),
                 ("código en el programa", [u["tarea_id"], esperado], codigos,
                  u["tarea_id"] in codigos or (esperado is not None and esperado in codigos))]
        mal = comparar_campos(f"{u['tarea_id']} (UID {u['uid']})", pares)
        ok += 0 if mal else 1
        detalle += mal
    filas.append(fila("3. Cruces", "Programa R8 (XML de MS Project): UID, nombre, EDT y comienzo de cada tarea", total, ok,
                      f"El XML tiene {len(r8)} tareas; la base guarda el UID de las del plan semanal y de la bolsa de reservas",
                      detalle))
    # b) programa_archivo: los totales del archivo
    pa = con.execute("SELECT * FROM programa_archivo").fetchone()
    pares = [("nombre del archivo", pa["archivo"], Path(R8).name, pa["archivo"] == Path(R8).name),
             ("UID máximo", pa["uid_max"], max(r8), pa["uid_max"] == max(r8)),
             ("tareas", pa["tareas"], len(r8), pa["tareas"] == len(r8)),
             ("tareas con código del plan de la semana en curso (T-nnn)", pa["tareas_plan_semanal"], len(plan),
              pa["tareas_plan_semanal"] == len(plan))]
    filas.append(fila("3. Cruces", "Programa R8: totales del archivo que guarda la base", len(pares),
                      sum(1 for x in pares if x[3]), "Nombre del archivo, UID máximo, tareas y tareas del plan de la semana. "
                      f"El mismo campo del XML trae además {anteriores} tareas H-nnn de semanas anteriores, que la base no guarda",
                      comparar_campos("programa", pares)))
    # c) las 42 tareas del plan semanal, campo por campo
    detalle, ok, total = [], 0, 0
    for b in con.execute("SELECT * FROM tareas ORDER BY id"):
        total += 1
        t = plan.get(b["id"])
        if t is None:
            detalle.append(f"{b['id']}: no está en el programa con código del plan semanal")
            continue
        cuas = sorted(cuadrilla.get(t["uid"], []))
        pares = [("recinto", b["recinto_id"], t["extra"].get("Recinto"), b["recinto_id"] == t["extra"].get("Recinto")),
                 ("partida", b["partida_id"], t["extra"].get("Partida"), b["partida_id"] == t["extra"].get("Partida")),
                 ("cantidad", b["cantidad"], num(t["extra"].get("Cantidad")), igual_num(b["cantidad"], num(t["extra"].get("Cantidad")))),
                 ("inicio", b["fecha_inicio"], t["inicio"], b["fecha_inicio"] == t["inicio"]),
                 ("fin", b["fecha_fin"], t["fin"], b["fecha_fin"] == t["fin"]),
                 ("holgura en días", b["holgura_dias"], num(t["extra"].get("Holgura en el plan semanal (días)")),
                  igual_num(b["holgura_dias"], num(t["extra"].get("Holgura en el plan semanal (días)")))),
                 ("cuadrilla", b["cuadrilla_id"], cuas, cuas == [b["cuadrilla_id"]])]
        mal = comparar_campos(b["id"], pares)
        ok += 0 if mal else 1
        detalle += mal
    solo_xml = sorted(set(plan) - ids(con, "tareas"))
    detalle += [f"{c}: está en el programa con código del plan semanal y no en la base" for c in solo_xml]
    filas.append(fila("3. Cruces", "Programa R8 contra las tareas de la base: recinto, partida, cantidad, fechas, holgura y cuadrilla",
                      total + len(solo_xml), ok, "Una tarea calza solo si calzan sus 7 campos. Se cruzan las tareas T-nnn "
                      f"de la semana en curso; las {anteriores} H-nnn de semanas anteriores no están en la base", detalle,
                      tareas_de_semanas_anteriores_en_el_xml=anteriores))
    # d) dependencias entre tareas del plan
    uid_de = {c: t["uid"] for c, t in plan.items()}
    cod_de = {v: k for k, v in uid_de.items()}
    en_xml = {(c, cod_de[p]) for c, t in plan.items() for p in t["predecesoras"] if p in cod_de}
    en_base = {(d["tarea_id"], d["depende_de"]) for d in con.execute("SELECT * FROM dependencias")}
    detalle = ([f"{a} depende de {b}: está en la base y no en el programa" for a, b in sorted(en_base - en_xml)]
               + [f"{a} depende de {b}: está en el programa y no en la base" for a, b in sorted(en_xml - en_base)])
    filas.append(fila("3. Cruces", "Programa R8: dependencias entre tareas del plan semanal", len(en_base | en_xml),
                      len(en_base & en_xml), "Vínculos del XML entre dos tareas T-nnn de la semana, contra la tabla de dependencias",
                      detalle))
    # e) los códigos de programa que guarda la tabla de equivalencias (tipo «tarea»)
    wbs = {t["wbs"]: t for t in r8.values()}
    detalle, ok, total = [], 0, 0
    for h in con.execute("SELECT * FROM homologacion WHERE tipo='tarea' ORDER BY id"):
        total += 1
        codigo = h["codigo_erp"].replace("EDT", "").strip()
        t = wbs.get(codigo)
        if t is not None and t["nombre"] == h["nombre_bodega"]:
            ok += 1
        else:
            detalle.append(f"{h['id']}: «{h['codigo_erp']}» «{h['nombre_bodega']}»: en el programa R8 la EDT {codigo} "
                           + (f"es «{t['nombre']}»" if t else "no existe"))
    filas.append(fila("3. Cruces", "Equivalencias de tipo «tarea» de la base contra la EDT del programa R8", total, ok,
                      "Se busca cada código «EDT n.n.n» de la base en el XML, con el mismo nombre. En el R8 las partidas de "
                      "terminaciones cuelgan de la EDT 9 y llevan el recinto en el nombre", detalle))
    return filas


def cruce_plan_semanal(con, carpeta, mapa):
    base_exp = carpeta / EXP / "02_Planificacion_semanal/Exportaciones"
    sector = del_sistema(mapa, "recinto", "planificación semanal", "compromisos.sector")
    partida = del_sistema(mapa, "partida", "planificación semanal", "compromisos.partida_cod")
    cuadrilla = del_sistema(mapa, "cuadrilla", "planificación semanal", "compromisos.cuadrilla")
    estados = {"CUMPLIDO": "cumplida", "BLOQUEADO": "bloqueada", "EN CURSO": "en_ejecucion", "PENDIENTE": "pendiente"}
    filas = []
    todos = leer_csv(base_exp / "compromisos.csv")
    semana = [c for c in todos if c["semana_id"] == "2026-S33"]
    tareas = {t["id"]: t for t in con.execute("SELECT * FROM tareas")}
    compromisos = {c["tarea_id"]: c for c in con.execute("SELECT * FROM compromisos")}
    detalle, ok, det_c, ok_c = [], 0, [], 0
    for c in semana:
        t = tareas.get(c["cod_actividad"])
        if t is None:
            detalle.append(f"{c['cod_compromiso']}: la actividad {c['cod_actividad']} no existe en la base")
            continue
        pares = [("recinto", t["recinto_id"], sector.get(c["sector"]), t["recinto_id"] == sector.get(c["sector"])),
                 ("partida", t["partida_id"], partida.get(c["partida_cod"]), t["partida_id"] == partida.get(c["partida_cod"])),
                 ("cuadrilla", t["cuadrilla_id"], cuadrilla.get(c["cuadrilla"]), t["cuadrilla_id"] == cuadrilla.get(c["cuadrilla"])),
                 ("cantidad", t["cantidad"], num(c["cantidad"]), igual_num(t["cantidad"], num(c["cantidad"]))),
                 ("fecha", t["fecha_inicio"], fecha_iso(c["fecha_compromiso"]), t["fecha_inicio"] == fecha_iso(c["fecha_compromiso"])),
                 ("estado", t["estado"], estados.get(c["estado"], c["estado"]), t["estado"] == estados.get(c["estado"]))]
        mal = comparar_campos(f"{c['cod_compromiso']} / {t['id']}", pares)
        ok += 0 if mal else 1
        detalle += mal
        k = compromisos.get(c["cod_actividad"])
        if k is None:
            det_c.append(f"{c['cod_actividad']}: sin compromiso en la base")
            continue
        pares = [("fecha del compromiso", k["fecha"], fecha_iso(c["fecha_compromiso"]), k["fecha"] == fecha_iso(c["fecha_compromiso"])),
                 ("cuadrilla", k["cuadrilla_id"], cuadrilla.get(c["cuadrilla"]), k["cuadrilla_id"] == cuadrilla.get(c["cuadrilla"])),
                 ("cumplido", k["estado"] == "cumplida", c["estado"] == "CUMPLIDO", (k["estado"] == "cumplida") == (c["estado"] == "CUMPLIDO"))]
        mal = comparar_campos(c["cod_actividad"], pares)
        ok_c += 0 if mal else 1
        det_c += mal
    solo_base = sorted(set(tareas) - {c["cod_actividad"] for c in semana})
    detalle += [f"{t}: tarea de la base que no está en el plan semanal exportado" for t in solo_base]
    filas.append(fila("3. Cruces", "Plan semanal S33 contra las tareas: recinto, partida, cuadrilla, cantidad, fecha y estado",
                      len(semana) + len(solo_base), ok,
                      f"La exportación tiene {len(todos)} compromisos de 8 semanas; se cruzan los {len(semana)} de la semana en curso. "
                      "Estados: CUMPLIDO=cumplida, BLOQUEADO=bloqueada, EN CURSO=en_ejecucion, PENDIENTE=pendiente", detalle))
    filas.append(fila("3. Cruces", "Plan semanal S33 contra el registro de compromisos de la base: fecha, cuadrilla y cumplido",
                      len(semana), ok_c, "Un compromiso por tarea", det_c))
    # bolsa de reservas
    reservas = {r["id"]: r for r in con.execute("SELECT * FROM tareas_reserva")}
    exp = leer_csv(base_exp / "reserva_2026-S33.csv")
    detalle, ok = [], 0
    for r in exp:
        b = reservas.get(r["cod_reserva"])
        if b is None:
            detalle.append(f"{r['cod_reserva']}: no existe en la base")
            continue
        pares = [("recinto", b["recinto_id"], sector.get(r["sector"]), b["recinto_id"] == sector.get(r["sector"])),
                 ("partida", b["partida_id"], partida.get(r["partida_cod"]), b["partida_id"] == partida.get(r["partida_cod"])),
                 ("cuadrilla", b["cuadrilla_id"], cuadrilla.get(r["cuadrilla"]), b["cuadrilla_id"] == cuadrilla.get(r["cuadrilla"])),
                 ("cantidad", b["cantidad"], num(r["cantidad"]), igual_num(b["cantidad"], num(r["cantidad"])))]
        mal = comparar_campos(r["cod_reserva"], pares)
        ok += 0 if mal else 1
        detalle += mal
    solo_base = sorted(set(reservas) - {r["cod_reserva"] for r in exp})
    detalle += [f"{r}: reserva de la base que no está en la exportación" for r in solo_base]
    filas.append(fila("3. Cruces", "Bolsa de reservas contra las tareas de reserva de la base", len(exp) + len(solo_base), ok,
                      "Recinto, partida, cuadrilla y cantidad", detalle))
    # confirmaciones de cuadrillas y subcontratos para los días que vienen
    exp = leer_csv(base_exp / "confirmaciones_2026-S33.csv")
    asistencia = {(a["cuadrilla_id"], a["fecha"]): a for a in con.execute("SELECT * FROM asistencia_cuadrilla")}
    empresa_de = {c["id"]: c["empresa_id"] for c in con.execute("SELECT * FROM cuadrillas")}
    sub = {(s["empresa_id"], s["fecha"]): s["estado"] for s in con.execute("SELECT * FROM confirmacion_subcontrato")}
    respuestas = {"CONFIRMADO": "confirmado", "SIN RESPUESTA": "sin_respuesta", "RECHAZADO": "rechazado"}
    detalle, ok, vistos = [], 0, set()
    for e in exp:
        cua, fecha = cuadrilla.get(e["cuadrilla"]), fecha_iso(e["fecha"])
        a = asistencia.get((cua, fecha))
        if a is None:
            detalle.append(f"{e['cuadrilla']} {fecha}: sin fila de asistencia en la base")
            continue
        vistos.add((cua, fecha))
        resp_base = sub.get((empresa_de.get(cua), fecha))
        pares = [("requeridos", a["requeridos"], num(e["requeridos"]), igual_num(a["requeridos"], num(e["requeridos"]))),
                 ("confirmados", a["confirmados"], num(e["confirmados"]), igual_num(a["confirmados"], num(e["confirmados"]))),
                 ("respuesta de la empresa", resp_base, respuestas.get(e["respuesta_empresa"], e["respuesta_empresa"]),
                  resp_base == respuestas.get(e["respuesta_empresa"]))]
        mal = comparar_campos(f"{cua} {fecha}", pares)
        ok += 0 if mal else 1
        detalle += mal
    solo_base = sorted(set(asistencia) - vistos)
    detalle += [f"{c} {f}: asistencia de la base que no está en la exportación" for c, f in solo_base]
    filas.append(fila("3. Cruces", "Confirmaciones de cuadrillas y subcontratos (días 16 a 19) contra la base",
                      len(exp) + len(solo_base), ok, "Requeridos, confirmados y respuesta de la empresa, por cuadrilla y día",
                      detalle))
    # equipos
    exp = leer_csv(base_exp / "equipos_semana_2026-S33.csv")
    disp = {(d["equipo_id"], d["fecha"]): d for d in con.execute("SELECT * FROM disponibilidad_equipo")}
    equipos = {e["id"]: e for e in con.execute("SELECT * FROM equipos")}
    detalle, ok = [], 0
    for e in exp:
        d = disp.get((e["cod_equipo"], fecha_iso(e["fecha"])))
        if d is None:
            detalle.append(f"{e['cod_equipo']} {e['fecha']}: sin fila en la base")
            continue
        eq = equipos.get(e["cod_equipo"])
        pares = [("total", eq["cantidad"] if eq else None, num(e["total"]), eq is not None and igual_num(eq["cantidad"], num(e["total"]))),
                 ("disponibles", d["disponibles"], num(e["disponibles"]), igual_num(d["disponibles"], num(e["disponibles"]))),
                 ("nota", d["nota"] or "", e["nota"] or "", (d["nota"] or "") == (e["nota"] or ""))]
        mal = comparar_campos(f"{e['cod_equipo']} {fecha_iso(e['fecha'])}", pares)
        ok += 0 if mal else 1
        detalle += mal
    filas.append(fila("3. Cruces", "Disponibilidad de equipos de la semana contra la base", len(exp), ok,
                      "Total, disponibles y nota, por equipo y día", detalle))
    # reportes de terreno (notas de voz ya transcritas)
    exp = leer_csv(base_exp / "reportes_terreno_2026-S33.csv")
    causas = {c["cod_causa"]: c["tipo_base"] for c in leer_csv(base_exp / "catalogo_causas.csv")}
    reportes = {r["id"]: r for r in con.execute("SELECT * FROM reportes")}
    rt = {(r["reporte_id"], r["tarea_id"]): r for r in con.execute("SELECT * FROM reporte_tarea")}
    detalle, ok, vistos = [], 0, set()
    for e in exp:
        r = reportes.get(e["cod_reporte"])
        x = rt.get((e["cod_reporte"], e["cod_actividad"]))
        if r is None or x is None:
            detalle.append(f"{e['cod_reporte']} / {e['cod_actividad']}: no existe en la base")
            continue
        vistos.add((e["cod_reporte"], e["cod_actividad"]))
        fh = e["fecha_hora"]
        fh = f"{fecha_iso(fh)} {fh[11:16]}"
        causa = causas.get(e["cod_causa"]) if e["cod_causa"] else None
        pares = [("fecha y hora", r["fecha_hora"], fh, r["fecha_hora"] == fh),
                 ("transcripción", r["transcripcion"], e["transcripcion"], r["transcripcion"] == e["transcripcion"]),
                 ("avance declarado", x["avance_declarado_pct"], num(e["avance_declarado"]),
                  igual_num(x["avance_declarado_pct"], num(e["avance_declarado"]))),
                 ("causa", x["causa"], causa, x["causa"] == causa)]
        mal = comparar_campos(f"{e['cod_reporte']} / {e['cod_actividad']}", pares)
        ok += 0 if mal else 1
        detalle += mal
    solo_base = sorted(set(rt) - vistos)
    detalle += [f"{a} / {b}: está en la base y no en la exportación" for a, b in solo_base]
    filas.append(fila("3. Cruces", "Reportes de terreno de la semana contra los reportes de la base", len(exp) + len(solo_base),
                      ok, "Fecha y hora, transcripción, tarea, avance declarado y causa. El nombre del rol no se cruza "
                      "(cada sistema lo escribe distinto)", detalle))
    # semanas anteriores (PPC) y la semana en curso
    semanas = {fecha_iso(s["lunes"]): s for s in leer_csv(base_exp / "semanas.csv")}
    resumen = defaultdict(dict)
    for r in leer_csv(base_exp / "resumen_causas.csv"):
        resumen[r["semana_id"]][causas.get(r["cod_causa"], r["cod_causa"])] = int(r["cantidad"])
    detalle, ok, total = [], 0, 0
    for p in con.execute("SELECT * FROM ppc_semanas_anteriores ORDER BY semana_inicio"):
        s = semanas.get(p["semana_inicio"])
        if s is None:
            total += 1
            detalle.append(f"semana del {p['semana_inicio']}: no está en la exportación")
            continue
        causas_base = json.loads(p["causas"])
        causas_exp = resumen.get(s["semana_id"], {})
        pares = [("comprometidas", p["comprometidas"], int(s["compromisos"]), p["comprometidas"] == int(s["compromisos"])),
                 ("cumplidas", p["cumplidas"], int(s["cumplidos"]), p["cumplidas"] == int(s["cumplidos"]))]
        for causa in sorted(set(causas_base) | set(causas_exp)):
            pares.append((f"causa «{causa}»", causas_base.get(causa), causas_exp.get(causa),
                          causas_base.get(causa) == causas_exp.get(causa)))
        total += len(pares)
        ok += sum(1 for x in pares if x[3])
        detalle += comparar_campos(f"{s['semana_id']} (lunes {p['semana_inicio']})", pares)
    obra = con.execute("SELECT * FROM obra").fetchone()
    s33 = semanas.get(obra["semana_inicio"])
    cumplidas_base = con.execute("SELECT count(*) FROM compromisos WHERE estado='cumplida'").fetchone()[0]
    pares = [("la semana en curso existe en la exportación", obra["semana_inicio"], s33["semana_id"] if s33 else None, s33 is not None)]
    if s33:
        pares += [("compromisos de la semana", len(tareas), int(s33["compromisos"]), len(tareas) == int(s33["compromisos"])),
                  ("cumplidos al corte", cumplidas_base, int(s33["cumplidos"]), cumplidas_base == int(s33["cumplidos"]))]
    total += len(pares)
    ok += sum(1 for x in pares if x[3])
    detalle += comparar_campos("semana en curso", pares)
    filas.append(fila("3. Cruces", "PPC: semanas anteriores (comprometidas, cumplidas y causas) y semana en curso", total, ok,
                      "Las causas de la exportación se traducen con su propio catálogo (columna «tipo_base»)", detalle))
    return filas


def cruce_protocolos(con, carpeta):
    exp = leer_csv(carpeta / EXP / "04_Calidad/Exportaciones/protocolos.csv")
    propios = [p for p in exp if re.fullmatch(r"PRO-\d+", p["numeroProtocolo"])]
    base = {p["id"]: p for p in con.execute("SELECT * FROM protocolos")}
    detalle, ok = [], 0
    for p in propios:
        b = base.get(p["numeroProtocolo"])
        if b is None:
            detalle.append(f"{p['numeroProtocolo']}: no existe en la base")
            continue
        pares = [("recinto", b["recinto_id"], p["recintoObra"], b["recinto_id"] == p["recintoObra"]),
                 ("estado", b["estado"], p["estado"].lower(), b["estado"] == p["estado"].lower()),
                 ("fecha", b["fecha"], p["fechaInspeccion"] or None, b["fecha"] == (p["fechaInspeccion"] or None))]
        mal = comparar_campos(p["numeroProtocolo"], pares)
        ok += 0 if mal else 1
        detalle += mal
    solo_base = sorted(set(base) - {p["numeroProtocolo"] for p in propios})
    detalle += [f"{i}: protocolo de la base que no está en la exportación" for i in solo_base]
    return [fila("3. Cruces", "Protocolos de calidad contra los protocolos de la base: recinto, estado y fecha",
                 len(propios) + len(solo_base), ok,
                 f"La exportación tiene {len(exp)} protocolos de toda la obra; la base usa los {len(propios)} «PRO-nn» "
                 "(instalaciones en tabique antes del cierre). Se lee el CSV equivalente a la planilla .xlsx", detalle)]


def cruce_cuadrillas(con, carpeta):
    base = {c["id"]: c for c in con.execute("SELECT c.*, e.nombre AS empresa FROM cuadrillas c JOIN empresas e ON e.id=c.empresa_id")}
    filas = []
    grupos = [g for g in leer_csv(carpeta / EXP / "05_Asistencia/Exportaciones/grupos.csv") if g["cuadrilla_obra"]]
    recursos = leer_csv(carpeta / EXP / "01_Programacion/Corte_2026-12-15/recursos.csv")
    for titulo, filas_exp, col_id, col_n in (("Asistencia: dotación de cada grupo", grupos, "cuadrilla_obra", "dotacion"),
                                              ("Programación: capacidad de cada recurso", recursos, "CodigoExterno", "Capacidad")):
        detalle, ok, total, fuera = [], 0, 0, []
        for g in filas_exp:
            b = base.get(g[col_id])
            if b is None:
                fuera.append(g[col_id])
                continue
            total += 1
            pares = [("trabajadores", b["trabajadores"], num(g[col_n]), igual_num(b["trabajadores"], num(g[col_n])))]
            if "Empresa" in g:
                pares.append(("empresa", b["empresa"], g["Empresa"], b["empresa"] == g["Empresa"]))
            mal = comparar_campos(g[col_id], pares)
            ok += 0 if mal else 1
            detalle += mal
        solo_base = sorted(set(base) - {g[col_id] for g in filas_exp})
        detalle += [f"{c}: cuadrilla de la base que no está en la exportación" for c in solo_base]
        filas.append(fila("3. Cruces", f"{titulo} contra los trabajadores de cada cuadrilla de la base", total + len(solo_base), ok,
                          f"La exportación trae {len(filas_exp)} cuadrillas; {len(fuera)} no están en la base y no se cruzan "
                          f"({', '.join(fuera)})" if fuera else f"{len(filas_exp)} cuadrillas", detalle, solo_en_carpeta=fuera))
    return filas


def cruce_equivalencias(con, carpeta, filas_eq, mapa):
    filas = []
    # a) catálogos: los códigos y nombres que el mapa dice que son «de la base»
    for entidad, tabla, con_nombre in (("recinto", "recintos", False), ("partida", "partidas", True),
                                       ("material", "materiales", True), ("cuadrilla", "cuadrillas", True)):
        base = {f["id"]: f["nombre"] for f in con.execute(f"SELECT id, nombre FROM {tabla}")}
        declarados = {}
        for f in filas_eq:
            if f["entidad"] == entidad:
                declarados[f["codigo_base"]] = f["nombre"]
        detalle, ok = [], 0
        for cod, nombre in sorted(declarados.items()):
            if cod not in base:
                detalle.append(f"{cod} «{nombre}»: el mapa lo da como código de la base y la base no lo tiene")
            elif con_nombre and base[cod] != nombre:
                detalle.append(f"{cod}: nombre en la base «{base[cod]}», en el mapa «{nombre}»")
            else:
                ok += 1
        solo_base = sorted(set(base) - set(declarados))
        detalle += [f"{c}: está en la base y no en el mapa" for c in solo_base]
        filas.append(fila("3. Cruces", f"Mapa de equivalencias: {tabla} (código" + (" y nombre" if con_nombre else "") + ")",
                          len(declarados) + len(solo_base), ok,
                          "El nombre del recinto no se cruza: el mapa le agrega el piso" if not con_nombre else "", detalle))
    # b) artículo de bodega → material: lo que la base tiene confirmado contra el mapa de la carpeta
    articulo = del_sistema(mapa, "material", "compras y bodega", "articulos.COD_ARTICULO")
    detalle, ok, total = [], 0, 0
    for h in con.execute("SELECT * FROM homologacion WHERE tipo='material' AND estado='confirmada' ORDER BY id"):
        if h["codigo_erp"] not in articulo:
            continue
        total += 1
        if articulo[h["codigo_erp"]] == h["codigo_apu"]:
            ok += 1
        else:
            detalle.append(f"{h['codigo_erp']}: base={h['codigo_apu']}, mapa={articulo[h['codigo_erp']]}")
    otras = con.execute("SELECT count(*) FROM homologacion WHERE tipo='material' AND estado='confirmada' "
                        "AND codigo_erp LIKE 'INS-%'").fetchone()[0]
    sin_base = sorted(c for c, m in articulo.items() if not con.execute(
        "SELECT 1 FROM homologacion WHERE tipo='material' AND codigo_erp=?", (c,)).fetchone())
    filas.append(fila("3. Cruces", "Equivalencias confirmadas artículo de bodega → material contra el mapa de la carpeta", total, ok,
                      f"Artículos del mapa que la base no tiene: {len(sin_base)} ({', '.join(sin_base)}). Las {otras} equivalencias "
                      "«INS-…» de la base vienen de una planilla .xlsx y no se cruzan aquí", detalle, solo_en_carpeta=sin_base))
    return filas


def cruce_capturas(con, carpeta):
    tabla = [f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'capturas%'")]
    exp = leer_csv(carpeta / EXP / "07_Imagenes_del_recinto/Exportaciones/capturas.csv")
    dia = {r["idRecorrido"]: r["diaObra"] for r in leer_csv(carpeta / EXP / "07_Imagenes_del_recinto/Exportaciones/recorridos.csv")}
    base = {c["id"]: c for c in con.execute(f"SELECT * FROM {tabla[0]}")}
    detalle, ok = [], 0
    for e in exp:
        b = base.get(e["capturaObra"])
        if b is None:
            detalle.append(f"{e['capturaObra']}: no existe en la base")
            continue
        momento = e["tomadaEn"][:16].replace("T", " ")
        pares = [("recinto", b["recinto_id"], e["recintoObra"], b["recinto_id"] == e["recintoObra"]),
                 ("día", b["dia"], dia.get(e["idRecorrido"]), b["dia"] == dia.get(e["idRecorrido"])),
                 ("fecha y hora (al minuto)", b["fecha_hora"], momento, b["fecha_hora"] == momento),
                 ("x", b["x"], num(e["xObra"]), igual_num(b["x"], num(e["xObra"]))),
                 ("z", b["z"], num(e["zObra"]), igual_num(b["z"], num(e["zObra"]))),
                 ("archivo", b["archivo"], e["archivoObra"], b["archivo"] == e["archivoObra"])]
        mal = comparar_campos(e["capturaObra"], pares)
        ok += 0 if mal else 1
        detalle += mal
    solo_base = sorted(set(base) - {e["capturaObra"] for e in exp})
    detalle += [f"{c}: captura de la base que no está en la exportación" for c in solo_base]
    return [fila("3. Cruces", "Imágenes del recinto: capturas de la exportación contra las capturas de la base",
                 len(exp) + len(solo_base), ok,
                 "Recinto, día, fecha y hora, posición y archivo. La exportación trae segundos; la base guarda hasta el minuto",
                 detalle)]


def cruce_salidas(con, carpeta):
    mov = leer_csv(carpeta / EXP / "03_Compras_y_bodega/Bodega/movimientos.csv")
    hom = homologados(con)
    fechas = sorted({s["fecha"] for s in con.execute("SELECT fecha FROM salidas_bodega")})
    erp = defaultdict(float)
    for m in mov:
        if m["TIPO"] == "SAL" and m["FECHA"] in fechas:
            material, factor = hom.get(m["COD_ARTICULO"], (m["COD_ARTICULO"], 1))
            erp[(m["FECHA"], material)] += num(m["CANTIDAD"]) / factor
    base = defaultdict(float)
    for s in con.execute("SELECT fecha, material_id, cantidad FROM salidas_bodega"):
        base[(s["fecha"], s["material_id"])] += s["cantidad"]
    detalle, ok = [], 0
    for clave in sorted(set(erp) | set(base)):
        if clave in erp and clave in base and igual_num(erp[clave], base[clave]):
            ok += 1
        else:
            detalle.append(f"{clave[0]} {clave[1]}: base={base.get(clave)}, movimientos de bodega={erp.get(clave)}")
    return [fila("3. Cruces", "Salidas de bodega de la base contra los movimientos de salida del sistema de bodega",
                 len(set(erp) | set(base)), ok,
                 f"Suma por material y día, para los días que la base registra ({', '.join(fechas)})", detalle)]


def cruce_cargas(con, carpeta, indice):
    """El registro de cargas de la base nombra archivos: ¿existen en la carpeta y traen las filas que dice?"""
    por_nombre = defaultdict(list)
    for f in indice:
        por_nombre[Path(f["ruta"]).name].append(f["ruta"])
    hom = homologados(con)
    detalle, ok, total, det_f, ok_f, total_f, sin_contar = [], 0, 0, [], 0, 0, []
    for c in con.execute("SELECT * FROM cargas WHERE nivel >= 1 ORDER BY id"):
        nombre = c["origen"].split(" (")[0].strip()
        total += 1
        rutas = por_nombre.get(nombre, [])
        if not rutas:
            detalle.append(f"{c['id']}: «{nombre}» no está en el índice de la carpeta")
            continue
        ok += 1
        ruta = carpeta / rutas[0]
        filas_archivo = cuarentena = None
        if nombre.startswith("EXIST_EMI_"):
            k = leer_csv(ruta)
            filas_archivo = len(k)
            cuarentena = sum(1 for x in k if x["COD_ARTICULO"] not in hom)
        elif nombre.endswith(".json"):
            filas_archivo = len(json.loads(ruta.read_text(encoding="utf-8"))["resultados"])
        elif nombre.endswith(".xml"):
            r8, _ = leer_r8(carpeta)
            filas_archivo = sum(1 for t in r8.values() if re.fullmatch(r"T-\d+", t["extra"].get("Código del plan semanal") or ""))
        elif nombre.startswith("Registro_de_protocolos"):
            p = leer_csv(carpeta / EXP / "04_Calidad/Exportaciones/protocolos.csv")
            filas_archivo = sum(1 for x in p if re.fullmatch(r"PRO-\d+", x["numeroProtocolo"]))
        if filas_archivo is None:
            sin_contar.append(f"{c['id']} «{nombre}»")
            continue
        total_f += 1
        bien = filas_archivo == c["filas"] and (cuarentena is None or cuarentena == c["en_cuarentena"])
        ok_f += 1 if bien else 0
        if not bien:
            det_f.append(f"{c['id']} «{nombre}»: la base dice {c['filas']} filas y {c['en_cuarentena']} en cuarentena; "
                         f"el archivo trae {filas_archivo}" + (f" y {cuarentena} sin equivalencia confirmada" if cuarentena is not None else ""))
    return [
        fila("3. Cruces", "Registro de cargas: los archivos que la base dice haber cargado existen en la carpeta", total, ok,
             "Cargas por archivo (las que llegan por WhatsApp no tienen archivo)", detalle),
        fila("3. Cruces", "Registro de cargas: filas y filas en cuarentena que declara la base contra el archivo", total_f, ok_f,
             "Sin contar: " + ", ".join(sin_contar) + " (planilla .xlsx, no se abre con la biblioteca estándar)" if sin_contar else "",
             det_f),
    ]


# ---------------------------------------------------------------- 4. lectores del producto, sin modelo
def lector_equivalencias(con, carpeta, mapa):
    """agente.fuentes.proponer_equivalencia a ciegas: se borra la tabla de equivalencias en una COPIA en memoria y la
    regla propone, solo con el nombre y la unidad que trae el kárdex, a qué material corresponde cada artículo."""
    from agente import fuentes
    copia = sqlite3.connect(":memory:", isolation_level=None)
    copia.row_factory = sqlite3.Row
    con.backup(copia)
    copia.execute("DELETE FROM homologacion")
    kardex = leer_csv(carpeta / EXP / "03_Compras_y_bodega/Existencias_diarias/EXIST_EMI_2026-12-15.csv")
    articulo = del_sistema(mapa, "material", "compras y bodega", "articulos.COD_ARTICULO")
    semilla = {h["codigo_erp"]: h for h in con.execute("SELECT * FROM homologacion WHERE tipo='material'")}
    detalle, ok, total, det_f, ok_f, total_f = [], 0, 0, [], 0, 0
    propuestas = []
    for k in kardex:
        cod = k["COD_ARTICULO"]
        p = fuentes.proponer_equivalencia(copia, "material", cod, k["DESCRIPCION"], k["UNIDAD"].lower())
        verdad = articulo.get(cod) or (semilla[cod]["codigo_apu"] if cod in semilla else None)
        origen = "mapa de la carpeta" if cod in articulo else "propuesta guardada en la base"
        propuestas.append({"articulo": cod, "descripcion": k["DESCRIPCION"], "unidad": k["UNIDAD"], "propuesto": p["codigo_apu"],
                           "similitud": p["similitud"], "factor": p["factor"], "esperado": verdad, "esperado_segun": origen})
        total += 1
        if p["codigo_apu"] == verdad:
            ok += 1
        else:
            detalle.append(f"{cod} «{k['DESCRIPCION']}»: la regla propone {p['codigo_apu']} (similitud {p['similitud']}); "
                           f"lo correcto según el {origen} es {verdad}")
        if cod in semilla:
            total_f += 1
            # el kárdex escribe la unidad abreviada (TIR, CJA, PLA…); la base guarda el factor ya confirmado
            if p["codigo_apu"] == semilla[cod]["codigo_apu"] and igual_num(p["factor"], semilla[cod]["factor"]):
                ok_f += 1
            else:
                det_f.append(f"{cod}: regla → {p['codigo_apu']} con factor {p['factor']}; base → {semilla[cod]['codigo_apu']} "
                             f"con factor {semilla[cod]['factor']} (propuesto por «{semilla[cod]['propuesto_por']}»)")
    copia.close()
    return [
        fila("4. Lectores sin modelo", "Regla de equivalencias a ciegas: artículo del kárdex → material correcto", total, ok,
             "agente.fuentes.proponer_equivalencia sobre una copia en memoria sin equivalencias previas. Es una propuesta: "
             "en el producto la confirma la oficina técnica una vez", detalle, propuestas=propuestas),
        fila("4. Lectores sin modelo", "Regla de equivalencias a ciegas: mismo material y mismo factor que guarda la base", total_f,
             ok_f, "El factor depende de la unidad: el kárdex la abrevia (KG, TIR, PLA) y se le pasa en minúsculas", det_f),
    ]


def lector_voz(carpeta, indice):
    """ia.audio.analizar (numpy, sin modelo) sobre todas las notas de voz. El módulo se carga por archivo, sin pasar por
    ia/__init__.py, para no importar el cliente del modelo ni la configuración."""
    spec = importlib.util.spec_from_file_location("audio_sin_modelo", RAIZ / "ia" / "audio.py")
    audio = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audio)
    notas = sorted(f["ruta"] for f in indice
                   if f["ruta"].startswith("12_Registro_de_terreno/03_Notas_de_voz/") and f["formato"] in ("wav", "ogg"))
    con_ffmpeg = bool(audio._ruta_ffmpeg())
    filas, resumen = [], {"ffmpeg_disponible": con_ffmpeg, "por_carpeta": {}}
    grupos = defaultdict(list)
    for r in notas:
        grupos[(Path(r).parent.parent.name + "/" + Path(r).parent.name, Path(r).suffix[1:])].append(r)
    duraciones = {}
    for (sub, formato), rutas in sorted(grupos.items()):
        decisiones, detalle, seg_total, voz_total = Counter(), [], 0.0, 0.0
        for r in rutas:
            a = audio.analizar((carpeta / r).read_bytes(), "audio/wav" if formato == "wav" else "audio/ogg")
            decisiones[a["decision"]] += 1
            seg_total += a["seg"]
            voz_total += a["voz_seg"]
            duraciones[r] = a["seg"]
            if a["decision"] != "voz":
                detalle.append(f"{Path(r).name.split('_')[0]}: {a['decision']} ({a['motivo']})")
        via = "numpy sobre el PCM" if formato == "wav" else ("ffmpeg + numpy" if con_ffmpeg else "bandera de voz del códec, sin ffmpeg")
        filas.append(fila("4. Lectores sin modelo", f"Detección de voz en {sub} ({formato.upper()}): notas que dan «voz»",
                          len(rutas), decisiones["voz"],
                          f"{via}; {coma(round(seg_total / 60, 1))} min de audio, {coma(round(voz_total / 60, 1))} min con voz", detalle,
                          decisiones=dict(decisiones)))
        resumen["por_carpeta"][f"{sub} ({formato})"] = dict(decisiones)
    # las mismas notas Ogg sin ffmpeg (como en un equipo que no lo tiene instalado)
    oggs = [r for r in notas if r.endswith(".ogg")]
    if con_ffmpeg and oggs:
        previo = os.environ.get("AUDIO_FFMPEG")
        os.environ["AUDIO_FFMPEG"] = "0"
        try:
            decisiones, detalle = Counter(), []
            for r in oggs:
                a = audio.analizar((carpeta / r).read_bytes(), "audio/ogg")
                decisiones[a["decision"]] += 1
                if a["decision"] == "sin_voz":
                    detalle.append(f"{Path(r).name.split('_')[0]}: {a['decision']} ({a['motivo']})")
        finally:
            if previo is None:
                os.environ.pop("AUDIO_FFMPEG", None)
            else:
                os.environ["AUDIO_FFMPEG"] = previo
        filas.append(fila("4. Lectores sin modelo", "Notas Ogg sin ffmpeg: ninguna nota con voz se descarta como «sin_voz»",
                          len(oggs), len(oggs) - decisiones["sin_voz"],
                          "Sin ffmpeg el lector no puede afirmar «voz»: solo descarta silencio. Si el códec marca actividad "
                          "responde «desconocido» y la nota sigue a transcripción. Resultado: "
                          + ", ".join(f"{n} «{d}»" for d, n in decisiones.most_common()), detalle, decisiones=dict(decisiones)))
        resumen["ogg_sin_ffmpeg"] = dict(decisiones)
    # duración medida en el WAV contra la que declara la planilla de transcripciones de la carpeta
    planilla = carpeta / "12_Registro_de_terreno/03_Notas_de_voz/EMI-TER-NDV-0002_Transcripciones_notas_de_voz.csv"
    if planilla.exists():
        with open(planilla, encoding="utf-8-sig", newline="") as f:
            lineas = [x for x in f.read().splitlines() if not x.startswith("#")]
        detalle, ok, total = [], 0, 0
        for n in csv.DictReader(lineas):
            r = "12_Registro_de_terreno/03_Notas_de_voz/" + (n.get("archivo_wav") or "")
            if r not in duraciones or not n.get("duracion_s"):
                continue
            total += 1
            if abs(duraciones[r] - float(n["duracion_s"])) <= 0.011:
                ok += 1
            else:
                detalle.append(f"{n['id']}: medida={duraciones[r]} s, planilla={n['duracion_s']} s")
        filas.append(fila("4. Lectores sin modelo", "Duración de cada nota WAV medida por el lector contra la planilla de la carpeta",
                          total, ok, "Tolerancia declarada: 0,01 s (las dos cifras vienen redondeadas a centésimas)", detalle))
    return filas, resumen


# ---------------------------------------------------------------- informe
def escribir(resultado):
    SALIDA_JSON.write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
    r, c, b = resultado, resultado["carpeta_resumen"], resultado["base_resumen"]
    md = ["# Base del agente contra la carpeta documental simulada", "",
          f"Corrida del {r['fecha_hora']} · duró {coma(r['segundos'])} s · sin red y sin modelos de lenguaje.", "",
          "La base con la que decide el agente (`schema.sql`, `schema_extra.sql`, `seed.sql`, `seed_extra.sql`, armada en "
          "memoria como lo hace `agente/db.py`) se contrastó contra la carpeta documental simulada de la misma obra ficticia "
          f"(`{r['carpeta']}`): **{miles(c['archivos_en_indice'])} archivos, {coma(c['gb_en_disco'])} GB**, "
          f"{miles(c['escaneados'])} en versión escaneada, {c['generadores']} generadores.", "",
          "Regla de este informe: lo que no calza se anota como «no calza», con su detalle. No se ajustó la base, la semilla "
          "ni los documentos para que calzaran.", "",
          f"**Resumen: {r['totales']['chequeos']} chequeos, {miles(r['totales']['revisados'])} comparaciones, "
          f"{miles(r['totales']['calzan'])} calzan y {miles(r['totales']['no_calzan'])} no calzan.**", "",
          "| Grupo | Chequeos | Revisados | Calzan | No calzan |", "| --- | ---: | ---: | ---: | ---: |"]
    md += [f"| {g['grupo']} | {g['chequeos']} | {miles(g['revisados'])} | {miles(g['calzan'])} | {miles(g['no_calzan'])} |"
           for g in r["por_grupo"]]
    md += ["", "Cómo leer las referencias (grupo 2): la carpeta cubre la obra completa, desde la obra gruesa, con proveedores, "
           "mandante, inspección y cada trabajador. La base del agente guarda solo lo que usa para decidir la semana de "
           f"terminaciones: {b['tareas']} tareas del plan y {b['tareas_reserva']} de reserva, {b['recintos']} recintos, "
           f"{b['partidas']} partidas, {b['materiales']} materiales, {b['personas']} personas por rol y {b['empresas']} "
           "empresas. Las referencias que «no calzan» en ese grupo son códigos que existen en la carpeta y que la base no "
           "tiene; la nota de cada fila dice de qué familia son.", ""]
    grupo = None
    for f in r["chequeos"]:
        if f["grupo"] != grupo:
            grupo = f["grupo"]
            md += ["", f"## {grupo}", "", "| Chequeo | Revisados | Calzan | No calzan | Nota |", "| --- | ---: | ---: | ---: | --- |"]
        md.append(f"| {f['chequeo']} | {miles(f['revisados'])} | {miles(f['calzan'])} | {miles(f['no_calzan'])} | "
                  f"{(f['nota'] or '').replace('|', '/')} |")
    md += ["", "## Formatos de la carpeta", "", "| Formato | Archivos | MB |", "| --- | ---: | ---: |"]
    md += [f"| {p['formato']} | {miles(p['archivos'])} | {coma(p['mb'])} |" for p in c["por_formato"]]
    md += ["", "## Lo que no calza, con detalle", ""]
    hay = False
    for f in r["chequeos"]:
        if f["no_calzan"] or f["detalle"]:
            hay = True
            md.append(f"**{f['chequeo']}** · {miles(f['no_calzan'])} de {miles(f['revisados'])}")
            md += [f"- {d}" for d in f["detalle"][:12]]
            resto = len(f["detalle"]) - 12 + f.get("detalle_omitido", 0)
            if resto > 0:
                md.append(f"- … y {miles(resto)} líneas más (las primeras {MAX_DETALLE} están en el JSON)")
            md.append("")
    if not hay:
        md += ["Nada.", ""]
    md += ["## Lo que no se cruzó y por qué", ""]
    md += [f"- **{x['cruce']}**: {x['motivo']}" for x in r["no_cruzado"]]
    if r["errores"]:
        md += ["", "## Chequeos que no se pudieron ejecutar", ""] + [f"- {e}" for e in r["errores"]]
    md += ["", "## Cómo repetirlo", "", "```", "python evidencia/validar_obra_simulada.py", "```", "",
           "La carpeta documental no va en el repositorio por su tamaño: se recrea con los generadores y se ubica junto al "
           "repositorio (`../obra_simulada`) o se indica con `--carpeta`. Si no está, el script lo dice y muestra este "
           "resultado guardado, sin recalcular nada. El detalle completo está en `obra_simulada_resultado.json`.", ""]
    SALIDA_MD.write_text("\n".join(md), encoding="utf-8")


def miles(n):
    return f"{int(n):,}".replace(",", ".")


def coma(x):
    return str(x).replace(".", ",")


NO_CRUZADO = [
    {"cruce": "Conteos físicos de bodega (viernes 11, 17:00) contra el kárdex",
     "motivo": "no son comparables: el conteo es lo que se contó a mano y el kárdex es el saldo del sistema; que difieran es "
               "justamente lo que el agente revisa."},
    {"cruce": "Asistencia diaria (marcas del reloj control) contra la asistencia de cuadrillas de la base",
     "motivo": "la exportación de asistencia llega hasta el martes 15 y la base guarda las confirmaciones de los días 16 a 19. "
               "No hay un día en común. Sí se cruzó la dotación de cada cuadrilla y las confirmaciones del plan semanal."},
    {"cruce": "Planillas .xlsx (registro de protocolos, análisis de precios unitarios, kárdex por artículo, mapa de equivalencias)",
     "motivo": "el script usa solo la biblioteca estándar y lo que ya está en requirements.txt, que no abre .xlsx. Se usó el "
               "CSV equivalente cuando existe; las recetas del análisis de precios y las equivalencias «INS-…» quedan sin cruzar."},
    {"cruce": "PDF, DOCX, planos DXF, modelos IFC, nubes de puntos y fotografías (la mayor parte de los GB)",
     "motivo": "se verificó que existen, que pesan lo que dice el índice y que sus referencias apuntan a la base; su contenido "
               "no se lee aquí (para eso haría falta un modelo o un lector de cada formato)."},
    {"cruce": "Itemizado, recetas de materiales y precios de la base",
     "motivo": "su fuente en la carpeta son planillas .xlsx y PDF del contrato; no hay exportación CSV o JSON equivalente."},
    {"cruce": "Nombres de personas",
     "motivo": "la base nombra a las personas por rol y la carpeta usa nombres ficticios; se cruzan solo los códigos."},
]


def main():
    ap = argparse.ArgumentParser(description="Contrasta la base del agente contra la carpeta documental simulada.")
    ap.add_argument("--carpeta", default=None, help="carpeta documental simulada (por defecto ../obra_simulada)")
    ap.add_argument("--sin-audio", action="store_true", help="no analiza las notas de voz")
    args = ap.parse_args()
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except Exception:
            pass
    carpeta = Path(args.carpeta).resolve() if args.carpeta else (RAIZ.parent / "obra_simulada")
    try:
        visible = Path(os.path.relpath(carpeta, RAIZ)).as_posix()
    except ValueError:
        visible = carpeta.name
    if not (carpeta / "INDICE.csv").exists():
        print(f"No está la carpeta documental simulada ({visible}): pesa 1,6 GB y no va en el repositorio.")
        print("No se validó nada en esta corrida y no se escribió ningún resultado nuevo.")
        if SALIDA_MD.exists():
            print("Este es el resultado guardado de la última corrida hecha con la carpeta:\n")
            print(SALIDA_MD.read_text(encoding="utf-8"))
        else:
            print("Tampoco hay un resultado guardado en evidencia/.")
        return 0

    inicio = time.time()
    with open(carpeta / "INDICE.csv", encoding="utf-8-sig", newline="") as f:
        indice = list(csv.DictReader(f))
    con = armar_base()
    chequeos, errores, extra = [], [], {}

    def correr(nombre, funcion, *a):
        """Corre un chequeo. Si devuelve (filas, resumen), guarda el resumen aparte."""
        try:
            salida = funcion(*a)
            if isinstance(salida, tuple):
                salida, extra[nombre] = salida
            chequeos.extend(salida)
            print(f"  listo: {nombre}")
        except Exception as exc:                       # un chequeo que falla se informa; no se esconde ni detiene el resto
            texto = str(exc).replace(str(carpeta), visible).replace(str(RAIZ), ".").replace("\\\\", "/")
            errores.append(f"{nombre}: {type(exc).__name__}: {texto}")
            print(f"  NO se pudo ejecutar: {nombre} ({type(exc).__name__}: {texto})")

    print(f"Carpeta: {visible} · {len(indice)} filas en el índice")
    correr("integridad", integridad, carpeta, indice)
    correr("referencias", referencias, con, indice)
    filas_eq, mapa = mapa_equivalencias(carpeta)
    correr("stock", cruce_stock, con, carpeta)
    correr("órdenes de compra", cruce_ordenes, con, carpeta)
    correr("programa R8", cruce_programa, con, carpeta)
    correr("plan semanal", cruce_plan_semanal, con, carpeta, mapa)
    correr("protocolos", cruce_protocolos, con, carpeta)
    correr("cuadrillas", cruce_cuadrillas, con, carpeta)
    correr("mapa de equivalencias", cruce_equivalencias, con, carpeta, filas_eq, mapa)
    correr("imágenes del recinto", cruce_capturas, con, carpeta)
    correr("salidas de bodega", cruce_salidas, con, carpeta)
    correr("registro de cargas", cruce_cargas, con, carpeta, indice)
    correr("regla de equivalencias", lector_equivalencias, con, carpeta, mapa)
    if args.sin_audio:
        errores.append("notas de voz: no se analizaron (--sin-audio)")
    else:
        correr("voz", lector_voz, carpeta, indice)
    obra = con.execute("SELECT nombre, ahora_simulado FROM obra").fetchone()
    resultado = {
        "fecha_hora": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "segundos": round(time.time() - inicio, 1),
        "carpeta": visible,
        "obra": obra["nombre"], "momento_de_la_base": obra["ahora_simulado"],
        "base": "schema.sql + schema_extra.sql + seed.sql + seed_extra.sql, en memoria (modo semilla)",
        "base_resumen": {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in (
            "tareas", "tareas_reserva", "recintos", "partidas", "materiales", "personas", "empresas", "cuadrillas",
            "protocolos", "pedidos", "homologacion", "programa_uid", "compromisos")},
        "sin_red": True, "sin_modelos": True,
        "carpeta_resumen": extra.get("integridad", {}),
        "totales": {"chequeos": len(chequeos), "revisados": sum(c["revisados"] for c in chequeos),
                    "calzan": sum(c["calzan"] for c in chequeos), "no_calzan": sum(c["no_calzan"] for c in chequeos)},
        "por_grupo": [{"grupo": g, "chequeos": sum(1 for c in chequeos if c["grupo"] == g),
                       "revisados": sum(c["revisados"] for c in chequeos if c["grupo"] == g),
                       "calzan": sum(c["calzan"] for c in chequeos if c["grupo"] == g),
                       "no_calzan": sum(c["no_calzan"] for c in chequeos if c["grupo"] == g)}
                      for g in dict.fromkeys(c["grupo"] for c in chequeos)],
        "chequeos": chequeos, "voz": extra.get("voz"), "no_cruzado": NO_CRUZADO, "errores": errores,
    }
    escribir(resultado)
    t = resultado["totales"]
    print(f"\n{t['chequeos']} chequeos · {miles(t['revisados'])} comparaciones · {miles(t['calzan'])} calzan · "
          f"{miles(t['no_calzan'])} no calzan · {resultado['segundos']} s")
    for c in chequeos:
        marca = "ok      " if c["no_calzan"] == 0 else "NO CALZA"
        print(f"  {marca} {c['calzan']:>6}/{c['revisados']:<6} {c['chequeo']}")
    print(f"\nResultado: evidencia/{SALIDA_MD.name} y evidencia/{SALIDA_JSON.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
