"""Loma La Cruz: avance de obra vs carta Gantt (terrazas, muros de contención, fundaciones de casas, alcantarillado,
aguas lluvias y electricidad)."""
from __future__ import annotations

import base64
import json
import re
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import storage

st.set_page_config(page_title="Loma La Cruz · Avance de obra", page_icon="🏗️", layout="wide")

ESTADOS = ["No iniciado", "En proceso", "Listo"]
RANGO = {e: i for i, e in enumerate(ESTADOS)}
COLOR = {
    "Listo": "#3BAA5C", "En proceso": "#F2C94C", "No iniciado": "#C9CDD2", "Sin fecha": "#EEEEEE",
    "Coincide": "#3BAA5C", "Atrasado": "#E0605E", "Adelantado": "#3AAEF0",
}
AHORA = datetime.now(ZoneInfo("America/Santiago"))
HOY = AHORA.date()


def viernes(d: date) -> date:
    """El viernes de esa semana o el anterior."""
    return d - timedelta(days=(d.weekday() - 4) % 7)


# Corte semanal de avance (Fer): cambia el viernes a las 12:00 (hora de Chile). Hasta esa hora la página sigue en el
# corte del viernes anterior y lo cargado queda con esa fecha; desde las 12:00 pasa al corte de ese viernes.
CORTE_ACTUAL = viernes((AHORA - timedelta(hours=12)).date())


# ---------- datos ----------
DATA_DIR = Path(__file__).parent / "data"


# Los archivos de data/ se leen una vez y quedan en caché. La caché lleva la fecha de modificación del
# archivo, así cuando un commit cambia el archivo la app lo vuelve a leer sin tener que reiniciarla.
@st.cache_data
def _leer_json(nombre: str, version: float) -> dict:
    return json.loads((DATA_DIR / nombre).read_text(encoding="utf-8"))


def _json(nombre: str) -> dict:
    return _leer_json(nombre, (DATA_DIR / nombre).stat().st_mtime)


def leer_plano():
    return _plano((DATA_DIR / "plano.json").stat().st_mtime)


@st.cache_data
def _plano(version: float):
    out = []
    for f in _json("plano.json")["features"]:
        ring = f["geometry"]["coordinates"][0]
        p = f["properties"]
        out.append({"sitio": p["sitio"], "elemento": p["elemento"], "tipo": p["tipo"],
                    "x": [q[0] for q in ring], "y": [q[1] for q in ring]})
    return out


def leer_muros() -> list[dict]:
    """Tramos de muro de DashboardMuros llevados al plano de Fer (herramientas/plano_unico.py)."""
    return _json("muros.json")["tramos"]


def leer_casas() -> list[dict]:
    """Planta de cada casa (del plano LLC_Plano_dashboard_simple), en el mismo sistema que plano.json."""
    return _json("casas.json")["casas"]


def leer_alcantarillado() -> dict:
    """Red de alcantarillado del plano Urb_ALC_rev15 llevada a este plano (herramientas/alcantarillado/gen_alc.py):
    tramos entre cámaras, cámaras, colector existente y uniones domiciliarias."""
    return _json("alcantarillado.json")


def base_alcantarillado() -> pd.DataFrame:
    return pd.DataFrame([{"tramo": storage._tramo_alc(t["id"]), "nombre": f"C.I. {t['desde']} → C.I. {t['hasta']}",
                          "ci_desde": t["desde"], "ci_hasta": t["hasta"], "largo": t["largo"]}
                         for t in leer_alcantarillado()["tramos"]])


def leer_aguas_lluvias() -> dict:
    """Red de aguas lluvias del plano all_REV16 llevada a este plano (herramientas/aguas_lluvias/gen_all.py):
    drenes de fondo de patio, tramos de colector, estanques de retención y sumideros, más las cámaras."""
    return _json("aguas_lluvias.json")


TIPO_ALL = {"dren": "Dren fondo de patio", "colector": "Colector", "estanque": "Estanque de retención",
            "sumidero": "Sumidero"}
PLURAL_ALL = {"dren": "drenes de fondo de patio", "colector": "tramos de colector", "estanque": "estanques",
              "sumidero": "sumideros"}


def base_aguas_lluvias() -> pd.DataFrame:
    return pd.DataFrame([{"elemento": storage._elemento_all(e["id"]), "tipo": e["tipo"], "nombre": e["nombre"],
                          "largo": e["largo"]} for e in leer_aguas_lluvias()["elementos"]])


def leer_electricidad() -> dict:
    """Red eléctrica del plano ENEL llevada a este plano (herramientas/electricidad/gen_elec.py): zanjas de media y baja
    tensión entre cámaras y acometida de cada casa, más las cámaras y la red MT existente."""
    return _json("electricidad.json")


TIPO_ELEC = {"bt": "Baja tensión (zanja y ductos)", "mt": "Media tensión (zanja y ductos)", "acometida": "Acometidas"}
PLURAL_ELEC = {"bt": "zanjas de baja tensión", "mt": "zanjas de media tensión", "acometida": "acometidas"}


def calle_elec(e: dict) -> str:
    """Por dónde va una zanja: "Pasaje 4", "Calle principal, PK 91 a 139"."""
    if "pk" not in e:
        return e.get("calle", "")
    a, b = e["pk"]
    return f"Calle principal, PK {a}" + ("" if a == b else f" a {b}")


def base_electricidad() -> pd.DataFrame:
    return pd.DataFrame([{"elemento": storage._elemento_all(e["id"]), "tipo": e["tipo"], "nombre": e["nombre"],
                          "calle": calle_elec(e), "largo": e["largo"]} for e in leer_electricidad()["elementos"]])


def base_sitios() -> pd.DataFrame:
    """Una fila por sitio (terrazas y fundaciones se presentan por sitio)."""
    return pd.DataFrame(sorted(({"sitio": f["sitio"], "tipo": f["tipo"]} for f in leer_plano() if f["elemento"] == "sitio"),
                               key=lambda r: r["sitio"]))


def gantt_terrazas_por_sitio(gantt: pd.DataFrame) -> pd.DataFrame:
    """La Gantt de terrazas trae acceso y living (fondo de patio aún sin fechas): el sitio va del primer inicio al último fin."""
    g = gantt[gantt["terraza"].isin(["acceso", "living"])]
    return g.groupby("sitio", as_index=False).agg(inicio=("inicio", "min"), fin=("fin", "max"))


def estados_terrazas_por_sitio(estados: pd.DataFrame) -> pd.DataFrame:
    """Historial por sitio a partir del de acceso y living: Listo cuando ambas terrazas están listas,
    En proceso cuando alguna empezó y No iniciado si ninguna."""
    ev = estados[estados["terraza"].isin(["acceso", "living"]) & estados["fecha"].notna() & estados["estado"].isin(ESTADOS)]
    filas = []
    for sitio, g in ev.sort_values(["fecha", "registrado"]).groupby("sitio"):
        est, ant = {"acceso": "No iniciado", "living": "No iniciado"}, "No iniciado"
        for fecha, h in g.groupby("fecha", sort=True):
            for r in h.itertuples():
                est[r.terraza] = r.estado
            nuevo = ("Listo" if all(e == "Listo" for e in est.values())
                     else "No iniciado" if all(e == "No iniciado" for e in est.values()) else "En proceso")
            if nuevo != ant:
                filas.append({"sitio": sitio, "estado": nuevo, "fecha": fecha, "registrado": h["registrado"].max()})
                ant = nuevo
    return pd.DataFrame(filas, columns=["sitio", "estado", "fecha", "registrado"])


def base_muros() -> pd.DataFrame:
    return pd.DataFrame([{"tramo": t["id"], "muro": t["muro"], "zona": t["zona"], "sitio": t["sitio"],
                          "dibujado": bool(t["partes"])} for t in leer_muros()])


UNID_POR_M = 25.0   # unidades del plano por metro (mediana de los 48 sitios contra su superficie oficial)


@st.cache_data
def m2_terrazas(version: float) -> dict[int, float]:
    """Superficie de acceso + living de cada sitio, medida en el plano."""
    out: dict[int, float] = {}
    for f in leer_plano():
        if f["elemento"] in ("acceso", "living"):
            x, y = f["x"], f["y"]
            area = abs(sum(x[i - 1] * y[i] - x[i] * y[i - 1] for i in range(len(x)))) / 2
            out[f["sitio"]] = out.get(f["sitio"], 0) + area / UNID_POR_M ** 2
    return out


def metros_muros() -> dict[str, float]:
    """Largo de cada tramo de muro, medido en el plano."""
    return {t["id"]: sum(math.dist(p, q) for linea in t["partes"] for p, q in zip(linea, linea[1:])) / UNID_POR_M
            for t in leer_muros()}


def cantidades(df: pd.DataFrame, frente: str) -> pd.DataFrame:
    """Agrega a cada elemento lo que usa la tabla real | planificado: fila (nombre), grupo, cantidad y unidad."""
    d = df.copy()
    if frente == "muros":
        d = d.sort_values(["zona", "sitio", "tramo"])
        d["fila"] = "Muro " + d["muro"]
        d["grupo"] = d["zona"].map({"casa": "Zona casa", "patio": "Fondo de patio"})
        d["cantidad"], d["unidad"] = d["tramo"].map(metros_muros()), "m"
    elif frente == "alcantarillado":
        d["fila"], d["grupo"], d["cantidad"], d["unidad"] = d["nombre"], "", d["largo"], "m"
    elif frente == "aguas_lluvias":
        d["fila"], d["grupo"] = d["nombre"], d["tipo"].map(TIPO_ALL)
        lineal = d["tipo"].isin(["dren", "colector"])
        d["cantidad"], d["unidad"] = d["largo"].where(lineal, 1.0), lineal.map({True: "m", False: "un"})
        d = d.sort_values("grupo", key=lambda g: g.map({v: i for i, v in enumerate(
            TIPO_ALL[t] for t in ("colector", "estanque", "dren", "sumidero"))}), kind="stable")
    elif frente == "electricidad":
        d["fila"] = d["nombre"] + d["calle"].map(lambda c: f" · {c}" if c else "")
        d["grupo"] = d["tipo"].map(TIPO_ELEC)
        zanja = d["tipo"] != "acometida"
        d["cantidad"], d["unidad"] = d["largo"].where(zanja, 1.0), zanja.map({True: "m", False: "un"})
        d = d.sort_values("grupo", key=lambda g: g.map({v: i for i, v in enumerate(TIPO_ELEC.values())}), kind="stable")
    else:
        d = d.sort_values("sitio")
        d["fila"], d["grupo"] = "Sitio " + d["sitio"].astype(str), ""
        if frente == "fundaciones":
            d["cantidad"], d["unidad"] = 1.0, "un"
        else:
            d["cantidad"] = d["sitio"].map(m2_terrazas((DATA_DIR / "plano.json").stat().st_mtime))
            d["unidad"] = "m²"
    d["cantidad"] = d["cantidad"].astype(float).round(1)
    return d


def tabla_real_planificado(d: pd.DataFrame, columna: str) -> str:
    """Tabla HTML de un grupo: nombre | real | planificado, con los totales y los % siempre a la vista al pie.
    Lo que está en proceso o listo suma su cantidad completa (Fer, 22 dic 2026)."""
    unidad, total = d["unidad"].iloc[0], d["cantidad"].sum()
    hay_plan = (d["plan"] != "Sin fecha").any()
    fondo = {"Listo": "#D5EEDC", "En proceso": "#FBEFC4"}
    borde = "border:0;border-bottom:1px solid #E3E6EA;padding:5px 12px"

    def celda(estado: str, cantidad: float) -> str:
        if estado in fondo:
            return (f"<td style='{borde};text-align:right;background:{fondo[estado]};color:#1F2328'>"
                    f"<b>{_num(cantidad)} {unidad}</b> · {estado}</td>")
        return f"<td style='{borde};text-align:right;color:#8A9099'>{'Sin fecha' if estado == 'Sin fecha' else '—'}</td>"

    def suma(col: str) -> float:
        return d.loc[d[col].isin(["En proceso", "Listo"]), "cantidad"].sum()

    real, plan = suma("real"), suma("plan")
    pct = lambda v: f"{100 * v / total:.1f} %".replace(".", ",") if total else "—"
    filas = "".join(f"<tr><td style='{borde}'>{r.fila}</td>{celda(r.real, r.cantidad)}{celda(r.plan, r.cantidad)}</tr>"
                    for r in d.itertuples())
    cab = "position:sticky;top:0;background:#1F2328;color:white;border:0;padding:7px 12px"
    pie = "background:#E9ECF0;color:#1F2328;border:0;padding:7px 12px;font-weight:700"
    fila_pie = lambda nombre, a, b: (f"<tr><td style='{pie}'>{nombre}</td><td style='{pie};text-align:right'>{a}</td>"
                                     f"<td style='{pie};text-align:right'>{b}</td></tr>")
    return (
        "<div style='max-height:640px;overflow:auto;border:1px solid #D0D4DA;border-radius:8px'>"
        "<table style='width:100%;border-collapse:separate;border-spacing:0;margin:0;font-size:0.92rem'>"
        f"<thead><tr><th style='{cab};text-align:left'>{columna}</th><th style='{cab};text-align:right'>Real</th>"
        f"<th style='{cab};text-align:right'>Planificado</th></tr></thead><tbody>{filas}</tbody>"
        "<tfoot style='position:sticky;bottom:0'>"
        + fila_pie(f"Total ({unidad}) de {_num(total)}", f"{_num(real)} {unidad}",
                   f"{_num(plan)} {unidad}" if hay_plan else "Sin programa")
        + fila_pie("% de avance", pct(real), pct(plan) if hay_plan else "—") + "</tfoot></table></div>")


def estado_a_fecha(base: pd.DataFrame, gantt: pd.DataFrame, estados: pd.DataFrame, corte: date,
                   clave: list[str]) -> pd.DataFrame:
    """Una fila por elemento (sitio o tramo de muro): estado planificado, estado real y comparación al corte."""
    g = gantt[clave + ["inicio", "fin"]].drop_duplicates(clave, keep="last")
    df = base.merge(g, on=clave, how="left")

    ev = estados[estados["fecha"].notna() & estados["estado"].isin(ESTADOS)]
    ev = ev[ev["fecha"] <= corte].sort_values(["fecha", "registrado"])
    ult = ev.groupby(clave).tail(1)[clave + ["estado", "fecha"]]
    df = df.merge(ult.rename(columns={"estado": "real", "fecha": "desde"}), on=clave, how="left")
    df["real"] = df["real"].fillna("No iniciado")

    def plan(r):
        if pd.isna(r["inicio"]) or pd.isna(r["fin"]):
            return "Sin fecha"
        return "No iniciado" if corte < r["inicio"] else "En proceso" if corte < r["fin"] else "Listo"

    df["plan"] = df.apply(plan, axis=1)

    def comp(r):
        if r["plan"] == "Sin fecha":
            return "Sin fecha"
        if r["real"] == r["plan"]:
            return "No iniciado" if r["real"] == "No iniciado" else "Coincide"
        return "Atrasado" if RANGO[r["real"]] < RANGO[r["plan"]] else "Adelantado"

    df["comparacion"] = df.apply(comp, axis=1)
    return df


def fecha_txt(d) -> str:
    if d is None or pd.isna(d):
        return "—"
    m = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    return f"{d.day} {m[d.month - 1]} {d.year}"


# ---------- dibujo ----------
# Un solo plano para los tres frentes (LLC_Plano_dashboard_simple de Fer): contexto, edificios, terrazas, casas,
# deslindes de sitio y números se dibujan igual en todas las vistas; cada frente pinta solo su propia capa
# (terrazas, muros o casas) y lo demás queda en gris claro.
FONDO = "#F4F5F7"          # terrazas y casas cuando no son el frente que se mira
BORDE_SITIO = "#5A5F66"


def leer_contexto() -> dict:
    """Calles y bordes (capa CONTEXTO), edificios ED-1 y ED-2 y posición de los números de sitio."""
    return _json("contexto.json")


def _lineas(lista):
    xs, ys = [], []
    for linea in lista:
        xs += [p[0] for p in linea] + [None]
        ys += [p[1] for p in linea] + [None]
    return xs, ys


def _trazo(fig: go.Figure, lista, color: str, ancho: float, relleno: str | None = None):
    """Varias líneas o polígonos sin información al pasar el mouse, en una sola capa."""
    xs, ys = _lineas(lista)
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=color, width=ancho), hoverinfo="skip",
                             showlegend=False, **({"fill": "toself", "fillcolor": relleno} if relleno else {})))


def _poligono(fig: go.Figure, x, y, relleno: str, borde: str, ancho: float, texto: str):
    fig.add_trace(go.Scatter(x=x, y=y, fill="toself", mode="lines", fillcolor=relleno, line=dict(color=borde, width=ancho),
                             hoveron="fills", hoverinfo="text", text=texto, showlegend=False))


def plano(terraza=None, casa=None, muros=None, alto: int = 470, extra=None, ancho_lineas: float = 3,
          debajo=None) -> go.Figure:
    """terraza(f) y casa(c) devuelven (color, texto) para pintar esa capa; muros es una lista de (partes, color, texto)
    (también se usa para los tramos de alcantarillado); extra(fig) agrega capas encima (cámaras); debajo(fig) pinta
    zonas bajo las líneas del plano (calles, deslindes), para que queden como parte del dibujo y no como un parche."""
    ctx, feats = leer_contexto(), leer_plano()
    tipos = {f["sitio"]: f["tipo"] for f in feats if f["elemento"] == "sitio"}
    fig = go.Figure()
    terrazas = [f for f in feats if f["elemento"] != "sitio"]
    if terraza:
        for f in terrazas:
            color, texto = terraza(f)
            _poligono(fig, f["x"], f["y"], color, "white", 0.8, texto)
    else:
        _trazo(fig, [list(zip(f["x"], f["y"])) for f in terrazas], "white", 0.8, FONDO)
    if debajo:
        debajo(fig)
    _trazo(fig, ctx["contexto"], "#B8BDC4", 0.8)
    _trazo(fig, [e["puntos"] for e in ctx["edificios"]], "#8C93A0", 0.8, "#E4E7EC")
    if casa:
        for c in leer_casas():
            color, texto = casa(c)
            _poligono(fig, [p[0] for p in c["puntos"]], [p[1] for p in c["puntos"]], color, BORDE_SITIO, 0.8, texto)
    else:
        _trazo(fig, [c["puntos"] for c in leer_casas()], "#BFC4CB", 0.6)
    _trazo(fig, [list(zip(f["x"], f["y"])) for f in feats if f["elemento"] == "sitio"], BORDE_SITIO, 0.9)
    for partes, color, texto in muros or []:
        xs, ys = _lineas(partes)
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=color, width=ancho_lineas), hoverinfo="text",
                                 text=texto, showlegend=False))
    if extra:
        extra(fig)
    eds = ctx["edificios"]
    fig.add_trace(go.Scatter(
        x=[sum(p[0] for p in e["puntos"][:-1]) / (len(e["puntos"]) - 1) for e in eds],
        y=[sum(p[1] for p in e["puntos"][:-1]) / (len(e["puntos"]) - 1) for e in eds],
        mode="text", text=[e["nombre"] for e in eds], textfont=dict(size=10, color="#5A5F66"), hoverinfo="skip", showlegend=False,
    ))
    num = ctx["numeros"]
    fig.add_trace(go.Scatter(
        x=[n["x"] for n in num], y=[n["y"] for n in num], mode="text", text=[str(n["sitio"]) for n in num],
        textfont=dict(size=11, color="#111"), hovertext=[f"Sitio {n['sitio']} · Casa {tipos.get(n['sitio'], '')}" for n in num],
        hoverinfo="text", showlegend=False,
    ))
    return _formato(fig, alto)


def _detalle(r, columna: str) -> str:
    return ((f"<br>Fechas planificadas: {fecha_txt(r.inicio)} → {fecha_txt(r.fin)}" if r.plan != "Sin fecha" else "<br>Sin fechas planificadas")
            + f"<br>Planificado: {r.plan}<br>Real: {r.real}"
            + (f" (desde {fecha_txt(r.desde)})" if not pd.isna(r.desde) else "")
            + (f"<br><b>{r.comparacion}</b>" if columna == "comparacion" else ""))


def mapa_terrazas(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    """Estado de terrazas presentado por sitio: acceso y living llevan el color del sitio; el fondo de patio,
    que aún no tiene fechas en la Gantt, queda en blanco."""
    by = {r.sitio: r for r in df.itertuples()}

    def terraza(f):
        r = by.get(f["sitio"])
        if f["elemento"] == "fondo_patio":
            return COLOR["Sin fecha"], f"<b>Sitio {f['sitio']} · fondo de patio</b><br>Aún sin fechas planificadas"
        titulo = f"<b>Sitio {f['sitio']} · acceso y living</b><br>Casa {f['tipo']}"
        if r is None:
            return COLOR["Sin fecha"], titulo
        return COLOR.get(getattr(r, columna), "#EEEEEE"), titulo + _detalle(r, columna)

    return plano(terraza=terraza, alto=alto)


def mapa_muros(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    by = {r.tramo: r for r in df.itertuples()}
    muros = []
    for t in leer_muros():
        if not t["partes"]:
            continue
        r = by[t["id"]]
        valor = getattr(r, columna)
        zona = "zona casa" if t["zona"] == "casa" else "zona patio"
        # mismo trazo continuo en todos los planos (zona casa y fondo de patio); sin fechas en la Gantt se pinta
        # gris como "No iniciado" (el detalle queda en el cuadro al pasar el mouse)
        color = COLOR["No iniciado"] if valor == "Sin fecha" else COLOR.get(valor, "#9AA0A6")
        muros.append((t["partes"], color, f"<b>Muro {t['muro']} · {zona}</b><br>Sitio {t['sitio']}" + _detalle(r, columna)))
    return plano(muros=muros, alto=alto)


def mapa_alcantarillado(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    """Cada tramo entre cámaras con su color; el colector existente en gris segmentado y las cámaras como puntos."""
    red = leer_alcantarillado()
    by = {r.tramo: r for r in df.itertuples()}
    tramos = []
    for t in red["tramos"]:
        r = by[storage._tramo_alc(t["id"])]
        valor = getattr(r, columna)
        color = COLOR["No iniciado"] if valor == "Sin fecha" else COLOR.get(valor, "#9AA0A6")
        tramos.append((t["partes"], color, f"<b>Tramo C.I. {t['desde']} → C.I. {t['hasta']}</b><br>{t['largo']:.0f} m · PVC D=200 mm"
                       + _detalle(r, columna)))

    def extra(fig: go.Figure):
        xs, ys = _lineas(red["colector_existente"])
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color="#8C93A0", width=2, dash="dash"),
                                 hoverinfo="skip", showlegend=False))
        cams = red["camaras"]
        fig.add_trace(go.Scatter(
            x=[c["x"] for c in cams], y=[c["y"] for c in cams], mode="markers",
            marker=dict(size=7, color="white", line=dict(color="#1F2328", width=1.2)),
            hovertext=[f"<b>C.I. {c['ci']}</b>" + (f"<br>Cota tapa {c['cota_tapa']:.2f} · radier {c['cota_radier']:.2f}"
                                                   if c["cota_tapa"] and c["cota_radier"] else "")
                       + (f"<br>Altura {c['altura']:.2f} m" if c["altura"] else "") for c in cams],
            hoverinfo="text", showlegend=False))

    return plano(muros=tramos, alto=alto, extra=extra, ancho_lineas=4)


def mapa_aguas_lluvias(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    """Cada elemento de la red con su color: drenes y colectores como líneas, estanques como rectángulos y sumideros
    como cuadrados con su descarga; las cámaras como círculos (sin estado)."""
    red = leer_aguas_lluvias()
    by = {r.elemento: r for r in df.itertuples()}
    lineas, puntos = [], []
    for e in red["elementos"]:
        r = by[storage._elemento_all(e["id"])]
        valor = getattr(r, columna)
        color = COLOR["No iniciado"] if valor == "Sin fecha" else COLOR.get(valor, "#9AA0A6")
        texto = (f"<b>{e['nombre']}</b>" + (f"<br>{e['detalle']}" if e.get("detalle") else "")
                 + (f"<br>{e['largo']:.0f} m" if e["largo"] and e["tipo"] in ("dren", "colector") else "")
                 + (f"<br>Descarga {e['largo']:.0f} m" if e["largo"] and e["tipo"] == "sumidero" else "")
                 + _detalle(r, columna))
        if e["partes"]:
            lineas.append((e["partes"], color, texto))
        if e.get("punto"):
            puntos.append((e["punto"], color, texto, "square" if e["tipo"] == "sumidero" else "square-open"))

    def extra(fig: go.Figure):
        cams = red["camaras"]
        fig.add_trace(go.Scatter(
            x=[c["x"] for c in cams], y=[c["y"] for c in cams], mode="markers",
            marker=dict(size=7, color="white", line=dict(color="#1F2328", width=1.2)),
            hovertext=[f"<b>C.I. {c['ci']}</b>" + (f"<br>Cota tapa {c['cota_tapa']:.2f} · radier {c['cota_radier']:.2f}"
                                                   if c["cota_tapa"] and c["cota_radier"] else "")
                       + (f"<br>Altura {c['altura']:.2f} m" if c["altura"] else "") for c in cams],
            hoverinfo="text", showlegend=False))
        for (x, y), color, texto, simbolo in puntos:
            fig.add_trace(go.Scatter(x=[x], y=[y], mode="markers", hovertext=[texto], hoverinfo="text", showlegend=False,
                                     marker=dict(size=8, symbol="square", color=color,
                                                 line=dict(color="#1F2328", width=1))))

    return plano(muros=lineas, alto=alto, extra=extra, ancho_lineas=4)


def capas_electricidad(fig: go.Figure):
    """Referencias de la red eléctrica: MT existente en gris segmentado y cámaras como círculos (sin estado)."""
    red = leer_electricidad()
    xs, ys = _lineas(red["mt_existente"])
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color="#8C93A0", width=2, dash="dash"),
                             hoverinfo="skip", showlegend=False))
    cams = red["camaras"]
    fig.add_trace(go.Scatter(x=[c["x"] for c in cams], y=[c["y"] for c in cams], mode="markers",
                             marker=dict(size=7, color="white", line=dict(color="#1F2328", width=1.2)),
                             hovertext=[f"<b>Cámara {c['ci'].replace('C35A', 'C35 (acceso)')}</b>" for c in cams],
                             hoverinfo="text", showlegend=False))


def trazos_electricidad(pinta) -> tuple:
    """Líneas de las zanjas y capa con las acometidas (más finas, con un triángulo en el empalme) y las referencias.
    pinta(elemento) devuelve (color, texto)."""
    zanjas, acometidas = [], []
    for e in leer_electricidad()["elementos"]:
        (acometidas if e["tipo"] == "acometida" else zanjas).append((e, *pinta(e)))

    def extra(fig: go.Figure):
        for e, color, texto in acometidas:
            xs, ys = _lineas(e["partes"])
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=color, width=2), hoverinfo="text", text=texto,
                                     showlegend=False))
        fig.add_trace(go.Scatter(x=[e["punto"][0] for e, *_ in acometidas], y=[e["punto"][1] for e, *_ in acometidas],
                                 mode="markers", hovertext=[t for *_, t in acometidas], hoverinfo="text", showlegend=False,
                                 marker=dict(size=8, symbol="triangle-up", color=[c for _, c, _ in acometidas],
                                             line=dict(color="#1F2328", width=1))))
        capas_electricidad(fig)

    return [(e["partes"], color, texto) for e, color, texto in zanjas], extra


def mapa_electricidad(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    by = {r.elemento: r for r in df.itertuples()}

    def pinta(e: dict) -> tuple[str, str]:
        r = by[storage._elemento_all(e["id"])]
        valor = getattr(r, columna)
        lugar = e.get("detalle") or r.calle
        return (COLOR["No iniciado"] if valor == "Sin fecha" else COLOR.get(valor, "#9AA0A6"),
                f"<b>{e['nombre']}</b>" + (f"<br>{lugar}" if lugar else "") + f"<br>{e['largo']:.0f} m" + _detalle(r, columna))

    zanjas, extra = trazos_electricidad(pinta)
    return plano(muros=zanjas, alto=alto, extra=extra, ancho_lineas=5)


def mapa_fundaciones(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    by = {r.sitio: r for r in df.itertuples()}

    def casa(c):
        r = by[c["sitio"]]
        return COLOR.get(getattr(r, columna), "#EEEEEE"), f"<b>Sitio {c['sitio']} · Casa {r.tipo}</b>" + _detalle(r, columna)

    return plano(casa=casa, alto=alto)


def _formato(fig: go.Figure, alto: int) -> go.Figure:
    fig.update_xaxes(visible=False, scaleanchor="y", scaleratio=1)
    fig.update_yaxes(visible=False)
    fig.update_layout(height=alto, margin=dict(l=0, r=0, t=0, b=0), plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)", hoverlabel=dict(bgcolor="white", font_color="#1F2328"),
                      dragmode="pan", template="plotly_white")
    return fig


def simbologia(items: list[str], conteo: dict | None = None):
    html = "<div style='padding:12px 14px;border-radius:10px;background:#F2F3F5;color:#1F2328'><b style='font-size:1.1rem'>Simbología</b>"
    for e in items:
        n = f" <span style='color:#666'>({conteo.get(e, 0)})</span>" if conteo is not None else ""
        html += (f"<div style='margin-top:10px'><span style='display:inline-block;width:18px;height:18px;"
                 f"border-radius:4px;background:{COLOR[e]};vertical-align:-4px;margin-right:8px'></span>{e}{n}</div>")
    st.markdown(html + "</div>", unsafe_allow_html=True)


# ---------- hoja Información de obra ----------
# Situación de la obra para tomar decisiones. Plano "Sitios y orden de construcción" (Loma_La_Cruz_Norte_Vectorial_v3.pdf)
# dibujado sobre el plano base de la app, con una línea de tiempo abajo (día a día) que muestra cómo cambia la faena:
# tramos en gris mientras trabaja la urbanizadora (no utilizables), instalaciones de faena, accesos, extintores y puntos
# eléctricos según sus fechas. Es aparte de los frentes (no usa la Gantt ni los estados).
# Orden de construcción (Fer, 17 dic 2026): el original del programa V5, pero el sitio 3 pasa a ser el 12.
TRAMO_COLOR = {1: "#C6F51A", 2: "#FF57B0", 3: "#00C8F0"}
TRAMO_FONDO = {1: "rgba(198,245,26,0.75)", 2: "rgba(255,87,176,0.10)", 3: "rgba(0,200,240,0.10)"}
GRIS_URB = "#8C9199"          # tramo con la urbanizadora trabajando: no utilizable
AZUL_ORDEN = "#173579"
EMPRESA_COLOR = {"BI": "#173579", "CCP": "#E07B00"}
ACCESO_COLOR = "#1E9E57"
CAMINO_COLOR = "#F27C00"
INICIO_LINEA, FIN_LINEA = date(2026, 12, 14), date(2027, 3, 15)
MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
DIA = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def leer_informacion_obra() -> dict:
    return _json("informacion_obra.json")


@st.cache_data
def _logo(empresa: str) -> str | None:
    """Logo de la empresa (data/logos/logo_<empresa>.png) como data URI para los pines del plano."""
    f = DATA_DIR / "logos" / f"logo_{empresa}.png"
    return "data:image/png;base64," + base64.b64encode(f.read_bytes()).decode() if f.exists() else None


def _m2(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _f(iso: str | None) -> date | None:
    return date.fromisoformat(iso) if iso else None


def _dm(d: date) -> str:
    return f"{d.day} {MES[d.month - 1]}"


def _vigente(d: date, x: dict) -> bool:
    return (x["desde"] is None or d >= _f(x["desde"])) and (x["hasta"] is None or d <= _f(x["hasta"]))


def _periodo(x: dict) -> str:
    if x["desde"] and x["hasta"]:
        return f"{_dm(_f(x['desde']))} → {_dm(_f(x['hasta']))}"
    if x["hasta"]:
        return f"hasta el {_dm(_f(x['hasta']))}"
    return f"desde el {_dm(_f(x['desde']))}" if x["desde"] else "siempre"


def _capas_faena(info: dict, d: date):
    """Capas que cambian con la fecha, siempre en el mismo número y orden (las usa cada cuadro de la animación):
    una por tramo, instalaciones, accesos, extintores y puntos eléctricos; más las etiquetas de los tramos."""
    capas, notas, imagenes = [], [], []
    for t in info["tramos"]:
        n, u = int(t["tramo"]), t["urbanizadora"]
        ini, fin = _f(u["desde"]), _f(u["hasta"])
        xs, ys = _lineas(t["poligonos"])
        trabajando = ini <= d <= fin
        estado = ("Urbanizadora trabajando: <b>no utilizable</b>" if trabajando else
                  "Liberado por la urbanizadora" if d > fin else "Urbanizadora aún no entra")
        texto = f"<b>{t['nombre']}</b><br>Urbanizadora: {_dm(ini)} → {_dm(fin)}<br>{estado}"
        if trabajando:
            capas.append(go.Scatter(x=xs, y=ys, mode="lines", fill="toself", fillcolor="rgba(140,145,153,0.85)",
                                    line=dict(width=0), fillpattern=dict(shape=""),
                                    hoveron="fills", hoverinfo="text", text=texto, showlegend=False))
        else:
            capas.append(go.Scatter(x=xs, y=ys, mode="lines", fill="toself", fillcolor=TRAMO_FONDO[n],
                                    line=dict(width=0),
                                    fillpattern=dict(shape="") if n == 1 else
                                    dict(shape="/", fgcolor=TRAMO_COLOR[n], size=9, solidity=0.35),
                                    hoveron="fills", hoverinfo="text", text=texto, showlegend=False))
        for x, y in t["etiquetas"]:
            notas.append(dict(x=x, y=y, showarrow=False, opacity=0.95, borderpad=3,
                              text=f"<b>{t['nombre']}</b>" + (" · urbanizadora" if trabajando else ""),
                              font=dict(size=11, color="white" if trabajando else "#1F2328"),
                              bgcolor=GRIS_URB if trabajando else TRAMO_COLOR[n]))
    vig = [i for i in info["instalaciones"] if _vigente(d, i)]
    ins = [i for i in vig if i["tipo"] == "instalacion"]
    acc = [i for i in vig if i["tipo"] == "acceso"]
    hover = lambda i: f"<b>{i['nombre']}</b><br>{i['ubicacion']} · {_periodo(i)}"
    # cada instalación con el logo de su empresa (imagen del layout); el marcador invisible da el cuadro al pasar el mouse
    capas.append(go.Scatter(
        x=[i["x"] for i in ins], y=[i["y"] for i in ins], mode="markers",   # sin texto en el plano (Fer): el nombre va al pasar el mouse
        marker=dict(size=34, color="rgba(0,0,0,0)"),
        hovertext=[hover(i) for i in ins], hoverinfo="text", showlegend=False))
    for i in ins:
        logo = _logo(i["empresa"])
        if logo:
            ancho, alto = (250, 100) if i["empresa"] == "CCP" else (150, 150)
            imagenes.append(dict(source=logo, xref="x", yref="y", x=i["x"], y=i["y"], sizex=ancho, sizey=alto,
                                 xanchor="center", yanchor="middle", sizing="contain", layer="above"))
    capas.append(go.Scatter(
        x=[i["x"] for i in acc], y=[i["y"] for i in acc], mode="markers+text", text=["Acceso"] * len(acc),
        textposition="bottom center", textfont=dict(size=11, color=ACCESO_COLOR),
        marker=dict(size=20, symbol="star", color=ACCESO_COLOR, line=dict(color="white", width=1.5)),
        hovertext=[hover(i) for i in acc], hoverinfo="text", showlegend=False))
    # extintores y puntos eléctricos (Fer): por ahora en cada instalación de faena vigente, de cualquier empresa
    capas.append(go.Scatter(
        x=[i["x"] - 70 for i in ins], y=[i["y"] - 160 for i in ins], mode="text",
        text=["🧯"] * len(ins), textfont=dict(size=18),
        hovertext=[f"<b>Extintor</b><br>{i['nombre']} · {i['ubicacion']}" for i in ins], hoverinfo="text", showlegend=False))
    capas.append(go.Scatter(
        x=[i["x"] + 70 for i in ins], y=[i["y"] - 160 for i in ins], mode="text",
        text=["⚡"] * len(ins), textfont=dict(size=18),
        hovertext=[f"<b>Punto eléctrico</b><br>{i['nombre']} · {i['ubicacion']}" for i in ins], hoverinfo="text",
        showlegend=False))
    # siempre el mismo número de imágenes: al animar, Plotly mezcla las listas por posición y dejaría logos viejos
    imagenes += [dict(source="", visible=False, x=0, y=0, xref="x", yref="y", sizex=1, sizey=1)] * (
        len(info["instalaciones"]) - len(imagenes))
    return capas, notas, imagenes


def mapa_informacion_obra(alto: int = 700) -> go.Figure:
    info = leer_informacion_obra()
    dias = [INICIO_LINEA + timedelta(days=i) for i in range((FIN_LINEA - INICIO_LINEA).days + 1)]
    hoy = min(max(HOY, INICIO_LINEA), FIN_LINEA)
    capas_hoy, notas_hoy, imagenes_hoy = _capas_faena(info, hoy)
    idx = []

    def zonas(fig: go.Figure):
        # tramos y camino alternativo ajustados a las calles y deslindes del plano base; van bajo sus líneas
        idx.extend(range(len(fig.data), len(fig.data) + 3))
        fig.add_traces(capas_hoy[:3])
        camino = info.get("camino_alternativo")
        if camino:
            xs, ys = _lineas(camino.get("franja") or camino["lineas"])
            fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", fill="toself", fillcolor="rgba(242,124,0,0.80)",
                                     line=dict(width=0), hoveron="fills", hoverinfo="text",
                                     text="<b>Camino alternativo</b><br>Presente durante todo el proyecto", showlegend=False))

    def extra(fig: go.Figure):
        xs, ys = _lineas(info["limite_primera_etapa"])
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=AZUL_ORDEN, width=3, dash="dash"),
                                 hoverinfo="text", text="Límite de la primera etapa", showlegend=False))
        con = [s for s in info["sitios"] if s["orden"] is not None]
        fig.add_trace(go.Scatter(
            x=[s["x"] for s in con], y=[s["y"] for s in con], mode="markers+text", text=[str(s["orden"]) for s in con],
            textfont=dict(size=11, color=AZUL_ORDEN, family="Arial Black"),
            marker=dict(size=22, color="white", line=dict(color=AZUL_ORDEN, width=2)),
            hovertext=[(f"<b>Casa piloto · Sitio {s['sitio']}</b>" if s["orden"] == "P" else
                        f"<b>Orden {s['orden']} · Sitio {s['sitio']}</b>")
                       + f"<br>Casa {s['codigo']} · {_m2(s['superficie'])} m²" for s in con],
            hoverinfo="text", showlegend=False))
        n0 = len(fig.data)
        fig.add_traces(capas_hoy[3:])                       # pines encima de todo lo demás
        idx.extend(range(n0, n0 + len(capas_hoy) - 3))

    fig = plano(alto=alto, extra=extra, debajo=zonas)
    for a in notas_hoy:
        fig.add_annotation(**a)
    for im in imagenes_hoy:
        fig.add_layout_image(**im)
    marco = []
    for d in dias:
        capas, notas, imagenes = _capas_faena(info, d)
        marco.append(go.Frame(name=d.isoformat(), data=capas, traces=idx, layout=dict(annotations=notas, images=imagenes)))
    fig.frames = marco
    anim = lambda dur: dict(mode="immediate", frame=dict(duration=dur, redraw=True), transition=dict(duration=0))
    fig.update_layout(
        margin=dict(l=0, r=0, t=0, b=110), height=alto + 110,
        sliders=[dict(
            active=dias.index(hoy), x=0.12, len=0.88, y=0, yanchor="top", pad=dict(t=40, b=0),
            currentvalue=dict(prefix="Fecha: ", font=dict(size=15, color="#1F2328"), xanchor="left"),
            font=dict(size=1, color="rgba(0,0,0,0)"), ticklen=3, tickcolor="#B8BDC4",
            bgcolor="#E4E7EC", activebgcolor=AZUL_ORDEN, bordercolor="#B8BDC4",
            steps=[dict(method="animate", label=f"{DIA[d.weekday()]} {d.day} {MES[d.month - 1]} {d.year}"
                        + (" · hoy" if d == HOY else ""), args=[[d.isoformat()], anim(0)]) for d in dias])],
        updatemenus=[dict(
            type="buttons", direction="left", x=0, y=0, yanchor="top", xanchor="left", pad=dict(t=48, r=8),
            showactive=False, bgcolor="white", bordercolor="#B8BDC4", font=dict(size=12),
            buttons=[dict(label="▶", method="animate", args=[None, dict(anim(180), fromcurrent=True)]),
                     dict(label="❚❚", method="animate", args=[[None], anim(0)])])],
    )
    return fig


def _tabla_html(filas: list[list[str]], cabecera: list[str]) -> str:
    th = "".join(f"<th style='text-align:left;padding:4px 6px;border-bottom:1px solid #D0D4DA'>{c}</th>" for c in cabecera)
    tr = "".join("<tr>" + "".join(f"<td style='padding:4px 6px;border-bottom:1px solid #EEF0F2'>{c}</td>" for c in f)
                 + "</tr>" for f in filas)
    return f"<table style='width:100%;border-collapse:collapse;font-size:0.85rem'><tr>{th}</tr>{tr}</table>"


def pagina_informacion_obra():
    info = leer_informacion_obra()
    sitios = pd.DataFrame(info["sitios"])
    con_orden = sitios[sitios["orden"].map(lambda o: isinstance(o, int))].sort_values("orden")
    piloto = sitios[sitios["orden"] == "P"]
    st.subheader("Información de obra")
    st.caption("Situación de la obra para tomar decisiones. Mueve la línea de tiempo bajo el plano (o presiona ▶) para "
               "ver cómo cambia la faena día a día: los tramos quedan en gris mientras trabaja la urbanizadora "
               "(no utilizables) y las instalaciones, accesos, extintores y puntos eléctricos aparecen según sus fechas.")
    hoy = HOY
    urb = [t for t in info["tramos"] if _f(t["urbanizadora"]["desde"]) <= hoy <= _f(t["urbanizadora"]["hasta"])]
    prox = sorted((t for t in info["tramos"] if _f(t["urbanizadora"]["desde"]) > hoy), key=lambda t: t["urbanizadora"]["desde"])
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Urbanizadora hoy", ", ".join(t["nombre"] for t in urb) if urb else "Sin tramo")
    c2.metric("Próximo tramo", f"{prox[0]['nombre']} · {_dm(_f(prox[0]['urbanizadora']['desde']))}" if prox else "—")
    c3.metric("Sitios con orden", len(con_orden))
    c4.metric("Casa piloto", f"Sitio {int(piloto['sitio'].iloc[0])}" if len(piloto) else "—")

    izq, der = st.columns([2.3, 1], gap="large")
    with izq:
        st.plotly_chart(mapa_informacion_obra(), width="stretch",
                        config={"scrollZoom": True, "displaylogo": False, "modeBarButtonsToRemove": ["select2d", "lasso2d"]})
    with der:
        cuadro = lambda c: (f"<span style='display:inline-block;width:30px;height:12px;border-radius:3px;vertical-align:0;"
                            f"margin-right:8px;background:{c}'></span>")
        icono = lambda estilo: f"<span style='display:inline-block;margin-right:8px;vertical-align:-2px;{estilo}'></span>"
        circulo = lambda t: (f"<span style='display:inline-block;width:20px;height:20px;border-radius:50%;"
                             f"border:2px solid {AZUL_ORDEN};color:{AZUL_ORDEN};font-weight:700;font-size:11px;"
                             f"text-align:center;line-height:17px;margin-right:8px'>{t}</span>")
        fila = lambda simbolo, texto: f"<div style='margin-top:7px'>{simbolo}{texto}</div>"
        html = ("<div style='padding:12px 14px;border-radius:10px;background:#F2F3F5;color:#1F2328'>"
                "<b style='font-size:1.1rem'>Simbología</b>")
        for n in (1, 2, 3):
            fondo = TRAMO_COLOR[n] if n == 1 else f"repeating-linear-gradient(135deg,{TRAMO_COLOR[n]} 0 3px,white 3px 6px)"
            html += fila(cuadro(fondo), f"Tramo {n}")
        html += fila(cuadro(GRIS_URB), "Urbanizadora trabajando (no utilizable)")
        html += fila(f"<span style='display:inline-block;width:30px;border-top:3px dashed {AZUL_ORDEN};vertical-align:4px;"
                     f"margin-right:8px'></span>", "Límite de la primera etapa")
        html += fila(circulo("1"), "Orden de construcción") + fila(circulo("P"), "Casa piloto")
        for emp, ancho in (("BI", 22), ("CCP", 44)):
            logo = _logo(emp)
            html += fila(f"<img src='{logo}' style='height:22px;width:{ancho}px;object-fit:contain;vertical-align:-6px;"
                         f"margin-right:8px'>" if logo else icono(f"width:14px;height:14px;background:{EMPRESA_COLOR[emp]}"),
                         f"Instalación {emp}")
        html += fila(f"<span style='display:inline-block;width:30px;border-top:5px solid {CAMINO_COLOR};vertical-align:3px;"
                     f"margin-right:8px'></span>", "Camino alternativo (todo el proyecto)")
        html += fila(f"<span style='color:{ACCESO_COLOR};font-size:18px;margin-right:8px'>★</span>", "Acceso a la obra")
        html += fila("<span style='font-size:18px;margin-right:8px'>🧯</span>", "Extintor")
        html += fila("<span style='font-size:18px;margin-right:8px'>⚡</span>", "Punto eléctrico")
        st.markdown(html + "</div>", unsafe_allow_html=True)
        st.write("")
        st.markdown("**Urbanizadora por tramo**")
        st.markdown(_tabla_html([[t["nombre"], _dm(_f(t["urbanizadora"]["desde"])), _dm(_f(t["urbanizadora"]["hasta"]))]
                                 for t in info["tramos"]], ["Tramo", "Desde", "Hasta"]), unsafe_allow_html=True)
        st.write("")
        st.markdown("**Instalaciones de faena y accesos**")
        st.markdown(_tabla_html([[i["nombre"], i["ubicacion"], _periodo(i)] for i in info["instalaciones"]],
                                ["Instalación", "Ubicación", "Fechas"]), unsafe_allow_html=True)
        st.caption("Extintores y puntos eléctricos: por ahora en cada instalación de faena, de cualquier empresa y en "
                   "cualquier fecha.")
    st.markdown("**Secuencia de construcción y casa piloto**")
    tabla = pd.concat([con_orden, piloto])[["orden", "sitio", "codigo", "superficie", "referencia"]]
    tabla["orden"] = tabla["orden"].astype(str)
    tabla["superficie"] = tabla["superficie"].map(_m2)
    tabla.columns = ["Orden", "Sitio", "Código", "Superficie (m²)", "Referencia"]
    with st.expander(f"Ver secuencia ({len(tabla)} sitios)"):
        st.dataframe(tabla, hide_index=True, width="stretch", height=35 * (len(tabla) + 1) + 3)
    st.caption("Fuente del plano: Loma La Cruz Norte · Sitios y orden de construcción (plano vectorial v3), llevado al "
               "plano base de la app. Orden de construcción: el del programa V5, con el sitio 3 en el orden 12.")


# ---------- hoja Programa semanal ----------
# Solo lo planificado del programa de urbanización (data/programa_urbanizacion.json, que sale de
# herramientas/programa_urbanizacion.py): para la semana elegida, qué tramos de cada partida deben estar completados y
# cuáles en proceso, y cuántos metros suman. No lee estados reales.
SIN_SEMANA = "Sin semana en el programa"
COLOR[SIN_SEMANA] = "#7C8798"
UNIDAD_PLURAL = {"m": "m", "terraza": "terrazas", "estanque": "estanques", "m de dren": "m de dren",
                 "sumidero": "sumideros", "m de MT": "m de MT", "acometida": "acometidas"}
DETALLE_UNIDAD = {"estanque": " (estanques)", "m de dren": " (drenes)", "sumidero": " (sumideros)",
                  "m de MT": " (media tensión)", "acometida": " (acometidas)"}   # filas aparte dentro de una partida


def _num(v: float) -> str:
    """Con coma decimal y sin decimales sobrantes: 1.191,5 · 352 · 2,63"""
    return f"{v:,.2f}".rstrip("0").rstrip(".").translate(str.maketrans(",.", ".,"))


def lunes_de(prog: dict, semana: int) -> date:
    return date.fromisoformat(prog["lunes_semana_1"]) + timedelta(days=7 * (semana - 1))


def termino_programado(partida: str, terminaciones: bool = True) -> str:
    """Término planificado de una partida, para el pie de su hoja. terminaciones: agrega cuándo termina la última línea."""
    prog = _json("programa_urbanizacion.json")
    t = next(p for p in prog["partidas"] if p["nombre"] == partida)["termino"]
    vie = lambda s: fecha_txt(lunes_de(prog, s) + timedelta(days=4))
    return (f"**Término planificado: viernes {vie(t['semana'])}**, según la fila {t['fila']} de PROGRAMA FLUJO (base), "
            f"\"{_linea_corta(t['linea'])}\"."
            + (f" Toda la partida, con sus terminaciones: viernes {vie(t['partida'])}." if terminaciones else ""))


def _linea_corta(nombre: str) -> str:
    return " + ".join(re.split(r", | ?/", parte)[0].strip() for parte in nombre.split(" + ")[:2])


def estado_programado(semanas: list[int], semana: int) -> str:
    """Completado si su última semana marcada ya pasó; en proceso desde la primera hasta la última, ambas incluidas."""
    return "Listo" if semanas[-1] < semana else "En proceso" if semanas[0] <= semana else "No iniciado"


def items_programa(partida: dict, semana: int) -> pd.DataFrame:
    return pd.DataFrame([{**i, "inicio": i["semanas"][0], "fin": i["semanas"][-1],
                          "estado": estado_programado(i["semanas"], semana)} for i in partida["items"]],
                        columns=["nombre", "unidad", "cantidad", "plano", "semanas", "inicio", "fin", "estado"])


def mapa_programa(partida: dict, items: pd.DataFrame, alto: int = 520) -> go.Figure | None:
    """Tramos de la partida sobre el plano. Solo hay trazado de aguas servidas, aguas lluvias y electricidad."""
    if partida["item"] == "4.1":
        red = leer_alcantarillado()
        trazos = [(storage._tramo_alc(t["id"]), f"C.I. {t['desde']} → C.I. {t['hasta']}", t["largo"], t["partes"])
                  for t in red["tramos"]]
    elif partida["item"] == "4.2":
        red = leer_aguas_lluvias()
        trazos = [(e["id"], e["nombre"], e["largo"], e["partes"]) for e in red["elementos"]
                  if e["tipo"] in ("colector", "estanque", "dren", "sumidero")]
    elif partida["item"] != "4.5":
        return None
    by = {pid: r for r in items.itertuples() for pid in r.plano}
    if partida["item"] == "4.5":
        def pinta(e: dict) -> tuple[str, str]:
            r, titulo = by.get(e["id"]), f"<b>{e['nombre']}</b><br>{_num(e['largo'])} m en el plano<br>"
            if r is None:
                return COLOR[SIN_SEMANA], titulo + SIN_SEMANA
            return COLOR[r.estado], (titulo + (f"{r.nombre}<br>" if e["tipo"] == "bt" else "")
                                     + f"{_semanas_txt(r)}<br><b>{NOMBRE_PROG[r.estado]}</b>")

        zanjas, capas = trazos_electricidad(pinta)
        return plano(muros=zanjas, alto=alto, extra=capas, ancho_lineas=5)
    lineas = []
    for pid, nombre, largo, partes in trazos:
        r = by.get(pid)
        if r is None:
            lineas.append((partes, COLOR[SIN_SEMANA], f"<b>{nombre}</b><br>{_num(largo)} m en el plano<br>{SIN_SEMANA}"))
        else:
            medida = r.unidad.capitalize() if r.unidad in ("estanque", "sumidero") else f"{_num(r.cantidad)} m"
            lineas.append((partes, COLOR[r.estado], f"<b>{r.nombre}</b><br>{medida}<br>{_semanas_txt(r)}"
                                                    f"<br><b>{NOMBRE_PROG[r.estado]}</b>"))

    def extra(fig: go.Figure):
        cams = red["camaras"]
        fig.add_trace(go.Scatter(x=[c["x"] for c in cams], y=[c["y"] for c in cams], mode="markers",
                                 marker=dict(size=6, color="white", line=dict(color="#1F2328", width=1)),
                                 hovertext=[f"<b>C.I. {c['ci']}</b>" for c in cams], hoverinfo="text", showlegend=False))

    return plano(muros=lineas, alto=alto, extra=extra, ancho_lineas=5)


NOMBRE_PROG = {"Listo": "Completado", "En proceso": "En proceso", "No iniciado": "Por iniciar"}


def _semanas_txt(r) -> str:
    return f"SEM {r.inicio}" if r.inicio == r.fin else f"SEM {r.inicio} a {r.fin}"


def pagina_programa_semanal():
    prog = _json("programa_urbanizacion.json")
    st.subheader("Programa semanal de urbanización")
    n = prog["semanas"]
    actual = min(max((HOY - lunes_de(prog, 1)).days // 7 + 1, 1), n)

    def rotulo(s: int) -> str:
        lun = lunes_de(prog, s)
        return f"SEM {s} · {_dm(lun)} al {fecha_txt(lun + timedelta(days=4))}" + (" · esta semana" if s == actual else "")

    semana = st.selectbox("Semana del programa", range(1, n + 1), index=actual - 1, format_func=rotulo)
    vie = _dm(lunes_de(prog, semana) + timedelta(days=4))
    st.caption(f"Solo lo planificado (no incluye avance real). **Completado**: su última semana en el programa es anterior a "
               f"la SEM {semana}. **En proceso**: tiene trabajo programado en la SEM {semana}, y se cuenta su largo completo.")

    # resumen: una fila por partida y unidad
    filas = []
    for p in prog["partidas"]:
        it = items_programa(p, semana)
        pct = 100 * sum(p["pct"][:semana])
        for u in (list(dict.fromkeys(it["unidad"])) or [None]):
            g = it[it["unidad"] == u]
            suma = lambda f: float(g.loc[f, "cantidad"].sum()) if u else None
            filas.append({"Ítem": p["item"], "Partida": p["nombre"] + DETALLE_UNIDAD.get(u, ""),
                          "Unidad": "m" if u in ("m de dren", "m de MT") else UNIDAD_PLURAL.get(u, "sin tramos"), "Completado": suma(g["estado"] == "Listo"),
                          "En proceso": suma(g["estado"] == "En proceso"),
                          f"Listo al vie {vie}": suma(g["fin"] <= semana), "Total con tramos": suma(g["fin"] > 0),
                          "% programado": None if u in DETALLE_UNIDAD else pct})
    resumen = pd.DataFrame(filas)
    cant = [c for c in resumen.columns if c not in ("Ítem", "Partida", "Unidad", "% programado")]
    pct_txt = lambda v: f"{v:.1f} %".replace(".", ",")
    celda = lambda c, v: "—" if pd.isna(v) else _num(v) if c in cant else pct_txt(v) if c == "% programado" else v
    alin = lambda c: f"text-align:{'left' if c in ('Ítem', 'Partida', 'Unidad') else 'right'};padding:5px 10px"
    st.markdown(
        "<table style='width:100%;border-collapse:collapse;font-size:0.9rem'><tr>"
        + "".join(f"<th style='{alin(c)};border-bottom:1px solid #D0D4DA'>{c}</th>" for c in resumen.columns) + "</tr>"
        + "".join("<tr>" + "".join(f"<td style='{alin(c)};border-bottom:1px solid #EEF0F2'>{celda(c, r[c])}</td>"
                                   for c in resumen.columns) + "</tr>" for r in resumen.to_dict("records"))
        + "</table>", unsafe_allow_html=True)
    st.caption(f"% programado: avance acumulado de la partida al cierre de la SEM {semana}, ponderado por monto. Las partidas "
               "\"sin tramos\" solo tienen ese porcentaje en el programa (gas viene con cantidad 0). En electricidad, alumbrado, telecomunicaciones, "
               "citofonía y pavimentación los metros son de calle (PK), no de ducto ni de solera.")

    st.markdown("#### Término planificado por partida")
    vie_txt = lambda s: fecha_txt(lunes_de(prog, s) + timedelta(days=4))
    st.markdown(_tabla_html([[p["item"], p["nombre"], f"{_linea_corta(p['termino']['linea'])} (fila {p['termino']['fila']})",
                              f"<b>{vie_txt(p['termino']['semana'])}</b>", vie_txt(p["termino"]["partida"])]
                             for p in prog["partidas"] if p["termino"]],
                            ["Ítem", "Partida", "Línea principal", "Termina la línea", "Termina toda la partida"]),
                unsafe_allow_html=True)
    st.caption("Viernes de la última semana con avance programado. Toda la partida incluye cámaras, tapas y terminaciones. "
               "No se consideran las líneas PROFORMA. Muros y fundaciones se rigen por su propia carta Gantt.")

    # detalle de una partida
    con_tramos = [p for p in prog["partidas"] if p["items"]]
    nombre = st.pills("Ver los tramos de", [p["nombre"] for p in con_tramos], default="Aguas servidas",
                      key="partida_programa") or "Aguas servidas"
    p = next(x for x in con_tramos if x["nombre"] == nombre)
    it = items_programa(p, semana)
    st.markdown(f"#### {p['nombre']} · SEM {semana}")
    for u in dict.fromkeys(it["unidad"]):
        g = it[it["unidad"] == u]
        txt = lambda f: f"{_num(g.loc[f, 'cantidad'].sum())} {UNIDAD_PLURAL[u]}"
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Completado", txt(g["estado"] == "Listo"))
        c2.metric("En proceso", txt(g["estado"] == "En proceso"))
        c3.metric(f"Listo al viernes {vie}", txt(g["fin"] <= semana), help="Completado más lo que termina esta semana.")
        c4.metric("Por iniciar", txt(g["estado"] == "No iniciado"))

    lin = p["linea"]
    if lin:
        metros = it.loc[it["unidad"] == "m", "cantidad"].sum()
        nota = (f"Contraste: según el % de la línea \"{lin['nombre']}\" ({_num(lin['cantidad'])} m), al cierre de la SEM "
                f"{semana} van {_num(round(lin['cantidad'] * sum(lin['pct'][:semana]), 1))} m.")
        falta = round(lin["cantidad"] - metros, 2)
        if falta > 0.5:
            nota += f" El programa no asigna semana a {_num(falta)} m de esa línea, que no están en los totales de arriba."
        st.info(nota)

    mapa = mapa_programa(p, it)
    if mapa:
        a, c = st.columns([8, 2])
        a.plotly_chart(mapa, width="stretch", key="m_programa")
        with c:
            en_plano = {pid for ids in it["plano"] for pid in ids}
            red = leer_alcantarillado()["tramos"] if p["item"] == "4.1" else leer_electricidad()["elementos"] if p["item"] == "4.5" else [
                e for e in leer_aguas_lluvias()["elementos"] if e["tipo"] in ("colector", "estanque", "dren")]
            fuera = [t for t in red if storage._tramo_alc(t["id"]) not in {storage._tramo_alc(i) for i in en_plano}]
            leyenda = [("Listo", "Completado"), ("En proceso", "En proceso"), ("No iniciado", "Por iniciar")]
            leyenda += [(SIN_SEMANA, SIN_SEMANA)] if fuera else []
            st.markdown("<div style='padding:12px 14px;border-radius:10px;background:#F2F3F5;color:#1F2328'><b>Simbología</b>"
                        + "".join(f"<div style='margin-top:10px'><span style='display:inline-block;width:18px;height:18px;border-radius:"
                                  f"4px;background:{COLOR[e]};vertical-align:-4px;margin-right:8px'></span>{t}</div>" for e, t in leyenda)
                        + "</div>", unsafe_allow_html=True)
            if fuera:
                st.caption("Sin semana: " + ", ".join(f"{t.get('nombre') or t['id']} ({_num(t['largo'])} m)" for t in fuera) + ".")
            if p["item"] == "4.1":
                st.caption("Los tramos intermedios que el programa no escribe van en la semana del tramo programado al que "
                           "descargan.")
            elif p["item"] == "4.5":
                st.caption("Los metros de baja tensión son de calle (PK), como en el programa; cada zanja del plano ENEL va en "
                           "las semanas de su tramo de calle. Media tensión y acometidas llevan las semanas de su línea.")
            else:
                st.caption("Drenes: línea \"Cámara Especial albañilería\" del programa, repartida según el orden "
                           "constructivo de los sitios. Sumideros: todos con las semanas de su línea, porque el programa "
                           "no los separa.")

    def tabla(estado: str):
        g = it[it["estado"] == estado]
        st.markdown(f"**{NOMBRE_PROG[estado]}** ({len(g)})")
        if g.empty:
            st.caption("Ninguno en esta semana.")
            return
        st.dataframe(pd.DataFrame({
            "Tramo": g["nombre"], "Cantidad": [f"{_num(r.cantidad)} {r.unidad}" for r in g.itertuples()],
            "Semanas": [_semanas_txt(r) for r in g.itertuples()],
            "Listo el": [_dm(lunes_de(prog, r.fin) + timedelta(days=4)) for r in g.itertuples()]}),
            hide_index=True, width="stretch", height=35 * (len(g) + 1) + 3)

    a, b = st.columns(2)
    with a:
        tabla("En proceso")
    with b:
        tabla("Listo")
    with st.expander("Por iniciar"):
        tabla("No iniciado")
    st.caption(f"Fuente: {prog['programa']}, hoja PROGRAMA FLUJO (base).")


# ---------- hoja Movimiento de tierra ----------
# Va antes de las terrazas. El plano muestra por sitio completo (sin dividir en acceso, living y fondo de patio) el % de
# escarpe y corte, como mapa de calor; no incluye rellenos. El real parte de la lámina "Avance y Proyección Corte TERR"
# (data/corte_sitios.csv) y se actualiza con lo que se cargue en la app. Los m³ de la partida, solo escarpe y
# excavación (Fer, 23 dic 2026), salen del programa (data/movimiento_tierra.json, que genera herramientas/movimiento_tierra.py).
AMARILLOS = ("#FFF7D1", "#EDB100")       # de 1 % a 99 %
SIN_DATO = "Sin dato"
NARANJO_ADICIONAL = "#F2700F"            # m³ adicionales del sitio: se muestran aparte, no suman al avance
BLANCO_SIN_DATO = "#FFFFFF"


def color_calor(p: float | None) -> str:
    """Verde al 100 %; amarillo más intenso mientras más avance; gris sin empezar; blanco sin dato."""
    if p is None or pd.isna(p):
        return BLANCO_SIN_DATO
    if p >= 100:
        return COLOR["Listo"]
    if p <= 0:
        return COLOR["No iniciado"]
    a, b = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in AMARILLOS)
    return "#" + "".join(f"{round(x + (y - x) * p / 100):02X}" for x, y in zip(a, b))


def pct_txt(p, sin: str = "—") -> str:
    return sin if p is None or pd.isna(p) else f"{_num(round(p, 1))} %"


def semana_de(prog: dict, d: date) -> int:
    return min(max((d - lunes_de(prog, 1)).days // 7 + 1, 0), len(prog["lineas"][0]["plan"]))


def leer_corte_sitios() -> pd.DataFrame:
    """Lámina de corte: m³ de escarpe y corte de cada sitio (geométricos), m³ a botadero (esponjados) y % de avance."""
    df = pd.read_csv(DATA_DIR / "corte_sitios.csv")
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
    df["m3"] = df["escarpe_m3"] + df["corte_m3"]
    return df


EXCAVACION = "3.1.2"                     # fila 16 del programa: da el % de la partida (Fer, 23 dic 2026)
ESPONJAMIENTO = 1.4                      # en la lámina, "ESC + CORTE c/esp" = (escarpe + corte) x 1,4


def corte_por_sitio(prog: dict, cargados: pd.DataFrame, corte: date) -> pd.DataFrame:
    """Escarpe y corte de cada sitio, en % y en m³ geométricos. Planificado: el acumulado de la fila 16 del programa,
    parejo en todos los sitios, para que calce con el total (Fer, 23 dic 2026). Real: el último dato a la fecha, sea de la lámina o cargado en la app."""
    sem = semana_de(prog, corte)
    ult = cargados[cargados["fecha"] <= corte].sort_values(["fecha", "registrado"]).groupby("sitio").tail(1).set_index("sitio")
    semanas = {x["sitio"]: x for x in prog["sitios"]}
    plan = round(100 * sum(next(l for l in prog["lineas"] if l["item"] == EXCAVACION)["plan"][:sem]), 2)
    filas = []
    for r in leer_corte_sitios().itertuples():
        x, real, real_m3, desde = semanas[r.sitio], None, None, None
        if r.fecha <= corte:
            real, real_m3, desde = r.avance_pct, r.a_botadero_m3 / ESPONJAMIENTO, r.fecha
        if r.sitio in ult.index and ult.at[r.sitio, "fecha"] >= r.fecha:
            real = float(ult.at[r.sitio, "porcentaje"])
            real_m3, desde = r.m3 * real / 100, ult.at[r.sitio, "fecha"]
        filas.append({"sitio": r.sitio, "m3": r.m3, "real": real, "real_m3": real_m3, "desde": desde, "plan": plan,
                      "adicional": r.adicional_m3 if r.fecha <= corte else 0, "excavacion": x["excavacion"]})
    return pd.DataFrame(filas).astype({"real": float, "real_m3": float})


TERRAZA_NOMBRE = {"acceso": "acceso", "living": "living", "fondo_patio": "fondo de patio"}


def dividido(r) -> bool:
    """Sitio con corte real bajo 100 %: su acceso y su living se dan por listos y el % es de su fondo de patio (Fer, 23 dic
    2026). Los m³ siguen siendo los del sitio completo."""
    return not pd.isna(r.real) and r.real < 100


def punto_rotulo(xs, ys, numero: tuple[float, float]) -> tuple[float, float]:
    """Punto dentro del polígono para escribir su %: lo más adentro posible y sin tocar el número del sitio."""
    lados = list(zip(xs, ys, xs[1:] + xs[:1], ys[1:] + ys[:1]))

    def holgura(x: float, y: float) -> float:
        """Distancia al borde más cercano; negativa si el punto queda afuera."""
        dentro, dist = False, float("inf")
        for a, b, c, d in lados:
            if (b > y) != (d > y) and x < a + (c - a) * (y - b) / (d - b):
                dentro = not dentro
            largo2 = (c - a) ** 2 + (d - b) ** 2
            t = min(max(((x - a) * (c - a) + (y - b) * (d - b)) / largo2, 0), 1) if largo2 else 0
            dist = min(dist, ((x - a - t * (c - a)) ** 2 + (y - b - t * (d - b)) ** 2) ** 0.5)
        return dist if dentro else -dist

    n = 24
    puntos = [(min(xs) + (max(xs) - min(xs)) * i / n, min(ys) + (max(ys) - min(ys)) * k / n)
              for i in range(1, n) for k in range(1, n)]
    # espacio que ocupan juntos el número y el %, en unidades del plano
    libres = [p for p in puntos if abs(p[0] - numero[0]) > 300 or abs(p[1] - numero[1]) > 190]
    return max(libres or puntos, key=lambda p: holgura(*p))


def mapa_movimiento_tierra(df: pd.DataFrame, columna: str, prog: dict, alto: int = 520) -> go.Figure:
    by = {r.sitio: r for r in df.itertuples()}
    vie = lambda s: fecha_txt(lunes_de(prog, s) + timedelta(days=4))

    def sitios(fig: go.Figure):
        for f in leer_plano():
            r = by[f["sitio"]]
            partido = columna == "real" and dividido(r)
            if (f["elemento"] == "sitio") == partido:      # el sitio dividido se pinta por acceso, living y fondo de patio
                continue
            valor, titulo = getattr(r, columna), f"<b>Sitio {r.sitio}</b>"
            if partido:
                valor = r.real if f["elemento"] == "fondo_patio" else 100
                titulo = f"<b>Sitio {r.sitio} · {TERRAZA_NOMBRE[f['elemento']]}: {pct_txt(valor)}</b>"
            _poligono(fig, f["x"], f["y"], color_calor(valor), BORDE_SITIO, 0.8,
                      titulo + f"<br>Escarpe y corte{' del sitio' if partido else ''}: {_num(r.m3)} m³"
                      + (f"<br>Real: {_num(round(r.real_m3))} m³" if partido else f"<br>Real: {pct_txt(r.real, SIN_DATO.lower())}")
                      + ("" if pd.isna(r.real) else f" (al {fecha_txt(r.desde)})")
                      + (f"<br>Adicional: {_num(r.adicional)} m³ a botadero" if columna == "real" and r.adicional else "")
                      + f"<br>Planificado: {pct_txt(r.plan)}<br>Corte programado: semana del {vie(r.excavacion)}")

    def porcentajes(fig: go.Figure):
        if columna == "plan":            # es el mismo en todos los sitios: va en el título
            return
        # el 100 % ya lo dice el verde: se escribe solo el % de lo que falta y "s/d" donde no hay dato
        num = [n for n in leer_contexto()["numeros"] if not getattr(by[n["sitio"]], columna) >= 100]
        numero = {n["sitio"]: (n["x"], n["y"]) for n in num}
        en_patio = {f["sitio"]: punto_rotulo(f["x"], f["y"], numero[f["sitio"]]) for f in leer_plano()
                    if f["elemento"] == "fondo_patio" and columna == "real" and dividido(by[f["sitio"]])}
        puntos = [en_patio.get(n["sitio"], (n["x"], n["y"])) for n in num]
        valor = lambda n: getattr(by[n["sitio"]], columna)
        fig.add_trace(go.Scatter(x=[p[0] for p in puntos], y=[p[1] for p in puntos], mode="text",
                                 # fuera del fondo de patio, dos líneas en blanco arriba: queda justo bajo el número del sitio
                                 text=[("" if n["sitio"] in en_patio else " <br> <br>")
                                       + ("s/d" if pd.isna(valor(n)) else f"{valor(n):.0f} %") for n in num],
                                 textposition="middle center", textfont=dict(size=10, color="#1F2328"),
                                 hoverinfo="skip", showlegend=False))

        if columna == "real":
            adicionales(fig)

    def adicionales(fig: go.Figure):
        # punto naranja con sus m³, al otro lado del número del sitio respecto del centro para que no se pisen
        numero = {n["sitio"]: n for n in leer_contexto()["numeros"]}
        xs, ys, textos, hover, lado = [], [], [], [], []
        for f in leer_plano():
            r = by[f["sitio"]]
            if f["elemento"] != "sitio" or not r.adicional:
                continue
            n = numero[r.sitio]
            cx, cy = (min(f["x"]) + max(f["x"])) / 2, (min(f["y"]) + max(f["y"])) / 2
            # el texto va hacia el lado contrario al número: arriba si el número está abajo; si no, a la derecha
            arriba = cy - n["y"] > abs(cx - n["x"])
            lado.append("top center" if arriba else "middle right")
            xs.append(cx if arriba else cx + 0.4 * (cx - n["x"]))
            ys.append(cy + 0.15 * (cy - n["y"]))
            textos.append(f"<b>{_num(r.adicional)}</b>")
            hover.append(f"<b>Sitio {r.sitio}</b><br>Adicional: {_num(r.adicional)} m³ a botadero<br>No suma al % de corte")
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers+text", text=textos, textposition=lado,
                                 textfont=dict(size=10, color="#1F2328"), hovertext=hover, hoverinfo="text", showlegend=False,
                                 marker=dict(size=10, color=NARANJO_ADICIONAL, line=dict(color="white", width=1.2))))

    return plano(alto=alto, debajo=sitios, extra=porcentajes)


def simbologia_calor(titulo: str = "% de escarpe y corte", adicionales: bool = True):
    fila = lambda fondo, t: (f"<div style='margin-top:10px'><span style='display:inline-block;width:18px;height:18px;border-radius:"
                             f"4px;background:{fondo};border:1px solid #B8BDC4;vertical-align:-4px;margin-right:8px'></span>{t}</div>")
    st.markdown("<div style='padding:12px 14px;border-radius:10px;background:#F2F3F5;color:#1F2328'><b style='font-size:1.1rem'>"
                f"Simbología</b><div style='margin-top:4px'>{titulo}</div>" + fila(COLOR["Listo"], "Listo (100 %)")
                + fila(f"linear-gradient(90deg,{AMARILLOS[0]},{AMARILLOS[1]})", "En proceso (menos de 100 %)")
                + fila(COLOR["No iniciado"], "No iniciado (0 %)") + fila(BLANCO_SIN_DATO, "Sin dato (s/d)")
                + (f"<div style='margin-top:10px'><span style='display:inline-block;width:12px;height:12px;border-radius:50%;"
                  f"background:{NARANJO_ADICIONAL};vertical-align:-1px;margin:0 11px 0 3px'></span>m³ adicionales</div>" if adicionales else "") + "</div>", unsafe_allow_html=True)


def tabla_comparacion(filas: list[tuple], cabecera: str, totales: list[tuple],
                      columnas: tuple[str, ...] = ("Real", "Planificado")):
    """Elemento | Real | Planificado (u otras columnas), con los totales siempre a la vista al pie. Cada celda es (texto, avance 0 a 1):
    verde claro si está completa y amarillo claro si va en proceso."""
    borde = "border:0;border-bottom:1px solid #E3E6EA;padding:5px 12px"
    cab = "position:sticky;top:0;background:#1F2328;color:white;border:0;padding:7px 12px"
    pie = "background:#E9ECF0;color:#1F2328;border:0;padding:7px 12px;font-weight:700"

    def celda(texto: str, avance: float | None) -> str:
        if avance is None or pd.isna(avance) or avance <= 0:
            return f"<td style='{borde};text-align:right;color:#8A9099'>{texto}</td>"
        fondo = "#D5EEDC" if avance > 0.9999 else "#FBEFC4"
        return f"<td style='{borde};text-align:right;background:{fondo};color:#1F2328'>{texto}</td>"

    st.markdown(
        "<div style='max-height:640px;overflow:auto;border:1px solid #D0D4DA;border-radius:8px'>"
        "<table style='width:100%;border-collapse:separate;border-spacing:0;margin:0;font-size:0.92rem'>"
        f"<thead><tr><th style='{cab};text-align:left'>{cabecera}</th>"
        + "".join(f"<th style='{cab};text-align:right'>{c}</th>" for c in columnas) + "</tr></thead><tbody>"
        + "".join(f"<tr><td style='{borde}'>{n}</td>{''.join(celda(*c) for c in celdas)}</tr>" for n, *celdas in filas)
        + "</tbody><tfoot style='position:sticky;bottom:0'>"
        + "".join(f"<tr><td style='{pie}'>{n}</td>"
                  + "".join(f"<td style='{pie};text-align:right'>{t}</td>" for t in textos) + "</tr>" for n, *textos in totales)
        + "</tfoot></table></div>", unsafe_allow_html=True)


PATIO_AL_DIA = 90                        # % del fondo de patio cuando el sitio está al 100 % hasta el momento (Fer, 23 dic 2026)


def excavacion_real(df: pd.DataFrame, avance_escarpe: float) -> float | None:
    """% real de la excavación según los sitios, sin el escarpe, para compararlo con la fila 16 del programa."""
    if df["real"].isna().all():
        return None
    escarpe = leer_corte_sitios()["escarpe_m3"].sum()
    return 100 * max(df["real_m3"].sum() - escarpe * avance_escarpe, 0) / (df["m3"].sum() - escarpe)


def tabla_corte_sitios(df: pd.DataFrame, total_plan: float, total_real: float | None):
    """Sitio | Programado | Real (plataforma y fondo de patio) en %, con las columnas de la planilla de Fer (23 dic 2026).
    Plataforma = acceso y living. Un sitio al 100 % se escribe plataforma 100 % y fondo de patio 90 %: está completo hasta
    el momento, por eso va en verde. Bajo 100 %, la plataforma se da por lista y el fondo de patio lleva su %."""
    borde = "border:0;border-bottom:1px solid #E3E6EA;padding:5px 12px;text-align:center"
    cab = "background:#1F2328;color:white;border:0;padding:6px 12px;text-align:center"
    pie = "background:#E9ECF0;color:#1F2328;border:0;padding:7px 12px;font-weight:700;text-align:center"

    def celda(p: float, completo: bool) -> str:
        if pd.isna(p) or p <= 0:
            return f"<td style='{borde};color:#8A9099'>{pct_txt(p, SIN_DATO)}</td>"
        return f"<td style='{borde};background:{'#D5EEDC' if completo else '#FBEFC4'};color:#1F2328'>{pct_txt(p)}</td>"

    filas = ""
    for r in df.itertuples():
        completo = r.real >= 100
        plataforma = r.real if pd.isna(r.real) else 100
        patio = PATIO_AL_DIA if completo else r.real
        filas += (f"<tr><td style='{borde}'>{r.sitio:02d}</td>{celda(r.plan, r.plan >= 100)}"
                  f"{celda(plataforma, True)}{celda(patio, completo)}</tr>")
    subtitulos = "".join(f"<th style='{cab}'>{t}<br>(unid)</th>" for t in ("Sitio", "Plataforma", "Fondo Patio"))
    st.markdown(
        "<div style='max-height:640px;overflow:auto;border:1px solid #D0D4DA;border-radius:8px'>"
        "<table style='width:100%;border-collapse:separate;border-spacing:0;margin:0;font-size:0.92rem'>"
        "<thead style='position:sticky;top:0;z-index:1'>"
        f"<tr><th rowspan='2' style='{cab}'>SITIO N°</th><th style='{cab}'>PROGRAMADO</th><th colspan='2' style='{cab}'>REAL</th></tr>"
        f"<tr>{subtitulos}</tr></thead><tbody>{filas}</tbody><tfoot style='position:sticky;bottom:0'>"
        f"<tr><td style='{pie}'>Total excavación</td><td style='{pie}'>{pct_txt(total_plan)}</td>"
        f"<td colspan='2' style='{pie}'>{pct_txt(total_real, SIN_DATO)}</td></tr>"
        "</tfoot></table></div>", unsafe_allow_html=True)


def editar_movimiento_tierra(df: pd.DataFrame):
    st.subheader("Actualizar Movimiento de tierra")
    clave = st.secrets.get("clave_edicion", "") if storage.modo_sheets() else ""
    if clave and not ss.autorizado:
        pw = st.text_input("Clave para cargar información", type="password")
        if pw == clave:
            ss.autorizado = True
            st.rerun()
        elif pw:
            st.error("Clave incorrecta.")
        return
    st.caption("Cambia el % de escarpe y corte de cada sitio (0 a 100, sin contar rellenos) y presiona **Cargar información**. "
               "Bajo 100 %, el plano da por listos el acceso y el living y asigna ese % al fondo de patio. "
               f"Queda con fecha de corte **viernes {fecha_txt(CORTE_ACTUAL)}**.")
    actual = pd.DataFrame({"Sitio": df["sitio"], "Escarpe y corte (m³)": df["m3"], "Avance (%)": df["real"]})
    editado = st.data_editor(
        actual, hide_index=True, width="stretch", height=900, key="editor", disabled=["Sitio", "Escarpe y corte (m³)"],
        column_config={"Sitio": st.column_config.NumberColumn("Sitio", width="small"),
                       "Avance (%)": st.column_config.NumberColumn("Avance (%)", min_value=0, max_value=100, step=1)})
    cambios = [{"sitio": int(s), "porcentaje": float(e), "fecha": CORTE_ACTUAL}
               for s, a, e in zip(actual["Sitio"], actual["Avance (%)"], editado["Avance (%)"]) if not pd.isna(e) and e != a]
    st.caption(f"**{len(cambios)}** cambios sin guardar.")
    if st.button("Cargar información", type="primary", disabled=not cambios):
        storage.guardar_estados_movimiento_tierra(cambios)
        ss.pop("editor", None)
        ss.guardado = True
        st.rerun()
    if ss.pop("guardado", None):
        st.toast("Cambios guardados. El plano ya muestra el nuevo avance.", icon="✅")


def pagina_movimiento_tierra():
    prog = _json("movimiento_tierra.json")
    try:
        cargados = storage.leer_estados_movimiento_tierra()
    except Exception as e:  # problema de conexión con Google Sheets
        st.error(f"No se pudo leer la planilla de Google.\n\nDetalle técnico: `{type(e).__name__}: {str(e)[:500]}`")
        return
    if not storage.modo_sheets():
        st.warning("**Modo prueba.** La planilla de Google aún no está conectada: lo que cargues se borra cuando "
                   "la app se reinicia.", icon="⚠️")
    if ss.editando:
        editar_movimiento_tierra(corte_por_sitio(prog, cargados, CORTE_ACTUAL))
        return

    viernes_ = [lunes_de(prog, s) + timedelta(days=4) for s in range(1, len(prog["lineas"][0]["plan"]) + 1)]
    corte = st.selectbox(
        "Movimiento de tierra al corte del viernes", viernes_,
        index=viernes_.index(min(max(CORTE_ACTUAL, viernes_[0]), viernes_[-1])),
        format_func=lambda d: f"Viernes {fecha_txt(d)} · SEM {semana_de(prog, d)}"
                              + (" · corte de esta semana" if d == CORTE_ACTUAL else ""))
    df = corte_por_sitio(prog, cargados, corte)
    sem, ultima = semana_de(prog, corte), prog["semana_real"]
    hay_real = sem <= ultima             # el informe trae m³ reales solo hasta su última semana ingresada
    lineas = [l for l in prog["lineas"] if l["item"].startswith("3.1.")]      # escarpe y excavación, sin rellenos (Fer, 23 dic 2026)
    m3 = lambda l, c: l["m3"] * sum(l[c][:sem])
    total = sum(l["m3"] for l in lineas)
    real, plan = sum(m3(l, "real") for l in lineas), sum(m3(l, "plan") for l in lineas)
    ver_real = lambda v: v if hay_real else "—"
    linea = {l["item"]: l for l in lineas}
    exc = linea[EXCAVACION]              # las métricas de arriba miden la excavación; la suma con el escarpe va en la tabla por línea
    exc_real, exc_plan = 100 * sum(exc["real"][:sem]), 100 * sum(exc["plan"][:sem])

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total real", ver_real(f"{_num(round(m3(exc, 'real')))} m³"))
    c2.metric("Total planificado", f"{_num(round(m3(exc, 'plan')))} m³")
    c3.metric("% real", ver_real(pct_txt(exc_real)),
              delta=f"{exc_real - exc_plan:.1f} puntos".replace(".", ",") if hay_real else None)
    c4.metric("% planificado", pct_txt(exc_plan))
    st.caption(f"Totales de **{exc['nombre'].lower()}**, fila 16 del programa: {_num(round(exc['m3']))} m³.")
    st.caption(termino_programado("Movimiento de tierra en extensión", terminaciones=False))
    if not hay_real:
        st.info(f"El programa trae m³ reales hasta la SEM {ultima} (viernes {fecha_txt(viernes_[ultima - 1])}). "
                "Para esta semana se muestra solo lo planificado.")

    vista = st.segmented_control("Vista", ["Real vs Planificado", "Tablas"], default="Real vs Planificado", key="vista_mt",
                                 label_visibility="collapsed") or "Real vs Planificado"
    sin_dato = int(df["real"].isna().sum())
    extra = df[df["adicional"] > 0]
    if vista == "Real vs Planificado":
        a, b, c = st.columns([5, 5, 2])
        with a:
            st.markdown(f"#### Corte real al viernes {fecha_txt(corte)}")
            st.plotly_chart(mapa_movimiento_tierra(df, "real", prog), width="stretch", key="m_mt_real")
        with b:
            st.markdown(f"#### Corte planificado: {pct_txt(exc_plan)}")
            st.plotly_chart(mapa_movimiento_tierra(df, "plan", prog), width="stretch", key="m_mt_plan")
        with c:
            st.write("")
            simbologia_calor()
        st.caption("El color de cada sitio mide solo **escarpe y corte**. En los sitios bajo 100 % el acceso y el "
                   "living se dan por listos y el % se asigna al fondo de patio. El planificado es "
                   "el acumulado de la fila 16 del programa, igual para todos los sitios porque el programa no lo trae por sitio."
                   + (f" **Punto naranja**: m³ adicionales a botadero, {_num(extra['adicional'].sum())} m³ en {len(extra)} sitios; "
                      "no suman al % ni a los totales." if len(extra) else ""))
        if sin_dato:
            st.caption(f"{sin_dato} sitios sin dato real a esta fecha: el % de corte por sitio existe desde el "
                       f"{fecha_txt(leer_corte_sitios()['fecha'].min())}.")
    else:
        a, b = st.columns(2)
        with a:
            st.markdown("#### Escarpe y excavación (m³)")
            junto = lambda t: f"<span style='white-space:nowrap;color:#1F2328'>{t}</span>"
            celda = lambda v, meta: junto(f"{_num(round(v))} m³") + "<br>" + junto(f"<b>{pct_txt(100 * v / meta)}</b>")
            tabla_comparacion(
                [(l["nombre"], (ver_real(celda(m3(l, "real"), l["m3"])), m3(l, "real") / l["m3"] if hay_real else None),
                  (celda(m3(l, "plan"), l["m3"]), m3(l, "plan") / l["m3"]), (junto(f"{_num(round(l['m3']))} m³"), None)) for l in lineas], "Línea",
                [("Suma a la fecha", ver_real(celda(real, total)), celda(plan, total), junto(f"{_num(round(total))} m³"))],
                ("Real", "Planificado", "Meta"))
            st.caption("**Meta**: m³ de cada línea al terminar. El % es lo que va de esa meta.")
            if len(extra):
                st.markdown("#### Adicionales por sitio (m³)")
                st.markdown(_tabla_html([[f"Sitio {r.sitio}", f"{_num(r.adicional)} m³"] for r in extra.itertuples()]
                                        + [["<b>Total adicional</b>", f"<b>{_num(extra['adicional'].sum())} m³</b>"]],
                                        ["Sitio", "A botadero"]), unsafe_allow_html=True)
                st.caption("Van aparte: no suman al % de avance ni a los totales de corte.")
        with b:
            st.markdown("#### Escarpe y corte por sitio")
            tabla_corte_sitios(df, exc_plan, excavacion_real(df, sum(linea["3.1.1"]["real"][:sem])))
            st.caption("**Plataforma** es acceso y living. **Plataforma 100 % y fondo de patio "
                       f"{PATIO_AL_DIA} % en verde = sitio al 100 % hasta el momento**, no es atraso. En amarillo, lo que falta."
                       f"\n\nLo programado es el acumulado de la fila 16 del programa ({pct_txt(exc_plan)}), igual para todos los sitios porque el "
                       "programa no lo trae por sitio. El total real tampoco cuenta el escarpe.")
    st.caption("Corte real por sitio: lámina \"Avance y Proyección Corte TERR\" al 18 dic 2026, más lo cargado en la app. "
               "Corte planificado: fila 16 de PROGRAMA FLUJO (base). "
               f"m³ de la partida: {prog['programa']}, sin las líneas PROFORMA.")


# ---------- hoja Pavimento ----------
# La pavimentación aún no se ejecuta: lo que hay es el corte de las calles (Fer, 22 dic 2026). El plano pinta el % de
# corte de cada tramo como en Movimiento de tierra y la partida completa queda "En proceso". El real parte de la lámina
# "Avance y Proyección Corte PAV" (data/corte_pavimento.csv) y se actualiza con lo que se cargue en la app. Este corte
# es la línea 12.1 del programa: no está dentro de los m³ de Movimiento de tierra, que son los de los sitios.
def leer_corte_pavimento() -> pd.DataFrame:
    df = pd.read_csv(DATA_DIR / "corte_pavimento.csv")
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
    return df


def semanas_pavimento() -> tuple[dict[str, list[int]], str]:
    """Semanas en que el programa pavimenta cada tramo (los que nombra) y nombre del programa."""
    prog = _json("programa_urbanizacion.json")
    partida = next(p for p in prog["partidas"] if p["nombre"] == "Pavimentación")
    out = {}
    for i in partida["items"]:
        calle, a, b = re.fullmatch(r"(.+), PK (\d+) a (\d+)", i["nombre"]).groups()
        if calle != "Calle Principal":
            out[calle] = i["semanas"]
            continue
        a, b = sorted((int(a), int(b)))
        out.update({f"PK {k}-{k + 20}": i["semanas"] for k in range(a, b, 20)})
    return out, prog["programa"]


def corte_por_tramo(cargados: pd.DataFrame, corte: date) -> pd.DataFrame:
    """Corte de cada tramo en % y m³ geométricos: el último dato a la fecha, sea de la lámina o cargado en la app."""
    ult = cargados[cargados["fecha"] <= corte].sort_values(["fecha", "registrado"]).groupby("tramo").tail(1).set_index("tramo")
    nombres = {t["id"]: t["nombre"] for t in _json("pavimento.json")["tramos"]}
    semanas, _ = semanas_pavimento()
    filas = []
    for r in leer_corte_pavimento().itertuples():
        real, real_m3, desde, clave = None, None, None, r.tramo.upper()
        if r.fecha <= corte:
            real, real_m3, desde = r.avance_pct, r.a_botadero_m3 / ESPONJAMIENTO, r.fecha
        if clave in ult.index and ult.at[clave, "fecha"] >= r.fecha:
            real = float(ult.at[clave, "porcentaje"])
            real_m3, desde = r.geometrico_m3 * real / 100, ult.at[clave, "fecha"]
        filas.append({"tramo": r.tramo, "nombre": nombres[r.tramo], "m3": r.geometrico_m3, "real": real,
                      "real_m3": real_m3, "desde": desde, "semanas": semanas.get(r.tramo)})
    return pd.DataFrame(filas).astype({"real": float, "real_m3": float})


def mapa_pavimento(df: pd.DataFrame, columna: str, prog: dict, alto: int = 520) -> go.Figure:
    """columna: "real" o "plan", ambas en % de corte."""
    by = {r.tramo: r for r in df.itertuples()}
    tramos = _json("pavimento.json")["tramos"]

    def calles(fig: go.Figure):
        for t in tramos:
            r = by[t["id"]]
            texto = (f"<b>{r.nombre}</b><br>Corte: {_num(r.m3)} m³<br>Corte real: {pct_txt(r.real, SIN_DATO.lower())}"
                     + ("" if pd.isna(r.real) else f" (al {fecha_txt(r.desde)})")
                     + f"<br>Corte planificado: {pct_txt(r.plan)}<br>Pavimentación planificada: {semanas_pav_txt(r.semanas, prog)}")
            for p in t["poligonos"]:
                _poligono(fig, [q[0] for q in p], [q[1] for q in p], color_calor(getattr(r, columna)), BORDE_SITIO, 0.8, texto)

    def textos(fig: go.Figure):
        filas = []
        for t in tramos:
            r, corto = by[t["id"]], t["id"].replace("Pasaje ", "P")
            falta = columna == "real" and r.real < 100       # el 100 % ya lo dice el verde
            nombre = "" if t["id"].startswith("PK") else f"<b>{corto}</b>"     # el PK va al pasar el mouse: no cabe en 20 m
            if falta or nombre:
                filas.append((*t["centro"], "<br>".join(x for x in (nombre, f"{r.real:.0f} %" if falta else "") if x)))
        fig.add_trace(go.Scatter(x=[f[0] for f in filas], y=[f[1] for f in filas], mode="text", text=[f[2] for f in filas],
                                 textfont=dict(size=10, color="#1F2328"), hoverinfo="skip", showlegend=False))

    return plano(alto=alto, debajo=calles, extra=textos)


def semanas_pav_txt(semanas: list[int] | None, prog: dict) -> str:
    if not semanas:
        return "sin semana en el programa"
    return f"{fecha_txt(lunes_de(prog, semanas[0]))} → {fecha_txt(lunes_de(prog, semanas[-1]) + timedelta(days=4))}"


def editar_pavimento(df: pd.DataFrame):
    st.subheader("Actualizar Pavimento")
    clave = st.secrets.get("clave_edicion", "") if storage.modo_sheets() else ""
    if clave and not ss.autorizado:
        pw = st.text_input("Clave para cargar información", type="password")
        if pw == clave:
            ss.autorizado = True
            st.rerun()
        elif pw:
            st.error("Clave incorrecta.")
        return
    st.caption("Cambia el % de corte de cada tramo (0 a 100) y presiona **Cargar información**. "
               f"Queda con fecha de corte **viernes {fecha_txt(CORTE_ACTUAL)}**.")
    actual = pd.DataFrame({"Tramo": df["nombre"], "Corte (m³)": df["m3"], "Avance (%)": df["real"]})
    editado = st.data_editor(
        actual, hide_index=True, width="stretch", height=900, key="editor", disabled=["Tramo", "Corte (m³)"],
        column_config={"Avance (%)": st.column_config.NumberColumn("Avance (%)", min_value=0, max_value=100, step=1)})
    cambios = [{"tramo": t, "porcentaje": float(e), "fecha": CORTE_ACTUAL}
               for t, a, e in zip(df["tramo"], actual["Avance (%)"], editado["Avance (%)"]) if not pd.isna(e) and e != a]
    st.caption(f"**{len(cambios)}** cambios sin guardar.")
    if st.button("Cargar información", type="primary", disabled=not cambios):
        storage.guardar_estados_pavimento(cambios)
        ss.pop("editor", None)
        ss.guardado = True
        st.rerun()
    if ss.pop("guardado", None):
        st.toast("Cambios guardados. El plano ya muestra el nuevo avance.", icon="✅")


def pagina_pavimento():
    prog = _json("corte_pavimento_programa.json")
    try:
        cargados = storage.leer_estados_pavimento()
    except Exception as e:  # problema de conexión con Google Sheets
        st.error(f"No se pudo leer la planilla de Google.\n\nDetalle técnico: `{type(e).__name__}: {str(e)[:500]}`")
        return
    if not storage.modo_sheets():
        st.warning("**Modo prueba.** La planilla de Google aún no está conectada: lo que cargues se borra cuando "
                   "la app se reinicia.", icon="⚠️")
    if ss.editando:
        editar_pavimento(corte_por_tramo(cargados, CORTE_ACTUAL))
        return

    viernes_ = [lunes_de(prog, s) + timedelta(days=4) for s in range(1, len(prog["plan"]) + 1)]
    corte = st.selectbox(
        "Pavimento al corte del viernes", viernes_,
        index=viernes_.index(min(max(CORTE_ACTUAL, viernes_[0]), viernes_[-1])),
        format_func=lambda d: f"Viernes {fecha_txt(d)} · SEM {viernes_.index(d) + 1}"
                              + (" · corte de esta semana" if d == CORTE_ACTUAL else ""))
    sem = viernes_.index(corte) + 1
    pct_plan = 100 * sum(prog["plan"][:sem])
    df = corte_por_tramo(cargados, corte)
    df["plan"] = round(pct_plan, 1)      # el programa trae solo el total del corte: se aplica parejo a todos los tramos
    total, hay = prog["m3"], bool(df["real"].notna().any())
    # Antes de la lámina solo existe el total semanal del programa. Los tramos de la lámina suman más m³ que su
    # presupuesto, así que el total no llega a 100 % mientras quede algún tramo con corte pendiente.
    pct_real = (min(100 * df["real_m3"].sum() / total, 99.9) if (df["real"] < 100).any() else 100.0) if hay else 100 * sum(prog["real"][:sem])
    estado = "En proceso" if pct_real > 0 else "No iniciado"      # con el corte al 100 % todavía falta pavimentar

    c0, c1, c2, c3 = st.columns(4)
    c0.markdown("<div style='font-size:0.875rem'>Estado de la partida</div><div style='display:inline-block;margin-top:8px;"
                f"padding:6px 16px;border-radius:8px;background:{COLOR[estado]};color:#1F2328;font-size:1.3rem;font-weight:600'>"
                f"{estado}</div>", unsafe_allow_html=True)
    c1.metric("Corte real", pct_txt(pct_real), delta=f"{pct_real - pct_plan:.1f} puntos".replace(".", ","))
    c2.metric("Corte planificado", pct_txt(pct_plan))
    c3.metric("Corte real (m³)", f"{_num(round(total * pct_real / 100))} de {_num(total)}")
    st.caption("El avance es solo del **corte** de las calles (con escarpe). La pavimentación misma aún no parte. "
               + termino_programado("Pavimentación"))

    vista = st.segmented_control("Vista", ["Real vs Planificado", "Tabla"], default="Real vs Planificado", key="vista_pav",
                                 label_visibility="collapsed") or "Real vs Planificado"
    if vista == "Real vs Planificado":
        a, b, c = st.columns([5, 5, 2])
        with a:
            st.markdown(f"#### Corte real al viernes {fecha_txt(corte)}")
            st.plotly_chart(mapa_pavimento(df, "real", prog), width="stretch", key="m_pav_real")
        with b:
            st.markdown(f"#### Corte planificado: {pct_txt(pct_plan)}")
            st.plotly_chart(mapa_pavimento(df, "plan", prog), width="stretch", key="m_pav_plan")
        with c:
            st.write("")
            simbologia_calor("% de corte", adicionales=False)
        st.caption("El programa trae solo el total del corte, no por tramo: en el plano planificado todos los tramos llevan ese "
                   "mismo %. Al pasar el mouse sale cuándo toca pavimentar cada uno.")
        if not hay:
            st.caption(f"El % de corte por tramo existe desde el {fecha_txt(leer_corte_pavimento()['fecha'].min())}. "
                       "Antes de esa fecha se muestra solo el total.")
    else:
        m3 = lambda r: SIN_DATO if pd.isna(r.real) else f"{_num(min(round(r.real_m3), r.m3))} de {_num(r.m3)} m³ · {pct_txt(r.real)}"
        suma = df["m3"].sum()
        tabla_comparacion([(r.nombre, (m3(r), r.real / 100), (f"{_num(round(r.m3 * r.plan / 100))} m³ · {pct_txt(r.plan)}", r.plan / 100))
                           for r in df.itertuples()], "Tramo",
                          [(f"Corte (m³) de {_num(total)}", _num(round(total * pct_real / 100)), _num(round(total * pct_plan / 100))),
                           ("% de avance del corte", pct_txt(pct_real), pct_txt(pct_plan))],
                          ("Corte real", "Corte planificado"))
        st.caption(f"m³ geométricos (sin esponjamiento). Los tramos suman {_num(suma)} m³ y el presupuesto de la lámina es "
                   f"{_num(total)} m³; el % total se calcula sobre el presupuesto, como en la lámina.")
    st.caption("Corte real: lámina \"Avance y Proyección Corte PAV\", tomada al 18 dic 2026, más lo cargado en la app. Su fila "
               "\"140-180\" se leyó como PK 140 a 160. El programa no detalla el corte por tramo, solo el total. "
               f"Planificado: {semanas_pavimento()[1]}.")


# ---------- estado de la sesión ----------
ss = st.session_state
ss.setdefault("frente", "terrazas")
ss.setdefault("vista", "Real vs Gantt")
ss.setdefault("editando", False)
ss.setdefault("autorizado", False)


def ir_a(frente: str):
    ss.frente = frente
    ss.editando = False
    ss.pop("editor", None)
    # al volver de una hoja que no muestra el selector de vista, Streamlit lo deja sin selección y no se dibujaba nada
    ss.vista = ss.get("vista") or "Real vs Gantt"


# ---------- barra lateral ----------
with st.sidebar:
    st.markdown("### Frentes de obra")
    st.button("Movimiento de tierra", type="primary" if ss.frente == "mov_tierra" else "secondary", width="stretch",
              on_click=ir_a, args=("mov_tierra",))
    st.button("Estado Terrazas", type="primary" if ss.frente == "terrazas" else "secondary", width="stretch",
              on_click=ir_a, args=("terrazas",))
    st.button("Estado Muros", type="primary" if ss.frente == "muros" else "secondary", width="stretch",
              on_click=ir_a, args=("muros",))
    st.button("Estado Fundaciones", type="primary" if ss.frente == "fundaciones" else "secondary", width="stretch",
              on_click=ir_a, args=("fundaciones",))
    st.button("Estado Alcantarillado", type="primary" if ss.frente == "alcantarillado" else "secondary",
              width="stretch", on_click=ir_a, args=("alcantarillado",))
    st.button("Estado Aguas lluvias", type="primary" if ss.frente == "aguas_lluvias" else "secondary",
              width="stretch", on_click=ir_a, args=("aguas_lluvias",))
    st.button("Estado Electricidad", type="primary" if ss.frente == "electricidad" else "secondary",
              width="stretch", on_click=ir_a, args=("electricidad",))
    st.button("Estado Pavimento", type="primary" if ss.frente == "pavimento" else "secondary",
              width="stretch", on_click=ir_a, args=("pavimento",))
    st.markdown("### Obra")
    st.button("Información de obra", type="primary" if ss.frente == "info_obra" else "secondary", width="stretch",
              on_click=ir_a, args=("info_obra",))
    st.button("Programa semanal", type="primary" if ss.frente == "programa" else "secondary", width="stretch",
              on_click=ir_a, args=("programa",))
    st.write("")
    if ss.frente not in ("info_obra", "programa") and st.button("✏️ Actualizar estado", width="stretch"):
        ss.editando = True
    if ss.editando and st.button("← Volver a los planos", width="stretch"):
        ss.editando = False
    st.divider()
    if storage.modo_sheets():
        st.caption("Datos guardados en Google Sheets.")
    else:
        st.caption("⚠️ Modo prueba: los estados cargados no se guardan de forma permanente.")

# ---------- hoja Información de obra (aparte de los frentes: no lee la Gantt ni los estados) ----------
if ss.frente == "info_obra":
    st.markdown("<h1 style='margin-bottom:0'>Loma La Cruz</h1>", unsafe_allow_html=True)
    pagina_informacion_obra()
    st.stop()

# ---------- hoja Programa semanal (solo lo planificado) ----------
if ss.frente == "programa":
    st.markdown("<h1 style='margin-bottom:0'>Loma La Cruz</h1>", unsafe_allow_html=True)
    pagina_programa_semanal()
    st.stop()

# ---------- hoja Movimiento de tierra (% por sitio, no usa los estados Listo / En proceso) ----------
if ss.frente == "mov_tierra":
    st.markdown("<h1 style='margin-bottom:0'>Loma La Cruz</h1>", unsafe_allow_html=True)
    pagina_movimiento_tierra()
    st.stop()

# ---------- hoja Pavimento (% de corte por tramo, no usa los estados Listo / En proceso) ----------
if ss.frente == "pavimento":
    st.markdown("<h1 style='margin-bottom:0'>Loma La Cruz</h1>", unsafe_allow_html=True)
    pagina_pavimento()
    st.stop()

MUROS = ss.frente == "muros"
FUND = ss.frente == "fundaciones"
ALC = ss.frente == "alcantarillado"
ALL = ss.frente == "aguas_lluvias"   # red de aguas lluvias: drenes, colectores, estanques y sumideros
ELEC = ss.frente == "electricidad"   # red del plano ENEL: zanjas MT y BT y acometidas
POR_ELEMENTO = ALL or ELEC   # redes con elementos de distinto tipo, cada uno con su código
POR_TRAMO = MUROS or ALC or POR_ELEMENTO   # van por tramo o elemento; terrazas y fundaciones por sitio
TIPOS, PLURAL = (TIPO_ELEC, PLURAL_ELEC) if ELEC else (TIPO_ALL, PLURAL_ALL)
TITULO = ("Muros" if MUROS else "Fundaciones" if FUND else "Alcantarillado" if ALC else "Aguas lluvias" if ALL
          else "Electricidad" if ELEC else "Terrazas")

# ---------- encabezado ----------
st.markdown("<h1 style='margin-bottom:0'>Loma La Cruz</h1>", unsafe_allow_html=True)

try:
    if MUROS:
        gantt = storage.leer_gantt_muros()
        estados = storage.leer_estados_muros()
    elif FUND:
        gantt = storage.leer_gantt_fundaciones()
        estados = storage.leer_estados_fundaciones()
    elif ALC:
        gantt = storage.leer_gantt_alcantarillado()
        estados = storage.leer_estados_alcantarillado()
    elif ALL:
        gantt = storage.leer_gantt_aguas_lluvias()
        estados = storage.leer_estados_aguas_lluvias()
    elif ELEC:
        gantt = storage.leer_gantt_electricidad()
        estados = storage.leer_estados_electricidad()
    else:
        gantt = gantt_terrazas_por_sitio(storage.leer_gantt())
        estados = estados_terrazas_por_sitio(storage.leer_estados())
except Exception as e:  # problema de conexión con Google Sheets
    msg = f"{type(e).__name__}: {e}"
    st.error("No se pudo leer la planilla de Google.\n\n"
             "Revisa que: (1) la planilla esté compartida como Editor con el correo de la cuenta de servicio, "
             "(2) en Google Cloud estén habilitadas Google Sheets API y Google Drive API, y "
             "(3) los Secrets tengan bien el sheet_url y el private_key.\n\n"
             f"Detalle técnico: `{msg[:500]}`")
    st.stop()

# Corte semanal: el avance se mira al viernes de cada semana (el corte cambia el viernes a las 12:00).
if ss.editando:
    corte = CORTE_ACTUAL
else:
    fechas = pd.concat([gantt["inicio"], gantt["fin"], estados["fecha"]]).dropna()
    primero = viernes(min(fechas.min(), CORTE_ACTUAL)) if len(fechas) else CORTE_ACTUAL
    ultimo = max(viernes(fechas.max()) + timedelta(days=7), CORTE_ACTUAL) if len(fechas) else CORTE_ACTUAL
    viernes_ = [primero + timedelta(days=7 * i) for i in range((ultimo - primero).days // 7 + 1)]
    corte = st.selectbox(
        f"Estado {TITULO} al corte del viernes", viernes_, index=viernes_.index(CORTE_ACTUAL),
        format_func=lambda d: f"Viernes {fecha_txt(d)}" + (" · corte de esta semana" if d == CORTE_ACTUAL else ""),
        help="El corte cambia cada viernes a las 12:00: lo cargado desde un viernes a las 12:00 hasta el viernes "
             "siguiente a las 12:00 cuenta para el corte del primer viernes.",
    )
if MUROS:
    df = estado_a_fecha(base_muros(), gantt, estados, corte, ["tramo"])
    mapa = mapa_muros
elif ALC:
    df = estado_a_fecha(base_alcantarillado(), gantt, estados, corte, ["tramo"])
    mapa = mapa_alcantarillado
elif ALL:
    df = estado_a_fecha(base_aguas_lluvias(), gantt, estados, corte, ["elemento"])
    mapa = mapa_aguas_lluvias
elif ELEC:
    df = estado_a_fecha(base_electricidad(), gantt, estados, corte, ["elemento"])
    mapa = mapa_electricidad
else:
    df = estado_a_fecha(base_sitios(), gantt, estados, corte, ["sitio"])
    mapa = mapa_fundaciones if FUND else mapa_terrazas

con_gantt = df[df["plan"] != "Sin fecha"]
n_gantt = len(con_gantt)
listo_real = int((con_gantt["real"] == "Listo").sum())
listo_plan = int((con_gantt["plan"] == "Listo").sum())
cnt = df["comparacion"].value_counts().to_dict()
sin_gantt = df[df["plan"] == "Sin fecha"]

if not storage.modo_sheets():
    st.warning("**Modo prueba.** La planilla de Google aún no está conectada: lo que cargues se borra cuando "
               "la app se reinicia.", icon="⚠️")
if MUROS:
    avisos = []
    if len(sin_gantt):
        zonas = sorted(sin_gantt["zona"].unique())
        if zonas == ["patio"]:
            avisos.append("los muros de fondo de patio no tienen fechas planificadas (salen en gris en el plano "
                          "planificado y no cuentan en la comparación)")
        else:
            avisos.append("sin fechas planificadas: " + ", ".join(sin_gantt["tramo"]))
    nd = df.loc[~df["dibujado"], "tramo"].tolist()
    if nd:
        avisos.append("no se pudieron ubicar en el plano actual: " + ", ".join(nd) + " (sí aparecen en la tabla)")
    if avisos:
        st.info("Muros: " + "; ".join(avisos) + ".")
elif ALC:
    if len(sin_gantt) == len(df):
        st.info("Alcantarillado: aún no está cargado el programa, por eso el plano planificado sale gris "
                "y no hay comparación. El estado real corresponde al protocolo de rellenos controlados de cada tramo.")
    elif len(sin_gantt):
        st.info(f"Alcantarillado: {len(sin_gantt)} tramos no aparecen en el programa (salen grises en el plano "
                "planificado y no cuentan en la comparación): " + ", ".join(sin_gantt["tramo"]) + ".")
elif POR_ELEMENTO:
    if len(sin_gantt) == len(df):
        st.info(f"{TITULO}: aún no está cargado el programa, por eso el plano planificado sale gris "
                "y no hay comparación.")
    elif len(sin_gantt):
        faltan = [f"{len(g)} de {int((df['tipo'] == t).sum())} {PLURAL[t]}"
                  + (f" ({', '.join(g['elemento'])})" if len(g) <= 3 else "") for t, g in sin_gantt.groupby("tipo", sort=False)]
        st.info(f"{TITULO}: el programa no trae fechas para " + ", ".join(faltan)
                + " (salen grises en el plano planificado y no cuentan en las diferencias).")
elif len(sin_gantt):
    st.info("Sin fechas planificadas (no cuentan en la comparación): sitio "
            + ", ".join(map(str, sorted(sin_gantt["sitio"]))) + ".")

c1, c2, c3, c4 = st.columns(4)
if ALL and n_gantt == 0:   # sin programa todavía: se muestra solo el avance real, por tipo de elemento
    listo = df["real"] == "Listo"
    cuenta = lambda tipo: f"{int((listo & (df['tipo'] == tipo)).sum())} / {int((df['tipo'] == tipo).sum())}"
    metros = lambda tipo: f"{df.loc[listo & (df['tipo'] == tipo), 'largo'].sum():,.0f} / {df.loc[df['tipo'] == tipo, 'largo'].sum():,.0f} m".replace(",", ".")
    c1.metric("Drenes listos (real)", cuenta("dren"), help=f"Metros: {metros('dren')}")
    c2.metric("Colector listo (real)", metros("colector"), help=f"Tramos: {cuenta('colector')}")
    c3.metric("Estanques y sumideros listos", f"{cuenta('estanque')} · {cuenta('sumidero')}",
              help="Estanques de retención · sumideros dobles")
    c4.metric("Planificado", "Sin programa")
elif ALC and n_gantt == 0:   # sin programa todavía: se muestra solo el avance real
    listo = df["real"] == "Listo"
    c1.metric("Tramos listos (real)", f"{int(listo.sum())} / {len(df)}",
              help="Tramos entre cámaras con el protocolo de rellenos controlados terminado.")
    c2.metric("Metros listos", f"{df.loc[listo, 'largo'].sum():,.0f} / {df['largo'].sum():,.0f} m".replace(",", "."))
    c3.metric("Tramos en proceso", int((df["real"] == "En proceso").sum()))
    c4.metric("Planificado", "Sin programa")
else:
    elem = "Tramos de muro listos" if MUROS else "Tramos listos" if ALC else "Elementos listos" if POR_ELEMENTO else "Fundaciones listas" if FUND else "Sitios con terrazas listas"
    a_ = "a" if FUND else "o"
    c1.metric(f"{elem} (real)", f"{listo_real} / {n_gantt}", help="Solo los que tienen fechas planificadas."
              + ("" if POR_TRAMO or FUND else " Un sitio está listo cuando su acceso y su living están listos."))
    c2.metric(f"List{a_}s (planificado)", f"{listo_plan} / {n_gantt}",
              delta=listo_real - listo_plan, delta_color="normal", help="El número de abajo es la diferencia real menos planificado.")
    c3.metric(f"Atrasad{a_}s", cnt.get("Atrasado", 0))
    c4.metric(f"Adelantad{a_}s", cnt.get("Adelantado", 0))

if ALC or POR_ELEMENTO:
    st.caption(termino_programado("Aguas servidas" if ALC else "Aguas lluvias" if ALL else "Electricidad MT y BT"))
if ELEC:
    fin_bt = df.loc[df["tipo"] == "bt", "fin"].dropna().max()
    st.caption(f"Ojo: calle por calle, el mismo programa termina la baja tensión antes, el viernes {fecha_txt(fin_bt)}. "
               "El plano planificado usa las fechas por calle.")

# ---------- modo edición ----------
if ss.editando:
    st.subheader(f"Actualizar Estado {TITULO}")
    clave = st.secrets.get("clave_edicion", "") if storage.modo_sheets() else ""
    if clave and not ss.autorizado:
        pw = st.text_input("Clave para cargar información", type="password")
        if pw:
            if pw == clave:
                ss.autorizado = True
                st.rerun()
            st.error("Clave incorrecta.")
        st.stop()

    st.caption("Cambia el estado en las celdas que correspondan y presiona **Cargar información**. "
               f"La tabla parte con el estado al corte de esta semana, y lo que cargues queda con fecha de corte "
               f"**viernes {fecha_txt(CORTE_ACTUAL)}** (el corte cambia cada viernes a las 12:00).")
    fecha_cambio = CORTE_ACTUAL
    col_estado = lambda n: st.column_config.SelectboxColumn(n, options=ESTADOS, required=True, width="medium")
    cambios = []
    if ALC:
        actual = df[["tramo", "ci_desde", "ci_hasta", "largo", "real"]].reset_index(drop=True)
        actual.columns = ["Tramo", "Desde C.I.", "Hasta C.I.", "Largo (m)", "Estado"]
        editado = st.data_editor(
            actual, hide_index=True, width="stretch", height=min(38 * (len(actual) + 1) + 3, 900), key="editor",
            disabled=["Tramo", "Desde C.I.", "Hasta C.I.", "Largo (m)"],
            column_config={"Tramo": None, "Largo (m)": st.column_config.NumberColumn("Largo (m)", format="%.0f"),
                           "Estado": col_estado("Estado")},
        )
        for (_, a), (_, e) in zip(actual.iterrows(), editado.iterrows()):
            if a["Estado"] != e["Estado"]:
                cambios.append({"tramo": a["Tramo"], "estado": e["Estado"], "fecha": fecha_cambio})
    elif POR_ELEMENTO:
        lugar = {"calle": "Calle"} if ELEC else {}
        nombres = {"elemento": "Código", "tipo": "Tipo", "nombre": "Elemento", **lugar, "largo": "Largo (m)", "real": "Estado"}
        actual = df[list(nombres)].reset_index(drop=True)
        actual["tipo"] = actual["tipo"].map(TIPOS)
        actual.columns = list(nombres.values())
        editado = st.data_editor(
            actual, hide_index=True, width="stretch", height=min(38 * (len(actual) + 1) + 3, 900), key="editor",
            disabled=["Código", "Tipo", "Elemento", *lugar.values(), "Largo (m)"],
            column_config={"Código": st.column_config.TextColumn("Código", width="small"),
                           "Calle": st.column_config.TextColumn("Calle", width="medium"),
                           "Largo (m)": st.column_config.NumberColumn("Largo (m)", format="%.0f"),
                           "Estado": col_estado("Estado")},
        )
        for (_, a), (_, e) in zip(actual.iterrows(), editado.iterrows()):
            if a["Estado"] != e["Estado"]:
                cambios.append({"elemento": a["Código"], "estado": e["Estado"], "fecha": fecha_cambio})
    elif MUROS:
        actual = df.sort_values(["sitio", "tramo"])[["sitio", "muro", "zona", "tramo", "real"]].reset_index(drop=True)
        actual["zona"] = actual["zona"].map({"casa": "Casa", "patio": "Patio"})
        actual.columns = ["Sitio", "Muro", "Zona", "Tramo", "Estado"]
        editado = st.data_editor(
            actual, hide_index=True, width="stretch", height=min(38 * (len(actual) + 1) + 3, 900), key="editor",
            disabled=["Sitio", "Muro", "Zona", "Tramo"],
            column_config={"Sitio": st.column_config.NumberColumn("Sitio", width="small"),
                           "Tramo": None, "Estado": col_estado("Estado")},
        )
        for (_, a), (_, e) in zip(actual.iterrows(), editado.iterrows()):
            if a["Estado"] != e["Estado"]:
                cambios.append({"tramo": a["Tramo"], "estado": e["Estado"], "fecha": fecha_cambio})
    else:
        actual = df.sort_values("sitio")[["sitio", "tipo", "real"]].reset_index(drop=True)
        actual.columns = ["Sitio", "Casa", "Estado"]
        editado = st.data_editor(
            actual, hide_index=True, width="stretch", height=min(38 * 49 + 3, 900), key="editor",
            disabled=["Sitio", "Casa"],
            column_config={"Sitio": st.column_config.NumberColumn("Sitio", width="small"),
                           "Casa": st.column_config.TextColumn("Casa", width="small"), "Estado": col_estado("Estado")},
        )
        for (_, a), (_, e) in zip(actual.iterrows(), editado.iterrows()):
            if a["Estado"] != e["Estado"]:
                if FUND:
                    cambios.append({"sitio": int(a["Sitio"]), "estado": e["Estado"], "fecha": fecha_cambio})
                else:   # terrazas por sitio: el estado se guarda para acceso y living
                    cambios += [{"sitio": int(a["Sitio"]), "terraza": t, "estado": e["Estado"], "fecha": fecha_cambio}
                                for t in ("acceso", "living")]
    st.caption(f"**{(len(cambios) // 2) if not (POR_TRAMO or FUND) else len(cambios)}** cambios sin guardar.")
    if st.button("Cargar información", type="primary", disabled=not cambios):
        (storage.guardar_estados_muros if MUROS else storage.guardar_estados_fundaciones if FUND
         else storage.guardar_estados_alcantarillado if ALC else storage.guardar_estados_aguas_lluvias if ALL
         else storage.guardar_estados_electricidad if ELEC
         else storage.guardar_estados)(cambios)
        ss.pop("editor", None)
        ss.guardado = True
        st.rerun()
    if ss.pop("guardado", None):
        st.success("Cambios guardados. Los planos ya muestran el nuevo estado.")
    st.stop()

# ---------- vistas ----------
vista = st.segmented_control("Vista", ["Real vs Gantt", "Diferencias", "Tabla por sitio"], key="vista",
                             label_visibility="collapsed",
                             format_func=lambda v: "Real vs Planificado" if v == "Real vs Gantt" else ("Tabla por tramo" if ALC else "Tabla por elemento" if POR_ELEMENTO else "Tabla por muro" if MUROS else v) if v == "Tabla por sitio" else v)

if vista == "Real vs Gantt":
    a, b, c = st.columns([5, 5, 2])
    with a:
        st.markdown(f"#### Estado al viernes {fecha_txt(corte)}")
        st.plotly_chart(mapa(df, "real"), width="stretch", key="m_real")
    with b:
        st.markdown("#### Planificado")
        st.plotly_chart(mapa(df, "plan"), width="stretch", key="m_plan")
    with c:
        st.write("")
        simbologia(["Listo", "En proceso", "No iniciado"])
        if ALC:
            st.caption("Cada línea es un tramo de cañería entre dos cámaras (círculos). La línea gris segmentada es "
                       "el colector existente.")
        elif ALL:
            st.caption("Drenes de fondo de patio (borde de los sitios) y colectores (calles) como líneas; estanques de "
                       "retención como rectángulos; sumideros como cuadrados con su descarga. Los círculos son cámaras.")
        elif ELEC:
            st.caption("Líneas gruesas: zanjas de media y baja tensión entre cámaras (círculos). Líneas finas: acometidas, con "
                       "un triángulo en el empalme de cada casa. La línea gris segmentada es la media tensión existente.")
        elif MUROS:
            st.caption("El fondo de patio aún no tiene fechas planificadas, por eso sale gris en el plano planificado.")
        elif not FUND:
            st.caption("El color de cada sitio va en su acceso y su living. El fondo de patio aún no tiene fechas "
                       "planificadas, por eso se ve en blanco.")
    _, mid, _ = st.columns([2, 1, 2])
    mid.button("Comparar", type="primary", width="stretch",
               on_click=lambda: ss.update(vista="Diferencias"))

elif vista == "Diferencias":
    a, c = st.columns([8, 2])
    with a:
        st.markdown(f"#### Real comparado con lo planificado · viernes {fecha_txt(corte)}")
        st.plotly_chart(mapa(df, "comparacion", alto=620), width="stretch", key="m_dif")
    with c:
        st.write("")
        simbologia(["Coincide", "Atrasado", "Adelantado", "No iniciado"], cnt)
        if ALC:
            st.caption("Los tramos que no están en el programa salen grises en esta vista.")
        elif POR_ELEMENTO:
            st.caption("Los elementos que no están en el programa salen grises en esta vista.")
        elif MUROS:
            st.caption("El fondo de patio aún no tiene fechas planificadas, por eso sale gris en el plano planificado.")
        elif not FUND:
            st.caption("El color de cada sitio va en su acceso y su living. El fondo de patio aún no tiene fechas "
                       "planificadas, por eso se ve en blanco.")

else:
    columna = "Tramo" if ALC else "Elemento" if POR_ELEMENTO else "Muro" if MUROS else "Sitio"
    st.markdown(f"#### {TITULO}: real y planificado · viernes {fecha_txt(corte)}")
    d = cantidades(df, ss.frente)
    for grupo, g in d.groupby("grupo", sort=False):
        if grupo:
            st.markdown(f"**{grupo}**")
        st.markdown(tabla_real_planificado(g, columna), unsafe_allow_html=True)
        sin = g[(g["plan"] == "Sin fecha") & g["real"].isin(["En proceso", "Listo"])]
        if len(sin) and (g["plan"] != "Sin fecha").any():
            st.caption(f"El total real incluye {_num(sin['cantidad'].sum())} {sin['unidad'].iloc[0]} sin fecha en el "
                       "programa: " + ", ".join(sin["fila"]) + ".")
        st.write("")
    st.caption("Lo que está en proceso (amarillo) o listo (verde) suma su cantidad completa. "
               + ("Largo de cada tramo según el plano Urb_ALC_rev15." if ALC else
                  "Largos según el plano all_REV16; estanques y sumideros se cuentan por unidad." if ALL else
                  "Largo de cada zanja según el plano ENEL; las acometidas se cuentan por unidad." if ELEC else
                  "Largo de cada muro medido en el plano. El muro entre dos sitios usa las fechas del sitio de número menor."
                  if MUROS else "Una fundación por casa." if FUND else
                  "Superficie de acceso más living de cada sitio, medida en el plano (sin fondo de patio)."))
    with st.expander("Ver fechas y diferencias"):
        det = pd.DataFrame({
            columna: d["fila"], **({"Tipo": d["grupo"]} if d["grupo"].any() else {}),
            "Real": d["real"], "Real desde": [fecha_txt(x) for x in d["desde"]], "Planificado": d["plan"],
            "Fechas planificadas": [f"{fecha_txt(i)} → {fecha_txt(f)}" if not pd.isna(i) else "—"
                                    for i, f in zip(d["inicio"], d["fin"])],
            "Diferencia": d["comparacion"]}).reset_index(drop=True)
        st.dataframe(det.style.map(
            lambda v: f"background-color:{COLOR[v]};color:white" if v in ("Atrasado", "Adelantado") else "",
            subset=["Diferencia"]), width="stretch", hide_index=True, height=min(35 * (len(det) + 1) + 3, 900))

with st.expander("Cómo se compara con lo planificado"):
    el = ("un tramo de muro" if MUROS else "un tramo de alcantarillado" if ALC else "un elemento de aguas lluvias" if ALL
          else "un elemento de la red eléctrica" if ELEC
          else "la fundación de una casa" if FUND else "un sitio")
    st.markdown(
        "- **Corte semanal**: el avance se mira al viernes de cada semana y el corte cambia el viernes a las 12:00. "
        "Lo cargado desde un viernes a las 12:00 hasta el viernes siguiente a las 12:00 queda con la fecha del primero.\n"
        f"- **Planificado** (carta Gantt o programa): al viernes elegido, {el} está *No iniciado* antes de su fecha de inicio, "
        "*En proceso* entre inicio y fin, y *Listo* desde su fecha de fin.\n"
        f"- **Real**: el último estado cargado para {el} con fecha de corte igual o anterior a la elegida.\n"
        "- **Diferencias**: *Coincide* si ambos son iguales; *Atrasado* si el real va detrás del plan; "
        "*Adelantado* si va delante; *No iniciado* si ninguno ha empezado.\n"
        "- **Tabla**: suma la cantidad completa de lo que está *En proceso* o *Listo*, tanto en real como en planificado, "
        "y el % es sobre el total de la partida."
        + ("\n- **Muros**: la Gantt de muros va de *Excavación* (inicio) a *Relleno* (fin) y solo tiene fechas para "
           "los muros de zona casa." if MUROS else
           "\n- **Alcantarillado**: cada tramo de cañería entre dos cámaras (plano Urb_ALC_rev15). El estado real sale "
           "del protocolo de rellenos controlados (terminado = *Listo*). El programa asigna una semana a cada tramo: "
           "inicio el lunes y fin el viernes de esa semana." if ALC else
           "\n- **Aguas lluvias**: la red del plano all_REV16, cada elemento con su estado: drenes de fondo de patio "
           "(canaleta 0,3×0,3 rellena de gravilla y dren, con su caja), tramos de colector entre cámaras, estanques de "
           "retención y sumideros dobles con su descarga. Las fechas planificadas de colectores y estanques salen del programa de "
           "urbanización; los drenes salen de la línea Cámara Especial albañilería, según el orden constructivo; los sumideros llevan todos las semanas de su línea." if ALL else
           "\n- **Electricidad**: la red del plano ENEL. El programa asigna semanas por calle y PK, así que cada zanja de baja "
           "tensión lleva las de la calle donde cae su punto medio. Las de media tensión llevan todas las semanas de la fila 258 "
           "y las acometidas las de la fila 264, porque el programa no las separa. Las zanjas del acceso no tienen semana." if ELEC else
           "\n- **Fundaciones**: la Gantt va de *Excavación fundaciones con miniexcavadora* (inicio) a "
           "*Hormigón de fundaciones* (fin)." if FUND else
           "\n- **Terrazas**: se presentan por sitio. El sitio está *Listo* cuando su acceso y su living están listos "
           "y *En proceso* cuando alguna de las dos empezó. El fondo de patio aún no tiene fechas planificadas y se ve en blanco.")
    )
