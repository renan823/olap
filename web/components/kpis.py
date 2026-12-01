import streamlit as st
from services.queries.kpis import QueryPositionKPIs


class KPIBarComponent:
    @staticmethod
    def render():
        # Carrega os dados
        pos_data = QueryPositionKPIs.execute()

        # Exibe
        grid = st.grid(5, border=True)
        grid.metric("Capturas de posição", pos_data["capturas"])
        grid.metric("Capturas no horário", pos_data["pct_horario"])
        grid.metric("Veículos", pos_data["veiculos"])
        grid.metric("Atraso médio", pos_data["atraso_medio"])
