"""Aba Clima: Pontualidade × Clima (SCA por setor censitário e hora)."""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st
from components.census_map import CensusMapComponent
from services.queries.climate import (
    FiltroClima,
    periodo_disponivel,
    por_hora,
    por_intensidade,
    regioes_disponiveis,
    resumo_clima,
    sensibilidade_por_setor,
)
from services.ui import pagina
from utils.format import fmt_num

pagina("Clima")

st.markdown(
    """
### SCA - Sensibilidade Climática do Atraso

A **Sensibilidade Climática do Atraso** mede o quanto os ônibus chegam mais tarde
quando está chovendo. É calculada como a diferença entre o atraso médio registrado em
janelas de 15 minutos **com chuva** e **sem chuva**:

> **SCA = atraso médio com chuva − atraso médio sem chuva**

Um SCA positivo indica que a chuva está associada a mais atraso; negativo, a menos.
O indicador não estabelece causalidade — reflete uma associação estatística observada
nos dados coletados.
"""
)

NIVEL = "Setor censitário"
CORES = {"Sem chuva": "#457b9d", "Com chuva": "#e76f51"}
COR_NEGATIVA = "#2a9d8f"

cobertura = periodo_disponivel()

periodo = st.date_input(
    "Período",
    value=cobertura,
    min_value=cobertura[0],
    max_value=cobertura[1],
)
regioes_sel = st.multiselect(
    "Macrorregião", regioes_disponiveis(), placeholder="Todas"
)

if not isinstance(periodo, tuple) or len(periodo) != 2:
    st.info("Escolha o início e o fim do período.")
    st.stop()

filtro = FiltroClima(
    inicio=periodo[0],
    fim=periodo[1],
    regioes=tuple(regioes_sel),
    nivel=NIVEL,
)

linha = resumo_clima(filtro).dados.iloc[0]
capturas = int(linha["capturas"] or 0)

if capturas == 0:
    st.warning("Não há capturas com clima correspondente nos filtros selecionados.")
    st.stop()

horas_df = por_hora(filtro).dados
intensidade_df = por_intensidade(filtro).dados
sensibilidade_df = sensibilidade_por_setor(filtro).dados

capturas_com = int(linha["capturas_com_chuva"] or 0)
atraso_com = linha["atraso_com"]
atraso_sem = linha["atraso_sem"]
ambos = pd.notna(atraso_com) and pd.notna(atraso_sem)
sca_min = atraso_com - atraso_sem if ambos else float("nan")
sca_pct = (
    100.0 * (atraso_com / atraso_sem - 1) if ambos and atraso_sem else float("nan")
)
pct_com_chuva = 100.0 * capturas_com / capturas if capturas else 0.0


def _min(v) -> str:
    return "—" if pd.isna(v) else f"{float(v):.2f} min"


def _sinal(v, sufixo: str = "") -> str:
    return "—" if pd.isna(v) else f"{float(v):+.2f}{sufixo}"


# --------------------------------------------------------------------------
# Indicadores
# --------------------------------------------------------------------------
m1, m2, m3, m4 = st.columns(4)
m1.metric("Sem chuva", _min(atraso_sem))
m2.metric("Com chuva", _min(atraso_com))
m3.metric(
    "SCA (com − sem)",
    _sinal(sca_min, " min"),
    delta=None if pd.isna(sca_pct) else f"{sca_pct:+.1f}%",
    delta_color="inverse",
)
m4.metric(
    "Capturas com chuva",
    fmt_num(capturas_com),
    delta=f"{pct_com_chuva:.1f}% de {fmt_num(capturas)}",
    delta_color="off",
)


# --------------------------------------------------------------------------
# Gráficos
# --------------------------------------------------------------------------
def _linha_hora(df: pd.DataFrame, titulo: str) -> None:
    if df.empty:
        return
    longo = df.melt(
        id_vars=["hora"],
        value_vars=["atraso_sem", "atraso_com"],
        var_name="serie",
        value_name="atraso_medio",
    )
    longo["condicao"] = longo["serie"].map(
        {"atraso_sem": "Sem chuva", "atraso_com": "Com chuva"}
    )
    chart = (
        alt.Chart(longo, title=titulo)
        .mark_line(point=True)
        .encode(
            x=alt.X("hora:O", title="Hora", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("atraso_medio:Q", title="Atraso médio (min)"),
            color=alt.Color(
                "condicao:N",
                scale=alt.Scale(domain=list(CORES), range=list(CORES.values())),
                title=None,
            ),
            tooltip=[
                alt.Tooltip("hora:O", title="Hora"),
                alt.Tooltip("condicao:N", title="Condição"),
                alt.Tooltip("atraso_medio:Q", format=".2f", title="Atraso (min)"),
            ],
        )
        .properties(height=320)
    )
    st.altair_chart(chart, width="stretch")





def _intensidade(df: pd.DataFrame) -> None:
    if df.empty:
        return
    chart = (
        alt.Chart(df, title="Atraso médio por intensidade de chuva")
        .mark_bar()
        .encode(
            x=alt.X("faixa_chuva:N", title=None, axis=alt.Axis(labelAngle=-20)),
            y=alt.Y("atraso_medio_min:Q", title="Atraso médio (min)"),
            color=alt.Color(
                "faixa_chuva:N", scale=alt.Scale(scheme="blues"), legend=None
            ),
            tooltip=[
                alt.Tooltip("faixa_chuva:N", title="Faixa"),
                alt.Tooltip("atraso_medio_min:Q", format=".2f", title="Atraso (min)"),
                alt.Tooltip("chuva_media_mm:Q", format=".2f", title="Chuva média (mm)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=300)
    )
    st.altair_chart(chart, width="stretch")


_linha_hora(horas_df, "Atraso médio por hora · com × sem chuva")

# --------------------------------------------------------------------------
# Mapa de calor geográfico: SCA por setor censitário
# --------------------------------------------------------------------------
st.subheader("Setores mais sensíveis ao clima")
st.caption(
    "SCA por setor censitário: quanto o atraso médio aumenta nas horas com "
    "chuva. Quanto mais escuro, maior o impacto."
)

if sensibilidade_df.empty:
    st.info("Não há setores com capturas suficientes nos filtros atuais.")
else:
    regioes_mapa = list(
        dict.fromkeys(
            sensibilidade_df.sort_values("sca_min", ascending=False)["regiao"]
        )
    )
    regiao_mapa = st.selectbox(
        "Macrorregião do mapa",
        ["Todas"] + regioes_mapa,
        key="clima_mapa_regiao",
    )
    dados_mapa = (
        sensibilidade_df
        if regiao_mapa == "Todas"
        else sensibilidade_df[sensibilidade_df["regiao"] == regiao_mapa]
    )
    CensusMapComponent.render_heatmap(
        regiao=regiao_mapa,
        df_valores=dados_mapa[["cd_setor", "sca_min"]],
        coluna_cd="cd_setor",
        coluna_valor="sca_min",
        label_cor="SCA (min)",
        key=f"clima_mapa_{regiao_mapa}",
        hover_z="SCA: %{z:+.2f} min",
        fit_bounds=True,
    )
    st.caption(
        "Setores sem capturas suficientes nas duas condições aparecem claros."
    )

_intensidade(intensidade_df)

