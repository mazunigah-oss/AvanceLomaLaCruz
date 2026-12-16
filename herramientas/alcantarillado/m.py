import pickle,json,re,numpy as np,math,collections
from shapely.geometry import Polygon,LineString,Point
from shapely.ops import unary_union
d=pickle.load(open('dom.pkl','rb')); D=pickle.load(open('alcA.pkl','rb')); tr=pickle.load(open('tr2.pkl','rb'))
pl=json.load(open('/mnt/project-files/app-streamlit/data/plano.json'))
sit={f['properties']['sitio']:Polygon(f['geometry']['coordinates'][0]).buffer(0) for f in pl['features'] if f['properties']['elemento']=='sitio'}
lab={}
for r in d['DOM_SITIO']:
    if r.get('s') and 6308800<r['p'][1]<6309400:
        m_=re.match(r'SITIO (\d+)',r['s'])
        if m_: lab[int(m_.group(1))]=r['p']
ks=sorted(lab); A=np.array([lab[k] for k in ks]); B=np.array([[sit[k].centroid.x,sit[k].centroid.y] for k in ks])
a=A[:,0]+1j*A[:,1]; b=B[:,0]+1j*B[:,1]
# iterative: fit, then for robustness use label->point-on-surface? keep simple + refine with UD-in-site later
am,bm=a.mean(),b.mean(); s=np.vdot(a-am,b-bm)/np.vdot(a-am,a-am)
T=lambda p:(lambda z:(z.real,z.imag))(s*(complex(*p)-am)+bm)
# check: label inside its own site?
inside=sum(sit[k].contains(Point(T(lab[k]))) for k in ks); print('labels inside own site',inside,'/48')
pipes=unary_union([LineString(t['geom']) for t in tr])
ud=[LineString(c) for c in D['ud']]
# merge UD lines into chains
from shapely.ops import linemerge
um=linemerge(unary_union(ud)); um=list(um.geoms) if hasattr(um,'geoms') else [um]
asg=collections.defaultdict(list); noas=[]
for u in um:
    p0,p1=Point(u.coords[0]),Point(u.coords[-1])
    far=p0 if p0.distance(pipes)>p1.distance(pipes) else p1
    q=Point(T((far.x,far.y)))
    k=[k for k,g in sit.items() if g.contains(q)]
    if not k: k=[min(sit,key=lambda k:sit[k].distance(q))]; noas.append(round(sit[k[0]].distance(q)))
    asg[k[0]].append(round(u.length,1))
print('UD chains',len(um),'sites with UD',len(asg))
print('missing sites',[k for k in range(1,49) if k not in asg])
print('multi',{k:v for k,v in asg.items() if len(v)>1})
print('assigned by nearest (dist)',noas)
pickle.dump(dict(s=s,am=am,bm=bm),open('T.pkl','wb'))
