import altair as alt
import pandas as pd
import streamlit as st
from services.queries.cube import CORES_REGIAO, ORDEM_REGIAO, Consulta

alt.data_transformers.disable_max_rows()

ORDEM_SEMANA = [
    "Domingo",
    "Segunda-feira",
    "Terça-feira",
    "Quarta-feira",
    "Quinta-feira",
    "Sexta-feira",
    "Sábado",
]


def pagina(titulo: str) -> None:
    st.set_page_config(page_title=f"{titulo} · OLAP São Carlos", layout="wide")
    st.title(titulo)


def sql(consulta: Consulta) -> None:
    with st.expander("SQL desta vista"):
        st.code(consulta.sql, language="sql")
        if consulta.params:
            st.caption("Parâmetros: " + ", ".join(str(p) for p in consulta.params))


def trilha(niveis: list[str], atual: str) -> None:
    partes = [f"**{n}**" if n == atual else n for n in niveis]
    st.markdown(" → ".join(partes))


def _vazio(df: pd.DataFrame) -> bool:
    if df.empty:
        st.warning("Não há capturas para esta vista.")
        return True
    return False


def heatmap(df: pd.DataFrame, titulo: str) -> None:
    if _vazio(df):
        return
    chart = (
        alt.Chart(df, title=titulo)
        .mark_rect()
        .encode(
            x=alt.X("hora:O", title="Hora"),
            y=alt.Y("dia_semana_nome:N", sort=ORDEM_SEMANA, title=None),
            color=alt.Color(
                "atraso_medio_min:Q",
                scale=alt.Scale(scheme="redblue", reverse=True),
                title="min",
            ),
            tooltip=[
                "dia_semana_nome",
                "hora",
                alt.Tooltip("atraso_medio_min:Q", format=".2f", title="Atraso (min)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=280)
    )
    st.altair_chart(chart, width="stretch")


def heatmap_pivot(df: pd.DataFrame, linha: str, coluna: str, medida: str) -> None:
    if _vazio(df):
        return
    if medida.startswith("Atraso"):
        escala = alt.Scale(scheme="redblue", reverse=True)
        formato = ".2f"
    elif medida.startswith("%"):
        escala = alt.Scale(scheme="teals")
        formato = ".1f"
    else:
        escala = alt.Scale(scheme="blues")
        formato = ","
    chart = (
        alt.Chart(df, title=f"{medida} · {linha} × {coluna}")
        .mark_rect()
        .encode(
            x=alt.X(
                "coluna:N",
                sort=alt.SortField("coluna_ordem"),
                title=coluna,
                axis=alt.Axis(labelAngle=-40),
            ),
            y=alt.Y("linha:N", sort=alt.SortField("linha_ordem"), title=linha),
            color=alt.Color("medida:Q", scale=escala, title=medida),
            tooltip=[
                alt.Tooltip("linha:N", title=linha),
                alt.Tooltip("coluna:N", title=coluna),
                alt.Tooltip("medida:Q", format=formato, title=medida),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=360)
    )
    st.altair_chart(chart, width="stretch")


def barras_faixa(df: pd.DataFrame, titulo: str) -> None:
    if _vazio(df):
        return
    chart = (
        alt.Chart(df, title=titulo)
        .mark_bar()
        .encode(
            y=alt.Y("faixa_chuva:N", sort="ascending", title=None),
            x=alt.X("atraso_medio_min:Q", title="Atraso médio (min)"),
            color=alt.Color(
                "faixa_chuva:N", scale=alt.Scale(scheme="blues"), legend=None
            ),
            tooltip=[
                "faixa_chuva",
                alt.Tooltip("atraso_medio_min:Q", format=".2f", title="Atraso (min)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=280)
    )
    st.altair_chart(chart, width="stretch")
