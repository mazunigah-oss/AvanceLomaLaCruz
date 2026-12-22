"""Programa de urbanización (Excel "Programa Urba LLC") -> data/movimiento_tierra.json, partida Movimiento de tierra.

    python3 -I herramientas/movimiento_tierra.py <programa.xlsx> data/movimiento_tierra.json

- lineas: las líneas en m³ del capítulo 3, con su % por semana planificado (hoja "PROGRAMA FLUJO (base)") y real
  (hoja "AVANCE (INGRESO)"). Los totales por semana son los mismos del informe semanal "REPROG LLC".
- terrazas: semana en que el programa excava y semana en que rellena cada terraza (terraza N = sitio N del plano).
- peso_excavacion: parte del monto del capítulo que corresponde a excavación; el resto es relleno.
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


def leer(ws) -> tuple[dict, dict, dict]:
    """Líneas en m³ por código, montos UF de los subcapítulos (3.1, 3.2) y semanas marcadas por terraza."""
    lineas, montos, terrazas = {}, {}, {}
    for r in range(9, ws.max_row + 1):
        cod, texto = str(ws.cell(r, 3).value or "").strip(), ws.cell(r, 4).value
        if cod.isdigit() and int(cod) > int(CAPITULO):
            break
        if not isinstance(texto, str):
            continue
        texto = " ".join(texto.split())
        if re.fullmatch(CAPITULO + r"\.\d", cod):
            montos[cod] = ws.cell(r, 8).value
        elif cod.startswith(CAPITULO + ".") and ws.cell(r, 5).value == "m3":
            lineas[cod] = {"nombre": texto, "m3": round(ws.cell(r, 6).value, 2),
                           "pct": [round(v, 6) if isinstance(v, (int, float)) else 0 for v in semanas(ws, r)]}
        elif m := re.fullmatch(r"Terraza (\d+)", texto):
            terrazas.setdefault(int(m[1]), []).extend(
                k + 1 for k, v in enumerate(semanas(ws, r)) if str(v).strip().upper() == "X")
    return lineas, montos, terrazas


def main(xlsx: str, salida: str):
    libro = openpyxl.load_workbook(xlsx, data_only=True)
    plan, montos, terrazas = leer(libro[BASE])
    real, _, _ = leer(libro[REAL])
    malas = [t for t, s in terrazas.items() if len(s) != 2]
    if malas or sorted(terrazas) != list(range(1, 49)):
        sys.exit(f"Se esperaban las terrazas 1 a 48 con una semana de excavación y una de relleno: {malas or sorted(terrazas)}")
    Path(salida).write_text(json.dumps({
        "programa": " ".join(re.sub(r"^[0-9a-f]{8}-", "", Path(xlsx).stem).replace("_", " ").split()),
        "lunes_semana_1": LUNES_SEM1.isoformat(),
        "semana_real": max(k + 1 for x in real.values() for k, v in enumerate(x["pct"]) if v),
        "peso_excavacion": round(montos["3.1"] / (montos["3.1"] + montos["3.2"]), 4),
        "lineas": [{"item": c, "nombre": x["nombre"], "m3": x["m3"], "plan": x["pct"], "real": real[c]["pct"]}
                   for c, x in plan.items()],
        "terrazas": [{"sitio": t, "excavacion": s[0], "relleno": s[1]} for t, s in sorted(terrazas.items())],
    }, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])
