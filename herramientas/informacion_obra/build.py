import json, re, pymupdf as fitz
raw=json.load(open('raw.json'))
txt=fitz.open('/home/user/pdf/plano.pdf')[0].get_text()
sit={}
for m in re.finditer(r"SITIO (\d+)\n(\S+)\n([\d.,]+) m²",txt):
    sit[int(m[1])]=dict(codigo=m[2],superficie=float(m[3].replace('.','').replace(',','.')))
assert len(sit)==48
orden=[6,5,1,2,30,31,32,33,34,35,36,3,47,48,9,10,11,40,41,42,43,25,44,45,46,39]
ref={3:"Acceso",4:"Casa piloto"}
sitios=[]
for n in range(1,49):
    o = orden.index(n)+1 if n in orden else ("P" if n==4 else None)
    d=dict(sitio=n,**sit[n],orden=o,referencia=ref.get(n,""))
    if o is not None:
        d['x'],d['y']=raw['ocs'][str(o)]
    sitios.append(d)
nombres={1:"Tramo 1",2:"Tramo 2",3:"Tramo 3"}
out=dict(
  fuente="Loma_La_Cruz_Norte_Vectorial_v3.pdf (Sitios y orden de construcción), llevado al plano base de la app por ajuste de los deslindes",
  tramos=[dict(tramo=k,nombre=nombres[int(k)],poligonos=v,etiquetas=[[l['x'],l['y']] for l in raw['lab'] if l['tramo']==int(k)]) for k,v in raw['tramos'].items()],
  limite_primera_etapa=[l for l in raw['limite'] if len(l)>2],
  sitios=sitios)
json.dump(out,open('/home/user/repo/data/informacion_obra.json','w'),ensure_ascii=False,separators=(',',':'))
print(sum(s['superficie'] for s in sitios), sum(1 for s in sitios if isinstance(s['orden'],int)))
