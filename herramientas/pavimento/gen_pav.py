"""Calzadas del plano de pavimentación (Pav Urba.dxf) llevadas al plano de la app -> data/pavimento.json.

Los tramos son los mismos de la lámina "Avance y Proyección Corte PAV": la calle principal cada 20 m según el PK del
plano, los pasajes 1 a 6 y el acceso (calles de entrada y de salida).

- Ejes: capa EJE PAV de la lámina (X entre 356.120 y 356.400), que trae el PK escrito cada 20 m (C-CARR-ETIQ).
  La calle principal es un anillo de 516,98 m; su PK 0 no es el primer vértice del dibujo, se ubica con esos textos.
- Ancho: distancia del eje a la solera (PROY-SOLERA TIPO A).
- Paso al plano de la app: igual que en aguas_lluvias/gen_all.py, ajustando los deslindes (A-AREA-BNDY-OTLN), que en
  este DXF también están en una copia 500 m al este de la lámina.
Uso: python3 -I gen_pav.py "Pav Urba.dxf" ../../data        (unos 50 s: el DXF pesa 350 MB)
"""
import json
import re
import sys
from pathlib import Path

import ezdxf
import numpy as np
from ezdxf.path import make_path
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point
from shapely.ops import substring, unary_union

COPIA, LARGO_CALLE = 500.0, 516.98
lamina = lambda p: 356120 < p[0] < 356400 and 6309000 < p[1] < 6309230

msp = ezdxf.readfile(sys.argv[1]).modelspace()
data = Path(sys.argv[2])


def puntos(e):
    return [(p.x, p.y) for p in make_path(e).flattening(0.02)]


# --- registro: deslindes de la copia este contra los bordes de sitio de plano.json ---
plano = json.loads((data / "plano.json").read_text(encoding="utf-8"))["features"]
bordes = [f["geometry"]["coordinates"][0] for f in plano if f["properties"]["elemento"] == "sitio"]


def muestrear(lineas, paso):
    out = []
    for l in lineas:
        for a, b in zip(l[:-1], l[1:]):
            a, b = np.array(a), np.array(b)
            n = max(1, int(np.linalg.norm(b - a) / paso))
            out += [a + (b - a) * t for t in np.linspace(0, 1, n + 1)]
    return np.array(out)


A = muestrear([puntos(e) for e in msp.query('LINE ARC[layer=="A-AREA-BNDY-OTLN"]')], 0.3) - [COPIA, 0]
B = muestrear(bordes, 8)
arbol = cKDTree(B)
lo, hi, blo, bhi = np.percentile(A, 1, 0), np.percentile(A, 99, 0), np.percentile(B, 1, 0), np.percentile(B, 99, 0)
s, R = ((bhi - blo) / (hi - lo)).mean(), np.eye(2)
t = (blo + bhi) / 2 - s * (lo + hi) / 2
for it in range(80):
    dist, idx = arbol.query(s * A @ R.T + t)
    m = dist < (np.percentile(dist, 70) if it < 30 else min(30, np.percentile(dist, 90)))
    a, b = A[m] - A[m].mean(0), B[idx[m]] - B[idx[m]].mean(0)
    U, S, Vt = np.linalg.svd(a.T @ b)
    R = (U @ Vt).T
    s = S.sum() / (a ** 2).sum()
    t = B[idx[m]].mean(0) - s * R @ A[m].mean(0)
dist, _ = arbol.query(s * A @ R.T + t)
print(f"registro: {s:.3f} unidades/m, giro {np.degrees(np.arctan2(R[1, 0], R[0, 0])):.2f}°, error mediano {np.median(dist) / s:.2f} m")
xy = lambda P: [[round(float(x), 1), round(float(y), 1)] for x, y in s * np.asarray(P, float).reshape(-1, 2) @ R.T + t]

# --- ejes ---
ejes = [LineString(p) for e in msp.query('LWPOLYLINE LINE[layer=="EJE PAV"]') if lamina((p := puntos(e))[0])]
pk = [(int(re.sub(r"\\[^;]*;|[{}]", "", e.text)), Point(e.dxf.insert.x, e.dxf.insert.y))
      for e in msp.query('MTEXT[layer=="C-CARR-ETIQ"]')
      if lamina(e.dxf.insert) and re.sub(r"\\[^;]*;|[{}]", "", e.text).isdigit()]
anillo = max(ejes, key=lambda e: e.length)
assert abs(anillo.length - LARGO_CALLE) < 0.5, anillo.length
en_calle = [(v, anillo.project(p)) for v, p in pk if v and v % 20 == 0 and v > 40 and anillo.distance(p) < 1]
desfases = [(d - v) % anillo.length for v, d in en_calle]
inicio = float(np.median(desfases))
assert len(en_calle) >= 20 and max(abs(d - inicio) for d in desfases) < 1, desfases
print(f"PK 0 a {inicio:.2f} m del primer vértice; {len(en_calle)} PK del plano calzan (máx. {max(abs(d - inicio) for d in desfases):.2f} m)")
c = list(anillo.coords)
doble = LineString(c + c[1:])                       # dos vueltas, para cortar sin preocuparse del cierre
calle = lambda a, b: substring(doble, inicio + a, inicio + b)

soleras = unary_union([LineString(p) for e in msp.query('LWPOLYLINE[layer=="PROY-SOLERA TIPO A"]')
                       if len(p := puntos(e)) > 1 and lamina(p[0])])


def medio_ancho(eje):
    return float(np.median([soleras.distance(eje.interpolate(f, normalized=True)) for f in np.linspace(0.1, 0.9, 33)]))


ancho = medio_ancho(anillo)
calzada = anillo.buffer(ancho, cap_style="flat", join_style="mitre")
tramos = []


def agregar(id_, nombre, poligonos, eje, largo):
    centro = eje.interpolate(0.5, normalized=True)
    tramos.append({"id": id_, "nombre": nombre, "largo": round(largo, 2),
                   "poligonos": [xy(p.exterior.coords) for p in poligonos],
                   "centro": xy([(centro.x, centro.y)])[0]})


for a in range(0, 520, 20):
    b = min(a + 20, LARGO_CALLE)
    eje = calle(a, b)
    fin = f"{b:.2f}".replace(".", ",") if b % 20 else str(b)
    agregar(f"PK {a}-{fin}", f"Calle principal, PK {a} a {fin}", [eje.buffer(ancho, cap_style="flat", join_style="mitre")], eje, b - a)

# --- pasajes y acceso: el eje que pasa bajo cada nombre, desde el borde de la calle hasta el fin de sus soleras ---
nombres = {}
for e in msp.query('TEXT[layer=="PROY INT - NOMBRES PASAJES"]'):
    if lamina(e.dxf.insert) and (n := re.fullmatch(r"PASAJE (\d)", e.dxf.text)):
        nombres.setdefault(int(n[1]), []).append(Point(e.dxf.insert.x, e.dxf.insert.y))
assert sorted(nombres) == [1, 2, 3, 4, 5, 6], nombres
largos = [e for e in ejes if e.length > 30 and e is not anillo]


def cubrir(eje):
    """Calzada de un pasaje o acceso: su eje fuera de la calle principal, hasta donde llegan sus soleras."""
    fuera = eje.difference(calzada.buffer(0.05))
    if fuera.geom_type != "LineString":
        fuera = max(fuera.geoms, key=lambda g: g.length)
    w = medio_ancho(fuera)
    con = [x for x in np.linspace(0, fuera.length, int(fuera.length / 0.25))
           if soleras.distance(fuera.interpolate(x)) < w + 0.3]
    fuera = substring(fuera, min(con), max(con))
    w = medio_ancho(fuera)
    pol = fuera.buffer(w, cap_style="flat", join_style="mitre")
    # se alarga hacia la calle y se recorta contra ella, para que no quede una ranura en los cruces oblicuos
    largo = eje.intersection(unary_union([pol, calzada]).buffer(0.1))
    largo = largo if largo.geom_type == "LineString" else max(largo.geoms, key=lambda g: g.length)
    pol = largo.buffer(w, cap_style="flat", join_style="mitre").difference(calzada)
    if pol.geom_type != "Polygon":
        pol = max(pol.geoms, key=lambda g: g.area)
    return pol, fuera, w


libres = [e for e in largos if anillo.hausdorff_distance(e) > 15]
for n in range(1, 7):
    eje = min(libres, key=lambda e: (round(sum(e.distance(p) for p in nombres[n]), 0), -e.length))
    pol, fuera, w = cubrir(eje)
    print(f"Pasaje {n}: eje {eje.length:.1f} m, calzada {fuera.length:.1f} x {2 * w:.2f} m")
    agregar(f"Pasaje {n}", f"Pasaje {n}", [pol], fuera, fuera.length)

accesos = [e for e in libres if 356245 < e.centroid.x < 356272 and e.centroid.y < 6309050]
assert len(accesos) == 2, accesos
cub = [cubrir(e) for e in accesos]
print("Acceso:", [f"{f.length:.1f} x {2 * w:.2f} m" for _, f, w in cub])
agregar("Acceso", "Acceso", [p for p, _, _ in cub], max((f for _, f, _ in cub), key=lambda f: f.length), sum(f.length for _, f, _ in cub))

print(f"calle principal: ancho {2 * ancho:.2f} m; {len(tramos)} tramos")
(data / "pavimento.json").write_text(json.dumps({
    "fuente": "Pav Urba.dxf (planta de la lámina), llevada al plano de la app ajustando los deslindes",
    "tramos": tramos}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
