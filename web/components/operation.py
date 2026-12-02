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
    """Compara partidas programadas com viagens observadas para priorizar fiscalização."""
    st.subheader("Taxa de Visibilidade da Oferta (TVO)")
    limite_tvo = st.slider(
        "Limite para marcar TVO baixa",
        min_value=0,
        max_value=100,
        value=80,
        step=5,
        format="%d%%",
    )
    if sub.regioes:
        st.info("A TVO é comparada por linha, data e hora; a programação não contém dimensão de região.")

    consulta = aderencia_programacao(sub)
    df = consulta.dados

    if df.empty:
        st.info("Sem partidas programadas para o período e filtros selecionados.")
        return

    df["sem_registro"] = (df["previstas"] - df["observadas"]).clip(lower=0)
    total_prev = int(df["previstas"].sum())
    total_obs = int(df["observadas"].sum())
    tvo_geral = 100.0 * total_obs / total_prev if total_prev else 0.0
    abaixo_limite = df[df["tvo_pct"] < limite_tvo].copy()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Partidas programadas", f"{total_prev:,}".replace(",", "."))
    c2.metric("Viagens observadas", f"{total_obs:,}".replace(",", "."))
    c3.metric("TVO geral", f"{tvo_geral:.1f}%")
    c4.metric("Pontos abaixo do limite", f"{len(abaixo_limite):,}".replace(",", "."))

    st.caption(
        "TVO = viagens observadas / partidas programadas. Uma TVO baixa indica falta de "
        "registro, mas não confirma a causa: pode ser uma partida fantasma (viagem não realizada) "
        "ou falha na transmissão das posições. Use data, linha e horário para priorizar fiscalização presencial."
    )

    por_hora = (
        df.groupby("hora", as_index=False)[["previstas", "observadas"]]
        .sum()
        .sort_values("hora")
    )
    por_hora["tvo_pct"] = 100.0 * por_hora["observadas"] / por_hora["previstas"]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=por_hora["hora"],
            y=por_hora["tvo_pct"],
            name="TVO",
            marker_color=[
                "#dc2626" if valor < limite_tvo else "#2563eb"
                for valor in por_hora["tvo_pct"]
            ],
            customdata=por_hora[["previstas", "observadas"]],
            hovertemplate=(
                "Hora de partida: %{x}:00<br>TVO: %{y:.1f}%"
                "<br>Programadas: %{customdata[0]}"
                "<br>Observadas: %{customdata[1]}<extra></extra>"
            ),
        )
    )
    fig.add_hline(
        y=limite_tvo,
        line_dash="dash",
        line_color="#64748b",
        annotation_text=f"Limite {limite_tvo}%",
    )
    fig.update_layout(
        xaxis_title="Hora de partida",
        yaxis_title="TVO (%)",
        height=340,
        margin=dict(l=10, r=10, t=20, b=10),
    )
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Pontos para fiscalização presencial")
    if abaixo_limite.empty:
        st.info("Nenhum ponto ficou abaixo do limite de TVO selecionado.")
    else:
        abaixo_limite["horario_partida"] = abaixo_limite["hora"].map(
            lambda hora: f"{int(hora):02d}:00"
        )
        st.dataframe(
            abaixo_limite.sort_values(
                ["tvo_pct", "sem_registro"],
                ascending=[True, False],
            )[
                [
                    "data",
                    "linha",
                    "horario_partida",
                    "previstas",
                    "observadas",
                    "tvo_pct",
                    "sem_registro",
                ]
            ],
            use_container_width=True,
            hide_index=True,
            column_config={
                "data": st.column_config.DateColumn("Data", format="DD/MM/YYYY"),
                "linha": "Linha",
                "horario_partida": "Hora de partida",
                "previstas": st.column_config.NumberColumn("Programadas", format="%d"),
                "observadas": st.column_config.NumberColumn("Observadas", format="%d"),
                "tvo_pct": st.column_config.ProgressColumn(
                    "TVO (%)", min_value=0, max_value=100, format="%.1f%%"
                ),
                "sem_registro": st.column_config.NumberColumn(
                    "Sem registro (estimado)", format="%d"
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
