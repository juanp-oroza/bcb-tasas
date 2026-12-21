"""
Control de calidad de la base del BCB.

Revisa que cada tabla esté al día y que sus valores sean razonables. Termina con código 1
si encuentra algún ERROR, para que GitHub Actions marque la corrida en rojo y te avise por
correo. Las ADVERTENCIAS se muestran pero no detienen nada.

Uso:
    python validar.py
"""
from __future__ import annotations

import sys
from datetime import date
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
    if (n := int((f.dt.weekday >= 5).sum())):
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
