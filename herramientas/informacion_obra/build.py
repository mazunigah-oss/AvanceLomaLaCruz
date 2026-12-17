import json, re, pymupdf as fitz
raw=json.load(open('raw.json'))
txt=fitz.open('/home/user/pdf/plano.pdf')[0].get_text()
sit={}
for m in re.finditer(r"SITIO (\d+)\n(\S+)\n([\d.,]+) m²",txt):
    sit[int(m[1])]=dict(codigo=m[2],superficie=float(m[3].replace('.','').replace(',','.')))
assert len(sit)==48
orden=[6,5,1,2,30,31,32,33,34,35,36,3,47,48,9,10,11,40,41,42,43,25,44,45,46,39]
ref={4:"Casa piloto"}
# posición del círculo: la del PDF para los sitios que traen círculo; para el resto, el centro del acceso
pos={orden[k-1]:raw['ocs'][str(k)] for k in range(1,27)}; pos[4]=raw['ocs']['P']
from shapely.geometry import Polygon
for f in json.load(open('/home/user/repo/data/plano.json'))['features']:
    pr=f['properties']
    if pr['elemento']=='acceso' and pr['sitio'] not in pos:
        c=Polygon(f['geometry']['coordinates'][0]).buffer(0).representative_point(); pos[pr['sitio']]=[round(c.x,1),round(c.y,1)]
# orden que vale (Fer, 16 dic 2026: "sigue la tabla"): data/orden_constructivo.csv (programa V5), no el del PDF
import csv
orden_v5={int(r['sitio']):int(r['orden']) for r in csv.DictReader(open('/home/user/repo/data/orden_constructivo.csv'))}
# Fer (17 dic 2026): orden del dashboard = orden original V5, pero el sitio 3 pasa a ser el 12 (los órdenes 12 a 24 corren
# uno). data/orden_constructivo.csv no se toca: es la llave para leer la numeración del programa V5.
orden_v5={s:(12 if s==3 else o+1 if 12<=o<=24 else o) for s,o in orden_v5.items()}
assert sorted(orden_v5.values())==list(range(1,48))
sitios=[]
for n in range(1,49):
    o = "P" if n==4 else orden_v5.get(n)
    d=dict(sitio=n,**sit[n],orden=o,referencia=ref.get(n,""))
    if o is not None:
        d['x'],d['y']=pos[n]
    sitios.append(d)
nombres={1:"Tramo 1",2:"Tramo 2",3:"Tramo 3"}
out=dict(
  fuente="Loma_La_Cruz_Norte_Vectorial_v3.pdf (Sitios y orden de construcción), llevado al plano base de la app por ajuste de los deslindes",
  tramos=[dict(tramo=k,nombre=nombres[int(k)],poligonos=v,etiquetas=[[l['x'],l['y']] for l in raw['lab'] if l['tramo']==int(k)]) for k,v in raw['tramos'].items()],
  limite_primera_etapa=[l for l in raw['limite'] if len(l)>2],
  sitios=sitios)
# camino alternativo dibujado por Fer en la pizarra (17 dic 2026), ya en coordenadas del plano
out['camino_alternativo']=dict(desde=None,hasta=None,nota="Camino alternativo presente durante todo el proyecto (dibujo de Fer, 17 dic 2026)",
    lineas=json.load(open('/home/user/repo/herramientas/informacion_obra/camino_alternativo_px_a_plano.json'))['camino'])
json.dump(out,open('/home/user/repo/data/informacion_obra.json','w'),ensure_ascii=False,separators=(',',':'))

# ---- faena: urbanizadora por tramo e instalaciones (Fer, 17 dic 2026) ----
cent={}
for f in json.load(open('/home/user/repo/data/plano.json'))['features']:
    pr=f['properties']
    if pr['elemento']=='sitio':
        c=Polygon(f['geometry']['coordinates'][0]).buffer(0); p=c.representative_point() if not c.contains(c.centroid) else c.centroid
        cent[pr['sitio']]=[round(p.x,1),round(p.y,1)]
    if pr['elemento']=='acceso': cent[('acceso',pr['sitio'])]=pos.get(pr['sitio']) or cent.get(('acceso',pr['sitio']))
eds=json.load(open('/home/user/repo/data/contexto.json'))['edificios']
from shapely.geometry import MultiPolygon
ed=MultiPolygon([Polygon(e['puntos']) for e in eds]).centroid
URB={1:("2027-01-11","2027-01-22"),2:("2027-01-25","2027-02-12"),3:("2027-02-15","2027-03-05")}
for t in out['tramos']: t['urbanizadora']=dict(zip(('desde','hasta'),URB[int(t['tramo'])]))
H,D="2027-01-14","2027-01-15"   # "hasta el 15 de enero" = último día 14; "desde el 15" = primer día 15
def ins(nombre,empresa,tipo,ubic,xy,desde=None,hasta=None):
    return dict(nombre=nombre,empresa=empresa,tipo=tipo,ubicacion=ubic,x=xy[0],y=xy[1],desde=desde,hasta=hasta)
out['instalaciones']=[
  ins("Oficinas provisorias BI","BI","instalacion","Zona de los edificios",[round(ed.x,1),round(ed.y,1)],None,H),
  ins("Instalaciones CCP","CCP","instalacion","Sitio 37",cent[37],None,H),
  ins("Instalaciones CCP","CCP","instalacion","Sitio 38",cent[38],None,H),
  ins("Faena provisoria BI","BI","instalacion","Sitio 8",cent[8],None,H),
  ins("Oficinas definitivas BI","BI","instalacion","Sitio 18",cent[18],D,None),
  ins("Instalaciones CCP","CCP","instalacion","Sitio 19",cent[19],D,None),
  ins("Faena definitiva BI","BI","instalacion","Sitio 7",cent[7],D,None),
  ins("Acceso a la obra","","acceso","Sitio 3",cent[3],None,H),
  ins("Acceso a la obra","","acceso","Sitio 12",cent[12],D,None),
]
# camino alternativo dibujado por Fer en la pizarra (17 dic 2026), ya en coordenadas del plano
out['camino_alternativo']=dict(desde=None,hasta=None,nota="Camino alternativo presente durante todo el proyecto (dibujo de Fer, 17 dic 2026)",
    lineas=json.load(open('/home/user/repo/herramientas/informacion_obra/camino_alternativo_px_a_plano.json'))['camino'])
json.dump(out,open('/home/user/repo/data/informacion_obra.json','w'),ensure_ascii=False,separators=(',',':'))
print(sum(s['superficie'] for s in sitios), sum(1 for s in sitios if isinstance(s['orden'],int)))
