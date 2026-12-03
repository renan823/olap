import plotly.graph_objects as go
import streamlit as st
from services.queries.cube import Subcubo
from services.queries.operation import aderencia_programacao

LIMIT = 25


class OperationAderenceComponent:
    @staticmethod
    def render(sub: Subcubo):
        """Compara partidas programadas com viagens observadas para priorizar fiscalização."""
        st.subheader("Taxa de Visibilidade da Oferta (TVO)")
        st.caption(
            "TVO = viagens observadas / partidas programadas. Uma TVO baixa indica falta de "
            "registro, mas não confirma a causa: pode ser uma partida fantasma (viagem não realizada) "
            "ou falha na transmissão das posições. Use data, linha e horário para priorizar fiscalização presencial."
        )
        
        limite_tvo = st.slider(
            "Limite para marcar TVO baixa",
            min_value=0,
            max_value=100,
            value=80,
            step=5,
            format="%d%%",
        )
        if sub.regioes:
            st.info(
                "A TVO é comparada por linha, data e hora; a programação não contém dimensão de região."
            )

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
        c1.metric(
            "Partidas programadas", f"{total_prev:,}".replace(",", "."), border=True
        )
        c2.metric("Viagens observadas", f"{total_obs:,}".replace(",", "."), border=True)
        c3.metric("TVO geral", f"{tvo_geral:.1f}%", border=True)
        c4.metric(
            "Pontos abaixo do limite",
            f"{len(abaixo_limite):,}".replace(",", "."),
            border=True,
        )


        with st.container(border=True):
            st.subheader("TVO - Análise por hora")
            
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

        with st.container(border=True):
            st.subheader(f"Pontos para fiscalização presencial - {LIMIT} principais")
            if abaixo_limite.empty:
                st.info("Nenhum ponto ficou abaixo do limite de TVO selecionado.")
            else:
                abaixo_limite["horario_partida"] = abaixo_limite["hora"].map(
                    lambda hora: f"{int(hora):02d}:00"
                )
    
                abaixo_filtrado = abaixo_limite.sort_values(
                    ["previstas", "observadas"],
                    ascending=[False, True],
                ).head(LIMIT)
                
                st.dataframe(
                    abaixo_filtrado[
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
                        "previstas": st.column_config.NumberColumn(
                            "Programadas", format="%d"
                        ),
                        "observadas": st.column_config.NumberColumn(
                            "Observadas", format="%d"
                        ),
                        "tvo_pct": st.column_config.ProgressColumn(
                            "TVO (%)", min_value=0, max_value=100, format="%.1f%%"
                        ),
                        "sem_registro": st.column_config.NumberColumn(
                            "Sem registro (estimado)", format="%d"
                        ),
                    },
                )
