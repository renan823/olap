"""Aba Clima: drill-across Pontualidade × Clima (Consulta 6).

Responde se o atraso médio por setor censitário e hora é maior nas horas com
chuva do que nas horas sem chuva, com a Sensibilidade Climática do Atraso (SCA).
"""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st
from services.queries.climate import (
    FiltroClima,
    periodo_disponivel,
    por_bairro,
    por_bairro_hora,
    por_hora,
    por_intensidade,
    regioes_disponiveis,
    resumo_clima,
)
from services.ui import pagina, sql
from utils.format import fmt_num

pagina("Clima")

NIVEL = "Setor censitário"
CORES = {"Sem chuva": "#457b9d", "Com chuva": "#e76f51"}
COR_NEGATIVA = "#2a9d8f"

cobertura = periodo_disponivel()
regioes = regioes_disponiveis()

periodo = st.date_input(
    "Período",
    value=cobertura,
    min_value=cobertura[0],
    max_value=cobertura[1],
)
c1, c2 = st.columns(2)
regioes_sel = c1.multiselect("Macrorregião", regioes, placeholder="Todas")
minimo = c2.slider(
    "Mín. capturas por condição",
    min_value=0,
    max_value=300,
    value=30,
    step=10,
    help="Evita comparar setores com poucas capturas em uma das condições.",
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

resumo = resumo_clima(filtro)
linha = resumo.dados.iloc[0]
capturas = int(linha["capturas"] or 0)

if capturas == 0:
    st.warning(
        "Não há capturas com clima correspondente no período e filtros selecionados."
    )
    sql(resumo)
    st.stop()

setores = por_bairro(filtro, minimo)
horas = por_hora(filtro)
matriz = por_bairro_hora(filtro)
intensidade = por_intensidade(filtro)

setores_df = setores.dados.rename(columns={"bairro": "setor"})
matriz_df = matriz.dados.rename(columns={"bairro": "setor"})

capturas_com = int(linha["capturas_com_chuva"] or 0)
capturas_sem = int(linha["capturas_sem_chuva"] or 0)
atraso_com = linha["atraso_com"]
atraso_sem = linha["atraso_sem"]
ambos = pd.notna(atraso_com) and pd.notna(atraso_sem)
sca_min = atraso_com - atraso_sem if ambos else float("nan")
sca_pct = 100.0 * (atraso_com / atraso_sem - 1) if ambos and atraso_sem else float("nan")
pct_com_chuva = 100.0 * capturas_com / capturas if capturas else 0.0


def _min(v) -> str:
    return "—" if pd.isna(v) else f"{float(v):.2f} min"


def _sinal(v, sufixo: str = "") -> str:
    return "—" if pd.isna(v) else f"{float(v):+.2f}{sufixo}"


def _pct(v) -> str:
    return "—" if pd.isna(v) else f"{float(v):+.1f}%"


# --------------------------------------------------------------------------
# Indicadores
# --------------------------------------------------------------------------
m1, m2, m3, m4 = st.columns(4)
m1.metric("Sem chuva", _min(atraso_sem))
m2.metric("Com chuva", _min(atraso_com))
m3.metric(
    "SCA (com − sem)",
    _sinal(sca_min, " min"),
    delta=None if pd.isna(sca_pct) else _pct(sca_pct),
    delta_color="inverse",
    help="Sensibilidade Climática do Atraso: quanto o atraso médio muda nas horas com chuva.",
)
m4.metric(
    "Capturas com chuva",
    fmt_num(capturas_com),
    delta=f"{pct_com_chuva:.1f}% de {fmt_num(capturas)}",
    delta_color="off",
)

if capturas_com == 0 or capturas_sem == 0:
    st.warning("Falta uma das condições (com ou sem chuva) no período. Amplie o intervalo.")
elif sca_min > 0:
    st.success("**Sim.** O atraso médio é maior nas horas com chuva.")
elif sca_min < 0:
    st.info("**Não.** O atraso médio é menor nas horas com chuva.")
else:
    st.info("Não houve diferença média entre horas com e sem chuva.")

if not setores_df.empty:
    n = len(setores_df)
    n_pos = int((setores_df["sca_min"] > 0).sum())
    st.caption(
        f"Em {n_pos} de {n} setores censitários com capturas suficientes, o atraso foi "
        f"maior com chuva · SCA mediana: {_sinal(setores_df['sca_min'].median(), ' min')}."
    )

st.caption(
    "Associação não implica causalidade. O clima é observado por macrorregião; cada "
    "setor censitário herda a leitura da sua macrorregião (mesmo dia e bucket de 15 min). "
    "“Com chuva” = chuva_mm ou precipitacao_mm > 0."
)


# --------------------------------------------------------------------------
# Gráficos
# --------------------------------------------------------------------------
def _escala_condicao() -> alt.Scale:
    return alt.Scale(domain=list(CORES), range=list(CORES.values()))


def _sca_setor(df: pd.DataFrame) -> None:
    if df.empty:
        st.warning("Nenhum setor censitário atende ao mínimo de capturas nas duas condições.")
        return
    top = df.head(20)
    ordem = top.sort_values("sca_min")["setor"].tolist()
    barras = (
        alt.Chart(top, title="SCA por setor censitário (min)")
        .mark_bar()
        .encode(
            y=alt.Y("setor:N", sort=ordem, title=None),
            x=alt.X("sca_min:Q", title="com chuva − sem chuva"),
            color=alt.condition(
                alt.datum.sca_min >= 0,
                alt.value(CORES["Com chuva"]),
                alt.value(COR_NEGATIVA),
            ),
            tooltip=[
                alt.Tooltip("setor:N", title="Setor censitário"),
                alt.Tooltip("atraso_sem:Q", format=".2f", title="Sem chuva (min)"),
                alt.Tooltip("atraso_com:Q", format=".2f", title="Com chuva (min)"),
                alt.Tooltip("sca_min:Q", format="+.2f", title="SCA (min)"),
                alt.Tooltip("sca_pct:Q", format="+.1f", title="SCA (%)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=max(320, 28 * len(top)))
    )
    regua = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#6c757d").encode(x="x:Q")
    st.altair_chart(barras + regua, width="stretch")


def _linha_hora(df: pd.DataFrame, titulo: str) -> None:
    if df.empty:
        st.warning("Não há horas com as duas condições para comparar.")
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
            color=alt.Color("condicao:N", scale=_escala_condicao(), title=None),
            tooltip=[
                alt.Tooltip("hora:O", title="Hora"),
                alt.Tooltip("condicao:N", title="Condição"),
                alt.Tooltip("atraso_medio:Q", format=".2f", title="Atraso (min)"),
            ],
        )
        .properties(height=320)
    )
    st.altair_chart(chart, width="stretch")


def _heatmap(df: pd.DataFrame, ordem: list[str]) -> None:
    if df.empty:
        st.info("Não há células com capturas suficientes nas duas condições.")
        return
    chart = (
        alt.Chart(df, title="SCA por setor censitário e hora (min)")
        .mark_rect()
        .encode(
            x=alt.X("hora:O", title="Hora", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("setor:N", sort=ordem, title=None),
            color=alt.Color(
                "sca_min:Q",
                scale=alt.Scale(scheme="redblue", reverse=True, domainMid=0),
                title="SCA (min)",
            ),
            tooltip=[
                alt.Tooltip("setor:N", title="Setor censitário"),
                alt.Tooltip("hora:O", title="Hora"),
                alt.Tooltip("atraso_sem:Q", format=".2f", title="Sem chuva (min)"),
                alt.Tooltip("atraso_com:Q", format=".2f", title="Com chuva (min)"),
                alt.Tooltip("sca_min:Q", format="+.2f", title="SCA (min)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=max(300, 26 * len(ordem)))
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
            color=alt.Color("faixa_chuva:N", scale=alt.Scale(scheme="blues"), legend=None),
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


_linha_hora(horas.dados, "Atraso médio por hora · com × sem chuva")
_sca_setor(setores_df)

if not setores_df.empty:
    ordem_mapa = (
        setores_df.sort_values("capturas", ascending=False)["setor"].head(20).tolist()
    )
    _heatmap(matriz_df[matriz_df["setor"].isin(ordem_mapa)], ordem_mapa)

_intensidade(intensidade.dados)

# --------------------------------------------------------------------------
# Detalhe e tabelas
# --------------------------------------------------------------------------
if not setores_df.empty:
    with st.expander("Detalhe por setor censitário"):
        setor_sel = st.selectbox("Setor censitário", setores_df["setor"].tolist())
        detalhe = por_hora(filtro, setor_sel)
        _linha_hora(detalhe.dados, f"Atraso médio por hora · {setor_sel}")
        sql(detalhe)

    with st.expander("Tabela por setor censitário"):
        st.dataframe(
            setores_df.rename(
                columns={
                    "setor": "Setor censitário",
                    "atraso_sem": "Sem chuva (min)",
                    "atraso_com": "Com chuva (min)",
                    "sca_min": "SCA (min)",
                    "sca_pct": "SCA (%)",
                    "capturas_sem": "Capturas sem chuva",
                    "capturas_com": "Capturas com chuva",
                    "capturas": "Capturas",
                }
            ),
            width="stretch",
            hide_index=True,
        )
        st.download_button(
            "Baixar CSV",
            data=setores_df.to_csv(index=False).encode("utf-8"),
            file_name="clima_por_setor_censitario.csv",
            mime="text/csv",
        )

sql(resumo)
sql(setores)