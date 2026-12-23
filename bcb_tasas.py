"""
bcb_tasas.py — Registro diario de tasas de interés del Banco Central de Bolivia.

El BCB publica cada día hábil un PDF ("TD") en:
    https://www.bcb.gob.bo/webdocs/tasas_interes/TD_DD_MM_AAAA.pdf
con tasas activas, pasivas, interbancarias, TRe y valores de venta directa.

Este script:
  1. Busca el enlace exacto del día en la página de tasas (https://www.bcb.gob.bo/?q=tasas_interes);
     si no está, prueba las variantes de nombre que usa el BCB ('TD_15 12 2026.pdf',
     'TD_11 12 2026 (1).pdf'...).
  2. Descarga el PDF y lo guarda en  data/pdf/   (respaldo: nunca se pierde el dato).
  3. Guarda el texto completo en      data/txt/   (para revisar o re-procesar).
  4. Extrae las series clave y las agrega a data/tasas_bcb.csv (una fila por día).

Uso:
    python bcb_tasas.py                      # hoy
    python bcb_tasas.py --fecha 2025-10-06   # un día concreto
    python bcb_tasas.py --desde 2024-01-02   # rellena el histórico (existe desde ene-2024)
    python bcb_tasas.py --reprocesar         # relee los PDF ya bajados (sin internet)

Requisitos:  pip install requests pdfplumber pandas
"""

from __future__ import annotations

import argparse
import html
import json
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urljoin

import pandas as pd
import pdfplumber
import requests

BASE = "https://www.bcb.gob.bo/webdocs/tasas_interes/"
DATA = Path(__file__).parent / "data"
CSV = DATA / "tasas_bcb.csv"
PUBLICACION = DATA / "tasas_publicacion.json"   # último día publicado en la página del BCB
HEADERS = {"User-Agent": "Mozilla/5.0 (registro academico de tasas BCB)"}
PAGINA = "https://www.bcb.gob.bo/?q=tasas_interes"
RE_TD = re.compile(r"TD[ _]*(\d{1,2})[ _\-.]+(\d{1,2})[ _\-.]+(\d{4})[^/]*\.pdf$", re.I)
_LISTADO: dict[date, list[str]] | None = None


def listado(paginas: int = 3) -> dict[date, list[str]]:
    """{fecha: [url del PDF]} según los enlaces de la página de tasas del BCB.
    Se lee una sola vez por corrida. El BCB nombra los archivos de forma irregular
    ('TD_15 12 2026.pdf', 'TD_11 12 2026 (1).pdf'), así que el enlace real es más
    confiable que adivinar el nombre."""
    global _LISTADO
    if _LISTADO is not None:
        return _LISTADO
    _LISTADO = {}
    for p in range(paginas):
        url = PAGINA + (f"&page={p}" if p else "")
        try:
            r = requests.get(url, headers=HEADERS, timeout=40)
            r.raise_for_status()
        except requests.RequestException as e:
            print(f"  página de tasas {p}: no se pudo leer ({e})")
            break
        nuevos = 0
        for m in re.finditer(r'href="([^"]+\.pdf)"', r.text, re.I):
            u = urljoin(PAGINA, html.unescape(m.group(1)))
            if "/tasas_interes/" not in u:
                continue
            t = RE_TD.search(unquote(u).rsplit("/", 1)[-1])
            if not t:
                continue
            try:
                d = date(int(t.group(3)), int(t.group(2)), int(t.group(1)))
            except ValueError:
                continue
            _LISTADO.setdefault(d, [])
            if u not in _LISTADO[d]:
                _LISTADO[d].append(u)
                nuevos += 1
        if not nuevos:
            break
        time.sleep(1)
    if _LISTADO:
        print(f"  página de tasas: {len(_LISTADO)} días publicados "
              f"({min(_LISTADO)} a {max(_LISTADO)})")
        # validar.py lo usa para distinguir un atraso del BCB de un fallo del scraper
        DATA.mkdir(exist_ok=True)
        PUBLICACION.write_text(json.dumps({
            "ultima_fecha_publicada": max(_LISTADO).isoformat(),
            "revisado": datetime.now().astimezone().isoformat(timespec="seconds"),
            "fuente": PAGINA}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return _LISTADO

NUM = re.compile(r"\d{1,3}[.,]\d{2}")  # 2.37 / 2,37 ; separa '1.743.20' -> 1.74, 3.20


def a_float(s: str) -> float:
    return float(s.replace(",", "."))


# --------------------------------------------------------------------------- #
# 1. Descarga
# --------------------------------------------------------------------------- #
def urls_candidatas(d: date) -> list[str]:
    """El BCB no es consistente con el nombre: a veces '_' y a veces espacios."""
    dd, mm, aa = f"{d.day:02d}", f"{d.month:02d}", str(d.year)
    return [
        f"{BASE}TD_{dd}_{mm}_{aa}.pdf",
        f"{BASE}TD_{dd}%20{mm}%20{aa}.pdf",
        f"{BASE}TD%20{dd}_{mm}_{aa}.pdf",
        f"{BASE}TD_{dd}-{mm}-{aa}.pdf",
    ]


def descargar_pdf(d: date) -> Path | None:
    destino = DATA / "pdf" / f"TD_{d.isoformat()}.pdf"
    if destino.exists():
        return destino
    candidatas = listado().get(d, []) + [u for u in urls_candidatas(d) if u not in listado().get(d, [])]
    for url in candidatas:
        r = None
        for k in range(3):                      # reintentos si el BCB tarda o se cae
            try:
                r = requests.get(url, headers=HEADERS, timeout=30)
                if r.status_code < 500:
                    break
            except (requests.ConnectionError, requests.Timeout) as e:
                print(f"  error de red con {url} (intento {k + 1}): {e}")
            if k < 2:
                time.sleep(5 if k == 0 else 15)
        if r is None:
            continue
        if r.status_code == 200 and r.content[:4] == b"%PDF":
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(r.content)
            return destino
    return None  # fin de semana, feriado o aún no publicado


# --------------------------------------------------------------------------- #
# 2. Extracción
# --------------------------------------------------------------------------- #
VAL = re.compile(r"^(-?\d+[.,]\d{2}|-)$")


def cuadro_tre_interbancario(page) -> dict:
    """
    Abajo de las tasas activas hay dos cuadros lado a lado:
      izquierda : Tasas de interés de referencia (TRe)  -> MN | MVDOL | UFV | ME
      derecha   : Tasas interbancarias, promedio pond.  -> MN | ME
    Se ubican por coordenadas: cada valor se asigna al encabezado más cercano en x
    dentro de su cuadro (el texto plano los mezcla y a veces pega las cifras).
    """
    words = page.extract_words()
    ancla = next((w for w in words if w["text"].lower().startswith("interbancaria")), None)
    if ancla is None:
        return {}
    x_div = ancla["x0"] - 30                        # frontera entre ambos cuadros
    enc = [w for w in words if w["text"] in ("MN", "MVDOL", "UFV", "ME")
           and 0 < w["top"] - ancla["top"] <= 20]
    if not enc:
        return {}
    y_enc = max(w["top"] for w in enc)
    izq = [w for w in enc if w["x1"] < x_div]
    der = [w for w in enc if w["x0"] >= x_div]
    vals = [w for w in words if 2 < w["top"] - y_enc <= 14 and VAL.match(w["text"])]
    out = {}
    for grupo, pref in ((izq, "tre"), (der, "interbancaria")):
        if not grupo:
            continue
        for v in vals:
            xc = (v["x0"] + v["x1"]) / 2
            if (pref == "tre") != (xc < x_div):
                continue
            col = min(grupo, key=lambda h: abs((h["x0"] + h["x1"]) / 2 - xc))
            clave = f"{pref}_{col['text'].lower()}"
            if clave not in out:
                out[clave] = None if v["text"] == "-" else a_float(v["text"])
    return out


def extraer(pdf_path: Path, d: date) -> dict:
    fila: dict = {"fecha": d.isoformat()}
    with pdfplumber.open(pdf_path) as pdf:
        textos = [p.extract_text() or "" for p in pdf.pages]
        for p in pdf.pages:
            c = cuadro_tre_interbancario(p)
            if c:
                fila.update(c)
                break
    texto = "\n".join(textos)

    txt_path = DATA / "txt" / f"TD_{d.isoformat()}.txt"
    txt_path.parent.mkdir(parents=True, exist_ok=True)
    txt_path.write_text(texto, encoding="utf-8")
    t = re.sub(r"(\d) ([.,]\d)", r"\1\2", texto)       # '6 .10' -> '6.10'

    m = re.search(r"referencia.{0,120}?(\d{1,2}/\d{1,2}/\d{4})\s+al\s+(\d{1,2}/\d{1,2}/\d{4})", t, re.S)
    if m:
        fila["tre_vigencia"] = f"{m.group(1)} a {m.group(2)}"

    # Valores de venta directa del BCB: empareja 'Plazo (en días)' con 'Tasa (%)'
    mp = re.search(r"Plazo \(en d[ií]as\)\s+([\d.\s]+)", t)
    mt = re.search(r"Tasa\s*\(%\)\s+([\d.,\s]+)", t)
    if mp and mt:
        plazos = [int(x.replace(".", "")) for x in mp.group(1).split()]
        tasas = [a_float(x) for x in NUM.findall(mt.group(1))]
        for i, (pl, ta) in enumerate(zip(plazos, tasas), 1):
            fila[f"venta_directa_{i:02d}_{pl}d"] = ta
    return fila


# --------------------------------------------------------------------------- #
# 3. Guardado
# --------------------------------------------------------------------------- #
def guardar(fila: dict) -> None:
    nuevo = pd.DataFrame([fila])
    if CSV.exists():
        df = pd.read_csv(CSV)
        df = df[df["fecha"] != fila["fecha"]]  # evita duplicados si se re-ejecuta
        df = pd.concat([df, nuevo], ignore_index=True)
    else:
        df = nuevo
    df.sort_values("fecha").to_csv(CSV, index=False)


def procesar(d: date) -> bool:
    if d.weekday() >= 5:
        return False
    pdf = descargar_pdf(d)
    if pdf is None:
        print(f"{d}: sin publicación (feriado o aún no disponible)")
        return False
    fila = extraer(pdf, d)
    guardar(fila)
    print(f"{d}: OK  {fila}")
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description="Registro diario de tasas del BCB")
    ap.add_argument("--fecha", help="AAAA-MM-DD (por defecto, hoy)")
    ap.add_argument("--desde", help="AAAA-MM-DD: rellena desde esa fecha hasta hoy")
    ap.add_argument("--reprocesar", action="store_true",
                    help="vuelve a leer los PDF ya descargados y reconstruye tasas_bcb.csv")
    a = ap.parse_args()

    DATA.mkdir(exist_ok=True)
    if a.reprocesar:
        CSV.unlink(missing_ok=True)
        filas = []
        for pdf in sorted((DATA / "pdf").glob("TD_*.pdf")):
            try:
                filas.append(extraer(pdf, date.fromisoformat(pdf.stem[3:])))
            except Exception as e:  # noqa: BLE001
                print(f"{pdf.name}: no se pudo leer ({e})")
        pd.DataFrame(filas).sort_values("fecha").to_csv(CSV, index=False)
        print(f"{len(filas)} días reprocesados -> {CSV}")
        return
    if a.desde:
        d = datetime.strptime(a.desde, "%Y-%m-%d").date()
        while d <= date.today():
            procesar(d)
            time.sleep(1)  # cortesía con el servidor del BCB
            d += timedelta(days=1)
    elif a.fecha:
        procesar(datetime.strptime(a.fecha, "%Y-%m-%d").date())
    else:
        # Uso diario: los días hábiles de las últimas 8 semanas que aún no están en el CSV
        # (el BCB sube estos PDF con varios días de retraso y a veces con otro nombre).
        hechas = set(pd.read_csv(CSV)["fecha"]) if CSV.exists() else set()
        publicados = listado()
        for k in range(56, -1, -1):
            d = date.today() - timedelta(days=k)
            if d.weekday() < 5 and d.isoformat() not in hechas:
                # Fuera de la página solo se adivina el nombre para los últimos 7 días
                if d in publicados or k <= 7:
                    procesar(d)
                    time.sleep(1)  # cortesía con el servidor del BCB


if __name__ == "__main__":
    main()
