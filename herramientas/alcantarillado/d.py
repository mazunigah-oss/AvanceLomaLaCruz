import ezdxf, sys, collections, pickle
from ezdxf import path as P
doc=ezdxf.readfile(sys.argv[1]); msp=doc.modelspace()
data=collections.defaultdict(list)
for e in msp:
    L=e.dxf.layer
    if not (L.startswith('DOM') or 'ALC' in L or L.startswith('PERF') or L in('DOM_SITIO','A-Anotaciones-15','A-Anotaciones-16','A-Anotaciones-18','FAJA SERVIDUMBRE','TEXT FAJA SERV')): continue
    t=e.dxftype(); rec={'t':t}
    if t in('LINE','LWPOLYLINE','ARC','CIRCLE','POLYLINE'):
        try: rec['pts']=[(q.x,q.y) for q in P.make_path(e).flattening(0.2)]
        except: continue
        if t=='CIRCLE': rec['c']=(e.dxf.center.x,e.dxf.center.y); rec['r']=e.dxf.radius
    elif t in('MTEXT','TEXT'):
        rec['s']=e.plain_text() if t=='MTEXT' else e.dxf.text; p=e.dxf.insert; rec['p']=(p.x,p.y)
    elif t=='MULTILEADER':
        try:
            m=e.context.mtext; rec['s']=m.default_content; rec['p']=(m.insert.x,m.insert.y)
            ll=[]; 
            for lr in e.context.leaders:
                for ln in lr.lines: ll+= [(v.x,v.y) for v in ln.vertices]
            rec['leader']=ll
        except Exception as ex: rec['err']=str(ex)
    elif t=='INSERT':
        p=e.dxf.insert; rec['p']=(p.x,p.y); rec['name']=e.dxf.name
    else: continue
    data[L].append(rec)
pickle.dump(dict(data),open('/tmp/scr/dom.pkl','wb'))
for L,v in data.items():
    xs=[];ys=[]
    for r in v:
        for q in r.get('pts',[])+([r['p']] if 'p' in r else []): xs.append(q[0]);ys.append(q[1])
    # cluster by 500m grid
    g=collections.Counter((round(x/500)*500,round(y/500)*500) for x,y in zip(xs,ys))
    print(L,len(v),g.most_common(6))
