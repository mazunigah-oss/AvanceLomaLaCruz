"""Loma La Cruz: avance de obra vs carta Gantt (terrazas, muros de contención, fundaciones de casas y alcantarillado)."""
from __future__ import annotations

import json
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
    "Listo": "#3BAA5C", "En proceso": "#F2C94C", "No iniciado": "#C9CDD2", "Sin Gantt": "#EEEEEE",
    "Coincide": "#3BAA5C", "Atrasado": "#E0605E", "Adelantado": "#3AAEF0",
}
HOY = datetime.now(ZoneInfo("America/Santiago")).date()


def viernes(d: date) -> date:
    """Corte semanal de avance (Fer): el viernes de esa semana o el anterior. Lo cargado entre un viernes y el
    jueves siguiente cuenta para ese viernes."""
    return d - timedelta(days=(d.weekday() - 4) % 7)


CORTE_ACTUAL = viernes(HOY)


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


def estado_a_fecha(base: pd.DataFrame, gantt: pd.DataFrame, estados: pd.DataFrame, corte: date,
                   clave: list[str]) -> pd.DataFrame:
    """Una fila por elemento (sitio o tramo de muro): estado según Gantt, estado real y comparación al corte."""
    g = gantt[clave + ["inicio", "fin"]].drop_duplicates(clave, keep="last")
    df = base.merge(g, on=clave, how="left")

    ev = estados[estados["fecha"].notna() & estados["estado"].isin(ESTADOS)]
    ev = ev[ev["fecha"] <= corte].sort_values(["fecha", "registrado"])
    ult = ev.groupby(clave).tail(1)[clave + ["estado", "fecha"]]
    df = df.merge(ult.rename(columns={"estado": "real", "fecha": "desde"}), on=clave, how="left")
    df["real"] = df["real"].fillna("No iniciado")

    def plan(r):
        if pd.isna(r["inicio"]) or pd.isna(r["fin"]):
            return "Sin Gantt"
        return "No iniciado" if corte < r["inicio"] else "En proceso" if corte < r["fin"] else "Listo"

    df["plan"] = df.apply(plan, axis=1)

    def comp(r):
        if r["plan"] == "Sin Gantt":
            return "Sin Gantt"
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


def plano(terraza=None, casa=None, muros=None, alto: int = 470, extra=None, ancho_lineas: float = 3) -> go.Figure:
    """terraza(f) y casa(c) devuelven (color, texto) para pintar esa capa; muros es una lista de (partes, color, texto)
    (también se usa para los tramos de alcantarillado); extra(fig) agrega capas encima (cámaras)."""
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
    return ((f"<br>Gantt: {fecha_txt(r.inicio)} → {fecha_txt(r.fin)}" if r.plan != "Sin Gantt" else "<br>Sin fechas en la Gantt")
            + f"<br>Según Gantt: {r.plan}<br>Real: {r.real}"
            + (f" (desde {fecha_txt(r.desde)})" if not pd.isna(r.desde) else "")
            + (f"<br><b>{r.comparacion}</b>" if columna == "comparacion" else ""))


def mapa_terrazas(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    """Estado de terrazas presentado por sitio: acceso y living llevan el color del sitio; el fondo de patio,
    que aún no tiene fechas en la Gantt, queda en blanco."""
    by = {r.sitio: r for r in df.itertuples()}

    def terraza(f):
        r = by.get(f["sitio"])
        if f["elemento"] == "fondo_patio":
            return COLOR["Sin Gantt"], f"<b>Sitio {f['sitio']} · fondo de patio</b><br>Aún sin fechas en la Gantt"
        titulo = f"<b>Sitio {f['sitio']} · acceso y living</b><br>Casa {f['tipo']}"
        if r is None:
            return COLOR["Sin Gantt"], titulo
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
        color = COLOR["No iniciado"] if valor == "Sin Gantt" else COLOR.get(valor, "#9AA0A6")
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
        color = COLOR["No iniciado"] if valor == "Sin Gantt" else COLOR.get(valor, "#9AA0A6")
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


# ---------- barra lateral ----------
with st.sidebar:
    st.markdown("### Frentes de obra")
    st.button("Estado Terrazas", type="primary" if ss.frente == "terrazas" else "secondary", width="stretch",
              on_click=ir_a, args=("terrazas",))
    st.button("Estado Muros", type="primary" if ss.frente == "muros" else "secondary", width="stretch",
              on_click=ir_a, args=("muros",))
    st.button("Estado Fundaciones", type="primary" if ss.frente == "fundaciones" else "secondary", width="stretch",
              on_click=ir_a, args=("fundaciones",))
    st.button("Estado Alcantarillado", type="primary" if ss.frente == "alcantarillado" else "secondary",
              width="stretch", on_click=ir_a, args=("alcantarillado",))
    st.write("")
    if st.button("✏️ Actualizar estado", width="stretch"):
        ss.editando = True
    if ss.editando and st.button("← Volver a los planos", width="stretch"):
        ss.editando = False
    st.divider()
    if storage.modo_sheets():
        st.caption("Datos guardados en Google Sheets.")
    else:
        st.caption("⚠️ Modo prueba: los estados cargados no se guardan de forma permanente.")

MUROS = ss.frente == "muros"
FUND = ss.frente == "fundaciones"
ALC = ss.frente == "alcantarillado"
POR_TRAMO = MUROS or ALC   # muros y alcantarillado van por tramo; terrazas y fundaciones por sitio
TITULO = "Muros" if MUROS else "Fundaciones" if FUND else "Alcantarillado" if ALC else "Terrazas"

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

# Corte semanal: el avance se mira al viernes de cada semana (lo cargado de viernes a jueves cuenta para ese viernes).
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
        help="Lo cargado entre un viernes y el jueves siguiente cuenta para el corte de ese viernes.",
    )
if MUROS:
    df = estado_a_fecha(base_muros(), gantt, estados, corte, ["tramo"])
    mapa = mapa_muros
elif ALC:
    df = estado_a_fecha(base_alcantarillado(), gantt, estados, corte, ["tramo"])
    mapa = mapa_alcantarillado
else:
    df = estado_a_fecha(base_sitios(), gantt, estados, corte, ["sitio"])
    mapa = mapa_fundaciones if FUND else mapa_terrazas

con_gantt = df[df["plan"] != "Sin Gantt"]
n_gantt = len(con_gantt)
listo_real = int((con_gantt["real"] == "Listo").sum())
listo_plan = int((con_gantt["plan"] == "Listo").sum())
cnt = df["comparacion"].value_counts().to_dict()
sin_gantt = df[df["plan"] == "Sin Gantt"]

if not storage.modo_sheets():
    st.warning("**Modo prueba.** La planilla de Google aún no está conectada: lo que cargues se borra cuando "
               "la app se reinicia.", icon="⚠️")
if MUROS:
    avisos = []
    if len(sin_gantt):
        zonas = sorted(sin_gantt["zona"].unique())
        if zonas == ["patio"]:
            avisos.append("los muros de fondo de patio no tienen fechas en la carta Gantt (salen en gris en el plano "
                          "según Gantt y no cuentan en la comparación)")
        else:
            avisos.append("sin fechas en la Gantt: " + ", ".join(sin_gantt["tramo"]))
    nd = df.loc[~df["dibujado"], "tramo"].tolist()
    if nd:
        avisos.append("no se pudieron ubicar en el plano actual: " + ", ".join(nd) + " (sí aparecen en la tabla)")
    if avisos:
        st.info("Muros: " + "; ".join(avisos) + ".")
elif ALC:
    if len(sin_gantt) == len(df):
        st.info("Alcantarillado: aún no está cargado el programa (carta Gantt), por eso el plano según Gantt sale gris "
                "y no hay comparación. El estado real corresponde al protocolo de rellenos controlados de cada tramo.")
    elif len(sin_gantt):
        st.info(f"Alcantarillado: {len(sin_gantt)} tramos no aparecen en el programa (salen grises en el plano según "
                "Gantt y no cuentan en la comparación): " + ", ".join(sin_gantt["tramo"]) + ".")
elif len(sin_gantt):
    st.info("Sin fechas en la carta Gantt (no cuentan en la comparación): sitio "
            + ", ".join(map(str, sorted(sin_gantt["sitio"]))) + ".")

c1, c2, c3, c4 = st.columns(4)
if ALC and n_gantt == 0:   # sin programa todavía: se muestra solo el avance real
    listo = df["real"] == "Listo"
    c1.metric("Tramos listos (real)", f"{int(listo.sum())} / {len(df)}",
              help="Tramos entre cámaras con el protocolo de rellenos controlados terminado.")
    c2.metric("Metros listos", f"{df.loc[listo, 'largo'].sum():,.0f} / {df['largo'].sum():,.0f} m".replace(",", "."))
    c3.metric("Tramos en proceso", int((df["real"] == "En proceso").sum()))
    c4.metric("Según Gantt", "Sin programa")
else:
    elem = "Tramos de muro listos" if MUROS else "Tramos listos" if ALC else "Fundaciones listas" if FUND else "Sitios con terrazas listas"
    a_ = "a" if FUND else "o"
    c1.metric(f"{elem} (real)", f"{listo_real} / {n_gantt}", help="Solo los que tienen fechas en la carta Gantt."
              + ("" if MUROS or FUND or ALC else " Un sitio está listo cuando su acceso y su living están listos."))
    c2.metric(f"List{a_}s según Gantt", f"{listo_plan} / {n_gantt}",
              delta=listo_real - listo_plan, delta_color="normal", help="El número de abajo es la diferencia real menos Gantt.")
    c3.metric(f"Atrasad{a_}s", cnt.get("Atrasado", 0))
    c4.metric(f"Adelantad{a_}s", cnt.get("Adelantado", 0))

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
               f"**viernes {fecha_txt(CORTE_ACTUAL)}** (todo lo cargado entre ese viernes y el jueves siguiente "
               "cuenta para esa semana).")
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
         else storage.guardar_estados_alcantarillado if ALC else storage.guardar_estados)(cambios)
        ss.pop("editor", None)
        ss.guardado = True
        st.rerun()
    if ss.pop("guardado", None):
        st.success("Cambios guardados. Los planos ya muestran el nuevo estado.")
    st.stop()

# ---------- vistas ----------
vista = st.segmented_control("Vista", ["Real vs Gantt", "Diferencias", "Tabla por sitio"], key="vista",
                             label_visibility="collapsed",
                             format_func=lambda v: "Tabla por tramo" if (ALC and v == "Tabla por sitio") else v)

if vista == "Real vs Gantt":
    a, b, c = st.columns([5, 5, 2])
    with a:
        st.markdown(f"#### Estado al viernes {fecha_txt(corte)}")
        st.plotly_chart(mapa(df, "real"), width="stretch", key="m_real")
    with b:
        st.markdown("#### Estado según Gantt")
        st.plotly_chart(mapa(df, "plan"), width="stretch", key="m_plan")
    with c:
        st.write("")
        simbologia(["Listo", "En proceso", "No iniciado"])
        if ALC:
            st.caption("Cada línea es un tramo de cañería entre dos cámaras (círculos). La línea gris segmentada es "
                       "el colector existente.")
        elif MUROS:
            st.caption("El fondo de patio aún no tiene fechas en la Gantt, por eso sale gris en el plano según Gantt.")
        elif not FUND:
            st.caption("El color de cada sitio va en su acceso y su living. El fondo de patio aún no tiene fechas "
                       "en la Gantt, por eso se ve en blanco.")
    _, mid, _ = st.columns([2, 1, 2])
    mid.button("Comparar", type="primary", width="stretch",
               on_click=lambda: ss.update(vista="Diferencias"))

elif vista == "Diferencias":
    a, c = st.columns([8, 2])
    with a:
        st.markdown(f"#### Real comparado con la Gantt · viernes {fecha_txt(corte)}")
        st.plotly_chart(mapa(df, "comparacion", alto=620), width="stretch", key="m_dif")
    with c:
        st.write("")
        simbologia(["Coincide", "Atrasado", "Adelantado", "No iniciado"], cnt)
        if ALC:
            st.caption("Los tramos que no están en el programa salen grises en esta vista.")
        elif MUROS:
            st.caption("El fondo de patio aún no tiene fechas en la Gantt, por eso sale gris en el plano según Gantt.")
        elif not FUND:
            st.caption("El color de cada sitio va en su acceso y su living. El fondo de patio aún no tiene fechas "
                       "en la Gantt, por eso se ve en blanco.")

elif ALC:
    st.markdown(f"#### Estado Alcantarillado por tramo · viernes {fecha_txt(corte)}")
    tabla = pd.DataFrame({
        "Tramo": df["nombre"], "Largo (m)": df["largo"].round(0).astype(int), "Real": df["real"],
        "Real desde": [fecha_txt(d) for d in df["desde"]],
        "Según Gantt": df["plan"],
        "Gantt": [f"{fecha_txt(i)} → {fecha_txt(f)}" if not pd.isna(i) else "—" for i, f in zip(df["inicio"], df["fin"])],
        "Comparación": df["comparacion"],
    }).reset_index(drop=True)
    estilo = tabla.style.map(
        lambda v: f"background-color:{COLOR[v]};color:white" if v in ("Atrasado", "Adelantado") else "",
        subset=["Comparación"])
    st.dataframe(estilo, width="stretch", hide_index=True, height=min(38 * (len(tabla) + 1) + 3, 1200))
    st.caption("Tramos nombrados por sus cámaras en el sentido del escurrimiento. Real = protocolo de rellenos "
               "controlados.")

elif not MUROS:
    st.markdown(f"#### Estado {TITULO} por sitio · viernes {fecha_txt(corte)}")
    t = df.sort_values("sitio")
    tabla = pd.DataFrame({
        "Sitio": t["sitio"], "Casa": t["tipo"], "Real": t["real"], "Según Gantt": t["plan"],
        "Gantt": [f"{fecha_txt(i)} → {fecha_txt(f)}" if not pd.isna(i) else "—" for i, f in zip(t["inicio"], t["fin"])],
        "Comparación": t["comparacion"],
    }).reset_index(drop=True)
    estilo = tabla.style.map(
        lambda v: f"background-color:{COLOR[v]};color:white" if v in ("Atrasado", "Adelantado") else "",
        subset=["Comparación"])
    st.dataframe(estilo, width="stretch", hide_index=True, height=38 * 49 + 3)
    st.caption("Fondo rojo: atrasado; azul: adelantado respecto de la Gantt.")

else:
    st.markdown(f"#### Estado Muros por sitio · viernes {fecha_txt(corte)}")
    t = df.sort_values(["sitio", "tramo"]).copy()
    tabla = pd.DataFrame({
        "Sitio": t["sitio"], "Muro": t["muro"], "Zona": t["zona"].map({"casa": "Casa", "patio": "Patio"}),
        "Real": t["real"], "Según Gantt": t["plan"],
        "Gantt": [f"{fecha_txt(i)} → {fecha_txt(f)}" if not pd.isna(i) else "—" for i, f in zip(t["inicio"], t["fin"])],
        "Comparación": t["comparacion"],
    }).reset_index(drop=True)
    estilo = tabla.style.map(
        lambda v: f"background-color:{COLOR[v]};color:white" if v in ("Atrasado", "Adelantado") else "",
        subset=["Comparación"])
    st.dataframe(estilo, width="stretch", hide_index=True, height=min(38 * (len(tabla) + 1) + 3, 1200))
    st.caption("Fondo rojo: atrasado; azul: adelantado respecto de la Gantt. Los muros entre dos sitios se asignan "
               "al sitio de número menor y usan sus fechas de la Gantt.")

with st.expander("Cómo se compara con la carta Gantt"):
    el = "un tramo de muro" if MUROS else "un tramo de alcantarillado" if ALC else "la fundación de una casa" if FUND else "un sitio"
    st.markdown(
        "- **Corte semanal**: el avance se mira al viernes de cada semana. Lo cargado entre un viernes y el jueves "
        "siguiente queda con la fecha de ese viernes.\n"
        f"- **Según Gantt**: al viernes elegido, {el} está *No iniciado* antes de su fecha de inicio, "
        "*En proceso* entre inicio y fin, y *Listo* desde su fecha de fin.\n"
        f"- **Real**: el último estado cargado para {el} con fecha de corte igual o anterior a la elegida.\n"
        "- **Diferencias**: *Coincide* si ambos son iguales; *Atrasado* si el real va detrás del plan; "
        "*Adelantado* si va delante; *No iniciado* si ninguno ha empezado."
        + ("\n- **Muros**: la Gantt de muros va de *Excavación* (inicio) a *Relleno* (fin) y solo tiene fechas para "
           "los muros de zona casa." if MUROS else
           "\n- **Alcantarillado**: cada tramo de cañería entre dos cámaras (plano Urb_ALC_rev15). El estado real sale "
           "del protocolo de rellenos controlados (terminado = *Listo*). El programa asigna una semana a cada tramo: "
           "inicio el lunes y fin el viernes de esa semana." if ALC else
           "\n- **Fundaciones**: la Gantt va de *Excavación fundaciones con miniexcavadora* (inicio) a "
           "*Hormigón de fundaciones* (fin)." if FUND else
           "\n- **Terrazas**: se presentan por sitio. El sitio está *Listo* cuando su acceso y su living están listos "
           "y *En proceso* cuando alguna de las dos empezó. El fondo de patio aún no tiene fechas en la Gantt y se ve en blanco.")
    )
