import altair as alt
import pandas as pd
import streamlit as st
from utils.ui import empty_data


# Grafico de barras dos membors
def member_bar_chart(df: pd.DataFrame, destaque: str, titulo: str) -> None:
    if empty_data(df):
        return

    chart = (
        alt.Chart(df, title=titulo)
        .transform_calculate(
            grupo=f"datum.membro == '{destaque}' ? 'Fatia selecionada' : 'Demais membros'"
        )
        .mark_bar()
        .encode(
            x=alt.X("membro:N", title=None, axis=alt.Axis(labelAngle=-30)),
            y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
            color=alt.Color(
                "grupo:N",
                title=None,
                scale=alt.Scale(
                    domain=["Fatia selecionada", "Demais membros"],
                    range=["#e76f51", "#ced4da"],
                ),
                legend=alt.Legend(orient="top"),
            ),
            tooltip=[
                "membro",
                alt.Tooltip("atraso_medio_min:Q", format=".2f", title="Atraso (min)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=320)
    )
    st.altair_chart(chart, width="stretch")
