"""Corte de pavimento por semana (Excel "Programa Urba LLC", línea 12.1) -> data/corte_pavimento_programa.json.

    python3 -I herramientas/pavimento/programa_corte.py <programa.xlsx> data/corte_pavimento_programa.json

plan y real son el % de cada semana en las hojas "PROGRAMA FLUJO (base)" y "AVANCE (INGRESO)". Los m³ son los de la hoja
de avance (los mismos de la lámina "Avance y Proyección Corte PAV"): la hoja base quedó con una cantidad antigua.
Necesita openpyxl.
"""
import json
import sys
from pathlib import Path

import openpyxl

COL_SEM1, N_SEM = 13, 44                 # columna M = SEM 1


def linea(ws) -> tuple[float, list[float]]:
    for r in range(9, ws.max_row + 1):
        if str(ws.cell(r, 3).value).strip() == "12.1" and str(ws.cell(r, 4).value).startswith("Escarpe"):
            pct = [ws.cell(r, COL_SEM1 + k).value for k in range(N_SEM)]
            return ws.cell(r, 6).value, [round(v, 6) if isinstance(v, (int, float)) else 0 for v in pct]
    sys.exit(f"No está la línea 12.1 en {ws.title}")


libro = openpyxl.load_workbook(open(sys.argv[1], "rb"), data_only=True)
_, plan = linea(libro["PROGRAMA FLUJO (base)"])
m3, real = linea(libro["AVANCE (INGRESO)"])
Path(sys.argv[2]).write_text(json.dumps({"lunes_semana_1": "2026-06-29", "m3": round(m3), "plan": plan, "real": real},
                                        ensure_ascii=False), encoding="utf-8")
print(f"{m3:.0f} m³; plan {sum(plan):.3f}, real {sum(real):.3f}")
