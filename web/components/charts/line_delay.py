import altair as alt
import pandas as pd
import streamlit as st
from utils.ui import empty_data

MEDIDA_EIXO: dict[str, str] = {
    "atraso_medio_min": "Atraso médio (min)",
    "ico": "ICO (%)",
    "trpp": "TRPP (%)",
}


def serie_nivel(
    df: pd.DataFrame,
    titulo: str,
    coluna: str = "atraso_medio_min",
    titulo_y: str | None = None,
) -> None:
    if empty_data(df):
        return
    label_y = titulo_y or MEDIDA_EIXO.get(coluna, coluna)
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
        y=alt.Y(f"{coluna}:Q", title=label_y),
        tooltip=[
            "membro",
            alt.Tooltip(f"{coluna}:Q", format=".2f", title=label_y),
            alt.Tooltip("capturas:Q", format=",", title="Capturas"),
        ],
    )

    if not muitos and "nome_regiao" not in df.columns:
        eixos["color"] = alt.Color(
            f"{coluna}:Q", scale=alt.Scale(scheme="orangered"), legend=None
        )

    chart = marca.encode(**eixos).properties(height=320)
    st.altair_chart(chart, width="stretch")
