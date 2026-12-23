"""Plano único de la página, desde LLC_Plano_dashboard_simple.dxf (el plano de Fer):
  data/plano.json     sitios y terrazas (acceso, living, fondo de patio)
  data/casas.json     planta de cada casa
  data/contexto.json  calles/contexto, edificios ED-1 y ED-2 y posición de los números de sitio
  data/muros.json     tramos de muro de DashboardMuros (con las correcciones ya hechas) llevados a este plano:
                      se ajusta una transformación afín para que calcen con los deslindes y luego cada
                      punto a menos de 20 del deslinde se pega a él (los muros interiores quedan igual).
                      Si un muro entre dos sitios queda lejos de todo deslinde (25-43, porque ese deslinde
                      cambió), se dibuja sobre el deslinde común con el corte casa/patio de DashboardMuros.
Coordenadas = DXF / 10 (las mismas que usaba la página).
Uso: python herramientas/plano_unico.py <LLC_Plano_dashboard_simple.dxf> <muros de referencia .json>
El sitio 25 no usa las terrazas del DXF (Fer: están mal dibujadas) sino las que definió el 8 dic 2026; ver TERRAZAS_25.
(la referencia es el data/muros.json que generaba herramientas/muros_desde_github.py)"""
import json, sys
from collections import defaultdict
from pathlib import Path
import ezdxf, numpy as np
from shapely.geometry import LineString, MultiLineString, Point, Polygon
from shapely.ops import linemerge, nearest_points, split, substring, unary_union
from shapely.validation import make_valid

PLANO, MUROS_REF = sys.argv[1:3]
AQUI = Path(__file__).resolve().parent
DATA = AQUI.parent / "data"
r1 = lambda P: [[round(float(x), 1), round(float(y), 1)] for x, y in P]

m = ezdxf.readfile(PLANO).modelspace()
tipo_ant = {f["properties"]["sitio"]: f["properties"]["tipo"]
            for f in json.loads((DATA / "plano.json").read_text())["features"] if f["properties"]["elemento"] == "sitio"}
NOM = {"ACCESO": "acceso", "LIVING": "living", "PATIO": "fondo_patio"}
# Sitio 25: acceso en la punta oeste junto a la calle curva, living en la franja sur y fondo de patio al norte.
# Cortes (coordenadas de la página, alargados fuera del sitio): el que separa el acceso y el que separa living y patio.
TERRAZAS_25 = {"acceso": [(68587.0, 17786.0), (68640.0, 17171.0)], "living": [(67900.0, 17490.4), (69800.0, 17671.8)]}

def terrazas_25(sitio):
    """parte el sitio con los dos cortes: acceso = lado oeste del primero; del resto, living = lado sur del segundo"""
    oeste, este = sorted(split(sitio, LineString(TERRAZAS_25["acceso"])).geoms, key=lambda g: g.centroid.x)
    sur, norte = sorted(split(este, LineString(TERRAZAS_25["living"])).geoms, key=lambda g: g.centroid.y)
    return {"acceso": oeste, "living": sur, "fondo_patio": norte}

feats, casas, contexto, edificios, numeros = [], [], [], [], []
sit, ter = {}, defaultdict(dict)
for e in m:
    L = e.dxf.layer
    if e.dxftype() == "TEXT":
        if L == "NUMEROS" and e.dxf.text.strip().isdigit():
            numeros.append({"sitio": int(e.dxf.text), "x": round(e.dxf.insert.x / 10, 1), "y": round(e.dxf.insert.y / 10, 1)})
        continue
    if e.dxftype() != "LWPOLYLINE":
        continue
    P = np.array(list(e.get_points("xy")))[:, :2] / 10
    if e.closed:
        P = np.vstack([P, P[:1]])
    if L.startswith("SITIO_"):
        p = L.split("_"); s = int(p[1]); el = "sitio" if len(p) == 2 else NOM[p[2]]
        feats.append({"type": "Feature", "properties": {"sitio": s, "elemento": el, "tipo": tipo_ant.get(s, "")},
                      "geometry": {"type": "Polygon", "coordinates": [r1(P)]}})
        g = make_valid(Polygon(P))
        if el == "sitio": sit[s] = g
        else: ter[s][el] = g
    elif L.startswith("CASA_"):
        casas.append({"sitio": int(L[5:]), "puntos": r1(P)})
    elif L == "CONTEXTO":
        contexto.append(r1(P))
    elif L.startswith("ED"):
        edificios.append({"nombre": L, "puntos": r1(P)})
for el, g in terrazas_25(sit[25]).items():
    ter[25][el] = g
    f = next(f for f in feats if f["properties"]["sitio"] == 25 and f["properties"]["elemento"] == el)
    f["geometry"]["coordinates"] = [r1(g.exterior.coords)]
feats.sort(key=lambda f: (f["properties"]["sitio"], f["properties"]["elemento"]))
casas.sort(key=lambda c: c["sitio"])
(DATA / "plano.json").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")))
(DATA / "casas.json").write_text(json.dumps({"casas": casas}, separators=(",", ":")))
(DATA / "contexto.json").write_text(json.dumps({"contexto": contexto, "edificios": edificios,
                                                "numeros": sorted(numeros, key=lambda n: n["sitio"])}, separators=(",", ":")))

# ---------- muros ----------
def lineas(g):
    if g.is_empty: return []
    if isinstance(g, LineString): return [g]
    if isinstance(g, MultiLineString): return list(g.geoms)
    return [x for x in getattr(g, "geoms", []) if isinstance(x, LineString)]
# Tramos de DashboardMuros ya llevados a coordenadas de la página, con las correcciones pedidas por Fer
# (herramientas/muros_desde_github.py): se usan como referencia para ubicar cada tramo en este plano.
ref_tramos = json.loads(Path(MUROS_REF).read_text())["tramos"]

def comun_de(a, b):
    return sit[a].boundary.intersection(sit[b].buffer(3))

# Ese plano de DashboardMuros quedó con ~5 % menos de escala que el de Fer: se ajusta una transformación afín
# que lleva los muros entre dos sitios a su deslinde común (puntos más cercanos, iterando y sin los extremos).
src, dest = [], []
for t in ref_tramos:
    ks = [int(x) for x in t["muro"].split("-")]
    if len(ks) == 2 and not comun_de(*ks).is_empty:
        for P in t["partes"]:
            ls = LineString(P); n = max(2, int(ls.length / 10))
            src += [ls.interpolate(i / (n - 1), normalized=True).coords[0] for i in range(n)]; dest += [comun_de(*ks)] * n
src = np.array(src); A = np.eye(3)
for _ in range(30):
    S = (np.c_[src, np.ones(len(src))] @ A)[:, :2]
    Y = np.array([nearest_points(g, Point(q))[0].coords[0] for g, q in zip(dest, S)])
    d = np.linalg.norm(Y - S, axis=1); ok = d < max(np.percentile(d, 85), 5)
    A = np.c_[np.linalg.lstsq(np.c_[src[ok], np.ones(ok.sum())], Y[ok], rcond=None)[0], [0, 0, 1]]
print("ajuste DashboardMuros -> plano: distancia mediana", round(float(np.median(d)), 1))

ref = defaultdict(list); zonas = defaultdict(set)
for t in ref_tramos:
    ref[(t["muro"], t["zona"])] += [(np.c_[np.array(P), np.ones(len(P))] @ A)[:, :2] for P in t["partes"] if len(P) > 1]
    zonas[t["muro"]].add(t["zona"])

bordes = unary_union([g.boundary for g in sit.values()])

def ajustar(P, tol=20, paso=3):
    """densifica el tramo y lleva al deslinde más cercano los puntos que están a menos de tol de él
    (los muros interiores, entre terrazas, quedan donde los dibuja DashboardMuros)"""
    ls = LineString(P); n = max(2, int(ls.length / paso) + 1)
    out = []
    for i in range(n):
        q = ls.interpolate(i / (n - 1), normalized=True)
        if bordes.distance(q) < tol:
            q = nearest_points(bordes, q)[0]
        out.append(q.coords[0])
    g = LineString(out).simplify(0.4)
    return r1(list(g.coords)) if g.length > 3 else None

def en_borde(partes):
    """fracción del tramo que va sobre algún deslinde de este plano"""
    pts = [q for P in partes for ls in [LineString(P)] for q in (ls.interpolate(i / 20, normalized=True) for i in range(21))]
    return np.mean([bordes.distance(q) < 2 for q in pts]) if pts else 0

def por_proyeccion(muro, a, b):
    """el muro de DashboardMuros cae lejos del deslinde común (ese deslinde cambió en el plano de Fer):
    se dibuja sobre todo el deslinde común, cortando casa/patio donde DashboardMuros pasa de una zona a otra"""
    ln = max(lineas(comun_de(a, b)), key=lambda l: l.length)
    d = {z: [ln.project(Point(q)) for P in ref[(muro, z)] for q in P] for z in zonas[muro]}
    if len(d) == 1:
        return {z: [r1(list(ln.coords))] for z in d}
    if np.median(d["casa"]) < np.median(d["patio"]): ini, fin = "casa", "patio"
    else: ini, fin = "patio", "casa"
    corte = (np.percentile(d[ini], 90) + np.percentile(d[fin], 10)) / 2
    return {ini: [r1(list(substring(ln, 0, corte).coords))], fin: [r1(list(substring(ln, corte, ln.length).coords))]}

tramos = []
for muro in sorted(zonas):
    ks = [int(x) for x in muro.split("-")]
    partes = {z: [q for q in (ajustar(P) for P in ref[(muro, z)]) if q] for z in zonas[muro]}
    if len(ks) == 2 and max(en_borde(v) for v in partes.values()) < 0.3:
        print("  muro", muro, "fuera de los deslindes de este plano: va por el deslinde común")
        partes = por_proyeccion(muro, *ks)
    for z in sorted(zonas[muro]):
        tramos.append({"id": f"{muro}/{z[0].upper()}", "muro": muro, "zona": z, "sitio": min(ks), "partes": partes[z]})
vacios = [t["id"] for t in tramos if not t["partes"]]
(DATA / "muros.json").write_text(json.dumps({"fuente": "DashboardMuros sobre LLC_Plano_dashboard_simple", "tramos": tramos},
                                            separators=(",", ":")))
print(len(feats), "polígonos;", len(casas), "casas;", len(contexto), "líneas de contexto;", len(numeros), "números;",
      len(tramos), "tramos de muro; sin dibujo:", vacios)
