"""
Estado de cada corrida del scraper del BCB (lo llama actualizar.bat).

    python estado.py rotar
        Si logs/actualizar.log pasa de 5 MB, lo renombra con la fecha (actualizar_AAAAMMDD.log).

    python estado.py inicio
        Anota la hora de inicio y cuántas filas tiene cada tabla (logs/.inicio.json).

    python estado.py registrar
        Solo agrega o actualiza la entrada de este scraper en ..\\scrapers_registry.json.

    python estado.py fin tasas=0 oma=0 estadisticas=0 semanal=0 tc=0 excel=0 validar=0 git=0
        Recibe el código de salida de cada paso (0 = bien) y escribe:
        - status.json en esta carpeta, con el resultado de la corrida;
        - la entrada de este scraper en ..\\scrapers_registry.json (la agrega o la actualiza).
        Sale con código 0 si el estado es "ok" y 1 si es "parcial" o "error".
"""
from __future__ import annotations

import json
import sys
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd

CARPETA = Path(__file__).resolve().parent
DATA = CARPETA / "data"
LOGS = CARPETA / "logs"
INICIO = LOGS / ".inicio.json"
VALIDAR_TXT = LOGS / "validar.txt"
STATUS = CARPETA / "status.json"
REGISTRO = CARPETA.parent / "scrapers_registry.json"

LOG = LOGS / "actualizar.log"
NOMBRE = "bcb-tasas"
NOMBRE_LARGO = "BCB – Tasas, OMA, subastas, estadísticas monetarias y tipo de cambio"
TAREA_WINDOWS = "\\Scraping\\BCB"   # ruta de la tarea en el Programador de tareas (instalar_tarea.ps1)
HORARIO = "03:40"
FRECUENCIA = f"diaria, todos los días a las {HORARIO} (si la PC está apagada, corre al encenderla)"
MAX_LOG = 5 * 1024 * 1024
PASOS_SCRAPING = ["tasas", "oma", "estadisticas", "semanal", "tc"]

# Tablas de salida: (archivo, columna de fecha, campos críticos de la última fila).
# Un campo con '|' basta con que uno de los dos tenga dato.
TABLAS = [
    ("oma_diario.csv", "fecha", ["ufv", "tc_oficial|tc_venta"]),
    ("tasas_bcb.csv", "fecha", ["tre_mn", "tre_me"]),
    ("interbancario.csv", "fecha_operacion", ["prom_pond_pct"]),
    ("reportos_bcb.csv", "fecha_operacion", []),
    ("subastas.csv", "fecha_subasta", []),
    ("oferta_subastas.csv", "fecha_reporte", []),
    ("estadisticas_mensual.csv", "fecha", ["base_monetaria", "emision_monetaria",
                                           "v_reservas_internacionales_netas"]),
    ("estadisticas_diario.csv", "fecha", []),
    ("tc_cotizaciones.csv", "fecha", ["tc_oficial_bs_usd", "ufv_bs"]),
    ("tc_monedas.csv", "fecha", []),
    ("tco_vigencia.csv", "fecha", ["tc_oficial_bs_usd"]),
    ("tco_bancos.csv", "fecha_corte", []),
    ("tco_operaciones.csv", "fecha_corte", []),
    ("tc_bancos_vitrina.csv", "fecha_cotizacion", ["compra_bs_usd", "venta_bs_usd"]),
]


def ahora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def filas(ruta: Path) -> int:
    if not ruta.exists():
        return 0
    with ruta.open("rb") as f:
        return max(sum(1 for _ in f) - 1, 0)


def escribir_json(ruta: Path, datos: dict) -> None:
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(ruta)


def rotar() -> None:
    if LOG.exists() and LOG.stat().st_size > MAX_LOG:
        destino = LOGS / f"actualizar_{datetime.now():%Y%m%d_%H%M}.log"
        LOG.replace(destino)


def inicio() -> None:
    LOGS.mkdir(exist_ok=True)
    escribir_json(INICIO, {"inicio": ahora(),
                           "filas": {t: filas(DATA / t) for t, _, _ in TABLAS}})


def revisar_tablas() -> tuple[dict, list[str]]:
    """Fecha más reciente de cada tabla y campos críticos vacíos en su último registro."""
    fechas, faltan = {}, []
    for archivo, col, criticos in TABLAS:
        ruta = DATA / archivo
        if not ruta.exists():
            faltan.append(f"{archivo} (no existe)")
            continue
        try:
            df = pd.read_csv(ruta, low_memory=False)
        except Exception as e:  # noqa: BLE001
            faltan.append(f"{archivo} (no se pudo leer: {e})")
            continue
        f = pd.to_datetime(df.get(col), errors="coerce")
        if f is None or f.isna().all():
            faltan.append(f"{archivo}.{col}")
            continue
        # Una fecha a más de 7 días en el futuro es un error (lo marca validar.py); no se
        # informa como "dato más reciente".
        f = f.where(f <= pd.Timestamp(datetime.now().date()) + pd.Timedelta(days=7))
        if f.isna().all():
            faltan.append(f"{archivo}.{col} (solo fechas futuras)")
            continue
        fechas[archivo] = f.max().date().isoformat()
        if archivo == "tco_bancos.csv":           # el TCO del último corte
            ult = df[(f == f.max()) & (df["entidad"] == "TCO (MEDIANA PONDERADA)")]
            if ult.empty or ult["compra_bs_usd"].isna().all():
                faltan.append("tco_bancos.compra_bs_usd (TCO del último corte)")
            continue
        # Filas de la fecha más reciente: un campo falta si viene vacío en todas
        ult = df[f == f.max()]
        if archivo == "interbancario.csv":
            # Un día sin operaciones (monto vacío, '-' en el cuadro del BCB) no es un faltante:
            # se revisa la última fecha que tuvo operaciones.
            con_monto = df[df["monto_miles"].notna()]
            if con_monto.empty:
                faltan.append("interbancario.monto_miles (ninguna operación registrada)")
                continue
            fo = pd.to_datetime(con_monto[col], errors="coerce")
            ult = con_monto[fo == fo.max()]
        for c in criticos:
            opciones = [x for x in c.split("|") if x in ult.columns]
            if not opciones or ult[opciones].isna().all().all():
                faltan.append(f"{archivo.removesuffix('.csv')}.{c.replace('|', ' / ')}")
    return fechas, faltan


def lineas_validacion(nivel: str) -> list[str]:
    if not VALIDAR_TXT.exists():
        return []
    return [" ".join(l.split()) for l in VALIDAR_TXT.read_text(encoding="utf-8", errors="replace").splitlines()
            if l.strip().startswith(nivel)]


def errores_validacion() -> list[str]:
    return lineas_validacion("ERROR")


def actualizar_registro() -> None:
    """Upsert de la entrada de este scraper; las demás entradas quedan intactas."""
    criticos = {t.removesuffix(".csv"): [c.replace("|", " / ") for c in cs] for t, _, cs in TABLAS if cs}
    criticos["tco_bancos"] = ["compra_bs_usd (fila TCO del último corte)"]
    entrada = {
        "id": NOMBRE,
        "nombre": NOMBRE_LARGO,
        "tarea_windows": TAREA_WINDOWS,
        "ruta_proyecto": str(CARPETA),
        "ruta_logs": str(LOGS),
        "archivo_status": str(STATUS),
        "archivos_salida": [str(DATA / t) for t, _, _ in TABLAS] + [str(CARPETA / "BCB_datos.xlsx")],
        "frecuencia_esperada": FRECUENCIA,
        "horario_programado": f"{HORARIO} todos los días (America/La_Paz)",
        "campos_criticos": criticos,
        "fuente": "https://www.bcb.gob.bo/ (y Monitor Cambiario de Bolivia para la vitrina de bancos)",
        "comando": str(CARPETA / "actualizar.bat"),
        "repositorio": "https://github.com/juanp-oroza/bcb-tasas",
        "actualizado": ahora(),
    }
    reg: dict = {"scrapers": []}
    if REGISTRO.exists():
        texto = REGISTRO.read_text(encoding="utf-8")
        try:
            reg = json.loads(texto)
        except json.JSONDecodeError:
            # No se pisa un registro dañado: se guarda una copia antes de rehacerlo
            copia = REGISTRO.with_name(f"scrapers_registry.danado_{datetime.now():%Y%m%d_%H%M%S}.json")
            copia.write_text(texto, encoding="utf-8")
            print(f"Aviso: {REGISTRO.name} no era un JSON válido; copia en {copia.name}")
            reg = {"scrapers": []}
    if isinstance(reg, list):                      # por si otro scraper lo guardó como lista
        reg = {"scrapers": reg}
    lista = reg.setdefault("scrapers", [])
    # Upsert por 'id' (o por 'nombre' en entradas viejas); las demás quedan igual y en su orden
    i = next((k for k, x in enumerate(lista)
              if x.get("id") == NOMBRE or x.get("nombre") == NOMBRE), None)
    if i is None:
        lista.append(entrada)
    else:
        lista[i] = entrada
    reg["actualizado"] = datetime.now().date().isoformat()
    escribir_json(REGISTRO, reg)


def fin(args: list[str]) -> int:
    """Escribe status.json pase lo que pase: si el cálculo falla, deja estado 'error'."""
    previo: dict = {}
    try:
        previo = json.loads(INICIO.read_text(encoding="utf-8")) if INICIO.exists() else {}
        return _fin(args, previo)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        escribir_json(STATUS, {
            "scraper": NOMBRE, "ultima_ejecucion_inicio": previo.get("inicio"),
            "ultima_ejecucion_fin": ahora(), "estado": "error", "registros_obtenidos": 0,
            "fecha_dato_mas_reciente": None, "campos_faltantes_o_nulos": [],
            "mensaje_error": f"estado.py falló: {type(e).__name__}: {e}"[:300],
        })
        return 1
    finally:
        try:
            actualizar_registro()
        except Exception as e:  # noqa: BLE001
            print(f"No se pudo actualizar {REGISTRO}: {e}")


def _fin(args: list[str], previo: dict) -> int:
    pasos = {}
    for a in args:
        k, _, v = a.partition("=")
        pasos[k] = int(v) if v.strip().lstrip("-").isdigit() else 1
    antes = previo.get("filas", {})
    registros = sum(max(filas(DATA / t) - antes.get(t, 0), 0) for t, _, _ in TABLAS)

    fechas, faltan = revisar_tablas()
    fallidos = [p for p, c in pasos.items() if c != 0 and p != "validar"]
    val = errores_validacion() if pasos.get("validar", 0) != 0 else []

    if all(pasos.get(p, 1) != 0 for p in PASOS_SCRAPING):
        estado = "error"
    elif fallidos or val or faltan:
        estado = "parcial"
    else:
        estado = "ok"

    partes = []
    if fallidos:
        partes.append("pasos con error: " + ", ".join(fallidos))
    if val:
        partes.append("validación: " + " | ".join(val))
    if faltan:
        partes.append("campos vacíos: " + ", ".join(faltan))

    status = {
        "scraper": NOMBRE,
        "ultima_ejecucion_inicio": previo.get("inicio"),
        "ultima_ejecucion_fin": ahora(),
        "estado": estado,
        "registros_obtenidos": registros,
        "fecha_dato_mas_reciente": max(fechas.values()) if fechas else None,
        "campos_faltantes_o_nulos": faltan,
        "mensaje_error": ("; ".join(partes)[:500] or None) if partes else None,
        "detalle": {
            # Avisos que no cambian el estado (p. ej. el BCB no publicó días nuevos)
            "avisos": lineas_validacion("ADVERTENCIA"),
            "pasos": {p: ("ok" if c == 0 else f"error (código {c})") for p, c in pasos.items()},
            "fecha_mas_reciente_por_tabla": fechas,
        },
    }
    escribir_json(STATUS, status)
    print(f"Estado: {estado} | {registros} registros nuevos | dato más reciente: "
          f"{status['fecha_dato_mas_reciente']}")
    if status["mensaje_error"]:
        print(f"  {status['mensaje_error']}")
    return 0 if estado == "ok" else 1


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "rotar":
        rotar()
    elif len(sys.argv) >= 2 and sys.argv[1] == "registrar":
        actualizar_registro()
        print(f"Entrada '{NOMBRE}' registrada en {REGISTRO}")
    elif len(sys.argv) >= 2 and sys.argv[1] == "inicio":
        inicio()
    elif len(sys.argv) >= 2 and sys.argv[1] == "fin":
        sys.exit(fin(sys.argv[2:]))
    else:
        print(__doc__)
        sys.exit(2)
