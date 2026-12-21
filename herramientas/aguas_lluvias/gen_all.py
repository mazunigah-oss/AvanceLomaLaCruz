"""Drenes de fondo de patio (aguas lluvias) del plano all_rev16.pdf llevados al plano de la app -> data/aguas_lluvias.json.

1. Lee los trazos del PDF (pymupdf): las líneas verdes son los deslindes de sitio; el achurado azul (relleno 0,0.5,1)
   es el dren con su caja de retención; el rojo son colectores y tuberías.
2. Ajusta una similitud PDF -> plano (ICP de los deslindes verdes contra los bordes de sitio de plano.json).
3. Agrupa el achurado azul en piezas conectadas: las largas son drenes, las de ~1,3 m son cajas de retención
   y lo que cae en la calle (estanques, nube de revisión, tubería de descarga) se descarta.
4. Cada dren se asigna al sitio más cercano y se dibuja sobre el borde de ese sitio, entre los extremos del dren.
Uso: python3 -I gen_all.py all_rev16.pdf ../../data
"""
import json, sys
from pathlib import Path

import numpy as np
import pymupdf
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.ops import substring, unary_union

pdf, data = sys.argv[1], Path(sys.argv[2])
UNID_M = 24.37   # unidades del plano por metro (mismo factor que alcantarillado)
GRIS = lambda c: tuple(round(v, 2) for v in (c or ()))

page = pymupdf.open(pdf)[0]
dibujos = page.get_drawings()


def polilineas(d):
    out, cur = [], []
    for it in d["items"]:
        if it[0] != "l":
            continue
        a, b = (it[1].y, it[1].x), (it[2].y, it[2].x)     # (y, x): la lámina está girada 90°
        if cur and np.allclose(cur[-1], a):
            cur.append(b)
        else:
            if cur:
                out.append(cur)
            cur = [a, b]
    if cur:
        out.append(cur)
    return out


def muestrear(lineas, paso):
    pts = []
    for l in lineas:
        for a, b in zip(l[:-1], l[1:]):
            a, b = np.array(a), np.array(b)
            n = max(1, int(np.linalg.norm(b - a) / paso))
            pts += [a + (b - a) * t for t in np.linspace(0, 1, n + 1)]
    return np.array(pts)


# --- 1-2. registro PDF -> plano ---
plano = json.loads((data / "plano.json").read_text(encoding="utf-8"))["features"]
sitios = {f["properties"]["sitio"]: Polygon(f["geometry"]["coordinates"][0]) for f in plano
          if f["properties"]["elemento"] == "sitio"}
A = muestrear([l for d in dibujos if d["type"] == "s" and GRIS(d["color"]) == (0.0, 1.0, 0.0) for l in polilineas(d)], 1.5)
B = muestrear([list(p.exterior.coords) for p in sitios.values()], 8)
arbol = cKDTree(B)
lo, hi = np.percentile(A, 1, 0), np.percentile(A, 99, 0)
blo, bhi = np.percentile(B, 1, 0), np.percentile(B, 99, 0)
s, R = ((bhi - blo) / (hi - lo)).mean(), np.eye(2)
t = (blo + bhi) / 2 - s * (lo + hi) / 2
for it in range(80):
    X = s * A @ R.T + t
    dist, idx = arbol.query(X)
    m = dist < (np.percentile(dist, 70) if it < 30 else min(30, np.percentile(dist, 90)))
    a, b = A[m] - A[m].mean(0), B[idx[m]] - B[idx[m]].mean(0)
    U, S, Vt = np.linalg.svd(a.T @ b)
    R = (U @ Vt).T
    s = S.sum() / (a ** 2).sum()
    t = B[idx[m]].mean(0) - s * R @ A[m].mean(0)
dist, _ = arbol.query(s * A @ R.T + t)
print(f"registro: escala {s:.4f}, giro {np.degrees(np.arctan2(R[1, 0], R[0, 0])):.2f}°, error mediano {np.median(dist):.1f}")
T = lambda P: s * np.asarray(P) @ R.T + t

# --- 3. achurado azul ---
P = T(muestrear([l for d in dibujos if d["type"] == "f" and GRIS(d["fill"]) == (0.0, 0.5, 1.0) for l in polilineas(d)], 1e9))
pares = cKDTree(P).query_pairs(12, output_type="ndarray")
n = len(P)
_, lab = connected_components(coo_matrix((np.ones(len(pares)), (pares[:, 0], pares[:, 1])), shape=(n, n)), directed=False)

lotes = unary_union(list(sitios.values())).buffer(30)
drenes, cajas = {}, []
for c in np.unique(lab):
    Q = P[lab == c]
    if len(Q) < 20:
        continue
    largo = np.hypot(*np.ptp(Q, 0))
    # los drenes van dentro de los sitios, junto al deslinde; lo que cae en la calle (estanques, la nube de revisión
    # y la tubería de descarga junto al sitio 8) no es dren
    if np.mean([lotes.contains(Point(q)) for q in Q[::4]]) < 0.95:
        continue
    if largo < 60:                                   # caja de retención
        cajas.append(Q.mean(0))
        continue
    # punto a punto al sitio que lo contiene (el dren va por dentro del sitio, junto al deslinde) o, si cae justo
    # fuera, al de borde más cercano; así se separan los drenes que siguen de un sitio al otro (31-32)
    por_sitio = {}
    for q in Q:
        p = Point(q)
        k = next((k for k, v in sitios.items() if v.contains(p)), None)
        if k is None:
            k = min(sitios, key=lambda k: sitios[k].exterior.distance(p))
        if sitios[k].exterior.distance(p) < 40:
            por_sitio.setdefault(k, []).append(q)
    for k, pts in por_sitio.items():
        if len(pts) > 40:
            drenes.setdefault(k, []).extend(pts)

# --- 4. trazo de cada dren sobre el borde de su sitio ---
salida = []
for k in sorted(drenes):
    anillo = sitios[k].exterior
    L = anillo.length
    pos = np.sort([anillo.project(Point(q)) for q in drenes[k]])
    saltos = np.diff(np.r_[pos, pos[0] + L])
    i = int(np.argmax(saltos))                       # el tramo sin dren es el salto más grande del anillo
    ini, fin = pos[(i + 1) % len(pos)], pos[i]
    if fin < ini:                                    # el dren cruza el inicio del anillo
        linea = list(substring(anillo, ini, L).coords) + list(substring(anillo, 0, fin).coords)[1:]
    else:
        linea = list(substring(anillo, ini, fin).coords)
    # quita los remates cortos que doblan por el deslinde lateral (el dren llega a la esquina con su caja)
    def giro(a, b, c):
        u, v = np.subtract(b, a), np.subtract(c, b)
        return np.degrees(np.arccos(np.clip(u @ v / (np.linalg.norm(u) * np.linalg.norm(v) + 1e-9), -1, 1)))
    while len(linea) > 2 and np.hypot(*np.subtract(linea[1], linea[0])) < 100 and giro(*linea[:3]) > 40:
        linea = linea[1:]
    while len(linea) > 2 and np.hypot(*np.subtract(linea[-1], linea[-2])) < 100 and giro(*linea[-3:]) > 40:
        linea = linea[:-1]
    ls = LineString(linea)
    caja = min(cajas, key=lambda c: ls.distance(Point(c)))
    if ls.distance(Point(caja)) > 120:
        caja = None
    salida.append({"sitio": k, "largo": round(ls.length / UNID_M, 1),
                   "partes": [[[round(x, 1), round(y, 1)] for x, y in linea]],
                   "caja": None if caja is None else [round(float(caja[0]), 1), round(float(caja[1]), 1)]})
    print(k, salida[-1]["largo"], "m", "caja" if caja is not None else "SIN CAJA")

# colectores (rojo) y estanques (contorno azul claro) como referencia, sin estado; sin la simbología de la lámina
obra = lotes.buffer(400)
texto = unary_union([sitios[k] for k in (1, 2, 3, 4)]).buffer(150)   # leyenda "Servidumbre estacionamientos de visita"
dentro = lambda l: obra.contains(Point(l[0])) and not texto.contains(Point(l[0]))
rojo = [T(l).round(1).tolist() for d in dibujos if GRIS(d.get("fill")) == (1.0, 0.0, 0.0) or GRIS(d.get("color")) == (1.0, 0.0, 0.0)
        for l in polilineas(d) if dentro(T(l))]
est = [T(l).round(1).tolist() for d in dibujos if d["type"] == "s" and GRIS(d["color"]) == (0.0, 0.5, 1.0)
       for l in polilineas(d) if dentro(T(l))]
json.dump({"fuente": "all_rev16.pdf (proyecto de aguas lluvias, rev 16), llevado al plano de la app con una similitud "
                     "ajustada a los deslindes de sitio",
           "drenes": salida, "colectores": rojo, "estanques": est},
          open(data / "aguas_lluvias.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(len(salida), "drenes,", round(sum(d["largo"] for d in salida), 1), "m")
