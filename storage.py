"""Lectura y guardado de datos.

Con credenciales de Google en st.secrets usa una planilla de Google Sheets con dos hojas:
  - gantt:   sitio, terraza, inicio, fin          (fechas AAAA-MM-DD)
  - estados: sitio, terraza, estado, fecha, registrado, usuario
La carta Gantt sale de la hoja "gantt" si tiene datos; si no, de data/gantt.csv.
Sin credenciales funciona en "modo prueba": los cambios se guardan en data/estados_local.csv,
que en Streamlit Cloud se borra cuando la app se reinicia.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

DATA = Path(__file__).parent / "data"
GANTT_COLS = ["sitio", "terraza", "inicio", "fin"]
ESTADO_COLS = ["sitio", "terraza", "estado", "fecha", "registrado", "usuario"]
TZ = ZoneInfo("America/Santiago")


def modo_sheets() -> bool:
    try:
        return ("gcp_service_account" in st.secrets or "gcp_json" in st.secrets) and "sheet_url" in st.secrets
    except Exception:  # sin archivo secrets.toml
        return False


@st.cache_resource
def _libro():
    import gspread

    import json

    if "gcp_json" in st.secrets:  # el archivo JSON pegado completo entre comillas triples simples
        info = json.loads(st.secrets["gcp_json"])
    else:
        info = {k: v for k, v in st.secrets["gcp_service_account"].items()}
    info["private_key"] = info.get("private_key", "").replace("\\n", "\n")
    gc = gspread.service_account_from_dict(info)
    return gc.open_by_url(st.secrets["sheet_url"])


def _hoja(nombre: str, columnas: list[str]):
    import gspread

    libro = _libro()
    # busca la hoja sin importar mayúsculas ni espacios ("Gantt", "gantt ", etc.)
    ws = next((w for w in libro.worksheets() if w.title.strip().lower() == nombre), None)
    if ws is None:
        try:
            ws = libro.add_worksheet(title=nombre, rows=1000, cols=len(columnas))
        except gspread.exceptions.APIError:
            ws = libro.worksheet(nombre)
    if not ws.row_values(1):
        ws.append_row(columnas)
    return ws


def _registros(ws) -> pd.DataFrame:
    filas = ws.get_all_values()
    if len(filas) < 2:
        return pd.DataFrame()
    cab = [str(c).strip().lower() for c in filas[0]]
    return pd.DataFrame([f + [""] * (len(cab) - len(f)) for f in filas[1:]], columns=cab)


def _fecha(v):
    """Acepta AAAA-MM-DD, DD-MM-AAAA o DD/MM/AAAA (formato chileno)."""
    if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == "":
        return None
    t = str(v).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%y", "%d/%m/%y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    d = pd.to_datetime(v, errors="coerce", dayfirst=True)
    return None if pd.isna(d) else d.date()


def _limpiar(df: pd.DataFrame, columnas: list[str]) -> pd.DataFrame:
    for c in columnas:
        if c not in df.columns:
            df[c] = ""
    df = df[columnas].copy()
    df["sitio"] = pd.to_numeric(df["sitio"], errors="coerce")
    df = df.dropna(subset=["sitio"])
    df["sitio"] = df["sitio"].astype(int)
    df["terraza"] = df["terraza"].astype(str).str.strip().str.lower().str.replace(" ", "_")
    for c in ("inicio", "fin", "fecha"):
        if c in df.columns:
            df[c] = df[c].map(_fecha)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_gantt() -> pd.DataFrame:
    df = pd.DataFrame()
    if modo_sheets():
        df = _registros(_hoja("gantt", GANTT_COLS))
        if not df.empty:
            df = _limpiar(df, GANTT_COLS).dropna(subset=["inicio", "fin"])
    if df.empty:  # hoja "gantt" vacía o sin las columnas sitio/terraza/inicio/fin: usa la Gantt incluida en la app
        df = _limpiar(pd.read_csv(DATA / "gantt.csv"), GANTT_COLS)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_estados() -> pd.DataFrame:
    if modo_sheets():
        df = _registros(_hoja("estados", ESTADO_COLS))
    else:
        local = DATA / "estados_local.csv"
        df = pd.read_csv(local) if local.exists() else pd.DataFrame(columns=ESTADO_COLS)
    if df.empty:
        return pd.DataFrame(columns=ESTADO_COLS)
    return _limpiar(df, ESTADO_COLS)


def guardar_estados(cambios: list[dict], usuario: str = "") -> None:
    """cambios: [{sitio, terraza, estado, fecha(date)}]"""
    ahora = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    filas = [[c["sitio"], c["terraza"], c["estado"], c["fecha"].isoformat(), ahora, usuario] for c in cambios]
    if modo_sheets():
        _hoja("estados", ESTADO_COLS).append_rows(filas, value_input_option="RAW")
    else:
        local = DATA / "estados_local.csv"
        nuevo = pd.DataFrame(filas, columns=ESTADO_COLS)
        nuevo.to_csv(local, mode="a", header=not local.exists(), index=False)
    leer_estados.clear()


# ---------- muros de contención ----------
# Hojas: gantt_muros (tramo, sitio, inicio, fin) opcional; estados_muros (tramo, estado, fecha, registrado, usuario)
GANTT_MUROS_COLS = ["tramo", "sitio", "inicio", "fin"]
ESTADO_MUROS_COLS = ["tramo", "estado", "fecha", "registrado", "usuario"]


def _limpiar_muros(df: pd.DataFrame, columnas: list[str]) -> pd.DataFrame:
    for c in columnas:
        if c not in df.columns:
            df[c] = ""
    df = df[columnas].copy()
    df["tramo"] = df["tramo"].astype(str).str.strip().str.upper()
    df = df[df["tramo"] != ""]
    for c in ("inicio", "fin", "fecha"):
        if c in df.columns:
            df[c] = df[c].map(_fecha)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_gantt_muros() -> pd.DataFrame:
    df = pd.DataFrame()
    if modo_sheets():
        libro = _libro()
        if any(w.title.strip().lower() == "gantt_muros" for w in libro.worksheets()):
            df = _registros(_hoja("gantt_muros", GANTT_MUROS_COLS))
            if not df.empty:
                df = _limpiar_muros(df, GANTT_MUROS_COLS).dropna(subset=["inicio", "fin"])
    if df.empty:  # sin hoja gantt_muros: usa la Gantt incluida en la app (filas 26 a 41 de la carta Gantt)
        df = _limpiar_muros(pd.read_csv(DATA / "gantt_muros.csv"), GANTT_MUROS_COLS)
    return df[["tramo", "inicio", "fin"]]


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_estados_muros() -> pd.DataFrame:
    if modo_sheets():
        df = _registros(_hoja("estados_muros", ESTADO_MUROS_COLS))
    else:
        local = DATA / "estados_muros_local.csv"
        df = pd.read_csv(local) if local.exists() else pd.DataFrame(columns=ESTADO_MUROS_COLS)
    if df.empty:
        return pd.DataFrame(columns=ESTADO_MUROS_COLS)
    return _limpiar_muros(df, ESTADO_MUROS_COLS)


def guardar_estados_muros(cambios: list[dict], usuario: str = "") -> None:
    """cambios: [{tramo, estado, fecha(date)}]"""
    ahora = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    filas = [[c["tramo"], c["estado"], c["fecha"].isoformat(), ahora, usuario] for c in cambios]
    if modo_sheets():
        _hoja("estados_muros", ESTADO_MUROS_COLS).append_rows(filas, value_input_option="RAW")
    else:
        local = DATA / "estados_muros_local.csv"
        nuevo = pd.DataFrame(filas, columns=ESTADO_MUROS_COLS)
        nuevo.to_csv(local, mode="a", header=not local.exists(), index=False)
    leer_estados_muros.clear()


# ---------- fundaciones de casas ----------
# Hojas: gantt_fundaciones (sitio, inicio, fin) opcional; estados_fundaciones (sitio, estado, fecha, registrado, usuario)
GANTT_FUND_COLS = ["sitio", "inicio", "fin"]
ESTADO_FUND_COLS = ["sitio", "estado", "fecha", "registrado", "usuario"]


def _limpiar_fund(df: pd.DataFrame, columnas: list[str]) -> pd.DataFrame:
    for c in columnas:
        if c not in df.columns:
            df[c] = ""
    df = df[columnas].copy()
    df["sitio"] = pd.to_numeric(df["sitio"], errors="coerce")
    df = df.dropna(subset=["sitio"])
    df["sitio"] = df["sitio"].astype(int)
    for c in ("inicio", "fin", "fecha"):
        if c in df.columns:
            df[c] = df[c].map(_fecha)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_gantt_fundaciones() -> pd.DataFrame:
    df = pd.DataFrame()
    if modo_sheets():
        if any(w.title.strip().lower() == "gantt_fundaciones" for w in _libro().worksheets()):
            df = _registros(_hoja("gantt_fundaciones", GANTT_FUND_COLS))
            if not df.empty:
                df = _limpiar_fund(df, GANTT_FUND_COLS).dropna(subset=["inicio", "fin"])
    if df.empty:  # sin hoja gantt_fundaciones: usa la Gantt incluida en la app (filas 52 a 62 de la carta Gantt)
        df = _limpiar_fund(pd.read_csv(DATA / "gantt_fundaciones.csv"), GANTT_FUND_COLS)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_estados_fundaciones() -> pd.DataFrame:
    if modo_sheets():
        df = _registros(_hoja("estados_fundaciones", ESTADO_FUND_COLS))
    else:
        local = DATA / "estados_fundaciones_local.csv"
        df = pd.read_csv(local) if local.exists() else pd.DataFrame(columns=ESTADO_FUND_COLS)
    if df.empty:
        return pd.DataFrame(columns=ESTADO_FUND_COLS)
    return _limpiar_fund(df, ESTADO_FUND_COLS)


def guardar_estados_fundaciones(cambios: list[dict], usuario: str = "") -> None:
    """cambios: [{sitio, estado, fecha(date)}]"""
    ahora = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    filas = [[c["sitio"], c["estado"], c["fecha"].isoformat(), ahora, usuario] for c in cambios]
    if modo_sheets():
        _hoja("estados_fundaciones", ESTADO_FUND_COLS).append_rows(filas, value_input_option="RAW")
    else:
        local = DATA / "estados_fundaciones_local.csv"
        nuevo = pd.DataFrame(filas, columns=ESTADO_FUND_COLS)
        nuevo.to_csv(local, mode="a", header=not local.exists(), index=False)
    leer_estados_fundaciones.clear()


# ---------- alcantarillado ----------
# Hojas: gantt_alcantarillado (tramo, inicio, fin) opcional; estados_alcantarillado (tramo, estado, fecha, registrado, usuario).
# El tramo se nombra por sus cámaras en el sentido del escurrimiento, por ejemplo "52-53" o "45B-41".
GANTT_ALC_COLS = ["tramo", "inicio", "fin"]
ESTADO_ALC_COLS = ["tramo", "estado", "fecha", "registrado", "usuario"]


def _tramo_alc(v) -> str:
    """Acepta "52-53", "CI N°52 - CI N°53", "C.I. 52-53", etc."""
    t = str(v).upper().replace("C.I.", "").replace("CI", "").replace("N°", "").replace("Nº", "").replace(" ", "")
    return t


def _limpiar_alc(df: pd.DataFrame, columnas: list[str]) -> pd.DataFrame:
    df = _limpiar_muros(df, columnas)
    df["tramo"] = df["tramo"].map(_tramo_alc)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_gantt_alcantarillado() -> pd.DataFrame:
    df = pd.DataFrame()
    if modo_sheets():
        if any(w.title.strip().lower() == "gantt_alcantarillado" for w in _libro().worksheets()):
            df = _registros(_hoja("gantt_alcantarillado", GANTT_ALC_COLS))
            if not df.empty:
                df = _limpiar_alc(df, GANTT_ALC_COLS).dropna(subset=["inicio", "fin"])
    if df.empty:  # sin hoja gantt_alcantarillado: usa el programa incluido en la app
        df = _limpiar_alc(pd.read_csv(DATA / "gantt_alcantarillado.csv", dtype=str), GANTT_ALC_COLS)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_estados_alcantarillado() -> pd.DataFrame:
    if modo_sheets():
        df = _registros(_hoja("estados_alcantarillado", ESTADO_ALC_COLS))
    else:
        local = DATA / "estados_alcantarillado_local.csv"
        df = pd.read_csv(local, dtype=str) if local.exists() else pd.DataFrame(columns=ESTADO_ALC_COLS)
    if df.empty:
        return pd.DataFrame(columns=ESTADO_ALC_COLS)
    return _limpiar_alc(df, ESTADO_ALC_COLS)


def guardar_estados_alcantarillado(cambios: list[dict], usuario: str = "") -> None:
    """cambios: [{tramo, estado, fecha(date)}]"""
    ahora = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    filas = [[c["tramo"], c["estado"], c["fecha"].isoformat(), ahora, usuario] for c in cambios]
    if modo_sheets():
        _hoja("estados_alcantarillado", ESTADO_ALC_COLS).append_rows(filas, value_input_option="RAW")
    else:
        local = DATA / "estados_alcantarillado_local.csv"
        nuevo = pd.DataFrame(filas, columns=ESTADO_ALC_COLS)
        nuevo.to_csv(local, mode="a", header=not local.exists(), index=False)
    leer_estados_alcantarillado.clear()


# ---------- aguas lluvias ----------
# Red del plano all_REV16: drenes de fondo de patio, tramos de colector, estanques de retención y sumideros.
# Cada elemento tiene un código, por ejemplo "DREN 12", "COL 4-5", "EST 1" o "SUM 14a".
# Hojas: gantt_aguas_lluvias (elemento, inicio, fin) opcional; estados_aguas_lluvias (elemento, estado, fecha, registrado, usuario).
GANTT_ALL_COLS = ["elemento", "inicio", "fin"]
ESTADO_ALL_COLS = ["elemento", "estado", "fecha", "registrado", "usuario"]


def _elemento_all(v) -> str:
    """Acepta "dren 12", "COL 4-5", "Col  4 - 5", etc."""
    t = " ".join(str(v).upper().split())
    return t.replace(" - ", "-")


def _limpiar_all(df: pd.DataFrame, columnas: list[str]) -> pd.DataFrame:
    for c in columnas:
        if c not in df.columns:
            df[c] = ""
    df = df[columnas].copy()
    df["elemento"] = df["elemento"].map(_elemento_all)
    df = df[df["elemento"] != ""]
    for c in ("inicio", "fin", "fecha"):
        if c in df.columns:
            df[c] = df[c].map(_fecha)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_gantt_aguas_lluvias() -> pd.DataFrame:
    df = pd.DataFrame()
    if modo_sheets():
        if any(w.title.strip().lower() == "gantt_aguas_lluvias" for w in _libro().worksheets()):
            df = _registros(_hoja("gantt_aguas_lluvias", GANTT_ALL_COLS))
            if not df.empty:
                df = _limpiar_all(df, GANTT_ALL_COLS).dropna(subset=["inicio", "fin"])
    if df.empty:  # sin hoja gantt_aguas_lluvias: usa las fechas del programa de urbanización (colectores y estanques)
        df = _limpiar_all(pd.read_csv(DATA / "gantt_aguas_lluvias.csv", dtype=str), GANTT_ALL_COLS)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_estados_aguas_lluvias() -> pd.DataFrame:
    if modo_sheets():
        df = _registros(_hoja("estados_aguas_lluvias", ESTADO_ALL_COLS))
    else:
        local = DATA / "estados_aguas_lluvias_local.csv"
        df = pd.read_csv(local, dtype=str) if local.exists() else pd.DataFrame(columns=ESTADO_ALL_COLS)
    if df.empty:
        return pd.DataFrame(columns=ESTADO_ALL_COLS)
    return _limpiar_all(df, ESTADO_ALL_COLS)


def guardar_estados_aguas_lluvias(cambios: list[dict], usuario: str = "") -> None:
    """cambios: [{elemento, estado, fecha(date)}]"""
    ahora = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    filas = [[c["elemento"], c["estado"], c["fecha"].isoformat(), ahora, usuario] for c in cambios]
    if modo_sheets():
        _hoja("estados_aguas_lluvias", ESTADO_ALL_COLS).append_rows(filas, value_input_option="RAW")
    else:
        local = DATA / "estados_aguas_lluvias_local.csv"
        nuevo = pd.DataFrame(filas, columns=ESTADO_ALL_COLS)
        nuevo.to_csv(local, mode="a", header=not local.exists(), index=False)
    leer_estados_aguas_lluvias.clear()


# ---------- electricidad ----------
# Red del plano ENEL: zanjas MT y BT entre cámaras y acometida de cada casa.
# Cada elemento tiene un código, por ejemplo "MT C03-C04", "BT C13-C15" o "ACOM 12".
# Hojas: gantt_electricidad (elemento, inicio, fin) opcional; estados_electricidad (elemento, estado, fecha, registrado, usuario).
GANTT_ELEC_COLS = ["elemento", "inicio", "fin"]
ESTADO_ELEC_COLS = ["elemento", "estado", "fecha", "registrado", "usuario"]


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_gantt_electricidad() -> pd.DataFrame:
    df = pd.DataFrame()
    if modo_sheets():
        if any(w.title.strip().lower() == "gantt_electricidad" for w in _libro().worksheets()):
            df = _registros(_hoja("gantt_electricidad", GANTT_ELEC_COLS))
            if not df.empty:
                df = _limpiar_all(df, GANTT_ELEC_COLS).dropna(subset=["inicio", "fin"])
    if df.empty:  # sin hoja gantt_electricidad: usa las fechas del programa de urbanización (plano ENEL)
        df = _limpiar_all(pd.read_csv(DATA / "gantt_electricidad.csv", dtype=str), GANTT_ELEC_COLS)
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_estados_electricidad() -> pd.DataFrame:
    if modo_sheets():
        df = _registros(_hoja("estados_electricidad", ESTADO_ELEC_COLS))
    else:
        local = DATA / "estados_electricidad_local.csv"
        df = pd.read_csv(local, dtype=str) if local.exists() else pd.DataFrame(columns=ESTADO_ELEC_COLS)
    if df.empty:
        return pd.DataFrame(columns=ESTADO_ELEC_COLS)
    return _limpiar_all(df, ESTADO_ELEC_COLS)


def guardar_estados_electricidad(cambios: list[dict], usuario: str = "") -> None:
    """cambios: [{elemento, estado, fecha(date)}]"""
    ahora = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    filas = [[c["elemento"], c["estado"], c["fecha"].isoformat(), ahora, usuario] for c in cambios]
    if modo_sheets():
        _hoja("estados_electricidad", ESTADO_ELEC_COLS).append_rows(filas, value_input_option="RAW")
    else:
        local = DATA / "estados_electricidad_local.csv"
        nuevo = pd.DataFrame(filas, columns=ESTADO_ELEC_COLS)
        nuevo.to_csv(local, mode="a", header=not local.exists(), index=False)
    leer_estados_electricidad.clear()


# ---------- movimiento de tierra ----------
# Un % de avance por sitio (la terraza N del programa de urbanización es el sitio N del plano).
# Hoja: estados_movimiento_tierra (sitio, porcentaje, fecha, registrado, usuario).
ESTADO_MT_COLS = ["sitio", "porcentaje", "fecha", "registrado", "usuario"]


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_estados_movimiento_tierra() -> pd.DataFrame:
    if modo_sheets():
        df = _registros(_hoja("estados_movimiento_tierra", ESTADO_MT_COLS))
    else:
        local = DATA / "estados_movimiento_tierra_local.csv"
        df = pd.read_csv(local) if local.exists() else pd.DataFrame(columns=ESTADO_MT_COLS)
    if df.empty:
        return pd.DataFrame(columns=ESTADO_MT_COLS)
    df = _limpiar_fund(df, ESTADO_MT_COLS)
    df["porcentaje"] = pd.to_numeric(df["porcentaje"].astype(str).str.replace("%", "").str.replace(",", ".").str.strip(),
                                     errors="coerce").clip(0, 100)
    return df.dropna(subset=["porcentaje", "fecha"])


def guardar_estados_movimiento_tierra(cambios: list[dict], usuario: str = "") -> None:
    """cambios: [{sitio, porcentaje (0 a 100), fecha(date)}]"""
    ahora = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    filas = [[c["sitio"], c["porcentaje"], c["fecha"].isoformat(), ahora, usuario] for c in cambios]
    if modo_sheets():
        _hoja("estados_movimiento_tierra", ESTADO_MT_COLS).append_rows(filas, value_input_option="RAW")
    else:
        local = DATA / "estados_movimiento_tierra_local.csv"
        nuevo = pd.DataFrame(filas, columns=ESTADO_MT_COLS)
        nuevo.to_csv(local, mode="a", header=not local.exists(), index=False)
    leer_estados_movimiento_tierra.clear()


# ---------- pavimento ----------
# Un % de avance de corte por tramo de calle (los de data/pavimento.json: "PK 0-20", "Pasaje 1", "Acceso").
# Hoja: estados_pavimento (tramo, porcentaje, fecha, registrado, usuario).
ESTADO_PAV_COLS = ["tramo", "porcentaje", "fecha", "registrado", "usuario"]


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_estados_pavimento() -> pd.DataFrame:
    """La columna tramo vuelve en mayúsculas."""
    if modo_sheets():
        df = _registros(_hoja("estados_pavimento", ESTADO_PAV_COLS))
    else:
        local = DATA / "estados_pavimento_local.csv"
        df = pd.read_csv(local) if local.exists() else pd.DataFrame(columns=ESTADO_PAV_COLS)
    if df.empty:
        return pd.DataFrame(columns=ESTADO_PAV_COLS)
    df = _limpiar_muros(df, ESTADO_PAV_COLS)
    df["porcentaje"] = pd.to_numeric(df["porcentaje"].astype(str).str.replace("%", "").str.replace(",", ".").str.strip(),
                                     errors="coerce").clip(0, 100)
    return df.dropna(subset=["porcentaje", "fecha"])


def guardar_estados_pavimento(cambios: list[dict], usuario: str = "") -> None:
    """cambios: [{tramo, porcentaje (0 a 100), fecha(date)}]"""
    ahora = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    filas = [[c["tramo"], c["porcentaje"], c["fecha"].isoformat(), ahora, usuario] for c in cambios]
    if modo_sheets():
        _hoja("estados_pavimento", ESTADO_PAV_COLS).append_rows(filas, value_input_option="RAW")
    else:
        local = DATA / "estados_pavimento_local.csv"
        nuevo = pd.DataFrame(filas, columns=ESTADO_PAV_COLS)
        nuevo.to_csv(local, mode="a", header=not local.exists(), index=False)
    leer_estados_pavimento.clear()
