import json, re, pymupdf as fitz
raw=json.load(open('raw.json'))
txt=fitz.open('/home/user/pdf/plano.pdf')[0].get_text()
sit={}
for m in re.finditer(r"SITIO (\d+)\n(\S+)\n([\d.,]+) m²",txt):
    sit[int(m[1])]=dict(codigo=m[2],superficie=float(m[3].replace('.','').replace(',','.')))
assert len(sit)==48
orden=[6,5,1,2,30,31,32,33,34,35,36,3,47,48,9,10,11,40,41,42,43,25,44,45,46,39]
ref={3:"Acceso",4:"Casa piloto"}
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
json.dump(out,open('/home/user/repo/data/informacion_obra.json','w'),ensure_ascii=False,separators=(',',':'))
print(sum(s['superficie'] for s in sitios), sum(1 for s in sitios if isinstance(s['orden'],int)))
