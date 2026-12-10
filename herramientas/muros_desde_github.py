"""Plano de muros = geometría del DXF de DashboardMuros (misma forma que el plano de referencia de Fer),
girado y escalado (sin deformar: rotación + escala uniforme) para quedar orientado como el plano de terrazas."""
import ezdxf, json, re, sys, numpy as np
DXF, T_NPY, OUT = sys.argv[1:4]
T = np.load(T_NPY)
m = ezdxf.readfile(DXF).modelspace()
pts = np.array([p for e in m if e.dxftype() == 'LWPOLYLINE' for p in e.get_points('xy')])
Q = np.c_[pts, np.ones(len(pts))] @ T
# Umeyama: similitud que mejor aproxima la transformación afín
mp, mq = pts.mean(0), Q.mean(0)
X, Y = pts - mp, Q - mq
U, S, Vt = np.linalg.svd(Y.T @ X / len(pts))
D = np.diag([1, np.sign(np.linalg.det(U @ Vt))])
R = U @ D @ Vt
s = np.trace(np.diag(S) @ D) / (X ** 2).sum(1).mean()
f = lambda P: (s * (np.asarray(P, float) - mp) @ R.T + mq)
print('escala', round(s, 2), 'rotación', round(np.degrees(np.arctan2(R[1, 0], R[0, 0])), 1))
rd = lambda P: [[round(x, 1), round(y, 1)] for x, y in f(P)]

tramos = {}
base = dict(deslindes=[], limite=[], edificios=[], sitios=[])
textos = []
for e in m:
    L = e.dxf.layer
    if e.dxftype() == 'TEXT':
        textos.append((e.dxf.text, e.dxf.insert.x, e.dxf.insert.y)); continue
    if e.dxftype() != 'LWPOLYLINE': continue
    P = [p for p in e.get_points('xy')]
    if e.closed: P = P + P[:1]
    mm = re.match(r'^M_(.+)_(CASA|PATIO)$', L)
    if mm:
        muro, zona = mm.group(1), mm.group(2).lower()
        k = f"{muro}/{zona[0].upper()}"
        sit = min(int(x) for x in muro.split('-'))
        tramos.setdefault(k, dict(id=k, muro=muro, zona=zona, sitio=sit, partes=[]))['partes'].append(rd(P))
    elif L == 'BASE_DESLINDES': base['deslindes'].append(rd(P))
    elif L == 'BASE_LIMITE': base['limite'].append(rd(P))
    elif L == 'BASE_EDIFICIOS': base['edificios'].append(rd(P))
# Trozos que el DXF dejó en el muro vecino (remates en la punta del muro, junto a la calle).
# (tramo, índice del trozo en el DXF) -> tramo correcto
CORRECCIONES = {("32-33/C", 4): "31-32/C", ("03-04/C", 2): "04-05/C"}
for (k, i), dest in sorted(CORRECCIONES.items(), key=lambda x: -x[0][1]):
    tramos[dest]['partes'].append(tramos[k]['partes'].pop(i))
# Cerrar los cortes chicos que dejó la vectorización entre trozos de un mismo muro
# (p. ej. donde cambia de zona casa a fondo de patio): ambas puntas se alargan hasta el punto medio.
GAP = 35
por_muro = {}
for t in tramos.values():
    for q in t['partes']:
        por_muro.setdefault(t['muro'], []).append(q)
for qs in por_muro.values():
    puntas = [(qi, end) for qi in range(len(qs)) for end in (0, -1)]
    for a in range(len(puntas)):
        for b in range(a + 1, len(puntas)):
            (qa, ea), (qb, eb) = puntas[a], puntas[b]
            if qa == qb: continue
            pa, pb = qs[qa][ea], qs[qb][eb]
            dist = ((pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2) ** 0.5
            if 0.5 < dist < GAP:
                mid = [round((pa[0] + pb[0]) / 2, 1), round((pa[1] + pb[1]) / 2, 1)]
                for qi, e in ((qa, ea), (qb, eb)):
                    if e == 0: qs[qi].insert(0, mid)
                    else: qs[qi].append(mid)
# fuera trazos sueltos de la vectorización (lejos de todo lo demás)
from shapely.geometry import LineString
_todas = [(k, i, LineString(q)) for k in ('deslindes', 'limite', 'edificios') for i, q in enumerate(base[k])] + \
         [('muro', 0, LineString(q)) for t in tramos.values() for q in t['partes']]
for k in ('deslindes', 'limite'):
    base[k] = [q for i, q in enumerate(base[k])
               if min(o.distance(LineString(q)) for kk, j, o in _todas if (kk, j) != (k, i)) < 300]
# número de sitio: centro entre "SITIO n" y el tipo de casa
for i, (t, x, y) in enumerate(textos):
    mm = re.match(r'SITIO (\d+)', t)
    if mm:
        tipo = textos[i + 1][0] if i + 1 < len(textos) else ''
        (cx, cy), = f([[x + 0.165 * len(t), y - 0.1]])
        base['sitios'].append(dict(sitio=int(mm.group(1)), tipo=tipo, x=round(cx, 1), y=round(cy, 1)))
out = dict(fuente='DashboardMuros/muros_loma_la_cruz.dxf', tramos=sorted(tramos.values(), key=lambda t: t['id']), base=base)
json.dump(out, open(OUT, 'w'), separators=(',', ':'), ensure_ascii=False)
print(len(out['tramos']), 'tramos;', {k: len(v) for k, v in base.items()})
