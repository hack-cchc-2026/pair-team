"""La regla de decisión de la prueba de modelos y la medición de la conversación (la lógica, no los modelos)."""
import csv

from pruebas import comparar_modelos, medir_conversacion


def test_se_descarta_con_error_critico_y_gana_el_mas_barato_con_90_por_ciento():
    r = {"flash": {"aciertos": 0.93, "p95_s": 3, "criticos": 0, "costo_usd": 3.0},
         "pro": {"aciertos": 0.97, "p95_s": 6, "criticos": 0, "costo_usd": 9.0},
         "lite": {"aciertos": 0.99, "p95_s": 2, "criticos": 1, "costo_usd": 1.0},
         "lento": {"aciertos": 0.95, "p95_s": 12, "criticos": 0, "costo_usd": 0.5}}
    ganador, motivos = comparar_modelos.elegir(r, limite_p95_s=8)
    assert ganador == "flash"
    assert "crítico" in motivos["lite"] and "p95" in motivos["lento"]


def test_si_dos_quedan_a_menos_de_diez_puntos_se_queda_el_preferido():
    r = {"preferido": {"aciertos": 0.95, "p95_s": 3, "criticos": 0, "costo_usd": 5.0},
         "barato": {"aciertos": 0.92, "p95_s": 3, "criticos": 0, "costo_usd": 1.0}}
    assert comparar_modelos.elegir(r, 8)[0] == "preferido"


def test_ninguno_con_90_por_ciento_no_hay_ganador():
    r = {"a": {"aciertos": 0.8, "p95_s": 3, "criticos": 0, "costo_usd": 1.0}}
    assert comparar_modelos.elegir(r, 8)[0] is None


def test_medir_conversacion_cuenta_confirmas_mal_leidos(tmp_path):
    ruta = tmp_path / "r.csv"
    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "persona_id", "clave", "texto", "intencion_esperada", "fecha_esperada", "cantidad_esperada"])
        w.writerow(["R1", "PER-BOD", "x", "No hay nada pedido.", "niega", "", ""])
        w.writerow(["R2", "PER-SUB-CAR", "x", "Sí, mañana vamos.", "confirma", "", ""])
        w.writerow(["R3", "PER-BOD", "x", "Puedo traer 20 sacos el jueves.", "parcial", "2026-12-17", "20"])
    r = medir_conversacion.medir(ruta)
    assert r["n"] == 3 and r["por_intencion"]["niega"] == [1, 1] and r["confirma_mal"] == []
    assert r["cantidad"] == (1, 1) and r["fecha"] == (1, 1)
