"""Loma La Cruz: avance de obra vs carta Gantt (por ahora, solo terrazas)."""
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
@st.cache_data
def leer_plano():
    feats = json.loads((Path(__file__).parent / "data" / "plano.json").read_text(encoding="utf-8"))["features"]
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


def estado_a_fecha(gantt: pd.DataFrame, estados: pd.DataFrame, corte: date) -> pd.DataFrame:
    """Una fila por sitio y terraza: estado según Gantt, estado real y comparación a la fecha de corte."""
    base = pd.DataFrame([{"sitio": s, "terraza": t} for s in range(1, 49) for t in TERRAZAS])
    df = base.merge(gantt.drop_duplicates(["sitio", "terraza"], keep="last"), on=["sitio", "terraza"], how="left")

    ev = estados[estados["fecha"].notna() & estados["estado"].isin(ESTADOS)]
    ev = ev[ev["fecha"] <= corte].sort_values(["fecha", "registrado"])
    ult = ev.groupby(["sitio", "terraza"]).tail(1)[["sitio", "terraza", "estado", "fecha"]]
    df = df.merge(ult.rename(columns={"estado": "real", "fecha": "desde"}), on=["sitio", "terraza"], how="left")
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
def mapa(df: pd.DataFrame, columna: str, alto: int = 470) -> go.Figure:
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
    sitios = [f for f in leer_plano() if f["elemento"] == "sitio"]
    for f in sitios:
        fig.add_trace(go.Scatter(x=f["x"], y=f["y"], mode="lines", line=dict(color="#333", width=1),
                                 hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(
        x=[f["centro"][0] for f in sitios], y=[f["centro"][1] for f in sitios], mode="text",
        text=[str(f["sitio"]) for f in sitios], textfont=dict(size=11, color="#111"), hoverinfo="skip", showlegend=False,
    ))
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
ss.setdefault("vista", "Real vs Gantt")
ss.setdefault("editando", False)
ss.setdefault("autorizado", False)

# ---------- barra lateral ----------
with st.sidebar:
    st.markdown("### Frentes de obra")
    st.button("Estado Terrazas", type="primary", width="stretch")
    st.button("Estado Muros (próximamente)", disabled=True, width="stretch")
    st.button("Estado Fundaciones (próximamente)", disabled=True, width="stretch")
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

# ---------- encabezado ----------
st.markdown("<h1 style='margin-bottom:0'>Loma La Cruz</h1>", unsafe_allow_html=True)

try:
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

corte = st.date_input("Estado Terrazas a fecha", value=HOY, format="DD/MM/YYYY")
df = estado_a_fecha(gantt, estados, corte)

con_gantt = df[df["plan"] != "Sin Gantt"]
n_gantt = len(con_gantt)
listo_real = int((con_gantt["real"] == "Listo").sum())
listo_plan = int((con_gantt["plan"] == "Listo").sum())
cnt = df["comparacion"].value_counts().to_dict()
sin_gantt = df[df["plan"] == "Sin Gantt"]

if not storage.modo_sheets():
    st.warning("**Modo prueba.** La planilla de Google aún no está conectada: lo que cargues se borra cuando "
               "la app se reinicia.", icon="⚠️")
if len(sin_gantt):
    partes = []
    for t in TERRAZAS:
        sitios = sorted(sin_gantt.loc[sin_gantt["terraza"] == t, "sitio"].unique())
        if len(sitios) == 48:
            partes.append(f"{NOMBRE[t]} (todos los sitios)")
        elif sitios:
            partes.append(f"{NOMBRE[t]}: sitios {', '.join(map(str, sitios))}")
    st.info("Sin fechas en la carta Gantt (se muestran en blanco y no cuentan en la comparación): " + "; ".join(partes) + ".")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Terrazas listas (real)", f"{listo_real} / {n_gantt}", help="Solo terrazas que tienen fechas en la carta Gantt.")
c2.metric("Listas según Gantt", f"{listo_plan} / {n_gantt}", delta=listo_real - listo_plan, delta_color="normal",
          help="El número de abajo es la diferencia real menos Gantt.")
c3.metric("Atrasadas", cnt.get("Atrasado", 0))
c4.metric("Adelantadas", cnt.get("Adelantado", 0))

# ---------- modo edición ----------
if ss.editando:
    st.subheader("Actualizar Estado Terrazas")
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
    actual = df.pivot(index="sitio", columns="terraza", values="real")[TERRAZAS].reset_index()
    actual.columns = ["Sitio", "Acceso", "Living", "Fondo de patio"]
    fecha_cambio = st.date_input("Fecha del cambio", value=HOY, format="DD/MM/YYYY", key="fecha_cambio")
    col_estado = lambda n: st.column_config.SelectboxColumn(n, options=ESTADOS, required=True, width="medium")
    editado = st.data_editor(
        actual, hide_index=True, width="stretch", height=min(38 * 49 + 3, 900), key="editor",
        disabled=["Sitio"],
        column_config={"Sitio": st.column_config.NumberColumn("Sitio", width="small"),
                       "Acceso": col_estado("Acceso"), "Living": col_estado("Living"),
                       "Fondo de patio": col_estado("Fondo de patio")},
    )
    cambios = []
    for (_, a), (_, e) in zip(actual.iterrows(), editado.iterrows()):
        for col, t in zip(["Acceso", "Living", "Fondo de patio"], TERRAZAS):
            if a[col] != e[col]:
                cambios.append({"sitio": int(a["Sitio"]), "terraza": t, "estado": e[col], "fecha": fecha_cambio})
    st.caption(f"**{len(cambios)}** cambios sin guardar.")
    if st.button("Cargar información", type="primary", disabled=not cambios):
        storage.guardar_estados(cambios)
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
    st.markdown(
        "- **Según Gantt**: a la fecha elegida, una terraza está *No iniciado* antes de su fecha de inicio, "
        "*En proceso* entre inicio y fin, y *Listo* desde su fecha de fin.\n"
        "- **Real**: el último estado cargado para esa terraza con fecha igual o anterior a la elegida.\n"
        "- **Diferencias**: *Coincide* si ambos son iguales; *Atrasado* si el real va detrás del plan; "
        "*Adelantado* si va delante; *No iniciado* si ninguno ha empezado."
    )
