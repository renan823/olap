import altair as alt
import pandas as pd
import streamlit as st
from services.queries.cube import CORES_REGIAO, ORDEM_REGIAO
from utils.ui import empty_data


def region_bar_chart(df: pd.DataFrame, titulo: str) -> None:
    if empty_data(df):
        return

    chart = (
        alt.Chart(df, title=titulo)
        .mark_bar()
        .encode(
            x=alt.X(
                "nome_regiao:N",
                sort=ORDEM_REGIAO,
                title=None,
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
            color=alt.Color(
                "nome_regiao:N",
                scale=alt.Scale(domain=ORDEM_REGIAO, range=CORES_REGIAO),
                legend=None,
            ),
            tooltip=[
                "nome_regiao",
                alt.Tooltip("atraso_medio_min:Q", format=".2f", title="Atraso (min)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=280)
    )
    st.altair_chart(chart, width="stretch")

def barras_horizontais(df: pd.DataFrame, titulo: str, cor_regiao: bool = False) -> None:
    if empty_data(df):
        return
        
    cor = (
        alt.Color(
            "nome_regiao:N",
            scale=alt.Scale(domain=ORDEM_REGIAO, range=CORES_REGIAO),
            title="Região",
        )
        if cor_regiao and "nome_regiao" in df.columns
        else alt.Color(
            "atraso_medio_min:Q", scale=alt.Scale(scheme="orangered"), legend=None
        )
    )
    
    chart = (
        alt.Chart(df, title=titulo)
        .mark_bar()
        .encode(
            x=alt.X("atraso_medio_min:Q", title="Atraso médio (min)"),
            y=alt.Y("membro:N", sort="-x", title=None),
            color=cor,
            tooltip=[
                "membro",
                alt.Tooltip("atraso_medio_min:Q", format=".2f", title="Atraso (min)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=max(280, 28 * len(df)))
    )
    
    st.altair_chart(chart, width="stretch")