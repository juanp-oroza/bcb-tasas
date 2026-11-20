"""
bcb_estadisticas.py — "Información Estadística Semanal" del BCB (1987 - hoy).

Fuente: https://www.bcb.gob.bo/?q=estad-sticas-semanales
Cada semana el BCB publica un Excel con ~180 variables: balance del BCB (base monetaria,
emisión, crédito interno), agregados monetarios (M'1, M'2, M'3), títulos públicos y
reportos, inflación, tasas de reporto, depósitos, ahorro, crédito y bolivianización del
sistema financiero, encaje legal, reservas internacionales (oro, divisas, DEG), venta de
dólares, transferencias al exterior, tipo de cambio y UFV.

Cada Excel trae toda la historia mensual desde 1987 más las semanas y días recientes, así
que basta el último para tener la serie mensual completa. Con --historico se procesan
también los Excel anteriores para recuperar los datos semanales y diarios pasados.

Salidas en data/:
  xlsx/estadisticas/                  Excel originales
  estadisticas_semanales_largo.csv    formato largo: variable, fecha, frecuencia, valor
  estadisticas_mensual.csv            formato ancho: una fila por mes, una columna por variable
  estadisticas_diario.csv             formato ancho: datos semanales y diarios
  estadisticas_variables.csv          catálogo: código, sección, nombre completo, unidad

Uso:
    python bcb_estadisticas.py              # el Excel más reciente
    python bcb_estadisticas.py --historico  # todos los Excel publicados
    python bcb_estadisticas.py --reprocesar # relee los Excel ya descargados
"""

from __future__ import annotations

import argparse
import re
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests
from openpyxl import load_workbook

import bcb_oma as b

RUTA = "?q=estad-sticas-semanales"
CARPETA = b.DATA / "xlsx" / "estadisticas"
LARGO = b.DATA / "estadisticas_semanales_largo.csv"

# Etiquetas que solo tienen sentido junto a la variable de la que dependen
HIJAS = re.compile(r"^(Moneda nacional|Moneda extranjera|Pro Memoria|Bolivianizaci|Unidad de fomento|"
                   r"Del cual|d/c|MN\b|ME\b|MN y|ME y|MN,|ME,|Efectivo|T[ií]tulos|[a-g]\. |[a-g]\) )", re.I)


def slug(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    t = re.sub(r"\(.*?\)", "", limpiar_nombre(t).lower())
    t = re.sub(r"(?<=[a-z]{3})\d+\b", "", t)          # quita llamadas a notas: 'financiero5'
    t = t.replace("m'", "m").replace("m1", "m1")
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    return t[:60]


def unidad_de(*textos: str) -> str:
    """Primera unidad que aparezca en la etiqueta, el subtítulo o la sección."""
    for fuente in textos:
        if not fuente:
            continue
        if "tonelada" in fuente.lower():
            return "toneladas"
        if (m := re.search(r"(millones de (?:Bs|USD|bolivianos|dólares))|\((%)\)|\((Bs/[^)]*)\)|"
                           r"\(([^()]*=100)\)", fuente, re.I)):
            return next(g for g in m.groups() if g).strip()
        if re.search(r"Variaci[oó]n|Bolivianizaci|/ M|Tasas? premio|Participaci", fuente):
            return "%"
        if re.search(r"Valor referencial|Tipo de cambio", fuente, re.I):
            return "Bs/USD"
    return ""


def limpiar_nombre(t: str) -> str:
    """Quita llamadas a notas al pie: 'Financiero5', 'Bolsín 15', '(%) 6', 'ME)13'."""
    t = re.sub(r"(?<=[a-záéíóúñ)])\d{1,2}(?=\s|$|\()", "", t)
    t = re.sub(r"\s+\d{1,2}\s*$", "", t)
    return re.sub(r"\s+", " ", t).strip()


def fecha_excel(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 20000 < v < 80000:
        return date(1899, 12, 30) + timedelta(days=int(v))
    if isinstance(v, str) and (m := re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*", v)):
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return None


def leer_excel(ruta: Path) -> tuple[list[dict], list[dict]]:
    """Devuelve (observaciones en formato largo, catálogo de variables)."""
    wb = load_workbook(ruta, data_only=True)
    ws = wb.worksheets[0]
    filas = list(ws.iter_rows(values_only=True))

    # 1) Fila de encabezados: la que tiene más fechas
    def n_fechas(f):
        return sum(fecha_excel(v) is not None for v in f)
    i_enc = max(range(min(12, len(filas))), key=lambda i: n_fechas(filas[i]))
    # si la fila elegida es la de días (debajo de 'Semana k'), el encabezado es la de arriba
    if i_enc > 0 and any(isinstance(v, str) and v.strip().lower().startswith("semana") for v in filas[i_enc - 1]):
        i_enc -= 1
    enc, sub = filas[i_enc], filas[i_enc + 1] if i_enc + 1 < len(filas) else ()

    # 2) Frecuencia de cada columna: fecha en la fila principal = mensual; 'Semana k' con
    #    fecha en la fila de abajo = semanal (grupo de una columna) o diaria (grupo de varias)
    columnas = {}
    grupos: list[list[int]] = []
    for c, v in enumerate(enc):
        f = fecha_excel(v)
        if f:
            columnas[c] = (f, "mensual")
            continue
        fs = fecha_excel(sub[c]) if c < len(sub) else None
        if fs is None:
            continue
        if isinstance(v, str) and v.strip().lower().startswith("semana"):
            grupos.append([c])
        elif grupos and grupos[-1][-1] == c - 1:
            grupos[-1].append(c)
        else:
            grupos.append([c])
        columnas[c] = (fs, None)
    for g in grupos:
        for c in g:
            columnas[c] = (columnas[c][0], "diaria" if len(g) > 1 else "semanal")

    # 3) Columnas de etiquetas: la sección suele ir en C y la variable en D
    col_et = max(range(6), key=lambda c: sum(isinstance(f[c], str) for f in filas if len(f) > c))
    col_sec = col_et - 1 if col_et > 0 else None

    obs, catalogo, usados = [], [], set()
    seccion, padre, subpadre, subtitulo = "", "", "", ""
    SUBPADRE = re.compile(r"^[a-g]\)\s")          # 'a) Créditos de liquidez…', 'b) Reportos'
    for i, f in enumerate(filas[i_enc + 1:], i_enc + 1):
        if len(f) <= col_et:
            continue
        if col_sec is not None and isinstance(f[col_sec], str) and len(f[col_sec].strip()) > 15:
            seccion, padre, subpadre, subtitulo = f[col_sec].strip(), "", "", ""
        et = f[col_et]
        if not isinstance(et, str) or not et.strip():
            continue
        limpio = limpiar_nombre(et)
        valores = {c: f[c] for c in columnas if c < len(f) and isinstance(f[c], (int, float))}
        if not valores:
            if not HIJAS.match(limpio):
                padre, subpadre, subtitulo = limpio, "", limpio   # subtítulo sin datos
            continue
        if SUBPADRE.match(limpio) and padre:
            nombre, subpadre = f"{padre} > {limpio}", limpio
        elif HIJAS.match(limpio) and padre:
            nombre = f"{padre} > {subpadre} > {limpio}" if subpadre else f"{padre} > {limpio}"
        else:
            nombre, padre, subpadre = limpio, limpio, ""
        codigo = slug(nombre.replace(" > ", " ")) or f"fila_{i}"
        base, k = codigo, 2
        while codigo in usados:
            codigo, k = f"{base}_{k}", k + 1
        usados.add(codigo)
        partes = nombre.split(" > ")
        catalogo.append({"codigo": codigo, "seccion": seccion, "variable": nombre,
                         "unidad": unidad_de(partes[-1], *reversed(partes[:-1]), subtitulo, seccion),
                         "fila_excel": i + 1})
        for c, v in valores.items():
            fch, frec = columnas[c]
            obs.append({"codigo": codigo, "fecha": fch.isoformat(), "frecuencia": frec, "valor": v})
    return obs, catalogo


def guardar(obs: list[dict], catalogo: list[dict], archivo: str) -> None:
    for o in obs:
        o["archivo"] = archivo
    df = pd.DataFrame(obs)
    if LARGO.exists():
        df = pd.concat([pd.read_csv(LARGO), df], ignore_index=True)
    # si una fecha aparece en varios Excel, vale la publicación más reciente (revisiones)
    df = df.drop_duplicates(subset=["codigo", "fecha", "frecuencia"], keep="last")
    df.sort_values(["codigo", "frecuencia", "fecha"]).to_csv(LARGO, index=False)
    b.anexar(b.DATA / "estadisticas_variables.csv", catalogo, ["codigo"], ["fila_excel"])


def exportar_anchos() -> None:
    if not LARGO.exists():
        return
    df = pd.read_csv(LARGO)
    cat = pd.read_csv(b.DATA / "estadisticas_variables.csv")
    orden = [c for c in cat.sort_values("fila_excel")["codigo"] if c in set(df["codigo"])]
    m = df[df.frecuencia == "mensual"].pivot_table(index="fecha", columns="codigo", values="valor", aggfunc="last")
    m.reindex(columns=[c for c in orden if c in m.columns]).to_csv(b.DATA / "estadisticas_mensual.csv")
    d = df[df.frecuencia != "mensual"].pivot_table(index=["fecha", "frecuencia"], columns="codigo",
                                                  values="valor", aggfunc="last")
    d.reindex(columns=[c for c in orden if c in d.columns]).to_csv(b.DATA / "estadisticas_diario.csv")
    print(f"Mensual: {len(m)} meses × {m.shape[1]} variables | Semanal/diario: {len(d)} fechas")


def procesar(url: str, f_pub) -> None:
    destino = CARPETA / b.nombre_local(url)
    if not destino.exists():
        r = b.get(url)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(r.content)
    obs, cat = leer_excel(destino)
    guardar(obs, cat, destino.name)
    b.marcar(url, "estadisticas")
    print(f"  {destino.name} ({f_pub}): {len(cat)} variables, {len(obs):,} datos")


def main() -> None:
    ap = argparse.ArgumentParser(description="Información Estadística Semanal del BCB")
    ap.add_argument("--historico", action="store_true", help="procesa todos los Excel publicados")
    ap.add_argument("--reprocesar", action="store_true", help="relee los Excel ya descargados")
    a = ap.parse_args()
    b.DATA.mkdir(exist_ok=True)

    if a.reprocesar:
        LARGO.unlink(missing_ok=True)
        (b.DATA / "estadisticas_variables.csv").unlink(missing_ok=True)
        archivos = sorted(CARPETA.glob("*.xls*"), key=lambda p: p.stat().st_mtime)
        # del más antiguo al más reciente, para que prevalezcan las últimas revisiones
        for ruta in archivos:
            try:
                obs, cat = leer_excel(ruta)
                guardar(obs, cat, ruta.name)
                print(f"{ruta.name}: {len(obs):,} datos")
            except Exception as e:  # noqa: BLE001
                print(f"{ruta.name}: no se pudo leer ({e})")
        exportar_anchos()
        return

    hechos = set(b.registro()["url"])
    pendientes, pagina = [], 0
    while True:
        url_pag = b.SITE + RUTA + (f"&page={pagina}" if pagina else "")
        try:
            html_txt = b.get(url_pag).text
        except requests.RequestException as e:
            print(f"página {pagina}: no se pudo leer ({e})")
            break
        xlsx = b.enlaces_pdf(html_txt, "xlsx") + b.enlaces_pdf(html_txt, "xls")
        hay_algo = xlsx or b.enlaces_pdf(html_txt, "pdf")
        if not hay_algo:
            break
        pendientes += [(u, f) for u, f in xlsx if u not in hechos]
        if not a.historico:
            pendientes = pendientes[:1]           # solo el más reciente
            break
        pagina += 1
        time.sleep(1)

    # Procesar del más antiguo al más reciente
    pendientes.sort(key=lambda x: x[1] or date.min)
    print(f"{len(pendientes)} Excel nuevos por procesar")
    for url, f in pendientes:
        try:
            procesar(url, f)
        except Exception as e:  # noqa: BLE001
            print(f"  error con {url}: {e}")
        time.sleep(1)
    exportar_anchos()


if __name__ == "__main__":
    main()
