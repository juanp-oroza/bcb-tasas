"""
exportar_excel.py — Junta todos los CSV de data/ en un solo Excel (BCB_datos.xlsx),
con una hoja por tabla, encabezados con formato, fechas como fechas, filtros y
paneles inmovilizados. Así no hay problemas con el separador ';' / ',' al abrir los CSV.

Uso:
    python exportar_excel.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BASE = Path(__file__).parent
DATA = BASE / "data"
SALIDA = BASE / "BCB_datos.xlsx"

# (archivo, nombre de hoja, descripción, columna para ordenar)
TABLAS = [
    ("oma_diario.csv", "OMA diario",
     "Reporte diario de Operaciones de Mercado Abierto: tipo de cambio, UFV, reportos y tasas del BCB, "
     "Fondo RAL, reporto BBV, Letras del Tesoro EE.UU./Chile/México, Fed Funds y tipos de cambio.", "fecha"),
    ("tasas_bcb.csv", "Tasas TRe",
     "Tasas de interés de referencia (TRe) por moneda, tasa interbancaria promedio y tasas de los "
     "valores de venta directa del BCB (desde 2024).", "fecha"),
    ("interbancario.csv", "Interbancario",
     "Operaciones interbancarias: mínimo, máximo, promedio ponderado, plazo y monto, por moneda y segmento.",
     "fecha_operacion"),
    ("reportos_bcb.csv", "Reportos BCB",
     "Operaciones de reporto vigentes con el BCB (cada operación).", "fecha_operacion"),
    ("subastas.csv", "Subastas",
     "Resultados de subastas de Letras y Bonos del BCB y del TGN, por serie (tasas promedio ponderadas).",
     "fecha_subasta"),
    ("oferta_subastas.csv", "Oferta subastas",
     "Oferta semanal de valores en subasta publicada en el reporte diario.", "fecha_reporte"),
    ("estadisticas_mensual.csv", "Estadísticas mensuales",
     "Información Estadística Semanal del BCB, cierres mensuales desde 1987: base monetaria, emisión, "
     "agregados M'1-M'3, depósitos, crédito, bolivianización, encaje, RIN, inflación, tipo de cambio. "
     "Ver la hoja 'Variables' para nombres y unidades.", "fecha"),
    ("estadisticas_diario.csv", "Estadísticas semanales",
     "Mismas variables con datos semanales y diarios recientes.", "fecha"),
    ("estadisticas_variables.csv", "Variables",
     "Catálogo de las variables de las estadísticas: código, sección, nombre completo y unidad.", "fila_excel"),
    ("macro_diario.csv", "Macro 2010-2016",
     "Emisión monetaria, reservas internacionales, depósitos y excedente/deficiencia de encaje (2010-2016).",
     "fecha"),
    ("tc_cotizaciones.csv", "TC cotizaciones",
     "Tabla de Cotizaciones del BCB por día hábil desde 2008: TC oficial (Bs/USD), UFV, oro, plata, DEG y "
     "SOFR. La fecha es la de vigencia del tipo de cambio.", "fecha"),
    ("tc_monedas.csv", "TC monedas",
     "Cotización de 22 monedas extranjeras por día (Bs por unidad y unidades por USD). Indicativas según "
     "el BCB; solo la del dólar es oficial.", "fecha"),
    ("tco_vigencia.csv", "TCO vigencia",
     "TCO vigente cada día calendario, incluidos fines de semana y feriados (desde 27-06-2026). Para el TC "
     "de un pago en una fecha, buscar aquí.", "fecha"),
    ("tco_bancos.csv", "TCO bancos",
     "Por corte y banco: TC de compra de USD (mediana ponderada), monto y n.º de transacciones; filas TOTAL "
     "y TCO (MEDIANA PONDERADA). El corte de un día rige desde el día siguiente.", "fecha_corte"),
    ("tco_operaciones.csv", "TCO operaciones",
     "Distribución completa de las compras de USD de cada banco por precio, en cada corte (microdatos del "
     "BCB).", "fecha_corte"),
    ("tc_bancos_vitrina.csv", "Vitrina bancos",
     "Cotización al público (compra y venta) de cada banco, una fila cada vez que cambia. Fuente NO oficial: "
     "Monitor Cambiario de Bolivia (Osmar Bolívar).", "fecha_cotizacion"),
]

FUENTE = Font(name="Arial", size=10)
NEGRITA = Font(name="Arial", size=10, bold=True, color="FFFFFF")
TITULO = Font(name="Arial", size=14, bold=True)
RELLENO = PatternFill("solid", start_color="1F4E78")
BORDE = Border(bottom=Side(style="thin", color="999999"))


def formato_columna(nombre: str, serie: pd.Series) -> str | None:
    n = nombre.lower()
    if n.startswith(("fecha", "vigencia_")) or n in ("vencimiento", "reportos_ult_fecha"):
        return "dd/mm/yyyy"
    if not pd.api.types.is_numeric_dtype(serie):
        return None
    if "pct" in n or n.startswith(("tre_", "interbancaria_", "venta_directa", "letras_")) \
            or n in ("prime_rate", "fed_funds"):
        return "0.00"                         # tasas en porcentaje (ya vienen x100)
    if n.startswith("ufv"):
        return "0.00000"
    if n.endswith("_bs_usd"):
        return "0.00"
    if n in ("bs_por_unidad", "unidades_por_usd", "deg_usd"):
        return "#,##0.0000"
    if n.startswith("tc_"):
        return "#,##0.000"
    if "dias" in n or n in ("n_posturas", "cantidad", "n_transacciones"):
        return "#,##0"
    return "#,##0.00"


def hoja_datos(wb: Workbook, df: pd.DataFrame, nombre: str) -> None:
    ws = wb.create_sheet(nombre)
    cols = list(df.columns)
    for j, c in enumerate(cols, 1):
        cel = ws.cell(row=1, column=j, value=c)
        cel.font, cel.fill = NEGRITA, RELLENO
        cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    formatos = [formato_columna(c, df[c]) for c in cols]
    for fila in df.itertuples(index=False):
        ws.append([None if (isinstance(v, float) and pd.isna(v)) or v is pd.NaT else
                   (v.to_pydatetime().date() if isinstance(v, pd.Timestamp) else v) for v in fila])
    for j, (c, fmt) in enumerate(zip(cols, formatos), 1):
        letra = get_column_letter(j)
        ancho = min(max(len(str(c)), 10) + 2, 45)
        ws.column_dimensions[letra].width = ancho
        for (cel,) in ws.iter_rows(min_row=2, min_col=j, max_col=j):
            cel.font = FUENTE
            if fmt:
                cel.number_format = fmt
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions


def main() -> None:
    wb = Workbook()
    ind = wb.active
    ind.title = "Índice"
    ind["A1"] = "Datos del Banco Central de Bolivia"
    ind["A1"].font = TITULO
    ind["A2"] = ("Recopilados de los reportes y tablas del BCB (www.bcb.gob.bo). Tasas en porcentaje; "
                 "montos 'miles' en miles de la moneda indicada. Celdas vacías = sin dato ese día.")
    ind["A2"].font = Font(name="Arial", size=10, italic=True)
    for j, h in enumerate(["Hoja", "Contenido", "Filas", "Desde", "Hasta"], 1):
        c = ind.cell(row=4, column=j, value=h)
        c.font, c.fill = NEGRITA, RELLENO

    fila = 5
    for archivo, hoja, desc, col_fecha in TABLAS:
        ruta = DATA / archivo
        if not ruta.exists():
            continue
        df = pd.read_csv(ruta)
        for c in df.columns:
            if c.lower().startswith(("fecha", "vigencia_")) or c in ("vencimiento", "reportos_ult_fecha"):
                df[c] = pd.to_datetime(df[c], errors="coerce")
        if col_fecha in df.columns:
            df = df.sort_values(col_fecha, na_position="first")
        texto = [c for c in ("nota", "periodo_info", "archivo", "fuente", "descargado", "observado_en")
                 if c in df.columns]
        df = df[[c for c in df.columns if c not in texto] + texto]   # notas al final
        hoja_datos(wb, df, hoja)
        f = (df[col_fecha].dropna() if col_fecha in df.columns
             and pd.api.types.is_datetime64_any_dtype(df[col_fecha]) else pd.Series(dtype="datetime64[ns]"))
        valores = [hoja, desc, len(df),
                   f.min().date() if len(f) else None, f.max().date() if len(f) else None]
        for j, v in enumerate(valores, 1):
            c = ind.cell(row=fila, column=j, value=v)
            c.font = FUENTE
            c.alignment = Alignment(vertical="top", wrap_text=(j == 2))
            c.border = BORDE
            if j in (4, 5):
                c.number_format = "dd/mm/yyyy"
            if j == 3:
                c.number_format = "#,##0"
        ind.cell(row=fila, column=1).hyperlink = f"#'{hoja}'!A1"
        ind.cell(row=fila, column=1).font = Font(name="Arial", size=10, color="0563C1", underline="single")
        fila += 1
        print(f"{hoja}: {len(df):,} filas")

    for letra, ancho in zip("ABCDE", (18, 90, 10, 12, 12)):
        ind.column_dimensions[letra].width = ancho
    wb.save(SALIDA)
    print(f"Listo -> {SALIDA}")


if __name__ == "__main__":
    main()
