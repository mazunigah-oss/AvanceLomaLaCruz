"""Genera data/casas.json (planta de cada casa, del DXF LLC_Plano_dashboard_simple) y
data/gantt_fundaciones.csv (carta Gantt: inicio = fila INICIO, listo = fila FIN; semanal, fila 3 lunes y fila 4 viernes).
Uso: python herramientas/fundaciones_desde_dxf.py <plano.dxf> <GANTT.xlsx> [fila_inicio] [fila_fin]"""
import csv, json, re, sys
from pathlib import Path
import ezdxf, openpyxl

DXF, XLSX = sys.argv[1:3]
INICIO = int(sys.argv[3]) if len(sys.argv) > 3 else 52   # Excavación fundaciones con miniexcavadora
FIN = int(sys.argv[4]) if len(sys.argv) > 4 else 62      # Hormigón de fundaciones
DATA = Path(__file__).resolve().parent.parent / "data"

casas = []
for e in ezdxf.readfile(DXF).modelspace():
    mm = re.match(r"^CASA_(\d+)$", e.dxf.layer)
    if mm and e.dxftype() == "LWPOLYLINE":
        pts = [[round(p[0] / 10, 1), round(p[1] / 10, 1)] for p in e.get_points("xy")]  # mismo sistema que plano.json (/10)
        pts.append(pts[0])
        casas.append({"sitio": int(mm.group(1)), "puntos": pts})
casas.sort(key=lambda c: c["sitio"])
(DATA / "casas.json").write_text(json.dumps({"casas": casas}, separators=(",", ":")), encoding="utf-8")

ws = openpyxl.load_workbook(XLSX, data_only=True)["Hoja1 (2)"]
def fila(r):
    out = {}
    for c in ws[r][2:]:
        if c.value in (None, ""):
            continue
        lun, vie = ws.cell(3, c.column).value, ws.cell(4, c.column).value
        for s in map(int, re.findall(r"\d+", str(c.value))):
            a, b = out.get(s, (lun, vie))
            out[s] = (min(a, lun), max(b, vie))
    return out
ini, fin = fila(INICIO), fila(FIN)
with open(DATA / "gantt_fundaciones.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["sitio", "inicio", "fin"])
    for s in sorted(set(ini) & set(fin)):
        w.writerow([s, ini[s][0].date().isoformat(), fin[s][1].date().isoformat()])
print(len(casas), "casas;", len(set(ini) & set(fin)), "sitios con Gantt; sin Gantt:", sorted(set(range(1, 49)) - set(ini) - set(fin)))
