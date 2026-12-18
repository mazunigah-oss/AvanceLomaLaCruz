"""Ajusta tramos y camino alternativo de Información de obra a las líneas del plano base (Fer, 17 dic 2026: deben ser
parte del plano, no un parche encima). Correr después de build.py.
- Calles del plano base = cierre (closing) de sitios + plaza central, menos sitios y plaza.
- Tramo en calle = (tramo del PDF agrandado 90) ∩ calles  ∪  (tramo del PDF − sitios). Así sus bordes son los
  deslindes de los sitios y el borde de la plaza.
- Franja norte del tramo 2 (sobre sitios 12-16) = camino con la forma del PDF, recortado a los sitios (Fer).
- Camino alternativo: el dibujo de Fer se pega a la línea más cercana del plano (deslindes y contexto) con el camino
  más corto por la red de líneas, castigando alejarse del dibujo; se pinta como franja de 180 de ancho (Fer: el triple, para que se entienda que pasa un camión), siempre dentro del perímetro."""
import json, heapq, numpy as np
from shapely.geometry import Polygon, LineString, Point, MultiLineString, mapping
from shapely.ops import unary_union, snap, linemerge
from scipy.spatial import cKDTree
import sys
REPO = sys.argv[1] if len(sys.argv) > 1 else '/home/user/repo'
R = REPO + '/data/'
pl = json.load(open(R+'plano.json'))['features']; ctx = json.load(open(R+'contexto.json'))
info = json.load(open(R+'informacion_obra.json'))
poly = lambda f: Polygon(f['geometry']['coordinates'][0]).buffer(0)
sit = unary_union([poly(f) for f in pl])
gs = {tuple(round(v) for v in g.coords[0]): list(g.coords)
      for g in linemerge(MultiLineString([LineString(l) for l in ctx['contexto'][:67]])).geoms}
plaza = Polygon(gs[(72183, 17367)] + gs[(72114, 17117)][1:] + gs[(70844, 16187)][1:]).buffer(0)
O = unary_union([sit, plaza])
road = O.buffer(220, join_style=2).buffer(-220, join_style=2).difference(O)
road = unary_union([g for g in getattr(road, 'geoms', [road]) if g.area > 20000])
fondo = {f['properties']['sitio']: poly(f) for f in pl if f['properties']['elemento'] == 'fondo_patio'}
anillos = lambda g: [[[round(x, 1), round(y, 1)] for x, y in p.exterior.coords]
                     for p in getattr(g, 'geoms', [g]) if p.area > 3000]
for t in info['tramos']:
    t.setdefault('poligonos_pdf', t['poligonos'])
    partes = []
    for p in t['poligonos_pdf']:
        P = Polygon(p).buffer(0)
        if int(t['tramo']) == 2 and P.intersection(sit).area > 0.5 * P.area:    # franja norte sobre sitios 12-16
            # Fer (17 dic 2026): es un camino con su propia delimitación (no la del fondo de patio): se usa la forma
            # del PDF, recortada al terreno de los sitios y pintada bajo las líneas del plano
            g = P.intersection(sit.buffer(5))
        else:
            g = unary_union([P.buffer(90).intersection(road), P.difference(O.buffer(5))]).buffer(1).buffer(-1)
        partes += anillos(g)
    t['poligonos'] = partes
# camino alternativo pegado a las líneas del plano
bords = [poly(f).exterior for f in pl if f['properties']['elemento'] == 'sitio']
ML = unary_union(bords + [LineString(l) for l in ctx['contexto'] if len(l) > 1])
ML = unary_union(snap(ML, ML, 3))
nodes, adj, coords = {}, {}, {}
def nid(p):
    k = (round(p[0]), round(p[1]))
    if k not in nodes: nodes[k] = len(nodes); adj[nodes[k]] = []; coords[nodes[k]] = p
    return nodes[k]
for g in ML.geoms:
    c = list(g.coords)
    for a, b in zip(c, c[1:]):
        i, j = nid(a), nid(b); L = float(np.hypot(b[0]-a[0], b[1]-a[1]))
        adj[i].append((j, L, a, b)); adj[j].append((i, L, a, b))
ids = list(coords); T = cKDTree(np.array([coords[i] for i in ids]))
for a, b in T.query_pairs(4):
    i, j = ids[a], ids[b]; adj[i].append((j, .1, coords[i], coords[j])); adj[j].append((i, .1, coords[j], coords[i]))
cam = info['camino_alternativo']
cam.setdefault('lineas_dibujo', cam['lineas'])
out = []
for c in cam['lineas_dibujo']:
    D = LineString(c); s = ids[T.query(c[0])[1]]; e = ids[T.query(c[-1])[1]]
    dist, prev, pq = {s: 0}, {}, [(0, s)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == e: break
        if d > dist[u]: continue
        for v, L, a, b in adj[u]:
            w = L * (1 + (D.distance(Point((a[0]+b[0])/2, (a[1]+b[1])/2)) / 12) ** 2)
            if d + w < dist.get(v, 1e18): dist[v] = d + w; prev[v] = u; heapq.heappush(pq, (d + w, v))
    path = [e]
    while path[-1] != s: path.append(prev[path[-1]])
    out.append([[round(coords[i][0], 1), round(coords[i][1], 1)] for i in path[::-1]])
cam['lineas'] = out
# franja de 180 de ancho siempre DENTRO del perímetro del proyecto (Fer, 18 dic 2026): un tramo sobre el borde
# exterior se ensancha solo hacia adentro; uno entre sitios queda centrado en el deslinde
area = unary_union([sit, plaza, road]).buffer(1).buffer(-1)
borde = area.exterior
piezas = []
for l in out:
    tramos_l = []                       # tramos seguidos de la línea con el mismo tipo (borde exterior o interior)
    for a, b in zip(l, l[1:]):
        seg = LineString([a, b])
        if seg.length < 1: continue
        en_borde = borde.distance(seg.interpolate(0.5, normalized=True)) < 8
        if tramos_l and tramos_l[-1][0] == en_borde: tramos_l[-1][1].append(b)
        else: tramos_l.append((en_borde, [a, b]))
    for en_borde, pts in tramos_l:
        piezas.append(LineString(pts).buffer(180 if en_borde else 90, join_style=2, mitre_limit=3)
                      .intersection(area))
cam['franja'] = anillos(unary_union(piezas).buffer(1).buffer(-1))
json.dump(info, open(R+'informacion_obra.json', 'w'), ensure_ascii=False, separators=(',', ':'))
print([len(t['poligonos']) for t in info['tramos']], len(cam['lineas']), len(cam['franja']))
