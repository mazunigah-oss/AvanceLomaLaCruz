import re
import pymupdf as fitz, json, numpy as np
p=fitz.open('/home/user/pdf/plano.pdf')[0]
s,a,b,c,dd,tx,ty=np.load('T2.npy');R=np.array([[a,b],[c,dd]]);t=np.array([tx,ty])
T=lambda P:[[round(float(v),1) for v in q] for q in (s*(R@(np.array(P)*[1,-1]).T)).T+t]
def bez(p0,p1,p2,p3,n=16):
    return [((1-u)**3*p0[0]+3*(1-u)**2*u*p1[0]+3*(1-u)*u*u*p2[0]+u**3*p3[0],(1-u)**3*p0[1]+3*(1-u)**2*u*p1[1]+3*(1-u)*u*u*p2[1]+u**3*p3[1]) for u in np.linspace(0,1,n)]
def subpaths(g):
    paths=[];cur=[]
    for it in g['items']:
        if it[0]=='l': a,b=(it[1].x,it[1].y),(it[2].x,it[2].y)
        elif it[0]=='c': a=(it[1].x,it[1].y); seg=bez(*[(q.x,q.y) for q in it[1:5]])
        else: continue
        if cur and np.hypot(cur[-1][0]-a[0],cur[-1][1]-a[1])>0.5: paths.append(cur);cur=[]
        if it[0]=='l': cur+= ([a] if not cur else [])+[b]
        else: cur+= seg if not cur else seg[1:]
    if cur: paths.append(cur)
    return paths
F={(1.0,0.88,0.94):2,(0.8,1.0,0.09):1,(0.87,0.98,1.0):3}
tramos={1:[],2:[],3:[]};limite=[];circ=[]
words=p.get_text('words')
for g in p.get_drawings():
    if g['rect'].x0>1150: continue
    col=tuple(round(x,2) for x in g['color']) if g['color'] else None
    fill=tuple(round(x,2) for x in g['fill']) if g['fill'] else None
    if fill in F and g['type']=='fs':
        for sp in subpaths(g): tramos[F[fill]].append(T(sp))
    if col==(0.09,0.21,0.48) and (g.get('width') or 0)>4: limite+= [T(sp) for sp in subpaths(g)]
    if g['type']=='fs' and col in[(0.09,0.21,0.48),(0.09,0.16,0.22)] and fill==(1,1,1) and g['rect'].width<30:
        r=g['rect'];cx,cy=(r.x0+r.x1)/2,(r.y0+r.y1)/2
        txt=[w[4] for w in words if r.x0<(w[0]+w[2])/2<r.x1 and r.y0<(w[1]+w[3])/2<r.y1]
        circ.append(((cx,cy),''.join(txt),col,r.width)) if not (cx>1000 and cy>1050) else None
print({k:[len(x) for x in v] for k,v in tramos.items()}, len(limite),[len(l) for l in limite])
for c in sorted(circ,key=lambda c:c[1]): print(c)
orden=[6,5,1,2,30,31,32,33,34,35,36,3,47,48,9,10,11,40,41,42,43,25,44,45,46,39]
info={}
for w in words:
    if w[0]>1150 and 180<w[1]<600 and re.match(r'^\d+$',w[4]) and 1180<w[0]<1250: pass
ocs={c[1]:T([c[0]])[0] for c in circ if c[3]>22}
lab=[{'tramo':int(c[1]),'x':T([c[0]])[0][0],'y':T([c[0]])[0][1]} for c in circ if c[3]<22]
json.dump(dict(tramos=tramos,limite=limite,ocs=ocs,lab=lab),open('raw.json','w'))
print(len(ocs),lab)
