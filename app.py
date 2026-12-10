"""Loma La Cruz: avance de obra vs carta Gantt (terrazas y muros de contención)."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import storage

st.set_page_config(page_title="Loma La Cruz · Avance de obra", page_icon="🏗️", layout="wide")

TERRAZAS = ["acceso", "living", "fondo_patio"]
NOMBRE = {"acceso": "Acceso", "living": "Living", "fondo_patio": "Fondo de patio"}
ESTADOS = ["No iniciado", "En proceso", "Listo"]
RANGO = {e: i for i, e in enumerate(ESTADOS)}
COLOR = {
    "Listo": "#3BAA5C", "En proceso": "#F2C94C", "No iniciado": "#C9CDD2", "Sin Gantt": "#EEEEEE",
    "Coincide": "#3BAA5C", "Atrasado": "#E0605E", "Adelantado": "#3AAEF0",
}
HOY = datetime.now(ZoneInfo("America/Santiago")).date()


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
    feats = _json("plano.json")["features"]
    out = []
    for f in feats:
        ring = f["geometry"]["coordinates"][0]
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        a = cx = cy = 0.0
        for i in range(len(ring) - 1):
            x0, y0 = ring[i]
            x1, y1 = ring[i + 1]
            c = x0 * y1 - x1 * y0
            a += c
            cx += (x0 + x1) * c
            cy += (y0 + y1) * c
        a *= 0.5
        cen = (cx / (6 * a), cy / (6 * a)) if a else (sum(xs) / len(xs), sum(ys) / len(ys))
        p = f["properties"]
        out.append({"sitio": p["sitio"], "elemento": p["elemento"], "tipo": p["tipo"], "x": xs, "y": ys, "centro": cen})
    return out


def leer_muros() -> list[dict]:
    """Tramos de muro (divisiones de cada muro), tal como vienen en el DXF de DashboardMuros."""
    return _json("muros.json")["tramos"]


def leer_casas() -> list[dict]:
    """Planta de cada casa (del plano LLC_Plano_dashboard_simple), en el mismo sistema que plano.json."""
    return _json("casas.json")["casas"]


def base_fundaciones() -> pd.DataFrame:
    tipos = {f["sitio"]: f["tipo"] for f in leer_plano() if f["elemento"] == "sitio"}
    return pd.DataFrame([{"sitio": c["sitio"], "tipo": tipos.get(c["sitio"], "")} for c in leer_casas()])


def base_terrazas() -> pd.DataFrame:
    return pd.DataFrame([{"sitio": s, "terraza": t} for s in range(1, 49) for t in TERRAZAS])


def base_muros() -> pd.DataFrame:
    return pd.DataFrame([{"tramo": t["id"], "muro": t["muro"], "zona": t["zona"], "sitio": t["sitio"],
                          "dibujado": bool(t["partes"])} for t in leer_muros()])


def estado_a_fecha(base: pd.DataFrame, gantt: pd.DataFrame, estados: pd.DataFrame, corte: date,
                   clave: list[str]) -> pd.DataFrame:
    """Una fila por elemento (terraza o tramo de muro): estado según Gantt, estado real y comparación a la fecha."""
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
def mapa_terrazas(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    by = {(r.sitio, r.terraza): r for r in df.itertuples()}
    fig = go.Figure()
    for f in leer_plano():
        if f["elemento"] == "sitio":
            continue
        r = by.get((f["sitio"], f["elemento"]))
        valor = getattr(r, columna) if r is not None else "Sin Gantt"
        hover = (
            f"<b>Sitio {f['sitio']} · {NOMBRE.get(f['elemento'], f['elemento'])}</b><br>Casa {f['tipo']}"
            + (f"<br>Gantt: {fecha_txt(r.inicio)} → {fecha_txt(r.fin)}<br>Según Gantt: {r.plan}"
               f"<br>Real: {r.real}" + (f" (desde {fecha_txt(r.desde)})" if not pd.isna(r.desde) else "")
               + (f"<br><b>{r.comparacion}</b>" if columna == "comparacion" else "") if r is not None else "")
        )
        fig.add_trace(go.Scatter(
            x=f["x"], y=f["y"], fill="toself", mode="lines", fillcolor=COLOR.get(valor, "#EEEEEE"),
            line=dict(color="white", width=0.8), hoveron="fills", hoverinfo="text", text=hover, showlegend=False,
        ))
    _sitios(fig, "#333")
    return _formato(fig, alto)


def _sitios(fig: go.Figure, color: str):
    sitios = [f for f in leer_plano() if f["elemento"] == "sitio"]
    for f in sitios:
        fig.add_trace(go.Scatter(x=f["x"], y=f["y"], mode="lines", line=dict(color=color, width=1),
                                 hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(
        x=[f["centro"][0] for f in sitios], y=[f["centro"][1] for f in sitios], mode="text",
        text=[str(f["sitio"]) for f in sitios], textfont=dict(size=11, color="#111"), hoverinfo="skip", showlegend=False,
    ))


def _formato(fig: go.Figure, alto: int) -> go.Figure:
    fig.update_xaxes(visible=False, scaleanchor="y", scaleratio=1)
    fig.update_yaxes(visible=False)
    fig.update_layout(height=alto, margin=dict(l=0, r=0, t=0, b=0), plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)", hoverlabel=dict(bgcolor="white", font_color="#1F2328"),
                      dragmode="pan", template="plotly_white")
    return fig


def leer_base_muros() -> dict:
    return _json("muros.json")["base"]


def _lineas(lista):
    xs, ys = [], []
    for linea in lista:
        xs += [p[0] for p in linea] + [None]
        ys += [p[1] for p in linea] + [None]
    return xs, ys


def mapa_muros(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    """Plano de muros de DashboardMuros (deslindes, límite y muros), orientado como el plano de terrazas."""
    by = {r.tramo: r for r in df.itertuples()}
    base = leer_base_muros()
    fig = go.Figure()
    for capa, color, ancho in (("limite", "#D9A7D9", 0.8), ("edificios", "#A9B4E8", 0.8), ("deslindes", "#7A8088", 0.8)):
        xs, ys = _lineas(base[capa])
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=color, width=ancho),
                                 hoverinfo="skip", showlegend=False))
    for t in leer_muros():
        if not t["partes"]:
            continue
        r = by[t["id"]]
        valor = getattr(r, columna)
        xs, ys = _lineas(t["partes"])
        zona = "zona casa" if t["zona"] == "casa" else "zona patio"
        hover = (f"<b>Muro {t['muro']} · {zona}</b><br>Sitio {t['sitio']}"
                 + (f"<br>Gantt: {fecha_txt(r.inicio)} → {fecha_txt(r.fin)}" if r.plan != "Sin Gantt" else "<br>Sin fechas en la Gantt")
                 + f"<br>Según Gantt: {r.plan}<br>Real: {r.real}"
                 + (f" (desde {fecha_txt(r.desde)})" if not pd.isna(r.desde) else "")
                 + (f"<br><b>{r.comparacion}</b>" if columna == "comparacion" else "")
                 + ("<br><i>Ubicación aproximada</i>" if t.get("aproximado") else ""))
        sin = valor == "Sin Gantt"
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode="lines", hoverinfo="text", text=hover, showlegend=False,
            # mismo trazo continuo en todos los planos (zona casa y fondo de patio);
            # sin fechas en la Gantt se pinta gris como "No iniciado" (el detalle queda en el cuadro al pasar el mouse)
            line=dict(color=COLOR["No iniciado"] if sin else COLOR.get(valor, "#9AA0A6"), width=3),
        ))
    fig.add_trace(go.Scatter(
        x=[b["x"] for b in base["sitios"]], y=[b["y"] for b in base["sitios"]], mode="text",
        text=[str(b["sitio"]) for b in base["sitios"]], textfont=dict(size=11, color="#111"),
        hovertext=[f"Sitio {b['sitio']} · Casa {b['tipo']}" for b in base["sitios"]], hoverinfo="text", showlegend=False,
    ))
    return _formato(fig, alto)


def mapa_fundaciones(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
    """Plano de terrazas en gris claro de fondo y la planta de cada casa pintada según su estado."""
    by = {r.sitio: r for r in df.itertuples()}
    fig = go.Figure()
    for f in leer_plano():
        if f["elemento"] != "sitio":
            fig.add_trace(go.Scatter(x=f["x"], y=f["y"], fill="toself", mode="lines", fillcolor="#F6F7F8",
                                     line=dict(color="#E3E5E8", width=0.6), hoverinfo="skip", showlegend=False))
    for f in leer_plano():
        if f["elemento"] == "sitio":
            fig.add_trace(go.Scatter(x=f["x"], y=f["y"], mode="lines", line=dict(color="#7A8088", width=0.8),
                                     hoverinfo="skip", showlegend=False))
    for c in leer_casas():
        r = by[c["sitio"]]
        valor = getattr(r, columna)
        hover = (f"<b>Sitio {c['sitio']} · Casa {r.tipo}</b>"
                 + (f"<br>Gantt: {fecha_txt(r.inicio)} → {fecha_txt(r.fin)}" if r.plan != "Sin Gantt" else "<br>Sin fechas en la Gantt")
                 + f"<br>Según Gantt: {r.plan}<br>Real: {r.real}"
                 + (f" (desde {fecha_txt(r.desde)})" if not pd.isna(r.desde) else "")
                 + (f"<br><b>{r.comparacion}</b>" if columna == "comparacion" else ""))
        fig.add_trace(go.Scatter(
            x=[p[0] for p in c["puntos"]], y=[p[1] for p in c["puntos"]], fill="toself", mode="lines",
            fillcolor=COLOR.get(valor, "#EEEEEE"), line=dict(color="#5A5F66", width=0.8),
            hoveron="fills", hoverinfo="text", text=hover, showlegend=False,
        ))
    sitios = [f for f in leer_plano() if f["elemento"] == "sitio"]
    fig.add_trace(go.Scatter(
        x=[f["centro"][0] for f in sitios], y=[f["centro"][1] for f in sitios], mode="text",
        text=[str(f["sitio"]) for f in sitios], textfont=dict(size=11, color="#111"), hoverinfo="skip", showlegend=False,
    ))
    return _formato(fig, alto)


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
TITULO = "Muros" if MUROS else "Fundaciones" if FUND else "Terrazas"

# ---------- encabezado ----------
st.markdown("<h1 style='margin-bottom:0'>Loma La Cruz</h1>", unsafe_allow_html=True)

try:
    if MUROS:
        gantt = storage.leer_gantt_muros()
        estados = storage.leer_estados_muros()
    elif FUND:
        gantt = storage.leer_gantt_fundaciones()
        estados = storage.leer_estados_fundaciones()
    else:
        gantt = storage.leer_gantt()
        estados = storage.leer_estados()
except Exception as e:  # problema de conexión con Google Sheets
    msg = f"{type(e).__name__}: {e}"
    st.error("No se pudo leer la planilla de Google.\n\n"
             "Revisa que: (1) la planilla esté compartida como Editor con el correo de la cuenta de servicio, "
             "(2) en Google Cloud estén habilitadas Google Sheets API y Google Drive API, y "
             "(3) los Secrets tengan bien el sheet_url y el private_key.\n\n"
             f"Detalle técnico: `{msg[:500]}`")
    st.stop()

corte = st.date_input(f"Estado {TITULO} a fecha", value=HOY, format="DD/MM/YYYY")
if MUROS:
    df = estado_a_fecha(base_muros(), gantt, estados, corte, ["tramo"])
    mapa = mapa_muros
elif FUND:
    df = estado_a_fecha(base_fundaciones(), gantt, estados, corte, ["sitio"])
    mapa = mapa_fundaciones
else:
    df = estado_a_fecha(base_terrazas(), gantt, estados, corte, ["sitio", "terraza"])
    mapa = mapa_terrazas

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
elif FUND:
    if len(sin_gantt):
        st.info("Sin fechas en la carta Gantt (no cuentan en la comparación): sitio "
                + ", ".join(map(str, sorted(sin_gantt["sitio"]))) + ".")
elif len(sin_gantt):
    partes = []
    for t in TERRAZAS:
        sitios = sorted(sin_gantt.loc[sin_gantt["terraza"] == t, "sitio"].unique())
        if len(sitios) == 48:
            partes.append(f"{NOMBRE[t]} (todos los sitios)")
        elif sitios:
            partes.append(f"{NOMBRE[t]}: sitios {', '.join(map(str, sitios))}")
    st.info("Sin fechas en la carta Gantt (se muestran en blanco y no cuentan en la comparación): " + "; ".join(partes) + ".")

c1, c2, c3, c4 = st.columns(4)
elem = "Tramos de muro listos" if MUROS else "Fundaciones listas" if FUND else "Terrazas listas"
c1.metric(f"{elem} (real)", f"{listo_real} / {n_gantt}", help="Solo los que tienen fechas en la carta Gantt.")
c2.metric("Listos según Gantt" if MUROS else "Listas según Gantt", f"{listo_plan} / {n_gantt}",
          delta=listo_real - listo_plan, delta_color="normal", help="El número de abajo es la diferencia real menos Gantt.")
c3.metric("Atrasados" if MUROS else "Atrasadas", cnt.get("Atrasado", 0))
c4.metric("Adelantados" if MUROS else "Adelantadas", cnt.get("Adelantado", 0))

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
               "La tabla parte con el estado a la fecha elegida arriba.")
    fecha_cambio = st.date_input("Fecha del cambio", value=HOY, format="DD/MM/YYYY", key="fecha_cambio")
    col_estado = lambda n: st.column_config.SelectboxColumn(n, options=ESTADOS, required=True, width="medium")
    cambios = []
    if MUROS:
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
    elif FUND:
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
                cambios.append({"sitio": int(a["Sitio"]), "estado": e["Estado"], "fecha": fecha_cambio})
    else:
        actual = df.pivot(index="sitio", columns="terraza", values="real")[TERRAZAS].reset_index()
        actual.columns = ["Sitio", "Acceso", "Living", "Fondo de patio"]
        editado = st.data_editor(
            actual, hide_index=True, width="stretch", height=min(38 * 49 + 3, 900), key="editor",
            disabled=["Sitio"],
            column_config={"Sitio": st.column_config.NumberColumn("Sitio", width="small"),
                           "Acceso": col_estado("Acceso"), "Living": col_estado("Living"),
                           "Fondo de patio": col_estado("Fondo de patio")},
        )
        for (_, a), (_, e) in zip(actual.iterrows(), editado.iterrows()):
            for col, t in zip(["Acceso", "Living", "Fondo de patio"], TERRAZAS):
                if a[col] != e[col]:
                    cambios.append({"sitio": int(a["Sitio"]), "terraza": t, "estado": e[col], "fecha": fecha_cambio})
    st.caption(f"**{len(cambios)}** cambios sin guardar.")
    if st.button("Cargar información", type="primary", disabled=not cambios):
        (storage.guardar_estados_muros if MUROS else storage.guardar_estados_fundaciones if FUND
         else storage.guardar_estados)(cambios)
        ss.pop("editor", None)
        ss.guardado = len(cambios)
        st.rerun()
    if ss.pop("guardado", None):
        st.success("Cambios guardados. Los planos ya muestran el nuevo estado.")
    st.stop()

# ---------- vistas ----------
vista = st.segmented_control("Vista", ["Real vs Gantt", "Diferencias", "Tabla por sitio"], key="vista",
                             label_visibility="collapsed")

if vista == "Real vs Gantt":
    a, b, c = st.columns([5, 5, 2])
    with a:
        st.markdown(f"#### Estado {fecha_txt(corte)}")
        st.plotly_chart(mapa(df, "real"), width="stretch", key="m_real")
    with b:
        st.markdown("#### Estado según Gantt")
        st.plotly_chart(mapa(df, "plan"), width="stretch", key="m_plan")
    with c:
        st.write("")
        simbologia(["Listo", "En proceso", "No iniciado"])
        if MUROS:
            st.caption("El fondo de patio aún no tiene fechas en la Gantt, por eso sale gris en el plano según Gantt.")
    _, mid, _ = st.columns([2, 1, 2])
    mid.button("Comparar", type="primary", width="stretch",
               on_click=lambda: ss.update(vista="Diferencias"))

elif vista == "Diferencias":
    a, c = st.columns([8, 2])
    with a:
        st.markdown(f"#### Real comparado con la Gantt · {fecha_txt(corte)}")
        st.plotly_chart(mapa(df, "comparacion", alto=620), width="stretch", key="m_dif")
    with c:
        st.write("")
        simbologia(["Coincide", "Atrasado", "Adelantado", "No iniciado"], cnt)
        if MUROS:
            st.caption("El fondo de patio aún no tiene fechas en la Gantt, por eso sale gris en el plano según Gantt.")

elif FUND:
    st.markdown(f"#### Estado Fundaciones por sitio · {fecha_txt(corte)}")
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

elif MUROS:
    st.markdown(f"#### Estado Muros por sitio · {fecha_txt(corte)}")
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

else:
    st.markdown(f"#### Estado Terrazas por sitio · {fecha_txt(corte)}")
    sim = {"Listo": "✔", "En proceso": "◐", "No iniciado": ""}
    tabla = df.pivot(index="sitio", columns="terraza", values="real")[TERRAZAS].apply(lambda s: s.map(sim))
    comp = df.pivot(index="sitio", columns="terraza", values="comparacion")[TERRAZAS]
    tabla.index.name = "Sitio"
    tabla.columns = [NOMBRE[t] for t in TERRAZAS]
    estilo = tabla.style.apply(
        lambda _: comp.map(lambda v: f"background-color:{COLOR[v]};color:white" if v in ("Atrasado", "Adelantado") else "").values,
        axis=None,
    )
    st.dataframe(estilo, width="stretch", height=38 * 49 + 3)
    st.caption("✔ Listo · ◐ En proceso · vacío: no iniciado. Fondo rojo: atrasado; azul: adelantado respecto de la Gantt.")

with st.expander("Cómo se compara con la carta Gantt"):
    el = "un tramo de muro" if MUROS else "la fundación de una casa" if FUND else "una terraza"
    st.markdown(
        f"- **Según Gantt**: a la fecha elegida, {el} está *No iniciado* antes de su fecha de inicio, "
        "*En proceso* entre inicio y fin, y *Listo* desde su fecha de fin.\n"
        f"- **Real**: el último estado cargado para {el} con fecha igual o anterior a la elegida.\n"
        "- **Diferencias**: *Coincide* si ambos son iguales; *Atrasado* si el real va detrás del plan; "
        "*Adelantado* si va delante; *No iniciado* si ninguno ha empezado."
        + ("\n- **Muros**: la Gantt de muros va de *Excavación* (inicio) a *Relleno* (fin) y solo tiene fechas para "
           "los muros de zona casa." if MUROS else
           "\n- **Fundaciones**: la Gantt va de *Excavación fundaciones con miniexcavadora* (inicio) a "
           "*Hormigón de fundaciones* (fin)." if FUND else "")
    )
