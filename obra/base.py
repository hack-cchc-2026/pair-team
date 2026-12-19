import sqlite3
from contextlib import contextmanager
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS visitas(
 dia INTEGER PRIMARY KEY, datos TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS visitas_extra(
 dia INTEGER, piso INTEGER CHECK(piso IN (1,2,4,5)), datos TEXT NOT NULL, PRIMARY KEY(dia,piso));
CREATE VIEW IF NOT EXISTS recorridos AS
 SELECT dia,3 AS piso,datos FROM visitas UNION ALL SELECT dia,piso,datos FROM visitas_extra;
CREATE TABLE IF NOT EXISTS observaciones(
 dia INTEGER, tarea TEXT, revision TEXT, datos TEXT, motor TEXT, vista TEXT,
 PRIMARY KEY(dia,tarea));
CREATE TABLE IF NOT EXISTS reportes(
 id INTEGER PRIMARY KEY, tarea TEXT NOT NULL, dia INTEGER, declarado TEXT NOT NULL,
 texto TEXT, capataz TEXT, origen TEXT, fecha TEXT);
CREATE VIEW IF NOT EXISTS vigentes AS
 SELECT * FROM reportes WHERE id IN (SELECT MAX(id) FROM reportes GROUP BY tarea,dia);
CREATE TABLE IF NOT EXISTS revisiones(
 id INTEGER PRIMARY KEY, reporte INTEGER REFERENCES reportes(id),
 estado TEXT, observado TEXT, motivo TEXT, rol TEXT, fecha TEXT);
CREATE TABLE IF NOT EXISTS eventos(
 id TEXT PRIMARY KEY, datos TEXT, fecha TEXT);
CREATE TABLE IF NOT EXISTS restricciones(
 id INTEGER PRIMARY KEY, tarea TEXT, dia INTEGER, causa TEXT, recurso TEXT,
 texto TEXT, desde TEXT, hasta TEXT, actor TEXT, proximo TEXT, recordatorios INTEGER DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS activa ON restricciones(tarea,causa,recurso) WHERE hasta IS NULL;
CREATE TABLE IF NOT EXISTS mensajes(
 id INTEGER PRIMARY KEY, clave TEXT UNIQUE, para TEXT, texto TEXT, fecha TEXT,
 estado TEXT, externo INTEGER);
CREATE TABLE IF NOT EXISTS ajustes(clave TEXT PRIMARY KEY, valor TEXT);
"""


class Base:
    def __init__(self, directorio):
        self.ruta = Path(directorio)
        self.fotos = self.ruta / "evidencia"
        self.fotos.mkdir(parents=True,exist_ok=True)
        self.db = self.ruta / "obra.sqlite3"
        with self.conexion() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(ESQUEMA)

    @contextmanager
    def conexion(self, escritura=False):
        con = sqlite3.connect(self.db, timeout=8, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        try:
            if escritura:
                con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()


def obtener(con,clave,defecto=None):
    row = con.execute("SELECT valor FROM ajustes WHERE clave=?",(clave,)).fetchone()
    return row[0] if row else defecto


def guardar(con,clave,valor):
    con.execute("INSERT OR REPLACE INTO ajustes VALUES(?,?)",(clave, str(valor)))
