"""Aba Clima: drill-across Pontualidade × Clima (Consulta 6).

Responde se o atraso médio por bairro e hora é maior nas horas com chuva do
que nas horas sem chuva, com a Sensibilidade Climática do Atraso (SCA).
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

pagina("Clima e pontualidade")

st.markdown(
    "**Consulta 6 (drill-across):** o atraso médio por bairro e hora é maior "
    "nas horas com chuva do que nas horas sem chuva?"
)
st.caption(
    "Cada captura de posição herda a leitura climática da macrorregião do seu "
    "setor censitário, no mesmo dia e bucket de 15 minutos. O atraso médio é "
    "ponderado pelas capturas. Consideramos “com chuva” quando chuva_mm ou "
    "precipitacao_mm é maior que zero."
)

cobertura = periodo_disponivel()

with st.container(border=True):
    c_periodo, c_nivel, c_regiao, c_minimo = st.columns([1.4, 1.1, 1.2, 1])
    periodo = c_periodo.date_input(
        "Período",
        value=cobertura,
        min_value=cobertura[0],
        max_value=cobertura[1],
    )
    nivel = c_nivel.selectbox(
        "Nível geográfico",
        ["Distrito", "Setor censitário"],
        help="O distrito funciona como a visão de bairro; o setor permite o drill-down.",
    )
    regioes_sel = c_regiao.multiselect(
        "Macrorregião", regioes_disponiveis(), placeholder="Todas"
    )
    minimo = c_minimo.slider(
        "Mín. capturas por condição",
        min_value=0,
        max_value=300,
        value=30,
        step=10,
        help="Evita comparar bairros com poucas capturas em uma das condições.",
    )

if not isinstance(periodo, tuple) or len(periodo) != 2:
    st.info("Escolha o início e o fim do período.")
    st.stop()

filtro = FiltroClima(
    inicio=periodo[0],
    fim=periodo[1],
    regioes=tuple(regioes_sel),
    nivel=nivel,
)

# --------------------------------------------------------------------------
# Resposta e indicadores gerais
# --------------------------------------------------------------------------
bairros = por_bairro(filtro, minimo)
horas = por_hora(filtro)
matriz = por_bairro_hora(filtro)
intensidade = por_intensidade(filtro)

resumo = resumo_clima(filtro)
linha = resumo.dados.iloc[0]

capturas = int(linha["capturas"] or 0)
capturas_com = int(linha["capturas_com_chuva"] or 0)
capturas_sem = int(linha["capturas_sem_chuva"] or 0)
atraso_com = linha["atraso_com"]
atraso_sem = linha["atraso_sem"]
sca_min = atraso_com - atraso_sem if pd.notna(atraso_com) and pd.notna(atraso_sem) else float("nan")
sca_pct = (
    100.0 * (atraso_com / atraso_sem - 1)
    if pd.notna(atraso_com) and pd.notna(atraso_sem) and atraso_sem
    else float("nan")
)
pct_com_chuva = 100.0 * capturas_com / capturas if capturas else 0.0


def _min(valor) -> str:
    return "—" if pd.isna(valor) else f"{float(valor):.2f} min"


def _sinal(valor: float, sufixo: str = "") -> str:
    return "—" if pd.isna(valor) else f"{float(valor):+.2f}{sufixo}"


def _pct(valor: float) -> str:
    return "—" if pd.isna(valor) else f"{float(valor):+.1f}%"


if capturas == 0:
    st.warning(
        "Não há capturas com clima correspondente no período, nível e filtros "
        "selecionados."
    )
    sql(resumo)
    st.stop()

st.subheader("Resposta")
if capturas_com == 0:
    st.warning(
        "Não há capturas em horas com chuva no período selecionado. "
        "Escolha um intervalo maior para comparar."
    )
elif capturas_sem == 0:
    st.warning(
        "Não há capturas em horas sem chuva no período selecionado. "
        "Escolha um intervalo maior para comparar."
    )
elif pd.notna(sca_min) and sca_min > 0:
    st.success(
        f"**Sim.** Nas horas com chuva o atraso médio foi **{_min(atraso_com)}**, "
        f"contra **{_min(atraso_sem)}** nas horas sem chuva — uma "
        f"**Sensibilidade Climática do Atraso (SCA) de {_sinal(sca_min)} min "
        f"({_pct(sca_pct)})**."
    )
elif pd.notna(sca_min) and sca_min < 0:
    st.info(
        f"**Não.** Nas horas com chuva o atraso médio foi **{_min(atraso_com)}**, "
        f"contra **{_min(atraso_sem)}** nas horas sem chuva — uma diferença de "
        f"**{_sinal(sca_min)} min ({_pct(sca_pct)})**."
    )
else:
    st.info("Não houve diferença média entre horas com e sem chuva no período.")

if not bairros.dados.empty:
    n_bairros = len(bairros.dados)
    n_positivos = int((bairros.dados["sca_min"] > 0).sum())
    mediana = float(bairros.dados["sca_min"].median())
    rotulo = "distritos" if nivel == "Distrito" else "setores"
    if n_positivos == n_bairros:
        st.markdown(
            f"Em **todos os {n_bairros} {rotulo}** com capturas suficientes, "
            f"o atraso médio foi maior nas horas com chuva. "
            f"SCA mediana entre {rotulo}: **{_sinal(mediana, ' min')}**."
        )
    else:
        st.markdown(
            f"Em **{n_positivos} de {n_bairros} {rotulo}** com capturas "
            f"suficientes, o atraso médio foi maior nas horas com chuva. "
            f"SCA mediana entre {rotulo}: **{_sinal(mediana, ' min')}**."
        )

m1, m2, m3, m4 = st.columns(4)
m1.metric("Sem chuva", _min(atraso_sem), help="Média ponderada pelas capturas.")
m2.metric("Com chuva", _min(atraso_com), help="Média ponderada pelas capturas.")
m3.metric(
    "SCA (com − sem)",
    _sinal(sca_min, " min"),
    delta=None if pd.isna(sca_pct) else f"{_pct(sca_pct)}",
    delta_color="inverse",
    help="Sensibilidade Climática do Atraso: quanto o atraso médio muda nas horas com chuva.",
)
m4.metric(
    "Capturas com chuva",
    fmt_num(capturas_com),
    delta=f"{pct_com_chuva:.1f}% de {fmt_num(capturas)}",
    delta_color="off",
)

st.caption(
    "Associação não implica causalidade. O clima é observado por macrorregião, "
    "não por bairro; cada setor herda a leitura da sua macrorregião. "
    f"{'Distritos' if nivel == 'Distrito' else 'Setores'}: "
    f"{int(linha['bairros'])} · horas com chuva: "
    f"{int(linha['horas_com_chuva'] or 0)}."
)

if not matriz.dados.empty:
    n_celulas = len(matriz.dados)
    n_celulas_pos = int((matriz.dados["sca_min"] > 0).sum())
    mediana_celula = float(matriz.dados["sca_min"].median())
    st.caption(
        "No grão **bairro × hora** (células com pelo menos 5 capturas em cada "
        f"condição), a SCA mediana é **{_sinal(mediana_celula, ' min')}** e é "
        f"positiva em **{n_celulas_pos} de {n_celulas}** células."
    )

sql(resumo)

# --------------------------------------------------------------------------
# Gráficos
# --------------------------------------------------------------------------
CORES_CLIMA = {"Sem chuva": "#457b9d", "Com chuva": "#e76f51"}


def _barras_bairro(df: pd.DataFrame) -> None:
    if df.empty:
        st.warning("Nenhum bairro atende ao mínimo de capturas nas duas condições.")
        return
    top = df.head(15).copy()
    longo = top.melt(
        id_vars=["bairro", "sca_min"],
        value_vars=["atraso_sem", "atraso_com"],
        var_name="serie",
        value_name="atraso_medio",
    )
    longo["condicao"] = longo["serie"].map(
        {"atraso_sem": "Sem chuva", "atraso_com": "Com chuva"}
    )
    ordem = top.sort_values("sca_min")["bairro"].tolist()
    chart = (
        alt.Chart(longo, title="Atraso médio por bairro: com × sem chuva")
        .mark_bar()
        .encode(
            y=alt.Y("bairro:N", sort=ordem, title=None),
            x=alt.X("atraso_medio:Q", title="Atraso médio (min)"),
            yOffset=alt.YOffset("condicao:N", sort=["Sem chuva", "Com chuva"]),
            color=alt.Color(
                "condicao:N",
                scale=alt.Scale(
                    domain=["Sem chuva", "Com chuva"],
                    range=[CORES_CLIMA["Sem chuva"], CORES_CLIMA["Com chuva"]],
                ),
                title=None,
            ),
            tooltip=[
                alt.Tooltip("bairro:N", title="Bairro"),
                alt.Tooltip("condicao:N", title="Condição"),
                alt.Tooltip("atraso_medio:Q", format=".2f", title="Atraso (min)"),
                alt.Tooltip("sca_min:Q", format="+.2f", title="SCA (min)"),
            ],
        )
        .properties(height=max(320, 32 * len(top)))
    )
    st.altair_chart(chart, width="stretch")


def _sca_bairro(df: pd.DataFrame) -> None:
    if df.empty:
        return
    top = df.head(20).copy()
    ordem = top.sort_values("sca_min")["bairro"].tolist()
    barras = (
        alt.Chart(top, title="Sensibilidade Climática do Atraso por bairro")
        .mark_bar()
        .encode(
            y=alt.Y("bairro:N", sort=ordem, title=None),
            x=alt.X("sca_min:Q", title="SCA (min) · com chuva − sem chuva"),
            color=alt.condition(
                alt.datum.sca_min >= 0,
                alt.value(CORES_CLIMA["Com chuva"]),
                alt.value("#2a9d8f"),
            ),
            tooltip=[
                alt.Tooltip("bairro:N", title="Bairro"),
                alt.Tooltip("atraso_sem:Q", format=".2f", title="Sem chuva (min)"),
                alt.Tooltip("atraso_com:Q", format=".2f", title="Com chuva (min)"),
                alt.Tooltip("sca_min:Q", format="+.2f", title="SCA (min)"),
                alt.Tooltip("sca_pct:Q", format="+.1f", title="SCA (%)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=max(320, 30 * len(top)))
    )
    regua = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#6c757d").encode(x="x:Q")
    st.altair_chart(barras + regua, width="stretch")


def _dispersao_bairro(df: pd.DataFrame) -> None:
    if df.empty:
        return
    limite = float(max(df["atraso_sem"].max(), df["atraso_com"].max())) * 1.05
    pontos = (
        alt.Chart(df, title="Com chuva × sem chuva por bairro")
        .mark_circle(opacity=0.75)
        .encode(
            x=alt.X("atraso_sem:Q", title="Sem chuva (min)"),
            y=alt.Y("atraso_com:Q", title="Com chuva (min)"),
            size=alt.Size(
                "capturas:Q",
                scale=alt.Scale(range=[40, 420]),
                title="Capturas",
            ),
            color=alt.Color(
                "sca_min:Q",
                scale=alt.Scale(scheme="redblue", reverse=True, domainMid=0),
                title="SCA (min)",
            ),
            tooltip=[
                alt.Tooltip("bairro:N", title="Bairro"),
                alt.Tooltip("atraso_sem:Q", format=".2f", title="Sem chuva (min)"),
                alt.Tooltip("atraso_com:Q", format=".2f", title="Com chuva (min)"),
                alt.Tooltip("sca_min:Q", format="+.2f", title="SCA (min)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=360)
    )
    diagonal = (
        alt.Chart(pd.DataFrame({"x": [0, limite], "y": [0, limite]}))
        .mark_line(strokeDash=[5, 4], color="#6c757d")
        .encode(x="x:Q", y="y:Q")
    )
    st.altair_chart(pontos + diagonal, width="stretch")
    st.caption(
        "Pontos acima da diagonal indicam atraso maior nas horas com chuva. "
        "Atraso negativo significa veículo adiantado em relação ao horário programado."
    )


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
            x=alt.X(
                "hora:O",
                title="Hora",
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y("atraso_medio:Q", title="Atraso médio (min)"),
            color=alt.Color(
                "condicao:N",
                scale=alt.Scale(
                    domain=["Sem chuva", "Com chuva"],
                    range=[CORES_CLIMA["Sem chuva"], CORES_CLIMA["Com chuva"]],
                ),
                title=None,
            ),
            tooltip=[
                alt.Tooltip("hora:O", title="Hora"),
                alt.Tooltip("condicao:N", title="Condição"),
                alt.Tooltip("atraso_medio:Q", format=".2f", title="Atraso (min)"),
            ],
        )
        .properties(height=340)
    )
    st.altair_chart(chart, width="stretch")


def _sca_hora(df: pd.DataFrame) -> None:
    if df.empty:
        return
    chart = (
        alt.Chart(df, title="SCA por hora do dia")
        .mark_bar()
        .encode(
            x=alt.X("hora:O", title="Hora", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("sca_min:Q", title="SCA (min)"),
            color=alt.condition(
                alt.datum.sca_min >= 0,
                alt.value(CORES_CLIMA["Com chuva"]),
                alt.value("#2a9d8f"),
            ),
            tooltip=[
                alt.Tooltip("hora:O", title="Hora"),
                alt.Tooltip("atraso_sem:Q", format=".2f", title="Sem chuva (min)"),
                alt.Tooltip("atraso_com:Q", format=".2f", title="Com chuva (min)"),
                alt.Tooltip("sca_min:Q", format="+.2f", title="SCA (min)"),
                alt.Tooltip("capturas_com:Q", format=",", title="Capturas com chuva"),
            ],
        )
        .properties(height=300)
    )
    st.altair_chart(chart, width="stretch")


def _heatmap_bairro_hora(df: pd.DataFrame, ordem_bairros: list[str]) -> None:
    if df.empty:
        st.info("Não há células com capturas suficientes nas duas condições.")
        return
    chart = (
        alt.Chart(df, title="SCA por bairro e hora (min)")
        .mark_rect()
        .encode(
            x=alt.X("hora:O", title="Hora", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("bairro:N", sort=ordem_bairros, title=None),
            color=alt.Color(
                "sca_min:Q",
                scale=alt.Scale(scheme="redblue", reverse=True, domainMid=0),
                title="SCA (min)",
            ),
            tooltip=[
                alt.Tooltip("bairro:N", title="Bairro"),
                alt.Tooltip("hora:O", title="Hora"),
                alt.Tooltip("atraso_sem:Q", format=".2f", title="Sem chuva (min)"),
                alt.Tooltip("atraso_com:Q", format=".2f", title="Com chuva (min)"),
                alt.Tooltip("sca_min:Q", format="+.2f", title="SCA (min)"),
                alt.Tooltip("capturas:Q", format=",", title="Capturas"),
            ],
        )
        .properties(height=max(300, 26 * len(ordem_bairros)))
    )
    st.altair_chart(chart, width="stretch")


def _barras_intensidade(df: pd.DataFrame) -> None:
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
        .properties(height=320)
    )
    st.altair_chart(chart, width="stretch")


def _tabela_bairros(df: pd.DataFrame) -> None:
    if df.empty:
        return
    tabela = df.rename(
        columns={
            "bairro": "Bairro",
            "atraso_sem": "Sem chuva (min)",
            "atraso_com": "Com chuva (min)",
            "sca_min": "SCA (min)",
            "sca_pct": "SCA (%)",
            "capturas_sem": "Capturas sem chuva",
            "capturas_com": "Capturas com chuva",
            "capturas": "Capturas",
        }
    )
    st.dataframe(
        tabela,
        width="stretch",
        hide_index=True,
        column_config={
            "Sem chuva (min)": st.column_config.NumberColumn(format="%.2f"),
            "Com chuva (min)": st.column_config.NumberColumn(format="%.2f"),
            "SCA (min)": st.column_config.NumberColumn(format="%+.2f"),
            "SCA (%)": st.column_config.NumberColumn(format="%+.1f"),
            "Capturas": st.column_config.NumberColumn(format="%d"),
            "Capturas sem chuva": st.column_config.NumberColumn(format="%d"),
            "Capturas com chuva": st.column_config.NumberColumn(format="%d"),
        },
    )
    st.download_button(
        "Baixar CSV",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name="clima_por_bairro.csv",
        mime="text/csv",
    )


# --------------------------------------------------------------------------
# Abas
# --------------------------------------------------------------------------
aba_bairros, aba_horas, aba_calor, aba_intensidade, aba_detalhe = st.tabs(
    ["Bairros", "Horas", "Mapa de calor", "Intensidade da chuva", "Detalhe por bairro"]
)

with aba_bairros:
    st.caption(
        "Bairros ordenados pela SCA. Apenas bairros com o mínimo de capturas "
        "nas duas condições entram na comparação."
    )
    col_a, col_b = st.columns(2)
    with col_a:
        _barras_bairro(bairros.dados)
    with col_b:
        _sca_bairro(bairros.dados)

    _dispersao_bairro(bairros.dados)

    with st.expander("Tabela completa por bairro"):
        _tabela_bairros(bairros.dados)
    sql(bairros)

with aba_horas:
    _linha_hora(horas.dados, "Atraso médio por hora: com × sem chuva")
    _sca_hora(horas.dados)
    with st.expander("Tabela por hora"):
        st.dataframe(horas.dados, width="stretch", hide_index=True)
    sql(horas)

with aba_calor:
    st.caption(
        "Células com pelo menos 5 capturas em cada condição. "
        "Vermelho indica atraso maior com chuva; azul, atraso menor."
    )
    if bairros.dados.empty:
        st.info("Ajuste o mínimo de capturas para ver o mapa de calor.")
    else:
        ordem = (
            bairros.dados.sort_values("capturas", ascending=False)["bairro"]
            .head(20)
            .tolist()
        )
        recorte = matriz.dados[matriz.dados["bairro"].isin(ordem)]
        _heatmap_bairro_hora(recorte, ordem)
    sql(matriz)

with aba_intensidade:
    st.caption(
        "A comparação principal é binária (com × sem chuva). Esta visão mostra "
        "se o atraso cresce com a intensidade da precipitação."
    )
    _barras_intensidade(intensidade.dados)
    with st.expander("Tabela por faixa de chuva"):
        st.dataframe(intensidade.dados, width="stretch", hide_index=True)
    sql(intensidade)

with aba_detalhe:
    if bairros.dados.empty:
        st.info("Não há bairros com capturas suficientes para o drill-down.")
    else:
        opcoes = bairros.dados["bairro"].tolist()
        bairro_sel = st.selectbox("Bairro", opcoes)
        detalhe = por_hora(filtro, bairro_sel)
        _linha_hora(
            detalhe.dados,
            f"Atraso médio por hora · {bairro_sel}",
        )
        with st.expander("Tabela do bairro selecionado"):
            st.dataframe(
                detalhe.dados, width="stretch", hide_index=True
            )
        sql(detalhe)
