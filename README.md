# Tasas y operaciones de mercado abierto del BCB

Registro diario y automático de datos que publica el Banco Central de Bolivia (BCB)
en PDF, convertidos a tablas CSV.

| Archivo | Contenido | Desde |
|---|---|---|
| `data/oma_diario.csv` | Tipo de cambio, UFV, reportos y tasas del BCB, Fondo RAL, reporto BBV, Letras del Tesoro EE.UU./Chile/México, Fed Funds, tipos de cambio | 2010 |
| `data/interbancario.csv` | Operaciones interbancarias por moneda y segmento | 2010 |
| `data/reportos_bcb.csv` | Operaciones de reporto vigentes con el BCB | 2010 |
| `data/macro_diario.csv` | Emisión, RIN, depósitos y encaje | 2010–2016 |
| `data/oferta_subastas.csv` | Oferta semanal de Letras y Bonos en subasta | 2010 |
| `data/subastas.csv` | Resultados de subastas de Letras y Bonos (BCB y TGN) por serie | 2004 |
| `data/tasas_bcb.csv` | Tasas de referencia (TRe), interbancaria, venta directa del BCB | 2024 |

## Uso

```
pip install -r requirements.txt
python bcb_tasas.py            # tasas del día
python bcb_oma.py              # reporte diario de OMA + subastas nuevas
python bcb_oma.py --reprocesar # reconstruye los CSV desde data/txt
```

Un flujo de GitHub Actions (`.github/workflows/tasas_bcb_diario.yml`) ejecuta ambos
scripts cada día hábil a las 19:00 (hora de Bolivia) y guarda los datos nuevos.

Fuente: Banco Central de Bolivia, www.bcb.gob.bo. Los montos y tasas se reproducen tal
como aparecen en los reportes oficiales; los datos interbancarios son preliminares.

## Cómo citar

> Oroza Zambrana, J. P. (2026). *Tasas y operaciones de mercado abierto del BCB* [Base de datos].
> GitHub. https://github.com/juanp-oroza/bcb-tasas. Fuente original: Banco Central de Bolivia.

También puedes usar el botón **"Cite this repository"** de GitHub (APA y BibTeX).

## Licencia

- Código (`*.py`): [MIT](LICENSE).
- Datos (`data/`): [CC BY 4.0](data/LICENSE): libre uso, incluso comercial, citando la fuente.
