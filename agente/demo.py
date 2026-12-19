"""Mando de la demo. Ejemplos:

    python -m agente.demo reiniciar demo        # martes 15, 12:35, sin nada del futuro
    python -m agente.demo avanzar 18:00         # corre la revisión y la verificación con imagen
    python -m agente.demo entrante PER-CAP-TAB --boton "Quedó en estructura"
    python -m agente.demo entrante PER-BOD "No hay nada pedido"
    python -m agente.demo stock MAT-PASTA 60    # cambio en vivo: bodega repone, el agente vuelve a revisar
    python -m agente.demo vista                 # escribe demo/estado.json y resume
"""
import argparse
import json
import sys

from . import db, lista, seguimiento
from .db import abrir, ahora


def reiniciar(modo="demo"):
    db.reiniciar(modo)
    return vista()


def avanzar(hasta):
    db.avanzar_reloj(hasta)
    acciones = seguimiento.al_pasar_el_tiempo()
    db.exportar_estado()
    return acciones


def correr():
    acciones = seguimiento.al_pasar_el_tiempo()
    db.exportar_estado()
    return acciones


def stock(material_id, cantidad, persona_id="PER-BOD"):
    """Cambio en vivo: alguien de bodega corrige el stock. El agente vuelve a correr los chequeos."""
    from . import motor
    with abrir() as c:
        if not c.execute("SELECT 1 FROM materiales WHERE id=?", (material_id,)).fetchone():
            raise SystemExit(f"No existe el material {material_id}.")
        c.execute("UPDATE materiales SET stock=? WHERE id=?", (float(cantidad), material_id))
        resultado = motor.reevaluar(persona_id, con=c)
    from canal import despachar
    despachar()
    db.exportar_estado()
    return resultado


def entrante(persona_id, texto=None, boton=None, mensaje_id=None):
    from canal.entrantes import registrar_entrante
    r = registrar_entrante(persona_id, texto, boton, mensaje_id)
    db.exportar_estado()
    return r


def vista():
    ruta = db.exportar_estado()
    with abrir() as c:
        return {"ahora": ahora(c), "restricciones_abiertas": c.execute(
            "SELECT count(*) FROM restricciones WHERE estado!='liberada'").fetchone()[0],
                "mensajes": c.execute("SELECT count(*) FROM mensajes").fetchone()[0], "archivo": str(ruta)}


def bandeja():
    with abrir() as c:
        nombres = {r[0]: r[1] for r in c.execute("SELECT id, nombre FROM personas")}
        return [f"{m['fecha_hora'][11:16]} {'→' if m['direccion'] == 'saliente' else '←'} {nombres[m['persona_id']]}"
                f" [{m['canal']}] {m['texto']}" + (f"  {json.loads(m['botones'])}" if m["botones"] else "")
                for m in c.execute("SELECT * FROM mensajes ORDER BY id")]


def main(argv=None):
    p = argparse.ArgumentParser(prog="agente.demo", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("reiniciar").add_argument("modo", choices=["demo", "semilla"])
    s.add_parser("avanzar").add_argument("hasta")
    s.add_parser("correr")
    q = s.add_parser("stock")
    q.add_argument("material")
    q.add_argument("cantidad")
    q.add_argument("--persona", default="PER-BOD")
    e = s.add_parser("entrante")
    e.add_argument("persona")
    e.add_argument("texto", nargs="?")
    e.add_argument("--boton")
    e.add_argument("--mensaje")
    s.add_parser("vista")
    s.add_parser("bandeja")
    a = p.parse_args(argv)
    if a.cmd == "reiniciar":
        salida = reiniciar(a.modo)
    elif a.cmd == "avanzar":
        salida = avanzar(a.hasta)
    elif a.cmd == "correr":
        salida = correr()
    elif a.cmd == "stock":
        salida = stock(a.material, a.cantidad, a.persona)
    elif a.cmd == "entrante":
        salida = entrante(a.persona, a.texto, a.boton, a.mensaje)
    elif a.cmd == "bandeja":
        print("\n".join(bandeja()))
        return 0
    else:
        salida = vista()
    print(json.dumps(salida, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
