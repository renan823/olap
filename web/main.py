import dotenv
import streamlit as st
from components.kpis import KPIBarComponent

from components.track_map import TrackMapComponent

st.set_page_config(page_title="Sanca Movel", page_icon=":bus:", layout="wide")
st.title("Mobilidade Urbana em São Carlos - Dashboard")
st.caption(
    "Dados coletados da API de ônibus Mobilibus, do IBGE e da API climática OpenMeteo"
)

dotenv.load_dotenv()

# KPIs
KPIBarComponent.render()
TrackMapComponent.render()
