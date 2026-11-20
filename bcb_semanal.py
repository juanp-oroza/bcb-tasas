"""
bcb_semanal.py — Descarga el reporte "Moneda y Mercado Semanal" del BCB (2005 - hoy).

Fuente: https://www.bcb.gob.bo/?q=moneda-mercado-semanal  (~113 páginas de 10 reportes)

Guarda cada PDF en data/pdf/semanal/ y su texto en data/txt/semanal/. Usa el mismo
registro de descargas que bcb_oma.py, así que nunca baja dos veces el mismo archivo.

Uso:
    python bcb_semanal.py              # solo la primera página (reportes nuevos)
    python bcb_semanal.py --historico  # recorre todas las páginas (2005 - hoy)

Requisitos: los mismos de bcb_oma.py (requests, pdfplumber, pandas).
"""

from __future__ import annotations

import argparse
import time

import pandas as pd
import requests

import bcb_oma as b

RUTA = "?q=moneda-mercado-semanal"
INDICE = b.DATA / "semanal_indice.csv"     # fecha de publicación de cada archivo


def main() -> None:
    ap = argparse.ArgumentParser(description="Reporte Moneda y Mercado Semanal del BCB")
    ap.add_argument("--historico", action="store_true", help="recorre todas las páginas")
    a = ap.parse_args()
    b.DATA.mkdir(exist_ok=True)

    hechos = set(b.registro()["url"])
    indice = []
    pagina = 0
    while True:
        url_pag = b.SITE + RUTA + (f"&page={pagina}" if pagina else "")
        try:
            pdfs = b.enlaces_pdf(b.get(url_pag).text)
        except requests.RequestException as e:
            print(f"página {pagina}: no se pudo leer ({e})")
            break
        if not pdfs:
            break
        nuevos = [(u, f) for u, f in pdfs if u not in hechos]
        print(f"página {pagina}: {len(pdfs)} reportes, {len(nuevos)} nuevos")
        for url, f in pdfs:
            indice.append({"archivo": b.nombre_local(url), "fecha_publicacion": f.isoformat() if f else "",
                           "url": url})
        for url, f in nuevos:
            try:
                b.bajar_y_leer(url, "semanal")
            except Exception as e:  # noqa: BLE001
                print(f"  error con {url}: {e}")
                continue
            b.marcar(url, "semanal")
            hechos.add(url)
            print(f"  {b.nombre_local(url)} ({f})")
            time.sleep(1)
        if not a.historico:
            break
        pagina += 1
        time.sleep(1)

    b.anexar(INDICE, indice, ["archivo"], ["fecha_publicacion"])
    print(f"Índice de reportes semanales -> {INDICE}")


if __name__ == "__main__":
    main()
