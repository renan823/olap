"""Oferta de Serviço — Drill-down (C1): partidas programadas em dia útil por período e hora."""

import altair as alt
import streamlit as st
from services.queries.operation import partidas_por_nivel
from services.ui import pagina, trilha

pagina("Oferta — Drill-down (C1)")

st.markdown(
    """
Partidas programadas em **dias úteis**, com drill-down do período do dia até a hora.
Permite identificar faixas horárias com baixa frequência ou ausência de serviço.
"""
)

niveis = ["Período do dia", "Hora"]
nivel = st.select_slider("Nível de detalhe", options=niveis, value="Período do dia")
trilha(niveis, nivel)

consulta = partidas_por_nivel(nivel)
df = consulta.dados

if df.empty:
    st.warning("Não há partidas programadas em dias úteis.")
    st.stop()

total = int(df["partidas_total"].sum())
dias = int(df["dias_uteis"].max())
st.caption(
    f"{total:,} partidas programadas em {dias} dia(s) útil(is) · "
    f"{total / max(dias, 1):,.0f} partidas/dia em média.".replace(",", ".")
)

chart = (
    alt.Chart(df, title=f"Partidas programadas por {nivel.lower()} · dias úteis")
    .mark_bar()
    .encode(
        x=alt.X(
            "membro:N",
            sort=alt.SortField("ordem"),
            title=None,
            axis=alt.Axis(labelAngle=0 if nivel == "Período do dia" else -40),
        ),
        y=alt.Y("partidas_por_dia:Q", title="Partidas / dia útil"),
        color=alt.Color(
            "partidas_por_dia:Q",
            scale=alt.Scale(scheme="blues"),
            legend=None,
        ),
        tooltip=[
            alt.Tooltip("membro:N", title=nivel),
            alt.Tooltip("partidas_por_dia:Q", format=".1f", title="Partidas/dia"),
            alt.Tooltip("partidas_total:Q", format=",", title="Total no período"),
            alt.Tooltip("dias_uteis:Q", format=",", title="Dias úteis"),
        ],
    )
    .properties(height=360)
)
st.altair_chart(chart, width="stretch")

with st.expander("SQL desta vista"):
    st.code(consulta.sql, language="sql")
