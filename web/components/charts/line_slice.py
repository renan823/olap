import altair as alt
import pandas as pd
import streamlit as st
from utils.ui import empty_data


def slice_line_chart(df: pd.DataFrame, nome_fatia: str) -> None:
    if empty_data(df):
        return

    rotulo_fatia = f"Fatia · {nome_fatia}"
    rotulo_resto = "Restante do cubo"

    longo = df.melt(
        id_vars=["hora", "ordem", "capturas_fatia"],
        value_vars=["fatia", "restante"],
        var_name="serie",
        value_name="atraso_medio_min",
    )
    longo["serie"] = longo["serie"].replace(
        {
            "fatia": rotulo_fatia,
            "restante": rotulo_resto,
        }
    )
    longo = longo.dropna(subset=["atraso_medio_min"])

    chart = (
        alt.Chart(longo, title="Atraso médio por hora")
        .mark_line(point=True)
        .encode(
            x=alt.X(
                "hora:N",
                sort=alt.SortField("ordem"),
                title="Hora",
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
            color=alt.Color(
                "serie:N",
                title=None,
                scale=alt.Scale(
                    domain=[rotulo_fatia, rotulo_resto],
                    range=["#e76f51", "#6c757d"],
                ),
                legend=alt.Legend(orient="top", labelLimit=0),
            ),
            tooltip=[
                "hora",
                "serie",
                alt.Tooltip("atraso_medio_min:Q", format=".2f", title="Atraso (min)"),
                alt.Tooltip("capturas_fatia:Q", format=",", title="Capturas na fatia"),
            ],
        )
        .properties(height=320)
    )
    st.altair_chart(chart, width="stretch")
