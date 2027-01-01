"""
Control de calidad de la base del BCB.

Revisa que cada tabla esté al día y que sus valores sean razonables. Termina con código 1
si encuentra algún ERROR, para que GitHub Actions marque la corrida en rojo y te avise por
correo. Las ADVERTENCIAS se muestran pero no detienen nada.

Uso:
    python validar.py
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).parent / "data"
HOY = date.today()

problemas: list[tuple[str, str, str]] = []   # (nivel, tabla, mensaje)


def anotar(nivel: str, tabla: str, msg: str) -> None:
    problemas.append((nivel, tabla, msg))


def leer(nombre: str) -> pd.DataFrame | None:
    ruta = DATA / f"{nombre}.csv"
    if not ruta.exists():
        anotar("ERROR", nombre, "no existe el archivo")
        return None
    return pd.read_csv(ruta, low_memory=False)


def dias_habiles_desde(f: pd.Timestamp) -> int:
    return int(np.busday_count(f.date(), HOY))


def frescura(df: pd.DataFrame, tabla: str, col: str, max_habiles: int, nivel: str = "ERROR") -> None:
    """La fecha más reciente no debe tener más de `max_habiles` días hábiles de atraso."""
    f = pd.to_datetime(df[col], errors="coerce").max()
    if pd.isna(f):
        anotar("ERROR", tabla, f"la columna {col} no tiene fechas")
        return
    atraso = dias_habiles_desde(f)
    if atraso > max_habiles:
        anotar(nivel, tabla, f"último dato {f.date()} ({atraso} días hábiles de atraso; "
                             f"máximo {max_habiles})")


def rango(df: pd.DataFrame, tabla: str, cols: list[str], lo: float, hi: float) -> None:
    for c in cols:
        if c not in df:
            continue
        v = pd.to_numeric(df[c], errors="coerce")
        malos = df.loc[(v < lo) | (v > hi)]
        if len(malos):
            ej = ", ".join(f"{r[df.columns[0]]}={r[c]}" for _, r in malos.head(3).iterrows())
            anotar("ERROR", tabla, f"{c}: {len(malos)} valores fuera de [{lo}, {hi}] (p. ej. {ej})")


def fechas_limpias(df: pd.DataFrame, tabla: str, col: str) -> None:
    f = pd.to_datetime(df[col], errors="coerce")
    if (n := int(f.duplicated().sum())):
        anotar("ERROR", tabla, f"{n} fechas repetidas")
    if (n := int((f.dt.day_of_week >= 5).sum())):
        anotar("ERROR", tabla, f"{n} fechas en fin de semana")
    if (n := int((f.dt.date > HOY).sum())):
        anotar("ERROR", tabla, f"{n} fechas en el futuro")


def ultima_fila_completa(df: pd.DataFrame, tabla: str, col_fecha: str, cols: list[str],
                         nivel: str = "ERROR") -> None:
    ult = df.sort_values(col_fecha).iloc[-1]
    for c in cols:
        if isinstance(c, tuple):                  # basta con que una de las columnas tenga dato
            if all(pd.isna(ult.get(x)) for x in c):
                anotar(nivel, tabla, f"el último día ({ult[col_fecha]}) no tiene {' ni '.join(c)}")
        elif pd.isna(ult.get(c)):
            anotar(nivel, tabla, f"el último día ({ult[col_fecha]}) no tiene {c}")


# --------------------------------------------------------------------------- #
# Reporte diario de OMA
# --------------------------------------------------------------------------- #
if (oma := leer("oma_diario")) is not None:
    frescura(oma, "oma_diario", "fecha", 5)
    fechas_limpias(oma, "oma_diario", "fecha")
    pct = [c for c in oma if c.endswith("_pct") or c.startswith("letras_") or c in ("prime_rate", "fed_funds")]
    # En UFV y MVDOL las tasas reales pueden ser muy negativas (p. ej. -13 % en 2025-2026)
    indexadas = [c for c in pct if "_mu_" in c or "_mv_" in c or "ufv" in c]
    rango(oma, "oma_diario", [c for c in pct if c not in indexadas], -5, 100)
    rango(oma, "oma_diario", indexadas, -30, 100)
    rango(oma, "oma_diario", ["tc_compra", "tc_venta", "tc_oficial"], 5, 25)
    rango(oma, "oma_diario", ["ufv"], 1, 10)
    for c, hi in {"tc_chile": 2000, "tc_japon": 300, "tc_reino_unido": 2, "tc_peru": 10,
                  "tc_brasil": 10, "tc_mexico": 40, "tc_union_europea": 2}.items():
        rango(oma, "oma_diario", [c], 0, hi)
    # La UFV sigue a la inflación: un salto de más de 1 % en un día es un error de lectura
    u = oma.sort_values("fecha")["ufv"].astype(float)
    salto = (u.pct_change().abs() > 0.01) & u.notna() & u.shift().notna()
    if (n := int(salto.sum())):
        anotar("ERROR", "oma_diario", f"ufv: {n} saltos diarios mayores a 1 %")
    ultima_fila_completa(oma, "oma_diario", "fecha", ["ufv", ("tc_oficial", "tc_venta")])

# --------------------------------------------------------------------------- #
# Tasas TRe
# --------------------------------------------------------------------------- #
if (t := leer("tasas_bcb")) is not None:
    # Si el BCB no publicó días nuevos en su página de tasas, el atraso es de la fuente
    # (aviso); si publicó días que la base no tiene, es un fallo del scraper (error).
    nivel_tasas = "ERROR"
    pub = DATA / "tasas_publicacion.json"
    if pub.exists():
        try:
            info = json.loads(pub.read_text(encoding="utf-8"))
            revisado = datetime.fromisoformat(info["revisado"]).date()
            ultima_pub = info["ultima_fecha_publicada"]
            ultima_csv = str(pd.to_datetime(t["fecha"]).max().date())
            if (HOY - revisado).days <= 2:
                if ultima_csv >= ultima_pub:
                    nivel_tasas = "ADVERTENCIA"
                    if dias_habiles_desde(pd.Timestamp(ultima_csv)) > 5:
                        anotar("ADVERTENCIA", "tasas_bcb", f"el BCB no publica tasas diarias desde el "
                               f"{ultima_pub} (atraso de la fuente; la base tiene todo lo publicado)")
                else:
                    anotar("ERROR", "tasas_bcb", f"el BCB publicó hasta el {ultima_pub} pero la base "
                                                 f"llega al {ultima_csv}")
        except (ValueError, KeyError) as e:
            anotar("ADVERTENCIA", "tasas_bcb", f"no se pudo leer tasas_publicacion.json ({e})")
    if nivel_tasas == "ERROR":
        frescura(t, "tasas_bcb", "fecha", 5)
    fechas_limpias(t, "tasas_bcb", "fecha")
    rango(t, "tasas_bcb", [c for c in t if c.startswith(("tre_", "interbancaria_", "venta_directa_"))
                           and c != "tre_vigencia"], -1, 30)
    ultima_fila_completa(t, "tasas_bcb", "fecha", ["tre_mn", "tre_me"], nivel="ADVERTENCIA")

# --------------------------------------------------------------------------- #
# Interbancario, reportos y subastas
# --------------------------------------------------------------------------- #
if (ib := leer("interbancario")) is not None:
    frescura(ib, "interbancario", "fecha_operacion", 10, "ADVERTENCIA")
    rango(ib, "interbancario", ["min_pct", "max_pct", "prom_pond_pct"], 0, 50)

if (rp := leer("reportos_bcb")) is not None:
    rango(rp, "reportos_bcb", ["tasa_premio_pct"], 0, 50)

if (s := leer("subastas")) is not None:
    frescura(s, "subastas", "fecha_subasta", 30, "ADVERTENCIA")
    # Las subastas en UFV de 2025 se adjudicaron a tasas reales negativas (hasta -9 %)
    rango(s, "subastas", ["tre_pct", "td_pct", "tea_pct", "trn_pct"], -30, 50)

# --------------------------------------------------------------------------- #
# Información Estadística Semanal (RIN, emisión, base monetaria...)
# --------------------------------------------------------------------------- #
if (ed := leer("estadisticas_diario")) is not None:
    frescura(ed, "estadisticas_diario", "fecha", 15)
if (em := leer("estadisticas_mensual")) is not None:
    claves = ["base_monetaria", "emision_monetaria", "v_reservas_internacionales_netas", "ufv"]
    faltan = [c for c in claves if c not in em]
    if faltan:
        anotar("ERROR", "estadisticas_mensual",
               f"faltan variables clave: {', '.join(faltan)} (¿el BCB cambió una etiqueta del Excel?)")
    frescura(em, "estadisticas_mensual", "fecha", 60)
    ultima_fila_completa(em, "estadisticas_mensual", "fecha",
                         [c for c in claves if c in em], nivel="ADVERTENCIA")

if (si := leer("semanal_indice")) is not None:
    frescura(si, "semanal_indice", "fecha_publicacion", 15, "ADVERTENCIA")

# --------------------------------------------------------------------------- #
# Tipo de cambio (bcb_tc.py)
# --------------------------------------------------------------------------- #
# Saltos diarios del TC que son reales (verificados con los números de tabla del BCB):
# cambio de régimen del 29-06-2026 (6,86 -> 9,73) y el episodio de septiembre de 2026
# (12,64 -> 9,83 -> 12,06, tablas 166-26 a 177-26).
SALTOS_REALES = ("2026-06-29", ("2026-09-01", "2026-09-30"))
# Erratas del propio BCB en el reporte diario de OMA (el PDF trae otro TC que la Tabla de
# Cotizaciones): 10 al 19-02-2021 dice 'Compra 8,31'; el 17-08-2026 repite el TC del viernes.
ERRATAS_OMA_TC = {"2021-02-10", "2021-02-11", "2021-02-12", "2021-02-17", "2021-02-18",
                  "2021-02-19", "2026-08-17"}


def es_salto_real(f: str) -> bool:
    return any(f == x if isinstance(x, str) else x[0] <= f <= x[1] for x in SALTOS_REALES)


if (tc := leer("tc_cotizaciones")) is not None:
    frescura(tc, "tc_cotizaciones", "fecha", 5)
    f = pd.to_datetime(tc["fecha"])
    if (n := int(f.duplicated().sum())):
        anotar("ERROR", "tc_cotizaciones", f"{n} fechas repetidas")
    if (n := int((f.dt.day_of_week >= 5).sum())):
        anotar("ERROR", "tc_cotizaciones", f"{n} fechas en fin de semana")
    rango(tc, "tc_cotizaciones", ["tc_oficial_bs_usd"], 5, 20)
    rango(tc, "tc_cotizaciones", ["ufv_bs"], 1, 10)
    s = tc.sort_values("fecha")
    salto = s["tc_oficial_bs_usd"].astype(float).pct_change().abs() > 0.10
    raros = [x for x in s.loc[salto, "fecha"] if not es_salto_real(x)]
    if raros:
        anotar("ERROR", "tc_cotizaciones", f"saltos diarios del TC mayores a 10 %: {', '.join(raros[:5])}")
    ultima_fila_completa(tc, "tc_cotizaciones", "fecha", ["tc_oficial_bs_usd", "ufv_bs"])

    # Cruce con el reporte diario de OMA: mismo TC oficial en las mismas fechas
    if oma is not None:
        o = oma[["fecha", "tc_compra", "tc_oficial", "ufv"]].copy()
        o["tc_oma"] = o["tc_oficial"].fillna(o["tc_compra"])
        m = o.merge(tc[["fecha", "tc_oficial_bs_usd", "ufv_bs"]], on="fecha")
        dif = m[((m["tc_oma"] - m["tc_oficial_bs_usd"]).abs() > 0.005) & ~m["fecha"].isin(ERRATAS_OMA_TC)]
        if len(dif):
            ej = ", ".join(f"{r.fecha} ({r.tc_oma} vs {r.tc_oficial_bs_usd})" for r in dif.head(3).itertuples())
            anotar("ERROR", "cruce OMA / TC", f"{len(dif)} días con distinto TC oficial: {ej}")
        reciente = m[m["fecha"] >= (pd.Timestamp(HOY) - pd.Timedelta(days=60)).strftime("%Y-%m-%d")]
        dif_u = reciente[(reciente["ufv"] - reciente["ufv_bs"]).abs() > 0.0001]
        if len(dif_u):
            anotar("ADVERTENCIA", "cruce OMA / TC",
                   f"{len(dif_u)} días recientes con distinta UFV (p. ej. {dif_u['fecha'].iloc[0]})")

if (mon := leer("tc_monedas")) is not None:
    if (n := int(mon.duplicated(["fecha", "codigo"]).sum())):
        anotar("ERROR", "tc_monedas", f"{n} filas repetidas (fecha, moneda)")
    if tc is not None and (n := len(set(mon["fecha"]) - set(tc["fecha"]))):
        anotar("ERROR", "tc_monedas", f"{n} fechas que no están en tc_cotizaciones")

if (vig := leer("tco_vigencia")) is not None:
    f = pd.to_datetime(vig["fecha"])
    if (n := int(f.duplicated().sum())):
        anotar("ERROR", "tco_vigencia", f"{n} fechas repetidas")
    huecos = pd.date_range(f.min(), f.max()).difference(f)
    if len(huecos):
        anotar("ERROR", "tco_vigencia", f"faltan {len(huecos)} días calendario "
                                        f"(p. ej. {huecos[0].date()})")
    rango(vig, "tco_vigencia", ["tc_oficial_bs_usd"], 5, 20)
    if (atraso := (HOY - f.max().date()).days) > 4:
        anotar("ERROR", "tco_vigencia", f"último día {f.max().date()} ({atraso} días de atraso)")

if (tb := leer("tco_bancos")) is not None:
    if (n := int(tb.duplicated(["fecha_corte", "entidad"]).sum())):
        anotar("ERROR", "tco_bancos", f"{n} filas repetidas (corte, entidad)")
    rango(tb, "tco_bancos", ["compra_bs_usd"], 5, 20)
    if vig is not None:
        t = tb[tb["entidad"] == "TCO (MEDIANA PONDERADA)"].merge(
            vig, left_on="vigencia_desde", right_on="fecha", how="left")
        mal = t[(t["compra_bs_usd"] - t["tc_oficial_bs_usd"]).abs() > 0.005]
        if len(mal):
            anotar("ERROR", "tco_bancos", f"{len(mal)} cortes cuyo TCO no coincide con tco_vigencia "
                                          f"(p. ej. corte {mal['fecha_corte'].iloc[0]})")
        # Cada día con TCO vigente debe estar cubierto por algún corte
        cubiertos = set()
        for r in t.itertuples():
            cubiertos.update(d.strftime("%Y-%m-%d") for d in pd.date_range(r.vigencia_desde, r.vigencia_hasta))
        sin_corte = sorted(set(vig["fecha"]) - cubiertos)
        if sin_corte:
            anotar("ADVERTENCIA", "tco_bancos", f"{len(sin_corte)} días de tco_vigencia sin corte "
                                                f"(p. ej. {sin_corte[0]}); corre bcb_tc.py --tco-historico")

if (vt := leer("tc_bancos_vitrina")) is not None:
    f = pd.to_datetime(vt["fecha_cotizacion"], errors="coerce", format="%Y-%m-%d")
    if (n := int(f.isna().sum())):
        anotar("ERROR", "tc_bancos_vitrina", f"{n} filas sin fecha válida")
    if (n := int((f.dt.date > HOY).sum())):
        anotar("ERROR", "tc_bancos_vitrina", f"{n} fechas en el futuro")
    rango(vt, "tc_bancos_vitrina", ["compra_bs_usd", "venta_bs_usd"], 5, 20)
    if (n := int((vt["compra_bs_usd"] > vt["venta_bs_usd"]).sum())):
        anotar("ERROR", "tc_bancos_vitrina", f"{n} cotizaciones con compra mayor que venta")
    frescura(vt, "tc_bancos_vitrina", "fecha_cotizacion", 5, "ADVERTENCIA")

# --------------------------------------------------------------------------- #
# Fechas imposibles: ninguna fecha de dato puede estar a más de 7 días en el futuro
# (el TCO se publica a lo sumo para el fin de semana o feriado siguiente). Vencimientos de
# reportos y vigencias hasta quedan fuera porque sí son fechas futuras legítimas.
# --------------------------------------------------------------------------- #
LIMITE_FUTURO = pd.Timestamp(HOY) + pd.Timedelta(days=7)
for tabla, col in [("oma_diario", "fecha"), ("tasas_bcb", "fecha"), ("interbancario", "fecha_operacion"),
                   ("reportos_bcb", "fecha_operacion"), ("subastas", "fecha_subasta"),
                   ("oferta_subastas", "fecha_reporte"), ("estadisticas_mensual", "fecha"),
                   ("estadisticas_diario", "fecha"), ("tc_cotizaciones", "fecha"), ("tc_monedas", "fecha"),
                   ("tco_vigencia", "fecha"), ("tco_bancos", "fecha_corte"), ("tco_operaciones", "fecha_corte"),
                   ("tc_bancos_vitrina", "fecha_cotizacion")]:
    ruta = DATA / f"{tabla}.csv"
    if not ruta.exists():
        continue
    fechas = pd.to_datetime(pd.read_csv(ruta, usecols=[col], low_memory=False)[col], errors="coerce")
    futuras = fechas[fechas > LIMITE_FUTURO]
    if len(futuras):
        anotar("ERROR", tabla, f"{len(futuras)} fechas a más de 7 días en el futuro "
                               f"(p. ej. {futuras.min().date()}); revisar el parseo o la fuente")

# --------------------------------------------------------------------------- #
# Resumen
# --------------------------------------------------------------------------- #
errores = [p for p in problemas if p[0] == "ERROR"]
print(f"Validación de la base del BCB ({HOY})")
if not problemas:
    print("  Todo en orden.")
for nivel, tabla, msg in sorted(problemas):
    print(f"  {nivel:<11} {tabla:<22} {msg}")
print(f"{len(errores)} errores, {len(problemas) - len(errores)} advertencias")
sys.exit(1 if errores else 0)
