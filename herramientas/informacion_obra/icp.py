import pymupdf as fitz, json, numpy as np
from scipy.spatial import cKDTree
p=fitz.open('/home/user/pdf/plano.pdf')[0]
def samp(segs,step):
    out=[]
    for a,b in segs:
        a=np.array(a);b=np.array(b);n=max(1,int(np.linalg.norm(b-a)/step))
        for t in np.linspace(0,1,n+1): out.append(a+(b-a)*t)
    return np.array(out)
segs=[]
for g in p.get_drawings():
    if g['color'] and tuple(round(x,2) for x in g['color'])==(0.6,0.34,0.4) and g['rect'].x0<1150:
        for it in g['items']:
            if it[0]=='l': segs.append(((it[1].x,-it[1].y),(it[2].x,-it[2].y)))
            elif it[0]=='c': segs.append(((it[1].x,-it[1].y),(it[4].x,-it[4].y)))
            elif it[0]=='re': r=it[1]; c=[(r.x0,-r.y0),(r.x1,-r.y0),(r.x1,-r.y1),(r.x0,-r.y1)]; segs+= [(c[i],c[(i+1)%4]) for i in range(4)]
print(len(segs))
A=samp(segs,2)
pl=json.load(open('/home/user/repo/data/plano.json'))['features']
bs=[]
for f in pl:
    if f['properties']['elemento']=='sitio':
        r=f['geometry']['coordinates'][0]; bs+=[(r[i],r[i+1]) for i in range(len(r)-1)]
B=samp(bs,12); tree=cKDTree(B)
s,a,b,c,dd,tx,ty=np.load('T.npy');R=np.array([[a,b],[c,dd]]);t=np.array([tx,ty])
def sim(A,B):
    ma,mb=A.mean(0),B.mean(0);a=A-ma;b=B-mb
    U,S,Vt=np.linalg.svd(a.T@b);R=(U@Vt).T
    s=S.sum()/(a**2).sum();t=mb-s*(R@ma);return s,R,t
for it in range(60):
    X=(s*(R@A.T)).T+t; dist,idx=tree.query(X)
    thr=np.percentile(dist,80) if it<20 else min(40,np.percentile(dist,90))
    m=dist<thr; s,R,t=sim(A[m],B[idx[m]])
X=(s*(R@A.T)).T+t; dist,_=tree.query(X)
print(s,np.degrees(np.arctan2(R[1,0],R[0,0])),np.median(dist),np.percentile(dist,90))
np.save('T2.npy',np.array([s,R[0,0],R[0,1],R[1,0],R[1,1],t[0],t[1]]))
