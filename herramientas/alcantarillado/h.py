import pickle,re,collections,math,json
import numpy as np
from shapely.geometry import LineString,Point,MultiLineString
from shapely.ops import linemerge,unary_union,split
d=pickle.load(open('/tmp/scr/dom.pkl','rb'))
Y=(6308800,6309400)
inA=lambda p:Y[0]<p[1]<Y[1] and 355900<p[0]<356700
def clean(s):
    s=re.sub(r'\\[A-Za-z][^;\\]*;','',s); s=s.replace('\\P','|').replace('^J','|').replace('{','').replace('}','');return s
cams=[r['c'] for r in d['DOM_ALC_CAMARA'] if r['t']=='CIRCLE' and inA(r['c'])]
# labels
labs=[]
for r in d['DOM_ALC_TEXTO']+d.get('DOM_ALC_TEXTO EXIST',[]):
    if r.get('s') and r.get('p') and inA(r['p']) and 'C.I' in r['s']:
        s=clean(r['s']); m=re.search(r'N\s*[º°]\s*(\d+B?)',s.replace('Nº','Nº'))
        num=m.group(1) if m else ('EXIST' if 'EXIST' in s.upper() else None)
        tgt=r['leader'][-1] if r.get('leader') else r['p']
        # leader: pick leader vertex nearest any camera
        cand=(r.get('leader') or [])+[r['p']]
        best=min(((math.dist(c,q),i) for i,c in enumerate(cams) for q in cand))
        def g(k):
            m=re.search(k+r'\s*[=:]\s*([\d.]+)',s); return float(m.group(1)) if m else None
        labs.append(dict(num=num,cam=best[1],dist=round(best[0],1),CT=g(r'C\.[TA]\.?\s*'),CR=g(r'C\.R\.?\s*e?'),H=g(r'\bH\s*'),txt=s))
bycam=collections.defaultdict(list)
for l in labs: bycam[l['cam']].append(l)
print('cams',len(cams),'labels',len(labs),'cams labeled',len(bycam))
for l in labs:
    if l['dist']>3: print(' far',l['num'],l['dist'])
dup=[(c,[l['num'] for l in v]) for c,v in bycam.items() if len(v)>1]; print('dup',dup)
unl=[i for i in range(len(cams)) if i not in bycam]; print('unlabeled cams',[(round(cams[i][0]),round(cams[i][1])) for i in unl])
# pipes
lines=[]
for r in d['DOM_ALC_CAÑERIA']:
    if 'pts' in r and len(r['pts'])>1 and inA(r['pts'][0]): lines.append(LineString(r['pts']))
net=unary_union(lines); print('pipe total m',round(net.length,1), 'n pieces',len(lines))
ud=[LineString(r['pts']) for r in d['DOM_UD'] if 'pts' in r and len(r['pts'])>1 and inA(r['pts'][0])]
print('UD lines',len(ud),'len',round(sum(l.length for l in ud),1))
ciud=[r for r in d['DOM_CI UD'] if r['t']=='CIRCLE' and inA(r['c'])]
print('CI UD circles',len(ciud),collections.Counter(round(r['r'],2) for r in ciud))
pickle.dump(dict(cams=cams,labs=labs,lines=[list(l.coords) for l in lines],ud=[list(l.coords) for l in ud],ciud=[r['c'] for r in ciud]),open('/tmp/scr/alcA.pkl','wb'))
