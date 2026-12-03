import altair as alt
import streamlit as st
from services.queries.coverage import IAT_HIERARQUIAS, IAT_TIPOS_DIA, iat_rollup
from services.ui import pagina, trilha

pagina("Cobertura — IAT")

st.write(
    "Compare as paradas, as linhas distintas e as partidas programadas das linhas "
    "que atendem cada área."
)

with st.expander("Resultados de referência do relatório (C2)"):
    st.write(
        "São Carlos tinha 1.133 paradas e 36 linhas, com atendimento em 364 dos "
        "476 setores censitários. O Centro obteve índice consolidado de 1,00. "
        "O Sul registrou 0,48, com 124 paradas, 17 linhas e 686 partidas diárias "
        "no recorte de dias úteis. Entre os distritos, o relatório destacou "
        "Santa Eudóxia (0,13) e Água Vermelha (0,26)."
    )

col_caminho, col_nivel, col_dias = st.columns(3)
caminho = col_caminho.selectbox("Hierarquia geográfica", options=IAT_HIERARQUIAS)
niveis = list(IAT_HIERARQUIAS[caminho])
nivel = col_nivel.select_slider(
    "Nível geográfico", options=niveis, value=niveis[2], key=f"iat_nivel_{caminho}"
)
tipo_dia = col_dias.selectbox("Dias da programação", options=IAT_TIPOS_DIA)
trilha(niveis, nivel)

nivel_pai = None
membro_pai = None
if nivel == "Setor censitário":
    nivel_pai = niveis[2]
    areas = iat_rollup(nivel_pai, tipo_dia).dados["membro"]
    if areas.empty:
        st.warning("Não há áreas com setores censitários.")
        st.stop()
    membro_pai = st.selectbox(nivel_pai, options=areas, key=f"iat_area_{caminho}")

df = iat_rollup(nivel, tipo_dia, nivel_pai=nivel_pai, membro_pai=membro_pai).dados

if df.empty:
    st.warning("Não há dados de cobertura para este nível.")
    st.stop()

periodo = df.iloc[0]
qtd_dias = int(periodo["qtd_dias"])
if qtd_dias:
    inicio = periodo["inicio_programacao"].strftime("%d/%m/%Y")
    fim = periodo["fim_programacao"].strftime("%d/%m/%Y")
    st.caption(
        f"Média de partidas por dia em {qtd_dias} "
        f"{'data' if qtd_dias == 1 else 'datas'} entre {inicio} e {fim}. "
        "Paradas, linhas e setores atendidos descrevem a cobertura dos itinerários."
    )
else:
    st.info("O calendário da programação não contém datas para o recorte selecionado.")

ordem_areas = df["membro"].tolist()
eixo_area = alt.Y("membro:N", sort=ordem_areas, title=None)
altura = max(160, len(df) * 32)

with st.container(height=460 if altura > 400 else "content"):
    col_a, col_b = st.columns(2, border=True)

    with col_a:
        chart_paradas = (
            alt.Chart(df, title="Paradas e linhas por área")
            .transform_fold(["qtd_paradas", "qtd_linhas"], as_=["metrica", "valor"])
            .transform_calculate(
                indicador="datum.metrica === 'qtd_paradas' ? 'Paradas' : 'Linhas'"
            )
            .mark_bar()
            .encode(
                x=alt.X("valor:Q", title=None),
                y=eixo_area,
                yOffset=alt.YOffset("indicador:N", sort=["Paradas", "Linhas"]),
                color=alt.Color(
                    "indicador:N",
                    scale=alt.Scale(
                        domain=["Paradas", "Linhas"], range=["#457b9d", "#2a9d8f"]
                    ),
                    title=None,
                ),
                tooltip=[
                    alt.Tooltip("membro:N", title=nivel),
                    alt.Tooltip("qtd_paradas:Q", format=",", title="Paradas"),
                    alt.Tooltip("qtd_linhas:Q", format=",", title="Linhas"),
                ],
            )
            .properties(height=altura)
        )
        st.altair_chart(chart_paradas, width="stretch")

    if qtd_dias:
        with col_b:
            chart_partidas = (
                alt.Chart(df, title="Partidas programadas por área")
                .mark_bar(color="#457b9d")
                .encode(
                    x=alt.X("qtd_partidas:Q", title="Média de partidas por dia"),
                    y=eixo_area,
                    tooltip=[
                        alt.Tooltip("membro:N", title=nivel),
                        alt.Tooltip(
                            "qtd_partidas:Q", format=",.2f", title="Partidas por dia"
                        ),
                    ],
                )
                .properties(height=altura)
            )
            st.altair_chart(chart_partidas, width="stretch")

st.dataframe(
    df[
        [
            "membro",
            "qtd_paradas",
            "qtd_linhas",
            "setores_atendidos",
            "setores_total",
            "qtd_partidas",
        ]
    ].rename(
        columns={
            "membro": nivel,
            "qtd_paradas": "Paradas",
            "qtd_linhas": "Linhas",
            "setores_atendidos": "Setores atendidos",
            "setores_total": "Total de setores",
        }
    ),
    column_config={
        "qtd_partidas": st.column_config.NumberColumn(
            "Média de partidas por dia", format="%.2f"
        )
    },
    width="stretch",
    hide_index=True,
)
