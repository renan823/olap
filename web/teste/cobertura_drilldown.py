"""Cobertura de Frota — Roll-up / Drill-down (C2): IAT por município, região e distrito."""

import altair as alt
import streamlit as st
from services.queries.coverage import IAT_NIVEIS, iat_rollup
from services.ui import pagina, trilha

pagina("Cobertura — IAT (C2)")

st.markdown(
    """
Os **Indicadores de Atendimento Territorial (IAT)** avaliam a distribuição da oferta de
transporte entre as diferentes regiões da cidade, em três dimensões:

- **Paradas** — pontos de embarque e desembarque disponíveis na área
- **Linhas** — diversidade de rotas que atendem a área
- **Partidas** — intensidade da oferta em dias úteis

Use o controle abaixo para subir do nível município até distrito (roll-up → drill-down).
"""
)

niveis = list(IAT_NIVEIS)
nivel = st.select_slider("Nível geográfico", options=niveis, value="Região")
trilha(niveis, nivel)

consulta = iat_rollup(nivel)
df = consulta.dados

if df.empty:
    st.warning("Não há dados de cobertura para este nível.")
    st.stop()

st.caption(f"{len(df)} unidades neste nível.")

col_a, col_b = st.columns(2, border=True)

with col_a:
    chart_paradas = (
        alt.Chart(df, title="Paradas e linhas por área")
        .transform_fold(["qtd_paradas", "qtd_linhas"], as_=["metrica", "valor"])
        .mark_bar()
        .encode(
            x=alt.X("valor:Q", title=None),
            y=alt.Y("membro:N", sort=alt.SortField("ordem"), title=None),
            color=alt.Color(
                "metrica:N",
                scale=alt.Scale(
                    domain=["qtd_paradas", "qtd_linhas"],
                    range=["#457b9d", "#2a9d8f"],
                ),
                legend=alt.Legend(title=None, labelExpr=(
                    "datum.label === 'qtd_paradas' ? 'Paradas' : 'Linhas'"
                )),
            ),
            tooltip=[
                alt.Tooltip("membro:N", title=nivel),
                alt.Tooltip("qtd_paradas:Q", format=",", title="Paradas"),
                alt.Tooltip("qtd_linhas:Q", format=",", title="Linhas"),
            ],
        )
        .properties(height=max(200, len(df) * 28))
    )
    st.altair_chart(chart_paradas, width="stretch")

with col_b:
    chart_partidas = (
        alt.Chart(df, title="Partidas em dia útil por área")
        .mark_bar()
        .encode(
            x=alt.X("qtd_partidas:Q", title="Partidas/dia útil"),
            y=alt.Y("membro:N", sort=alt.SortField("ordem"), title=None),
            color=alt.Color(
                "qtd_partidas:Q",
                scale=alt.Scale(scheme="blues"),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("membro:N", title=nivel),
                alt.Tooltip("qtd_partidas:Q", format=",", title="Partidas"),
            ],
        )
        .properties(height=max(200, len(df) * 28))
    )
    st.altair_chart(chart_partidas, width="stretch")

st.dataframe(
    df.rename(columns={
        "membro": nivel,
        "qtd_paradas": "Paradas",
        "qtd_linhas": "Linhas",
        "qtd_partidas": "Partidas (dia útil)",
    }).drop(columns=["ordem"], errors="ignore"),
    use_container_width=True,
    hide_index=True,
)

with st.expander("SQL desta vista"):
    st.code(consulta.sql, language="sql")
