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


def linhas_fatia(df: pd.DataFrame, nome_fatia: str) -> None:
    if _vazio(df):
        return
    longo = df.melt(
        id_vars=["hora", "ordem", "capturas_fatia"],
        value_vars=["fatia", "restante"],
        var_name="serie",
        value_name="atraso_medio_min",
    )
    longo["serie"] = longo["serie"].map(
        {
            "fatia": f"Fatia · {nome_fatia}",
            "restante": "Restante do cubo",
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
                scale=alt.Scale(range=["#e76f51", "#6c757d"]),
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


def barras_membros(df: pd.DataFrame, destaque: str, titulo: str) -> None:
    if _vazio(df):
        return
    chart = (
        alt.Chart(df, title=titulo)
        .mark_bar()
        .encode(
            x=alt.X("membro:N", title=None, axis=alt.Axis(labelAngle=-30)),
            y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
            color=alt.condition(
                alt.datum.membro == destaque,
                alt.value("#e76f51"),
                alt.value("#ced4da"),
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


def barras_regiao(df: pd.DataFrame, titulo: str) -> None:
    if _vazio(df):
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


def serie_nivel(df: pd.DataFrame, titulo: str) -> None:
    if _vazio(df):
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


def barras_horizontais(df: pd.DataFrame, titulo: str, cor_regiao: bool = False) -> None:
    if _vazio(df):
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
