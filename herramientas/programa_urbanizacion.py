"""Programa de urbanización (Excel "Programa Urba LLC") -> data/programa_urbanizacion.json, solo lo planificado.

    python3 -I herramientas/programa_urbanizacion.py <programa.xlsx> data/programa_urbanizacion.json

Lee la hoja "PROGRAMA FLUJO (base)"; nunca "AVANCE (INGRESO)", que trae el avance real. De cada partida saca:
- items: los tramos (terrazas, estanques) que el programa marca con X, con las semanas marcadas y su largo;
- pct: % programado de la partida en cada semana, ponderado por monto UF (igual que la hoja "Programa Avance");
- termino: la semana en que termina la línea principal de la partida (LINEA_TERMINO) y la última de toda la partida;
- linea: la línea en metros de la tubería (cantidad y % semanal), para contrastar con la suma de los tramos.
Las líneas que dicen PROFORMA no se consideran (Fer, 23 dic 2026).
Dos reglas de Fer (22 dic 2026) completan lo que el programa no trae tramo por tramo:
- alcantarillado: los tramos intermedios que no están escritos toman la semana de la línea del programa a la que
  descargan aguas abajo;
- la línea "Cámara Especial albañilería" son los drenes de fondo de patio: se reparten según el orden constructivo,
  en proporción al % de cada semana.
Electricidad viene por calle y PK: cada zanja BT del plano ENEL (data/electricidad.json) toma las semanas del tramo de
calle donde cae su punto medio. La red MT y las acometidas llevan las semanas de su propia línea, de la primera a la
última. Las zanjas BT del acceso no tienen semana: el programa no nombra esa calle.
Los sumideros tampoco vienen uno por uno: todos llevan las semanas de su línea, de la primera a la última.
También deja en gantt_alcantarillado.csv, gantt_aguas_lluvias.csv y gantt_electricidad.csv (misma carpeta) las fechas de cada tramo o elemento:
del lunes de la primera semana marcada al viernes de la última.
Necesita openpyxl.
"""
import csv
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
# Confirmado por Fer (16 dic 2026): "CI 57 a CI 42" abarca los tramos sin línea propia desde la C.I. 46
ABARCA = {"57-42": ["46-47", "47-48", "48-49", "49-50", "52-53", "53-54", "54-55", "55-56", "56-57"]}
LINEA_DRENES = "Cámara Especial albañilería"
LINEA_SUMIDEROS = "Sumidero tipo S-3"
# ítem del programa -> elementos del plano ENEL que llevan las semanas de esa línea
LINEAS_ELEC = {"8.1.1": ("mt", "m de MT"), "8.2.3": ("acometida", "acometida")}
# Línea que define el término de cada partida. Fer indicó cuatro (23 dic 2026): movimiento de tierra (fila 16),
# alcantarillado (fila 125, relleno), aguas lluvias (fila 175, relleno) y el corte de pavimento (fila 333). En las demás se
# tomó el trabajo principal: la tubería, o la excavación con ductos donde los ductos van en la misma línea.
# Muros no lleva: se rige por su propia carta Gantt.
LINEA_TERMINO = {1: "1.1", 2: "2.1", 3: "3.1.2", 4: "4.3", 5: "5.4", 6: "6.4", 7: "7.2", 8: "8.2.1", 9: "9.1.1",
                 10: "10.1.1", 11: "11.1.1", 12: "12.1", 13: "13.2"}
LARGO_CALLE = 516.98                     # la calle principal es un anillo: el PK 516,98 es otra vez el 0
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


def tramos_intermedios(red: list[dict], items: list[dict]) -> list[dict]:
    """Tramos del plano que el programa no escribe: toman las semanas del primer tramo programado aguas abajo."""
    norm = lambda t: t["id"].upper().replace(" ", "")
    semanas = {pid: i["semanas"] for i in items for pid in i["plano"]}
    sale_de = {t["desde"]: t for t in red if "colector" not in t["id"]}
    out = []
    for t in red:
        if norm(t) in semanas:
            continue
        abarca = next((a for a, ts in ABARCA.items() if norm(t) in ts and a in semanas), None)
        sig, visto = next(x for x in red if norm(x) == abarca) if abarca else t, set()
        while sig and norm(sig) not in semanas and sig["id"] not in visto:
            visto.add(sig["id"])
            sig = sale_de.get(sig["hasta"])
        if sig and norm(sig) in semanas:
            out.append({"nombre": f"C.I. {t['desde']} → C.I. {t['hasta']} (intermedio)", "unidad": "m", "cantidad": t["largo"],
                        "plano": [norm(t)], "semanas": semanas[norm(sig)]})
    return out


def reparto_drenes(elementos: list[dict], orden: list[int], pct: list[float]) -> list[dict]:
    """Drenes en el orden constructivo de su sitio; cada uno va en la semana en que el % acumulado de la línea lo alcanza."""
    drenes = sorted((e for e in elementos if e["tipo"] == "dren"), key=lambda e: (orden.index(e["sitio"]), e["id"]))
    out, acum, sem = [], pct[0], 1
    for k, e in enumerate(drenes, 1):
        while acum < k / len(drenes) - 1e-9 and sem < len(pct):
            acum += pct[sem]
            sem += 1
        out.append({"nombre": e["nombre"], "unidad": "m de dren", "cantidad": e["largo"], "plano": [e["id"]], "semanas": [sem]})
    return out


def zanjas_de(nombre: str, red: list[dict]) -> list[str]:
    """Zanjas BT de un tramo de calle del programa ("Pasaje 4, PK 0 a 40"), según su punto medio."""
    calle, a, b = re.fullmatch(r"(.+), PK (\d+) a (\d+)", nombre).groups()
    a, b = sorted((int(a), int(b)))
    medio = lambda e: (e["pk"][0] + ((e["pk"][1] - e["pk"][0]) % LARGO_CALLE) / 2) % LARGO_CALLE
    return [e["id"] for e in red if e.get("calle") == calle and ("pk" not in e or a <= medio(e) < b)]


def gantt_csv(prog: dict, partida: str, columna: str) -> str:
    """CSV (tramo o elemento), inicio, fin de lo que tiene semana en el programa."""
    lunes1 = date.fromisoformat(prog["lunes_semana_1"])
    filas = [f"{columna},inicio,fin"]
    for i in next(p for p in prog["partidas"] if p["item"] == partida)["items"]:
        ini = lunes1 + timedelta(days=7 * (i["semanas"][0] - 1))
        fin = lunes1 + timedelta(days=7 * (i["semanas"][-1] - 1) + 4)
        filas += [f"{e},{ini},{fin}" for e in i["plano"]]
    return "\n".join(filas) + "\n"


def main(xlsx: str, salida: str):
    ws = openpyxl.load_workbook(xlsx, data_only=True)[HOJA]
    data = Path(salida).parent
    red_alc = json.loads((data / "alcantarillado.json").read_text(encoding="utf-8"))["tramos"]
    ids_alc = {t["id"].upper().replace(" ", "") for t in red_alc}
    red_all = json.loads((data / "aguas_lluvias.json").read_text(encoding="utf-8"))["elementos"]
    ids_all = {e["id"] for e in red_all}
    red_elec = json.loads((data / "electricidad.json").read_text(encoding="utf-8"))["elementos"]
    with open(data / "orden_constructivo.csv", encoding="utf-8") as f:
        orden = [int(r["sitio"]) for r in sorted(csv.DictReader(f), key=lambda r: int(r["orden"]))]
    partidas = {c: {"item": i, "nombre": n, "monto_uf": 0, "pct": [0.0] * N_SEM, "termino": None, "linea": None, "items": []}
                for c, (i, n) in PARTIDAS.items()}
    cap, sin_leer, lineas = 0, [], {c: [] for c in PARTIDAS}
    for r in range(9, ws.max_row + 1):
        cod, texto = ws.cell(r, 3).value, ws.cell(r, 4).value
        if not isinstance(texto, str):
            continue
        sem = [ws.cell(r, COL_SEM1 + k).value for k in range(N_SEM)]
        monto = ws.cell(r, 8).value
        if cod is not None:
            if str(cod).strip().isdigit():                       # encabezado de capítulo
                cap = int(cod)
                en_rellenos = False
            elif ws.cell(r, 5).value and "PROFORMA" not in texto.upper():   # línea con cantidad y % por semana
                p = partidas[cap]
                pct = [v if isinstance(v, (int, float)) else 0 for v in sem]
                lineas[cap].append({"item": str(cod).strip(), "fila": r, "nombre": " ".join(texto.split()), "monto": monto,
                                    "pct": pct})
                en_rellenos = en_rellenos or texto.startswith("Rellenos controlados")
                if cap == 5 and texto.startswith(LINEA_DRENES):
                    p["items"] += reparto_drenes(red_all, orden, pct)
                if cap == 5 and texto.startswith(LINEA_SUMIDEROS):
                    p["items"] += [{"nombre": e["nombre"], "unidad": "sumidero", "cantidad": 1, "plano": [e["id"]],
                                    "semanas": [k + 1 for k, v in enumerate(pct) if v]}
                                   for e in red_all if e["tipo"] == "sumidero"]
                if str(cod).strip() in LINEAS_ELEC:
                    tipo, unidad = LINEAS_ELEC[str(cod).strip()]
                    p["items"] += [{"nombre": e["nombre"], "unidad": unidad, "cantidad": e["largo"] if tipo == "mt" else 1,
                                    "plano": [e["id"]], "semanas": [k + 1 for k, v in enumerate(pct) if v]}
                                   for e in red_elec if e["tipo"] == tipo]
                if cap in LINEA and texto.startswith(LINEA[cap]):
                    p["linea"] = {"nombre": " ".join(re.split(r" \+ |,", texto)[0].split()), "cantidad": ws.cell(r, 6).value,
                                  "pct": [round(v, 6) for v in pct]}
            continue
        semanas = [k + 1 for k, v in enumerate(sem) if str(v).strip().upper() == "X"]
        if not cap or not semanas or (cap == 3 and en_rellenos):   # el término de cada sitio es el de su excavación
            continue
        it = item(cap, texto, ws.cell(r, 6).value, ids_all)
        if it is None:
            sin_leer.append((r, texto))
            continue
        if cap == 8:
            it["plano"] = zanjas_de(it["nombre"], red_elec)
        partidas[cap]["items"].append({**it, "semanas": semanas})
    ultima = lambda pct: max(k + 1 for k, v in enumerate(pct) if v)
    for c, p in partidas.items():
        p["monto_uf"] = round(sum(l["monto"] for l in lineas[c]), 2)
        p["pct"] = [round(sum(l["monto"] * l["pct"][k] for l in lineas[c]) / p["monto_uf"], 6) for k in range(N_SEM)]
        if c in LINEA_TERMINO:
            l = next(l for l in lineas[c] if l["item"] == LINEA_TERMINO[c])
            p["termino"] = {"linea": l["nombre"], "fila": l["fila"], "semana": ultima(l["pct"]),
                            "partida": max(ultima(x["pct"]) for x in lineas[c])}
    if sin_leer:
        sys.exit(f"Filas con X que no se pudieron interpretar: {sin_leer}")
    partidas[4]["items"] += tramos_intermedios(red_alc, partidas[4]["items"])
    partidas[4]["items"].sort(key=lambda i: i["semanas"])
    partidas[8]["items"].sort(key=lambda i: i["unidad"] != "m")        # primero las calles, como en las demás partidas
    for c, ids in ((4, ids_alc), (5, ids_all), (8, {e["id"] for e in red_elec})):
        malos = [i["nombre"] for i in partidas[c]["items"] if not i["plano"] or not set(i["plano"]) <= ids]
        if malos:
            print("Sin ubicar en el plano:", malos)
    prog = {"programa": " ".join(re.sub(r"^[0-9a-f]{8}-", "", Path(xlsx).stem).replace("_", " ").split()),
            "lunes_semana_1": LUNES_SEM1.isoformat(), "semanas": N_SEM, "partidas": list(partidas.values())}
    Path(salida).write_text(json.dumps(prog, ensure_ascii=False, indent=1), encoding="utf-8")
    (data / "gantt_aguas_lluvias.csv").write_text(gantt_csv(prog, "4.2", "elemento"), encoding="utf-8")
    (data / "gantt_electricidad.csv").write_text(gantt_csv(prog, "4.5", "elemento"), encoding="utf-8")
    (data / "gantt_alcantarillado.csv").write_text(gantt_csv(prog, "4.1", "tramo"), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])
