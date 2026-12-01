"""Conexión a PostgreSQL con psycopg2.

Se usa SQL escrito a mano (sin ORM) para que se vea claramente
qué consulta se envía a la base de datos.
"""
import os

import psycopg2
import psycopg2.extras
from flask import g

# Ejemplo: postgresql://usuario:clave@localhost:5432/billar
DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://postgres:TU_CONTRASEÑA@localhost:5432/billar_db"
)

ErrorBD = psycopg2.Error


def obtener_conexion():
    """Una conexión por petición HTTP (se guarda en flask.g)."""
    if "conexion" not in g:
        g.conexion = psycopg2.connect(DATABASE_URL)
    return g.conexion


def cerrar_conexion(_error=None):
    conexion = g.pop("conexion", None)
    if conexion is not None:
        conexion.close()


def consultar(sql, parametros=(), uno=False):
    """Ejecuta un SELECT y devuelve filas como diccionarios."""
    with obtener_conexion().cursor(
        cursor_factory=psycopg2.extras.RealDictCursor
    ) as cursor:
        cursor.execute(sql, parametros)
        return cursor.fetchone() if uno else cursor.fetchall()


def ejecutar(sql, parametros=()):
    """Ejecuta INSERT/UPDATE/DELETE y confirma la transacción.

    Si la sentencia tiene RETURNING devuelve la primera fila.
    Ante cualquier error deshace la transacción y relanza la excepción.
    """
    conexion = obtener_conexion()
    try:
        with conexion.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(sql, parametros)
            fila = cursor.fetchone() if cursor.description else None
        conexion.commit()
        return fila
    except psycopg2.Error:
        conexion.rollback()
        raise


def mensaje_error(error):
    """Texto legible de un error de PostgreSQL (p. ej. el RAISE del trigger)."""
    diag = getattr(error, "diag", None)
    texto = getattr(diag, "message_primary", None) if diag else None
    return texto or str(error).splitlines()[0]
