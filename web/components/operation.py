import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from services.queries.cube import Subcubo
from services.queries.operation import (
    aderencia_programacao,
    conformidade_por_estagio,
    ranking_criticidade_linhas,
)


def render_aderencia_programacao(sub: Subcubo) -> None:
    """Componente 1: Oferta Realizada vs. Prevista ao longo do dia."""
    st.subheader("Aderência à Programação (Oferta Realizada vs. Prevista)")
    consulta = aderencia_programacao(sub)
    df = consulta.dados

    if df.empty:
        st.info("Sem dados de programação ou rastreamento para o filtro selecionado.")
        return

    # Agrega por hora para visão geral
    por_hora = (
        df.groupby("hora", as_index=False)[["previstas", "realizadas"]]
        .sum()
        .sort_values("hora")
    )
    total_prev = int(por_hora["previstas"].sum())
    total_real = int(por_hora["realizadas"].sum())
    aderencia_geral = (100.0 * total_real / total_prev) if total_prev > 0 else 0.0

    c1, c2, c3 = st.columns(3)
    c1.metric("Partidas Previstas", f"{total_prev:,}".replace(",", "."))
    c2.metric("Viagens Realizadas", f"{total_real:,}".replace(",", "."))
    c3.metric("Aderência Global", f"{aderencia_geral:.1f}%")

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=por_hora["hora"],
            y=por_hora["previstas"],
            name="Previstas",
            marker_color="#94a3b8",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=por_hora["hora"],
            y=por_hora["realizadas"],
            name="Realizadas",
            mode="lines+markers",
            line=dict(color="#2563eb", width=3),
        )
    )
    fig.update_layout(
        xaxis_title="Hora do dia",
        yaxis_title="Quantidade de viagens",
        barmode="group",
        height=340,
        margin=dict(l=10, r=10, t=20, b=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    st.plotly_chart(fig, use_container_width=True)

    with st.expander("Detalhamento por linha e sentido (menores aderências)"):
        resumo_linha = df.groupby(["linha", "sentido"], as_index=False)[
            ["previstas", "realizadas"]
        ].sum()
        resumo_linha = resumo_linha[resumo_linha["previstas"] > 0]
        resumo_linha["pct_aderencia"] = (
            100.0 * resumo_linha["realizadas"] / resumo_linha["previstas"]
        ).round(1)
        st.dataframe(
            resumo_linha.sort_values("pct_aderencia"),
            use_container_width=True,
            hide_index=True,
            column_config={
                "linha": "Linha",
                "sentido": "Sentido",
                "previstas": st.column_config.NumberColumn("Previstas", format="%d"),
                "realizadas": st.column_config.NumberColumn("Realizadas", format="%d"),
                "pct_aderencia": st.column_config.ProgressColumn(
                    "Aderência (%)", min_value=0, max_value=120, format="%.1f%%"
                ),
            },
        )


def render_ranking_criticidade(sub: Subcubo) -> None:
    """Componente 2: Ranking de criticidade e dispersão (Atraso Médio x Regularidade)."""
    st.subheader("Criticidade e Regularidade das Linhas")

    col_ctrl, _ = st.columns([1, 2])
    min_cap = col_ctrl.number_input(
        "Mínimo de capturas GPS por linha",
        min_value=10,
        max_value=500,
        value=50,
        step=10,
    )

    consulta = ranking_criticidade_linhas(sub, min_capturas=int(min_cap))
    df = consulta.dados

    if df.empty:
        st.info("Nenhuma linha atingiu o mínimo de capturas no período.")
        return

    col_graf, col_tab = st.columns([1.1, 1.2])

    with col_graf:
        # Matriz de dispersão: Atraso médio vs Desvio padrão
        fig = px.scatter(
            df.head(30),
            x="atraso_medio_min",
            y="desvio_padrao_min",
            size="capturas",
            color="pct_no_horario",
            hover_name="linha",
            hover_data=["sentido", "viagens"],
            color_continuous_scale="RdYlGn",
            labels={
                "atraso_medio_min": "Atraso médio (min)",
                "desvio_padrao_min": "Instabilidade / Desvio padrão (min)",
                "pct_no_horario": "% no horário",
            },
        )
        fig.update_layout(
            height=400,
            margin=dict(l=10, r=10, t=20, b=10),
        )
        st.plotly_chart(fig, use_container_width=True)

    with col_tab:
        st.dataframe(
            df[
                [
                    "linha",
                    "sentido",
                    "atraso_medio_min",
                    "desvio_padrao_min",
                    "pct_no_horario",
                ]
            ],
            use_container_width=True,
            height=400,
            hide_index=True,
            column_config={
                "linha": "Linha",
                "sentido": "Sentido",
                "atraso_medio_min": st.column_config.NumberColumn(
                    "Atraso Médio", format="%.1f min"
                ),
                "desvio_padrao_min": st.column_config.NumberColumn(
                    "Desvio Padrão", format="± %.1f min"
                ),
                "pct_no_horario": st.column_config.ProgressColumn(
                    "% No Horário", min_value=0, max_value=100, format="%.1f%%"
                ),
            },
        )


def render_conformidade_contratual(sub: Subcubo) -> None:
    """Componente 3: Distribuição da conformidade contratual por estágio do percurso."""
    st.subheader("Conformidade Contratual ao Longo do Percurso")
    consulta = conformidade_por_estagio(sub)
    df = consulta.dados

    if df.empty:
        st.info("Sem registros de conformidade contratual para o recorte selecionado.")
        return

    col_esq, col_dir = st.columns(2)

    with col_esq:
        por_estagio = df.groupby(["estagio_percurso", "conformidade"], as_index=False)[
            "capturas"
        ].sum()
        fig_estagio = px.bar(
            por_estagio,
            x="estagio_percurso",
            y="capturas",
            color="conformidade",
            barmode="stack",
            title="Proporção por Estágio do Percurso",
            labels={
                "estagio_percurso": "Estágio do percurso",
                "capturas": "% das capturas",
                "conformidade": "Conformidade",
            },
        )
        fig_estagio.update_layout(
            height=350,
            margin=dict(l=10, r=10, t=40, b=10),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        )
        st.plotly_chart(fig_estagio, use_container_width=True)

    with col_dir:
        por_pico = df.groupby(["faixa_pico", "conformidade"], as_index=False)[
            "capturas"
        ].sum()
        fig_pico = px.bar(
            por_pico,
            x="faixa_pico",
            y="capturas",
            color="conformidade",
            barmode="group",
            title="Volume por Faixa Horária",
            labels={
                "faixa_pico": "Faixa horária",
                "capturas": "Capturas GPS",
                "conformidade": "Conformidade",
            },
        )
        fig_pico.update_layout(
            height=350,
            margin=dict(l=10, r=10, t=40, b=10),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        )
        st.plotly_chart(fig_pico, use_container_width=True)
