from pathlib import Path

import streamlit as st
from components.kpis import KPIBarComponent
from components.track_map import TrackMapComponent
from dotenv import load_dotenv

DIRETORIO_BASE = Path(__file__).resolve().parent.parent
load_dotenv(DIRETORIO_BASE / ".env")

# Paginas e tabs
st.set_page_config(page_title="Sanca Movel", page_icon=":bus:", layout="wide")
st.title("Mobilidade Urbana em São Carlos - Dashboard")
st.caption(
    "Dados coletados da API de ônibus Mobilibus, do IBGE e da API climática OpenMeteo"
)



# KPIs
KPIBarComponent.render()
TrackMapComponent.render()
