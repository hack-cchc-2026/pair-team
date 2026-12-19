"""El ensayo final por texto corre de punta a punta sobre una base propia y deja el guion y las cifras."""
import json

import pytest


@pytest.fixture
def ensayo(tmp_path, monkeypatch):
    monkeypatch.setenv("OBRA_DB", str(tmp_path / "ensayo.db"))
    monkeypatch.setenv("IA_APAGADA", "1")
    from agente import ensayo as modulo
    cifras = modulo.correr(tmp_path / "ensayo.db", tmp_path / "salida")
    return tmp_path / "salida", cifras


def test_escribe_guion_y_cifras(ensayo):
    carpeta, cifras = ensayo
    md = (carpeta / "ensayo_final.md").read_text(encoding="utf-8")
    datos = json.loads((carpeta / "cifras.json").read_text(encoding="utf-8"))
    assert datos["ppc"]["semana"]["comprometidas"] == cifras["ppc"]["semana"]["comprometidas"]
    for clave in ("martes", "mensajes", "escalamientos", "reservas", "hh_protegidas", "ppc", "causas",
                  "embudos", "bolsa", "cambios_programa", "omitidos"):
        assert clave in datos, clave
    for titulo in ("## Martes 15 de diciembre", "## Miércoles 16 de diciembre", "## Viernes 18 de diciembre",
                   "Last Planner: PPC de la semana", "| Hora | De | A | Mensaje | Botones |"):
        assert titulo in md, titulo
    assert "360" not in md


def test_martes_sin_errores_y_con_cifras(ensayo):
    _, cifras = ensayo
    errores_martes = [o for o in cifras["omitidos"] if o.startswith("2026-12-15") and "Error" in o]
    assert not errores_martes, errores_martes
    m = cifras["martes"]
    assert m["tareas_revisadas"] > 0
    assert m["bloqueadas"] >= 1
    assert cifras["mensajes"]["salientes"] > 10


def test_reservas_embudos_y_ppc(ensayo):
    carpeta, cifras = ensayo
    assert cifras["embudos"]["T-017"]["propuesta"] == "TR-05"
    assert cifras["embudos"]["T-020"]["propuesta"] == "T-035"
    assert cifras["embudos"]["T-023"]["propuesta"] is None
    assert sorted(cifras["bolsa"]["pasan"]) == ["TR-01", "TR-05", "TR-06"]
    assert cifras["reservas"]["aceptadas"] >= 1
    assert cifras["hh_protegidas"]["hh"] > 0
    s = cifras["ppc"]["semana"]
    assert s["comprometidas"] > 0 and 0 <= s["ppc"] <= 100
    assert (carpeta / "cambios_programa.csv").read_bytes().startswith(b"\xef\xbb\xbf")
    assert "<Project" in (carpeta / "cambios_programa.xml").read_text(encoding="utf-8")


def test_ningun_mensaje_en_cola_ni_totales_que_se_contradicen(ensayo):
    """Bloqueante de la verificación 1: el guion mostraba mensajes a las «23:59» (la cola) y totales distintos."""
    carpeta, cifras = ensayo
    md = (carpeta / "ensayo_final.md").read_text(encoding="utf-8")
    assert "| 23:59 |" not in md and "9999" not in md
    assert not any(d.startswith("9999") for d in cifras["mensajes"]["por_dia"])
    assert cifras["mensajes"]["martes"] == sum(cifras["mensajes"]["martes_por_persona"].values())
    assert sum(cifras["mensajes"]["por_dia"].values()) == cifras["mensajes"]["salientes"]
    assert f"| {cifras['mensajes']['martes']} |" in md


def test_ppc_segun_last_planner_y_que_cifra_es_cual(ensayo):
    """ESPEC §15.7: el PPC cuenta solo el plan semanal; las reservas de la bolsa van aparte; T-010 no cuenta."""
    carpeta, cifras = ensayo
    p = cifras["ppc"]
    bolsa = {x["tarea_id"] for x in p["trabajo_de_reserva"]["bolsa"]["tareas"]}
    assert bolsa and all(t.startswith("TR-") for t in bolsa)
    ref = p["referencia_no_es_ppc"]
    assert ref["comprometidas"] - p["semana"]["comprometidas"] == len(bolsa)
    m = p["martes_1930"]
    assert (m["dia"]["cumplidas"], m["dia"]["comprometidas"], m["dia"]["ppc"]) == (5, 7, 71)
    assert ("T-010", "otra", "imagen") in [tuple(x) for x in m["no_cumplidas"]]
    assert sum(o["n"] for o in p["causas_por_origen"]) == sum(x["n"] for x in p["pareto"])
    assert p["semana_anterior_ppc"] == p["anteriores"][-1]["ppc"] and "variacion_puntos" not in p
    md = (carpeta / "ensayo_final.md").read_text(encoding="utf-8")
    # arquitectura M2: la cifra «de referencia» (que daba el mismo número que el PPC) ya no se publica en el guion
    assert "Qué cifra es cuál" in md and "no entran al PPC" in md and "NO es el PPC" not in md
    assert "falta que el capataz las confirme" not in md and "las propuse yo" not in md
    assert " 1 puntos)" not in md


def test_restricciones_por_dia_y_hh_destrabadas(ensayo):
    """Ronda 3: el agente sale a buscar la restricción y la mayoría se resuelve con la respuesta. Por día:
    detectadas, liberadas por respuesta (con hora y quién), escaladas, con reserva, vencidas y HH destrabadas."""
    carpeta, cifras = ensayo
    rpd = cifras["restricciones_por_dia"]
    assert set(rpd) == {"2026-12-15", "2026-12-16", "2026-12-17"}
    for d in rpd.values():
        assert sum(d["al_corte"].values()) == d["en_juego"] == d["detectadas"] + d["de_dias_anteriores"]
    m = rpd["2026-12-15"]
    assert m["detectadas"] >= 10 and m["al_corte"]["liberada_por_respuesta"] >= 2
    assert all(x.get("respondio") and x["hora"] for x in m["al_corte_detalle"]["liberada_por_respuesta"])
    assert m["tareas_liberadas_por_respuesta"] >= 3 and m["hh_destrabadas"] > 0
    assert cifras["hh_destrabadas"]["hh"] > 0
    s = cifras["restricciones_semana"]
    assert s["total"] == sum(s["situacion_final"].values()) and s["situacion_final"].get("liberada_por_respuesta")
    md = (carpeta / "ensayo_final.md").read_text(encoding="utf-8")
    assert "## Restricciones: qué pasó con cada una al corte de las 19:30" in md
    assert "no tenía esa pregunta abierta" not in md          # un paso que no hizo falta no se muestra


def test_relato_del_martes_con_numeros_calculados(ensayo):
    """Coordinador (ronda 3): el subcontrato no contesta a las 18:00, el recordatorio de las 18:30 lo mueve y a las
    18:40 confirma con su botón; el relato del martes sale de la foto de las 19:30, no escrito a mano."""
    carpeta, cifras = ensayo
    r = cifras["relato_martes"]
    assert (r["liberadas_por_respuesta"] + r["con_reserva"] + r["escaladas_19"] + r["escaladas_al_tiro"]
            + r["vencidas"] + r["en_seguimiento"]) == r["detectadas"] == sum(r["por_origen"].values())
    assert r["despues_del_recordatorio"] >= 1 and r["liberadas_por_respuesta"] >= 3
    assert f"De {r['detectadas']} restricciones detectadas el martes" in r["texto"]
    assert f"{r['liberadas_por_respuesta']} se liberaron por WhatsApp antes de las 19:30" in r["texto"]
    md = (carpeta / "ensayo_final.md").read_text(encoding="utf-8")
    assert "Quedaron liberadas: mañana miércoles parten puertas" in md
    martes = md.split("## Miércoles")[0]
    a_las_19 = martes.split("### 19:00 · Escalamiento")[1].split("### 19:30")[0]
    assert "subcontrato" not in a_las_19.lower()              # lo liberado ya no se escala


def test_encuadre_y_trazabilidad_del_ppc(ensayo):
    carpeta, cifras = ensayo
    md = (carpeta / "ensayo_final.md").read_text(encoding="utf-8")
    p = cifras["ppc"]
    enc = p["que_cifra_es_cual"]["encuadre"]
    assert enc.startswith("Semana simulada para mostrar los mecanismos") and "Cada punto tiene detrás" not in enc
    assert f"De las {p['semana']['cumplidas']} tareas cumplidas, {len(p['trazabilidad'])} tienen nombre y código" in enc
    traz = p["trazabilidad"]
    assert traz and {x["partio_por"] for x in traz} <= {"respuesta", "reserva"}
    cumplidas = len(traz)
    assert cumplidas <= p["semana"]["cumplidas"]
    assert all(x["codigo"] for x in traz)
    assert all(x["codigo"].startswith("CP-") for x in traz if x["partio_por"] == "reserva")
    assert {"T-034", "T-035"} <= {x["tarea_id"] for x in traz if x["partio_por"] == "reserva"}
    assert "¿De dónde salen esos puntos?" in md


def test_homologacion_en_vivo_sin_pasos_omitidos(ensayo):
    """ESPEC §15.11: la pregunta del código nuevo va en el mensaje de las 18:00 de oficina técnica y se contesta con
    su botón; el ensayo no omite ningún paso."""
    carpeta, cifras = ensayo
    assert cifras["omitidos"] == [], cifras["omitidos"]
    md = (carpeta / "ensayo_final.md").read_text(encoding="utf-8")
    assert "apareció un código nuevo: 40-118" in md and "| Sí, es el mismo · No |" in md
    assert "HOM-028 (40-118): confirmada" in md
    assert "Anotado: 40-118 es «Pasta muro (saco de 25 kg)»" in md

