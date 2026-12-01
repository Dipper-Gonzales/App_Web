"""Sistema Web para Billar - Flask + PostgreSQL.

Módulos:
  1. Control de mesas y tiempo  (abrir / cerrar mesa, cobro por hora)
  2. Venta de consumos          (productos cargados a la mesa, inventario)
  3. Estadísticas y reportes    (ingresos, horas pico, mesas, productos, CSV)
"""
import csv
import io
import os
from datetime import date, datetime, timedelta
from decimal import Decimal
import estadistica

from flask import (Flask, Response, abort, flash, redirect, render_template,
                   request, url_for)

import db

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "cambia-esta-clave-en-produccion")
app.teardown_appcontext(db.cerrar_conexion)

HORAS_APERTURA_DIA = 12          # para calcular el % de ocupación de cada mesa
TIPOS_MESA = ("Pool", "Carambola", "Snooker")
DIAS_SEMANA = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")


# ---------------------------------------------------------------------------
# Filtros de plantilla y utilidades
# ---------------------------------------------------------------------------
@app.template_filter("bs")
def formato_bs(valor):
    return f"Bs {float(valor or 0):,.2f}"


@app.template_filter("duracion")
def formato_duracion(minutos):
    minutos = int(minutos or 0)
    horas, resto = divmod(minutos, 60)
    return f"{horas} h {resto:02d} min" if horas else f"{resto} min"


@app.template_filter("fechahora")
def formato_fechahora(valor):
    return valor.strftime("%d/%m/%Y %H:%M") if valor else "—"


def a_float(valor):
    return float(valor) if isinstance(valor, Decimal) else (valor or 0)


def leer_rango_fechas():
    """Lee ?desde=AAAA-MM-DD&hasta=AAAA-MM-DD; por defecto los últimos 30 días."""
    hoy = date.today()
    try:
        hasta = date.fromisoformat(request.args.get("hasta", ""))
    except ValueError:
        hasta = hoy
    try:
        desde = date.fromisoformat(request.args.get("desde", ""))
    except ValueError:
        desde = hasta - timedelta(days=29)
    if desde > hasta:
        desde, hasta = hasta, desde
    return desde, hasta


def numero_positivo(texto, tipo=float):
    try:
        valor = tipo(texto)
    except (TypeError, ValueError):
        return None
    return valor if valor >= 0 else None


# ---------------------------------------------------------------------------
# 1. CONTROL DE MESAS Y TIEMPO
# ---------------------------------------------------------------------------
@app.route("/")
def panel_mesas():
    mesas = db.consultar("""
        SELECT m.id, m.numero, m.tipo, m.tarifa_hora,
               s.id AS sesion_id, s.cliente, s.inicio,
               EXTRACT(EPOCH FROM (LOCALTIMESTAMP - s.inicio))::INT AS segundos,
               COALESCE((SELECT SUM(c.subtotal) FROM consumos c
                          WHERE c.sesion_id = s.id), 0) AS consumo
          FROM mesas m
          LEFT JOIN sesiones s ON s.mesa_id = m.id AND s.estado = 'abierta'
         WHERE m.activa
         ORDER BY m.numero
    """)
    hoy = db.consultar("""
        SELECT COUNT(*) AS sesiones, COALESCE(SUM(total), 0) AS ingreso
          FROM sesiones
         WHERE estado = 'cerrada' AND fin::DATE = CURRENT_DATE
    """, uno=True)
    ocupadas = sum(1 for m in mesas if m["sesion_id"])
    return render_template("mesas.html", mesas=mesas, hoy=hoy, ocupadas=ocupadas)


@app.post("/mesa/<int:mesa_id>/abrir")
def abrir_mesa(mesa_id):
    cliente = request.form.get("cliente", "").strip() or None
    try:
        fila = db.ejecutar("""
            INSERT INTO sesiones (mesa_id, cliente)
            SELECT id, %s FROM mesas WHERE id = %s AND activa
            RETURNING id
        """, (cliente, mesa_id))
    except db.ErrorBD:
        flash("Esa mesa ya está ocupada.", "error")
        return redirect(url_for("panel_mesas"))
    if not fila:
        abort(404)
    flash("Mesa abierta. El tiempo empezó a correr.", "ok")
    return redirect(url_for("panel_mesas"))


def obtener_sesion(sesion_id):
    sesion = db.consultar("""
        SELECT s.*, m.numero, m.tipo, m.tarifa_hora,
               EXTRACT(EPOCH FROM (COALESCE(s.fin, LOCALTIMESTAMP) - s.inicio))::INT AS segundos
          FROM sesiones s JOIN mesas m ON m.id = s.mesa_id
         WHERE s.id = %s
    """, (sesion_id,), uno=True)
    if not sesion:
        abort(404)
    return sesion


def consumos_de(sesion_id):
    return db.consultar("""
        SELECT c.id, c.cantidad, c.precio_unitario, c.subtotal, c.fecha, p.nombre
          FROM consumos c JOIN productos p ON p.id = c.producto_id
         WHERE c.sesion_id = %s
         ORDER BY c.fecha
    """, (sesion_id,))


@app.route("/sesion/<int:sesion_id>")
def ver_sesion(sesion_id):
    sesion = obtener_sesion(sesion_id)
    if sesion["estado"] == "cerrada":
        return redirect(url_for("ticket", sesion_id=sesion_id))
    consumos = consumos_de(sesion_id)
    productos = db.consultar("""
        SELECT id, nombre, categoria, precio, stock FROM productos
         WHERE activo AND stock > 0 ORDER BY categoria, nombre
    """)
    total_consumo = sum(a_float(c["subtotal"]) for c in consumos)
    return render_template("sesion.html", sesion=sesion, consumos=consumos,
                           productos=productos, total_consumo=total_consumo)


@app.post("/sesion/<int:sesion_id>/cerrar")
def cerrar_sesion(sesion_id):
    try:
        db.ejecutar("SELECT cerrar_sesion(%s) AS total", (sesion_id,))
    except db.ErrorBD as error:
        flash(db.mensaje_error(error), "error")
        return redirect(url_for("panel_mesas"))
    return redirect(url_for("ticket", sesion_id=sesion_id))


@app.post("/sesion/<int:sesion_id>/cancelar")
def cancelar_sesion(sesion_id):
    """Anula una mesa abierta por error (devuelve el stock de sus consumos)."""
    db.ejecutar("DELETE FROM sesiones WHERE id = %s AND estado = 'abierta'", (sesion_id,))
    flash("Sesión anulada.", "ok")
    return redirect(url_for("panel_mesas"))


@app.route("/sesion/<int:sesion_id>/ticket")
def ticket(sesion_id):
    sesion = obtener_sesion(sesion_id)
    if sesion["estado"] != "cerrada":
        return redirect(url_for("ver_sesion", sesion_id=sesion_id))
    return render_template("ticket.html", sesion=sesion, consumos=consumos_de(sesion_id))


# ---------------------------------------------------------------------------
# 2. VENTA DE CONSUMOS
# ---------------------------------------------------------------------------
@app.post("/sesion/<int:sesion_id>/consumo")
def agregar_consumo(sesion_id):
    cantidad = numero_positivo(request.form.get("cantidad"), int)
    producto_id = numero_positivo(request.form.get("producto_id"), int)
    if not cantidad or not producto_id:
        flash("Elige un producto y una cantidad válida.", "error")
        return redirect(url_for("ver_sesion", sesion_id=sesion_id))
    try:
        fila = db.ejecutar("""
            INSERT INTO consumos (sesion_id, producto_id, cantidad, precio_unitario)
            SELECT s.id, p.id, %s, p.precio
              FROM sesiones s, productos p
             WHERE s.id = %s AND s.estado = 'abierta' AND p.id = %s AND p.activo
            RETURNING id
        """, (cantidad, sesion_id, producto_id))
        if fila:
            flash("Consumo agregado a la mesa.", "ok")
        else:
            flash("No se pudo agregar (sesión cerrada o producto inactivo).", "error")
    except db.ErrorBD as error:          # p. ej. "Stock insuficiente" del trigger
        flash(db.mensaje_error(error), "error")
    return redirect(url_for("ver_sesion", sesion_id=sesion_id))


@app.post("/consumo/<int:consumo_id>/eliminar")
def eliminar_consumo(consumo_id):
    fila = db.ejecutar("""
        DELETE FROM consumos c USING sesiones s
         WHERE c.id = %s AND s.id = c.sesion_id AND s.estado = 'abierta'
        RETURNING c.sesion_id
    """, (consumo_id,))
    if not fila:
        abort(404)
    flash("Consumo quitado y stock devuelto.", "ok")
    return redirect(url_for("ver_sesion", sesion_id=fila["sesion_id"]))


@app.route("/productos")
def productos():
    lista = db.consultar("SELECT * FROM productos ORDER BY activo DESC, categoria, nombre")
    categorias = sorted({p["categoria"] for p in lista})
    return render_template("productos.html", productos=lista, categorias=categorias)


@app.post("/productos/guardar")
def guardar_producto():
    producto_id = request.form.get("id")
    nombre = request.form.get("nombre", "").strip()
    categoria = request.form.get("categoria", "").strip() or "Otros"
    precio = numero_positivo(request.form.get("precio"))
    stock = numero_positivo(request.form.get("stock") or "0", int)
    if not nombre or precio is None or stock is None:
        flash("Revisa los datos del producto.", "error")
        return redirect(url_for("productos"))
    try:
        if producto_id:
            db.ejecutar("""UPDATE productos SET nombre=%s, categoria=%s, precio=%s, stock=%s
                            WHERE id=%s""", (nombre, categoria, precio, stock, producto_id))
            flash(f"Producto «{nombre}» actualizado.", "ok")
        else:
            db.ejecutar("""INSERT INTO productos (nombre, categoria, precio, stock)
                           VALUES (%s, %s, %s, %s)""", (nombre, categoria, precio, stock))
            flash(f"Producto «{nombre}» registrado.", "ok")
    except db.ErrorBD as error:
        flash(db.mensaje_error(error), "error")
    return redirect(url_for("productos"))


@app.post("/productos/<int:producto_id>/reponer")
def reponer_stock(producto_id):
    cantidad = numero_positivo(request.form.get("cantidad"), int)
    if cantidad:
        db.ejecutar("UPDATE productos SET stock = stock + %s WHERE id = %s",
                    (cantidad, producto_id))
        flash(f"Se agregaron {cantidad} unidades al stock.", "ok")
    return redirect(url_for("productos"))


@app.post("/productos/<int:producto_id>/estado")
def cambiar_estado_producto(producto_id):
    db.ejecutar("UPDATE productos SET activo = NOT activo WHERE id = %s", (producto_id,))
    return redirect(url_for("productos"))


# ---------------------------------------------------------------------------
# Configuración de mesas
# ---------------------------------------------------------------------------
@app.route("/mesas")
def configurar_mesas():
    mesas = db.consultar("""
        SELECT m.*, EXISTS (SELECT 1 FROM sesiones s
                             WHERE s.mesa_id = m.id AND s.estado = 'abierta') AS ocupada
          FROM mesas m ORDER BY m.numero
    """)
    return render_template("config_mesas.html", mesas=mesas, tipos=TIPOS_MESA)


@app.post("/mesas/guardar")
def guardar_mesa():
    mesa_id = request.form.get("id")
    numero = numero_positivo(request.form.get("numero"), int)
    tipo = request.form.get("tipo")
    tarifa = numero_positivo(request.form.get("tarifa_hora"))
    if not numero or tipo not in TIPOS_MESA or not tarifa:
        flash("Revisa los datos de la mesa.", "error")
        return redirect(url_for("configurar_mesas"))
    try:
        if mesa_id:
            db.ejecutar("UPDATE mesas SET numero=%s, tipo=%s, tarifa_hora=%s WHERE id=%s",
                        (numero, tipo, tarifa, mesa_id))
            flash(f"Mesa {numero} actualizada.", "ok")
        else:
            db.ejecutar("INSERT INTO mesas (numero, tipo, tarifa_hora) VALUES (%s, %s, %s)",
                        (numero, tipo, tarifa))
            flash(f"Mesa {numero} registrada.", "ok")
    except db.ErrorBD:
        flash(f"Ya existe una mesa con el número {numero}.", "error")
    return redirect(url_for("configurar_mesas"))


@app.post("/mesas/<int:mesa_id>/estado")
def cambiar_estado_mesa(mesa_id):
    fila = db.ejecutar("""
        UPDATE mesas SET activa = NOT activa
         WHERE id = %s AND NOT EXISTS (SELECT 1 FROM sesiones
                                        WHERE mesa_id = %s AND estado = 'abierta')
        RETURNING id
    """, (mesa_id, mesa_id))
    if not fila:
        flash("No se puede desactivar una mesa que está en uso.", "error")
    return redirect(url_for("configurar_mesas"))


# ---------------------------------------------------------------------------
# 3. ESTADÍSTICAS Y REPORTES
# ---------------------------------------------------------------------------
SQL_KPIS = """
    SELECT COUNT(*)                         AS sesiones,
           COALESCE(SUM(total), 0)          AS ingreso_total,
           COALESCE(SUM(monto_tiempo), 0)   AS ingreso_tiempo,
           COALESCE(SUM(monto_consumo), 0)  AS ingreso_consumo,
           COALESCE(SUM(minutos), 0)        AS minutos,
           COALESCE(AVG(total), 0)          AS ticket_promedio,
           COALESCE(AVG(minutos), 0)        AS duracion_promedio
      FROM sesiones
     WHERE estado = 'cerrada' AND fin::DATE BETWEEN %s AND %s
"""


def variacion(actual, anterior):
    actual, anterior = a_float(actual), a_float(anterior)
    if not anterior:
        return None
    return round((actual - anterior) / anterior * 100, 1)


@app.route("/estadisticas")
def estadisticas():
    desde, hasta = leer_rango_fechas()
    dias = (hasta - desde).days + 1
    rango = (desde, hasta)

    kpis = db.consultar(SQL_KPIS, rango, uno=True)
    anterior = db.consultar(SQL_KPIS, (desde - timedelta(days=dias),
                                       desde - timedelta(days=1)), uno=True)
    cambios = {k: variacion(kpis[k], anterior[k])
               for k in ("ingreso_total", "sesiones", "minutos", "ticket_promedio")}

    por_dia = db.consultar("""
        SELECT d::DATE AS dia,
               COALESCE(SUM(s.monto_tiempo), 0)  AS tiempo,
               COALESCE(SUM(s.monto_consumo), 0) AS consumo
          FROM generate_series(%s::DATE, %s::DATE, INTERVAL '1 day') AS d
          LEFT JOIN sesiones s ON s.fin::DATE = d::DATE AND s.estado = 'cerrada'
         GROUP BY d ORDER BY d
    """, rango)

    por_mesa = db.consultar("""
        SELECT m.numero, m.tipo,
               COUNT(s.id)                 AS sesiones,
               COALESCE(SUM(s.minutos), 0) AS minutos,
               COALESCE(SUM(s.total), 0)   AS ingreso
          FROM mesas m
          LEFT JOIN sesiones s ON s.mesa_id = m.id AND s.estado = 'cerrada'
                              AND s.fin::DATE BETWEEN %s AND %s
         GROUP BY m.id ORDER BY m.numero
    """, rango)
    minutos_disponibles = dias * HORAS_APERTURA_DIA * 60
    for mesa in por_mesa:
        mesa["ocupacion"] = round(mesa["minutos"] / minutos_disponibles * 100, 1)

    por_hora = db.consultar("""
        SELECT h AS hora, COUNT(s.id) AS sesiones
          FROM generate_series(0, 23) AS h
          LEFT JOIN sesiones s ON EXTRACT(HOUR FROM s.inicio) = h AND s.estado = 'cerrada'
                              AND s.fin::DATE BETWEEN %s AND %s
         GROUP BY h ORDER BY h
    """, rango)
    con_datos = [i for i, f in enumerate(por_hora) if f["sesiones"]]
    if con_datos:
        por_hora = por_hora[con_datos[0]:con_datos[-1] + 1]

    por_dia_semana = db.consultar("""
        SELECT d AS dia, COUNT(s.id) AS sesiones, COALESCE(SUM(s.total), 0) AS ingreso
          FROM generate_series(1, 7) AS d
          LEFT JOIN sesiones s ON EXTRACT(ISODOW FROM s.fin) = d AND s.estado = 'cerrada'
                              AND s.fin::DATE BETWEEN %s AND %s
         GROUP BY d ORDER BY d
    """, rango)

    top_productos = db.consultar("""
        SELECT p.nombre, SUM(c.cantidad) AS unidades, SUM(c.subtotal) AS monto
          FROM consumos c
          JOIN productos p ON p.id = c.producto_id
          JOIN sesiones  s ON s.id = c.sesion_id
         WHERE s.estado = 'cerrada' AND s.fin::DATE BETWEEN %s AND %s
         GROUP BY p.nombre ORDER BY monto DESC LIMIT 8
    """, rango)

    graficos = {
        "dias": [f["dia"].strftime("%d/%m") for f in por_dia],
        "tiempo": [a_float(f["tiempo"]) for f in por_dia],
        "consumo": [a_float(f["consumo"]) for f in por_dia],
        "mesas": [f"Mesa {m['numero']}" for m in por_mesa],
        "mesas_ingreso": [a_float(m["ingreso"]) for m in por_mesa],
        "horas": [f"{f['hora']:02d}:00" for f in por_hora],
        "horas_sesiones": [f["sesiones"] for f in por_hora],
        "semana": [DIAS_SEMANA[f["dia"] - 1] for f in por_dia_semana],
        "semana_ingreso": [a_float(f["ingreso"]) for f in por_dia_semana],
        "productos": [p["nombre"] for p in top_productos],
        "productos_monto": [a_float(p["monto"]) for p in top_productos],
    }
    return render_template("estadisticas.html", desde=desde, hasta=hasta, dias=dias,
                           kpis=kpis, cambios=cambios, por_mesa=por_mesa,
                           top_productos=top_productos, graficos=graficos,
                           horas_apertura=HORAS_APERTURA_DIA, hoy=date.today(),
                           rapidos=[(n, date.today() - timedelta(days=n - 1))
                                    for n in (7, 30, 90)])
# ---------------------------------------------------------------------------
# 4. ANÁLISIS ESTADÍSTICO (informe descriptivo + inferencial)
# ---------------------------------------------------------------------------
VARIABLES = {
    "minutos": ("Duración de la sesión", "min"),
    "total": ("Gasto total por sesión", "Bs"),
    "monto_consumo": ("Gasto en consumos por sesión", "Bs"),
}
NIVEL_CONFIANZA = 0.95
ALFA = 0.05


def fmt(valor, unidad=""):
    texto = f"{valor:,.2f}"
    return f"Bs {texto}" if unidad == "Bs" else f"{texto} {unidad}".strip()


def texto_p(p):
    return "p < 0.0001" if p < 0.0001 else f"p = {p:.4f}"


def caja_svg(d, ancho=640):
    """Posiciones (en píxeles) del diagrama de caja y bigotes."""
    minimo, maximo = d["minimo"], d["maximo"]
    escala = lambda v: 20 + (v - minimo) / ((maximo - minimo) or 1) * (ancho - 40)
    marcas = [minimo + (maximo - minimo) * i / 5 for i in range(6)]
    return {"ancho": ancho, "q1": escala(d["q1"]), "q3": escala(d["q3"]),
            "mediana": escala(d["mediana"]), "media": escala(d["media"]),
            "b_inf": escala(d["bigote_inf"]), "b_sup": escala(d["bigote_sup"]),
            "marcas": [(escala(m), m) for m in marcas]}


@app.route("/analisis")
def analisis():
    desde, hasta = leer_rango_fechas()
    variable = request.args.get("variable", "minutos")
    if variable not in VARIABLES:
        variable = "minutos"
    nombre_var, unidad = VARIABLES[variable]

    sesiones = db.consultar("""
        SELECT s.minutos, s.total, s.monto_consumo, m.tipo,
               EXTRACT(ISODOW FROM s.fin)::INT AS dia_semana
          FROM sesiones s JOIN mesas m ON m.id = s.mesa_id
         WHERE s.estado = 'cerrada' AND s.fin::DATE BETWEEN %s AND %s
    """, (desde, hasta))
    contexto = dict(desde=desde, hasta=hasta, variable=variable, variables=VARIABLES,
                    nombre_var=nombre_var, unidad=unidad, n=len(sesiones),
                    confianza=NIVEL_CONFIANZA, alfa=ALFA)
    if len(sesiones) < 10:
        return render_template("analisis.html", insuficiente=True, **contexto)

    datos = [a_float(s[variable]) for s in sesiones]

    # ---- Descriptiva -------------------------------------------------------
    tabla = estadistica.tabla_frecuencias(datos)
    desc = estadistica.descriptivas(datos)
    agrup = estadistica.descriptivas_agrupadas(tabla)
    tabla_tipo = estadistica.frecuencias_categoricas([s["tipo"] for s in sesiones])
    tabla_dia = estadistica.frecuencias_categoricas(
        [DIAS_SEMANA[s["dia_semana"] - 1] for s in sesiones], orden=list(DIAS_SEMANA))

    # ---- Inferencial 1: intervalo de confianza para la media ---------------
    ic = estadistica.intervalo_confianza_media(datos, NIVEL_CONFIANZA)

    # ---- Inferencial 2: prueba de hipótesis (ingreso diario Vie-Sáb vs resto)
    diarios = db.consultar("""
        SELECT d::DATE AS dia, EXTRACT(ISODOW FROM d)::INT AS dia_semana,
               COALESCE(SUM(s.total), 0) AS ingreso
          FROM generate_series(%s::DATE, %s::DATE, INTERVAL '1 day') AS d
          LEFT JOIN sesiones s ON s.fin::DATE = d::DATE AND s.estado = 'cerrada'
         GROUP BY d ORDER BY d
    """, (desde, hasta))
    finde = [a_float(d["ingreso"]) for d in diarios if d["dia_semana"] in (5, 6)]
    semana = [a_float(d["ingreso"]) for d in diarios if d["dia_semana"] not in (5, 6)]
    prueba = (estadistica.prueba_t_welch(finde, semana, ALFA, cola="mayor")
              if len(finde) >= 2 and len(semana) >= 2 else None)

    # ---- Inferencial 3: correlación y regresión (minutos -> consumo) -------
    x = [a_float(s["minutos"]) for s in sesiones]
    y = [a_float(s["monto_consumo"]) for s in sesiones]
    corr = estadistica.correlacion_pearson(x, y, ALFA)
    reg = estadistica.regresion_lineal(x, y, ALFA)

    # ---- Interpretaciones (texto del informe) ------------------------------
    sesgo = ("aproximadamente simétrica" if abs(desc["asimetria"]) < 0.5 else
             "asimétrica a la derecha (sesgo positivo): hay pocos valores altos que alargan la cola"
             if desc["asimetria"] > 0 else
             "asimétrica a la izquierda (sesgo negativo)")
    homogeneidad = ("homogéneos (CV < 30 %)" if desc["cv"] < 30 else
                    "moderadamente dispersos (CV entre 30 % y 60 %)" if desc["cv"] < 60 else
                    "muy dispersos (CV ≥ 60 %)")
    texto = {
        "central": (
            f"En promedio, la variable «{nombre_var.lower()}» fue de {fmt(desc['media'], unidad)}. "
            f"La mitad de las sesiones estuvo por debajo de {fmt(desc['mediana'], unidad)} (mediana)"
            + (f" y el valor más frecuente fue {fmt(desc['moda'], unidad)}." if desc["moda"] is not None
               else ".")
            + (" Como la media es mayor que la mediana, los valores altos jalan el promedio hacia arriba."
               if desc["media"] > desc["mediana"] * 1.03 else
               " La media y la mediana son parecidas, por lo que el promedio representa bien al centro de los datos."
               if abs(desc["media"] - desc["mediana"]) <= desc["mediana"] * 0.03 else
               " La media es menor que la mediana: algunos valores bajos jalan el promedio hacia abajo.")),
        "dispersion": (
            f"La desviación estándar es {fmt(desc['desviacion'], unidad)} y el coeficiente de variación "
            f"{desc['cv']:.1f} %, por lo que los datos son {homogeneidad}. El 50 % central de las sesiones "
            f"está entre {fmt(desc['q1'], unidad)} y {fmt(desc['q3'], unidad)} (rango intercuartílico de "
            f"{fmt(desc['ric'], unidad)}). La distribución es {sesgo} "
            f"(coeficiente de asimetría {desc['asimetria']:.3f})."
            + (f" Se detectaron {desc['atipicos']} valores atípicos según el criterio de 1.5·RIC."
               if desc["atipicos"] else " No hay valores atípicos según el criterio de 1.5·RIC.")),
        "ic": (
            f"Con un {NIVEL_CONFIANZA:.0%} de confianza, la media poblacional de «{nombre_var.lower()}» "
            f"está entre {fmt(ic['inferior'], unidad)} y {fmt(ic['superior'], unidad)}. Esto significa que, "
            f"si repitiéramos el muestreo muchas veces, el {NIVEL_CONFIANZA:.0%} de los intervalos construidos "
            f"así contendría la media verdadera. Con n = {ic['n']} sesiones, por el Teorema del Límite "
            f"Central la media muestral se distribuye aproximadamente normal aunque los datos no lo sean."),
        "correlacion": (
            f"El coeficiente de Pearson es r = {corr['r']:.4f}, una correlación {corr['fuerza']}. "
            + (f"La prueba t (t = {corr['t']:.3f}, gl = {corr['gl']}, {texto_p(corr['p'])}) indica que la "
               f"correlación es estadísticamente significativa al {ALFA:.0%}: los clientes que juegan más "
               f"tiempo tienden a gastar más en consumos."
               if corr["significativa"] else
               f"La prueba t (t = {corr['t']:.3f}, gl = {corr['gl']}, {texto_p(corr['p'])}) indica que NO hay "
               f"evidencia suficiente al {ALFA:.0%} para afirmar que la duración y el consumo estén relacionados.")),
        "regresion": (
            f"La recta estimada es Ŷ = {reg['a']:.4f} + {reg['b']:.4f}·X. Por cada minuto adicional de juego, "
            f"el consumo esperado cambia en Bs {reg['b']:.4f} (es decir, Bs {reg['b'] * 60:.2f} por hora). "
            f"El coeficiente de determinación R² = {reg['r2']:.4f} indica que el {reg['r2']:.1%} de la "
            f"variación del consumo se explica por el tiempo jugado; el resto depende de otros factores "
            f"(número de personas, hora, tipo de cliente, etc.). Por ejemplo, para una sesión de 120 min se "
            f"estima un consumo de Bs {reg['a'] + reg['b'] * 120:.2f}."),
    }
    if prueba:
        texto["prueba"] = (
            (f"Como {texto_p(prueba['p'])} < α = {ALFA}, se RECHAZA H₀. Hay evidencia estadística de que el "
             f"ingreso diario promedio de viernes y sábado (Bs {prueba['media_a']:,.2f}) es mayor que el de "
             f"los demás días (Bs {prueba['media_b']:,.2f}). Recomendación: reforzar personal y stock esos días.")
            if prueba["rechaza_h0"] else
            (f"Como {texto_p(prueba['p'])} ≥ α = {ALFA}, NO se rechaza H₀. No hay evidencia suficiente para "
             f"afirmar que viernes y sábado generen más ingreso diario que el resto de la semana."))

    graficos = {
        "hist_etiquetas": [f"{f['li']:g}–{f['ls']:g}" for f in tabla["filas"]],
        "hist_fi": [f["fi"] for f in tabla["filas"]],
        "ojiva_x": [f"{tabla['filas'][0]['li']:g}"] + [f"{f['ls']:g}" for f in tabla["filas"]],
        "ojiva_y": [0] + [round(f["Hi"] * 100, 2) for f in tabla["filas"]],
        "dia_etiquetas": [f["categoria"] for f in tabla_dia["filas"]],
        "dia_fi": [f["fi"] for f in tabla_dia["filas"]],
        "puntos": [{"x": a, "y": b} for a, b in zip(x, y)],
        "recta": [{"x": reg["x_min"], "y": reg["a"] + reg["b"] * reg["x_min"]},
                  {"x": reg["x_max"], "y": reg["a"] + reg["b"] * reg["x_max"]}],
        "medias": [round(prueba["media_a"], 2), round(prueba["media_b"], 2)] if prueba else [],
    }
    return render_template("analisis.html", insuficiente=False, tabla=tabla, desc=desc,
                           agrup=agrup, tabla_tipo=tabla_tipo, tabla_dia=tabla_dia, ic=ic,
                           prueba=prueba, corr=corr, reg=reg, texto=texto, graficos=graficos,
                           caja=caja_svg(desc), fmt=fmt, texto_p=texto_p, **contexto)


@app.route("/historial")
def historial():
    desde, hasta = leer_rango_fechas()
    mesa = request.args.get("mesa", type=int)
    sesiones = db.consultar("""
        SELECT s.*, m.numero FROM sesiones s JOIN mesas m ON m.id = s.mesa_id
         WHERE s.estado = 'cerrada' AND s.fin::DATE BETWEEN %s AND %s
           AND (%s::INT IS NULL OR m.numero = %s::INT)
         ORDER BY s.fin DESC LIMIT 500
    """, (desde, hasta, mesa, mesa))
    mesas = db.consultar("SELECT numero FROM mesas ORDER BY numero")
    total = sum(a_float(s["total"]) for s in sesiones)
    return render_template("historial.html", sesiones=sesiones, mesas=mesas, mesa=mesa,
                           desde=desde, hasta=hasta, total=total)


@app.route("/reportes/sesiones.csv")
def exportar_csv():
    desde, hasta = leer_rango_fechas()
    filas = db.consultar("""
        SELECT s.id, m.numero AS mesa, m.tipo, s.cliente, s.inicio, s.fin, s.minutos,
               s.monto_tiempo, s.monto_consumo, s.total
          FROM sesiones s JOIN mesas m ON m.id = s.mesa_id
         WHERE s.estado = 'cerrada' AND s.fin::DATE BETWEEN %s AND %s
         ORDER BY s.fin
    """, (desde, hasta))
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=";")
    escritor.writerow(["ID", "Mesa", "Tipo", "Cliente", "Inicio", "Fin", "Minutos",
                       "Monto tiempo (Bs)", "Monto consumo (Bs)", "Total (Bs)"])
    for f in filas:
        escritor.writerow([f["id"], f["mesa"], f["tipo"], f["cliente"] or "",
                           formato_fechahora(f["inicio"]), formato_fechahora(f["fin"]),
                           f["minutos"], f["monto_tiempo"], f["monto_consumo"], f["total"]])
    nombre = f"sesiones_{desde:%Y%m%d}_{hasta:%Y%m%d}.csv"
    return Response("﻿" + salida.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={nombre}"})


@app.context_processor
def variables_globales():
    return {"ahora": datetime.now()}



if __name__ == "__main__":
    app.run(debug=True)
