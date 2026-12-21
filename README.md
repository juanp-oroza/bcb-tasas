# Tasas y operaciones de mercado abierto del BCB

**Base de datos de tasas de interés, liquidez, subastas de valores públicos y estadísticas
monetarias del Banco Central de Bolivia (BCB), construida a partir de sus reportes en PDF y
Excel (1987 / 2004 / 2010 – hoy) y actualizada automáticamente cada día hábil.**

El BCB publica esta información en miles de PDF sueltos, con formatos que cambian a lo
largo de los años y que no se pueden descargar como series de tiempo. Este proyecto los
descarga, extrae su contenido y lo convierte en tablas limpias (CSV y Excel) listas para
análisis económico y econométrico.

| | |
|---|---|
| **Reportes procesados** | ~4.100 reportes diarios de OMA, ~2.050 resultados de subastas, ~650 reportes de tasas, ~1.100 reportes semanales y la Información Estadística Semanal |
| **Cobertura** | Estadísticas monetarias: dic-1987 → hoy · Subastas: 2004 → hoy · Reporte diario de OMA: ene-2010 → hoy · Tasas TRe: ene-2024 → hoy |
| **Frecuencia** | Diaria (días hábiles), semanal y mensual según la tabla |
| **Actualización** | Automática, lunes a viernes 19:00 (hora de Bolivia), vía GitHub Actions, con control de calidad al final de cada corrida |
| **Fuente original** | Banco Central de Bolivia, [www.bcb.gob.bo](https://www.bcb.gob.bo) |
| **Autor** | Juan Pablo Oroza Zambrana |

---

## Contenido

| Archivo | Unidad de observación | Filas* | Periodo | Contenido |
|---|---|---:|---|---|
| `data/estadisticas_mensual.csv` | mes | 456 | dic-1987 – hoy | Información Estadística Semanal del BCB, 169 variables: base monetaria, emisión, crédito interno, agregados M'1–M'3, títulos públicos y reportos, inflación, tasas de reporto, depósitos, ahorro, crédito y bolivianización, encaje legal, reservas internacionales (oro, divisas, DEG), venta de dólares, transferencias al exterior, tipo de cambio y UFV |
| `data/estadisticas_diario.csv` | semana / día | — | semanas recientes | Las mismas variables con datos semanales y diarios recientes |
| `data/estadisticas_variables.csv` | variable | 169 | — | Catálogo: código, sección, nombre completo y unidad de cada variable |
| `data/oma_diario.csv` | día | 4.102 | 2010 – hoy | Tipo de cambio y UFV; reportos con el BCB (saldo, tasas, oferta); créditos con garantía del Fondo RAL; reporto en la BBV; Letras del Tesoro de EE.UU., Argentina, Chile y México; Prime Rate y Fed Funds; tipos de cambio de la región |
| `data/interbancario.csv` | día × moneda × segmento | 11.547 | 2010 – hoy | Operaciones interbancarias: tasa mínima, máxima y promedio ponderado, plazo promedio y monto |
| `data/reportos_bcb.csv` | operación | 1.348 | 2011 – hoy | Cada operación de reporto vigente con el BCB: fecha, tasa premio, monto, plazo, vencimiento |
| `data/subastas.csv` | serie subastada | 4.477 | 2004 – hoy | Resultados de subastas de Letras y Bonos del BCB y del TGN: plazo, ofertado, demandado, adjudicado, tasas promedio ponderadas (TRE, TD, TEA), estado |
| `data/oferta_subastas.csv` | valor ofrecido × semana | 42.774 | 2010 – hoy | Oferta semanal de valores públicos en subasta: instrumento, emisor, plazo, cantidad, tasa nominal |
| `data/macro_diario.csv` | día | 1.587 | 2010 – 2016 | Emisión monetaria, reservas internacionales netas, depósitos y excedente / deficiencia de encaje legal |
| `data/tasas_bcb.csv` | día | 657 | 2024 – hoy | Tasas de interés de referencia (TRe) por moneda, tasa interbancaria promedio y tasas de los valores de venta directa del BCB |
| `BCB_datos.xlsx` | — | — | — | Todas las tablas anteriores en un solo Excel, con índice y formato |

\* Al 20 de noviembre de 2026; crecen con cada actualización.

Además, `data/txt/` guarda el texto completo extraído de cada PDF, para poder verificar
cualquier valor o extraer variables nuevas sin volver a descargar. Incluye el texto de los
~1.100 reportes **"Moneda y Mercado Semanal"** (2005 – hoy: mesa de dinero, saldos y
vencimientos de valores BCB/TGN, reportos semanales), que todavía no están convertidos a tabla.

---

## Diccionario de datos (principales variables)

Convenciones: las tasas están **en porcentaje** (`7.5` = 7,5%); los montos con sufijo `_miles`
están en miles de la moneda indicada; `MN` = moneda nacional (bolivianos), `ME` = moneda
extranjera (dólares), `UFV` = moneda nacional indexada a la Unidad de Fomento de Vivienda,
`MVDOL` = moneda nacional con mantenimiento de valor respecto al dólar. Una celda vacía
significa que ese día no hubo dato u operación.

### `oma_diario.csv`
| Variable | Descripción |
|---|---|
| `fecha` | Fecha del reporte |
| `tc_compra`, `tc_venta` | Tipo de cambio oficial de compra y venta (Bs/USD), hasta 2026 |
| `tc_oficial` | Tipo de cambio oficial único (Bs/USD), desde 2026 |
| `ufv` | Valor de la Unidad de Fomento de Vivienda |
| `bolsin_demanda_usd`, `bolsin_venta_usd` | Demanda y venta efectiva de dólares en el Bolsín (2010–2014) |
| `reportos_vigente_bs` | Saldo vigente de reportos con el BCB (Bs) |
| `reportos_tasa_prom_pond_pct` | Tasa premio promedio ponderada por monto de los reportos vigentes |
| `reportos_excepcionales_vigente_bs` | Saldo de reportos excepcionales (2020–2021) |
| `reporto_{mn,me}_tasa_subasta_pct` / `_tasa_mesa_pct` | Tasa premio de reporto en subasta y en mesa de dinero |
| `reporto_{mn,me}_tea_*_pct` | Tasa efectiva anual equivalente |
| `reporto_{mn,me}_oferta_diaria`, `_plazo_max_dias`, `_tasa_valoracion_pct` | Monto diario ofrecido, plazo máximo y tasa de valoración de colaterales |
| `ral_{1er,2do}_{mn,me}_pct` | Tasa de créditos con garantía del Fondo RAL por tramo |
| `bbv_{mn,me,mv,mu}_reporto_pct`, `_min_pct`, `_max_pct` | Tasa de reporto en la Bolsa Boliviana de Valores (desde 2018) |
| `letras_{eeuu,argentina,chile,mexico,libor}_{4,13,26,52}s` | Rendimiento de Letras del Tesoro / Libor por plazo en semanas |
| `prime_rate`, `fed_funds` | Tasas de referencia de EE.UU. |
| `tc_{argentina,brasil,chile,peru,mexico,…}` | Tipo de cambio de cada país respecto al dólar |

### `interbancario.csv`
| Variable | Descripción |
|---|---|
| `fecha_operacion`, `moneda` | Día de la operación y moneda (MN, ME, UFV, MVDOL) |
| `segmento` | `hasta_30d` y `mayor_30d` (hasta 2014, plazo hasta / mayor a 30 días), `ufv` / `ufv_otras` (hasta 2014), `sistema` (desde 2016, todo el sistema bancario) |
| `min_pct`, `max_pct`, `prom_pond_pct` | Tasa mínima, máxima y promedio ponderado por monto y plazo |
| `plazo_prom_dias`, `monto_miles` | Plazo promedio y monto operado |

### `subastas.csv`
| Variable | Descripción |
|---|---|
| `fecha_subasta`, `subasta_n`, `tipo` | Fecha, número de subasta e instrumento (Letras/Bonos, BCB/TGN, rescatables) |
| `serie`, `moneda`, `plazo_dias` | Código de la serie, moneda y plazo |
| `ofertado_miles`, `demandado_miles`, `adjudicado_miles` | Montos ofrecido por el emisor, demandado por los inversionistas y adjudicado |
| `tre_pct`, `td_pct`, `tea_pct` | Tasa de rendimiento, de descuento y efectiva anual, promedio ponderadas de adjudicación |
| `trn_pct` | Tasa de rendimiento nominal (cupón) de los bonos |
| `estado` | `adjudicada`, `desierta` o `rechazada (motivo)`: ED/E = exceso de demanda, DPM = decisión de política monetaria, DPF = decisión de política fiscal, PI = precio insuficiente |

### `estadisticas_mensual.csv` y `estadisticas_diario.csv`
Una columna por variable, identificada por su `codigo`; el nombre completo, la sección del
cuadro original y la **unidad** (millones de Bs, millones de USD, %, toneladas, Bs/USD,
índice) están en `estadisticas_variables.csv`. En `estadisticas_diario.csv`, la columna
`frecuencia` indica si el dato es semanal o diario. Ejemplos de códigos: `base_monetaria`,
`emision_monetaria`, `m1`, `m2`, `m3`, `v_reservas_internacionales_netas`, `ii_divisas`,
`variacion_a_doce_meses_inflacion_total`, `tasas_premio_de_reporto_del_bcb_moneda_nacional`,
`depositos_en_entidades_de_intermediacion_financiera`, `tipo_de_cambio_oficial`.

### `macro_diario.csv` (2010–2016)
`emision_bs_mill` (emisión monetaria, millones de Bs), `rin_usd_mill` (reservas internacionales,
millones de USD), `dep_banc_usd_mill` y `dep_nobanc_usd_mill` (depósitos), y
`encaje_{diario,prom}_{efectivo,titulos}_{mn,me,mufv}` (excedente o deficiencia de encaje legal).

---

## Metodología

1. **Descarga.** Los scripts consultan las páginas del BCB (buscador del reporte diario por
   fecha y listados paginados de subastas, reportes semanales y estadísticas), identifican los
   archivos en el bloque de resultados —el BCB los guardó en distintas carpetas según el año— y
   los descargan una sola vez; un registro (`data/registro_descargas.csv`) evita repetir descargas.
   Si el sitio del BCB tarda o falla, cada descarga se reintenta hasta 3 veces.
   La Información Estadística Semanal se publica en Excel y cada archivo trae la historia mensual
   completa desde 1987; si una cifra fue revisada, prevalece la publicación más reciente.
2. **Extracción.** El texto de cada PDF se extrae con `pdfplumber`. En los cuadros donde el
   texto plano mezcla columnas (p. ej. TRe e interbancaria), los valores se asignan según su
   posición en la página.
3. **Normalización.** El lector reconoce los distintos formatos que el BCB usó entre 2010 y
   2026: punto o coma decimal, fechas con año de 2 o 4 dígitos o sin año, cuadros
   interbancarios separados por plazo (hasta 2014) o unificados (desde 2016), tipo de cambio
   de compra/venta u oficial único, y cuadros de reportos detallados o resumidos.
4. **Validación.** Se corrigen las erratas de fecha del BCB y se convierten los montos y tasas
   a valores numéricos. El texto de cada reporte se conserva en `data/txt/` para auditar
   cualquier valor contra la fuente.
5. **Actualización.** Cada día hábil, GitHub Actions ejecuta los cuatro scripts, revisa también
   los días de las últimas 2–3 semanas que el BCB haya publicado con retraso y guarda los datos nuevos.
6. **Control de calidad.** Al final de cada corrida, `validar.py` revisa que cada tabla esté al
   día y que sus valores sean razonables: tasas, tipos de cambio y UFV dentro de rangos
   plausibles (las tasas en UFV y MVDOL pueden ser negativas), sin fechas repetidas, en fin de
   semana o en el futuro, sin saltos diarios de la UFV y con las variables clave presentes. Si
   encuentra un error, la corrida queda en rojo y GitHub avisa por correo.

---

## Limitaciones conocidas

- **Huecos de la fuente:** las tasas TRe en PDF solo existen desde enero de 2024. En los
  listados de subastas del BCB casi no hay resultados entre **2018 y 2022**.
- **Cambios de cobertura:** algunas variables solo existen en ciertos años porque el BCB las
  agregó o dejó de publicarlas (p. ej. indicadores macro hasta 2016, reporto BBV desde 2018,
  MVDOL desde 2026). La comparabilidad entre segmentos interbancarios antes y después de
  2016 debe tratarse con cuidado.
- **Datos preliminares:** el BCB indica que las operaciones interbancarias se obtienen por
  sondeo y son preliminares.
- **Subastas antiguas:** 843 series de formatos anteriores a 2014 no tienen fecha legible.
- **Estadísticas monetarias:** son cifras preliminares según el BCB y pueden revisarse; la
  cobertura de cada variable varía (p. ej. tipo de cambio oficial único desde 2026, encaje
  desde los años noventa). Revisa la unidad de cada variable en `estadisticas_variables.csv`.
- **Venta directa:** las columnas `venta_directa_*` de `tasas_bcb.csv` siguen el orden del
  cuadro del BCB, que cambió de diseño varias veces; conviene revisarlas antes de usarlas
  como serie continua.
- Ante cualquier diferencia, **prevalecen los reportes oficiales del BCB**.

---

## Uso

Requiere Python 3.10 o superior.

```
pip install -r requirements.txt

python bcb_tasas.py                 # tasas TRe del día (y días pendientes)
python bcb_oma.py                   # reporte diario de OMA + subastas nuevas
python bcb_estadisticas.py          # Información Estadística Semanal (1987 - hoy)
python bcb_semanal.py               # reporte Moneda y Mercado Semanal
python exportar_excel.py            # regenera BCB_datos.xlsx
python validar.py                   # control de calidad de toda la base

# histórico y mantenimiento
python bcb_tasas.py --desde 2024-01-02
python bcb_oma.py --desde 2010-01-04 --sin-subastas
python bcb_oma.py --solo-subastas --historico
python bcb_oma.py --reprocesar      # reconstruye los CSV desde data/txt (sin internet)
python bcb_tasas.py --reprocesar
python bcb_estadisticas.py --reprocesar
python bcb_estadisticas.py --historico   # Excel semanales anteriores (serie semanal pasada)
```

Ejemplo en Python:

```python
import pandas as pd

oma = pd.read_csv("data/oma_diario.csv", parse_dates=["fecha"])
oma.set_index("fecha")["reporto_mn_tasa_subasta_pct"].plot(title="Tasa de reporto del BCB (MN)")

est = pd.read_csv("data/estadisticas_mensual.csv", parse_dates=["fecha"], index_col="fecha")
est["v_reservas_internacionales_netas"].plot(title="RIN del BCB (millones de USD)")
```

Para Excel, abre `BCB_datos.xlsx` (los CSV usan coma como separador).

---

## Posibles aplicaciones

- Transmisión de la política monetaria del BCB a las tasas interbancarias y de mercado.
- Curva de rendimientos en bolivianos a partir de las subastas de Letras y Bonos.
- Indicadores de estrés de liquidez (reportos, interbancario, demanda en subastas).
- Costo de financiamiento interno del Tesoro General de la Nación.
- Demanda de dinero, bolivianización y dolarización (agregados, depósitos, tipo de cambio, inflación).
- Reservas internacionales y sostenibilidad del régimen cambiario.
- Episodios de política monetaria y cambiaria (p. ej. 2020 y 2025–2026).

---

## Cómo citar

> Oroza Zambrana, J. P. (2026). *Tasas y operaciones de mercado abierto del BCB* [Base de datos].
> GitHub. https://github.com/juanp-oroza/bcb-tasas. Fuente original: Banco Central de Bolivia.

También puedes usar el botón **"Cite this repository"** de GitHub (APA y BibTeX).

## Licencia

- Código (`*.py`): [MIT](LICENSE).
- Datos (`data/`, `BCB_datos.xlsx`): [CC BY 4.0](data/LICENSE): libre uso, incluso comercial,
  citando al autor y al Banco Central de Bolivia como fuente original.

Este proyecto es independiente y no está afiliado al Banco Central de Bolivia.
