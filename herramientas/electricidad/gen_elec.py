"""Red eléctrica del plano ENEL.dxf llevada al plano de la app -> data/electricidad.json.

Elementos con estado:
- mt: zanja de media tensión proyectada entre cámaras (capa OOCC MT PROY), desde la C03 al transformador (C06);
- bt: zanja de baja tensión entre camarillas (OOCC BT PROY), ordenada desde el transformador hacia afuera;
- acometida: arranque desde la camarilla hasta el empalme de cada casa (RED SUBT BT PROY).
Cada zanja BT lleva la calle y los PK que recorre (data/pavimento.json), que es como el programa asigna semanas.
La red MT existente y las cámaras van como referencia, sin estado.

Paso al plano de la app: primero los rótulos "SITIO n" del plano base del DXF contra el centro de cada sitio, y después
un ajuste fino de sus deslindes contra los bordes de sitio de plano.json. El DXF está dibujado a 2 unidades por metro:
con esa escala los largos medidos calzan con los que el plano escribe ("51m ZANJA Y DUCTO").
Ojo: el plano repite el rótulo C35. La del acceso queda como "C35A".
Uso: python3 -I gen_elec.py ENEL.dxf ../../data        (unos 40 s)
"""
import json
import math
import re
import sys
from pathlib import Path

import ezdxf
import numpy as np
from ezdxf.path import make_path
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import substring

BASE = "dfdsfsdsd"                       # bloque con el plano base (casas, deslindes, calles)
LARGO_CALLE, UNID_POR_M, UNID_DXF_POR_M = 516.98, 25.0, 2.0
TRANSFORMADOR, ENTREGA_MT = "C06", "C03"

doc = ezdxf.readfile(sys.argv[1])
msp, data = doc.modelspace(), Path(sys.argv[2])
sitios = {f["properties"]["sitio"]: Polygon(f["geometry"]["coordinates"][0]).buffer(0)
          for f in json.loads((data / "plano.json").read_text(encoding="utf-8"))["features"]
          if f["properties"]["elemento"] == "sitio"}


def puntos(e):
    return [(p.x, p.y) for p in make_path(e).flattening(0.1)]


# --- registro ---
base = next(e for e in msp.query("INSERT") if e.dxf.name == BASE)
M, rotulos, lineas = base.matrix44(), {}, []
for e in doc.blocks[BASE]:
    if e.dxftype() == "TEXT" and (m := re.fullmatch(r"SITIO (\d+)", e.dxf.text)):
        p = M.transform(e.dxf.insert)
        rotulos[int(m[1])] = (p.x, p.y)
    elif e.dxftype() == "LINE":
        a, b = M.transform(e.dxf.start), M.transform(e.dxf.end)
        if math.hypot(a.x - b.x, a.y - b.y) > 5:
            lineas.append(((a.x, a.y), (b.x, b.y)))


def similitud(a, b):
    """Giro y traslación que llevan a sobre b (mínimos cuadrados), con la escala fija, como números complejos."""
    a, b = a @ [1, 1j], b @ [1, 1j]
    k = np.vdot(a - a.mean(), b - b.mean())
    k *= UNID_POR_M / UNID_DXF_POR_M / abs(k)
    return k, b.mean() - k * a.mean()


def llevar(P, k, t):
    z = k * (np.asarray(P, float).reshape(-1, 2) @ [1, 1j]) + t
    return np.column_stack([z.real, z.imag])


def muestrear(segmentos, paso):
    return np.array([np.array(a) + (np.array(b) - a) * f for a, b in segmentos
                     for f in np.linspace(0, 1, max(2, int(math.dist(a, b) / paso)))])


n = sorted(rotulos.keys() & sitios.keys())
k, t = similitud(np.array([rotulos[i] for i in n]), np.array([sitios[i].centroid.coords[0] for i in n]))
bordes = muestrear([ab for s in sitios.values() for ab in zip(s.exterior.coords[:-1], s.exterior.coords[1:])], 8)
print(f"rótulos: {abs(k):.3f} unidades por unidad del DXF, giro {math.degrees(np.angle(k)):.2f}°")
A = muestrear(lineas, 0.5)
# de los bordes de la app hacia el DXF, y no al revés: las casas y calles del DXF no tienen con qué calzar
for tope in [150] * 10 + [60] * 15 + [30] * 15:
    dist, idx = cKDTree(llevar(A, k, t)).query(bordes)
    k, t = similitud(A[idx[dist < tope]], bordes[dist < tope])
dist, _ = cKDTree(llevar(A, k, t)).query(bordes)
print(f"deslindes: {abs(k):.3f} unidades por unidad del DXF, giro {math.degrees(np.angle(k)):.2f}°; error mediano "
      f"{np.median(dist) / UNID_POR_M:.2f} m, p80 {np.percentile(dist, 80) / UNID_POR_M:.2f} m")
xy = lambda P: [[round(float(x), 1), round(float(y), 1)] for x, y in llevar(P, k, t)]
metros = lambda P: round(LineString(P).length * abs(k) / UNID_POR_M, 1)

# --- cámaras, cada una con el rótulo C.. más cercano ---
cams = [(e.dxf.insert.x, e.dxf.insert.y) for e in msp.query("INSERT") if e.dxf.layer in ("CAMARAS BT", "CAMARAS MT")]
rot = [(e.plain_text().strip(), (e.dxf.insert.x, e.dxf.insert.y)) for e in msp.query('MTEXT[layer=="TEXTOS"]')
       if re.fullmatch(r"C\d\d", e.plain_text().strip())]
costo = np.array([[math.dist(c, p) for _, p in rot] for c in cams])
filas, cols = linear_sum_assignment(costo)
assert len(cams) == len(rot) == len(filas) and costo[filas, cols].max() < 12, (len(cams), len(rot), costo[filas, cols].max())
camara = {}
for i, j in zip(filas, cols):
    nombre = rot[j][0]
    if nombre == "C35" and llevar(cams[i], k, t)[0][0] > 69500:
        nombre = "C35A"
    assert nombre not in camara, nombre
    camara[nombre] = cams[i]

# --- zanjas: el eje es la polilínea con ancho; se corta en cada cámara que toca ---
def zanjas(capa):
    out = []
    for e in msp.query(f'LWPOLYLINE[layer=="{capa}"]'):
        if not e.dxf.hasattr("const_width") or not 0.5 < e.dxf.const_width < 1:
            continue
        linea = LineString(puntos(e))
        en = sorted((linea.project(Point(c)), n) for n, c in camara.items() if linea.distance(Point(c)) < 2.5)
        if len(en) == 1:                                       # arranque hacia los edificios
            en.append((0 if en[0][0] > linea.length / 2 else linea.length, "Edificios"))
            en.sort()
        for (a, na), (b, nb) in zip(en, en[1:]):
            out.append((na, nb, list(substring(linea, a, b).coords)))
    return out


def ordenar(tramos, origen):
    """Tramos recorridos desde el origen hacia afuera, cada uno en ese sentido."""
    out, vistos, cola, quedan = [], {origen}, [origen], list(tramos)
    while cola:
        c = cola.pop(0)
        for tr in [x for x in quedan if c in x[:2]]:
            quedan.remove(tr)
            a, b, p = tr if tr[0] == c else (tr[1], tr[0], tr[2][::-1])
            out.append((a, b, p))
            if b not in vistos:
                vistos.add(b)
                cola.append(b)
    assert not quedan, quedan
    return out


# --- calle de cada tramo BT ---
calles = [(t["id"], Polygon([p for p in t["poligonos"][0]]).buffer(0), t) for t in
          json.loads((data / "pavimento.json").read_text(encoding="utf-8"))["tramos"]]
principal = LineString([t["centro"] for i, _, t in calles if i.startswith("PK")]
                       + [calles[0][2]["centro"]])                      # centros cada 20 m: PK 10, 30, 50...
PKS = [int(i[3:].split("-")[0]) + 10 for i, _, _ in calles if i.startswith("PK")]
PKS[-1] = (500 + LARGO_CALLE) / 2
MARCAS = [principal.project(Point(t["centro"])) for i, _, t in calles if i.startswith("PK")]
MARCAS[0] = 0.0


def pk(p):
    d = principal.project(Point(p))
    return float(np.interp(d, MARCAS + [principal.length], PKS + [LARGO_CALLE + 10])) % LARGO_CALLE


# Tramos cortos en la boca de un pasaje o del acceso, donde la cercanía engaña: la calle se fijó mirando el plano
CALLE_FIJA = {"C09-C21": "Calle Principal", "C17-C18": "Pasaje 5", "C06-C07": "Acceso"}


def ubicar(P, tramo):
    """(calle, pk inicial, pk final): el pasaje si el tramo va por él; si no, los PK de la calle principal."""
    fija = CALLE_FIJA.get(tramo)
    if fija and fija != "Calle Principal":
        return fija, None, None
    linea = LineString(xy(P))
    for i, pol, tr in calles:
        if not i.startswith("PK") and not fija:
            todos = [Polygon(q).buffer(0) for q in tr["poligonos"]]
            if sum(linea.intersection(q.buffer(75)).length for q in todos) > 0.7 * linea.length:
                return i, None, None
    a, b = pk(linea.coords[0]), pk(linea.coords[-1])
    if (b - a) % LARGO_CALLE > LARGO_CALLE / 2:          # en el sentido en que crece el PK (puede pasar por el PK 0)
        a, b = b, a
    return "Calle Principal", round(a), round(b)


ver = lambda c: "C35 (acceso)" if c == "C35A" else "edificios A y B" if c == "Edificios" else c
elementos = []
for a, b, p in ordenar(zanjas("OOCC MT PROY"), ENTREGA_MT):
    elementos.append({"id": f"MT {a}-{b}", "tipo": "mt", "nombre": f"MT {ver(a)} → {ver(b)}", "largo": metros(p), "partes": [xy(p)]})
for a, b, p in ordenar(zanjas("OOCC BT PROY"), TRANSFORMADOR):
    calle, d, h = ubicar(p, f"{a}-{b}")
    elementos.append({"id": f"BT {a}-{b}".upper(), "tipo": "bt", "nombre": f"BT {ver(a)} → {ver(b)}", "largo": metros(p),
                      "partes": [xy(p)], "calle": calle, **({} if d is None else {"pk": [d, h]})})

# --- acometidas: de la camarilla al empalme (triángulo), que cae dentro de su sitio ---
empalmes = [(e.dxf.insert.x, e.dxf.insert.y) for e in msp.query('INSERT[layer=="EQUIPOS BT"]')]
acometidas = {}
for e in msp.query('LWPOLYLINE[layer=="RED SUBT BT PROY"]'):
    p = puntos(e)
    if min(math.dist(p[0], q) for q in empalmes) < min(math.dist(p[-1], q) for q in empalmes):
        p = p[::-1]
    desde = min(camara, key=lambda c: math.dist(camara[c], p[0]))
    fin = Point(xy([min(empalmes, key=lambda q: math.dist(q, p[-1]))])[0])
    d, sitio = min((s.distance(fin), n) for n, s in sitios.items())
    sitio = sitio if d < UNID_POR_M else 0                       # 0: portería, fuera de los sitios
    assert sitio not in acometidas, sitio
    acometidas[sitio] = {"id": f"ACOM {sitio}" if sitio else "ACOM PORTERIA", "tipo": "acometida",
                         "nombre": f"Acometida sitio {sitio}" if sitio else "Acometida portería (servicio común)",
                         "detalle": f"Desde la camarilla {ver(desde)}", "largo": metros(p), "partes": [xy(p)],
                         "punto": [round(fin.x, 1), round(fin.y, 1)]}
assert sorted(acometidas) == list(range(49)), sorted(acometidas)
elementos += [acometidas[n] for n in [*range(1, 49), 0]]

existente = [xy(puntos(e)) for e in msp.query('LWPOLYLINE[layer=="OOCC MT EXIST"]')
             if e.dxf.hasattr("const_width") and 0.5 < e.dxf.const_width < 1]
for tipo in ("mt", "bt", "acometida"):
    g = [e["largo"] for e in elementos if e["tipo"] == tipo]
    print(f"{tipo}: {len(g)} elementos, {sum(g):.1f} m")
(data / "electricidad.json").write_text(json.dumps({
    "fuente": "ENEL.dxf (red de distribución eléctrica), llevada al plano de la app ajustando los deslindes",
    "elementos": elementos, "mt_existente": existente,
    "camaras": [{"ci": c, "x": xy([p])[0][0], "y": xy([p])[0][1]} for c, p in sorted(camara.items())]},
    ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
