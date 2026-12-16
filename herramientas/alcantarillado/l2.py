import pickle,math,json,re
from shapely.geometry import LineString,Point
from shapely.ops import unary_union,linemerge,substring
D=pickle.load(open('alcA.pkl','rb')); cname=pickle.load(open('tramos.pkl','rb'))['cname']; cams=D['cams']
lines=[LineString(c) for c in D['lines']]
keep=[l for l in lines if l.length>2.0]
m=linemerge(unary_union(keep)); geoms=list(m.geoms) if hasattr(m,'geoms') else [m]
tr=[]
for g in geoms:
    cs=[(g.project(Point(c)),i) for i,c in enumerate(cams) if g.distance(Point(c))<1.2]
    for end in (0,-1):
        p=Point(g.coords[end]); d,i=min((p.distance(Point(c)),i) for i,c in enumerate(cams))
        if d<6 and i not in [x[1] for x in cs]: cs.append((0.0 if end==0 else g.length,i)); pass
    ends=[e for e in [(0.0,None),(g.length,None)] if not any(abs(e[0]-c[0])<1.5 for c in cs)]
    cuts=sorted(set(ends+cs),key=lambda x:x[0])
    for k in range(len(cuts)-1):
        (d0,a),(d1,b)=cuts[k],cuts[k+1]
        if d1-d0<1.0 or a==b: continue
        tr.append(dict(a=a,b=b,desde=cname[a] if a is not None else 'extremo',hasta=cname[b] if b is not None else 'extremo',L=round(d1-d0,1),geom=[list(p) for p in substring(g,d0,d1).coords]))
tr=[t for t in tr if not (t['L']<3 and None in (t['a'],t['b']))]
for t in tr: print(f"{t['desde']:>8} -> {t['hasta']:<8} {t['L']}")
pickle.dump(tr,open('tr3.pkl','wb'))
