"""
Tipo de cambio oficial, cotizaciones y TCO por banco del Banco Central de Bolivia (BCB)
======================================================================================

Antes era el proyecto aparte «TC Bancos» (tc_bancos.py); ahora es parte de esta base.

Fuentes y tablas (en data/):

1. Tabla de Cotizaciones del BCB (https://www.bcb.gob.bo/?q=cotizaciones_tc), cada día
   hábil desde enero de 2008. La fecha es la de VIGENCIA del tipo de cambio.
    tc_cotizaciones.csv   una fila por día: TC oficial Bs/USD, UFV, oro, plata, DEG y SOFR
    tc_monedas.csv        una fila por día x moneda (22 monedas)

2. Reporte del TCO por entidad (https://www.bcb.gob.bo/bcb_tco_publico_ultima_cotizacion.php)
    tco_vigencia.csv      TCO de cada día calendario (fines de semana y feriados incluidos)
                          desde el 27-06-2026

3. Microdatos del TCO (bcb_tco_publico_descargar_csv.php), desde el 26-06-2026:
    tco_bancos.csv        por corte y banco: TC de compra de USD (mediana ponderada), monto y
                          n.º de transacciones; filas TOTAL y TCO (MEDIANA PONDERADA)
    tco_operaciones.csv   distribución completa: corte x banco x precio, n.º y monto

4. Cotizaciones al público de cada banco (compra y venta), del Monitor Cambiario de Bolivia
   (Osmar Bolívar). Fuente NO oficial: el BCB no las publica.
    tc_bancos_vitrina.csv una fila cada vez que un banco cambia su cotización

Vigencia del TCO: el BCB lo publica cada día hábil hacia las 23:30 y rige desde el día
siguiente; lo publicado el viernes rige sábado, domingo y lunes. Para un fin de semana o
feriado vale la tabla del SIGUIENTE día hábil (o tco_vigencia.csv, si tiene la fecha).

Uso
---
    python bcb_tc.py                          # actualiza todo (días pendientes)
    python bcb_tc.py --desde 2008-01-02       # vuelve a bajar la Tabla de Cotizaciones desde esa fecha
    python bcb_tc.py --tco-historico          # rehace tco_bancos y tco_operaciones desde el 26-06-2026
    python bcb_tc.py --fecha 2026-12-13       # TC vigente en una fecha (p. ej. de una compra)
    python bcb_tc.py --fecha 2026-12-13 --usd 25000      # ... y su equivalente en Bs
    python bcb_tc.py --fecha 2026-12-13 --banco BISA     # cotización al público de otro banco

Autor: Juan Pablo Oroza Zambrana
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

CARPETA = Path(__file__).resolve().parent
DATA = CARPETA / "data"

URL = "https://www.bcb.gob.bo/librerias/indicadores/otras/otras_imprimir.php"
PRIMER_DIA = date(2008, 1, 2)
CSV_DIARIO = DATA / "tc_cotizaciones.csv"
CSV_MONEDAS = DATA / "tc_monedas.csv"
COLS_DIARIO = [
    "fecha", "tabla_no", "tc_oficial_bs_usd", "ufv_bs",
    "oro_usd_oz", "plata_usd_oz", "deg_usd", "sofr_pct", "descargado",
]
COLS_MONEDAS = ["fecha", "pais", "moneda", "codigo", "bs_por_unidad", "unidades_por_usd"]

URL_TCO = "https://www.bcb.gob.bo/bcb_tco_publico_ultima_cotizacion.php"
URL_TCO_CSV = "https://www.bcb.gob.bo/bcb_tco_publico_descargar_csv.php"
PRIMER_CORTE = date(2026, 6, 26)
CSV_BANCOS = DATA / "tco_bancos.csv"
CSV_OPERACIONES = DATA / "tco_operaciones.csv"
CSV_VIGENCIA = DATA / "tco_vigencia.csv"
COLS_BANCOS = [
    "fecha_corte", "vigencia_desde", "vigencia_hasta", "entidad",
    "compra_bs_usd", "monto_usd", "n_transacciones", "descargado",
]
COLS_OPERACIONES = [
    "fecha_corte", "vigencia_desde", "vigencia_hasta", "entidad",
    "tc_bs_usd", "n_transacciones", "monto_usd",
]
COLS_VIGENCIA = ["fecha", "tc_oficial_bs_usd"]
TOTAL, TCO = "TOTAL", "TCO (MEDIANA PONDERADA)"

# Cotizaciones "de vitrina" (compra y venta al público) de cada banco. El BCB no las
# publica; las toma el Monitor Cambiario de Bolivia (Osmar Bolívar) de las webs/APIs
# de cada banco. Fuente no oficial: solo muestra el último valor de cada banco.
URL_MONITOR = "https://osmarbolivar.github.io/bolivia-exchange-rate-dashboard/"
CSV_VITRINA = DATA / "tc_bancos_vitrina.csv"
COLS_VITRINA = ["fecha_cotizacion", "banco", "compra_bs_usd", "venta_bs_usd", "observado_en"]
BANCO_DEFECTO = "Mercantil"

MESES = {
    "ENERO": 1, "FEBRERO": 2, "MARZO": 3, "ABRIL": 4, "MAYO": 5, "JUNIO": 6,
    "JULIO": 7, "AGOSTO": 8, "SEPTIEMBRE": 9, "SETIEMBRE": 9, "OCTUBRE": 10,
    "NOVIEMBRE": 11, "DICIEMBRE": 12,
}

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
    "Accept-Language": "es-BO,es;q=0.9",
}


# --------------------------------------------------------------------------- #
# Red: GET con reintentos (igual que en los demás scripts)
# --------------------------------------------------------------------------- #
def get(sesion: requests.Session, url: str, params: dict | None = None,
        intentos: int = 3) -> requests.Response:
    """Si el sitio tarda, corta la conexión o responde 5xx, espera (5 s, 15 s) y reintenta.
    Un 4xx no se reintenta."""
    for k in range(intentos):
        try:
            r = sesion.get(url, params=params, headers=HEADERS, timeout=40)
            if r.status_code < 500:
                r.raise_for_status()
                r.encoding = "utf-8"
                return r
            error: Exception = requests.HTTPError(f"{r.status_code} en {url}", response=r)
        except (requests.ConnectionError, requests.Timeout) as e:
            error = e
        if k < intentos - 1:
            time.sleep(5 if k == 0 else 15)
    raise error


# --------------------------------------------------------------------------- #
# Utilidades de texto y números
# --------------------------------------------------------------------------- #
def _sin_tildes(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in texto if not unicodedata.combining(c)).upper()


def _limpio(texto: str) -> str:
    return re.sub(r"\s+", " ", texto.replace("\xa0", " ")).strip()


def _numero(texto: str) -> float | None:
    """Tabla de Cotizaciones: '1,629.4255' -> 1629.4255 ; '3.91%' -> 3.91 ; '' -> None"""
    t = _limpio(texto).replace("%", "").replace(",", "")
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def _numero_bo(texto: str) -> float | None:
    """Formato boliviano: '11.045.210,80' -> 11045210.8 ; '="5.742,86"' -> 5742.86 ; '-' -> None"""
    t = _limpio(texto).lstrip("=").strip('"').replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def _fechas_texto(texto: str) -> list[date]:
    """Todas las fechas 'D de MES de AAAA' de un texto, en orden (tolera espacios dobles)."""
    return [date(int(a), MESES[m], int(d))
            for d, m, a in re.findall(r"(\d{1,2})\s+DE\s+([A-Z]+)\s+DE\s+(\d{4})", _sin_tildes(texto))
            if m in MESES]


# --------------------------------------------------------------------------- #
# 1. Tabla de Cotizaciones
# --------------------------------------------------------------------------- #
def leer_tabla(html: str) -> dict | None:
    """Convierte el HTML de una tabla de cotizaciones en un dict.

    Devuelve None si el BCB responde "No existen datos registrados".
    """
    sopa = BeautifulSoup(html, "html.parser")
    texto = _limpio(sopa.get_text(" "))
    if "NO EXISTEN DATOS" in _sin_tildes(texto):
        return None

    m = re.search(r"TABLA DE COTIZACIONES DEL (\d{1,2}) DE ([A-Z]+) DE (\d{4})", _sin_tildes(texto))
    if not m:
        raise ValueError("No se encontró la fecha de la tabla")
    fecha = date(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
    n = re.search(r"TABLA No\.?\s*([\w-]+)", texto)

    fila = {c: None for c in COLS_DIARIO}
    fila["fecha"] = fecha.isoformat()
    fila["tabla_no"] = n.group(1) if n else None
    monedas: list[dict] = []

    for titulo in sopa.select("div.bloque-titulo"):
        bloque = _sin_tildes(_limpio(titulo.get_text()))
        tabla = titulo.find_next("table")
        if tabla is None:
            continue
        filas = [[_limpio(td.get_text()) for td in tr.find_all("td")] for tr in tabla.find_all("tr")]
        filas = [f for f in filas if f]

        if "OFICIAL" in bloque:                       # Bs/USD
            for f in filas:
                if "USD" in f:
                    fila["tc_oficial_bs_usd"] = _numero(f[-1])
        elif "MONEDAS" in bloque:                     # otras monedas
            for f in filas:
                if len(f) >= 5:
                    monedas.append({
                        "fecha": fila["fecha"], "pais": f[0], "moneda": f[1], "codigo": f[2],
                        "bs_por_unidad": _numero(f[3]), "unidades_por_usd": _numero(f[4]),
                    })
        elif "UFV" in bloque:
            if filas:
                fila["ufv_bs"] = _numero(filas[0][-1])
        elif "METALES" in bloque:
            for f in filas:
                if f[0].upper().startswith("ORO"):
                    fila["oro_usd_oz"] = _numero(f[-1])
                elif f[0].upper().startswith("PLATA"):
                    fila["plata_usd_oz"] = _numero(f[-1])
        elif "DEG" in bloque or "GIRO" in bloque:
            if filas:
                fila["deg_usd"] = _numero(filas[0][-1])
        elif "SOFR" in bloque:
            if filas and len(filas[0]) >= 2:
                fila["sofr_pct"] = _numero(filas[0][-1])

    if fila["tc_oficial_bs_usd"] is None:
        raise ValueError(f"Tabla del {fecha} sin tipo de cambio oficial")
    return {"diario": fila, "monedas": monedas}


def actualizar_cotizaciones(desde: date | None, hasta: date, sesion: requests.Session,
                            pausa: float = 1.0) -> None:
    diario = {f["fecha"]: f for f in leer_csv(CSV_DIARIO)}
    monedas = {(f["fecha"], f["codigo"]): f for f in leer_csv(CSV_MONEDAS)}

    if desde is None:
        # vuelve a revisar los últimos 7 días por si el BCB publicó con retraso
        desde = date.fromisoformat(max(diario)) - timedelta(days=7) if diario else PRIMER_DIA

    dias = [desde + timedelta(d) for d in range((hasta - desde).days + 1)]
    dias = [d for d in dias if d.weekday() < 5 and d.isoformat() not in diario]
    print(f"Cotizaciones: {len(dias)} días por consultar ({desde} a {hasta})")

    nuevos = 0
    for i, dia in enumerate(dias, 1):
        try:
            html = get(sesion, URL, {"qdd": dia.day, "qmm": dia.month, "qaa": dia.year}).text
            tabla = leer_tabla(html)
        except Exception as e:  # noqa: BLE001
            print(f"  {dia}: ERROR {e}")
            continue
        # Feriado: el BCB devuelve "sin datos" o la tabla del siguiente día hábil.
        if tabla is None or tabla["diario"]["fecha"] != dia.isoformat():
            continue
        tabla["diario"]["descargado"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        diario[dia.isoformat()] = tabla["diario"]
        for m in tabla["monedas"]:
            monedas[(m["fecha"], m["codigo"])] = m
        nuevos += 1
        print(f"  {dia}: Bs {tabla['diario']['tc_oficial_bs_usd']} por USD")
        if i % 100 == 0:  # guarda avances en descargas largas
            _guardar_cotizaciones(diario, monedas)
        time.sleep(pausa)

    _guardar_cotizaciones(diario, monedas)
    print(f"Cotizaciones: {nuevos} días nuevos. Total: {len(diario)} días")


def _guardar_cotizaciones(diario: dict, monedas: dict) -> None:
    guardar_csv(CSV_DIARIO, list(diario.values()), COLS_DIARIO, lambda f: f["fecha"])
    guardar_csv(CSV_MONEDAS, list(monedas.values()), COLS_MONEDAS,
                lambda f: (f["fecha"], f["codigo"]))


# --------------------------------------------------------------------------- #
# 2. Reporte del TCO (serie de vigencias por día calendario)
# --------------------------------------------------------------------------- #
def leer_reporte_tco(html: str) -> dict:
    """Lee el reporte del TCO por entidad bancaria y la serie diaria de vigencias."""
    sopa = BeautifulSoup(html, "html.parser")
    corte = sopa.select_one(".tco-public-date")
    vigencia = sopa.select_one(".tco-public-vigencia")
    if corte is None or vigencia is None:
        raise ValueError("No se encontró la fecha de corte o de vigencia del TCO")
    fecha_corte = _fechas_texto(corte.get_text())[0]
    vig = _fechas_texto(vigencia.get_text())
    desde, hasta = vig[0], vig[-1]

    bancos = []
    for tr in sopa.select("table.tco-public-table tbody tr"):
        c = [_limpio(td.get_text()) for td in tr.find_all("td")]
        if len(c) < 4:
            continue
        entidad = c[0]
        if entidad.upper().startswith("TOTALES"):
            entidad = TOTAL
        elif "MEDIANA" in entidad.upper():
            entidad = TCO
        n = _numero_bo(c[3])
        bancos.append({
            "fecha_corte": fecha_corte.isoformat(), "vigencia_desde": desde.isoformat(),
            "vigencia_hasta": hasta.isoformat(), "entidad": entidad,
            "compra_bs_usd": _numero_bo(c[1]), "monto_usd": _numero_bo(c[2]),
            "n_transacciones": int(n) if n is not None else None,
        })

    # Serie diaria. Cada fecha se lee con día, mes y año explícitos del texto
    # ('lunes 4 de enero de 2027'), nunca con el año en curso. Una fila posterior al último
    # día de vigencia del reporte no puede ser un TCO publicado: el 01-01-2027 la tabla del
    # BCB traía 'sábado 4 de diciembre de 2027' después del 4 de enero. Esas filas se
    # descartan y se informan.
    serie, descartadas = [], []
    for tr in sopa.select("table.tco-daily-table tbody tr"):
        c = [_limpio(td.get_text()) for td in tr.find_all("td")]
        f = _fechas_texto(c[0]) if c else []
        if len(c) >= 2 and f:
            fila = {"fecha": f[0].isoformat(), "tc_oficial_bs_usd": _numero_bo(c[1])}
            (descartadas if f[0] > hasta else serie).append(fila | {"texto": c[0]})
    for d in descartadas:
        print(f"TCO: se descarta la fila '{d['texto']}' ({d['fecha']}, {d['tc_oficial_bs_usd']}): "
              f"es posterior a la vigencia del reporte ({hasta}); error en la tabla del BCB")
    serie = [{k: v for k, v in f.items() if k != "texto"} for f in serie]

    if not bancos:
        raise ValueError("El reporte del TCO no trae la tabla de entidades")
    return {"bancos": bancos, "serie": serie}


def limpiar_vigencia(vigencia: dict[str, dict], hasta: str) -> list[dict]:
    """Quita de tco_vigencia las fechas posteriores al último día de vigencia publicado
    (o a más de 7 días de hoy): no son TCO reales, sino errores de la fuente o de lectura.
    Cada fila quitada queda anotada en el log."""
    limite = min(hasta or "9999-12-31", (date.today() + timedelta(days=7)).isoformat())
    buenas = []
    for f, fila in vigencia.items():
        if f > limite:
            print(f"TCO vigencia: se quita la fila {f} ({fila.get('tc_oficial_bs_usd')}): fecha posterior "
                  f"a la última vigencia publicada ({hasta}); error de la tabla del BCB, no es un dato real")
        else:
            buenas.append(fila)
    return buenas


def actualizar_reporte_tco(sesion: requests.Session) -> None:
    """Último reporte del TCO por banco y serie de vigencias por día calendario."""
    rep = leer_reporte_tco(get(sesion, URL_TCO).text)
    guardar_bancos(rep["bancos"])
    vigencia = {f["fecha"]: f for f in leer_csv(CSV_VIGENCIA)}
    vigencia.update({f["fecha"]: f for f in rep["serie"]})
    guardar_csv(CSV_VIGENCIA, limpiar_vigencia(vigencia, rep["bancos"][0]["vigencia_hasta"]),
                COLS_VIGENCIA, lambda f: f["fecha"])
    c = rep["bancos"][0]
    print(f"TCO: corte {c['fecha_corte']}, vigente del {c['vigencia_desde']} al {c['vigencia_hasta']}")


# --------------------------------------------------------------------------- #
# 3. Microdatos del TCO (todos los cortes desde el 26-06-2026)
# --------------------------------------------------------------------------- #
def _nombres_canonicos() -> dict[str, str]:
    """Nombre con que cada banco ya figura en tco_bancos.csv, indexado sin tildes.
    El BCB escribe el mismo banco con y sin tildes según la fecha ('BANCO DE CRÉDITO')."""
    return {_sin_tildes(f["entidad"]): f["entidad"] for f in leer_csv(CSV_BANCOS)}


def leer_microdatos_tco(texto: str, canon: dict[str, str] | None = None) -> dict[str, list[dict]]:
    """CSV de microdatos del TCO -> filas de tco_bancos y de tco_operaciones.

    Formato: separador ';', encabezado de varias líneas, 2 columnas por banco (N°, Monto),
    celdas como '="5.742,86"', '-' = vacío. Cada corte trae una fila por precio
    ('TC (En Bs/USD)') y cierra con las filas TOTAL (N° y monto por banco) y TCO (TC por banco).
    La columna 'TOTAL BANCOS' es el total del sistema: su TCO es el TCO oficial.
    """
    canon = canon or {}
    filas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    i_enc = next((i for i, f in enumerate(filas) if f and _sin_tildes(f[0]).startswith("FECHA DE CORTE")), None)
    if i_enc is None:
        raise ValueError("El CSV de microdatos no trae el encabezado 'Fecha de corte'")
    enc = filas[i_enc]
    # Las entidades ocupan las columnas 3, 5, 7...; el nombre está en la primera de cada par
    entidades = []
    for j in range(3, len(enc), 2):
        nombre = _limpio(enc[j])
        if not nombre:
            continue
        clave = _sin_tildes(nombre)
        if clave.startswith("TOTAL"):
            entidades.append((j, None))           # total del sistema
        else:
            entidades.append((j, canon.get(clave, clave)))

    def vigencia(txt: str) -> tuple[str, str]:
        fs = re.findall(r"\d{4}-\d{2}-\d{2}", txt)
        return fs[0], fs[-1]

    bancos: dict[tuple, dict] = {}
    operaciones = []
    for f in filas[i_enc + 2:]:
        if len(f) < 4 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", f[0].strip()):
            continue
        corte = f[0].strip()
        desde, hasta = vigencia(f[1])
        base = {"fecha_corte": corte, "vigencia_desde": desde, "vigencia_hasta": hasta}
        tipo = _sin_tildes(f[2].strip())
        for j, ent in entidades:
            n = _numero_bo(f[j]) if j < len(f) else None
            monto = _numero_bo(f[j + 1]) if j + 1 < len(f) else None
            if tipo == "TCO":
                nombre = TCO if ent is None else ent
                bancos.setdefault((corte, nombre), {**base, "entidad": nombre})["compra_bs_usd"] = n
            elif tipo == "TOTAL":
                nombre = TOTAL if ent is None else ent
                d = bancos.setdefault((corte, nombre), {**base, "entidad": nombre})
                d["monto_usd"] = monto
                d["n_transacciones"] = int(n) if n is not None else None
            elif ent is not None and (n is not None or monto is not None):
                operaciones.append({**base, "entidad": ent, "tc_bs_usd": _numero_bo(f[2]),
                                    "n_transacciones": int(n) if n is not None else None,
                                    "monto_usd": monto})
    # El TOTAL del sistema no lleva TC y el TCO no lleva monto (igual que el reporte HTML)
    for (corte, nombre), d in bancos.items():
        for c in ("compra_bs_usd", "monto_usd", "n_transacciones"):
            d.setdefault(c, None)
    return {"bancos": list(bancos.values()), "operaciones": operaciones}


def guardar_bancos(nuevas: list[dict]) -> None:
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M")
    bancos = {(f["fecha_corte"], f["entidad"]): f for f in leer_csv(CSV_BANCOS)}
    for f in nuevas:
        f.setdefault("descargado", ahora)
        bancos[(f["fecha_corte"], f["entidad"])] = f
    guardar_csv(CSV_BANCOS, list(bancos.values()), COLS_BANCOS,
                lambda f: (f["fecha_corte"], f["entidad"]))


def actualizar_microdatos_tco(sesion: requests.Session, desde: date, hasta: date) -> None:
    """Baja los microdatos del TCO entre dos fechas de corte y actualiza tco_bancos,
    tco_operaciones y, si falta algún día, tco_vigencia."""
    texto = get(sesion, URL_TCO_CSV, {"desde": desde.isoformat(), "hasta": hasta.isoformat()}).text
    res = leer_microdatos_tco(texto, _nombres_canonicos())
    if not res["bancos"]:
        print(f"TCO microdatos: sin cortes entre {desde} y {hasta}")
        return
    guardar_bancos(res["bancos"])

    cortes = {f["fecha_corte"] for f in res["bancos"]}
    ops = [f for f in leer_csv(CSV_OPERACIONES) if f["fecha_corte"] not in cortes] + res["operaciones"]
    guardar_csv(CSV_OPERACIONES, ops, COLS_OPERACIONES,
                lambda f: (f["fecha_corte"], f["entidad"], float(f["tc_bs_usd"] or 0)))

    # Cada corte rige de vigencia_desde a vigencia_hasta: completa los días que falten
    vigencia = {f["fecha"]: f for f in leer_csv(CSV_VIGENCIA)}
    agregados = 0
    for f in res["bancos"]:
        if f["entidad"] != TCO or f["compra_bs_usd"] is None:
            continue
        d, fin = date.fromisoformat(f["vigencia_desde"]), date.fromisoformat(f["vigencia_hasta"])
        while d <= fin:
            if d.isoformat() not in vigencia:
                vigencia[d.isoformat()] = {"fecha": d.isoformat(), "tc_oficial_bs_usd": f["compra_bs_usd"]}
                agregados += 1
            d += timedelta(days=1)
    guardar_csv(CSV_VIGENCIA, list(vigencia.values()), COLS_VIGENCIA, lambda f: f["fecha"])
    print(f"TCO microdatos: {len(cortes)} cortes ({min(cortes)} a {max(cortes)}), "
          f"{len(res['operaciones']):,} filas de operaciones"
          + (f", {agregados} días agregados a tco_vigencia" if agregados else ""))


# --------------------------------------------------------------------------- #
# 4. Vitrina (Monitor Cambiario, no oficial)
# --------------------------------------------------------------------------- #
def leer_vitrina(html: str) -> list[dict]:
    """Tabla 'Tipos de cambio de USD al público, por banco' del Monitor Cambiario."""
    sopa = BeautifulSoup(html, "html.parser")
    filas = []
    for tr in sopa.select("table.bank-public-table tbody tr"):
        c = [_limpio(td.get_text()) for td in tr.find_all("td")]
        if len(c) < 4 or not re.match(r"\d{4}-\d{2}-\d{2}", c[3]):   # 'Sin dato' se descarta
            continue
        filas.append({"fecha_cotizacion": c[3], "banco": c[0],
                      "compra_bs_usd": _numero_bo(c[1]), "venta_bs_usd": _numero_bo(c[2])})
    if not filas:
        raise ValueError("El Monitor Cambiario no trae la tabla de bancos")
    return filas


def _clave_vitrina(f: dict) -> tuple:
    num = lambda x: None if x in (None, "") else round(float(x), 4)  # noqa: E731
    return f["fecha_cotizacion"], f["banco"], num(f["compra_bs_usd"]), num(f["venta_bs_usd"])


def actualizar_vitrina(sesion: requests.Session) -> None:
    """Agrega las cotizaciones al público de cada banco (solo guarda las que cambian)."""
    nuevas = leer_vitrina(get(sesion, URL_MONITOR).text)
    filas = leer_csv(CSV_VITRINA)
    vistas = {_clave_vitrina(f) for f in filas}
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M")
    agregadas = 0
    for f in nuevas:
        if _clave_vitrina(f) not in vistas:
            f["observado_en"] = ahora
            filas.append(f)
            agregadas += 1
    guardar_csv(CSV_VITRINA, filas, COLS_VITRINA,
                lambda f: (f["fecha_cotizacion"], f["banco"], f["observado_en"]))
    for f in nuevas:
        if BANCO_DEFECTO.lower() in f["banco"].lower():
            print(f"{f['banco']} ({f['fecha_cotizacion']}): compra {f['compra_bs_usd']} "
                  f"/ venta {f['venta_bs_usd']}")
    print(f"Vitrina bancos: {agregadas} cotizaciones nuevas")


def vitrina_vigente(fecha: date, banco: str = BANCO_DEFECTO) -> dict | None:
    """Última cotización al público del banco publicada hasta `fecha` (inclusive)."""
    filas = [f for f in leer_csv(CSV_VITRINA)
             if banco.lower() in f["banco"].lower() and f["fecha_cotizacion"] <= fecha.isoformat()]
    if not filas:
        return None
    return max(filas, key=lambda f: (f["fecha_cotizacion"], f["observado_en"]))


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
def leer_csv(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    with ruta.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def guardar_csv(ruta: Path, filas: list[dict], columnas: list[str], clave) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    filas = sorted(filas, key=clave)
    tmp = ruta.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columnas, extrasaction="ignore")
        w.writeheader()
        for fila in filas:
            w.writerow({k: ("" if fila.get(k) is None else fila.get(k)) for k in columnas})
    tmp.replace(ruta)


# --------------------------------------------------------------------------- #
# Actualización completa
# --------------------------------------------------------------------------- #
def actualizar(desde: date | None, hasta: date, tco_historico: bool = False) -> None:
    sesion = requests.Session()
    pasos = [
        ("Cotizaciones", lambda: actualizar_cotizaciones(desde, hasta, sesion)),
        ("TCO reporte", lambda: actualizar_reporte_tco(sesion)),
        # Microdatos: los últimos 10 días (recupera cortes publicados después de la corrida)
        ("TCO microdatos", lambda: actualizar_microdatos_tco(
            sesion, PRIMER_CORTE if tco_historico else date.today() - timedelta(days=10), date.today())),
        ("Vitrina bancos", lambda: actualizar_vitrina(sesion)),
    ]
    errores = 0
    for nombre, paso in pasos:
        try:
            paso()
        except Exception as e:  # noqa: BLE001  (una fuente caída no detiene las demás)
            errores += 1
            print(f"{nombre}: ERROR {e}")
    if errores:
        sys.exit(1)


# --------------------------------------------------------------------------- #
# Consulta: TC vigente en una fecha
# --------------------------------------------------------------------------- #
def tc_vigente(fecha: date) -> tuple[str, float]:
    """TC oficial vigente en `fecha`.

    El BCB publica el TCO cada día hábil a las 23:30 con vigencia desde el día
    siguiente; lo publicado el viernes rige sábado, domingo y lunes. Por eso un
    fin de semana o feriado usa la tabla del SIGUIENTE día hábil:
      1. data/tco_vigencia.csv (día calendario, desde 27-06-2026), si tiene la fecha;
      2. si no, la primera tabla de tc_cotizaciones.csv con fecha >= `fecha`.
    Devuelve (origen, tc). Si falta el dato, actualiza primero.
    """
    f = fecha.isoformat()
    for intento in range(2):
        vigencia = {r["fecha"]: r for r in leer_csv(CSV_VIGENCIA)}
        if f in vigencia and vigencia[f]["tc_oficial_bs_usd"]:
            return "vigencia BCB", float(vigencia[f]["tc_oficial_bs_usd"])
        diario = {r["fecha"]: r for r in leer_csv(CSV_DIARIO)}
        siguientes = [d for d in diario if d >= f]
        if siguientes:
            d = min(siguientes)
            return f"tabla del {d}", float(diario[d]["tc_oficial_bs_usd"])
        if intento == 0:
            try:
                actualizar(None, date.today() + timedelta(days=1))
            except SystemExit:
                pass
    raise SystemExit(f"El BCB todavía no publicó el TC vigente para el {fecha}")


def consultar(fecha: date, usd: float | None, banco: str) -> None:
    origen, tc = tc_vigente(fecha)
    print(f"TC oficial BCB vigente el {fecha}: Bs {tc:.2f} por USD ({origen})")
    if usd is not None:
        print(f"  USD {usd:,.2f} = Bs {usd * tc:,.2f}")
    v = vitrina_vigente(fecha, banco)
    if v is None:
        print(f"Sin cotización al público de '{banco}' hasta el {fecha}")
        return
    nota = "" if v["fecha_cotizacion"] == fecha.isoformat() else \
        f" (última publicada: {v['fecha_cotizacion']})"
    print(f"{v['banco']}: compra Bs {float(v['compra_bs_usd']):.2f} / "
          f"venta Bs {float(v['venta_bs_usd']):.2f}{nota}")
    if usd is not None:
        print(f"  USD {usd:,.2f} a la venta del banco = Bs {usd * float(v['venta_bs_usd']):,.2f}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--desde", type=date.fromisoformat, help="primer día de la Tabla de Cotizaciones a bajar")
    # mañana incluido: después de las 23:30 el BCB ya publicó el TCO del día siguiente
    p.add_argument("--hasta", type=date.fromisoformat, default=date.today() + timedelta(days=1))
    p.add_argument("--tco-historico", action="store_true",
                   help="baja los microdatos del TCO desde el 26-06-2026 (todos los cortes)")
    p.add_argument("--fecha", type=date.fromisoformat, help="consulta el TC vigente en esa fecha")
    p.add_argument("--usd", type=float, help="con --fecha: convierte ese monto en USD a Bs")
    p.add_argument("--banco", default=BANCO_DEFECTO,
                   help="con --fecha: banco cuya cotización al público mostrar (por defecto Mercantil)")
    a = p.parse_args()

    if a.fecha:
        consultar(a.fecha, a.usd, a.banco)
        return
    actualizar(a.desde, a.hasta, a.tco_historico)


if __name__ == "__main__":
    main()
