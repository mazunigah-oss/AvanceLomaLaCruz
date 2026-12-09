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
    try:
        ws = libro.worksheet(nombre)
    except gspread.WorksheetNotFound:
        ws = libro.add_worksheet(title=nombre, rows=1000, cols=len(columnas))
        ws.append_row(columnas)
    if not ws.row_values(1):
        ws.append_row(columnas)
    return ws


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
            df[c] = pd.to_datetime(df[c], errors="coerce", dayfirst=False).dt.date
    return df


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_gantt() -> pd.DataFrame:
    df = pd.DataFrame()
    if modo_sheets():
        df = pd.DataFrame(_hoja("gantt", GANTT_COLS).get_all_records())
    if df.empty:  # sin hoja "gantt" con datos: usa la carta Gantt incluida en la app
        df = pd.read_csv(DATA / "gantt.csv")
    return _limpiar(df, GANTT_COLS)


@st.cache_data(ttl=60, show_spinner="Cargando datos…")
def leer_estados() -> pd.DataFrame:
    if modo_sheets():
        df = pd.DataFrame(_hoja("estados", ESTADO_COLS).get_all_records())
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
