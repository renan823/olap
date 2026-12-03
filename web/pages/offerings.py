import altair as alt
import streamlit as st
from services.queries.operation import partidas_por_nivel
from services.ui import pagina, trilha

pagina("Oferta")

st.markdown(
    """
Partidas programadas com drill-down do período do dia até a hora.
Permite identificar faixas horárias com baixa frequência ou ausência de serviço.
"""
)

_TIPOS_DIA = ["Dia útil", "Fim de semana", "Feriado", "Todos"]

col_nivel, col_tipo = st.columns([2, 1])
with col_nivel:
    niveis = ["Período do dia", "Hora", "Intervalo de 15 min"]
    nivel = st.select_slider("Nível de detalhe", options=niveis, value="Período do dia")
with col_tipo:
    tipo_sel = st.selectbox("Tipo de dia", _TIPOS_DIA, index=0)

trilha(niveis, nivel)

tipo_dia = None if tipo_sel == "Todos" else tipo_sel
consulta = partidas_por_nivel(nivel, tipo_dia=tipo_dia)
df = consulta.dados

if df.empty:
    st.warning("Não há partidas programadas para o tipo de dia selecionado.")
    st.stop()

total = int(df["partidas_total"].sum())
dias = int(df["dias"].max())
rotulo_tipo = tipo_sel.lower()
st.caption(
    f"{total:,} partidas programadas em {dias} dia(s) ({rotulo_tipo}) · "
    f"{total / max(dias, 1):,.0f} partidas/dia em média.".replace(",", ".")
)

chart = (
    alt.Chart(df, title=f"Partidas programadas por {nivel.lower()} · {rotulo_tipo}")
    .mark_bar()
    .encode(
        x=alt.X(
            "membro:N",
            sort=alt.SortField("ordem"),
            title=None,
            axis=alt.Axis(labelAngle=0 if nivel == "Período do dia" else -45),
        ),
        y=alt.Y("partidas_por_dia:Q", title="Partidas / dia"),
        color=alt.Color(
            "partidas_por_dia:Q",
            scale=alt.Scale(scheme="blues"),
            legend=None,
        ),
        tooltip=[
            alt.Tooltip("membro:N", title=nivel),
            alt.Tooltip("partidas_por_dia:Q", format=".1f", title="Partidas/dia"),
            alt.Tooltip("partidas_total:Q", format=",", title="Total no período"),
            alt.Tooltip("dias:Q", format=",", title="Dias"),
        ],
    )
    .properties(height=360)
)
st.altair_chart(chart, width="stretch")
