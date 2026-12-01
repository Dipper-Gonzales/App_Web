"""Cálculos estadísticos del informe (Python puro, sin librerías externas).

Estadística descriptiva:
    tabla_frecuencias()      tabla de distribución de frecuencias (regla de Sturges)
    frecuencias_categoricas() tabla de frecuencias de una variable cualitativa
    descriptivas()           tendencia central, dispersión, posición y forma
    descriptivas_agrupadas() las mismas medidas calculadas desde la tabla

Estadística inferencial:
    intervalo_confianza_media()  IC para la media con t de Student
    prueba_t_welch()             prueba de hipótesis de diferencia de medias
    correlacion_pearson()        coeficiente r y su prueba de significancia
    regresion_lineal()           recta de mínimos cuadrados, R² y prueba de la pendiente

La distribución t de Student se calcula con la función beta incompleta
regularizada (método de fracciones continuas), así no hace falta SciPy.
"""
import math
import statistics
from collections import Counter


# ---------------------------------------------------------------------------
# Distribución t de Student
# ---------------------------------------------------------------------------
def _beta_fraccion_continua(a, b, x):
    max_iter, eps, minimo = 300, 3e-14, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > minimo else minimo)
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > minimo else minimo)
        c = 1.0 + aa / c
        c = c if abs(c) > minimo else minimo
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > minimo else minimo)
        c = 1.0 + aa / c
        c = c if abs(c) > minimo else minimo
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _beta_incompleta(a, b, x):
    """Función beta incompleta regularizada I_x(a, b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    ln_bt = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
             + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return math.exp(ln_bt) * _beta_fraccion_continua(a, b, x) / a
    return 1 - math.exp(ln_bt) * _beta_fraccion_continua(b, a, 1 - x) / b


def t_cdf(t, gl):
    """P(T <= t) para una t de Student con gl grados de libertad."""
    cola = 0.5 * _beta_incompleta(gl / 2, 0.5, gl / (gl + t * t))
    return 1 - cola if t >= 0 else cola


def t_valor_p_bilateral(t, gl):
    return _beta_incompleta(gl / 2, 0.5, gl / (gl + t * t))


def t_critico(confianza, gl):
    """Valor t tal que P(-t < T < t) = confianza (por bisección)."""
    objetivo = 1 - (1 - confianza) / 2
    bajo, alto = 0.0, 1000.0
    for _ in range(200):
        medio = (bajo + alto) / 2
        if t_cdf(medio, gl) < objetivo:
            bajo = medio
        else:
            alto = medio
    return (bajo + alto) / 2


# ---------------------------------------------------------------------------
# Estadística descriptiva
# ---------------------------------------------------------------------------
def tabla_frecuencias(datos):
    """Tabla de frecuencias para datos cuantitativos agrupados en intervalos.

    Número de intervalos (Sturges): k = 1 + 3.322·log10(n)
    Amplitud: A = (máx − mín) / k, redondeada hacia arriba a un entero.
    Intervalos [Li, Ls), el último incluye el máximo.
    """
    n = len(datos)
    minimo, maximo = min(datos), max(datos)
    k = max(1, round(1 + 3.322 * math.log10(n)))
    amplitud = max(1, math.ceil((maximo - minimo) / k + 1e-9))
    inicio = math.floor(minimo)
    while inicio + k * amplitud <= maximo:   # que el máximo quepa en el último intervalo
        k += 1

    filas, acumulada = [], 0
    for i in range(k):
        li = inicio + i * amplitud
        ls = li + amplitud
        fi = sum(1 for x in datos if li <= x < ls or (i == k - 1 and x == ls))
        acumulada += fi
        filas.append({
            "i": i + 1, "li": li, "ls": ls, "xi": (li + ls) / 2,
            "fi": fi, "Fi": acumulada, "hi": fi / n, "Hi": acumulada / n,
        })
    return {"filas": filas, "n": n, "k": k, "amplitud": amplitud,
            "rango": maximo - minimo, "minimo": minimo, "maximo": maximo}


def frecuencias_categoricas(valores, orden=None):
    conteo = Counter(valores)
    n = len(valores)
    claves = orden or sorted(conteo, key=lambda c: -conteo[c])
    filas, acumulada = [], 0
    for clave in claves:
        fi = conteo.get(clave, 0)
        acumulada += fi
        filas.append({"categoria": clave, "fi": fi, "Fi": acumulada,
                      "hi": fi / n if n else 0, "Hi": acumulada / n if n else 0})
    return {"filas": filas, "n": n}


def descriptivas(datos):
    """Medidas calculadas con los datos originales (sin agrupar)."""
    n = len(datos)
    media = statistics.fmean(datos)
    desviacion = statistics.stdev(datos)
    q1, q2, q3 = statistics.quantiles(datos, n=4, method="inclusive")
    ric = q3 - q1
    modas = statistics.multimode(datos)
    m2 = sum((x - media) ** 2 for x in datos) / n
    m3 = sum((x - media) ** 3 for x in datos) / n
    m4 = sum((x - media) ** 4 for x in datos) / n
    asimetria = m3 / m2 ** 1.5 if m2 else 0
    curtosis = m4 / m2 ** 2 - 3 if m2 else 0
    lim_inf, lim_sup = q1 - 1.5 * ric, q3 + 1.5 * ric
    atipicos = [x for x in datos if x < lim_inf or x > lim_sup]
    return {
        "n": n, "media": media, "mediana": statistics.median(datos),
        "moda": modas[0] if len(modas) <= 3 else None, "num_modas": len(modas),
        "minimo": min(datos), "maximo": max(datos), "rango": max(datos) - min(datos),
        "varianza": statistics.variance(datos), "desviacion": desviacion,
        "cv": desviacion / media * 100 if media else 0,
        "error_estandar": desviacion / math.sqrt(n),
        "q1": q1, "q3": q3, "ric": ric,
        "p10": statistics.quantiles(datos, n=10, method="inclusive")[0],
        "p90": statistics.quantiles(datos, n=10, method="inclusive")[-1],
        "asimetria": asimetria, "curtosis": curtosis,
        "bigote_inf": min(x for x in datos if x >= lim_inf),
        "bigote_sup": max(x for x in datos if x <= lim_sup),
        "atipicos": len(atipicos),
    }


def descriptivas_agrupadas(tabla):
    """Media, mediana, moda, varianza y desviación desde la tabla de frecuencias."""
    filas, n, a = tabla["filas"], tabla["n"], tabla["amplitud"]
    media = sum(f["xi"] * f["fi"] for f in filas) / n
    varianza = sum(f["fi"] * (f["xi"] - media) ** 2 for f in filas) / (n - 1)

    # Mediana: Me = Li + ((n/2 − F(i−1)) / fi) · A
    for idx, f in enumerate(filas):
        if f["Fi"] >= n / 2:
            anterior = filas[idx - 1]["Fi"] if idx else 0
            mediana = f["li"] + (n / 2 - anterior) / f["fi"] * a
            break

    # Moda: Mo = Li + d1 / (d1 + d2) · A   (clase modal = mayor fi)
    idx = max(range(len(filas)), key=lambda j: filas[j]["fi"])
    fm = filas[idx]["fi"]
    d1 = fm - (filas[idx - 1]["fi"] if idx > 0 else 0)
    d2 = fm - (filas[idx + 1]["fi"] if idx < len(filas) - 1 else 0)
    moda = filas[idx]["li"] + (d1 / (d1 + d2) * a if d1 + d2 else a / 2)

    return {"media": media, "mediana": mediana, "moda": moda,
            "clase_modal": (filas[idx]["li"], filas[idx]["ls"]),
            "varianza": varianza, "desviacion": math.sqrt(varianza)}


# ---------------------------------------------------------------------------
# Estadística inferencial
# ---------------------------------------------------------------------------
def intervalo_confianza_media(datos, confianza=0.95):
    n = len(datos)
    media = statistics.fmean(datos)
    error_estandar = statistics.stdev(datos) / math.sqrt(n)
    t = t_critico(confianza, n - 1)
    margen = t * error_estandar
    return {"n": n, "media": media, "error_estandar": error_estandar, "gl": n - 1,
            "t_critico": t, "margen": margen, "confianza": confianza,
            "inferior": media - margen, "superior": media + margen}


def prueba_t_welch(grupo_a, grupo_b, alfa=0.05, cola="mayor"):
    """H0: μA = μB   contra   H1: μA > μB (cola='mayor') o μA ≠ μB (cola='dos').

    Prueba t de Welch: no supone varianzas iguales.
    """
    na, nb = len(grupo_a), len(grupo_b)
    ma, mb = statistics.fmean(grupo_a), statistics.fmean(grupo_b)
    va, vb = statistics.variance(grupo_a), statistics.variance(grupo_b)
    se = math.sqrt(va / na + vb / nb)
    t = (ma - mb) / se
    gl = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    if cola == "mayor":
        p = 1 - t_cdf(t, gl)
        critico = t_critico(1 - 2 * alfa, gl)
    else:
        p = t_valor_p_bilateral(t, gl)
        critico = t_critico(1 - alfa, gl)
    return {"na": na, "nb": nb, "media_a": ma, "media_b": mb,
            "desv_a": math.sqrt(va), "desv_b": math.sqrt(vb), "diferencia": ma - mb,
            "t": t, "gl": gl, "p": p, "t_critico": critico, "alfa": alfa,
            "cola": cola, "rechaza_h0": p < alfa}


def correlacion_pearson(x, y, alfa=0.05):
    n = len(x)
    mx, my = statistics.fmean(x), statistics.fmean(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    r = sxy / math.sqrt(sxx * syy)
    t = r * math.sqrt((n - 2) / (1 - r * r)) if abs(r) < 1 else float("inf")
    p = t_valor_p_bilateral(t, n - 2)
    return {"n": n, "r": r, "r2": r * r, "t": t, "gl": n - 2, "p": p, "alfa": alfa,
            "significativa": p < alfa, "fuerza": fuerza_correlacion(r)}


def fuerza_correlacion(r):
    a = abs(r)
    nivel = ("muy débil" if a < 0.2 else "débil" if a < 0.4 else "moderada" if a < 0.6
             else "fuerte" if a < 0.8 else "muy fuerte")
    return f"{nivel} {'positiva' if r > 0 else 'negativa'}"


def regresion_lineal(x, y, alfa=0.05):
    """Ŷ = a + b·X por mínimos cuadrados."""
    n = len(x)
    mx, my = statistics.fmean(x), statistics.fmean(y)
    sxx = sum((v - mx) ** 2 for v in x)
    sxy = sum((v - mx) * (w - my) for v, w in zip(x, y))
    b = sxy / sxx
    a = my - b * mx
    sse = sum((w - (a + b * v)) ** 2 for v, w in zip(x, y))
    sst = sum((w - my) ** 2 for w in y)
    error_estimacion = math.sqrt(sse / (n - 2))
    se_b = error_estimacion / math.sqrt(sxx)
    t = b / se_b
    t_c = t_critico(1 - alfa, n - 2)
    return {"n": n, "a": a, "b": b, "r2": 1 - sse / sst, "error_estimacion": error_estimacion,
            "se_b": se_b, "t": t, "gl": n - 2, "p": t_valor_p_bilateral(t, n - 2),
            "ic_b": (b - t_c * se_b, b + t_c * se_b), "alfa": alfa,
            "x_min": min(x), "x_max": max(x)}
