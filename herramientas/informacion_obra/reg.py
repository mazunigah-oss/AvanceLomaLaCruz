import pymupdf as fitz, json, numpy as np, re
d=fitz.open('/home/user/pdf/plano.pdf');p=d[0]
ws=p.get_text('words')
lab={}
for i,w in enumerate(ws):
    if w[4]=='SITIO' and i+1<len(ws) and ws[i+1][4].isdigit() and w[0]<1150:
        n=int(ws[i+1][4]); lab[n]=((w[0]+ws[i+1][2])/2,(w[1]+w[3])/2)
print(len(lab))
pl=json.load(open('/home/user/repo/data/plano.json'))['features']
from shapely.geometry import Polygon
cen={}
for f in pl:
    pr=f['properties']
    if pr['elemento']=='sitio' or True:
        cen.setdefault(pr["sitio"],[]).append(Polygon(f["geometry"]["coordinates"][0]).buffer(0))
from shapely.ops import unary_union
cen={k:unary_union(v).centroid for k,v in cen.items()}
ks=sorted(set(lab)&set(cen))
A=np.array([lab[k] for k in ks]);B=np.array([[cen[k].x,cen[k].y] for k in ks])
# similarity with reflection (pdf y down): map (x,-y)
A2=A*[1,-1]
def sim(A,B):
    ma,mb=A.mean(0),B.mean(0);a=A-ma;b=B-mb
    U,S,Vt=np.linalg.svd(a.T@b);R=(U@Vt).T
    if np.linalg.det(R)<0: Vt[-1]*=-1;R=(U@Vt).T
    s=S.sum()/(a**2).sum();t=mb-s*(R@ma);return s,R,t
s,R,t=sim(A2,B)
res=np.linalg.norm((s*(R@A2.T)).T+t-B,axis=1)
print(s,np.degrees(np.arctan2(R[1,0],R[0,0])),res.mean(),res.max(), ks[int(res.argmax())])
np.save('/home/user/work/T.npy',np.array([s,R[0,0],R[0,1],R[1,0],R[1,1],t[0],t[1]]))
