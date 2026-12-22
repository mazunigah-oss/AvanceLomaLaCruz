"""Programa de urbanización (Excel "Programa Urba LLC") -> data/programa_urbanizacion.json, solo lo planificado.

    python3 -I herramientas/programa_urbanizacion.py <programa.xlsx> data/programa_urbanizacion.json

Lee la hoja "PROGRAMA FLUJO (base)"; nunca "AVANCE (INGRESO)", que trae el avance real. De cada partida saca:
- items: los tramos (terrazas, estanques) que el programa marca con X, con las semanas marcadas y su largo;
- pct: % programado de la partida en cada semana, ponderado por monto UF (igual que la hoja "Programa Avance");
- linea: la línea en metros de la tubería (cantidad y % semanal), para contrastar con la suma de los tramos.
También deja en gantt_aguas_lluvias.csv (misma carpeta) las fechas de colectores y estanques: del lunes de la primera
semana marcada al viernes de la última.
Necesita openpyxl.
"""
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import openpyxl

HOJA = "PROGRAMA FLUJO (base)"
COL_SEM1, N_SEM = 13, 44                 # columna M = SEM 1
LUNES_SEM1 = date(2026, 6, 29)           # SEM 23 = lun 30 nov 2026 (confirmado por Fer)
# capítulo de la hoja base -> ítem y nombre del cuadro de partidas
PARTIDAS = {1: ("1.1", "Instalación de faenas"), 2: ("2.1", "Obras previas edificación"),
            3: ("3.1", "Movimiento de tierra en extensión"), 4: ("4.1", "Aguas servidas"),
            5: ("4.2", "Aguas lluvias"), 6: ("4.3", "Agua potable"), 7: ("4.4", "Gas"),
            8: ("4.5", "Electricidad MT y BT"), 9: ("4.6", "Alumbrado"), 10: ("4.7", "Telecomunicaciones"),
            11: ("4.8", "Citofonía"), 12: ("4.9", "Pavimentación"), 13: ("4.10", "Señalética y demarcación"),
            14: ("4.11", "Muros de contención")}
LINEA = {4: "Colector PVC", 5: "HDPE", 6: "Tubería HDPE"}


def extremo(t: str) -> str:
    """Extremo de un tramo de aguas lluvias con el código del plano: 14, 1D (decantadora), E2 (estanque), SUM."""
    n = re.search(r"\d+", t)
    if "stanque" in t:
        return "E" + n[0]
    if "ecantadora" in t:
        return "1D"
    return "sumidero triple" if "umidero" in t else n[0]


def item(cap: int, texto: str, cantidad, ids: set[str]) -> dict | None:
    t = " ".join(texto.split())
    if m := re.match(r"Terraza (\d+)$", t):
        return {"nombre": t, "unidad": "terraza", "cantidad": 1, "plano": []}
    if m := re.match(r"Estanque Retencion N° (\d+)$", t):
        return {"nombre": f"Estanque de retención N° {m[1]}", "unidad": "estanque", "cantidad": 1, "plano": [f"EST {m[1]}"]}
    if m := re.match(r"Tramo ALC CI (\w+) (?:a|-) (?:CI )?(\w+)$", t):
        a, b = m[1], m[2]
        plano = f"{a}-22(COLECTOR)" if b == "Colector" else f"{a}-{b}".upper()
        return {"nombre": f"C.I. {a} → " + ("colector" if b == "Colector" else "existente" if b == "Existente" else f"C.I. {b}"),
                "unidad": "m", "cantidad": cantidad, "plano": [plano]}
    if cap == 5 and t.startswith("C.I"):
        diam = re.findall(r"\d+(?=mm)", t)
        a, b = (extremo(x) for x in re.split(r" - ", re.sub(r"\s+D = .*$", "", t[3:]), maxsplit=1))
        plano = [i for i in (f"COL {a}-{b}", f"COL {b}-{a}", f"COL {a}-{b}Q", f"COL {a}-{b}V") if i in ids]
        ver = lambda e: ("C.I. 1 decantadora" if e == "1D" else f"estanque {e[1:]}" if e[0] == "E" else
                         e if e.startswith("s") else f"C.I. {e}")
        return {"nombre": f"{ver(a)} → {ver(b)} (D={' y '.join(diam)} mm)", "unidad": "m", "cantidad": cantidad, "plano": plano}
    if m := re.match(r"Nudo (\w+) - (\w+) D= (\d+)mm$", t):
        return {"nombre": f"Nudo {m[1]} → {m[2]} (D={m[3]} mm)", "unidad": "m", "cantidad": cantidad, "plano": []}
    if m := re.match(r"PK\s*-?\s*(\d+) al PK\s*-?\s*(\d+) (.+?) ?\((\d+) ?mts\)$", t):
        return {"nombre": f"{m[3]}, PK {m[1]} a {m[2]}", "unidad": "m", "cantidad": int(m[4]), "plano": []}
    return None


def gantt_aguas_lluvias(prog: dict) -> str:
    """CSV elemento, inicio, fin de los elementos de aguas lluvias que tienen semana en el programa."""
    lunes1 = date.fromisoformat(prog["lunes_semana_1"])
    filas = ["elemento,inicio,fin"]
    for i in next(p for p in prog["partidas"] if p["item"] == "4.2")["items"]:
        ini = lunes1 + timedelta(days=7 * (i["semanas"][0] - 1))
        fin = lunes1 + timedelta(days=7 * (i["semanas"][-1] - 1) + 4)
        filas += [f"{e},{ini},{fin}" for e in i["plano"]]
    return "\n".join(filas) + "\n"


def main(xlsx: str, salida: str):
    ws = openpyxl.load_workbook(xlsx, data_only=True)[HOJA]
    data = Path(salida).parent
    red_alc = json.loads((data / "alcantarillado.json").read_text(encoding="utf-8"))["tramos"]
    ids_alc = {t["id"].upper().replace(" ", "") for t in red_alc}
    ids_all = {e["id"] for e in json.loads((data / "aguas_lluvias.json").read_text(encoding="utf-8"))["elementos"]}
    partidas = {c: {"item": i, "nombre": n, "monto_uf": 0, "pct": [0.0] * N_SEM, "linea": None, "items": []}
                for c, (i, n) in PARTIDAS.items()}
    cap, sin_leer = 0, []
    for r in range(9, ws.max_row + 1):
        cod, texto = ws.cell(r, 3).value, ws.cell(r, 4).value
        if not isinstance(texto, str):
            continue
        sem = [ws.cell(r, COL_SEM1 + k).value for k in range(N_SEM)]
        monto = ws.cell(r, 8).value
        if cod is not None:
            if str(cod).strip().isdigit():                       # encabezado de capítulo
                cap = int(cod)
                partidas[cap]["monto_uf"] = round(monto, 2)
            elif ws.cell(r, 5).value:                            # línea con cantidad y % por semana
                p = partidas[cap]
                pct = [v if isinstance(v, (int, float)) else 0 for v in sem]
                p["pct"] = [a + monto * v / p["monto_uf"] for a, v in zip(p["pct"], pct)]
                if cap in LINEA and texto.startswith(LINEA[cap]):
                    p["linea"] = {"nombre": " ".join(re.split(r" \+ |,", texto)[0].split()), "cantidad": ws.cell(r, 6).value,
                                  "pct": [round(v, 6) for v in pct]}
            continue
        semanas = [k + 1 for k, v in enumerate(sem) if str(v).strip().upper() == "X"]
        if not cap or not semanas:
            continue
        it = item(cap, texto, ws.cell(r, 6).value, ids_all)
        if it is None:
            sin_leer.append((r, texto))
            continue
        previo = next((x for x in partidas[cap]["items"] if x["nombre"] == it["nombre"]), None)
        if previo:       # terrazas: aparecen en excavación y otra vez en rellenos controlados
            previo["semanas"] = sorted(set(previo["semanas"] + semanas))
        else:
            partidas[cap]["items"].append({**it, "semanas": semanas})
    for p in partidas.values():
        p["pct"] = [round(v, 6) for v in p["pct"]]
    if sin_leer:
        sys.exit(f"Filas con X que no se pudieron interpretar: {sin_leer}")
    for c, ids in ((4, ids_alc), (5, ids_all)):
        malos = [i["nombre"] for i in partidas[c]["items"] if not i["plano"] or not set(i["plano"]) <= ids]
        if malos:
            print("Sin ubicar en el plano:", malos)
    prog = {"programa": " ".join(re.sub(r"^[0-9a-f]{8}-", "", Path(xlsx).stem).replace("_", " ").split()),
            "lunes_semana_1": LUNES_SEM1.isoformat(), "semanas": N_SEM, "partidas": list(partidas.values())}
    Path(salida).write_text(json.dumps(prog, ensure_ascii=False, indent=1), encoding="utf-8")
    (data / "gantt_aguas_lluvias.csv").write_text(gantt_aguas_lluvias(prog), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])
