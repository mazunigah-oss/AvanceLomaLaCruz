"""Genera data/alcantarillado.json (tramos CI-CI, cámaras, colector existente y uniones domiciliarias) en el sistema del plano."""
import pickle,json,re,math,sys
D=pickle.load(open('alcA.pkl','rb')); tr=pickle.load(open('tr3.pkl','rb')); P=pickle.load(open('T.pkl','rb')); cname=pickle.load(open('tramos.pkl','rb'))['cname']
s,am,bm=P['s'],P['am'],P['bm']
T=lambda p:[round((s*(complex(p[0],p[1])-am)+bm).real,1),round((s*(complex(p[0],p[1])-am)+bm).imag,1)]
cams=D['cams']
lab={}
for l in D['labs']:
    if l['dist']<=3: lab.setdefault(l['cam'],[]).append(l)
# nombre de cámara; la C.I. 22 sobre colector existente se distingue
nombre={}
for i in range(len(cams)):
    ls=lab.get(i,[])
    if any('SOBRE' in l['txt'].upper() for l in ls): nombre[i]='22 (colector)'
    elif ls and ls[0]['num'] and ls[0]['num']!='EXIST': nombre[i]=ls[0]['num']
    elif ls: nombre[i]='Existente'
    else: nombre[i]=None
def cr(i):
    ls=lab.get(i,[]); return ls[0]['CR'] if ls else None
tramos={}; colector=[]
for t in tr:
    a,b=t['a'],t['b']
    na=nombre.get(a) if a is not None else None; nb=nombre.get(b) if b is not None else None
    ok=lambda n:n and (re.fullmatch(r'\d+B?',n) or n=='22 (colector)')
    pts=[T(p) for p in t['geom']]
    if {na, nb} == {'43', 'Existente'}:   # descarga de la C.I. 43 a la cámara existente (está en el programa)
        if na != '43': na, nb, pts = nb, na, pts[::-1]
        tramos[frozenset((na, nb))] = dict(id='43-EXISTENTE', desde='43', hasta='Existente', largo=t['L'], partes=[pts])
        continue
    if not(ok(na) and ok(nb)):
        colector.append(pts); continue
    # sentido de escurrimiento: desde la cámara con radier más alto
    if cr(a) is not None and cr(b) is not None and cr(b)>cr(a): na,nb,pts=nb,na,pts[::-1]
    key=frozenset((na,nb))
    if key in tramos: continue
    tramos[key]=dict(id=f"{na}-{nb}",desde=na,hasta=nb,largo=t['L'],partes=[pts])
num=lambda n:(int(re.match(r'\d+',n).group()),n) if re.match(r'\d',n) else (999,n)
camaras=[]
for i,c in enumerate(cams):
    if nombre[i] is None: continue
    ls=lab.get(i,[{}]); l=ls[0]
    camaras.append(dict(ci=nombre[i],x=T(c)[0],y=T(c)[1],cota_tapa=l.get('CT'),cota_radier=l.get('CR'),altura=l.get('H')))
ud=[[T(p) for p in u] for u in D['ud']]
out=dict(fuente="Urb_ALC_rev15.dxf (planta general vigente de la lámina), llevada al plano de la app con una similitud ajustada a las etiquetas SITIO n",
         tramos=sorted(tramos.values(),key=lambda t:(num(t['desde']),num(t['hasta']))),camaras=camaras,colector_existente=colector,uniones_domiciliarias=ud)
json.dump(out,open(sys.argv[1],'w'),separators=(',',':'),ensure_ascii=False)
print(len(out['tramos']),'tramos',round(sum(t['largo'] for t in out['tramos'])),'m;',len(camaras),'camaras;',len(colector),'colector;',len(ud),'UD')
print([t['id'] for t in out['tramos']])
