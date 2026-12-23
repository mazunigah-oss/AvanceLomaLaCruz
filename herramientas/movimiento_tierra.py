"""Programa de urbanización (Excel "Programa Urba LLC") -> data/movimiento_tierra.json, partida Movimiento de tierra.

    python3 -I herramientas/movimiento_tierra.py <programa.xlsx> data/movimiento_tierra.json

- lineas: las líneas en m³ del capítulo 3, con su % por semana planificado (hoja "PROGRAMA FLUJO (base)") y real
  (hoja "AVANCE (INGRESO)"). Los totales por semana son los mismos del informe semanal "REPROG LLC".
  Las líneas que dicen PROFORMA no se consideran, ni en lo planificado ni en lo real (Fer, 23 dic 2026).
- sitios: semana en que el programa excava y semana en que rellena cada sitio (el programa los llama "Terraza N").
- semana_real: última semana con avance real ingresado.
Necesita openpyxl.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

import openpyxl

BASE, REAL = "PROGRAMA FLUJO (base)", "AVANCE (INGRESO)"
COL_SEM1, N_SEM = 13, 44                 # columna M = SEM 1
LUNES_SEM1 = date(2026, 6, 29)
CAPITULO = "3"


def semanas(ws, fila: int) -> list:
    return [ws.cell(fila, COL_SEM1 + k).value for k in range(N_SEM)]


def leer(ws) -> tuple[dict, dict]:
    """Líneas en m³ por código y semanas marcadas por sitio."""
    lineas, sitios = {}, {}
    for r in range(9, ws.max_row + 1):
        cod, texto = str(ws.cell(r, 3).value or "").strip(), ws.cell(r, 4).value
        if cod.isdigit() and int(cod) > int(CAPITULO):
            break
        if not isinstance(texto, str):
            continue
        texto = " ".join(texto.split())
        if "PROFORMA" in texto.upper():
            continue
        if cod.startswith(CAPITULO + ".") and ws.cell(r, 5).value == "m3":
            lineas[cod] = {"nombre": texto, "m3": round(ws.cell(r, 6).value, 2),
                           "pct": [round(v, 6) if isinstance(v, (int, float)) else 0 for v in semanas(ws, r)]}
        elif m := re.fullmatch(r"Terraza (\d+)", texto):
            sitios.setdefault(int(m[1]), []).extend(
                k + 1 for k, v in enumerate(semanas(ws, r)) if str(v).strip().upper() == "X")
    return lineas, sitios


def main(xlsx: str, salida: str):
    libro = openpyxl.load_workbook(xlsx, data_only=True)
    plan, sitios = leer(libro[BASE])
    real, _ = leer(libro[REAL])
    malas = [t for t, s in sitios.items() if len(s) != 2]
    if malas or sorted(sitios) != list(range(1, 49)):
        sys.exit(f"Se esperaban los sitios 1 a 48 con una semana de excavación y una de relleno: {malas or sorted(sitios)}")
    Path(salida).write_text(json.dumps({
        "programa": " ".join(re.sub(r"^[0-9a-f]{8}-", "", Path(xlsx).stem).replace("_", " ").split()),
        "lunes_semana_1": LUNES_SEM1.isoformat(),
        "semana_real": max(k + 1 for x in real.values() for k, v in enumerate(x["pct"]) if v),
        "lineas": [{"item": c, "nombre": x["nombre"], "m3": x["m3"], "plan": x["pct"], "real": real[c]["pct"]}
                   for c, x in plan.items()],
        "sitios": [{"sitio": t, "excavacion": s[0], "relleno": s[1]} for t, s in sorted(sitios.items())],
    }, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])
