"""ESPEC §24 · STOCK: backend de «Configuración de la obra» (/obra): equipo, cuadrillas, carga semanal, receta,
confirmaciones de oficina técnica, reloj y bitácora. Cada prueba parte de una copia de la obra del martes 18:00."""
import hashlib
import json
import os
import sqlite3

import pytest

from agente import configuracion as cf
from agente import demo
from agente.db import abrir, autorizados_en_obra


def _copiar(origen, destino):
    a, b = sqlite3.connect(origen), sqlite3.connect(destino)
    a.backup(b)
    b.close()
    a.close()


@pytest.fixture(scope="module")
def foto(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("obra_config")
    base = str(carpeta / "camino.db")
    antes = {k: os.environ.get(k) for k in ("OBRA_DB", "IA_APAGADA", "RESPUESTAS_SIMULADAS", "TELEFONOS_REALES",
                                            "CANCHA_EN_VIVO")}
    os.environ.update(OBRA_DB=base, IA_APAGADA="1", RESPUESTAS_SIMULADAS="")
    os.environ.pop("TELEFONOS_REALES", None)
    os.environ.pop("CANCHA_EN_VIVO", None)
    try:
        demo.reiniciar("demo")
        demo.saltar("18:00")
        _copiar(base, carpeta / "t1800.db")
    finally:
        for k, v in antes.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return carpeta


@pytest.fixture
def obra(foto, tmp_path, monkeypatch):
    base = tmp_path / "obra.db"
    _copiar(foto / "t1800.db", base)
    monkeypatch.setenv("OBRA_DB", str(base))
    monkeypatch.delenv("CANCHA_EN_VIVO", raising=False)
    return base


def _huella(c, tablas=("materiales", "pedidos", "protocolos", "tareas", "cargas", "homologacion", "personas",
                       "cuadrillas", "receta_material", "receta_requisito", "restricciones", "mensajes")):
    h = hashlib.sha256()
    for t in tablas:
        for f in c.execute(f"SELECT * FROM {t} ORDER BY rowid"):
            h.update(repr(tuple(f)).encode())
    return h.hexdigest()


# ================================================================ equipo
def test_equipo_por_cargo_con_telefono_enmascarado(obra):
    with abrir() as c:
        gente = cf.equipo(c)
    cap = next(p for p in gente if p["id"] == "PER-CAP-TAB")
    assert cap["cargo"] == "Capataz de tabiquería"
    assert cap["telefono"] == "···0005" and "telefono_completo" not in cap
    assert cap["cuadrillas"] == [{"id": "CUA-TAB", "nombre": "Tabiquería"}]
    assert cap["estado_whatsapp_clave"] == "sin_autorizar" and cap["activo"] is True
    # nunca un nombre propio: el cargo es el rol con su especialidad o empresa
    assert {p["cargo"] for p in gente} >= {"Jefe de terreno", "Oficina técnica", "Bodeguero", "Subcontrato sanitario"}
    with abrir() as c:
        assert cf.persona(c, "PER-CAP-TAB")["telefono_completo"] == "+56 9 0000 0005"


def test_agregar_persona_valida_telefono_rol_y_permiso(obra):
    with abrir() as c:
        nueva = cf.agregar_persona(c, "capataz", "TAB", "+56 9 1234 5678", "PER-JT")
        assert nueva["cargo"] == "Capataz de tabiquería (2)"
        assert nueva["empresa_id"] == "EMP-TAB" and nueva["whatsapp_autorizado"] is False
        assert cf.persona(c, nueva["id"])["telefono_completo"] == "+56 9 1234 5678"
        sub = cf.agregar_persona(c, "contacto_subcontrato", "sanitaria", "56987654321", "jefe_terreno")
        assert sub["cargo"] == "Subcontrato sanitario (2)" and sub["empresa_id"] == "EMP-SAN"
        bod = cf.agregar_persona(c, "bodega", "", "+56 9 5555 1111", "PER-JT")
        assert bod["cargo"] == "Bodeguero (2)" and bod["empresa_id"] == "EMP-CON"
        with pytest.raises(ValueError, match="código de país"):
            cf.agregar_persona(c, "capataz", "TAB", "9 1234 5678", "PER-JT")
        with pytest.raises(ValueError, match="Rol desconocido"):
            cf.agregar_persona(c, "maestro", "TAB", "+56 9 1234 0000", "PER-JT")
        with pytest.raises(ValueError, match="ya es de otra persona"):
            cf.agregar_persona(c, "capataz", "CIE", "+56 9 1234 5678", "PER-JT")
        with pytest.raises(PermissionError, match="jefe de terreno"):
            cf.agregar_persona(c, "capataz", "TAB", "+56 9 1234 9999", "PER-OT")
        b = cf.bitacora(c)
    assert b[0]["quien"] == "Jefe de terreno" and b[0]["seccion"] == "equipo"
    assert "Bodeguero (2)" in b[0]["despues"] and b[0]["antes"] == "—"


def test_normalizar_telefono():
    assert cf.normalizar_telefono("+56 9 1234-5678") == "+56 9 1234 5678"
    assert cf.normalizar_telefono("0056912345678") == "+56 9 1234 5678"
    assert cf.normalizar_telefono("+54 9 11 2345 6789") == "+5491123456789"
    assert cf.normalizar_telefono("") is None
    for malo in ("912345678", "+56 9 1234 567", "+56 9 1234 5678 ext", "hola"):
        with pytest.raises(ValueError):
            cf.normalizar_telefono(malo)
    assert cf.enmascarar("+56 9 1234 4321") == "···4321"


def test_autorizar_whatsapp_fuera_de_en_vivo_solo_guarda(obra):
    with abrir() as c:
        r = cf.autorizar_whatsapp(c, "PER-CAP-TAB", True, "PER-JT")
        assert r["texto_confirmacion"] == "El agente podrá escribirle por WhatsApp a ···0005. ¿Autorizar?"
        assert r["whatsapp_autorizado"] is True and r["en_vivo"] is False
        assert r["estado_whatsapp_clave"] in ("falta_hola", "abierta")
        assert c.execute("SELECT chat_id FROM personas WHERE id='PER-CAP-TAB'").fetchone()[0] is None
        # las de la semilla nunca quedan autorizadas solas
        assert c.execute("SELECT count(*) FROM personas WHERE whatsapp_autorizado=1").fetchone()[0] == 1


def test_autorizar_whatsapp_en_vivo_llena_chat_id_y_estado(obra, monkeypatch):
    monkeypatch.setenv("CANCHA_EN_VIVO", "1")
    with abrir() as c:
        nueva = cf.agregar_persona(c, "capataz", "CIE", "+56 9 7777 4321", "PER-JT")
        assert nueva["estado_whatsapp_clave"] == "sin_autorizar"
        r = cf.autorizar_whatsapp(c, nueva["id"], True, "PER-JT")
        assert r["en_vivo"] is True and r["estado_whatsapp"] == "autorizado, falta que escriba «hola»"
        assert c.execute("SELECT chat_id FROM personas WHERE id=?", (nueva["id"],)).fetchone()[0] == "+56 9 7777 4321"
        assert (nueva["id"], "+56 9 7777 4321") in autorizados_en_obra(c)
        reloj = c.execute("SELECT ahora_simulado FROM obra").fetchone()[0]
        c.execute("INSERT INTO mensajes(id, fecha_hora, direccion, persona_id, texto) VALUES('MSG-9001', ?, 'entrante', ?, "
                  "'hola')", (reloj, nueva["id"]))
        assert cf.persona(c, nueva["id"])["estado_whatsapp"] == f"conversación abierta (último mensaje {reloj[11:16]})"
        r = cf.autorizar_whatsapp(c, nueva["id"], False, "PER-JT")
        assert r["estado_whatsapp_clave"] == "sin_autorizar"
        assert c.execute("SELECT chat_id FROM personas WHERE id=?", (nueva["id"],)).fetchone()[0] is None
        cf.desactivar_persona(c, nueva["id"], "PER-JT")
        with pytest.raises(ValueError, match="inactiva"):
            cf.autorizar_whatsapp(c, nueva["id"], True, "PER-JT")


def test_cambiar_telefono_de_un_autorizado_le_quita_la_autorizacion(obra):
    with abrir() as c:
        cf.autorizar_whatsapp(c, "PER-BOD", True, "PER-JT")
        r = cf.editar_persona(c, "PER-BOD", "PER-JT", telefono="+56 9 4444 4321")
        assert r["autorizacion_retirada"] is True and r["whatsapp_autorizado"] is False
        assert r["telefono"] == "···4321"
        sin = cf.editar_persona(c, "PER-BOD", "PER-JT", telefono="+56944444321")
        assert sin["sin_cambios"] is True
        assert cf.bitacora(c)[0]["antes"].startswith("teléfono: ···0004")


def test_desactivar_nunca_borra_y_protege_lo_que_el_agente_necesita(obra):
    with abrir() as c:
        with pytest.raises(ValueError, match="capataz de la cuadrilla Tabiquería"):
            cf.desactivar_persona(c, "PER-CAP-TAB", "PER-JT")
        with pytest.raises(ValueError, match="única persona activa"):
            cf.desactivar_persona(c, "PER-JT", "PER-JT")
        cf.agregar_persona(c, "oficina_tecnica", "", "+56 9 2222 0000", "PER-JT")
        with pytest.raises(ValueError, match="1 restricción pendiente"):   # RES-0006, el protocolo del 401
            cf.desactivar_persona(c, "PER-OT", "PER-JT")
        nueva = cf.agregar_persona(c, "capataz", "PIN", "+56 9 3333 0000", "PER-JT")
        r = cf.desactivar_persona(c, nueva["id"], "PER-JT")
        assert r["activo"] is False
        assert c.execute("SELECT count(*) FROM personas WHERE id=?", (nueva["id"],)).fetchone()[0] == 1
        assert cf.desactivar_persona(c, nueva["id"], "PER-JT", activo=True)["activo"] is True


def test_reemplazar_persona_el_cargo_conserva_su_id_y_sus_pendientes(obra):
    with abrir() as c:
        pendientes = c.execute("SELECT id FROM restricciones WHERE responsable_id='PER-OT' AND estado IN "
                               "('abierta','en_seguimiento','escalada') ORDER BY id").fetchall()
        assert pendientes
        r = cf.reemplazar_persona(c, "PER-OT", por="PER-JT", telefono="+56 9 8888 4321")
        assert r["cargo_id"] == "PER-OT" and r["persona"]["telefono"] == "···4321"
        assert r["persona"]["cargo"] == "Oficina técnica"
        assert "pasan a la persona nueva" in r["texto"] and "Falta autorizar su WhatsApp" in r["texto"]
        anterior = c.execute("SELECT * FROM personas WHERE id=?", (r["anterior_id"],)).fetchone()
        assert anterior["activo"] == 0 and anterior["telefono"] == "+56 9 0000 0002"
        assert anterior["nombre"] == "Oficina técnica (anterior)"
        # las restricciones pendientes siguen en el cargo: ahora las recibe la persona nueva
        assert c.execute("SELECT id FROM restricciones WHERE responsable_id='PER-OT' AND estado IN "
                         "('abierta','en_seguimiento','escalada') ORDER BY id").fetchall() == pendientes
        assert cf.persona(c, "PER-OT")["estado_whatsapp_clave"] == "sin_autorizar"


def test_reemplazar_en_vivo_el_numero_anterior_deja_de_recibir(obra, monkeypatch):
    monkeypatch.setenv("CANCHA_EN_VIVO", "1")
    monkeypatch.setenv("TELEFONOS_REALES", "PER-CAP-CIE:+56911112222")
    with abrir() as c:
        c.execute("UPDATE personas SET chat_id='+56911112222' WHERE id='PER-CAP-CIE'")
        cf.reemplazar_persona(c, "PER-CAP-CIE", por="PER-JT", telefono="+56 9 3333 4444")
        assert c.execute("SELECT chat_id FROM personas WHERE id='PER-CAP-CIE'").fetchone()[0] is None
        r = cf.autorizar_whatsapp(c, "PER-CAP-CIE", True, "PER-JT")
        assert c.execute("SELECT chat_id FROM personas WHERE id='PER-CAP-CIE'").fetchone()[0] == "+56 9 3333 4444"
        assert r["estado_whatsapp_clave"] == "falta_hola"


def test_reemplazar_con_persona_nueva_trae_su_hola_y_su_autorizacion(obra):
    with abrir() as c:
        nueva = cf.agregar_persona(c, "capataz", "TAB", "+56 9 6666 4321", "PER-JT")
        cf.autorizar_whatsapp(c, nueva["id"], True, "PER-JT")
        reloj = c.execute("SELECT ahora_simulado FROM obra").fetchone()[0]
        c.execute("INSERT INTO mensajes(id, fecha_hora, direccion, persona_id, texto) VALUES('MSG-9002', ?, 'entrante', ?, "
                  "'hola')", (reloj, nueva["id"]))
        r = cf.reemplazar_persona(c, "PER-CAP-TAB", nueva["id"], "PER-JT")
        assert r["cargo_id"] == "PER-CAP-TAB" and r["anterior_id"] == nueva["id"]
        assert r["persona"]["whatsapp_autorizado"] is True and r["persona"]["estado_whatsapp_clave"] == "abierta"
        assert c.execute("SELECT persona_id FROM mensajes WHERE id='MSG-9002'").fetchone()[0] == "PER-CAP-TAB"
        assert c.execute("SELECT capataz_id FROM cuadrillas WHERE id='CUA-TAB'").fetchone()[0] == "PER-CAP-TAB"
        arch = c.execute("SELECT * FROM personas WHERE id=?", (nueva["id"],)).fetchone()
        assert arch["activo"] == 0 and arch["telefono"] == "+56 9 0000 0005"
        assert arch["nombre"] == "Capataz de tabiquería (anterior)"
        with pytest.raises(ValueError, match="mismo rol"):
            otro = cf.agregar_persona(c, "bodega", "", "+56 9 6666 0001", "PER-JT")
            cf.reemplazar_persona(c, "PER-CAP-CIE", otro["id"], "PER-JT")


# ================================================================ cuadrillas
def test_cuadrillas_y_editar(obra):
    with abrir() as c:
        q = next(x for x in cf.cuadrillas(c) if x["id"] == "CUA-TAB")
        assert q["capataz"] == "Capataz de tabiquería" and q["trabajadores"] == 4
        assert [p["id"] for p in q["partidas"]] == ["TAB-EST", "TAB-PLA"]
        r = cf.editar_cuadrilla(c, "CUA-TAB", trabajadores="5", por="PER-JT")
        assert r["trabajadores"] == 5 and r["sin_cambios"] is False
        for malo in (0, 51, "4,5", "muchos"):
            with pytest.raises(ValueError, match="trabajadores"):
                cf.editar_cuadrilla(c, "CUA-TAB", trabajadores=malo, por="PER-JT")
        with pytest.raises(ValueError, match="rol de capataz"):
            cf.editar_cuadrilla(c, "CUA-TAB", capataz_id="PER-BOD", por="PER-JT")
        with pytest.raises(PermissionError):
            cf.editar_cuadrilla(c, "CUA-TAB", trabajadores=3, por="PER-OT")
        with pytest.raises(LookupError):
            cf.editar_cuadrilla(c, "CUA-XXX", trabajadores=3, por="PER-JT")
        nueva = cf.agregar_persona(c, "capataz", "TAB", "+56 9 1212 3434", "PER-JT")
        abiertas = c.execute("SELECT r.id FROM restricciones r JOIN tareas t ON t.id=r.tarea_id WHERE t.cuadrilla_id='CUA-TAB' "
                             "AND r.responsable_id='PER-CAP-TAB' AND r.estado IN ('abierta','en_seguimiento','escalada')"
                             ).fetchall()
        r = cf.editar_cuadrilla(c, "CUA-TAB", capataz_id=nueva["id"], por="PER-JT")
        assert r["capataz_id"] == nueva["id"]
        for (rid,) in abiertas:
            assert c.execute("SELECT responsable_id FROM restricciones WHERE id=?", (rid,)).fetchone()[0] == nueva["id"]
        assert cf.bitacora(c)[0]["antes"] == "capataz: Capataz de tabiquería"


# ================================================================ carga semanal
@pytest.mark.parametrize("fuente", ["programa", "existencias", "ordenes", "protocolos"])
def test_plantilla_ida_y_vuelta_sin_cambios_no_mueve_nada(obra, fuente):
    with abrir() as c:
        antes = _huella(c)
        b = cf.plantilla_csv(c, fuente)
        assert b.startswith(b"\xef\xbb\xbf") and b";" in b.splitlines()[0]
        pv = cf.previsualizar(c, fuente, b)
        assert pv["sin_cambios"] is True and not pv["errores"] and not pv["cambios"], pv
        assert pv["filas"] > 0 and pv["resumen"].startswith("Sin cambios")
        r = cf.aplicar_carga(c, fuente, b, "PER-OT")
        assert r["aplicado"] is False and r["sin_cambios"] is True
        # también con coma como separador (Excel en inglés) y sin BOM
        texto = b.decode("utf-8-sig").replace(";", "|")
        import csv
        import io
        filas = [l.split("|") for l in texto.splitlines()]
        buf = io.StringIO()
        csv.writer(buf, delimiter=",").writerows(filas)
        assert cf.previsualizar(c, fuente, buf.getvalue().encode("utf-8"))["sin_cambios"] is True
        assert _huella(c) == antes
        assert not cf.bitacora(c)


def test_registrar_sin_cambios_solo_renueva_la_frescura(obra):
    with abrir() as c:
        antes = _huella(c, tablas=("materiales", "pedidos", "protocolos", "tareas"))
        c.execute("UPDATE obra SET ahora_simulado='2026-12-23 18:00'")       # 8 días después: protocolos atrasados
        assert {f["fuente"]: f for f in cf.fuentes_carga(c)}["protocolos"]["estado"] == "atrasada"
        r = cf.aplicar_carga(c, "protocolos", cf.plantilla_csv(c, "protocolos"), "PER-OT", registrar_sin_cambios=True)
        assert r["aplicado"] is True and r["cambios"] == 0 and r["carga_id"]
        f = {f["fuente"]: f for f in cf.fuentes_carga(c)}["protocolos"]
        assert f["estado"] == "al_dia" and f["ultima"] == "2026-12-23 18:00" and "/obra" in f["origen"]
        assert _huella(c, tablas=("materiales", "pedidos", "protocolos", "tareas")) == antes


def test_existencias_con_cambios_errores_y_codigo_nuevo(obra):
    csv_ = ("\ufeffcodigo;material;unidad;stock\r\n"
            "MAT-PASTA;Pasta muro;saco;40,5\r\n"
            "40-103;PLANCHA YESO CARTON;plancha;120\r\n"
            "99-001;SELLADOR ACRILICO 300ML;un;12\r\n").encode("utf-8")
    with abrir() as c:
        pv = cf.previsualizar(c, "existencias", csv_)
        assert pv["filas"] == 3 and not pv["errores"] and pv["sin_cambios"] is False
        cambios = {x["id"]: x for x in pv["cambios"]}
        assert cambios["MAT-PASTA"]["antes"] == {"stock": 26.0} and cambios["MAT-PASTA"]["despues"] == {"stock": 40.5}
        assert cambios["MAT-YC"]["despues"] == {"stock": 120.0}          # código ERP homologado → material del APU
        assert [q["codigo"] for q in pv["cuarentena"]] == ["99-001"]
        # nunca se borra lo que no viene
        assert all(x["accion"] in ("agregar", "modificar") for x in pv["cambios"])
        antes_tornillos = c.execute("SELECT stock FROM materiales WHERE id='MAT-TORN'").fetchone()[0]
        r = cf.aplicar_carga(c, "existencias", csv_, "PER-OT")
        assert r["aplicado"] is True and r["cambios"] == 2 and r["cuarentena"] == 1
        assert c.execute("SELECT stock FROM materiales WHERE id='MAT-PASTA'").fetchone()[0] == 40.5
        assert c.execute("SELECT stock FROM materiales WHERE id='MAT-TORN'").fetchone()[0] == antes_tornillos
        reloj = c.execute("SELECT ahora_simulado FROM obra").fetchone()[0]
        assert c.execute("SELECT valor FROM ajustes WHERE clave='erp_base:MAT-PASTA'").fetchone()[0] == reloj
        carga = c.execute("SELECT * FROM cargas WHERE id=?", (r["carga_id"],)).fetchone()
        assert carga["fuente"] == "stock" and carga["filas"] == 3 and carga["en_cuarentena"] == 1
        assert "99-001" in carga["motivo"] and carga["cargado_en"] == reloj
        h = c.execute("SELECT * FROM homologacion WHERE codigo_erp='99-001'").fetchone()
        assert h["estado"] == "propuesta"
        b = cf.bitacora(c)[0]
        assert b["seccion"] == "carga" and b["quien"] == "Oficina técnica" and "40,5" in b["despues"]
        frescura = {f["fuente"]: f for f in cf.fuentes_carga(c)}
        assert frescura["existencias"]["ultima"] == reloj and frescura["existencias"]["en_cuarentena"] == 1


def test_existencias_con_errores_no_escribe_nada(obra):
    csv_ = "codigo,material,unidad,stock\nMAT-PASTA,Pasta,saco,-3\nMAT-YC,Plancha,kg,10\nMAT-LATEX,Latex,tineta,\"1,5\"\n"
    with abrir() as c:
        antes = _huella(c)
        pv = cf.previsualizar(c, "existencias", csv_.encode("cp1252"))
        assert [e["fila"] for e in pv["errores"]] == [2, 3]
        assert "mayor o igual a 0" in pv["errores"][0]["texto"] and "la unidad es plancha" in pv["errores"][1]["texto"]
        assert pv["cambios"][0]["despues"] == {"stock": 1.5}
        with pytest.raises(ValueError, match="2 errores"):
            cf.aplicar_carga(c, "existencias", csv_, "PER-OT")
        assert _huella(c) == antes
        with pytest.raises(PermissionError, match="oficina técnica"):
            cf.aplicar_carga(c, "existencias", csv_, "PER-JT")
        falta = cf.previsualizar(c, "existencias", "codigo;material\nMAT-YC;x\n")
        assert falta["errores"][0]["fila"] == 1 and "«stock»" in falta["errores"][0]["texto"]


def test_numeros_fechas_y_csv_ambiguo():
    assert cf.numero_csv("40,5") == 40.5 and cf.numero_csv("1.200") == 1200 and cf.numero_csv("1.234,5") == 1234.5
    assert cf.numero_csv("0.125") == 0.125 and cf.numero_csv("26.0") == 26.0 and cf.numero_csv("x") is None
    assert cf.fecha_csv("16-12-2026") == cf.fecha_csv("16/12/2026") == cf.fecha_csv("2026-12-16") == "2026-12-16"
    assert cf.hora_csv("7:30") == "07:30" and cf.hora_csv("25:00") is None


def test_coma_decimal_sin_comillas_y_codigo_repetido_son_errores(obra):
    with abrir() as c:
        pv = cf.previsualizar(c, "existencias", "codigo,material,unidad,stock\nMAT-LATEX,Latex,tineta,1,5\n"
                                                "MAT-YC,Plancha,plancha,3\nMAT-YC,Plancha,plancha,4\n")
    assert [e["fila"] for e in pv["errores"]] == [2, 4]
    assert "decimal con coma" in pv["errores"][0]["texto"] and "repetido" in pv["errores"][1]["texto"]


def test_ordenes_agrega_y_modifica(obra):
    with abrir() as c:
        base = cf.plantilla_csv(c, "ordenes").decode("utf-8-sig").replace("07:15", "06:45")
        base += "\r\n;MAT-PASTA;30;17-12-2026;7:30;solicitado\r\n"
        pv = cf.previsualizar(c, "ordenes", base)
        assert not pv["errores"], pv["errores"]
        assert [x["accion"] for x in pv["cambios"]] == ["modificar", "agregar"]
        assert pv["cambios"][0]["despues"] == {"hora_llegada": "06:45"}
        r = cf.aplicar_carga(c, "ordenes", base, "PER-OT")
        assert r["cambios"] == 2
        nueva = c.execute("SELECT * FROM pedidos WHERE material_id='MAT-PASTA'").fetchone()
        assert nueva["fecha_llegada"] == "2026-12-17" and nueva["hora_llegada"] == "07:30" and nueva["estado"] == "solicitado"
        assert c.execute("SELECT count(*) FROM pedidos").fetchone()[0] == 3
        malo = cf.previsualizar(c, "ordenes", "orden;material;cantidad;llegada;hora;estado\nPED-09;MAT-NADA;0;mañana;25:00;listo\n")
        texto = malo["errores"][0]["texto"]
        for parte in ("material", "mayor que 0", "fecha de llegada", "HH:MM", "estado"):
            assert parte in texto


def test_protocolos_y_programa(obra):
    with abrir() as c:
        prot = cf.plantilla_csv(c, "protocolos").decode("utf-8-sig").replace(
            "PRO-20;P4-401-DOR;instalaciones_en_tabique;pendiente;", "PRO-20;P4-401-DOR;instalaciones_en_tabique;aprobado;2026-12-15")
        pv = cf.previsualizar(c, "protocolos", prot)
        assert len(pv["cambios"]) == 1 and pv["cambios"][0]["despues"] == {"estado": "aprobado", "fecha": "2026-12-15"}
        cf.aplicar_carga(c, "protocolos", prot, "PER-OT")
        assert c.execute("SELECT estado FROM protocolos WHERE id='PRO-20'").fetchone()[0] == "aprobado"
        prog = cf.plantilla_csv(c, "programa").decode("utf-8-sig")
        linea = next(l for l in prog.splitlines() if l.startswith("T-033;"))
        partes = linea.split(";")
        movida = ";".join(partes[:5] + ["2026-12-18", "2026-12-18"] + partes[7:])
        pv = cf.previsualizar(c, "programa", prog.replace(linea, movida))
        assert [x["id"] for x in pv["cambios"]] == ["T-033"] and not pv["errores"]
        mala = ";".join(partes[:3] + ["CUA-PIN"] + partes[4:])
        pv = cf.previsualizar(c, "programa", prog.replace(linea, mala))
        assert "no ejecuta" in pv["errores"][0]["texto"]
        cumplida = c.execute("SELECT id FROM tareas WHERE estado='cumplida' ORDER BY id").fetchone()
        if cumplida:
            l2 = next(l for l in prog.splitlines() if l.startswith(cumplida[0] + ";"))
            p2 = l2.split(";")
            pv = cf.previsualizar(c, "programa", prog.replace(l2, ";".join(p2[:4] + ["999"] + p2[5:])))
            assert "ya cerró" in pv["errores"][0]["texto"]


# ================================================================ receta
def test_receta_y_edicion_validada(obra):
    with abrir() as c:
        r = cf.receta(c, "TAB-PLA")[0]
        assert {m["material_id"]: m["cantidad_por_unidad"] for m in r["materiales"]} == {"MAT-YC": 0.38, "MAT-TORN": 0.03}
        assert r["requisitos"] == [{"tipo": "protocolo", "referencia": "instalaciones_en_tabique",
                                    "nombre": "Protocolo de instalaciones en tabique"}]
        assert r["tarea_previa"]["partida_id"] == "INS-SAN"
        for malo in (0, -1, "nada"):
            with pytest.raises(ValueError, match="mayor que 0"):
                cf.editar_receta_material(c, "TAB-PLA", "MAT-YC", malo, "PER-OT")
        with pytest.raises(ValueError, match="No existe el material"):
            cf.editar_receta_material(c, "TAB-PLA", "MAT-NADA", 1, "PER-OT")
        with pytest.raises(PermissionError):
            cf.editar_receta_material(c, "TAB-PLA", "MAT-YC", 0.4, "PER-JT")
        r = cf.editar_receta_material(c, "TAB-PLA", "MAT-YC", "0,4", "PER-OT")
        assert {m["material_id"]: m["cantidad_por_unidad"] for m in r["materiales"]}["MAT-YC"] == 0.4
        b = cf.bitacora(c)[0]
        assert b["antes"] == "0,38 plancha por m2" and b["despues"] == "0,4 plancha por m2" and b["seccion"] == "receta"
        assert cf.editar_receta_material(c, "TAB-PLA", "MAT-YC", 0.4, "PER-OT")["sin_cambios"] is True
        r = cf.editar_receta_material(c, "TAB-PLA", "MAT-TORN", None, "PER-OT", quitar=True)
        assert [m["material_id"] for m in r["materiales"]] == ["MAT-YC"]
        with pytest.raises(ValueError, match="No existe el equipo"):
            cf.editar_requisito(c, "TAB-PLA", "equipo", "EQ-GRUA", True, "PER-OT")
        with pytest.raises(ValueError, match="No conozco el protocolo"):
            cf.editar_requisito(c, "TAB-PLA", "protocolo", "inventado", True, "PER-OT")
        with pytest.raises(ValueError, match="equipo o un protocolo"):
            cf.editar_requisito(c, "TAB-PLA", "tarea_previa", "INS-SAN", True, "PER-OT")
        r = cf.editar_requisito(c, "TAB-PLA", "equipo", "Andamio de interior", True, "PER-OT")
        assert {"tipo": "equipo", "referencia": "EQ-AND", "nombre": "Andamio de interior"} in r["requisitos"]
        r = cf.editar_requisito(c, "TAB-PLA", "protocolo", "instalaciones_en_tabique", False, "PER-OT")
        assert all(x["tipo"] != "protocolo" for x in r["requisitos"])


def test_editar_la_receta_la_deja_al_dia_en_datos(obra):
    from agente import fuentes
    with abrir() as c:
        antes = {f["fuente"]: f for f in fuentes.frescura(c)}["receta"]["ultima"]
        cf.editar_receta_material(c, "PIN-1", "MAT-PASTA", 0.45, "PER-OT")
        f = {f["fuente"]: f for f in fuentes.frescura(c)}["receta"]
        reloj = c.execute("SELECT ahora_simulado FROM obra").fetchone()[0]
        assert antes != reloj and f["ultima"] == reloj and f["estado"] == "al_dia" and "/obra" in f["origen"]
        n = c.execute("SELECT count(*) FROM cargas WHERE fuente='receta'").fetchone()[0]
        cf.editar_receta_material(c, "PIN-1", "MAT-PASTA", 0.45, "PER-OT")          # sin cambios: no anota otra carga
        assert c.execute("SELECT count(*) FROM cargas WHERE fuente='receta'").fetchone()[0] == n


def test_la_bitacora_nombra_empresas_y_materiales_no_ids(obra):
    with abrir() as c:
        nueva = cf.agregar_persona(c, "capataz", "TAB", "+56 9 1234 5678", "PER-JT")
        assert "Tabiquería Demo Ltda." in cf.bitacora(c)[0]["despues"]
        cf.editar_persona(c, nueva["id"], "PER-JT", empresa_id="EMP-PIN")
        b = cf.bitacora(c)[0]
        assert "EMP-" not in b["antes"] + b["despues"] and "Pinturas Demo Ltda." in b["despues"]
        texto = cf.plantilla_csv(c, "existencias").decode("utf-8-sig").replace("MAT-COND;Conduit eléctrico;tira;10",
                                                                              "MAT-COND;Conduit eléctrico;tira;12")
        cf.aplicar_carga(c, "existencias", texto, "PER-OT")
        b = cf.bitacora(c)[0]
        assert b["antes"] == "Conduit eléctrico: stock: 10" and "MAT-" not in b["antes"] + b["despues"]
        cf.reemplazar_persona(c, "PER-CAP-ELE", por="PER-JT", telefono="+56 9 1111 2222")
        assert "PER-" not in cf.bitacora(c)[0]["despues"]


def test_el_motor_usa_la_receta_editada_en_el_proximo_calculo(obra):
    from agente.motor import _recetas
    with abrir() as c:
        assert dict(_recetas(c)["PIN-1"])["MAT-PASTA"] == 0.4
        cf.editar_receta_material(c, "PIN-1", "MAT-PASTA", 0.5, "PER-OT")
        assert dict(_recetas(c)["PIN-1"])["MAT-PASTA"] == 0.5


# ================================================================ confirmaciones de oficina técnica
def test_pendientes_ot_y_confirmar_homologacion(obra):
    with abrir() as c:
        p = cf.pendientes_ot(c)
        h = next(x for x in p["homologaciones"] if x["id"] == "HOM-028")
        assert h["texto"] == "¿El código 40-118 «PASTA MURO INT. SACO 25 KG (PROV. NUEVO)» es «Pasta muro (saco de 25 kg)»? (1 saco = 25 kg)"
        assert [x["id"] for x in p["protocolos"]] == ["PRO-20"] and p["protocolos"][0]["tareas"] == ["T-023"]
        with pytest.raises(PermissionError):
            cf.confirmar_homologacion(c, "HOM-028", True, por="PER-JT")
        with pytest.raises(ValueError, match="presupuesto"):
            cf.confirmar_homologacion(c, "HOM-028", True, codigo_apu="MAT-NADA", por="PER-OT")
        enviados = c.execute("SELECT count(*) FROM mensajes").fetchone()[0]
        fila = cf.confirmar_homologacion(c, "HOM-028", True, por="PER-OT")
        assert fila["estado"] == "confirmada" and fila["codigo_apu"] == "MAT-PASTA" and fila["factor"] == 25.0
        assert c.execute("SELECT en_cuarentena FROM cargas WHERE motivo LIKE '%40-118%'").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM mensajes").fetchone()[0] == enviados      # la página no manda mensajes
        assert not cf.pendientes_ot(c)["homologaciones"]
        hist = cf.pendientes_ot(c)["historial"]
        assert hist[0]["que"] == "Código 40-118 es «Pasta muro (saco de 25 kg)»"
        with pytest.raises(ValueError, match="ya quedó confirmada"):
            cf.confirmar_homologacion(c, "HOM-028", False, por="PER-OT")


def test_corregir_homologacion_con_otro_codigo_y_factor(obra):
    with abrir() as c:
        fila = cf.confirmar_homologacion(c, "HOM-028", True, codigo_apu="MAT-ADH", factor="25", por="PER-OT")
        assert fila["codigo_apu"] == "MAT-ADH" and fila["factor"] == 25.0
        assert "Adhesivo" in cf.bitacora(c)[0]["que"]


def test_corregir_como_lo_manda_la_pagina_queda_confirmada_y_suma(obra):
    """R8c bloqueante (obra_config): «Corregir» manda aceptar=False con el código elegido. Antes quedaba RECHAZADA."""
    with abrir() as c:
        fila = cf.confirmar_homologacion(c, "HOM-028", False, codigo_apu="MAT-ADH", factor=25, por="PER-OT")
        h = c.execute("SELECT estado, codigo_apu, factor FROM homologacion WHERE id='HOM-028'").fetchone()
        assert tuple(h) == ("confirmada", "MAT-ADH", 25.0) and fila["corregida"] is True
        assert c.execute("SELECT en_cuarentena FROM cargas WHERE motivo LIKE '%40-118%'").fetchone()[0] == 0
        b = cf.bitacora(c)[0]
        assert b["que"] == "corrigió el código 40-118: ahora es «Adhesivo cerámico»"
        assert "Pasta muro" in b["antes"] and "Adhesivo cerámico" in b["despues"] and "MAT-" not in b["despues"]
        # la vista previa de existencias ya suma el código corregido (500 kg = 20 sacos de adhesivo)
        stock_adh = c.execute("SELECT stock FROM materiales WHERE id='MAT-ADH'").fetchone()[0]
        pv = cf.previsualizar(c, "existencias", "codigo;material;unidad;stock\n40-118;PASTA MURO INT. SACO 25 KG;kg;500\n")
        assert not pv["cuarentena"] and not pv["errores"]
        assert pv["cambios"][0]["id"] == "MAT-ADH" and pv["cambios"][0]["despues"] == {"stock": 20.0} != {"stock": stock_adh}
        # aceptar=False sin código sigue siendo rechazar
        c.execute("UPDATE homologacion SET estado='propuesta', confirmado_en=NULL WHERE id='HOM-028'")
        assert cf.confirmar_homologacion(c, "HOM-028", False, por="PER-OT")["estado"] == "rechazada"
        assert cf.bitacora(c)[0]["que"] == "rechazó el código 40-118"


def _estado_liberacion(c):
    return ([tuple(f) for f in c.execute("SELECT id, estado, liberada_como FROM restricciones ORDER BY id")],
            [tuple(f) for f in c.execute("SELECT id, estado FROM tareas ORDER BY id")],
            c.execute("SELECT estado, fecha FROM protocolos WHERE id='PRO-20'").fetchone()[:],
            [(m["persona_id"], m["texto"]) for m in c.execute(
                "SELECT * FROM mensajes WHERE direccion='saliente' AND persona_id!='PER-OT' ORDER BY id")])


def test_aprobar_protocolo_libera_igual_que_por_whatsapp(obra, foto, tmp_path, monkeypatch):
    from agente.seguimiento import aplicar_respuesta
    with abrir() as c:
        rid = c.execute("SELECT id FROM restricciones WHERE tipo='protocolo' AND tarea_id='T-023'").fetchone()[0]
        r = cf.aprobar_protocolo(c, "PRO-20", "PER-OT")
        web = _estado_liberacion(c)
        assert r["liberadas"] == [rid] and r["tareas"] == ["T-023"]
        estado_t023 = c.execute("SELECT estado FROM tareas WHERE id='T-023'").fetchone()[0]
        # el texto dice lo que de verdad pasó: «le avisa a su capataz» solo si la tarea quedó liberada
        assert ("avisa a su capataz" in r["texto"]) == (estado_t023 == "liberada")
        if estado_t023 == "liberada":
            assert c.execute("SELECT 1 FROM mensajes WHERE persona_id='PER-CAP-TAB' AND direccion='saliente' AND texto "
                             "LIKE '%liberad%' AND fecha_hora=(SELECT ahora_simulado FROM obra)").fetchone()
        assert c.execute("SELECT liberada_por, liberada_como FROM restricciones WHERE id=?", (rid,)).fetchone()[:] == \
            ("PER-OT", "respuesta")
        assert cf.aprobar_protocolo(c, "PRO-20", "PER-OT")["ya_estaba"] is True
        hist = cf.pendientes_ot(c)["historial"]
        assert any(x["que"].startswith("Protocolo PRO-20") and x["quien"] == "Oficina técnica" for x in hist)
    otra = tmp_path / "whatsapp.db"
    _copiar(foto / "t1800.db", otra)
    monkeypatch.setenv("OBRA_DB", str(otra))
    with abrir() as c:
        aplicar_respuesta(c, rid, {"intencion": "confirma"}, actor="PER-OT")
        assert _estado_liberacion(c) == web


def test_aprobar_protocolo_sin_restriccion_abierta_nombra_las_tareas_que_lo_requieren(obra):
    """R8c (INTERFAZ 17:47): /obra muestra T-023 en «Tareas que lo requieren»; el texto no puede decir «nada»."""
    with abrir() as c:
        c.execute("UPDATE restricciones SET estado='vencida' WHERE tipo='protocolo' AND tarea_id='T-023'")
        r = cf.aprobar_protocolo(c, "PRO-20", "PER-OT")
        assert r["liberadas"] == [] and r["requieren"] == ["T-023"]
        assert r["texto"] == ("Protocolo de dormitorio 401 aprobado. Ninguna restricción abierta lo esperaba todavía; "
                              "queda aprobado para T-023 cuando le toque.")
        assert "Nada lo estaba esperando" not in r["texto"]


def test_aprobar_protocolo_sin_restriccion_solo_lo_aprueba(obra):
    with abrir() as c:
        c.execute("UPDATE protocolos SET estado='rechazado' WHERE id='PRO-01'")
        antes = c.execute("SELECT count(*) FROM mensajes").fetchone()[0]
        r = cf.aprobar_protocolo(c, "PRO-01", "PER-OT")
        assert r["liberadas"] == [] and r["protocolo"]["estado"] == "aprobado"
        assert c.execute("SELECT count(*) FROM mensajes").fetchone()[0] == antes
        with pytest.raises(LookupError):
            cf.aprobar_protocolo(c, "PRO-99", "PER-OT")


# ================================================================ reloj y umbrales
def test_reloj_por_defecto_sale_de_la_agenda(obra):
    with abrir() as c:
        r = cf.config_reloj(c)
    horas = {h["clave"]: h["hora"] for h in r["horas"]}
    assert horas == {"hora_plan_dia": "07:00", "hora_partio": "08:30", "hora_cierre": "17:00", "fin_jornada": "18:00",
                     "hora_revision": "18:00", "hora_lista": "18:15", "hora_recordatorio": "18:30",
                     "hora_escalamiento": "19:00", "hora_corte": "19:30"}
    umbrales = {u["clave"]: u["valor"] for u in r["umbrales"]}
    assert umbrales == {"media_jornada_minima": 0.5, "dias_mirada": 5, "umbral_stock_pct": 15, "margen_conteo": 1.2}
    assert r["en_uso"] is False


def test_guardar_config_valida_formato_orden_y_noche(obra):
    from agente import agenda
    with abrir() as c:
        h = cf.guardar_config(c, "hora_lista", "18:20", "PER-JT")
        assert h["hora"] == "18:20" and h["cambiado"] is True
        assert c.execute("SELECT valor FROM ajustes WHERE clave='config:hora_lista'").fetchone()[0] == "18:20"
        assert cf.bitacora(c)[0]["antes"] == "18:15" and cf.bitacora(c)[0]["despues"] == "18:20"
        with pytest.raises(ValueError, match="HH:MM"):
            cf.guardar_config(c, "hora_corte", "siete", "PER-JT")
        with pytest.raises(ValueError, match="orden del día"):
            cf.guardar_config(c, "hora_lista", "17:50", "PER-JT")
        with pytest.raises(ValueError, match="orden del día"):
            cf.guardar_config(c, "hora_escalamiento", "18:30", "PER-JT")
        with pytest.raises(ValueError, match="silencio"):
            cf.guardar_config(c, "hora_corte", "20:15", "PER-JT")
        with pytest.raises(ValueError, match="silencio"):
            cf.guardar_config(c, "hora_plan_dia", "6:30", "PER-JT")
        with pytest.raises(PermissionError):
            cf.guardar_config(c, "hora_lista", "18:20", "PER-OT")
        assert cf.guardar_config(c, "dias_mirada", "6", "PER-JT")["valor"] == 6
        with pytest.raises(ValueError, match="entero"):
            cf.guardar_config(c, "dias_mirada", "2,5", "PER-JT")
        with pytest.raises(ValueError, match="entre"):
            cf.guardar_config(c, "umbral_stock_pct", 80, "PER-JT")
        assert cf.guardar_config(c, "margen_conteo", "1,5", "PER-JT")["valor"] == 1.5
        assert cf.guardar_config(c, "hora_lista", None, "PER-JT")["hora"] == "18:15"
        assert c.execute("SELECT 1 FROM ajustes WHERE clave='config:hora_lista'").fetchone() is None
        with pytest.raises(ValueError, match="desconocido"):
            cf.guardar_config(c, "hora_magica", "10:00", "PER-JT")
    # el motor no lee estos ajustes: la agenda sigue con sus horas por defecto
    assert agenda.hito("2026-12-16", "lista").strftime("%H:%M") == "18:15"


def test_guardar_reloj_valida_el_conjunto_nuevo(obra):
    """R8c (obra_config): revisión 18:20 + lista 18:25 juntas es válido; una por una contra lo viejo no."""
    with abrir() as c:
        with pytest.raises(ValueError, match="orden del día"):
            cf.guardar_config(c, "hora_revision", "18:20", "PER-JT")
        r = cf.guardar_reloj(c, {"hora_revision": "18:20", "hora_lista": "18:25"}, "PER-JT")
        assert {x["clave"]: x["hora"] for x in r["cambios"]} == {"hora_revision": "18:20", "hora_lista": "18:25"}
        assert [b["despues"] for b in cf.bitacora(c)[:2]] == ["18:25", "18:20"]
        antes = cf.config_reloj(c)
        with pytest.raises(ValueError, match="orden del día"):          # todo o nada
            cf.guardar_reloj(c, {"hora_lista": "18:40", "hora_recordatorio": "18:35"}, "PER-JT")
        assert cf.config_reloj(c) == antes


def test_guardar_reloj_combinado_por_el_servidor(obra):
    from fastapi.testclient import TestClient
    from agente import servidor
    cl = TestClient(servidor.crear_app())
    r = cl.post("/api/obra/guardar_reloj", headers={"x-cancha": "1"},
                json={"quien": "PER-JT", "horas": {"hora_revision": "18:20", "hora_lista": "18:25"}})
    assert r.status_code == 200, r.text
    with abrir() as c:
        assert {x["clave"]: x["hora"] for x in cf.config_reloj(c)["horas"]}["hora_lista"] == "18:25"


# ================================================================ todo junto
def test_estado_completo_es_json(obra):
    with abrir() as c:
        cf.guardar_config(c, "hora_lista", "18:20", "PER-JT")
        e = cf.estado(c)
    texto = json.dumps(e, ensure_ascii=False)
    assert set(e) >= {"equipo", "cuadrillas", "fuentes", "receta", "confirmaciones", "reloj", "bitacora", "opciones",
                      "permisos"}
    assert [f["fuente"] for f in e["fuentes"]] == ["programa", "existencias", "ordenes", "protocolos"]
    assert e["permisos"]["oficina_tecnica"] == ["carga", "receta", "confirmaciones"]
    assert "+56 9 0000" not in texto              # el teléfono completo nunca va en /obra.json
    assert e["bitacora"][0]["seccion"] == "reloj"
