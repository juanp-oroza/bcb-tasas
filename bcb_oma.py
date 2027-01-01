"""
bcb_oma.py — Registro de Operaciones de Mercado Abierto y subastas del BCB.

Fuentes (páginas HTML que enlazan PDF):
  * Moneda y Mercado diario ......  ?q=moneda-mercado-diario   (filtro por fecha)
  * Letras del BCB / rescatables ..  ?q=content/resultado-de-subastas-letras-del-bcb-12
  * Bonos del BCB / rescatables ...  ?q=content/resultado-de-subastas-bonos-del-bcb-11
  * Letras del Tesoro (TGN) .......  ?q=resultado-subastas-letras-tesoro
  * Bonos del Tesoro (TGN) ........  ?q=resultado-subastas-bonos-tesoro

Salidas en data/:
  oma_diario.csv          una fila por reporte: TC oficial, UFV, reportos BCB (vigente,
                          oferta, tasas subasta/mesa, valoración), créditos Fondo RAL,
                          reporto BBV, Letras del Tesoro EE.UU./Chile/México, Prime,
                          Fed Funds, tipos de cambio de la región
  interbancario.csv       operaciones interbancarias por día y moneda (MN, ME, UFV, MVDOL)
  reportos_bcb.csv        cada operación de reporto vigente con el BCB
  oferta_subastas.csv     oferta semanal de valores en subasta (plazo, cantidad, TRN)
  macro_diario.csv        (2010-2016) emisión, RIN, depósitos y excedente de encaje diario
  subastas.csv            resultado por serie: plazo, ofertado, demandado, adjudicado,
                          TRE / TD / TEA promedio ponderadas, estado
  pdf/, txt/              originales y texto extraído (respaldo)
  registro_descargas.csv  URLs ya procesadas

Uso:
    python bcb_oma.py                     # hoy: reporte diario + subastas nuevas
    python bcb_oma.py --fecha 2026-11-18  # reporte diario de un día concreto
    python bcb_oma.py --desde 2026-10-01  # rellena el reporte diario desde esa fecha
    python bcb_oma.py --solo-subastas --historico   # baja TODO el histórico de subastas
    python bcb_oma.py --desde 2010-01-04 --sin-subastas  # histórico del reporte diario
    python bcb_oma.py --reprocesar        # vuelve a leer los TXT ya descargados y
                                          # reconstruye todos los CSV (sin internet)

Requisitos:  pip install requests pdfplumber pandas
"""

from __future__ import annotations

import argparse
import html
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urljoin

import pandas as pd
import pdfplumber
import requests

SITE = "https://www.bcb.gob.bo/"
DATA = Path(__file__).parent / "data"
REGISTRO = DATA / "registro_descargas.csv"
HEADERS = {"User-Agent": "Mozilla/5.0 (registro academico de tasas BCB)"}

PAGINAS_SUBASTAS = {
    "letras_bcb": "?q=content/resultado-de-subastas-letras-del-bcb-12",
    "bonos_bcb": "?q=content/resultado-de-subastas-bonos-del-bcb-11",
    "letras_tgn": "?q=resultado-subastas-letras-tesoro",
    "bonos_tgn": "?q=resultado-subastas-bonos-tesoro",
}
MESES = {m: i for i, m in enumerate(
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(), 1)}
MES_ABR = {m[:3]: i for m, i in MESES.items()}


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #
def get(url: str, intentos: int = 3) -> requests.Response:
    """GET con reintentos: si el BCB tarda, corta la conexión o responde 5xx, espera y
    vuelve a intentar (5 s, 15 s). Un 404 u otro error 4xx no se reintenta."""
    for k in range(intentos):
        try:
            r = requests.get(url, headers=HEADERS, timeout=40)
            if r.status_code < 500:
                r.raise_for_status()
                return r
            error: Exception = requests.HTTPError(f"{r.status_code} en {url}", response=r)
        except (requests.ConnectionError, requests.Timeout) as e:
            error = e
        if k < intentos - 1:
            time.sleep(5 if k == 0 else 15)
    raise error


def n(s: str | None) -> float | None:
    """Número en formato boliviano: '112.620'->112620 ; '7,48%'->7.48 ; '-'->None."""
    if s is None:
        return None
    s = s.strip().replace("%", "")
    if s in ("", "-"):
        return None
    if "," in s:
        return float(s.replace(".", "").replace(",", "."))
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        return float(s.replace(".", ""))
    return float(s)


def limpiar(texto: str) -> str:
    """Corrige artefactos de extracción como '4 ,48' o '2 .992.612'."""
    return re.sub(r"(\d) ([.,]\d)", r"\1\2", texto)


def nombre_local(url: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", unquote(url.rsplit("/", 1)[-1]))


def registro() -> pd.DataFrame:
    return pd.read_csv(REGISTRO) if REGISTRO.exists() else pd.DataFrame(columns=["url", "tipo", "procesado"])


def marcar(url: str, tipo: str) -> None:
    fila = pd.DataFrame([{"url": url, "tipo": tipo, "procesado": datetime.now().isoformat(timespec="seconds")}])
    fila.to_csv(REGISTRO, mode="a", header=not REGISTRO.exists(), index=False)


def anexar(csv: Path, filas: list[dict], clave: list[str], orden: list[str] | None = None) -> None:
    if not filas:
        return
    nuevo = pd.DataFrame(filas)
    if csv.exists():
        nuevo = pd.concat([pd.read_csv(csv), nuevo], ignore_index=True)
    nuevo = nuevo.drop_duplicates(subset=clave, keep="last")
    if orden:
        nuevo = nuevo.sort_values(orden)
    nuevo.to_csv(csv, index=False)


def bajar_y_leer(url: str, sub: str) -> str:
    pdf = DATA / "pdf" / sub / nombre_local(url)
    if not pdf.exists():
        r = get(url)
        if r.content[:4] != b"%PDF":
            raise ValueError(f"No es un PDF: {url}")
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(r.content)
    with pdfplumber.open(pdf) as doc:
        texto = "\n".join(p.extract_text() or "" for p in doc.pages)
    txt = DATA / "txt" / sub / f"{pdf.stem}.txt"
    txt.parent.mkdir(parents=True, exist_ok=True)
    txt.write_text(texto, encoding="utf-8")
    return texto


def enlaces_pdf(html_txt: str, ext: str = "pdf") -> list[tuple[str, date | None]]:
    """(url, fecha) de los archivos listados en el contenido de una página del BCB, con la
    fecha 'DD Mes, AAAA' que aparece justo antes de cada enlace. Solo mira el bloque de
    resultados (view-content): según el año, el BCB guardó los PDF en /webdocs/002_omas/,
    /webdocs/ u otras carpetas, y el menú del sitio también tiene PDF que no interesan."""
    i = html_txt.find('class="view-content"')
    if i >= 0:
        fin = [k for k in (html_txt.find('class="item-list"', i), html_txt.find("<footer", i)) if k > 0]
        zona = html_txt[i: min(fin) if fin else len(html_txt)]
        patron = rf'href="([^"]+\.{ext})"'
    else:                                   # página sin bloque de resultados: criterio antiguo
        zona = html_txt
        patron = rf'href="([^"]*002_omas/[^"]+\.{ext})"'
    out = []
    for m in re.finditer(patron, zona, re.I):
        url = urljoin(SITE, html.unescape(m.group(1)))
        previo = re.sub(r"<[^>]+>", " ", zona[max(0, m.start() - 1500): m.start()])
        f = None
        for d, mes, a in re.findall(r"(\d{1,2})\s+([A-Za-zéÉ]+),?\s+(\d{4})", previo)[-1:]:
            if mes.lower() in MESES:
                f = date(int(a), MESES[mes.lower()], int(d))
        out.append((url, f))
    return out


# --------------------------------------------------------------------------- #
# 1. Reporte diario "Operaciones de Mercado Abierto y Monetario" (2010 - hoy)
# --------------------------------------------------------------------------- #
# El formato cambió varias veces: hasta ~2011 usa punto decimal y coma de miles
# (3,000,000.00 / 3.00%), después coma decimal (1.200.000 / 4,50%). Hasta 2014 el
# interbancario se separa por plazo (hasta 30 días / mayor a 30 días / UFV) y trae
# indicadores macro (emisión, RIN, depósitos, encaje); desde 2016 hay un solo cuadro
# del sistema bancario y desde 2026 se agregan UFV y MVDOL.
NUMTOK = r"-?\d[\d.,]*"
PAISES = ("Argentina|Brasil|Chile|Perú|Peru|México|Mexico|Japón|Japon|Reino Unido|Unión Europea|"
          "Union Europea|Uruguay|Paraguay|Colombia|China")
MES_ABR.update({"set": 9})


def estilo_us(t: str) -> bool:
    """True si el documento usa punto decimal (3.00%) en vez de coma (3,00%)."""
    return len(re.findall(r"\d\.\d{2}%", t)) > len(re.findall(r"\d,\d{2}%", t))


def num(tok: str | None, us: bool) -> float | None:
    if tok is None:
        return None
    s = tok.strip().rstrip("%").strip()
    if s in ("", "-", "n.d.", "n.d", "nd"):
        return None
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+,\d{2}", s):       # errata del BCB: 39,541,98
        s = s[: s.rfind(",")].replace(",", "") + "." + s[s.rfind(",") + 1:]
    try:
        if "," in s and "." in s:                     # el último separador es el decimal
            return float(s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", "."))
        if "," in s:
            if us and re.fullmatch(r"-?\d{1,3}(,\d{3})+", s):
                return float(s.replace(",", ""))
            return float(s.replace(",", "."))
        if "." in s:
            if not us and re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
                return float(s.replace(".", ""))
            return float(s)
        return float(s)
    except ValueError:
        return None


def fecha_txt(s: str) -> date | None:
    """'18/11/2026', '4-Ene-2010', '18-feb-2014'."""
    if (m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", s)):       # 24/03/22 o 24/03/2022
        a = int(m.group(3))
        try:
            return date(a + 2000 if a < 100 else a, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    if (m := re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{2,4})", s)) and m.group(2).lower() in MES_ABR:
        a = int(m.group(3))
        return date(a + 2000 if a < 100 else a, MES_ABR[m.group(2).lower()], int(m.group(1)))
    return None


def fecha_corta(dd: str, mes: str, ref: date) -> date | None:
    """'24-Dic' sin año: el año se toma de la fecha del reporte, eligiendo entre el año
    anterior, el mismo y el siguiente el que deja la fecha más cerca del reporte. Así
    '24-Dic' en un reporte del 04-01-2027 es 2026, y '04-Ene' en uno del 29-12-2026 es 2027."""
    if mes.lower() not in MES_ABR:
        return None
    candidatas = []
    for a in (ref.year - 1, ref.year, ref.year + 1):
        try:
            candidatas.append(date(a, MES_ABR[mes.lower()], int(dd)))
        except ValueError:
            pass
    return min(candidatas, key=lambda f: abs((f - ref).days)) if candidatas else None


def parsear_oma(texto: str) -> dict[str, list[dict]]:
    t = limpiar(texto)
    us = estilo_us(t)
    lineas = [l.strip() for l in t.splitlines() if l.strip()]
    P = rf"({NUMTOK})%"
    fila: dict = {}

    # --- Fecha del reporte, tipo de cambio y UFV ----------------------------------
    f_rep = None
    for l in lineas[:15]:
        tok = l.split()
        if not tok or not (f := fecha_txt(tok[0])):
            continue
        nums = [x for x in tok[1:] if re.fullmatch(NUMTOK, x)]
        if len(nums) >= 2 and re.search(r"[.,]\d{5}$", nums[-1]):
            f_rep = f
            fila["ufv"] = num(nums[-1], us)
            if len(nums) == 2:
                fila["tc_oficial"] = num(nums[0], us)
            else:
                fila["tc_compra"], fila["tc_venta"] = num(nums[0], us), num(nums[1], us)
                if len(nums) >= 5:
                    fila["bolsin_demanda_usd"], fila["bolsin_venta_usd"] = num(nums[2], us), num(nums[3], us)
            break
    if f_rep is None:
        return {}
    fila = {"fecha": f_rep.isoformat(), **fila}
    if (m := re.search(r"[I1]nformación del (\S+) al (\S+)", t)):
        fila["periodo_info"] = f"{m.group(1)} a {m.group(2)}"
        # Errata del BCB en el mes del encabezado (p. ej. '25/01/2026' en el reporte del
        # 25/11/2026): si la fecha queda a más de 10 días del periodo informado, se toma
        # el mes y el año del periodo y se conserva el día.
        try:
            fin = datetime.strptime(m.group(2).replace("/", "-"), "%d-%m-%Y").date()
            if abs((f_rep - fin).days) > 10:
                f_rep = f_rep.replace(year=fin.year, month=fin.month)
                fila["fecha"] = f_rep.isoformat()
                fila["fecha_corregida"] = True
        except ValueError:
            pass
    for l in lineas[:6]:
        if l.startswith("Información") or l.startswith("OPERACIONES"):
            break
        if len(l) > 40 and not re.match(r"(Gerencia|Subgerencia|Departamento|Fecha|TIPO|M&M|Al:|\d)", l):
            fila["nota"] = l

    # --- Reportos con el BCB (operaciones regulares vigentes) ------------------------
    reportos = []
    for m in re.finditer(rf"^(MN|ME|UFV|MVDOL)\s+(\d{{2}}/\d{{2}}/\d{{4}})\s+({NUMTOK})\s+({NUMTOK})\s+(\d+)\s+(\d{{2}}/\d{{2}}/\d{{4}})$",
                         t, re.M):
        reportos.append(dict(fecha_reporte=fila["fecha"], moneda=m.group(1),
                             fecha_operacion=fecha_txt(m.group(2)).isoformat(),
                             tasa_premio_pct=num(m.group(3), us), monto=num(m.group(4), us),
                             plazo_dias=int(m.group(5)), vencimiento=fecha_txt(m.group(6)).isoformat()))
    if (m := re.search(rf"Total Vigente(?: Bs\.)?\s+({NUMTOK})", t)):
        fila["reportos_vigente_bs"] = num(m.group(1), us)
    mn = [r for r in reportos if r["moneda"] == "MN" and r["monto"]]
    if mn:
        tot = sum(r["monto"] for r in mn)
        fila["reportos_tasa_prom_pond_pct"] = round(sum(r["tasa_premio_pct"] * r["monto"] for r in mn) / tot, 4)
        ult = max(r["fecha_operacion"] for r in mn)
        fila["reportos_ult_fecha"] = ult
        fila["reportos_ult_tasa_pct"] = max(r["tasa_premio_pct"] for r in mn if r["fecha_operacion"] == ult)
    # 2024-2025: el saldo vigente se resume en una línea 'MN 02/08/2024 5,50% 188.233.768,44 30'
    if (m := re.search(rf"^MN\s+\d{{2}}/\d{{2}}/\d{{4}}\s+({NUMTOK})%\s+({NUMTOK})\s+(\d+)$", t, re.M)):
        fila.setdefault("reportos_tasa_prom_pond_pct", num(m.group(1), us))
        fila.setdefault("reportos_vigente_bs", num(m.group(2), us))
        fila["reportos_plazo_prom_dias"] = int(m.group(3))
    if (m := re.search(rf"Reportos Excepcionales.*?Total Vigente\s+({NUMTOK})", t, re.S)):
        fila["reportos_excepcionales_vigente_bs"] = num(m.group(1), us)

    # --- Oferta diaria de reportos y Fondo RAL ----------------------------------------
    for m in re.finditer(rf"^(MN|ME)\s+({NUMTOK})\s+{P}\s+{P}\s+{P}\s+{P}\s+(\d+)\s+{P}", t, re.M):
        k = m.group(1).lower()
        if f"reporto_{k}_tasa_subasta_pct" in fila:
            continue
        fila.update({f"reporto_{k}_oferta_diaria": num(m.group(2), us),
                     f"reporto_{k}_tasa_subasta_pct": num(m.group(3), us),
                     f"reporto_{k}_tea_subasta_pct": num(m.group(4), us),
                     f"reporto_{k}_tasa_mesa_pct": num(m.group(5), us),
                     f"reporto_{k}_tea_mesa_pct": num(m.group(6), us),
                     f"reporto_{k}_plazo_max_dias": int(m.group(7)),
                     f"reporto_{k}_tasa_valoracion_pct": num(m.group(8), us)})
    for m in re.finditer(rf"^(1er|2do|3er)\s+{P}\s+{P}\s+{P}\s+{P}", t, re.M):
        k = m.group(1)
        fila.update({f"ral_{k}_mn_pct": num(m.group(2), us), f"ral_{k}_mn_tea_pct": num(m.group(3), us),
                     f"ral_{k}_me_pct": num(m.group(4), us), f"ral_{k}_me_tea_pct": num(m.group(5), us)})

    # --- Oferta semanal de valores en subasta ----------------------------------------
    oferta = []
    for m in re.finditer(rf"^([A-Z]{{2}})-([A-Z]{{2,5}})\s+(?:({NUMTOK})%\s+)?(BCB|TGN)\s+(\d{{1,2}}:\d{{2}})\s+"
                         rf"(?:(\S+)\s+)?(MN-UFV(?: \(\*\))?|MN|ME|UFV|MVDOL)\s+({NUMTOK})\s+([A-Za-z]+)\s+({NUMTOK})",
                         t, re.M):
        oferta.append(dict(fecha_reporte=fila["fecha"], valor=f"{m.group(1)}-{m.group(2)}", emisor=m.group(4),
                           trn_pct=num(m.group(3), us), cierre=m.group(5),
                           rescate_dias=num(m.group(6), us) if m.group(6) else None,
                           moneda=m.group(7).replace(" (*)", ""),
                           plazo_dias=num(m.group(8), us), modalidad=m.group(9), cantidad=num(m.group(10), us)))

    # --- Interbancario y (hasta 2014) indicadores macro / encaje ---------------------
    inter, macro = [], {}
    seg, pares, en_macro, en_encaje = None, ("MN", "ME"), False, False
    for l in lineas:
        u = l.upper()
        if "INTERBANCARIAS" in u:
            seg = ("mayor_30d" if "MAYOR A 30" in u else "hasta_30d" if "HASTA 30" in u else
                   "ufv_otras" if "UFV" in u and "OTRAS" in u else "ufv" if "UFV" in u else "sistema")
            pares, en_macro, en_encaje = ("UFV",) if seg.startswith("ufv") else ("MN", "ME"), False, False
            continue
        if re.match(r"^iii\)", l) and "UFV" in u:
            pares = ("UFV", "MVDOL")
            continue
        if "INDICADORES MACRO" in u:
            seg, en_macro, en_encaje = None, True, False
            continue
        if u.startswith("ENCAJE"):
            en_macro, en_encaje = False, True
            continue
        if re.match(r"^(III|IV|V)\b", l) and "INDICADORES" not in u:
            seg, en_macro, en_encaje = None, False, False
        m = re.match(r"^(\d{1,2})-([A-Za-z]{3})(?:-(\d{2,4}))?\s+(.+)$", l)
        if not m:
            continue
        f_op = (fecha_txt(f"{m.group(1)}-{m.group(2)}-{m.group(3)}") if m.group(3)
                else fecha_corta(m.group(1), m.group(2), f_rep))
        if f_op is None or not (f_rep - timedelta(days=45) <= f_op <= f_rep):
            continue                                  # descarta fechas con errata del BCB
        tok = [x for x in m.group(4).split() if x not in ("(p)", "p)")]
        if seg and len(tok) == 5 * len(pares):
            for j, mon in enumerate(pares):
                mi, mx, pr, pl, mo = tok[5 * j: 5 * j + 5]
                inter.append(dict(fecha_operacion=f_op.isoformat(), moneda=mon, segmento=seg,
                                  min_pct=num(mi, us), max_pct=num(mx, us), prom_pond_pct=num(pr, us),
                                  plazo_prom_dias=num(pl, us), monto_miles=num(mo, us),
                                  fecha_reporte=fila["fecha"]))
        elif en_macro and len(tok) >= 2:
            r = macro.setdefault(f_op.isoformat(), {"fecha": f_op.isoformat()})
            for col, v in zip(["emision_bs_mill", "rin_usd_mill", "dep_banc_usd_mill", "dep_nobanc_usd_mill"], tok):
                if num(v, us) is not None:
                    r[col] = num(v, us)
        elif en_encaje and len(tok) == 12:
            r = macro.setdefault(f_op.isoformat(), {"fecha": f_op.isoformat()})
            cols = [f"encaje_{a}_{b}_{c}" for a in ("diario", "prom") for b in ("efectivo", "titulos")
                    for c in ("mn", "me", "mufv")]
            r.update({c: num(v, us) for c, v in zip(cols, tok)})

    # --- Reporto en la BBV --------------------------------------------------------------
    for m in re.finditer(rf"^(MN|ME|MU|MV|MY)\s+{P}\s+{P}\s+{P}\s+{P}\s*$", t, re.M):
        k = m.group(1).lower()
        fila.update({f"bbv_{k}_prom_cvt_pct": num(m.group(2), us), f"bbv_{k}_reporto_pct": num(m.group(3), us),
                     f"bbv_{k}_min_pct": num(m.group(4), us), f"bbv_{k}_max_pct": num(m.group(5), us)})
    # Total del cuadro de la BBV (en dólares). Se busca DESPUÉS del título de la sección:
    # antes hay otra línea 'Total' (vencimientos de reportos con el BCB, en bolivianos).
    # pdfplumber a veces separa el primer dígito: 'Total 4 5.245.057' = 45.245.057.
    i_bbv = t.find("BOLSA BOLIVIANA DE VALORES")
    if i_bbv >= 0 and (m := re.search(r"^Total\s+((?:[\d.,]+\s+)*[\d.,]*\d)(?=\s|$)",
                                         t[i_bbv:], re.M)):
        partes = []
        for p in m.group(1).split():
            if not re.fullmatch(r"[\d.,]+", p) or (partes and re.search(r",\d+$", partes[-1])):
                break                                 # termina en el primer valor completo
            partes.append(p)
        fila["bbv_reporto_total_usd"] = num("".join(partes), us)

    # --- Mercado internacional ------------------------------------------------------------
    # Esta sección no siempre sigue el separador decimal del resto del reporte: según el
    # año trae '607.790' o '607,790' (607,79 pesos chilenos), '2,286' o '2.286' (% Libor).
    # Aquí un número con un solo separador, punto o coma, siempre se lee como decimal; con
    # los dos ('1.552,25'), el último es el decimal. Ningún valor de la sección llega a miles
    # sin decimales, así que no hay ambigüedad.
    def ni(tok: str | None) -> float | None:
        if tok is None:
            return None
        s0 = tok.strip().rstrip("%").strip()
        if s0 in ("", "-", "n.d.", "n.d", "nd"):
            return None
        try:
            if "," in s0 and "." in s0:
                return num(s0, us)
            if s0.count(",") == 1:
                return float(s0.replace(",", "."))
            if s0.count(".") == 1:
                return float(s0)
        except ValueError:
            return None
        return num(s0, us)

    sec = t.split("MERCADO INTERNACIONAL", 1)[1] if "MERCADO INTERNACIONAL" in t else ""
    pareado = bool(re.search(r"Var\.", sec[:1500]))      # desde ~2025: valor y variación diaria
    for l in sec.splitlines():
        m = re.match(r"^(4|9|13|26|36|52|104)\s+(.+)$", l.strip())
        if not m:
            continue
        tok = []
        for x in m.group(2).split():
            if re.fullmatch(r"\(([a-z]|\*+)\)", x):     # llamada a nota al pie: '(n)', '(*)'
                continue
            if re.match(r"[A-Za-zÁÉÍÓÚ]", x) and x not in ("n.d.", "n.d"):
                break                                    # empieza el cuadro de tipos de cambio
            tok.append(x)
        plazo = m.group(1)
        if pareado:
            # Cada país ocupa 'valor variación' ('4,15 0,03', '5,32 -(0,03%)'); si falta el
            # dato hay uno o dos '-'. Se lee de izquierda a derecha: un segundo '-' se toma
            # como parte de la misma celda solo si sobran fichas para las columnas restantes.
            cols = ["eeuu", "chile", "mexico", "libor"]
            p_ = 0
            for k, c in enumerate(cols):
                if p_ >= len(tok):
                    break
                quedan = len(cols) - k - 1              # columnas a la derecha de esta
                if tok[p_] == "-":
                    p_ += 1
                    if p_ < len(tok) and tok[p_] == "-" and len(tok) - (p_ + 1) >= quedan:
                        p_ += 1
                    continue
                v = ni(tok[p_]); p_ += 1
                if v is not None:
                    fila[f"letras_{c}_{plazo}s"] = v
                if (p_ < len(tok) and tok[p_] != "-" and re.search(r"\d", tok[p_])
                        and len(tok) - (p_ + 1) >= quedan):
                    p_ += 1                              # variación diaria
        else:                                            # hasta ~2024: EEUU, Arg, Chile, Méx, Libor
            pares = list(zip(["eeuu", "argentina", "chile", "mexico", "libor"], tok))
            if 3 <= len(tok) < 5:
                # El BCB a veces omite el guion de la columna vacía de Chile (2010-2012):
                # '26 0.13 - 3.82 0.749'. Primero = EEUU, último = Libor; entre medio,
                # Argentina y México (con un solo valor: Argentina si >9 %, si no México).
                medio = tok[1:-1]
                pares = [("eeuu", tok[0]), ("libor", tok[-1])]
                if len(medio) == 2:
                    pares += [("argentina", medio[0]), ("mexico", medio[1])]
                else:
                    v1 = ni(medio[0])
                    pares.append(("argentina" if v1 is not None and v1 > 9 else "mexico", medio[0]))
            for c, x in pares:
                v = ni(x)
                if v is not None:
                    fila[f"letras_{c}_{plazo}s"] = v
    # Errores del propio PDF: tasa argentina impresa en la columna de Chile (ago-2017, >15 %)
    # y Argentina o Chile en 0,00 (2014).
    for plazo in ("4", "9", "13", "26", "36", "52", "104"):
        ch, ar = f"letras_chile_{plazo}s", f"letras_argentina_{plazo}s"
        if fila.get(ch) is not None and fila[ch] > 15 and fila.get(ar) is None:
            fila[ar] = fila.pop(ch)
        for c in (ar, ch):
            if fila.get(c) == 0:
                fila.pop(c)
    for etq, col in (("Prime Rate", "prime_rate"), ("Fed Funds", "fed_funds")):
        if (m := re.search(rf"{etq}\s+({NUMTOK})", sec)):
            fila[col] = ni(m.group(1))
    for m in re.finditer(rf"({PAISES})\s+({NUMTOK})", sec):
        pais = re.sub(r"\W+", "_", m.group(1).lower()).translate(str.maketrans("áéíóú", "aeiou"))
        fila.setdefault(f"tc_{pais}", ni(m.group(2)))

    return {"oma": [fila], "inter": inter, "reportos": reportos, "oferta": oferta,
            "macro": list(macro.values())}


def limpiar_erratas_fecha(csv: Path) -> None:
    """Quita filas con la fecha mal escrita en el encabezado del BCB (p. ej. 25/01/2026 en
    el reporte del 25/11/2026) que hayan quedado de versiones anteriores del script o de una
    fusión de git: si la fecha está a más de 10 días del periodo informado, la fila se elimina
    (la versión corregida de ese día ya está en la tabla)."""
    if not csv.exists():
        return
    df = pd.read_csv(csv, low_memory=False)
    if "periodo_info" not in df:
        return
    fin = pd.to_datetime(df["periodo_info"].astype(str).str.split(" a ").str[1],
                         format="%d-%m-%Y", errors="coerce")
    lejos = (pd.to_datetime(df["fecha"]) - fin).abs().dt.days > 10
    if lejos.any():
        print(f"OMA   se quitan {int(lejos.sum())} filas con fecha errada: "
              f"{', '.join(df.loc[lejos, 'fecha'])}")
        df.loc[~lejos].to_csv(csv, index=False)


def guardar_oma(res: dict[str, list[dict]]) -> None:
    anexar(DATA / "oma_diario.csv", res.get("oma", []), ["fecha"], ["fecha"])
    limpiar_erratas_fecha(DATA / "oma_diario.csv")
    anexar(DATA / "interbancario.csv", res.get("inter", []), ["fecha_operacion", "moneda", "segmento"],
           ["fecha_operacion", "segmento", "moneda"])
    anexar(DATA / "reportos_bcb.csv", res.get("reportos", []),
           ["moneda", "fecha_operacion", "tasa_premio_pct", "monto", "vencimiento"], ["fecha_operacion"])
    anexar(DATA / "oferta_subastas.csv", res.get("oferta", []), ["fecha_reporte", "valor", "emisor", "plazo_dias"],
           ["fecha_reporte", "valor", "plazo_dias"])
    anexar(DATA / "macro_diario.csv", res.get("macro", []), ["fecha"], ["fecha"])


FECHAS_OMA = DATA / "oma_fechas_revisadas.txt"   # días ya consultados (para retomar)


def fechas_revisadas() -> set[str]:
    return set(FECHAS_OMA.read_text().split()) if FECHAS_OMA.exists() else set()


def oma_diario(d: date) -> None:
    url_busqueda = f"{SITE}?q=moneda-mercado-diario&field_fecha_omas_value[value][date]={d:%d/%m/%Y}"
    pdfs = enlaces_pdf(get(url_busqueda).text)
    # Se marca como revisado si ya tiene reporte, o si pasaron más de 14 días sin
    # publicarse (feriado). Así los días recientes sin PDF se vuelven a consultar.
    if pdfs or d < date.today() - timedelta(days=14):
        with FECHAS_OMA.open("a") as fh:
            fh.write(d.isoformat() + "\n")
    if not pdfs:
        print(f"{d}: sin reporte diario (feriado o aún no publicado)")
        return
    hechos = set(registro()["url"])
    for url, _ in pdfs:
        if url in hechos:
            print(f"{d}: reporte diario ya procesado")
            continue
        res = parsear_oma(bajar_y_leer(url, "oma"))
        guardar_oma(res)
        marcar(url, "oma_diario")
        print(f"{d}: reporte diario OK ({len(res.get('oma', [{}])[0])} indicadores, "
              f"{len(res.get('inter', []))} filas interbancarias)")


# --------------------------------------------------------------------------- #
# 2. Resultados de subastas de Letras y Bonos (BCB y TGN)
# --------------------------------------------------------------------------- #
def moneda_de(linea: str) -> str:
    u = linea.upper()
    if "BOLIVIANO" in u or "MONEDA NACIONAL" in u and "UFV" not in u:
        return "MN"
    if "LARES" in u or "EXTRANJERA" in u:
        return "ME"
    if "FOMENTO" in u or "UFV" in u:
        return "UFV"
    if "MANTENIMIENTO" in u:
        return "MVDOL"
    return linea


def leer_postura(linea: str, antiguo: bool) -> dict | None:
    tok = linea.split()
    if antiguo:  # 2014: '1,100 D 98.305 3.4106% 3.3527% 3.4393% 1,100'
        tasas = [float(x[:-1]) for x in tok if re.fullmatch(r"-?\d+\.\d+%", x)]
        montos = [float(x.replace(",", "")) for x in tok if re.fullmatch(r"\d{1,3}(,\d{3})*", x)]
        precio = next((float(x) for x in tok if re.fullmatch(r"\d{2,3}\.\d{3}", x)), None)
    else:        # 2025+: '100.303 BCB 7,8000 7,7800 8,1000 28.596'
        tasas = [n(x) for x in tok if re.fullmatch(r"-?\d+,\d{4}", x)]
        montos = [n(x) for x in tok if re.fullmatch(r"\d{1,3}(\.\d{3})+|\d+", x)]
        precio = None
    if not montos:
        return None
    return dict(dem=montos[0], adj=montos[-1] if len(montos) > 1 else 0.0, tasas=tasas, precio=precio,
                motivo=tok[-1] if tok[-1].isalpha() and tok[-1].isupper() else "")


def parsear_subasta(texto: str) -> list[dict]:
    antiguo = "RESULTADOS DE SUBASTA" not in texto
    cab = re.search(r"RESULTADOS? DE SUBASTA\s+(.+?)\s+(\d+)\s*/\s*(\d{4})", texto)
    if antiguo:
        fg = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", texto)
    else:
        fg = re.search(r"Fecha:\s*(\d{2}/\d{2}/\d{4})", texto)
    lineas = [l.strip() for l in texto.splitlines()]
    i_mod = next((i for i, l in enumerate(lineas) if l.startswith("Modalidad")), None)
    base = dict(
        instrumento=cab.group(1).strip() if cab else "",
        subasta_n=f"{cab.group(2)}/{cab.group(3)}" if cab else "",
        fecha_subasta=datetime.strptime(fg.group(1), "%d/%m/%Y").date().isoformat() if fg else "",
        moneda=moneda_de(lineas[i_mod + 1]) if i_mod is not None and i_mod + 1 < len(lineas) else "",
    )
    inicio = re.compile(r"^(Cantidad|Monto) Ofertad[oa]")
    bloques, actual = [], None
    for l in lineas:
        if inicio.match(l):
            actual = [l]
            bloques.append(actual)
        elif actual is not None:
            if l.startswith("1) Tasas") or l.startswith("* Tasas"):
                actual = None
            else:
                actual.append(l)

    filas = []
    for b in bloques:
        cab_b = " ".join(b[:2])
        fila = dict(base)
        if (m := re.search(r"Serie:?\s*([A-Z0-9]{8,})", cab_b)):
            fila["serie"] = m.group(1)
        if (m := re.search(r"Ofertad[oa]:?\s*([\d.,]+)", cab_b)):
            fila["ofertado_miles"] = float(m.group(1).replace(",", "")) if antiguo else n(m.group(1))
        if (m := re.search(r"Plazo:?\s*([\d.]+)\s*d", cab_b)):
            fila["plazo_dias"] = int(m.group(1).replace(".", ""))
        if (m := re.search(r"TRN:\s*(-?[\d,]+)", cab_b)):
            fila["trn_pct"] = n(m.group(1))

        posturas, total = [], None
        for l in b[1:]:
            es_total = re.match(r"^(1\)|\*)\s+\d", l)
            p = leer_postura(re.sub(r"^(1\)|\*)\s+", "", l), antiguo) if (es_total or re.match(r"^-?\d", l)) else None
            if p is None:
                continue
            if es_total:
                total = p
            else:
                posturas.append(p)
        if total is None and posturas:   # el BCB a veces omite la fila '1)' si hay una sola postura
            adj = sum(p["adj"] for p in posturas)
            total = dict(dem=sum(p["dem"] for p in posturas), adj=adj, precio=None,
                         tasas=[sum(p["tasas"][k] * p["adj"] for p in posturas) / adj
                                for k in range(len(posturas[0]["tasas"]))] if adj else [])
        fila["n_posturas"] = len(posturas)
        if total is None:
            fila["estado"] = "desierta"
        else:
            fila["demandado_miles"] = total["dem"]
            fila["adjudicado_miles"] = total["adj"]
            if total["adj"] > 0:
                fila["estado"] = "adjudicada"
                for nombre, v in zip(["tre_pct", "td_pct", "tea_pct"], total["tasas"]):
                    fila[nombre] = round(v, 4)
                if total.get("precio"):
                    fila["precio_unitario"] = total["precio"]
            else:
                motivos = sorted({p["motivo"] for p in posturas if p["motivo"]})
                fila["estado"] = "rechazada" + (f" ({', '.join(motivos)})" if motivos else "")
        filas.append(fila)
    return filas


TIPOS = {"LB": "Letras BCB", "LR": "Letras BCB rescatables", "BBE": "Bonos BCB", "BB": "Bonos BCB",
         "BR": "Bonos BCB rescatables", "BT": "Bonos TGN", "LT": "Letras TGN"}


def guardar_subasta(texto: str, archivo: str, fuente: str, f_pub: str) -> int:
    filas = parsear_subasta(texto)
    pref = re.match(r"[A-Z]+", archivo)
    for f in filas:
        f.update(tipo=TIPOS.get(pref.group(0), "") if pref else "", fuente=fuente,
                 fecha_publicacion=f_pub, archivo=archivo)
    anexar(DATA / "subastas.csv", filas, ["archivo", "serie"], ["fecha_subasta", "tipo", "plazo_dias"])
    return len(filas)


def subastas(historico: bool = False) -> None:
    """Sin --historico lee solo la primera página de cada listado (lo más reciente).
    Con --historico recorre todas las páginas (&page=1, 2, ...) hasta la última."""
    hechos = set(registro()["url"])
    for fuente, ruta in PAGINAS_SUBASTAS.items():
        pagina = 0
        while True:
            url_pag = SITE + ruta + (f"&page={pagina}" if pagina else "")
            try:
                pdfs = enlaces_pdf(get(url_pag).text)
            except requests.RequestException as e:
                print(f"{fuente} p.{pagina}: no se pudo leer ({e})")
                break
            if not pdfs:
                break
            _procesar_subastas(fuente, pagina, pdfs, hechos)
            if not historico:
                break
            pagina += 1
            time.sleep(1)


def _procesar_subastas(fuente: str, pagina: int, pdfs, hechos: set[str]) -> None:
    nuevos = [(u, f) for u, f in pdfs if u not in hechos]
    print(f"{fuente} p.{pagina}: {len(pdfs)} enlaces, {len(nuevos)} nuevos")
    for url, f_pub in nuevos:
        try:
            texto = bajar_y_leer(url, "subastas")
            k = guardar_subasta(texto, nombre_local(url), fuente, f_pub.isoformat() if f_pub else "")
        except Exception as e:  # noqa: BLE001  (PDF dañado o formato antiguo raro)
            print(f"  error con {url}: {e}")
            continue
        marcar(url, fuente)
        hechos.add(url)
        print(f"  {nombre_local(url)}: {k} series")
        time.sleep(1)

# --------------------------------------------------------------------------- #
# 3. Reprocesar lo ya descargado (sin internet)
# --------------------------------------------------------------------------- #
def reprocesar() -> None:
    for f in ("oma_diario.csv", "interbancario.csv", "reportos_bcb.csv", "oferta_subastas.csv",
              "macro_diario.csv", "subastas.csv", "oma_diario_tablas.csv"):
        (DATA / f).unlink(missing_ok=True)
    total: dict[str, list[dict]] = {}
    txts = sorted((DATA / "txt" / "oma").glob("*.txt"))
    sin_datos = 0
    for i, txt in enumerate(txts, 1):
        try:
            res = parsear_oma(txt.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"OMA   {txt.name}: no se pudo leer ({e})")
            continue
        if not res:
            sin_datos += 1
        for k, v in res.items():
            total.setdefault(k, []).extend(v)
        if i % 500 == 0:
            print(f"OMA   {i}/{len(txts)} reportes leídos")
    guardar_oma(total)
    print(f"OMA   {len(txts)} reportes -> {len(total.get('oma', []))} días con datos ({sin_datos} sin formato reconocible)")

    fuente_de = {nombre_local(u): t for u, t in zip(registro()["url"], registro()["tipo"])}
    filas = []
    for txt in sorted((DATA / "txt" / "subastas").glob("*.txt")):
        archivo = txt.stem + ".pdf"
        try:
            fs = parsear_subasta(txt.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"SUB   {txt.name}: no se pudo leer ({e})")
            continue
        pref = re.match(r"[A-Z]+", archivo)
        for f in fs:
            f.update(tipo=TIPOS.get(pref.group(0), "") if pref else "", fuente=fuente_de.get(archivo, ""),
                     fecha_publicacion="", archivo=archivo)
        filas.extend(fs)
    anexar(DATA / "subastas.csv", filas, ["archivo", "serie"], ["fecha_subasta", "tipo", "plazo_dias"])
    print(f"SUB   {len(filas)} series de subastas")


# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="OMA y subastas del BCB")
    ap.add_argument("--fecha", help="AAAA-MM-DD para el reporte diario (por defecto, hoy)")
    ap.add_argument("--desde", help="AAAA-MM-DD: rellena el reporte diario hasta hoy")
    ap.add_argument("--hasta", help="AAAA-MM-DD: último día a revisar con --desde (por defecto, hoy)")
    ap.add_argument("--forzar", action="store_true",
                    help="con --desde: vuelve a consultar días ya revisados sin reporte")
    ap.add_argument("--sin-subastas", action="store_true", help="solo el reporte diario")
    ap.add_argument("--solo-subastas", action="store_true", help="omite el reporte diario")
    ap.add_argument("--historico", action="store_true",
                    help="recorre todas las páginas de los listados de subastas")
    ap.add_argument("--reprocesar", action="store_true", help="reconstruye los CSV desde data/txt")
    a = ap.parse_args()
    DATA.mkdir(exist_ok=True)

    if a.reprocesar:
        reprocesar()
        return
    if a.desde:
        d = datetime.strptime(a.desde, "%Y-%m-%d").date()
        hasta = datetime.strptime(a.hasta, "%Y-%m-%d").date() if a.hasta else date.today()
        revisadas = set() if a.forzar else fechas_revisadas()
        while d <= hasta:
            if d.weekday() < 5 and d.isoformat() not in revisadas:
                try:
                    oma_diario(d)
                except Exception as e:  # noqa: BLE001  (un día con error no detiene el resto)
                    print(f"{d}: error ({e}); se reintentará en la próxima corrida")
                time.sleep(1)
            d += timedelta(days=1)
    elif a.fecha:
        oma_diario(datetime.strptime(a.fecha, "%Y-%m-%d").date())
    elif not a.solo_subastas:
        # Uso diario: revisa hoy y los días hábiles de las últimas 2 semanas que aún no
        # tienen reporte (el BCB a veces publica con retraso).
        revisadas = fechas_revisadas()
        for k in range(14, -1, -1):
            d = date.today() - timedelta(days=k)
            if d.weekday() < 5 and d.isoformat() not in revisadas:
                try:
                    oma_diario(d)
                except Exception as e:  # noqa: BLE001
                    print(f"{d}: error ({e})")
    if not a.sin_subastas:
        subastas(historico=a.historico)
    limpiar_erratas_fecha(DATA / "oma_diario.csv")


if __name__ == "__main__":
    main()
