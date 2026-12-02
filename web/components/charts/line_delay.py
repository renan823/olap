import altair as alt
import pandas as pd
import streamlit as st
from utils.ui import empty_data


def serie_nivel(df: pd.DataFrame, titulo: str) -> None:
    if empty_data(df):
        return
    muitos = len(df) > 8
    marca = (
        alt.Chart(df, title=titulo).mark_line(point=True)
        if muitos
        else alt.Chart(df, title=titulo).mark_bar()
    )

    eixos = dict(
        x=alt.X(
            "membro:N",
            sort=alt.SortField("ordem"),
            title=None,
            axis=alt.Axis(labelAngle=-40 if muitos else 0),
        ),
        y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
        tooltip=[
            "membro",
            alt.Tooltip("atraso_medio_min:Q", format=".2f", title="Atraso (min)"),
            alt.Tooltip("capturas:Q", format=",", title="Capturas"),
        ],
    )

    if not muitos and "nome_regiao" not in df.columns:
        eixos["color"] = alt.Color(
            "atraso_medio_min:Q", scale=alt.Scale(scheme="orangered"), legend=None
        )

    chart = marca.encode(**eixos).properties(height=320)
    st.altair_chart(chart, width="stretch")
