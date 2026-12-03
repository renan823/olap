import plotly.express as px
import streamlit as st
from services.queries.cube import Subcubo
from services.queries.operation import ranking_criticidade_linhas


class OperationRankingComponent:
    @staticmethod
    def render(sub: Subcubo):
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
