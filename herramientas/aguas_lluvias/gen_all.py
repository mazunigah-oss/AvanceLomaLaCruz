"""Red de aguas lluvias (plano all_REV16) llevada al plano de la app -> data/aguas_lluvias.json.

Fuente: all_REV16.dxf (el PDF all_rev16 de la lámina es lo oficial; el DXF es el mismo dibujo y trae las medidas exactas).
El DXF tiene la planta repetida: la copia de la lámina (X entre 356.000 y 356.450) trae la red completa y la copia
500 m al este trae los deslindes de sitio (A-AREA-BNDY-OTLN). Se registra la copia de deslindes contra plano.json
(ICP, similitud) y se aplica a la copia de la lámina corrida 500 m.

Elementos (cada uno con su estado en la app):
  - dren:      drenaje de fondo de patio (00_S2_All ext_Zanja, rectángulo de 0,41 m de ancho), uno por sitio, con su caja
  - colector:  tramo de colector (00_All ext_Colector) entre cámaras (00_All ext_Camara) o hasta un estanque,
               nombrado en el sentido del escurrimiento (de mayor a menor cota de radier)
  - estanque:  estanque de retención (00_S2_All ext_Zanja, rectángulo de 28,6 x 2,5 m), N°1 a N°4
  - sumidero:  sumidero doble S3 (00_S2_All ext_Sumidero) con su descarga (00_All ext_Descarga sum) a la cámara
Uso: python3 -I gen_all.py all_REV16.dxf ../../data
"""
import json, re, sys
from pathlib import Path

import ezdxf
import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point, Polygon

dxf, data = sys.argv[1], Path(sys.argv[2])
COPIA = 500.0                                   # la copia con deslindes está 500 m al este de la lámina
lamina = lambda p: 356000 < p[0] < 356450
msp = ezdxf.readfile(dxf).modelspace()


def mtext(e):
    t = e.context.mtext.default_content if e.dxftype() == "MULTILEADER" else e.text
    t = re.sub(r"\\[WC][^;]*;|[{}]", "", t).replace("^J", "\\P")
    return [s.strip() for s in t.split("\\P")]


def flecha(e):
    """Punto donde apunta la flecha del multileader."""
    for lr in e.context.leaders:
        for ll in lr.lines:
            if ll.vertices:
                return np.array(ll.vertices[0])[:2]
    return np.array(e.context.mtext.insert)[:2]


# --- registro: deslindes de la copia este contra los bordes de sitio de plano.json ---
plano = json.loads((data / "plano.json").read_text(encoding="utf-8"))["features"]
sitios = {f["properties"]["sitio"]: Polygon(f["geometry"]["coordinates"][0]) for f in plano
          if f["properties"]["elemento"] == "sitio"}


def muestrear(lineas, paso):
    out = []
    for l in lineas:
        for a, b in zip(l[:-1], l[1:]):
            a, b = np.array(a), np.array(b)
            n = max(1, int(np.linalg.norm(b - a) / paso))
            out += [a + (b - a) * t for t in np.linspace(0, 1, n + 1)]
    return np.array(out)


A = muestrear([[tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]] for e in msp.query('LINE[layer=="A-AREA-BNDY-OTLN"]')]
              + [[(p.x, p.y) for p in e.flattening(0.05)] for e in msp.query('ARC[layer=="A-AREA-BNDY-OTLN"]')], 0.3)
A -= [COPIA, 0]
B = muestrear([list(p.exterior.coords) for p in sitios.values()], 8)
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
T = lambda P: s * np.asarray(P, float).reshape(-1, 2) @ R.T + t
xy = lambda P: [[round(float(x), 1), round(float(y), 1)] for x, y in T(P)]

# --- textos de la lámina ---
etiquetas = [(flecha(e), mtext(e)) for e in msp.query("MULTILEADER") if lamina(e.context.mtext.insert)]

# --- cámaras ---
camaras = []
for e in msp.query('INSERT[layer=="00_All ext_Camara"]'):
    p = np.array(e.dxf.insert)[:2]
    if lamina(p):
        camaras.append({"p": p})
for p, txt in etiquetas:
    m = re.match(r"CAMARA INSP\. N°\s*(\w+)( DECANTADORA)?", txt[0])
    if not m:
        continue
    c = min(camaras, key=lambda c: np.hypot(*(c["p"] - p)))
    if np.hypot(*(c["p"] - p)) > 2:
        continue
    c["ci"] = str(int(m.group(1))) + (" decantadora" if m.group(2) else "") if m.group(1).isdigit() else m.group(1)
    num = lambda k: (re.search(k + r"\s*=\s*([\d.]+)", " ".join(txt)) or [None, None])[1]
    c["cota_tapa"], c["cota_radier"] = num("CA"), num(r"CRs1?")
    c["altura"] = num(r"H Total")
sin = [c for c in camaras if "ci" not in c]
assert not sin, f"cámaras sin número: {sin}"

# --- estanques ---
zanjas = [np.array([(p[0], p[1]) for p in e.get_points()]) for e in msp.query('LWPOLYLINE[layer=="00_S2_All ext_Zanja"]')]
zanjas = [z for z in zanjas if lamina(z[0])]
lados = lambda z: np.hypot(*np.diff(np.vstack([z, z[:1]]), axis=0).T)
estanques = [z for z in zanjas if lados(z).min() > 2]
est = []
for z in estanques:
    pol = Polygon(z)
    n = next(re.search(r"N°(\d)", txt[0]).group(1) for p, txt in etiquetas
             if txt[0].startswith("ESTANQUE RETENCION") and pol.buffer(1).contains(Point(p)))
    est.append({"n": n, "pol": pol, "z": z})
est.sort(key=lambda e: e["n"])

# --- drenes de fondo de patio y cajas ---
def eje(z):
    """Línea central de un rectángulo angosto (puede tener un quiebre): une los puntos medios de los lados."""
    L = lados(z)
    cortos = [i for i in range(len(z)) if L[i] < 1]
    i, k = cortos[0], cortos[1]
    n = len(z)
    v = np.roll(z, -i, axis=0)
    k = (k - i) % n
    c1, c2 = v[1:k + 1], np.vstack([v[0], v[k + 1:][::-1]])
    assert len(c1) == len(c2), (len(c1), len(c2))
    return (c1 + c2) / 2


def sitio_de(linea):
    """Sitio que tiene el dren: el que contiene su punto medio o, si cae justo fuera, el de borde más cercano."""
    p = Point(linea.interpolate(0.5, normalized=True))
    return next((k for k, v in sitios.items() if v.contains(p)),
                min(sitios, key=lambda k: sitios[k].exterior.distance(p)))


cajas = [Polygon(z).centroid for z in zanjas if lados(z).max() < 1.5]
drenes = []
for z in zanjas:
    if lados(z).min() < 1 and lados(z).max() > 5:
        c = eje(z)
        linea = LineString(T(c))
        caja = min(cajas, key=lambda q: LineString(c).distance(q))
        drenes.append({"sitio": sitio_de(linea), "largo": round(LineString(c).length, 1), "partes": [xy(c)],
                       "caja": xy([caja.x, caja.y])[0] if LineString(c).distance(caja) < 3 else None})
print(len(drenes), "drenes,", len(cajas), "cajas")

# --- colectores ---
def nodo(p):
    """Cámara o estanque en el extremo de un tramo."""
    c = min(camaras, key=lambda c: np.hypot(*(c["p"] - p)))
    if np.hypot(*(c["p"] - p)) < 1.5:
        return ("ci", c)
    e = min(est, key=lambda e: e["pol"].distance(Point(p)))
    if e["pol"].distance(Point(p)) < 1.5:
        return ("est", e)
    return None


nombre_nodo = lambda n: f"C.I. {n[1]['ci']}" if n[0] == "ci" else f"Estanque N°{n[1]['n']}"
cota = lambda n: float(n[1]["cota_radier"] or 0) if n[0] == "ci" else 842.65   # CRs estanque = 842.65 (lámina)
tuberias = {}   # 01 decantadora -> 18: descarga de caudal controlado (D100) y vertedero de seguridad (D450)
for p, txt in etiquetas:
    if txt[0].startswith("TUBERIA DE VERTEDERO"):
        tuberias["vertedero de seguridad D=450 mm"] = p
    elif txt[0].startswith("TUBERIA DESCARGA"):
        tuberias["descarga caudal controlado D=100 mm"] = p
colectores, vistos = [], {}
for e in msp.query('LWPOLYLINE[layer=="00_All ext_Colector"]'):
    P = np.array([(q[0], q[1]) for q in e.get_points()])
    if not lamina(P[0]) or e.dxf.get("const_width", 0) < 0.15:
        continue
    a, b = nodo(P[0]), nodo(P[-1])
    if not a or not b or a[1] is b[1]:
        continue                                 # flechas de escurrimiento y remates
    if cota(a) < cota(b):
        a, b, P = b, a, P[::-1]
    nombre = f"{nombre_nodo(a)} → {nombre_nodo(b)}"
    if nombre in vistos:                         # dos tuberías entre las mismas cámaras
        linea = LineString(P)
        detalle = min(tuberias, key=lambda k: linea.distance(Point(tuberias[k])))
        otro = vistos[nombre]
        otro["detalle"] = next(k for k in tuberias if k != detalle)
        nombre_ = nombre + f" ({detalle.split(' D=')[0]})"
        otro["nombre"] = nombre + f" ({otro['detalle'].split(' D=')[0]})"
        colectores.append({"nombre": nombre_, "detalle": detalle, "largo": round(linea.length, 1), "partes": [xy(P)]})
        continue
    d = {"nombre": nombre, "detalle": None, "largo": round(LineString(P).length, 1), "partes": [xy(P)]}
    vistos[nombre] = d
    colectores.append(d)
print(len(colectores), "tramos de colector")

# --- sumideros dobles con su descarga ---
ins = np.array([np.array(e.dxf.insert)[:2] for e in msp.query('INSERT[layer=="00_S2_All ext_Sumidero"]')
                if lamina(e.dxf.insert)])
grupos, usados = [], set()
for i in range(len(ins)):
    if i in usados:
        continue
    g = [j for j in range(len(ins)) if j not in usados and np.hypot(*(ins[j] - ins[i])) < 2]
    usados |= set(g)
    grupos.append(ins[g].mean(0))
descargas = [np.array([(q[0], q[1]) for q in e.get_points()]) for e in msp.query('LWPOLYLINE[layer=="00_All ext_Descarga sum"]')
             if lamina(e.get_points()[0])]
sumideros = []
for g in grupos:
    d = min(descargas, key=lambda P: min(np.hypot(*(P[0] - g)), np.hypot(*(P[-1] - g))))
    tiene = min(np.hypot(*(d[0] - g)), np.hypot(*(d[-1] - g))) < 1.5
    if tiene and np.hypot(*(d[0] - g)) > np.hypot(*(d[-1] - g)):
        d = d[::-1]
    c = nodo(d[-1]) if tiene else None
    if c is None:
        c = ("ci", min(camaras, key=lambda c: np.hypot(*(c["p"] - g))))
    sumideros.append({"p": g, "ci": c[1]["ci"], "descarga": d if tiene else None})
sumideros.sort(key=lambda u: (int(re.sub(r"\D", "", u["ci"]) or 0), u["p"][0]))
print(len(sumideros), "sumideros dobles")

# --- salida ---
elementos = []
drenes.sort(key=lambda d: (d["sitio"], d["partes"][0][0][0]))
for d in drenes:
    varios = [x for x in drenes if x["sitio"] == d["sitio"]]
    suf = "" if len(varios) == 1 else "ab"[varios.index(d)]     # sitio 48: dos drenes
    elementos.append({"id": f"DREN {d['sitio']}{suf}", "tipo": "dren",
                      "nombre": f"Dren fondo de patio · Sitio {d['sitio']}" + (f" ({suf})" if suf else ""),
                      "sitio": d["sitio"], "largo": d["largo"], "partes": d["partes"], "punto": d["caja"]})
orden = lambda c: [int(x) if x.isdigit() else 0 for x in re.findall(r"\d+", c["nombre"])]
for c in sorted(colectores, key=orden):
    ids = re.findall(r"C\.I\. (\d+)( decantadora)?|Estanque N°(\d)", c["nombre"])
    cod = "-".join((f"{a}D" if b else a) if a else f"E{e}" for a, b, e in ids)
    if c["detalle"]:
        cod += "V" if "vertedero" in c["detalle"] else "Q"
    elementos.append({"id": f"COL {cod}", "tipo": "colector", "nombre": f"Colector {c['nombre']}",
                      "detalle": c["detalle"], "largo": c["largo"], "partes": c["partes"]})
for e in est:
    elementos.append({"id": f"EST {e['n']}", "tipo": "estanque", "nombre": f"Estanque de retención N°{e['n']}",
                      "detalle": "Drenes de acumulación · 28,6 × 2,5 m · alto 1,74 m",
                      "largo": round(e["pol"].length / 2 - min(lados(e["z"])), 1),
                      "partes": [xy(np.vstack([e["z"], e["z"][:1]]))], "poligono": True})
cuenta = {}
for u in sumideros:
    cuenta[u["ci"]] = cuenta.get(u["ci"], 0) + 1
    k = f"{u['ci'].split()[0]}{'D' if 'decant' in u['ci'] else ''}"
    sufijo = "" if sum(1 for v in sumideros if v["ci"] == u["ci"]) == 1 else "abcd"[cuenta[u["ci"]] - 1]
    elementos.append({"id": f"SUM {k}{sufijo}", "tipo": "sumidero", "nombre": f"Sumidero doble S3 → C.I. {u['ci']}",
                      "largo": round(LineString(u["descarga"]).length, 1) if u["descarga"] is not None else 0,
                      "partes": [xy(u["descarga"])] if u["descarga"] is not None else [],
                      "punto": xy(u["p"])[0]})
ids = [e["id"] for e in elementos]
assert len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1]
salida = {"fuente": "all_REV16 (proyecto de aguas lluvias rev 16, la lámina del PDF), llevado al plano de la app con una "
                    "similitud ajustada a los deslindes de sitio",
          "elementos": elementos,
          "camaras": [{"ci": c["ci"], "x": xy(c["p"])[0][0], "y": xy(c["p"])[0][1],
                       "cota_tapa": float(c["cota_tapa"]) if c["cota_tapa"] else None,
                       "cota_radier": float(c["cota_radier"]) if c["cota_radier"] else None,
                       "altura": float(c["altura"]) if c["altura"] else None} for c in camaras]}
(data / "aguas_lluvias.json").write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
for e in elementos:
    print(e["id"], "|", e["nombre"], "|", e["largo"], "m")
