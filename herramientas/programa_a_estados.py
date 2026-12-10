"""Programa V5 (por orden constructivo) -> Gantt y estados por SITIO.
El orden se traduce a sitio comparando celda a celda con la Gantt anterior (que traía los números de sitio)."""
import csv, json, re, sys, collections, datetime as dt
import openpyxl
V5, OLD, MUROS, OUTDIR = sys.argv[1:5]
FECHA_PROG = dt.date(2026, 12, 6)          # fecha del programa
# Corte semanal (Fer, 10 dic 2026): lo cargado entre un viernes y el jueves siguiente cuenta para ese viernes,
# así que ningún estado real queda después del viernes de corte del programa.
CORTE = FECHA_PROG - dt.timedelta(days=(FECHA_PROG.weekday() - 4) % 7)
new = openpyxl.load_workbook(V5, data_only=True).worksheets[0]
old = openpyxl.load_workbook(OLD, data_only=True).worksheets[0]
num = lambda v: [int(x) for x in re.findall(r"\d+", str(v))]
def celdas(ws, r):
    return [(c.column, str(c.value).strip()) for c in ws[r][2:] if c.value not in (None, "") and re.search(r"\d", str(c.value))]
# 1) orden -> sitios
mapa = collections.defaultdict(collections.Counter)
for r in list(range(12, 24)) + list(range(26, 42)) + list(range(48, 76)):
    for (_, a), (_, b) in zip(celdas(old, r), celdas(new, r)):
        mapa[tuple(num(b))][tuple(sorted(num(a)))] += 1
orden_sitios = {}
for k, cnt in mapa.items():
    assert len(cnt) == 1, (k, cnt)
    orden_sitios[k] = list(next(iter(cnt)))
sitio_de_orden = {o: s for k, v in orden_sitios.items() for o, s in zip(k, v)} if False else None
def pct(c):
    f = c.fill; col = f.fgColor if f is not None and f.fill_type else None
    if col is None: return 0
    if (col.type == "rgb" and col.rgb == "FF66FF33") or (col.type == "theme" and col.theme == 8): return 100
    if (col.type == "rgb" and col.rgb == "FFFFFF00") or (col.type == "theme" and col.theme == 5): return 50
    return 0
def fila(r):
    out = {}
    for c in new[r][2:]:
        if c.value in (None, "") or not re.search(r"\d", str(c.value)): continue
        k = tuple(num(c.value))
        for s in orden_sitios[k]:
            out.setdefault(s, []).append((new.cell(3, c.column).value.date(), new.cell(4, c.column).value.date(), pct(c)))
    return out
FR = {"terrazas": (12, 23), "muros": (26, 41), "fundaciones": (52, 62)}
res = {}
for fr, (a, b) in FR.items():
    F = {r: fila(r) for r in range(a, b + 1)}
    d = {}
    for s in sorted(set(F[a]) | set(F[b])):
        ini = min(x[0] for x in F[a][s]); fin = max(x[1] for x in F[b][s])
        marc = [(r, x) for r in range(a, b + 1) for x in F[r].get(s, []) if x[2] > 0]
        listo = any(x[2] == 100 for x in F[b].get(s, []))
        estado = "Listo" if listo else "En proceso" if marc else "No iniciado"
        ev = []
        if marc:
            ev.append(("En proceso", min(min(x[0] for _, x in marc), CORTE)))
        if listo:
            ev.append(("Listo", min(max(x[1] for x in F[b][s] if x[2] == 100), CORTE)))
        d[s] = dict(inicio=ini, fin=fin, estado=estado, eventos=ev)
    res[fr] = d
# 2) archivos
out = lambda n: open(f"{OUTDIR}/{n}", "w", newline="")
S4 = dt.date(2026, 12, 8)   # sitio 4 no está en la Gantt: Fer pidió usar la fecha de hoy (terrazas y muros)
with out("gantt.csv") as f:
    w = csv.writer(f); w.writerow(["sitio", "terraza", "inicio", "fin"])
    for s in range(1, 49):
        g = res["terrazas"].get(s)
        for t in ("acceso", "living"):
            w.writerow([s, t, (g["inicio"] if g else S4).isoformat(), (g["fin"] if g else S4).isoformat()])
tramos = json.load(open(MUROS))["tramos"]
with out("gantt_muros.csv") as f:
    w = csv.writer(f); w.writerow(["tramo", "sitio", "inicio", "fin"])
    for t in tramos:
        if t["zona"] != "casa": continue
        g = res["muros"].get(t["sitio"])
        w.writerow([t["id"], t["sitio"], (g["inicio"] if g else S4).isoformat(), (g["fin"] if g else S4).isoformat()])
with out("gantt_fundaciones.csv") as f:
    w = csv.writer(f); w.writerow(["sitio", "inicio", "fin"])
    for s, g in sorted(res["fundaciones"].items()):
        w.writerow([s, g["inicio"].isoformat(), g["fin"].isoformat()])
REG, USR = "2026-12-10 00:00", "programa V5 (6 dic 2026)"
ev_t = [[s, t, e, f.isoformat(), REG, USR] for s, g in sorted(res["terrazas"].items()) for t in ("acceso", "living") for e, f in g["eventos"]]
ev_m = [[t["id"], e, f.isoformat(), REG, USR] for t in tramos if t["zona"] == "casa" for e, f in res["muros"].get(t["sitio"], {"eventos": []})["eventos"]]
ev_f = [[s, e, f.isoformat(), REG, USR] for s, g in sorted(res["fundaciones"].items()) for e, f in g["eventos"]]
json.dump(dict(terrazas=ev_t, muros=ev_m, fundaciones=ev_f,
               orden_sitios={"-".join(map(str, k)): v for k, v in sorted(orden_sitios.items())},
               resumen={fr: {s: g["estado"] for s, g in d.items()} for fr, d in res.items()}),
          open(f"{OUTDIR}/eventos.json", "w"), indent=0, default=str)
for fr, d in res.items():
    c = collections.defaultdict(list)
    for s, g in d.items(): c[g["estado"]].append(s)
    print(fr, {k: sorted(v) for k, v in c.items()})
print(len(ev_t), len(ev_m), len(ev_f), "eventos")
